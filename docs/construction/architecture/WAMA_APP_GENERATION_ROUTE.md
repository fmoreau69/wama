# WAMA — Route vers l'auto-génération d'applications généralistes

> **CE DOCUMENT EST LA RÉFÉRENCE UNIQUE** de toute la chaîne menant à l'auto-génération d'apps
> généralistes (le côté « mécanismes réels » du tunnel). Il **remplace et consolide** 4 anciens docs,
> désormais dans `docs/construction/archive/` : `UI_MECHANISMS_CONSOLIDATION.md`, `COMMON_REFACTORING.md`,
> `GENERALIZATION_PLAN.md`, `BACKEND_CARTOGRAPHY.md`. Ne plus créer de `.md` concurrent sur ce sujet
> (règle AGENTS.md) — compléter CELUI-CI.
>
> **Chaînage avec les manifestes (manifeste ⟷ mécanismes)** — les 3 docs s'emboîtent, mêmes facettes F1–F8 :
> - **[`WAMA_MANIFEST_SPEC.md`](WAMA_MANIFEST_SPEC.md)** = ce que le manifeste **déclare** (schéma).
> - **[`WAMA_MANIFEST_ARCHITECTURE.md`](WAMA_MANIFEST_ARCHITECTURE.md)** = les **flux** (ingest/projection ;
>   §3 = la carte « facette → mécanisme »).
> - **CE doc** = la **réalité du terrain** : source de vérité, consommateurs, adoption, trous, `file:line`.
>
> **Légende d'état** : **[RÉEL]** vérifié dans le code · **[TR-ONLY]** brique existante non généralisée
> (souvent Transcriber) · **[VISÉ]** décrit/roadmap, pas implémenté. Confronté au code le **2026-07-22**
> (cartographie 5 traceurs). Les grilles de conformité SURESTIMENT — ce doc distingue déclaré de câblé.

---

## 0. Le diagnostic en une phrase

> **Les briques communes sont complètes et bien conçues, mais SOUS-ADOPTÉES ; l'identité d'une app est
> déclarée dans 4 registres tenus à la main que l'App Manager et les autres surfaces CONSOMMENT ; et
> `tool_api` est le pivot d'exécution partagé assistant⟷studio.** La convergence = faire du **manifeste
> `app` la source unique dont chacun (App Manager, studio, nav, assistant) tire ce dont il a besoin**, et
> des registres actuels des **projections** re-synchronisables.
>
> *Précisé le 2026-09-15 : `tool_api` est le pivot des process d'**app** ; l'exécution d'un pipeline
> (apps, fonctions, sous-pipelines) relève du **moteur commun** décrit en §10.6, où une card porte
> une instance de pipeline dans tous les mondes.*

Ce n'est donc PAS « deux sources qui se contredisent » : c'est **une source riche (APP_CATALOG + briques
communes) et des vues partielles/simplifiées (GENERIC_APPS, modales hand-built) à régénérer depuis elle**.

> **Pourquoi ces écarts existent — cadrage (Fabien, 2026-07-31).** Les applications ont été construites
> **au fur et à mesure, AVANT la centralisation des mécanismes**. Les divergences relevées dans ce
> document ne sont donc pas des erreurs de conception ni des régressions : ce sont les **traces d'une
> antériorité**. Chaque app a résolu son problème avec les moyens de son époque, puis la brique commune
> est arrivée après.
>
> Deux conséquences pratiques, qui doivent guider la lecture de tout ce document :
> 1. **Ne pas lire un écart comme une faute.** Le vocabulaire local d'une app (`total`/`done_count`
>    de l'avatarizer, `supports_cloning` du synthesizer, la cascade OCR du reader) était correct
>    quand il a été écrit. Le travail est de le **traduire** vers le contrat commun, pas de le corriger.
> 2. **Le danger n'est pas l'écart, c'est le DOUBLON silencieux.** Tant qu'une app fait « à sa façon »,
>    c'est visible et inoffensif. Le vrai risque naît quand la brique commune est posée **à côté** de
>    l'ancien mécanisme sans le retirer : deux listes à tenir (reclaim VRAM), deux sélecteurs qui
>    divergent (seuil de 10 Go du reader vs `vram_gb` du catalogue), ou un mécanisme **présent mais
>    inerte** (alias de classe sur `BaseModelBackend` ; `data-duplicate-url` posé sans la classe
>    `.duplicate-btn` attendue par `queue-actions.js`). **Porter = remplacer, jamais juxtaposer.**

---

## 1. La carte des registres — « qui déclare, qui tire » (réponse à la question de fond)

**L'App Manager EXISTE** — c'est la surface qui gère/présente toutes les applications : `apps_catalog_view`
(`common/views.py:287` → `/apps/` → `common/apps.html`) + son API `api_apps` (`:193`), pilotée par
`APP_CATALOG` + `get_conformity_summary()` (live). **C'est un CONSOMMATEUR** : il lit les registres, il n'en
est pas la source. Ce qui manque n'est pas l'App Manager, mais **une source unique ÉCRIVABLE** que lui et les
autres surfaces tireraient — aujourd'hui l'identité + le câblage sont déclarés dans **4 registres tenus à la
main** (+ registration Django au runtime), que l'App Manager, le studio, la nav et l'assistant consomment
chacun de leur côté :

| Registre | Fichier:ligne | Déclare | Consommé par |
|---|---|---|---|
| `APP_CATALOG` | `common/app_registry.py:1306` | identité, `input/output_types`, `input_extensions`, drapeaux batch, matrice `conventions` | **App Manager** (`/apps/` `common/views.py:287`), nav, `studio_node_ports`, manifeste, filemanager |
| `APP_MODES` / `INPUT_TYPES` | `common/utils/app_modes.py:226` / `:108` | domaines→modes→inputs typés, **ports de référence** | `studio_node_ports` (`INPUT_TYPES` : ports dérivés des modèles ; `APP_MODES` : ports `reference` du repli — corrigé le 2026-10-31), 5 apps |
| `GENERIC_APPS` | `studio/services/generic_runner.py:34` | contrat d'exécution studio : `primary_input`/`input_kinds`, pointeur `params_module/attr`, `output_type`, câblage runner | `build_generic_runner` (`:292`), studio |
| `CONVERTER_OUTPUT_FORMATS` | `converter/utils/format_router.py` (ré-exporté `app_registry.py:1859-1863`) | formats de fichier de sortie par domaine | `output_formats.py`, apps early-binding |
| `AIModel` (DB) | `model_manager/models.py:664` | catalogue modèles + `capabilities` JSON | `select_model`, `WamaModelCaps`, découverte |
| **Modèle Django d'app** | `wama/<app>/models.py` | l'item (spine : user/status/task_id/progress…) | lié au runtime via `Detail/PreviewRegistry` dans `apps.py::ready()` |

**Points clés de la carte :**
- **`studio_node_ports()`** (`app_registry.py:233`) = **l'accesseur UNIQUE de ports** : ~~construit les ports
  `travail`/`prompt` depuis `APP_CATALOG.input/output_types`, PUIS relit `APP_MODES` **uniquement** pour
  ajouter les ports `reference`~~ *(corrigé le 2026-10-31, mesuré : `app_registry.py:253-283`)* construit
  les ports d'entrée depuis les MODÈLES de l'app (`app_input_ports`, `:415`, 2026-09-10,
  `INPUT_MODEL_MATCHING §6.3`) + ceux que l'app consomme elle-même (`app_own_input_ports`, `:610`) ;
  repli sans modèle déclarant (converter, app née d'un manifeste) : `input_types` + ports `reference`
  d'`APP_MODES` (`:285-334`). C'est le point de jonction card⟷nœud⟷preview.
- ~~**`GENERIC_APPS` re-déclare les E/S à la main** → redondance réelle~~ **RÉSORBÉE (2026-08-11,
  `b91f875`, §10.1)** : `GENERIC_APPS` **dérive** ses E/S de `studio_node_ports()` à l'import
  (`_fill_io_from_ports`, ordre = priorité préservé — la redéclaration manuelle avait fait perdre
  `archive` au converter). Une E/S déclarée à la main est un OVERRIDE : légitime si `io_scope`
  déclaré (imager V1 txt2img, enhancer média seul, avatarizer audio seul), sinon `studio_redundancy`
  la nomme `drift`. Les champs de **câblage runner** (`params_module/attr`, `input_kwarg`,
  `fixed_kwargs`, `auto_start`) restent déclarés — ce n'est pas de la redondance.
- **`INSTALLED_APPS`** (`settings.py:467`) = liste plate hand-maintenue, disjointe des registres.
- **Le manifeste `app`** (`manifests/builtin/app.py`) **agrège DÉJÀ les 4 registres + Django** en un
  body de 13 facettes (`APP_FACETS`, `app.py:41-42` — corrigé le 2026-10-31 ; plus `surfaces`, déclarée
  au manifeste et rendue par `codegen/surfaces_gen.py`, EXTRAITE d'une app existante depuis le
  2026-11-10, `builtin/app._surfaces`) ; **write-back : 10 facettes** (`PROJECTED_FACETS` — `access` DB +
  identity/ports/capabilities/studio/modes/prompts/params/inspector/tool_api en CODE marqué
  `[manifest-gen]`) **+ `processing` partiel** (urls.py régénérable, tasks.py mince — gabarits
  `common/manifests/codegen/`, §10.3 marches A — models.py A5 en CREATE-ONLY) ; les corps
  de backends et champs de résultat = marche B.
  L'UI, elle, est générée AU RUNTIME par les briques une fois les registres
  alimentés — **la vue d'ensemble du tunnel et l'INVARIANT de jointure (« rien ne lit le
  manifeste au runtime, un seul point de contact : les registres ») vivent dans
  `WAMA_MANIFEST_ARCHITECTURE.md §1`** (l'autre côté du tunnel — ne pas les redocumenter ici).

---

## 2–9. La route, facette par facette (alignée 1:1 sur le manifeste)

Pour chaque facette : **source de vérité** · **adoption réelle** · **trous/redondances** · **chaînage
manifeste** (ce que le kind `app` capte + cible de projection).

### F1 — Identité & enregistrement  ⟷ `SPEC §F1`
- **Source** : `APP_CATALOG` (`app_registry.py:1306`). `color` = **DÉRIVÉ** (HSL par catégorie,
  `_assign_derived_colors:1962`), pas déclaré. `description_long` fusionné à l'import (`:2188`).
- **Trous** : la matrice `conventions` (`_conv:815`) **dérive** (flags périmés corrigés en commentaires) —
  la source vivante est `get_conformity_summary()` (`:2118`), pas les listes figées.
- **Manifeste** : capté (`manifests/builtin/app.py:238`, `extract_app`). ⚠ garder `color` marqué *dérivé* (projection, pas donnée saisie).

### F2 — Ports, typage E/S & capacités  ⟷ `SPEC §F2` (règle preview)
- **Source ports** : `studio_node_ports()` (accesseur unique). **Source typage sortie** (chaîne RÉELLE, PAS
  un trou) : `output_types`(APP_CATALOG) → `_domain_from_output_types` → `get_output_formats()` réutilise
  `CONVERTER_OUTPUT_FORMATS` → `output_format_params_for_app()` injecte les Param format/qualité **seulement
  si `export_binding='early'`** (`output_formats.py:216`, test `late` `:238`), sinon choix au téléchargement (late). **Converter =
  source unique** des formats. Depuis le 2026-09-30 la brique porte aussi l'APPLICATION des réglages
  de sortie (`apply_output_settings` : agrandissement tiré du catalogue, puis format) — cf.
  `WAMA_APP_CONVENTIONS §6.4`.
- **⚠ SURCHARGE `output_types` (à corriger proprement, 2026-07-22)** : 5 apps y mettent des FORMATS au lieu
  de catégories — composer `(wav,mp3)`, describer `(txt)`, reader `(txt,markdown)`, synthesizer `(mp3,wav)`,
  transcriber `(txt,srt,vtt,json)`. `normalize_types()` (def `:155`, appels `:249-250`, `:332`) est la BÉQUILLE qui rattrape. **MODÈLE
  PROPRE = 3 concerns SÉPARÉS, jamais surchargés :**
  | Concern | Nature | Ex. | Consommé par |
  |---|---|---|---|
  | **`output_type`** | catégorie média FIXE de l'app | transcriber=`text`, converter=`mirror/any` | ports, preview, routage |
  | **`output_format`** | mécanisme COMMUN hérité du converter (générique-par-catégorie ∪ app-spécifique) | txt/srt/vtt, wav/mp3 | sélecteur de téléchargement (toutes apps) |
  | **`domains`** | **hint DÉCLARATIF** (onglets), NON dérivé du type | imager Images/Vidéos ; converter aucun | onglets de domaine |
  Migration : `output_types`→catégories (composer/synth/describer/reader = formats génériques → gratuits via
  domaine converter ; transcriber srt/vtt/json = app-spécifiques, sourcés d'où ils vivent déjà, ex.
  `download_srt`). **Prérequis : tracer les consommateurs de formats BRUTS** (sélecteurs de téléchargement
  des 5 apps) — les consommateurs de catégorie normalisent déjà. UI inchangée.
- **Redondance** : ~~`GENERIC_APPS.input_kinds/output_type` redéclare l'E/S~~ ✅ résorbé le 2026-08-11
  (§10.1, `generic_runner._fill_io_from_ports` `:147`) ; reste la sentinelle `'auto'` propre au
  studio (absente d'APP_CATALOG). `derive_io_from_ports()` (`projection.py:92`) prouve la reconstructibilité.
- **Manifeste** : ports captés via l'accesseur unique ; **typage de sortie = CAPACITÉ** (`export_binding`
  early/late), les formats restent au converter. ~~**Cible : GENERIC_APPS devient projection des ports.**~~
  ✅ 2026-08-11 (§10.1).

**DÉCISION 2026-07-22 (Fabien) — DOMAINE vs MODE (deux affordances UI distinctes) :**
- **DOMAINE = onglets** : bifurcation de *but* (imager : Images/Vidéos ; enhancer : Image-Vidéo/Audio).
  **100% DÉCLARATIF (hint), NON dérivable du type** — corrigé 2026-07-22. Preuves : converter = multi-type
  mais **0 onglet** (sa multi-type est son mécanisme, pas des domaines) ; imager (image/vidéo = 2 onglets)
  vs enhancer (fusionne image+vidéo, audio séparé = 2 onglets) → mêmes modalités, groupement différent =
  décision UX. Le hint déclare la structure d'onglets *verbatim* → **UI inchangée par construction**. Piste
  fallback future (différée, données trop creuses 36/147) : jeux de modalités distincts des MODÈLES.
- **MODE = boutons de switch dans l'inspecteur** : affinage des capacités **DÉRIVÉ du modèle sélectionné**
  (référence : anonymizer yolo/SAM3). **N'est PAS déclaré** — généré par `WamaModelCaps` + `show_if`.
- **`APP_MODES` (registre hand-maintained) SE DISSOUT dans les capacités** : le domaine devient un hint,
  le mode devient une projection des capacités-modèle. Verdicts par app :
  | app | domaine (onglets) | mode (switch) | action |
  |---|---|---|---|
  | imager | Images / Vidéos | dérivé modèle | garder domaine (hint) |
  | enhancer | Image-Vidéo / Audio | dérivé modèle | garder domaine (hint) |
  | anonymizer | — | yolo / SAM3 (dérivé) | **refactor** : sélecteur de modèle groupé + switch capacités — ✅ **fait autrement le 2026-09-27 (décision de Fabien)** : le mode RESTE DÉCLARÉ, parce qu'il change les ENTRÉES (liste de classes / description), et c'est lui qui BORNE les modèles, non l'inverse — `Classes` / `Description`, réglage `target_mode` (`app_modes.mode_param`), menu du catalogue borné par le mode (`Param.options_mode`) et groupé par tâche ; le résultat (boîte / contour) reste au curseur. SAM3 a des particularités d'accès (dépôt gated) : elles suivent le MODÈLE (catalogue, jeton au profil), pas le mode. `ROADMAP §17bis` |
  | avatarizer | — | — | **sortir du mécanisme** : rapide/qualité = simple paramètre |
  | composer | — | — (optionnel switch dérivé) | **sortir** : music/bruitage = MAJ UI auto par sélection modèle |
  Principe : **but qui change → domaine/onglet ; mêmes but, contrôles qui changent → mode/switch dérivé.**

### F3 — Paramètres & UI générée  ⟷ `SPEC §F3`
- **Source** : `params.py` `PARAMS_JSON` (dataclass `Param`, `param_schema.py:28`), **une seule source
  déclarative, 10/10 apps l'ont**. `coerce_params()` (`:729`) = validation serveur (bornes = le schéma).
- **Renderer commun** : `WamaParams` (`wama-params.js`) rend item/panel ; **MAIS** :
  - ~~modale batch JAMAIS rendue par WamaParams~~ — **PÉRIMÉ, mesuré 2026-08-06** : anonymizer,
    avatarizer et imager rendent `context:'batch'`. Ce qui reste écrit à la main est la **coquille**
    (`<div class="modal">` + titre + pied), jamais le CONTENU (généré du schéma).
  - ~~le **studio a son PROPRE renderer** `renderNodeParams` (`wama-studio.js:606-665` au 2026-10-11)
    **appauvri** (pas de toggle/range/radio/show_if/advanced) — réinvention à supprimer (doit appeler
    WamaParams).~~ ✅ **2026-10-12 (marche R1)** : l'inspecteur du Studio rend tous ses nœuds par
    `WamaParams` (contexte `item`), depuis leur schéma `Param` (`studio/services/node_params.py`) —
    `REMOVAL_LEDGER R116`. Route tracée, tous mondes : **§10.6 point 3.3bis** (une forme `Param`, un
    rendu, une coercition — fonctions Data, nœuds intégrés et profil Lab compris ; restent R2-R4 —
    R2 ✅ 2026-10-18, restent R3-R4 au 2026-10-31).
- **Adoption réelle — RE-MESURÉE le 2026-08-31** (balayage exhaustif des 10 apps, fichier:ligne
  au §S2ter ; la table qui vivait ici datait du 06/08 et disait 3/10 là où le parc est à 10/10) :

  | Surface | Mesure 31/08 | Le vrai déficit |
  |---|---|---|
  | déclencheur ⚙ commun (`WamaQueueActions.onSettings`) | **10/10** | — |
  | **cycle complet** de modale item (`WamaParams.settingsModal`) | ~~2/10~~ ~~9/10 au 2026-09-24~~ **10/10 au 2026-09-26** (anonymizer, imager, enhancer 21/09, reader · synthesizer · composer · describer · avatarizer · converter 24/09, transcriber 26/09 — `transcriber/js/index.js:430` ; corrigé le 2026-10-31) | ~~1 app réécrit encore ouvrir→rendre→sauver→fermer à la main : transcriber (autre session).~~ — **Converter** : valeurs lues par `status` avant ouverture, ~~`collect` → `output_format` + `options_json` par le lecteur schéma~~ *(retiré le 2026-11-19, R244 : la modale poste la lecture commune à plat, comme le volet — le blob écartait toute valeur vide ; le serveur déclare le vide-et-valeur, `empty_is_value`, et écarte ce qui sort de la nature, `param_schema.settings_outside_nature`)*, `decorate` → garde RUNNING, relance, « Par défaut », « Sauver comme profil » (par classe). ⚠ Le geste `<app>.settings` a été ÉTENDU (fidélité au ⚙, réouverture, actions du pied — `WAMA_VERIFICATION §3` geste 2) et a trouvé au 1er passage une régression de la modale générée : valeur enregistrée perdue au remplissage asynchrone des options — corrigée À LA BRIQUE (`wama-params.js`). **Avatarizer** : sa modale câble `WamaModelCaps` + `WamaInputMatch` à chaque ouverture (`decorate`) ; préalable levé À LA BRIQUE — l'écouteur ✕ de `WamaInputMatch` est unique pour la page (il en posait un par `init`) ; geste d'appariement mesuré sur une modale ROUVERTE, 10/10 (`INPUT_MODEL_MATCHING §6.7`). ⚠ Ne pas confondre les deux lignes : c'est la confusion déclencheur/cycle qui a rendu toutes les tables précédentes fausses |
  | rendu batch `context:'batch'` (WamaParams) | **10/10** | la coquille de modale reste à la main hors anonymizer/imager ; le GÉNÉRATEUR émet désormais l'ouvreur de lot complet (§S2ter) |
  | chips métadonnée (`card_chips`) | **10/10** (11 décorateurs, 6 noms — §S2ter) | l'assiette `values` (JSON) n'est passée que par converter |
  | `gear_data` (property modèle) | **10/10** | — |
  | écran DÉRIVÉ des capacités du modèle (`cap_from` au schéma, ou `WamaModelCaps`) | ~~synthesizer seul~~ ~~8/8 apps au 2026-10-02~~ **8/8 au 2026-10-13** (grille `model_caps_ui` ; 9 apps à sélecteur de moteur, le describer non applicable) : `cap_from` pour imager, composer, reader, transcriber et enhancer (mode `reads`, 13/10), `WamaModelCaps` appelé pour synthesizer, avatarizer et anonymizer | la forme déclarative (`cap_from`) est la cible. ⚠ Le « 8/8 » du 02/10 comptait le transcriber et l'enhancer VERTS par un commentaire annonçant le retrait de leur brique : le critère compte un APPEL depuis le 13/10 (`INPUT_MODEL_MATCHING §7`) |
  | **champ de VOLET généré** (`WamaParams.render(context:'panel')` + source d'options) | ~~1/10 au 2026-09-27 — synthesizer, le seul champ de voix~~ **10/10 apps ont au moins un champ de volet généré** (corrigé le 2026-10-31, mesuré : `context: 'panel'` dans le gabarit `index.html` des dix apps — l'anonymizer `index.html:280`) ; la PART générée de chaque volet n'est pas mesurée ici | Les champs non portés restent écrits à la main, avec leur `name=` ; l'inspecteur lit les DEUX formes (`[name=]`,`[data-param=]`), donc une app peut porter ses champs UN PAR UN. ⚠ Ce qui bloquait n'était pas technique : une phrase (« les options sont SERVER-RENDERED, on NE remplace donc PAS les champs ») recopiée du schéma vers DEUX briques communes **et cette route**. Le portage a d'abord consisté à la retirer. ⚠ Piège mesuré : un champ généré n'a **pas** de `name=` en contexte `panel` — tout lecteur qui n'interroge que `[name=]` cesse d'enregistrer, sans erreur |
  | **réglages utilisateur persistés** (`user_settings`) | ~~8/10~~ **10/10** (remesuré le 2026-10-18 : l'anonymizer est passé à la brique le 27/09, l'enhancer le 29/09 — la ligne disait encore « table Django maison ») | — |
  | **naissance d'un élément par la cascade COMMUNE** (`user_settings.new_element_settings` : défauts du schéma ← préférences retenues de l'auteur ← le posté ; critère `birth_settings_common`, 2026-10-18) | ~~9/10~~ **10/10** (le converter le 2026-10-19, `59dc82d1` — son format reste retenu PAR NATURE, `format_router.output_format_for`, hors de la cascade) | Mesuré le jour du critère : 2/10. Chaque app avait sa cascade — défauts du schéma recopiés en dictionnaire, défauts du schéma sans les préférences, défauts écrits à la lecture du POST — et le GÉNÉRATEUR émettait la sienne (`_reglages_du_depot`, noms de réglages figés : le reste n°4 du `PROJECT_STATUS §CLÔTURE 2026-09-27`). Les spécificités restent des RÈGLES DÉCLARÉES de l'app, appliquées après la cascade : clé de stockage (`params.user_setting_key` : ce qui se retient et sous quel nom — la voix de l'avatarizer, les `preferred_*` du synthesizer), défauts du modèle choisi en PRÉRÉGLAGE (imager), valeur vide qui est un choix (`empty_is_value` : la graine), refus et normalisations (modèle du composer, facteur de l'enhancer). ✅ La naissance de l'amélioration AUDIO de l'enhancer le 2026-10-28 (`c23363e4` : le réglage porte le nom de sa colonne, `denoising_strength`), et ses DEUX outils de l'assistant le 2026-10-29 (`add_to_enhancer`, `add_to_audio_enhancer` : `new_enhancement_settings` / `new_audio_settings`, comme le dépôt). ⚠ Reste : les sept autres créateurs de `tool_api` (anonymizer, imager, composer, describer, transcriber, reader, avatarizer) — signatures à défauts écrits, puis `schema_model_kwargs` de ce qu'ils reçoivent : les réglages retenus de l'auteur n'y jouent pas |
- **Manifeste** : `params` = `{primary, schemas}` **multi-schémas depuis le palier params**
  (trou #10 clos — « un seul params_attr » écrit ici avait survécu à sa résorption) ; ne
  distingue pas **déclaré vs câblé** (c'est le round-trip qui le révèle).

### F3b — Inspecteur, preview & progression  ⟷ `SPEC §F3 (inspector)`
- **Inspecteur** : `DetailRegistry` + `build_detail` (dict canonique plat ; labels/sections en JS
  `DETAIL_SCHEMA`). **11 apps** enregistrées.
- **Preview** : `PreviewRegistry` + `unified_preview` ; ~~**10/11** (imager exclu, décision documentée)~~
  **11/11** (corrigé le 2026-10-31, mesuré : l'imager s'est enregistré, `imager/apps.py:58`, entrée =
  `reference_image`). Règle
  **entrée = port `travail` sinon `prompt`, JAMAIS `reference`** — **implémentée et vérifiée** via l'accesseur
  unique (`preview_utils.py` : `_input_port_group` `:218`, `_work_natures` `:240`, `_input_preview` `:293`). Face sortie dérivée de l'adapter Detail (couplage Preview→Detail).
  ⚠ **Corrigé le 2026-10-12** (Describer « No media URL available », entrée du Reader inerte —
  Fabien) : « vérifiée » était un constat PÉRIMÉ. La règle des ports décidait bien du GROUPE, mais
  le port `travail` lisait alors le `file_field` du registre d'aperçu, seconde déclaration de
  l'entrée qui avait dérivé — composer et synthesizer y nommaient leur SORTIE audio (relevé sur
  toutes les apps). La règle est INCHANGÉE ; le CONTENU se lit désormais dans les clés canoniques du
  detail, symétriques de la Sortie : `travail` → `source_file`, sinon `source_text` ; `prompt` →
  `source_text` seul (`_input_preview`). Avec trois corollaires communs : UNE fabrique de face
  fichier `file_face` (le texte d'un .docx extrait, pour les cards comme pour le filemanager) ; UNE
  clé de texte inline, `content` (la modale lisait `text_content`) ; le geste d'entrée des cards =
  `.preview-media-link` vers l'aperçu d'ÉLÉMENT, générateur compris. Gardes `tests_preview_entry`
  + geste nocturne `<app>.preview` (`WAMA_VERIFICATION §3`, geste 11b) ; retraits `REMOVAL_LEDGER R115`.
  ⚠ **Et corrigé le jour même** (relecture de l'instance de portage) : une RÉFÉRENCE nommée en
  `source_file` échappait à la règle côté `travail` — la voix de référence du synthesizer (repli
  de sa spec, pour le volet) devenait l'entrée d'un texte SAISI. Aucune déclaration ne relie un
  champ à son jeton de port ; la NATURE, si : un fichier n'est l'entrée que s'il est de la nature
  d'un port de travail (`_work_natures`, `category_of_path`), sinon la face prend `source_text`.
  Limite dite : une référence de MÊME nature qu'un port de travail ne serait pas distinguée.
- **« PENDANT » (preview progressive)** : **chaîne COMPLÈTE** (composer `emit_streaming_peaks` →
  capacité `during_preview=True` `app_registry.py:1439` → face `?side=during` `preview_utils.py:883-885`
  → **consommée par `wama-inspector.js` `_startDuring`** (polling 1300 ms, auto-arrêt en fin de run).
  ⚠ **Correction 2026-07-30** : ce doc affirmait « `media-preview.js` ne le consomme pas → maillon
  FRONTEND manquant ». C'était **faux** — le consommateur est l'inspecteur, `media-preview.js` ne fait
  que *rendre* la donnée qu'on lui passe. Le trou réel n'est pas le front mais l'**émission** :
  **1 app sur 10** (composer) publie un partiel ; les 9 autres n'ont rien à afficher. Mesuré par le
  critère `during_preview` (F3), qui exige émission app **ET** consommation front commune.
  🔄 **Remesuré le 2026-09-28** (question de Fabien : « la preview pendant le process ») —
  **7 apps publient** : texte qui se construit (transcriber, reader, describer :
  `publish_partial_text`), image courante toutes les ~2 s (anonymizer, enhancer : `publish_partial`),
  sortie une fois écrite (converter), et le **composer ne publie l'onde qu'UNE fois, À LA FIN**
  (`audiocraft_backend.py` et `audiocpp_backend.py` appellent `on_audio` sur l'audio FINAL ; le
  commentaire du backend le dit : un vrai flux demanderait le rappel par jeton de MusicGen).
  **Aucune émission** : imager, avatarizer — ✅ le **synthesizer** publie depuis le même jour
  (8ᵉ app) : l'audio déjà synthétisé, après chaque segment d'un texte long, vitesse/hauteur
  appliquées (`workers._during_preview`, rappel `on_partial` de `utils/speech_render`) ; un texte
  d'un seul segment n'a rien à montrer avant son résultat. ⚠ *Constat périmé, corrigé le
  2026-10-13 à la lecture du code : la visionneuse la suit aussi depuis le 2026-10-05, et le
  suiveur unique vit dans la brique d'aperçu (`media-preview.js`, `followDuring`), que le volet
  appelle.* **Seul l'inspecteur la lit** (`_startDuring`) :
  les cards de la file n'affichent pas la face « pendant » (`CARD_DESIGN` « zone de preview
  permanente » = orientation, pas un câblage). Et les pics d'onde qu'elle transporte n'étaient
  **jamais dessinés** jusqu'à ce jour (`setPeaks` sans effet sur un lecteur pas encore initialisé,
  corrigé dans `wama-audio-player.js`). Ce qui existe pour aller plus loin : les backends de
  diffusion image et vidéo ont déjà un `callback_on_step_end` (progression) qui voit les latents.
  Rien n'est tranché pour l'image ni la vidéo.
  ✅ **Tranché et livré le 2026-10-06 (décisions de Fabien)** — **10/10 apps émettent** :
  l'**avatarizer** montre l'image courante de son rendu 3D (TalkingHead, `PartialFrames`, qui
  écrit désormais tel quel un JPEG déjà encodé ; MuseTalk, en sous-processus, ne montre rien
  avant la fin) ; l'**imager** montre une image APPROCHÉE de ses latents à chaque pas, **sans
  VAE ni VRAM en plus** (`common/utils/latent_preview` — option A : coefficients latent → RGB
  par famille, extraits de ComfyUI GPL-3.0 et inventoriés `LICENSING §3` ; famille DÉDUITE de la
  config du VAE ; latents à plat, emballés, patchifiés ou vidéo ; sans coefficients — CogVideoX —
  repli sur les trois axes principaux). Point d'entrée commun des backends :
  `ImageGenerationBackend.preview_step`, appelé par SD 1.5/SDXL/Flux/HunyuanImage, Qwen-Image et
  Flux2-klein, et — le même jour — par les **cinq backends VIDÉO** (CogVideoX, LTX, Mochi,
  HunyuanVideo, Wan/FastWan : la dernière image des latents, segments d'une vidéo longue compris) ;
  `STILL_TO_PREVIEW` de `tests_latent_preview` est VIDE. ⏳ **Reste, relevé par la cartographie
  de ComfyUI** (`ROADMAP §16.11`, passe 1 : `comfyui:latent_preview.py:62-85`, `comfyui:samplers.py:1003`) :
  ComfyUI projette la PRÉDICTION de l'image propre (`denoised`, x0), WAMA les latents BRUITÉS du
  pas courant — seuls exposés par le rappel de diffusers (`_callback_tensor_inputs` =
  `latents`, `prompt_embeds`). Notre aperçu est donc plus bruité en début de génération ; il
  s'éclaircit au fil des pas. Et **un seul concept** : le drapeau
  `streaming`, doublon sans lecteur, est retiré (`REMOVAL_LEDGER R107`) ; la déclaration
  `during_preview` est tenue par `tests_during_preview_declared` (déclaré ⇔ émis).
  ⚠ **Le COMPOSER ne montrait RIEN pendant le calcul — corrigé le 2026-10-20** (Fabien : *« dans
  Composer, la preview est censée se charger au fur et à mesure de l'avancement de la génération.
  Ce qui a été fait, mais ne fonctionne pas concrètement »*). Mesuré : les trois moteurs musicaux
  (`audiocraft_backend`, `audiocpp_backend`, `yue2_3b_backend`) appelaient `on_audio` UNE fois, sur
  l'audio FINAL, et la tâche retirait le partiel à la ligne suivante (`clear_partial` du `finally`) —
  la face Pendant existait quelques millisecondes ; elle ne portait d'ailleurs que des pics, aucun
  fichier jouable. Le critère `during_preview` et `tests_during_preview_declared` restaient VERTS :
  ils lisent que l'app APPELLE la brique, pas QUAND (*adoption ≠ fonctionnement*). Désormais :
  (1) **le publieur commun des partiels publie aussi le SON** (`preview_utils.PartialFrames` :
  `publish_audio`, `publish_audio_file`, `audio_sink`) — un WAV à nom fixe servi avec `?v=`, ses
  pics par `emit_streaming_peaks`, la cadence (`due`), le nettoyage (`close`) et le récepteur
  `sink.due()` / `sink(…)` déjà communs aux frames ; le synthesizer, qui tenait tout cela dans sa
  tâche, y passe (`workers._during_preview`, seuls vitesse et hauteur lui restent propres).
  ⚠ *Revérification du jour même (Fabien : « la brique commune existait déjà normalement »)* : le
  premier jet (`d5292ea3`) en avait fait une SECONDE classe, `PartialAudio`, qui recopiait le
  cycle de `PartialFrames` (mécanisme `during_preview_variants`) et le calcul des pics
  d'`emit_streaming_peaks` — repliée dedans. (2) **MusicGen
  et AudioGen rendent l'audio PENDANT l'échantillonnage** (`audiocraft_backend._follow_tokens`) :
  AudioCraft ne donne que des COMPTES à son rappel, les jetons sont donc relevés à la sortie de
  `_sample_next_token` (enveloppé sur l'instance, rien de patché dans la librairie), replacés par le
  motif du modèle (`revert_pattern_sequence`) et décodés par son codec quand le récepteur le
  demande (`due()`, AVANT le décodage — le contrat de `ImageGenerationBackend.preview_step`), dès
  100 pas (~2 s de son) ; la progression monte enfin pas à pas de 40 à 80 % (elle sautait d'un coup). Mesuré sur
  le GPU (MusicGen small, 8 s) : partiels de 1,9 / 3,9 / 5,9 / 7,9 s pendant le calcul, puis le
  final. (3) Le partiel suivant reprend la lecture où en était le précédent, au volet et dans la
  visionneuse — par le suiveur commun lui-même (`followDuring`, option `host`), pas par chacun
  de ses deux consommateurs — chaque tour la faisait repartir de 0. ⏳ **Limites dites** : MiniMax-Music3 (`audiocpp_cli`, un sous-processus qui n'écrit qu'à la
  fin) et YuE2 (pipeline vendorisé, aucun rappel intermédiaire) ne montrent rien avant leur
  résultat ; au-delà d'une fenêtre d'AudioCraft (`max_duration`), la progression seule. Gardes :
  `tests_partial_audio` (ordre des jetons sur le VRAI motif à retard, cadence, fichier jouable +
  onde, cycle), contre-épreuves en mémoire rouges (sans relevé des jetons, sans replacement par le
  motif, pics sans fichier).
  ✅ **L'ASSISTANT voit les MÊMES faces — 2026-10-20** (Fabien : *« que l'assistant bénéficie de la
  preview (y compris during, comparaison, etc.) pour n'importe quelle tâche »*). `get_item_preview`
  ne connaissait qu'`input`/`output`/`during` et ne regardait rien : il prend désormais toute face
  que l'aperçu commun annonce (`sides.faces`, `sides.after` — « Détection », « Résumé »,
  « Évaluation »…), la vue d'une face Pendant (`variant`), `compare` (la Sortie face à
  `sides.compare_base`, comme la visionneuse), et `look=true` passe les IMAGES de la face au
  modèle de vision de `look_at_image` (la même passe, `_vision_of`, sur le fichier que
  l'aperçu vient de servir — permission comprise) : l'assistant regarde l'image qui se diffuse ou la
  frame en cours de floutage. Une face absente est DITE (le serveur repliait sur l'entrée, que
  l'outil faisait passer pour la face demandée). Rien de neuf côté serveur : `unified_preview` sert
  tout. Gardes : `tests_tool_api_lectures.GetItemPreviewTest` (face Pendant regardée, face absente
  nommée, Comparer sans sortie).
  ✅ **Vérifié EN LIGNE le 2026-10-20** (workers relancés, compte de test déclaré, route ▶ du
  composer) : MusicGen small, cinq partiels servis PENDANT le calcul (1,9 → 9,1 s de son, chaque
  fichier en HTTP 200), plus aucune face Pendant à la fin, la Sortie prend le relais. Gardes
  ajoutées le soir : la glu (`composer.tests_pipeline` — partiel servi pendant que le moteur
  calcule, retiré au succès comme à l'échec), le suiveur (`tests_cap_from_js` — un son qui
  grandit reprend où il en était ; les deux consommateurs remettent leur hôte), le geste
  nocturne `common.preview_during` (`WAMA_VERIFICATION §3`, 11d). Toutes contre-éprouvées.
  ⏳ **Restes du chantier « une preview universelle » (inventaire du 2026-10-20, relu au code)** :
  ① la CARD ne suit pas la face Pendant (volet et visionneuse seulement). Le DESCRIBER comble ce
  manque chez lui, et c'est du code VIVANT de bout en bout : son worker publie par la brique
  (`describer/workers.py:205`, `publish_partial_text`), sa route de progression le sert
  (`describer/views.py:534`, `partial_text`), son JS l'écrit, coupé à 150 caractères, dans
  l'hôte que la card en cours rend (`.result-preview` du gabarit `_description_card.html` — hôte
  remplacé le 2026-11-18 par l'hôte commun des cards, `common/_card_preview.html`,
  « Description en cours… » ; `describer/static/describer/js/index.js:48-50`). Ce n'est pas une
  copie de code commun : c'est la seule card qui montre quelque chose pendant le calcul, par un
  chemin à elle, faute de surface commune — il disparaît quand la card suivra Pendant. L'hôte
  d'aperçu de la card est écrit à la main dans les 11 gabarits (et le générateur), rendu
  seulement quand la sortie existe — un gabarit commun le rendrait aussi pendant le traitement.
  ⚠ *Corrigé le jour même (Fabien : « tu es sûr que ce n'est pas du code mort ? »)* : ce point
  citait aussi « le panneau en direct du transcriber » comme une recopie à porter. Relu au code :
  `updateLiveTranscriptionFromQueue` (`transcriber/static/transcriber/js/index.js:584`, appelée
  à chaque tour du suivi, `:214`) écrit le texte partiel de la première card en cours dans le
  panneau de Speak, `#transcriberLive`, MASQUÉ par défaut depuis le 2026-06-30 (`668a15cd`,
  `transcriber/index.html:198-200`) et révélé seulement par le micro (`index.js:670`) — il
  n'apparaît donc qu'après une session Speak sur la même page, dans la boîte du micro. C'est un
  RESTE (né le 2025-12-10, avant la face Pendant commune), pas une surface à porter : il rejoint
  ③. ② le CHAT de l'assistant ne rend aucune face ; ③ code mort : le report du texte d'une card
  en cours dans le panneau Speak du transcriber (ci-dessus), `WAMA_RIGHT_PANEL.showPreview`
  (`wama/templates/base.html:321`,
  copie dans le gabarit right_panel du filemanager, que rien n'incluait), la modale `#previewModal` du
  synthesizer, `_mpInjectImage` de l'imager, les routes `anonymizer:preview_media`,
  `describer:preview`, `synthesizer:preview` (déclarées aux manifestes : retrait au
  `REMOVAL_LEDGER`) ; ④ recopies partielles : second lecteur nu de `transcriber/edit.html:238` (supprimé le 2026-10-21, R166),
  vignettes de la médiathèque et du sélecteur à la main avec un type DEVINÉ côté navigateur
  (`media-library.js:582`) (soldé le 2026-10-28, R183 : la vignette est la brique
  `WamaMediaPreview.tileHtml`, décidée par le type que le serveur résout, `preview_mime` ; la
  grille d'une sortie multiple la lit aussi), sorties vidéo du cam_analyzer en liens bruts, sortie
  vidéo du face_analyzer à la main (📌 SORTIS du ④ par Fabien le 2026-10-28 : ce n'est pas l'aperçu
  qui doit les lire — le lecteur vidéo d'une analyse est un PLUGIN GRAPHIQUE du monde Data,
  synchronisé par le magnéto (`WAMA_DATA_WORLD.md §9ter.4`, `⑥ Le Visualizer`) ; ordre : les plugins
  graphiques du monde Data, puis le portage du monde Lab sur les briques communes, qu'il hérite des
  mondes Médias et Data sur tous ses aspects. Constats relus au code pour ces chantiers :
  `PROJECT_STATUS §PALIER 2026-10-28 « APERÇU ④ : la vignette commune »`), `brick-html-preview.js` (seconde iframe isolée ; ➡ CONFIÉ à la session
  « Briques UI » le 2026-10-28, passation au même palier : le cadre sans permission s'écrit trois
  fois, `media-preview.js` aperçu en ligne et visionneuse, et cette brique — ✅ SOLDÉ le
  2026-10-29 : `WamaMediaPreview.documentFrameHtml` / `documentFrame`, les trois lieux l'appellent,
  `tests_document_frame` (V8 + « la règle vit à un endroit », code seul) et `common.preview_layout`
  (cadre de la visionneuse et d'une card, servi), contre-épreuves rouges ; les libellés d'état de la
  brique restent les siens, ils disent ce que l'état veut dire pour le rendu). Ordre proposé à
  Fabien : ① → ② → ③ → ④. Et MiniMax-Music3 / YuE2 ne montrent rien avant la fin (limite des
  moteurs, dite plus haut).
  ✅ **③ puis ① SOLDÉS le soir même** (Fabien : *« retire le code mort, puis la card qui suit
  Pendant […] Attention au Transcriber : il ne faut rien perdre, ni rien casser »*). ③ — les
  sept restes retirés (`REMOVAL_LEDGER` R31, R158-R161), chacun relu par symbole ET accesseur
  juste avant : `DetailRegistry.preview_url` lit la route COMMUNE, pas celles des apps ; le
  seul `preview_url` lu côté JS est celui de la recherche de la médiathèque ; Speak garde tout
  ce qui est à lui (capture, texte reconnu surligné, card créée à l'arrêt). ① — la CARD suit la
  face Pendant par la brique : `media-preview.js` `followCard` confie l'hôte de SORTIE d'une
  card en cours, ou l'hôte d'ATTENTE `data-card-during` que chacune des 11 cards pose à
  l'adresse de son élément (la route commune ; la card du générateur pose déjà un hôte
  `data-card-preview` dans tous les états), au MÊME suiveur (`followDuring`) et au MÊME
  `renderInline` que le volet. Il démarre au passage en cours (`data-status`, que toutes les
  apps écrivent) ou à l'arrivée de l'hôte, s'arrête à la fin ou quand la card est re-rendue, et
  rend sa sortie à une card relancée. SI la face existe, le serveur le dit
  (`sides.during_capable`, lu de `during_preview`) : le gabarit ne recopie pas la déclaration.
  ⚠ Aucune bibliothèque de tags neuve, délibérément : un worker de la prod lit une card sur le
  disque à son premier rendu et ne connaîtrait pas un module importé après son démarrage
  (500 jusqu'au rechargement) — écrite, puis retirée avant tout commit. Le chemin propre du
  describer et la clé `partial_text` des progressions describer/transcriber, que plus rien ne
  lisait, sont retirés (R162). Vérifié sur la page SERVIE : geste nocturne
  `common.preview_during` (la card fictive en cours montre son partiel avant toute ouverture ;
  contre-épreuve — la brique servie au navigateur avec `followCard` neutralisé — rouge sur
  « la card en cours ne montre pas sa face Pendant ») ; les 24 pages d'apps du compte de test
  en 200 après le rechargement, l'hôte rendu sur une card de l'imager, les trois routes
  retirées en 404. Gardes : `tests_card_pending_face`, `tests_cap_from_js` (card en cours
  suivie puis arrêtée, card relancée qui retrouve sa sortie, surface muette = une requête,
  card hors cours ignorée), `tests_preview_dead_code`. Restent ② (le chat), le chantier
  TRANSCRIBER — son transport sur le transport commun et sa page d'édition sur les briques UI,
  sans aucune perte de fonction (passation : `PROJECT_STATUS §PALIER 2026-10-20 (nuit), « APERÇU :
  le code mort retiré, la CARD suit la face Pendant »`) — puis ④.
  ✅ **② SOLDÉ le 2026-10-28, plus large que sa passation** (Fabien : *« l'idée est d'intégrer la
  preview dans l'échange avec l'assistant pour avoir le rendu preview — entrée/during/comparaison/
  sortie/etc »* ; la passation ne prévoyait que Pendant puis Sortie, comme une card). Ce que le
  volet faisait SEUL pour son hôte unique — face par défaut, Pendant suivi puis Sortie, onglets
  (`sidesBar`), Comparer, reprise de lecture, double-clic vers la visionneuse — devient
  l'AFFICHEUR DE FACES commun `WamaMediaPreview.faceViewer(hôte, adresse, {status, card,
  compact…})` : le volet l'emprunte (`wama-inspector.js fillPreview`, sept fonctions locales
  retirées), et chaque ligne de job de l'échange le monte sous sa barre (`wama-assistant-chat.js
  mountFaces`), à l'adresse d'aperçu COMMUNE que le serveur joint à la ligne
  (`tool_api.job_progress` → `preview_url`, `DetailRegistry.preview_url`). Tout changement d'état
  peint par le chat rejoue la face par défaut — la Sortie s'affiche donc aussi pour une app qui ne
  publie rien pendant le calcul (son suiveur s'arrête sans annoncer de fin : le trou de la
  passation, qui misait sur `data-card-preview` + `onEnd`). Un hôte sorti de la page (fil effacé)
  ne suit plus rien. ⚠ Le geste sur la page servie a trouvé ce que V8 ne voyait pas : la ligne est
  bâtie AVANT d'entrer dans l'échange, l'afficheur démarré là ne suivait jamais Pendant — il
  démarre au tour suivant. Preuves : gardes `tests_assistant_job_progress` (adresse portée, toute
  famille d'app suivie — `TRIAD_SPECS` — a son aperçu commun, ligne bâtie qui monte les faces,
  changement d'état ; *précisé le 2026-11-06 : une famille suivie HORS des files —
  `common/services/job_families.py`, une installation de modèle, un run du Studio — a sa ligne et sa
  fin racontée, pas encore d'aperçu, ⏳ `ROADMAP §19.2`*),
  `tests_cap_from_js.FaceViewerTest` (Entrée → Pendant → Sortie, onglet qui coupe le suivi, hôte
  parti) — six neutralisations, toutes rouges ; geste `common.preview_chat_job` (`ui_smoke_preview`)
  vert sur la prod, rouge à sa contre-épreuve (brique du chat servie sans le montage des faces) ;
  `common.preview_during`, `describer.preview`, `imager.preview` verts après l'adoption par le volet.
  Le 2026-11-05, l'afficheur prend aussi une suite d'ADRESSES (`sequence` → `addressSequence` →
  `openSequence`, le voisin chargé par `_loadAddress`, la règle de `_loadCard`) : un LOT lancé
  depuis l'assistant est une ligne à UN aperçu, dont la visionneuse passe d'une fille à l'autre
  comme entre les cards d'une file (`ROADMAP §19.2`, geste `common.preview_chat_batch`).
  Restent le chantier TRANSCRIBER, puis ④.
- **Filemanager** : **unifié** (réutilise `media-preview.js`), mais endpoint de données distinct —
  qui construit sa réponse par la MÊME fabrique de face fichier que les cards (`file_face`,
  2026-10-12 ; il en avait sa copie, seule à extraire le texte d'un .docx).
  ⚠ *Unifié à moitié jusqu'au 2026-10-13 (mesuré au navigateur)* : il gardait son PROPRE
  écouteur de flèches, actif sur TOUTE visionneuse ouverte — après un aperçu de fichier, une
  flèche dans la visionneuse d'une card y montrait un fichier du dossier —, plus une surcouche
  plein écran et un rendu (`updatePreviewContent`) morts depuis le retrait de `#filePreviewModal`.
  Il ouvre désormais une SÉQUENCE de la visionneuse (`WamaMediaPreview.openSequence`, chargée
  fichier par fichier) ; retraits `REMOVAL_LEDGER R123`.
- 🔜 **CHANTIER « PREVIEW GLOBALE + TRANSPORT COMMUN » — brief de SESSION DÉDIÉE (Fabien, 2026-09-30)**.
  *« Une preview globale commune qui peut être tirée par capacités partout dans tout WAMA, et de
  même pour le transport média : une seule brique commune avec toutes les spécificités, que l'on
  peut tirer entièrement ou partiellement selon les besoins locaux. »* Session dédiée plutôt
  qu'au fil d'une autre : le chantier touche l'éditeur du transcriber, outil de travail quotidien.
  - **Déclencheur mesuré (2026-09-30)** : la preview d'ENTRÉE du volet droit n'affiche pas l'onde
    d'un audio long — et attendre n'y change rien. Le lecteur commun ne décode lui-même qu'en deçà
    de 30 Mo (`wama-audio-player.js:194`, `MAX_DECODE_BYTES`) et `unified_preview` ne fournit des
    pics qu'à la face « pendant » (`preview_utils.py:883-885`), jamais à l'entrée. Or le
    transcriber CALCULE déjà ces pics pour son éditeur (`workers.compute_waveform_peaks`, statut
    `Transcript.waveform_status`, lecture `wama/transcriber/views.py:677` `waveform_peaks` —
    retirés le 2026-10-21, `REMOVAL_LEDGER R165`, remplacés par `waveform.dense_peaks` /
    `data/?only=peaks`) : ils existaient pour les deux cards du
    lot #489 (MP3 de 136 Mo, 2 h 22) sans que le volet s'en serve. Le calcul de pics est déjà
    commun (`common/utils/waveform.compute_peaks`) ; leur **stockage et leur service** ne le sont
    pas.
    ✅ *Constat du 30/09, levé (vérifié le 2026-10-31)* : pics serveur pour toute face audio lourde
    depuis le 2026-10-04 (`preview_utils._add_server_peaks` `:176`, appliqué après le choix de la
    face `:899`, entrée comprise), pics fins stockés et servis au commun depuis le 2026-10-21
    (`waveform.dense_peaks` `:72`, R165).
  - **Ce qui est déjà consigné — à relire AVANT de proposer** : `PROJECT_STATUS §Addendum 19/08 (soir) —
    ARBITRAGES D'ARCHITECTURE` (inventaire de 4 transports indépendants — transcriber `edit.js`, cam_analyzer, face_analyzer
    `video.html`, filemanager — + 5 rendus « mime → aperçu » concurrents ; doublons comptés) ;
    `WAMA_DATA_WORLD.md §5` (spécification CIBLE du transport = le magnéto de BIND, plus complète
    que l'existant) et **§5bis** (le magnéto pilote le CURSEUR, jamais les vues — la
    synchronisation est une conséquence de l'axe observé) ; mécanismes `audio_player`, `shuttle`
    et « Preview unifiée » (`WAMA_MECANISMES.md`).
  - ⏳ **Contextes audio du NAVIGATEUR — à centraliser avec ce chantier, pas avant** (relevé le
    2026-10-06 au son des notifications ; Fabien : *« si on peut uniformiser et centraliser encore
    un peu plus, ça me va — mais attention aux échantillonnages, le consigner pour plus tard »*).
    - **Ce que c'est** : l'`AudioContext` est l'objet du navigateur qui DÉCODE ou FABRIQUE du son
      dans la page. Une page en compte jusqu'à quatre, chacun pour soi : TalkingHead (voix de
      l'avatar, `talkinghead.mjs:936-941`), l'avatar pour décoder (`wama-avatar.js:31`), le lecteur
      d'onde (un contexte JETABLE par décodage, `wama-audio-player.js:211`) et le son des
      notifications (`wama-app-base.js`, `chimeContext`). Aucun effet audible : c'est de
      l'intendance, rien n'est cassé aujourd'hui.
    - **Ce que ce N'est PAS** : ni la lecture exclusive (« un seul son à la fois », déjà commune —
      `pauseDomMedia`, `claimAudioChannel`, et depuis le 2026-10-06 sa question inverse
      `isAudioPlaying`), ni l'audio des MODÈLES. Côté serveur, le décodage et la fréquence imposée
      par chaque modèle SONT déjà centralisés (mécanisme `audio_decode`, `decode_audio_at`,
      `resample`, cinq consommateurs) ; rien ici ne touche un fichier produit ou consommé.
    - **La cible** : UN contexte par page (`WamaApp.audioContext()`), fourni à TalkingHead par son
      option `audioCtx` (ligne 922) et réutilisé par l'avatar et le lecteur pour décoder.
    - ⚠ **Le risque, et il rejoint la remarque de Fabien** : TalkingHead crée parfois SON contexte
      à une fréquence IMPOSÉE (`new AudioContext({ sampleRate })`, ligne 938). Un contexte partagé
      à la fréquence de l'appareil ne peut donc pas lui être imposé sans vérifier ce qu'il en fait
      (synchronisation des lèvres) ; `decodeAudioData` ré-échantillonne à la fréquence du contexte,
      ce qui est sans effet pour l'affichage d'une onde mais pas forcément pour un traitement. La
      brique devra accepter une fréquence demandée et, sinon, laisser la brique créer le sien.
    - **Charge** : petite (trois fichiers JS, un accesseur), mais la voix de l'avatar et l'éditeur
      du transcriber sont en jeu — d'où le rattachement à CE chantier, sous sa contrainte « ne
      rien casser », avec un smoke navigateur de la voix et de l'onde avant/après.
  - ⚠ **Contraintes posées par Fabien, toujours en vigueur** : « ne rien casser, ne pas lancer le
    portage tant qu'on n'est pas ok sur le transport commun » (19/08) ; le transport n'est pas un
    plugin parmi d'autres mais l'**AXE PARTAGÉ** auquel les vues s'abonnent — besoin média ET
    besoin data (axe observable, souscription, sélection partagée) ; **une brique, deux
    présentations** (panneau fixe ou fenêtre), à condition qu'elle ÉMETTE des commandes au lieu
    d'agir sur un lecteur. Le brouillon d'août (barre + adaptateurs) a été retiré pour avoir
    ignoré le besoin data.
  - **Faits revérifiés le 2026-09-30** : `wama-shuttle.js` n'est chargé que par
    `cam_analyzer/base.html` — l'éditeur ne peut pas s'en servir et garde son propre transport
    (`transcriber/static/transcriber/js/edit.js` (supprimé le 2026-10-21, R166)) ; `wama-audio-player.js` est monté globalement
    (`templates/base.html:389`) et rechargé par `transcriber/edit.html:337` (supprimé le 2026-10-21, R166).
  - **Démarche demandée** : ① CARTOGRAPHIER complètement les deux transports les plus avancés —
    l'éditeur du transcriber (audio + texte : onde zoomable sur pics serveur, vitesse, shuttle,
    lecture arrière, synchronisation texte↔temps) et le cam_analyzer (4 vidéos synchronisées, pas
    image par image) ; ② REGROUPER ce qui est commun en une brique ; ③ déclarer les SPÉCIFICITÉS
    de chacun en **schéma-driven** (capacités), tirables entièrement ou partiellement partout —
    preview de card, volet droit, éditeur, cam_analyzer, filemanager ; ④ l'onde d'entrée du volet
    est le premier consommateur, et le plus simple.
  - ✅ **① FAIT — cartographie (2026-10-01, lue au code sur HEAD)** et **MATRICE DE PARITÉ** qui en
    découle. Demande de Fabien le jour même : *« je veux que tu t'assures qu'on ne perd aucune
    fonctionnalité et qu'on ne casse rien dans la page d'édition du Transcriber et dans le cam
    analyzer »*. **Règle du chantier : aucune ligne de cette matrice ne passe à la brique commune
    sans le geste qui l'atteste, joué AVANT et APRÈS sur la même page** ; une ligne sans geste
    = le portage de cette page n'est pas commencé.
    **Constat central** : aucun des transports n'a d'objet AXE — chacun prend un élément média
    (ou la seekbar du cam) pour source de vérité et appelle ses vues lui-même, l'inverse du
    contrat §5bis. **Doublons mesurés** (même fonction écrite N fois) : échelle J/K/L (copie de
    `wama-shuttle.js` dans `edit.js`), lecture arrière par minuterie (×2), pas image (×2, l'un
    figé à 1/30), saut (±5 s / ±10 s), vitesse (×3), Espace (×3), garde « en saisie » (×6),
    seekbar à garde de glisser (×2), format de temps (×4), boucle tête→vues (×3), clic vue→temps
    (×3 familles), dessin d'onde (×2), câblage shuttle+arrière (×2). **Conflit de touches** :
    ←/→ = ±5 s (éditeur), ±1 image (cam), fichier suivant (modale de preview).

    | page | fonction à GARDER | spécificité ou commun ? |
    |---|---|---|
    | éditeur | un `<audio>`, lecture EXCLUSIVE (`WamaAudioPlayer.play`) | commun (existe) |
    | éditeur | vitesse 0,5–2 par pas de 0,25 | commun (vitesse) |
    | éditeur | shuttle J/K/L ±16, arrière silencieux par minuterie | commun (shuttle ; niveaux déclarés) |
    | éditeur | Espace, ←/→ ±5 s, Tab/Maj+Tab = segment suivant/précédent | commun + saut DÉCLARÉ (5 s) + navigation par segments = spécificité |
    | éditeur | deux modes Navigation / Édition (Entrée, Échap), ↑/↓ sélection, Ctrl+Entrée coupe à la tête, C frontières, R Touch/Latch, Alt+L suivi, Alt+↑/↓ | spécificité de l'éditeur (raccourcis déclarés, jamais captés par la brique en mode Édition) |
    | éditeur | onde zoomable sur PICS SERVEUR (fenêtre 4 s…240 s, molette autour du pointeur, glisser = défiler), trous hachurés, repères et poignées de segments, bandes d'écriture, tête de lecture | vue abonnée (onde fenêtrée) |
    | éditeur | carte de chaleur fenêtrée (clic = aller), minimap + rectangle de vue (clic = aller), fenêtre qui suit | vues abonnées |
    | éditeur | liste de segments : surlignage du segment joué + défilement auto, ▶ par segment | vue abonnée |
    | éditeur | aller à un timecode (saisie) | commun (parseur de temps) |
    | éditeur | verrou de suivi persistant (localStorage) | spécificité |
    | éditeur | pics : statut none/pending/ready/failed, sondage 2,5 s, calcul déclenché par le serveur | à rendre COMMUN (stockage + service des pics) |
    | éditeur | retimage et modes d'écriture (curseur d'écriture suivi par le serveur) | spécificité, branchée sur l'axe |
    | cam | 4 `<video>` muettes synchronisées, caméra de référence, correction de dérive > 0,3 s, décalage par caméra | commun (N médias attachés à un axe) + décalage DÉCLARÉ par média |
    | cam | lecture / pause / STOP / aller, boucle rAF | commun |
    | cam | pas image selon les fps de la caméra (←/→, Maj = ×10), arrière image par image (R) | commun (pas image fps-aware) |
    | cam | shuttle J/K/L niveaux `[-4…4]`, sélecteur de vitesse 0,25–2 | commun (niveaux déclarés) |
    | cam | position persistée (localStorage), restaurée au chargement | commun (option) |
    | cam | superpositions de détection dessinées au temps PROPRE de chaque caméra | vue abonnée (par média) |
    | cam | repères d'intersections sur la seekbar, minimap, info de passage, curseur de proximité | vues abonnées |
    | cam | clic carte GPS (conversion temps GPS → vidéo), clic graphique, liste de segments, puces de temps, sélection d'intersection (amorce 2 s) | vues → axe ; conversion GPS = spécificité |

    **Défauts relevés au passage — à traiter par la brique, pas à recopier** : dans le cam, un
    niveau de shuttle négatif lance l'arrière à la vitesse du SÉLECTEUR, pas à celle du niveau ;
    `syncPlay` remet la vitesse du sélecteur, que le shuttle réécrase, et le sélecteur n'est
    jamais mis à jour par le shuttle. Dans l'éditeur, l'onde commune est masquée, mais le lecteur
    télécharge et décode quand même le fichier entier sous 30 Mo ; `wama-audio-player.js` est
    chargé DEUX fois (deux registres, deux écouteurs de clic délégués — effet en navigateur non
    vérifié) ; le `<audio controls>` du volet droit n'est pas synchronisé ; au-delà de 100 min,
    `MAX_BUCKETS` plafonne la densité et le `"bps": 50` stocké devient faux (le rendu proportionnel
    de l'éditeur n'en souffre pas).
    **Ordre proposé, inchangé** : la brique naît À CÔTÉ des transports existants ; premier
    consommateur = l'onde d'entrée du volet (④, aucun transport existant touché) ; l'éditeur et
    le cam ne se portent qu'une fois **toutes leurs lignes** attestées par des gestes rejoués, et
    sur décision de Fabien.
  - 🧭 **ÉLARGISSEMENT DU 2026-10-01 — les PAGES D'ÉDITION entrent dans ce chantier (« chantier
    SURFACES »).** Question de Fabien, avant de lancer la page d'édition de YuE2 : *« l'idée étant
    que les pages d'édition (spécifiques) soient construites par briques UI réutilisables pour
    mutualiser entre les apps […] sinon j'ai peur qu'on construise des pages d'édition à la pelle
    et qu'on perde progressivement l'alignement avec la philosophie de WAMA »*.
    **Ce qui est déjà posé, et qu'il ne faut pas redécouvrir** :
    - une page d'édition est une **SURFACE** (`§10.6`, vocabulaire) : ouverte depuis une card, on
      y regarde et on y fait des gestes, **sans état d'exécution** ; un geste qui modifie la donnée
      **devient un process déclaré** du pipeline de la card (règle §10.6 « B. On explore ») ;
    - `§13` (proposition NON VALIDÉE d'août) : pas d'UI générée arbitraire, mais **N archétypes
      DÉCLARÉS + emplacements** ; l'archétype « timeline / segments / heatmap » EST l'éditeur du
      transcriber, construit à la main ;
    - l'architecture cible des vues est celle de BIND (`WAMA_DATA_WORLD §4`) : des **vues
      déclaratives** (elles disent ce qu'elles consomment) **abonnées à un axe partagé**,
      configurées par déclaration, avec des **widgets** de sélection réutilisés — et `§5bis` : le
      magnéto pilote l'AXE, jamais les vues.
    **Briques réutilisables qui EXISTENT** (`wama/common/static/common/js/`) : `wama-params.js`
    (formulaires rendus du schéma), `wama-inspector.js`, `wama-audio-player.js`, `wama-shuttle.js`,
    `media-preview.js`, `wama-3d-viewer.js`, `wama-filter-bar.js`, `wama-eta.js`.
    **Ce qui MANQUE pour composer une page d'édition au lieu de l'écrire** : (1) l'**axe** (le
    transport commun de ce chantier) et le **contrat de vue abonnée** ; (2) la **déclaration d'une
    surface** (quelles vues, sur quel axe, quels panneaux tirés du schéma, quels gestes → quels
    process) ; (3) les **vues** elles-mêmes, aujourd'hui enfermées dans des pages : onde fenêtrée
    sur pics serveur, liste de segments, carte de chaleur, minimap (`wama/transcriber/static/transcriber/js/edit.js` (supprimé le 2026-10-21, R166),
    1428 l.) ; et pour YuE2 une vue **partition** (aucun moteur de rendu ABC n'est vendorisé —
    `abcjs` est le candidat évident, route `library`/vendor).
    **Conséquence, proposée à Fabien** : la page d'édition de YuE2 ne s'écrit PAS avant ce chantier
    — elle en devient un **consommateur pilote** (axe audio + vue partition + vue paroles + gestes
    « éditer la partition » → process `plan` modifié, rendu `STALE`), à côté de la parité de
    l'éditeur du transcriber. Elle dépend AUSSI du chantier PIPELINE (`§10.6`, brief « état au
    2026-10-01 ») pour ses deux process. **`§13` devient la décision à prendre en ouverture de
    session** : archétypes déclarés oui/non, et lesquels.
    - **Données que la page de YuE2 lira — posées le 2026-10-04, sans la page** (Fabien : *« ne
      faudra-t-il pas prévoir l'édition des paroles via le bouton edit ? partition + paroles »*) :
      la partition est un résultat de la card (`planned_score` / `extracted_score`, ABC) ; les
      PAROLES sont un champ de la card (`ComposerGeneration.lyrics`, réglage « Voix »,
      `WAMA_LLM.md §Paroles et contrat`), éditable dès aujourd'hui dans la modale ⚙ et surveillé
      par `plan` et `render` — l'éditer périme la partition puis le rendu. La page n'aura donc
      qu'à MONTRER et ÉDITER ces deux données ; ses gestes réutilisent la péremption existante.
    - **Candidate SECOND consommateur pilote — une page de retouche VIDÉO dans l'Imager**
      (question de Fabien, 2026-10-05, différée) : ne s'écrit pas avant ce chantier non plus.
      Elle apporterait au chantier les vues VIDÉO (image courante abonnée à l'axe, avant/après,
      masque de zone). Moteur pressenti, contrat de tâche manquant et route d'intégration :
      `ROADMAP §16.2 « LiveEdit »` (décisions D-c/D-d/D-e).
  - ✅ **OUVERTURE DU CHANTIER — 2026-10-10, 1ʳᵉ surface : la correction des détections de
    l'anonymizer** (décisions de Fabien le jour même ; elles répondent à `§13`) :
    - **`§13` tranché** : pas d'archétype figé ni d'UI générée — une page d'édition se COMPOSE de
      BRIQUES déclarées, **universelles** (Médias, Data, Lab, Studio : jamais une brique « d'app »),
      chacune **déplaçable et redimensionnable** sur la page ; les briques s'ajouteront dans le
      **Studio sous forme de diagramme** (palette = le même registre) ; un **catalogue des
      briques** les rend consultables (registre `ui_bricks`) — pas la médiathèque ;
    - **construit** : registre `common/surfaces.py` (`UIBrick` : ce qu'elle consomme dans les
      vocabulaires EXISTANTS, ce qu'elle émet, son script ; `Surface` : emplacements, champs lus
      par rôle, champ ÉCRIT + validation, process que l'écriture périme) ; vues communes
      `common/surface_views.py` (`/common/surface/<app>/<clé>/<pk>/` page, `data/`, `save/`,
      droits = lire la card / `editable_or_404`) ; gabarit `common/surface.html` ; noyau JS
      `common/js/surfaces/wama-surface.js` (grille **gridstack 13.3.0** vendorisée, disposition
      gardée par utilisateur et réinitialisable, contexte et sélection partagés, **historique
      commun `wama-history.js`** — 3ᵉ consommateur après le transcriber et le studio) ; trois
      briques : `image_boxes` (canvas : zoom, déplacement, tracé, sélection, retrait,
      redimensionnement — 500 boîtes sans 500 éléments DOM), `object_list`, `surface_actions` ;
      tag `{% surface_button %}` = le bouton canonique `edit-btn`, grisé avec sa raison ;
    - **la donnée** : une couche de CORRECTIONS à part du document du détecteur
      (`Media.detection_corrections`, `detections.apply_corrections`, miroir JS
      `wama-detections.js` tenu par un test de PARITÉ exécuté sous V8), SURVEILLÉE par le Floutage
      (`BLUR_WATCHED`) : enregistrer le périme, « Appliquer » le rejoue par la route commune
      `<app>:start_process` ;
    - **images d'abord** (décision) : la vidéo attend l'AXE commun de ce chantier — la surface le
      dit (« La correction s'ouvre sur une image ; la vidéo viendra avec le lecteur commun ») ;
      ✅ *2026-11-15* : la vidéo est là, SANS onglet (décision de Fabien : « la page d'édition
      suit simplement la nature du fichier traité ; l'onglet n'intervient que dans un pipeline à
      éditions multiples sur des process différents »). Une surface par nature, chacune RÉSERVÉE
      à la sienne par une donnée (`Surface.only`, `{champ: valeur}`) : `surface_button` ne rend
      que le ✎ de la surface qui concerne l'élément. `anonymizer.review_video` pose la MÊME
      brique `image_boxes` sur l'axe partagé (`options.video` : elle attache sa vidéo, la suit,
      et montre les zones de l'image PRÉSENTÉE — `WamaPreviewOverlay.follow`, la règle de la
      visionneuse sortie en fonction commune), sous le transport commun posé sans média ; un
      geste d'édition arrête la lecture, la correction porte l'indice de l'image (`i`), que
      `detections.apply_corrections` relisait déjà ; la liste des objets suit l'image montrée
      (événement `frame` du bus). Éprouvé au navigateur sur la vidéo témoin, dont les détections
      disent les objets de chaque image (`common.axis_follow`, 10 gestes ; contre-épreuve rouge).
      ✅ *Même jour, marche A du geste sur TOUTE la séquence* : la portée « toute la séquence »
      (outil de la brique, prise d'office sur une vidéo, dite aux autres briques par le bus —
      `scope`) fait valoir ✕ / Suppr et ↺ / R pour l'objet DÉTECTÉ sur toutes les images où il
      est. L'objet se demande à la route commune `…/data/?only=chain` (`detections.object_chain` :
      les maillons de l'interpolation, sortis de `by_frame` en `_links` — la piste, sinon une
      position plausible ; le trou franchi est le réglage d'interpolation de la card, donné par
      le contexte de la surface, `chain_gap`). La couche de corrections ne change pas de forme :
      un retrait par image, UN cran d'annulation (annuler et rétablir joués au navigateur,
      `common.axis_follow` : 16 gestes).
      ⏳ Restent : la marche B — un objet NON détecté, cliqué, suivi et flouté, sur le patron de
      `playback_writing` / `playhead_follow`. Mesuré le 2026-11-15 sur GPU (extrait 640×480 de
      60 images) : le module de suivi de SAM3 déjà installé (`model.tracker`, la dorsale du
      détecteur) part d'UN point et suit l'objet dans les deux sens — 25 s de chargement, 0,8 s
      pour le point, 77 ms par image, 5,5 Go ; le prédicteur vidéo complet, lui, refuse un point
      sans propagation préalable par texte. Puis le clic à segmentation automatique (image
      comprise), la page du document, la jumelle à régénérer.
      ✅ *2026-11-16 — la marche B est écrite* : la brique `object_tracking` (« Désigner un
      objet », puis un clic dans le média) ; la brique des zones rend le point et dessine les
      zones PROPOSÉES (bus `pick-request` / `pick`, `overlay`) ; la boucle commune
      `playhead_follow` (`anonymizer.tasks.live_track_task`, routes de geste `track_cursor` /
      `track_results` déclarées par les deux surfaces) suit l'objet tranche par tranche —
      `common/services/object_tracking` enchaîne : l'avant d'abord, chaque tranche depuis la
      dernière boîte vue, puis l'arrière ; un sens finit à un bord du média ou quand l'objet est
      perdu — par `SAM3Processor.track_object` (90 images par tranche, écrites dans un dossier
      jetable : la librairie charge toute sa fenêtre en mémoire). Sur une IMAGE, la même route
      rend la segmentation de l'objet cliqué. Le serveur ne dépose que des propositions ;
      acceptées, elles entrent dans la couche de corrections en un cran d'annulation
      (`WamaDetections.addMany`). Mesuré : le moteur de WAMA sur GPU (avant 30/30, arrière
      21/21, tranche suivante enchaînée, image fixe en 0,1 s, 5,1 Go) ; la brique au navigateur
      avec une boucle simulée (`common.axis_follow`, 23 gestes sur la page vidéo).
      ✅ *Même jour, après la relance* — la chaîne ENTIÈRE jouée EN SERVICE (les vraies routes,
      le worker GPU, SAM3, un élément témoin du compte de test) : sur un extrait réel de 60
      images, un point → 60 images proposées sur 60 (40 vers l'avant, 20 vers l'arrière), 55 s
      chargement compris ; sur l'image témoin, un clic sur un visage → sa boîte à un pixel près,
      27 s ; aucune correction écrite par le serveur. Et un défaut relevé par Fabien, réparé :
      le panneau du suivi, glissé dans le VOLET, s'allongeait sans fin (sa liste remplissait le
      panneau sous une marge basse, chaque mesure de « la hauteur du contenu » l'allongeait) —
      la liste ne s'étire plus, et le scénario GÉNÉRIQUE `common.surface_panel_fit` place tous
      les emplacements de chaque surface à témoin dans le volet et lit leurs hauteurs deux fois
      (11 surfaces stables ; rouge sur ce panneau avec l'ancien style). ⏳ Les zones proposées sont des BOÎTES (le contour du
      masque n'entre pas dans la couche de corrections) ; SAM 3.1 et d'autres moteurs de suivi
      à explorer (décision de Fabien).
      ✅ *2026-11-16 — décisions de Fabien* : la portée « toute la séquence » reste le défaut
      sur une vidéo ; « il faut les versions » ; le suivi par le module de SAM3 est retenu
      (SAM 3.1 et d'autres modèles à explorer ensuite). **Les versions** : une correction
      ENREGISTRÉE d'un champ de DONNÉE laisse désormais une révision « corrigé à la main » qui
      GARDE la valeur écrite (`surface_views._version_of_data`, `revisions.keep_values` —
      `WAMA_COLLABORATION §7.2`) ; la brique « Versions » (`revision_history`), posée sur les
      deux pages, la reprend — un geste d'édition annulable. Une page à enregistrement
      automatique n'en garde une qu'à « Terminer ». **Le transport** de la page vidéo tire les
      options du commun livrées la veille (pas d'une image, curseur de position, volume,
      position gardée). Joué au navigateur : `common.axis_follow`, 56 gestes sur six surfaces ;
    - **éprouvé** : 10 tests (`tests_surfaces`, dont la contre-épreuve de parité) ; smoke
      navigateur (serveur éphémère WSL) : tracé, annuler/rétablir, déplacement d'un panneau,
      disposition gardée, 0 erreur console — il a révélé que le focus clavier ne tient pas dans
      une grille gridstack (raccourcis écoutés sur le document) ; live : file 200, 3 boutons
      actifs (images détectées), 27 grisés.
    - ⚠ **Vocabulaire** : le paramètre `<surface>` des routes `api/partage/<surface>/…` désigne la
      clé du registre d'aperçu (une app), PAS une surface au sens de `§10.6` — les routes neuves
      disent `<app>`.
    - ⏳ **Restes** : l'éditeur de diagramme du Studio (palette `ui_bricks`) ; ~~la page catalogue
      des briques~~ ✅ 2026-10-16 (`/common/ui-bricks/`, `ui_bricks_view` : ce que chaque brique
      lit et produit, les surfaces qui la composent, lu de `surfaces.py` à chaque affichage ;
      menu du compte + carte du registre) — ✅ **2026-10-18, décisions de Fabien** (⚠ les deux
      familles sont revues le 2026-10-19 : TROIS NIVEAUX, ci-dessous) : DEUX familles,
      les briques CONSTITUTIVES et les composants SYSTÈME (le commun de l'interface), ceux-ci LUS du
      domaine « UI générée » du registre des mécanismes (`mecanismes.UI_DOMAIN`, jamais une seconde
      liste), « utilisé par » = l'adoption MESURÉE par la grille (`app_registry.measured_adoption`,
      le rapport que lit `/apps/` — pas le balayage du dépôt, trop coûteux pour une page) ; registre
      RANGÉ pour cela (12 composants d'interface entrés dans le domaine, 4 pièces sans rien de
      visible sorties vers « Données & infrastructure ») ; une VIGNETTE par brique constitutive,
      agrandie au clic dans la visionneuse commune (sa surcouche « galerie sans élément ») et
      reprise au volet par l'inspecteur de registre — capturée par le scénario nocturne
      `common.ui_bricks_capture` (`ui_smoke_surfaces`, le 1ᵉʳ qui ouvre les surfaces) sur un
      élément TÉMOIN que chaque surface DÉCLARE (`Surface.witness`, une donnée : au manifeste pour
      une app générée, `WAMA_MANIFEST_SPEC`), contenus par `ui_smoke.witness_sample` ; vignettes
      sous `staticfiles/ui_bricks/`, non versionnées. Mesuré : 3 surfaces ouvertes, 8/8 briques.
      ~~Vignettes des composants SYSTÈME~~ (caduc le 2026-10-19 : un mécanisme n'a pas de vignette,
      ci-dessous) ; « Versions » capturée vide (le témoin n'a pas de révision gardée) ;
      le domaine « Qualité & auto-amélioration » porte encore des fonctionnalités qui n'en sont pas
      (mémoire, MCP, modèles distants, calendrier, partage…), rangement non fait ;
      la disposition côté serveur (aujourd'hui stockage local du navigateur) ; la
      vidéo (axe commun) ; l'évaluation dans l'anonymizer (corrections = vérité terrain, WIDER
      FACE val, `WAMA_APPRENTISSAGE §8bis`) ; porter vers ces briques les pilotes en attente
      (YuE2, retouche Imager).
    - ✅ **TROIS NIVEAUX — 2026-10-19, décision de Fabien** (*« un mécanisme comme les boutons
      d'actions n'est pas un tout, mais la partie d'un tout, et le tout qui serait une brique UI
      réutilisable ajustable serait la file d'attente »*). La famille « Système » du 18/10 mettait
      au même rang des PIÈCES et des TOUTS — contre l'arbitrage du 2026-08-19 (`mecanismes.py`, en
      tête du registre : *« un plugin pourra réutiliser des mécanismes ; il n'en est pas une
      espèce »*) ; `WAMA_DATA_WORLD.md §4.6` écrivait même « widgets = briques UI = mécanismes ».
      | niveau | qui le manipule | ce qui le distingue | sa mesure |
      |---|---|---|---|
      | **mécanisme** — une pièce | le développeur | s'importe et s'appelle ; n'a pas de sens seul pour l'utilisateur | l'ADOPTION (grille) |
      | **brique** — un tout | l'utilisateur, le Studio | se pose sur une page, lit une donnée déclarée, a ses options, vaut dans tous les mondes | la COMPATIBILITÉ (ce qu'elle lit, ce qu'elle produit) |
      | **page** — une composition | déclarée (⏳ une page d'app s'écrit encore par gabarit) | un assemblage de briques — ce que `§13` appelait archétypes, non figés depuis le 10/10 (page d'app = card d'entrée + file + volet ; surface d'édition) | — |

      Une brique est COMPOSÉE de mécanismes, et cela ne se redéclare pas : ce sont ceux qui tiennent
      ce qu'elle charge (`requires`) et ceux que son script consomme, par la détection même du
      balayage d'adoption (`mecanismes_scan.consumers`) — un fichier appartenant à UN mécanisme
      (règle du 2026-09-15). Conséquences : le catalogue des briques ne montre
      que des briques, chacune avec ce qui la compose ; les mécanismes restent sur leur carte
      (`WAMA_MECANISMES.md`) ; un mécanisme n'a pas de vignette — il se voit dans sa brique ; un
      SOCLE de mécanismes présents partout (thèmes, poignées des volets, gestes tactiles, toasts)
      n'appartient à aucune brique et ne prétend pas en être une. Premiers touts à déclarer : la
      file, la card d'entrée, l'inspecteur, la visionneuse. ⚠ **La FILE n'est pas encore un tout
      dans le code** : chaque app écrit la même composition à la main (barre de file, conteneur,
      boucle `_queue_entry`, état vide) *(constat corrigé le 2026-11-19 : la file est une pièce
      commune depuis le 2026-10-20 — `common/_queue.html`, incluse `converter/index.html:358` ; la
      citation `:385-424` était devenue hors du fichier)* ; la card d'entrée, le
      volet et la visionneuse sont, eux, déjà des pièces uniques.
      ✅ **Décidé le même jour (Fabien)** : (1) une brique de PAGE déclare le GABARIT qui la monte
      dans une page, à la place d'un script de surface — le catalogue dit où elle se monte, et
      « utilisée par » vient de l'adoption mesurée de ce gabarit ; (2) la FILE devient d'abord une
      pièce unique — un gabarit commun (barre de file, conteneur, entrées, état vide) porté aux dix
      apps et au générateur, sans exception — avant d'être déclarée ; la card d'entrée, l'inspecteur
      et la visionneuse se déclarent tout de suite.
      ✅ **Ce que LISENT ces briques — tranché le 19/10 (Fabien, sur revérification)** : pas de
      type `element` dans `DataType`. `DataType` nomme les DONNÉES qui
      circulent par les ports du monde Data (`TypedFrame`, `is_compatible`) ; l'item B du plan de
      compatibilité est clos PAR LA NÉGATIVE (17/09, `§S2bis.6bis` : pas d'axe commun de
      vocabulaire) ; et un élément ne CIRCULE jamais — entre apps, c'est un FICHIER (`send_to` :
      `result_file`), et les ports du Studio parlent natures et jeton `prompt` (`studio_node_ports`). Ce qu'une brique de page lit
      est déjà déclaré par l'app qui la monte : ses ports d'entrée (card d'entrée), son pipeline
      (file), sa spec de détail (inspecteur), les natures de ses faces (visionneuse).
      ✅ **Étape 3, livrée le 19→20/10 — trois briques de PAGE** (`surfaces.py`) : `entry_card`
      (card d'entrée), `inspector_panel` (inspecteur), `media_viewer` (visionneuse). Deux champs de
      `UIBrick` : `mount`, le fichier par lequel une page la monte — le gabarit inclus
      (`_new_item_card_v4.html`, `_inspector_actions.html`), ou le script que la page de base charge
      pour toutes quand la brique n'a pas de gabarit à elle (la visionneuse) — et `declarations`, ce
      qu'elle lit dans le vocabulaire FERMÉ des manifestes : `app.<facette>` (`APP_FACETS`) ou un autre
      kind de l'app (`pipeline`) ; `consumes` reste vide (rien ne circule jusqu'à elle). « Utilisée
      par » = `UIBrick.adoption`, l'adoption mesurée du mécanisme qui tient le fichier de montage
      (`measured_adoption`, que R153 avait gardé pour cela) — 10/10 pour les trois au relevé du
      19/10. Une surface ne pose jamais une brique de page (`register_surface` et `surfaces_gen`
      la refusent). Au passage : la composition se lit du CODE, sans sa prose
      (`mecanismes_scan.code_only`) — la visionneuse comptait 4 « pièces » sur 8 tirées de
      commentaires (le sélecteur de médias qui l'APPELLE, l'inspecteur dont elle a repris des
      fonctions, les scripts de la file qu'un commentaire compare) ; en contrepartie « Texte en sections » et « Actions de la surface » ne montrent plus
      l'historique, qu'elles atteignent par le contexte de la surface (`ctx.history`) et que seul
      un commentaire leur rattachait. Le balayage d'adoption compte encore la prose (en changer
      déplacerait tous les comptes de la carte : décision à part). Et le balayage lit désormais un
      module de PREMIER NIVEAU (ex-`vector_service.py`, déclaré le même soir ; `wama/common/vectors/service.py` depuis le 2026-10-28) au lieu de planter.
      Gardes : `tests_ui_bricks_page.PageBrickTest` (5), `tests_mecanismes_scan.CodeOnlyTest` (3)
      et le module de premier niveau — contre-épreuves rouges.
      Revérification du 20/10 : `code_only` était une SECONDE lecture du code sans sa prose, à côté
      de celle de la grille (`conformity_checker._sans_commentaires`). Il n'y en a plus qu'une :
      la grille appelle `code_only`, qui garde les positions (la grille cite `fichier:ligne`) et
      sa règle du `#` pour le Python — `tokenize`, essayé, garde les docstrings et faisait citer à
      la grille une consigne écrite DANS une docstring. Mesuré sur les 22 apps : 2262 résultats,
      états et preuves identiques ; compositions des 11 briques identiques. `CodeOnlyTest` (5).
      ✅ **La FILE, pièce unique — 2026-10-20** (point (2) ci-dessus) : `common/_queue.html` —
      barre, conteneur, entrées, état vide — inclus par les dix apps (douze files : une par
      domaine chez l'imager et l'enhancer) et écrit par le générateur, sans exception. Ce qu'une
      page passait, la pièce le DÉRIVE (`wama_actions.queue_context`) : les trois routes de la
      barre sous leurs orthographes admises (`urls_gen.ROUTE_ALIASES`, qui gagne
      `download_all_media` pour l'anonymizer), préfixées par le domaine qui a ses routes, bornées
      par `?domain=` quand deux domaines les partagent ; l'URL du ZIP de chaque lot ; les ids des
      boutons (`<queue_id>-start-all`…) ; l'icône de l'état vide (domaine, sinon app). Trouvé en
      portant : les deux files de l'enhancer passaient `download_url=batch_dl_url` sans jamais le
      poser — leurs lots n'avaient AUCUN bouton ZIP (le piège du 25/08, encore ouvert là). L'état
      vide était écrit deux fois par app, gabarit ET JS, en cinq idiomes : il est TOUJOURS rendu
      par la pièce et basculé par `wama-queue.js` (`[data-wama-queue]`, l'idiome du composer) ;
      `WamaApp.emptyState`, sans appelant, est retiré. Brique de page `queue` (`surfaces.py`),
      `mount` = la pièce, annexe de `queue_front` : « utilisée par » = les critères de ce
      mécanisme, dont le nouveau `queue_piece` (10/10). Les sept critères qui lisaient une PIÈCE de
      la file dans les fichiers de l'app (`queue_entry`, `queue_toolbar`, `batch_card_common`,
      `queue_actions_common`, `eta_batch`, `layout`, `queue_piece`) acceptent l'inclusion — `layout`
      était tombé à faux 10/10 avant de la lire. Mesuré sur les 22 apps : seul `queue_piece` change
      d'état chez les apps réelles. ⚠ Limite connue : la COMPOSITION lue de la brique s'arrête à
      `queue_front` + `queue_entry` — la manipulation directe (un tag de gabarit, pas un fichier
      nommé) et le registre d'outils (derrière la façade de barre, règle du 17/10) n'y figurent pas.
      Les jumelles gardent leur composition figée jusqu'à leur régénération. Gardes :
      `tests_queue_piece` (14) — contre-épreuves rouges.
      Revérification du 20/10 (après relance : les dix pages servies rendent la pièce, la brique
      « File » montée par elle et utilisée par les dix apps) — deux recopies ramenées. ① TROIS
      résolveurs de « la route qu'une app sert pour un geste conventionnel » bouclaient chacun sur
      `reverse` : `tool_api._route_dispo`, `queue_context` et `queue_dnd_attrs` ; il n'y en a plus
      qu'un, `urls_gen.served_route` (pendant d'exécution de `resolve_route`, qui lit un
      manifeste). ② La pièce calculait l'URL du ZIP de lot et la passait à la card mère, qui dérive
      déjà toutes les autres URLs de lot : elle la dérive désormais aussi (`_batch_card.html`,
      `download_url` passé reste prioritaire). Et une garde pour les deux déclarations d'un même
      fait — le `?domain=` se lit dans `app_modes`, la vue ne l'accepte que pour les domaines
      donnés à `make_progress_views` : chaque ⬇ borné est APPELÉ (`BoundedDownloadIsAcceptedTest`).
      `tests_queue_piece` (17).
  - ✅ **2ᵉ SURFACE — 2026-10-13, la page d'édition du FOND du Writer** (décisions de Fabien le
    jour même ; `ROADMAP §21.5` étape 1) :
    - **un champ FICHIER s'édite comme TEXTE**, nature DÉDUITE du type du champ
      (`Surface.text_value`) — validation (`validate_text`), disponibilité (« lancer d'abord
      « Rédaction » », lue du pipeline) et écriture communes : une app n'a rien à écrire. C'est le
      fonctionnement du synthesizer (le texte saisi devient le fichier de travail de la card). On
      écrit **dans** le fichier média, EN PLACE quand la card le possède seule — la ligne
      d'exécution du process producteur le désigne toujours, son empreinte change, l'aval passe
      `STALE` (`output_fingerprint`) ; sinon un NOUVEAU fichier, que ses lignes désignent à la
      place. Chaque enregistrement qui change le texte laisse une révision « corrigé à la main »
      (`ItemRevision.ORIGIN_MANUAL`, marche 8a) ;
    - **déclarée au manifeste, générée** (règle D5, `§10.5`) : facette `surfaces`
      (`WAMA_MANIFEST_SPEC`), gabarit `codegen/surfaces_gen` (refuse un champ qui n'est pas un
      fichier produit par un process : une validation en Python ne se génère pas), cible
      `app_sandbox substitute <label> surfaces`, ✎ sur la card générée (`templates_gen`) ;
    - **deux briques universelles** : `text_sections` (le Markdown découpé à ses titres sans
      perdre un caractère ; `contenteditable` et non `<textarea>`, pour que Ctrl+Z soit
      l'historique COMMUN — `wama-history.js` laisse un champ de formulaire à sa pile native ;
      rafale de frappe = un cran, `ctx.edit(fn, {burst: true})`) et `html_preview` (cadre
      `<iframe sandbox>` sans permission, règle de l'inspecteur ; dit périmé / en cours / refait
      d'après l'état du process, `data/?only=state`) ;
    - **portés au NOYAU, donc à toutes les surfaces** : refus 409 d'un enregistrement préparé sur
      un état périmé et verrou doux (`WAMA_COLLABORATION §2`), suivi du process rejoué après
      « Appliquer » ; l'aide des gestes est DÉCLARÉE par chaque brique (`help`) — celle de l'image
      était écrite en dur dans la brique d'actions, fausse sur une page de texte ;
    - **éprouvé** : 21 tests (`tests_surfaces`, dont 11 neufs), smoke navigateur des deux surfaces sur serveur
      éphémère (frappe, Ctrl+Z / Ctrl+Maj+Z communs, glisser dans le texte sans déplacer la
      brique, enregistrement en place, `layout` `STALE`, révision manuelle, 0 erreur console).
    - ⏳ **Restes** : générer un paragraphe du fond et refaire la forme PAR PROMPT (étape 2, des
      process déclarés) ; extraire la facette des apps existantes ; clic dans l'aperçu → section
      (cadre isolé : des ancres posées par `layout`) ; un HTML rendu SANS `<meta charset>` est
      servi sans jeu de caractères (accents cassés — vu sur un témoin au smoke).
    - ✅ **VERSIONS GARDÉES — 2026-10-13 (soir)**, retours de Fabien sur le live (« je ne peux
      pas revenir à la version précédente ? ») : le fond s'écrivait EN PLACE et la révision ne
      gardait que son empreinte. Marche 8a reste 2 (`WAMA_COLLABORATION §7.2`), pour le Writer
      seul (*« on teste sur lui avant de porter au commun »*), V3 = 20 + publiées : facette
      `processing.revisions`, `KeptOutputsMixin` + `revisions.keep_outputs` + liste déclarée à la
      rétention (la forme de `native_outputs`) ; brique de surface `revision_history` (reprendre =
      un geste d'édition annulable, l'enregistrement fait une révision nouvelle).
    - ✅ **DÉFAUT DE CHAÎNE corrigé au passage** : `substitute <app née> models` rendait le modèle
      depuis la facette `data` INTROSPECTÉE — rien de ce que le manifeste gagne n'atteignait le
      modèle (le mixin), la glu du modèle était perdue (`filename`, `__str__`, libellés du lot)
      et les `related_name` re-suffixés (`…_writer_01_writer_01`, une migration de plus par
      passage). Une app née d'un manifeste rend désormais son modèle comme à sa CRÉATION
      (squelette A5, `app_sandbox.render_payload`) ; mesuré : `models.py` régénéré IDENTIQUE,
      aucune migration. Tenu par `tests_codegen_from_scratch`.
    - ✅ **MISE EN FORME AJUSTÉE — la glu `layout` régénérée PAR LE RÔLE** (D5 ; décision de
      Fabien : la quantité de modifications définit l'ajustement, `ROADMAP §21.5`). Briques
      `document_layout` (`common/utils/document_sections.py`) montrées au rôle `codegen` pour le
      SEUL process qu'une surface rejoue (déclencheur `surface_rerun`, facette `surfaces` dans la
      matière). La 1ʳᵉ glu générée a montré deux défauts d'OUTIL — *chaque défaut vu en relisant
      la glu est un défaut de l'outil* (leçon du 01/10) : elle lisait des attributs inexistants des
      objets que rendaient les briques (`basis.text`, `plan.kind` : le rôle ne voit que les
      FONCTIONS montrées) → API ÉTROITE, `adjust_layout` rend du HTML ou None ; elle appelait
      `process_prompt_for` sans l'importer (`NameError` au premier lancement, aucun contrôle) →
      contrôle neuf `undefined_names` (une portée par glu, noms du fichier mince admis ; mesuré
      sans faux positif sur les glues réelles du Writer, du converter, du reader et du composer).
      Deux autres défauts d'OUTIL au tirage suivant, demandé pour `document_kind` : le contrôle
      des réglages surveillés ne voyait pas `getattr(item, 'champ')` (deux tours de réparation
      contre un faux avertissement) → lecture par `getattr` comptée ; et sur la seule règle
      `full_layout_instruction`, deux glus de suite N'ENVOYAIENT PAS LE FOND au modèle → brique
      `full_layout_messages` (fond, nature, langue, consigne), jumelle de
      `section_relayout_messages`. **Glu appliquée le 2026-10-13 sur GO de Fabien** par la chaîne
      (`substitute writer_01 tasks` puis `glue` des deux process ; fichier identique à l'octet au
      rendu à blanc) ; banc hors application : bout de phrase 0 appel, section 1, forme changée →
      tout refait avec le fond et sa nature dans les messages.
  - ✅ **SURFACES DU READER — 2026-11-08, une page d'édition PAR NATURE de ce que la card a lu**
    (demande de Fabien : *« la page d'édition texte / partition / autre à venir »*, universelle) :
    `wama/reader/surfaces.py` — `reader.score` (« Éditer la partition » : `score_view`, la source
    ABC en `text_sections`, `surface_actions`, `revision_history` ; versions gardées par
    `keep_outputs('reader', fields=('score_file',))` et `KeptOutputsMixin`, déclarées à la
    rétention) et `reader.text` (« Corriger le texte » : `text_sections` sur le champ TEXTE
    `result_text`, validé par `validate_text` ; l'analyse, qui surveille `result_text`, passe
    périmée — `reruns='analyze'`). Chaque page s'ouvre selon ce que la card a produit
    (`available`). Aucune brique neuve ; ⏳ le SCAN à côté de la gravure (aucune brique ne montre
    une image en lecture seule) et l'écoute (abcjs est vendorisé sans synthétiseur).
  - ✅ **3ᵉ SURFACE — 2026-10-15, la PARTITION du composer, et l'AXE COMMUN né** (demande de
    Fabien : *« visualiser la partition et pouvoir l'éditer avec undo et la gestion des versions,
    avec le transport média commun […] lire la partition synchronisée à l'audio et une coloration
    des notes jouées »*). C'est le « consommateur pilote YuE2 » de l'élargissement du 01/10.
    - **déclarée, pas écrite** : `wama/composer/surfaces.py` (surface `score`), bouton ✎ de la card
      par `{% surface_button %}` ; cinq briques, toutes universelles : `score_view` + `media_transport`
      (neuves), `text_sections` (la source ABC — même brique que le fond du Writer, titre par
      emplacement `options.title`), `revision_history`, `surface_actions`.
    - **champs ALTERNATIFS** (au noyau, `Surface.edits` en tuple, `Surface.edited(item)`) : la
      partition est la sortie de `plan` OU d'`extract_score`, process exclusifs par `applies` ; la
      page édite celle qui est remplie. Mesuré sur la base : les 4 partitions existantes sont des
      partitions EXTRAITES (SheetSage2) — sans cela la page n'aurait rien ouvert. `available` est
      jugé AVANT la règle commune (un modèle sans partition le dit : « compose sans partition »).
    - **l'AXE** (`common/js/wama-axis.js`, mécanisme `media_axis`) — le premier objet axe de WAMA :
      commandes (lecture, pause, aller, sauts, vitesse signée, shuttle), abonnés, un média attaché
      HORLOGE en avant, lecture arrière silencieuse par l'axe, clavier du magnéto (Espace, ←/→,
      Début/Fin, J/K/L par `WamaShuttle`). `ctx.axis()` le partage dans la surface. Le transport
      PILOTE l'axe ; la partition s'y ABONNE ; ils ne se parlent pas (`§5bis`). Le lecteur commun
      fournit l'onde (pics serveur au-delà de 30 Mo, `preview_utils.server_peaks`, nouveaux
      `media` du `data/` des surfaces) — aucun lecteur réécrit. **Contrainte du 19/08 tenue** : ni
      l'éditeur du transcriber ni le cam_analyzer ne sont portés ; de la matrice de parité, l'axe
      couvre lecture exclusive, vitesse, shuttle + arrière silencieux, Espace / ←→ / saut déclaré,
      format et lecture du temps ; **restent** le pas image fps-aware, N médias + dérive + décalage,
      la position persistée, les vues fenêtrées (onde zoomable, carte de chaleur, minimap, segments).
    - **la partition** (`score_view`, règles sans DOM dans `common/js/wama-score.js`) : gravure
      **abcjs 6.4.4** (MIT, build `basic`, vendorisé par `tools/update_vendors.sh`) ; la note JOUÉE
      de CHAQUE voix se colore (une longue note d'une voix reste allumée pendant que l'autre
      avance) ; défilement ; clic sur une note = aller ; glisser = transposer d'un degré par cran
      (altération écrite retirée : la note suit l'armure ; accord en bloc) — un cran d'historique ;
      ~~« Caler sur le média » étire le tempo écrit (`Q:`) sur la durée de l'audio~~ → remplacé le
      2026-10-16 par le calage temps par temps (point suivant).
    - ✅ **2026-10-16 — retours de Fabien sur la page vivante (#754, une partition extraite)** :
      *« Les partitions des instruments ne s'affichent pas. L'anacrouse n'est pas synchronisée
      avec l'audio. C'est le temps de la partition qui doit guider »* (« apoggiature » dans le
      message, précisé : l'anacrouse).
      - **Mesuré avant d'écrire** : abcjs compte juste le temps ÉCRIT (79 mesures × 2,727 s à
        `Q:1/4=88` = 215,4 s), mais l'audio est joué à **89,1** temps par minute, stable (librosa,
        rendu ET source), et commence à 0,8 s : le tempo écrit est un ARRONDI, caler par lui fait
        dériver d'≈ 2,5 s en fin de morceau et rate l'anacrouse. « Caler sur le média » (un étirement
        global) ne règle pas le début.
      - **Le temps de la partition guide** : chaque temps ÉCRIT n est calé sur le temps JOUÉ n + k de
        l'audio, au prorata entre deux. La grille des temps joués et leurs hauteurs (chroma par
        temps) viennent d'une brique COMMUNE `common/utils/audio_rhythm.py` (mécanisme
        `audio_rhythm` ; décodage par `audio_decode`, cache par fichier et date, ~1,5 s pour 3 min
        une fois le fichier lu), servie à part (`data/?only=rhythm&role=…`) pour que la page ne
        l'attende pas. Le décalage k se choisit côté navigateur (`WamaScore.align`, sur la
        partition GRAVÉE, hauteurs MIDI d'abcjs) : celui où les notes écrites sonnent le mieux,
        moyenne prise sur TOUTES les notes et, à égalité, le plus petit — une chanson se répète, un
        refrain plus loin sonne pareil. Une grille trouvée au double ou à la moitié du tempo écrit
        est repliée. Mesuré sur les cards réelles : #754 décalage −2 (anacrouse à 1,49 s ; elle
        était placée à 2,05 s), #755/#756 −3, #343 0 (grille au double tempo, repliée) ; le meilleur
        décalage dépasse chaque fois nettement ses voisins (0,46 / 0,41 ; 0,52 / 0,45). Décocher
        « Calée sur les temps joués » rend le tempo écrit seul. ⚠ Le calage ne se juge vraiment qu'à
        l'oreille : à confirmer par Fabien.
        🔄 **REMPLACÉ le 2026-11-15 — le calage ne se devine plus, il se LIT** (Fabien : « la 1ʳᵉ note
        jouée n'est pas synchronisée […] et le midi ne semble pas synchronisé correctement »).
        Mesuré sur ses cards (pistes séparées de « Plus d'eau », #1516), en lecture seule : le calage
        deviné se trompait de **6 à 16 s** sur les huit partitions, décalage retenu au bord de sa
        plage (±16 temps), ressemblance 0,34 à 0,48 ; la partition complète d'une voix séparée
        commençait à la voix (24,5 s), l'intro perdue ; le MIDI partait de 0 ; le `Q:` de la complète
        était faux (89 pour 90,1 : la médiane d'intervalles arrondis à la trame de 23 ms, 105 × 28 et
        211 × 29 trames). Livré :
        (a) les **REPÈRES** (`common/utils/score_timing.py`, mécanisme `score_timing`) : un couple
        « ms écrit : s d'audio » par barre, sur une ligne `% wama-sync:` de l'en-tête ABC, écrits par
        le moteur qui note — `midi_score` (de ses temps joués ou de la grille du MIDI) et SheetSage2
        (ses temps DATÉS, chaque mesure à sa longueur écrite lue dans l'ABC : la 1ʳᵉ et la dernière
        complétées de silence, `M:1/4`/`M:3/4` en cours de morceau suivis — validé sur deux sorties
        réelles : 84 et 86 mesures, chaque mesure entre 0,99 et 1,017 fois sa durée écrite) ; lus par
        la page (`WamaScore.syncOf`/`timeMap`) ;
        (b) l'**intro écrite** en mesures de silence (`midi_to_abc`, à moins d'une mesure près) et la
        **lecture MIDI sur les repères** (`WamaMidiPlayer.retimed` : un tempo par mesure ; `start` =
        décalage du suiveur sur l'axe, `brick-media-transport`) — passer de l'audio au MIDI ne déplace
        rien ; abcjs, qui ne lit pas un MIDI, n'est pas proposé pour une partition calée ;
        (c) une partition FOURNIE, sans repères : sa 1ʳᵉ et sa dernière note sur la 1ʳᵉ et la dernière
        attaque de l'audio (`WamaScore.anchorPairs`, `audio_rhythm.attacks`).
        Au passage : le tempo des temps joués est ajusté sur leurs RANGS (`audio_rhythm.beat_ranks`,
        de proche en proche, un temps manqué compte double — `beat_period`), lu aussi par
        `robust_tempo` de MuScriptor ; une piste séparée prend la pulsation de son MÉLANGE
        (`derived_cards.origin_of`) ; les paroles sous les notes lisent les repères. Retrait :
        `WamaScore.align` et la chroma (`REMOVAL_LEDGER R237`). ⏳ Les partitions d'avant n'ont pas de
        repères : se calent sur les attaques tant que « Partition extraite / complète » n'est pas
        relancée.
      - **Instruments — décision de Fabien** : SheetSage2 ne sait extraire que deux mélodies
        (`Vocal`, `Ins`) et des accords, pas une partie par instrument ; et le composer lui
        demandait la MÉLODIE SEULE (`melody_only=True`, chaîne du cover de la doc du moteur), donc
        sans accords. Désormais l'extraction est **complète** (accords compris, montrés et
        éditables ; repli sur la mélodie seule si la notation complète échoue) et le **rendu** n'en
        reçoit que la mélodie (`yue2_3b_backend.melody_only_abc`, une copie jetable) : YuE2 reste
        en `cot="melody"` pour un cover, comme avant. ⚠ Les cards extraites avant le 16/10 n'ont pas
        d'accords : rejouer leur process « Partition extraite » — l'empreinte de la partition change,
        le rendu passera périmé alors que la mélodie qu'il joue est la même.
      - **noyau** : « Appliquer » émet `redone` quand le process rejoué et son aval ont réussi ; le
        transport recharge son audio et la partition redemande sa grille sur ce SEUL signal (la
        règle était écrite dans le transport).
    - ✅ **2026-10-16 — la PARTITION COMPLÈTE (une partie par instrument), décisions de Fabien** :
      process OPTIONNEL à côté d'`extract_score` (pas à sa place), licences NC acceptées, notation
      par une brique maison ; veille et choix du moteur : `PROSPECTION_PIPELINE §Session du
      2026-10-16`.
      - **chaîne** : process `parts` du composer (`ProcessSpec(degree=OPTIONAL, toggle=
        'extract_parts', available=…, depends_on=('output',))`) — il lit le morceau FINAL, jamais
        donné au rendu ; son modèle n'est pas celui de la card mais la tâche NEUVE `audio-to-midi`
        (`ModelTask.AUDIO_TO_MIDI`, contrat `MidiExtractionBackend` déclaré à
        `backend_inventory.TASK_CONTRACTS`), tirée par `select_model_id` et déchargée aussitôt (la
        règle d'`extract_score`, factorisée dans `composer/utils/model_choice.model_for_task`).
        Moteur : MuScriptor large (`muscriptor_backend.py`, librairies par la route `library`, sans
        dépendances), qui rend un MIDI ; la NOTATION est la brique commune `common/utils/midi_score.py`
        (mécanisme `midi_score`) : voix par instrument en français, clavier sur deux portées,
        batterie en portée de percussion, sur la métrique du MIDI si le moteur en a trouvé une, sinon
        sur les temps JOUÉS de l'audio (`audio_rhythm`), anacrouse reculée d'une mesure entière.
      - **page** : 2ᵉ brique `score_view` en LECTURE SEULE sous la mélodie (`options.role='parts'`),
        même axe, mêmes notes colorées ; `Surface.texts` (rôles lus en texte, ni URL ni grille de
        temps) ; une card sans partition complète dit comment l'obtenir. ✅ **2026-10-22 (demande de
        Fabien : « une seule UI […] la partition complète dans une demi-fenêtre sera illisible »)** :
        UNE vue `score_view` sur toute la largeur, `options.versions` = la réduite (éditée) et la
        complète (rôle `parts`, lue) — un choix « Partition » dans sa poignée, le geste de la version
        écoutée du transport ; versions et actions passent au volet (`zone='panel'`, comme le
        transcriber). ✅ **Même jour, suite (Fabien : « pourquoi la complète se lit seulement ? »
        ; hauteur ET rythme ; export)** : (1) une surface édite un champ de plus,
        `Surface.also_edits` — `ctx.retarget(champ)` côté page, `field` sur les routes `data`,
        `save`, `revisions` (un champ non déclaré : 400 ; un fichier vide ne se crée pas d'ici) ;
        « Appliquer » n'enregistre que pour un tel champ (le process rejoué lit le principal) ; la
        complète du composer a ses versions gardées. (2) LE CLAVIER de `score_view` : clic = choisir
        la note, ↑ ↓ un degré, ← → un pas dans le temps, + − un pas de durée, la MESURE gardant sa
        durée (`WamaScore.retime` : la voisine chevauchée raccourcit — un silence peut disparaître,
        une note jamais —, le vide va à la note précédente vers la droite, à un silence sinon ;
        triolet, pointé `>`, agrément : refusé, la source ABC reste le recours) ; touches lues en
        CAPTURE (les notes glissables d'abcjs écoutent ↑ ↓ elles-mêmes). (3) EXPORTER la partition
        montrée : MIDI (`ABCJS.synth.getMidiFile`), PDF (impression de la gravure, un SVG par
        système), ABC — côté page : aucune librairie serveur ne lit l'ABC, et `export_formats` sert
        le résultat de la card (l'audio), pas une partition en cours d'édition. ⏳ MusicXML
        (librairie à faire entrer par la route `library`). ✅ **PAS FORCÉ (proposé par Fabien,
        fait le même jour)** : une SURCHARGE du pas automatique — un choix « Pas » dans la poignée
        (auto, ronde, blanche, noire, croche, double, triple croche) et les chiffres, à la
        convention de MuseScore (vers qui on exporte), où le chiffre monte avec la durée — 2 triple,
        3 double, 4 croche, 5 noire, 6 blanche, 7 ronde, 0 = auto — plutôt que 1/2/4/8/16 (deux
        touches pour 16) ; l'automatique reste le défaut, le dernier pas est gardé par le
        navigateur du lecteur. `WamaScore.retime(…, pas)` en fraction de ronde, ramenée à l'unité
        `L:` en vigueur (`unitAt`) ; plus fin que l'écrit, des durées fractionnaires (`A/2`) ; un
        silence plus court que le pas ne le cède pas (refus dit).
        ✅ **2026-11-08 — LA PARTITION SE LIT EN MIDI (décisions de Fabien, détail et mesures :
        `PROSPECTION_PIPELINE.md §Session du 2026-11-08`)** : le noyau des surfaces gagne
        `ctx.addSource` — une lecture rendue dans la page devient une version du transport commun —,
        le menu « Exporter » gagne « Audio WAV — <banque> » (route `…/audio/`, FluidSynth), et le
        MIDI d'une partition n'a qu'UNE écriture, `WamaMidiPlayer.midiBytes` (mécanisme `midi_reading`).
        ✅ 2026-11-10 : côté serveur aussi, `midi_render.abc_to_midi` exécute ces scripts sous V8 ; la
        phrase « aucune librairie serveur ne lit l'ABC » ci-dessus date d'avant.
        ✅ 2026-11-10 : une partition fournie en MIDI ou MusicXML s'ouvre par sa vue ABC, pour toute
        surface (`score_source.abc_view`, lue par `surface_views._file_text`) ; le fichier fourni
        n'est jamais réécrit, une correction va dans un `.abc` que le champ désigne ensuite.
        ✅ **2026-10-26 — ENTRÉE et SORTIE (décisions de Fabien : « la partition doit refléter
        l'audio d'entrée », « on propose les deux », « une partition importée est affichée à la
        place de celle d'un cover », réduction pour YuE2)** : la partition complète (`parts`) lit
        l'audio du COVER, comme la réduite — un nœud SANS amont du même pipeline, à côté
        d'`extract_score` (le graphe `depends_on` est la seule forme de branche, rien de parallèle
        n'est construit) ; n'a pas lieu sans cover ni avec une partition importée. La lecture du
        morceau PRODUIT est un process à part, « Partition du rendu » (`rendered_parts`, colonnes
        `extract_rendered_parts` / `rendered_parts_score`, migration composer 0026), branché sur le
        RENDU à côté de la Sortie (il lit `output_process.output_sources` : un changement de format
        ne le périme pas). La surface édite l'entrée — `reference_score` (importée) d'abord, puis
        planifiée / extraite — et montre la partition du rendu dans une SECONDE `score_view` lue,
        à placer à côté pour comparer. La face Entrée de la card montre l'audio du cover (spec de
        détail `source_file`, elle était vide). YuE2 ne suit que `Vocal`/`Ins` + accords : une
        partition fournie à N parties est ramenée à sa partie CHANTÉE (`yue2_3b_backend.
        lead_sheet_abc`, et pour un MIDI la partie nommée « voix » plutôt que la ligne du dessus).
        ✅ **2026-10-26 — deux défauts de la partition complète vus sur #880 (Fabien)** : ① la VOIX
        des premières mesures était écrite pour flûte, alors qu'aucune flûte ne joue : la passe de
        détection en entendait dans 2 tranches sur 43, et l'instrument était nommé au modèle. Un
        instrument n'est plus nommé que s'il sonne dans au moins 10 % des tranches
        (`muscriptor_backend.MIN_PRESENCE_SHARE`, en plus des deux tranches de
        `MIN_PRESENCE_CHUNKS`) ; ② l'ANACROUSE était perdue : sans tempo constant, la mesure 1
        partait du premier temps ENTENDU. Le suivi de Beat This! trouve pourtant les temps forts :
        le refus porte le premier (`first_downbeat`), `extract_midi` l'écrit dans le MIDI
        (`midi_score.mark_downbeat`, marqueur `downbeat=<s>`) et `midi_to_abc` cale la mesure 1 sur
        le temps joué le plus proche (`downbeat_of`) — les temps d'avant forment l'anacrouse.
        Gardes : `tests_midi_score` (part des tranches, mesure 1 sur le temps fort), contre-épreuves
        rouges. YuE2 ramené à la partie chantée : `tests_score_input` passe par `_score_abc`, ce que
        le moteur appelle (la revérification a trouvé que le test lisait la réduction seule).
      - **grille de temps** : MuScriptor refusait un tempo « non fixe » sur les rendus YuE2 — un temps
        manqué par le suivi décalait tous les rangs. `robust_tempo` re-numérote les temps, garde la
        phase dominante (première droite Theil-Sen : un bloc de contretemps en fin de morceau faisait
        pencher les moindres carrés, vu au test) : #754 passe à 88,12 bpm (écart 21 ms, 100 % des
        temps) ; #755/#756/#343 restent refusés (phase dominante < 60 %) et sont placés sur les temps
        joués.
      - **éprouvé** : `tests_midi_score` (9), `composer.tests_parts` (5), `tests_surfaces` (+1),
        contrats du pipeline ajustés ; huit contre-épreuves ROUGES ; smoke navigateur (témoin copié
        de #754 puis retiré) : 481 + 1 094 notes, 7 portées allumées sur la même mesure à 4,0 s,
        glisser une note de la partition complète n'écrit rien, 0 erreur console. Mesures GPU réelles
        (#754) : chargement 28 s, transcription 99-151 s pour 210 s d'audio, pic 9,77 Go.
      - **revérification du jour même** (`/reverif`) : trois écarts ramenés. (1) Une SECONDE lecture
        MIDI — `yue2_3b_backend._midi_events` lisait déjà le MIDI (par `mido`) et l'annonçait « à
        extraire dans `common/` au second consommateur » : la lecture est désormais COMMUNE
        (`midi_score.read_midi`), les deux l'emploient ; équivalence mesurée sur 60 MIDI écrits par
        le writer de MuScriptor (56 identiques, 4 écarts d'arrondi ou de décalage, ci-dessous).
        (2) Un DÉFAUT : `pretty_midi` 0.2.10 ne garde pas les marqueurs, le `getattr(pm,
        'markers', [])` rendait vide en silence — le décalage de mesure de MuScriptor n'était jamais
        retiré et la partition complète d'un morceau sans tempo constant sortait décalée (jusqu'à
        1,2 s) ; la lecture commune le lit. Au passage, une note re-frappée au tick où la précédente
        finit était perdue par l'ancienne règle d'appariement (celle de YuE2 aussi) : règle de
        pretty_midi reprise. (3) Le texte d'un fichier de surface se lisait à deux endroits
        (`_value_of`, `_text`) : un seul lecteur.
      - **les fichiers du modèle par la route (correction du soir, relevée par Fabien)** : le backend
        tirait lui-même le point de contrôle de Beat This! — les trois fichiers sont désormais
        DÉCLARÉS et installés par le pilote `files` (`PROSPECTION_PIPELINE §Session du 2026-10-16`,
        règle « librairies et modèles par la route » d'`AGENTS.md`).
      - ✅ **le choix MANUEL du modèle du process (2026-10-19)** : réglage `parts_model` (auto +
        manuel), patron des modèles de rôle du describer — select du catalogue borné par la tâche,
        montré quand la case l'active, tirage « auto » fait pour la card, modèle demandé à la route
        par la glu (`PROSPECTION_PIPELINE §Session du 2026-10-16`).
      - ⏳ **Reste** : les rendus à tempo variable sont placés en 4/4 sur les temps joués, sans
        temps forts.
    - **versions** : le composer est la 2ᵉ app à GARDER ses sorties (`KeptOutputsMixin`, migration
      `0021` additive appliquée avant le modèle, `keep_outputs('composer', 20, fields=SCORE_FIELDS)`
      — la PARTITION seule : `keep_outputs` accepte désormais les champs gardés, sinon chaque
      révision du rendu copiait l'audio (≈ 100 Mo) —, ligne de rétention). Défaut COMMUN corrigé au passage : la 1ʳᵉ correction d'une card produite AVANT
      que l'app ne garde ses sorties réécrivait l'original en place, sans retour →
      `revisions.ensure_kept` le garde d'abord (révision « produit par un traitement », son origine
      réelle) ; vaut pour le Writer aussi.
    - **« Appliquer »** suit désormais le process rejoué ET son aval (le `render` du composer est
      suivi du process `output`, qui écrit l'audio relu) ; le transport recharge alors le rendu.
    - **défaut d'INFRASTRUCTURE trouvé par le smoke** : un clic sur une note ramenait la lecture à
      0:00 — `/media/` répondait `200` sans morceaux, sur le 8011 comme sur le gunicorn vivant, donc
      aucun lecteur de WAMA ne pouvait aller au-delà du déjà-téléchargé d'un long média. La règle
      `Range` existait UNE fois, dans `cam_analyzer.views.stream_video` : extraite en brique
      `common/utils/ranged_response.py` (mécanisme `ranged_response`), elle sert `/media/` et le cam
      la consomme (`CAM_ANALYZER_CHANGELOG` 2026-10-15, `REMOVAL_LEDGER R132`). ⚠ Le service de
      `/media/` ne change qu'au rechargement de gunicorn.
    - **éprouvé** : `tests_surfaces` (+13 : règles de partition et d'axe sous V8, surface du
      composer de bout en bout, partition seule gardée) et `tests_ranged_response` (5) ; deux
      contrats existants ajustés à la mesure (`tests_kept_revision_outputs` : l'original est
      désormais la 1ʳᵉ version ; `tests_card_listed_files` comparait une liste TRIÉE à l'ordre de
      création — invisible tant qu'une app n'avait qu'une liste) ; périmètre 688 tests verts ;
      neuf contre-épreuves ROUGES (dont une qui a montré un drapeau `selfPause` mort, retiré) ; smoke navigateur sur serveur éphémère,
      témoin semé sous le compte de test (copie d'une partition et d'un rendu YuE2 réels) puis
      retiré : ✎ actif sur la card, 460 notes / 2 voix, onde de pics serveur, une note allumée par
      voix en lecture, clic sur une note → 0:42.7, glisser → transposé → annuler / rétablir →
      enregistrer → v1 « produit par un traitement » + v2 « corrigé à la main », badge « périmé »,
      0 erreur console.
    - ⏳ **Restes** : les PAROLES (`lyrics`, champ texte — la surface n'écrit qu'un champ ; la
      modale ⚙ les édite) ; l'écoute de la partition SANS rendu (synthé abcjs : demande une police
      de sons à vendoriser) ; le clic sur une note ne sélectionne pas son texte dans la source ; la
      facette `surfaces` du manifeste du composer et de sa jumelle `composer_01` (l'extraction des
      apps existantes, déjà au reste du Writer) ; le smoke du lecteur 4 caméras après adoption de
      la brique `ranged_response` ; Leaflet hors de `tools/update_vendors.sh`.
  - ✅ **2026-10-20 — L'ÉDITEUR DU TRANSCRIBER SUR L'AXE COMMUN** (chantier confié ce jour-là à une
    session dédiée ; règle de la matrice tenue : chaque ligne attestée par son geste AVANT et APRÈS,
    sur la même page).
    - **le geste d'abord** : scénario `transcriber.editor_parity` (`ui_smoke_editor.py`), 38 gestes
      sondés par l'`<audio>` et le DOM seuls, donc valables des deux côtés du portage — aller à,
      sauts, vitesse, shuttle J/K/L et arrière silencieux, Espace qui rend le shuttle, Tab / Maj+Tab,
      ↑/↓, Navigation ↔ Édition, coupe Ctrl+Entrée, annuler / rétablir, Alt+L, outil Bornes, mode
      Touch (R maintenu), molette, clic dans l'onde, minimap, carte de chaleur, ▶ d'un segment,
      segment joué surligné. **38/38 avant ; contre-épreuve (trois comportements cassés) rouge ;
      38/38 après.** Les gestes au doigt et à la souris de l'onde (`common.gestures.*`) restent verts.
    - **le portage** : sauts, vitesse, échelle J/K/L (copie de `wama-shuttle.js`), lecture arrière
      par minuterie, Espace, format et lecture du temps, écouteurs de l'`<audio>` → `WamaAxis` +
      `WamaShuttle` ; l'onde fenêtrée, la carte de chaleur, la minimap, le segment joué et les modes
      d'écriture s'ABONNENT à l'axe. Le lecteur commun n'est plus chargé deux fois (`edit.html`).
      Retraits : `REMOVAL_LEDGER R163`.
    - **ce que l'axe a gagné, au commun** (il sert aussi la partition du composer) : la **vitesse
      choisie** distincte du **cran de shuttle** — K, Espace pendant le shuttle et l'arrière qui
      touche le début la RENDENT (l'axe repassait à ×1 : le défaut que la matrice relevait au
      cam_analyzer) ; la vitesse posée au média dès qu'elle change (sinon une lecture lancée depuis
      le lecteur partait à ×1 — trouvé par le passage « après », seul geste rouge) ; deux crochets,
      `attach(el, {play, seek})`, par lesquels le LECTEUR QUI POSSÈDE le média le fait jouer et le
      positionne avec SES règles — lecture exclusive (`WamaAudioPlayer.play`), position reposée
      quand le fichier devient positionnable et métadonnées réclamées à un player à pics serveur
      (`WamaAudioPlayer.seek`, `wama-audio-player.js:465`). ⚠ Une première version recopiait cette
      dernière règle dans l'axe et dans l'éditeur : retirée à la relecture (consigne de Fabien, *« ne
      rien réinventer »*), et la brique `media_transport`, qui forçait elle aussi `preload` et
      jouait le média sans la lecture exclusive, passe par les mêmes crochets. Plus la virgule
      décimale, et l'échelle J/K/L réalignée quand l'axe rend le shuttle (`bindKeys`). Gardes :
      `tests_surfaces.AxisTest` (6, dont 3 neufs ; sept contre-épreuves rouges) et
      `transcriber.tests_editor_axis` (5).
    - **changements visibles, voulus** : Maj+←/→ = ±30 s et Début/Fin (le clavier du magnéto) ; les
      temps au-delà d'une heure s'écrivent `h:mm:ss` (format commun) au lieu de `142:00`.
    - ⚠ **La face Pendant n'est pas touchée** (consigne de Fabien le jour même : *« bien conserver le
      comportement streaming en during_preview »*) : ni `wama-audio-player.js` (pics qui grandissent,
      `setPeaks`), ni `preview_utils` ; ses tests (`tests_partial_audio`, `tests_card_pending_face`,
      `tests_during_preview_declared`, `tests_preview_variants`) sont verts et se rejouent à chaque
      étape. L'onde d'entrée du volet (④) ne se branchera pas sur l'axe sans eux.
    - ✅ **Étapes suivantes — la page en surface, faite le 2026-10-21 (bloc suivant)** (passation :
      `PROJECT_STATUS §PALIER 2026-10-20 (nuit) « APERÇU »`) :
      la PAGE D'ÉDITION sur les briques UI — les vues de l'éditeur en briques universelles (onde
      fenêtrée à couches — silences, bornes, bandes d'écriture —, carte de chaleur, minimap, liste
      de segments), le lecteur nu NON synchronisé du volet droit (`edit.html:238` (supprimé le 2026-10-21, R166), reste ④ du
      chantier aperçu), puis l'éditeur en surface déclarée (`common/surface.html`) — la forme est à
      trancher par Fabien ; deux libellés de cran de shuttle coexistent (l'éditeur, `media_transport`)
      et se réuniront avec les briques ; restent de la matrice le pas image fps-aware, N médias +
      dérive, la position persistée (cam_analyzer).
  - ✅ **2026-10-21 — LA PAGE DE CORRECTION DU TRANSCRIBER EN SURFACE DÉCLARÉE** (étape 2 ;
    décisions de Fabien le jour même, sur les quatre recommandations soumises) : la page devient
    une SURFACE (`transcriber/surfaces.py`, clé `correct`) ; titre, date et noms des intervenants
    deviennent des RÉGLAGES de la card ; « Terminer » devient un geste COMMUN d'une surface ;
    l'onde, la bande de qualité et la minimap sont UNE brique à couches ; les pics fins passent au
    COMMUN d'abord. Précision de Fabien en cours de route : *« garder l'apparence globale ; le
    transport commun avec le transport de preview et le monde Data — tout dans la même brique par
    options »*.
    - **la méthode, tenue** : la batterie `transcriber.editor_parity` complétée AVANT de toucher
      (38 → 66 gestes : fusions Suppr / ⌫ / poignée glissée, compactage, locuteur, relecture ✓,
      enregistrement automatique, « Terminer », outil Bornes — glisser une borne, couper, créer
      dans un silence —, Latch, Write, Complément, propositions écoutées / acceptées / refusées,
      titre, intervenants, identification, dernière transcription, temps illisible, Alt+↑↓). Elle
      lit désormais le CORPS des écritures refusées (`BLOCK_WRITES`, `__wamaBodies`) : un
      enregistrement se juge à ce qu'il aurait envoyé, quelle que soit la route. Une table par
      forme de page (`PAGES`). **66/66 sur l'ancienne page** (contre-épreuve : quatre comportements
      cassés, cinq gestes rouges) → **66/66 sur la surface** (contre-épreuve : trois comportements
      cassés DANS les nouvelles briques, trois rouges).
    - **le transport commun** (`common/js/wama-transport.js`, montable HORS surface ;
      `media_transport` n'en est que l'enveloppe) : par options, l'aller à, la vitesse par pas,
      l'onde FENÊTRÉE et ses couches (repères et silences des segments, bandes d'écriture), le zoom,
      la bande de qualité, la minimap, l'outil Bornes et les modes d'écriture — déplacés d'`edit.js`,
      même calcul. Les règles des segments sans DOM vivent dans `common/js/wama-segments.js`
      (scinder, fusionner, compacter, silences, mots horodatés, recalage appliqué, ciseaux à un
      temps — un seul geste pour le clic de l'outil Bornes et Ctrl+Entrée). Un seul libellé de cran
      de shuttle (`WamaTransport.speedLabel`) : les deux libellés notés hier sont réunis.
    - **trois briques universelles** : `segment_list` (la liste, ses deux modes et leur clavier,
      relecture, suivi de lecture, reprise d'une version lue), `item_settings` (des réglages de
      l'élément rendus par `WamaParams`, contexte `surface`, écrits par la route commune
      `update_settings` — la même que la modale ⚙ ; elle permettra d'éditer les paroles sur la
      surface du composer), `speaker_names` (le réglage `mapping` rendu par le moteur commun, ses
      clés = les locuteurs des segments, « Identifier automatiquement » par la route de geste).
    - **au noyau des surfaces** (toutes optionnelles, sans effet sur les trois autres surfaces) :
      `value` (la valeur d'ouverture), `autosave`, `finish` + `saved` (le code de `save_correction`
      DÉPLACÉ dans `views.correction_saved`), `settings`, `routes` (routes de geste résolues pour
      l'élément), `edit_state` (le ✎ de la card dit brouillon / corrigé), pics fins par
      `data/?only=peaks` ; `ctx.edit(fn, {inPlace, untracked})` (une frappe dans une longue
      transcription ne copie pas la valeur ; « revu » ne fait pas de cran, comme avant). Défaut
      corrigé au passage : l'enregistrement comparait l'objet envoyé à lui-même — avec une
      modification en place, ce qui était tapé pendant le vol aurait été écrasé par la réponse.
      Un rôle « document » peut être un champ JSON (`segments_json`), plus seulement un fichier.
    - **schéma des réglages** : types `date` et `mapping` (`param_schema`, rendus de `WamaParams`) ;
      un texte plus long que sa colonne est COUPÉ par la route commune (`apply_item_settings`,
      jumelle du refus d'une valeur hors choix — l'avant-propos le faisait à la main).
    - **pics fins au commun** (`waveform.dense_peaks`) : fichier DÉRIVÉ au dossier caché comme la
      copie de lecture (`video_compat.derived_rel`, reconnu du balayage des orphelins et de l'audit
      d'intégrité), tâche commune `common.make_dense_peaks`, état par marque de cache.
      `REMOVAL_LEDGER R165` (⚠ le champ `waveform_status` reste en base, sa migration de retrait est
      une décision).
    - **raccordé** : le ✎ de la card est `{% surface_button %}` ; `/transcriber/edit/<pk>/` redirige
      vers la surface ; `edit.html`, `edit.js`, `save_correction`, `save_meta` retirés
      (`REMOVAL_LEDGER R166`) ; les scénarios `common.correction_conflict` (7/7),
      `common.gestures.mouse` (19/19) et `.touch` (partie éditeur sans défaut ; rouge du studio,
      d'autrui) et `common.ui_bricks_capture` (six surfaces, onze briques) portés sur la surface.
      Gardes : `transcriber.tests_editor_axis` (11), `tests_surfaces.SegmentRulesTest` (5),
      `tests_dense_peaks` (11), `tests_edit_conflict` porté.
    - **changements visibles, voulus** : une grille de panneaux déplaçables et redimensionnables
      (disposition gardée, réinitialisable) dont la disposition par défaut reprend l'apparence de
      l'éditeur — plus de barre de lecture repliable ni de volet droit propre ; le verrou « suivre
      la lecture » est dans l'en-tête des segments (sa préférence repart à zéro, nouvelle clé) ;
      les raccourcis s'affichent comme l'aide des briques, dans « Actions » ; une personne qui VOIT
      la card sans pouvoir l'éditer ouvre la page en lecture seule ; la vitesse ×1,75 entre au
      sélecteur du composer ; le lecteur nu non synchronisé du volet droit n'existe plus (reste ④
      du chantier aperçu, soldé).
    - **face Pendant non touchée** : ses tests verts (`tests_partial_audio`, `tests_card_pending_face`,
      `tests_during_preview_declared`, `tests_preview_variants`).
    - **inventaire des TRANSPORTS de WAMA** (question de Fabien) — la matrice du 01/10 n'en voyait
      que deux. Mesuré au code le 2026-10-21 :

      | transport | où | sort |
      |---|---|---|
      | axe + shuttle + `media_transport` | `wama-axis.js`, `wama-shuttle.js`, partition du composer | LE transport commun (options) |
      | page de correction du transcriber | surface `transcriber.correct` | porté (ce bloc) |
      | lecteur audio commun | `wama-audio-player.js` (volet, cards, aperçu, face Pendant) | reste le lecteur ; le transport s'appuie dessus |
      | visionneuse | `media-preview.js` : `<video controls>` natif, horloge passée d'une face à l'autre | ⏳ à porter sur l'axe — « le transport de preview » |
      | surcouches + Comparer | `wama-preview-overlay.js` : dessin au temps de la vidéo, deux vidéos maître / esclave | ⏳ idem (N médias sur un axe) |
      | cam_analyzer | 4 vidéos synchronisées, pas image (`wama_lab/cam_analyzer`) | ⏳ second temps (Fabien) |
      | face_analyzer | ±10 s, pas figé à 1/30, vitesse, surcouches et graphe suivis (`wama_lab/face_analyzer`) | ⏳ avec le cam (oublié de la matrice du 01/10) |
      | lecteurs natifs des cards | anonymizer, avatarizer, synthesizer, médiathèque, sélecteur de médias | hors transport (lecture exclusive commune) |
      | monde Data | aucun lecteur dans `wama_data/` ; magnéto cible de `WAMA_DATA_WORLD §5bis` | le transport commun sera le sien |

    - ⏳ **restes** : l'aperçu sur le transport commun (visionneuse, surcouches, Comparer — tests de
      la face Pendant à l'appui) ; cam_analyzer et face_analyzer ; deux rendus d'onde coexistent
      encore (le lecteur commun, plein fichier ; l'onde fenêtrée du transport — `REMOVAL_LEDGER R19`) ;
      la migration qui retire `waveform_status` (décision) ; le texte indicatif « Nom de
      l'intervenant » des champs de noms n'a pas suivi (le rendu `mapping` n'en a pas) ; titre, date
      et noms entrent aussi aux descriptions des outils de l'assistant (`tool_api`, lu du schéma) ;
      la facette `surfaces` du manifeste du transcriber n'est pas extraite (même reste que le Writer
      et le composer).
  - ✅ **2026-10-21 — LA DISPOSITION DE CHACUN, PAR COMPTE, ET FIGÉE** (demande de Fabien : *« figer
    les dispositions/tailles pour avoir un rendu finalisé […] chacun déplace et dimensionne les
    briques UI à sa guise […] puis peut la figer »*). Pour TOUTES les surfaces, au noyau commun :
    - **par compte** : la disposition vivait dans le stockage du navigateur (perdue d'un poste à
      l'autre) ; elle est un réglage utilisateur de l'app de la surface (`UserAppSetting`, nom
      `surface_layout.<clé>`), écrit par la route commune `common:surface_layout`
      (`surface_views.surface_layout`, validée par `surfaces.clean_layout` : emplacements DÉCLARÉS
      seuls, place dans la grille). `slots` vide = la disposition déclarée, qui suit donc la
      surface. Une préférence du LECTEUR : la lecture seule dispose et fige aussi. Une disposition
      gardée par le navigateur avant ce jour est reprise une fois ; le navigateur reste le secours
      si le serveur refuse.
    - **figée** : bouton « Figer la disposition / Modifier la disposition » du panneau Actions ;
      gridstack `setStatic` (plus de déplacement ni de poignée), habit fini (`.is-frozen` : bordures
      effacées, titre sans outils masqué, titre à outils en bande discrète), « Disposition par
      défaut » inactif tant qu'elle est figée. En mode Simplifié, une surface jamais disposée
      s'ouvre figée.
    - **téléphone** : sous 768 px de fenêtre, une colonne (`columnOpts` de gridstack) ; rien n'est
      gardé dans cet état. ⚠ Le 21/10 j'avais affirmé à Fabien que gridstack empilait déjà sur
      téléphone : faux, aucune option n'était posée — corrigé ici.
    - **preuves** : `tests_surfaces.SurfaceLayoutTest` (5 ; contre-épreuves rouges : validation
      inerte, lecture aveugle) ; scénario nocturne `common.surface_layout` 8/8 sur la page servie
      (agrandir → gardé, figer, recharger, modifier, défaut, téléphone), trois mutations du noyau
      servi → rouge ; parité de l'éditeur 66/66, conflit 7/7, capture six surfaces inchangés.
    - ⏳ **restes** : proposer sa disposition figée comme défaut d'une équipe, ou une disposition
      publiée par un administrateur (partage d'élément, `WAMA_COLLABORATION`) — à décider.
  - ✅ **2026-10-21 — LE TEMPS EN QUATRE NIVEAUX : axe, transport, vues, outils de domaine**
    (redécoupage décidé par Fabien, sur trois recommandations soumises). Sa question : *« le
    transport est ce qui sert la gestion du temps dans tout WAMA — à quel point faut-il intégrer
    tout ce qu'on a dit ? »* Constat : la phrase du matin (« tout dans la même brique par
    options ») avait été lue « tout ce qui touche au temps entre dans le transport » — l'onde, sa
    fenêtre, la bande de qualité, la minimap, l'outil Bornes et les modes d'écriture y étaient
    devenus des options. C'était contraire à la règle de BIND reprise par la cible de ce chantier
    (`WAMA_DATA_WORLD §5bis` : *le magnéto pilote l'axe, jamais les vues*). Les trois décisions : quatre
    niveaux ; l'onde, la minimap et la bande de qualité en UNE vue (elles partagent la fenêtre
    visible) ; le redécoupage AVANT l'aperçu, pour que l'aperçu n'en hérite pas.
    - **l'AXE** (`wama-axis.js`, inchangé dans son rôle) gagne deux choses du temps : `playFrom(t)`
      (écouter depuis, le shuttle rendu — trois appelants l'écrivaient) et une RAISON de seek
      (`seek(t, 'goto')`) : un temps nommé se DIT aux abonnés, qui décident — la ligne de temps
      recentre sa fenêtre, la liste choisit le segment. Le transport ne connaît plus ni l'une ni
      l'autre (il appelait `select(i)` et déplaçait la fenêtre lui-même).
    - **le TRANSPORT** (`wama-transport.js`, 748 → ~180 lignes) : les COMMANDES seules — début,
      sauts, lecture, vitesse (liste ou par pas), horloge, aller à, shuttle, clavier. Aucun média,
      aucune vue, aucune donnée. L'enveloppe `media_transport` y ajoute la SOURCE (le lecteur
      commun attaché à l'axe, son onde montrable ou tue : `options.wave`) et l'état du process
      rejoué. ⚠ 2026-10-28 (relevé par Fabien) : un clic « pause » pendant la lecture était PERDU —
      l'abonné à l'axe, appelé à chaque image, réécrivait le bouton lecture et remplaçait l'icône
      sous le pointeur entre l'appui et le relâché ; l'icône ne change plus que de classe, au
      changement d'état (garde `tests_editor_axis.test_the_play_button_is_not_rewritten_at_each_frame`,
      reproduit puis corrigé au navigateur par un clic de 120 ms, 3/3 de chaque côté). Un abonné à
      l'axe ne réécrit jamais un élément qu'on clique.
    - **une VUE, la ligne de temps** (`wama-timeline.js`, brique `media_timeline`) : onde fenêtrée
      sur pics fins, zoom, couches des segments, bande de qualité, minimap, et l'outil Bornes comme
      outil de la vue sur les segments (le calcul restait commun, `WamaSegments`). Ses outils (zoom,
      Bornes) sont dans le titre de la brique. Montable hors surface, comme le transport.
    - **un OUTIL DE DOMAINE, l'écriture à la lecture** (brique `playback_writing`) : Complément,
      Touch, Latch, Write et leurs propositions — un process qui agit sur la donnée pendant la
      lecture, ni du temps ni une vue. Brique UNIVERSELLE (la règle du 10/10 : aucune brique
      « d'une app ») : elle lit des segments et les routes de geste que la surface déclare. Ses
      plages se MARQUENT sur les vues par le bus de la surface (événement `bands`, une liste par
      brique) : elle ne connaît aucune vue.
    - **la surface du transcriber** compose désormais sept briques ; disposition déclarée refaite
      (ligne de temps 4 rangs, transport 3, écriture 3) — le transport repliait sa rangée sur deux
      lignes à 8 colonnes, et une bande de qualité écrasée à 0 px par un panneau trop bas a été vue
      par la parité (clic impossible), d'où `flex-shrink: 0` sur les bandes de la vue. Seule
      disposition gardée en base : celle de Fabien, `slots` vide (la déclarée) — rien à migrer.
    - **preuves** : parité `transcriber.editor_parity` **66/66 avant** (code du matin) **puis 66/66
      après** ; les commandes ont changé de `data-*` (`data-timeline`, `data-writing`), pas de
      geste. Gardes : `tests_editor_axis` (le transport ne connaît ni `WamaSegments`, ni
      `WamaAudioPlayer`, ni `WamaGestures`, ni canvas, ni routes d'écriture ; `goto` entendu par la
      vue et la liste ; l'outil marque par le bus), `tests_gestures` sur la vue, `tests_poller_js`
      (la boucle des modes d'écriture déclarée sur sa brique). Face Pendant non touchée.
    - **revérification** (même jour) : trois redites de ma main ramenées — « écouter depuis »
      réécrit par le ▶ d'un segment (→ `axis.playFrom`), l'échappement HTML recopié dans
      l'écriture à la lecture (→ `WamaApp.escapeHtml`), la règle « le clavier est à une saisie »
      écrite trois fois (→ `WamaApp.isTyping`, `wama-app-base.js`). Gardée par
      `tests_editor_axis`. ⏳ Elle reste écrite à la main, plus ancienne, dans
      `brick-image-boxes.js`, `wama-queue.js` et `wama-queue-dnd.js` (variantes sans `SELECT`).
      ✅ **Soldé le 2026-10-29** : toutes ces briques s'inscrivent au clavier commun
      (`wama-keys.js`, une touche = UN propriétaire, `WAMA_VOLETS §3-ter` étapes 2-3), dont la règle
      de saisie est la seule ; `WamaApp.isTyping` est retiré.
    - ⏳ **restes** (inchangés par ce palier, désormais mieux posés) : l'aperçu — sa vidéo est une
      SOURCE attachée à l'axe, le transport se monte dessous, les surcouches sont des VUES, Comparer
      demande N médias sur un axe ; cam_analyzer et face_analyzer ; le pas image et la vitesse
      continue de BIND iront au transport et à l'axe, pas ailleurs.
  - ✅ **2026-11-02 — L'AXE EST LA SEULE HORLOGE ; médias et vues le SUIVENT** (décision de Fabien :
    *« c'est le transport qui doit être la source de l'axe temporel indépendamment des plugins qui
    s'y synchronisent […] il donne le tempo […] le timestamp le plus proche d'une source est pris
    pour afficher la donnée »* ; puis *« on part sur le modèle universel »*). Depuis le 15/10, un
    média qui jouait en avant DEVENAIT l'horloge (`s.time = media.currentTime`, « média maître ») :
    une session sans média, plusieurs médias sur un axe, une durée propre à l'axe et une lecture
    arrière propre étaient impossibles, et l'axe changeait de comportement selon qu'un média était
    attaché. Le correctif d'une autre session le même jour (la vidéo « source du transport ») gardait
    la faute ; il a été retiré avant commit. C'est le modèle de BIND (`WAMA_DATA_WORLD §2` : `TimerTrip`
    avance seul, `VideoPlayer` l'observe) :
    - l'axe avance en secondes réelles et ne dépend de rien ; sa durée couvre ce qui s'y pose ;
    - un média est un SUIVEUR (`attach` rend son propre détacheur ; autant de suiveurs qu'il en
      faut, un `offset` chacun) : il joue lui-même — l'écoute reste audible — et l'axe le RECALE en
      deux niveaux, un RATTRAPAGE à vitesse fixe (±5 %) tenu jusqu'à ce que l'écart lissé s'annule,
      un repositionnement au-delà d'un seuil ; seuils RÉGLABLES (`WamaAxis.SYNC` : tolérance 20 ms,
      repositionnement 150 ms — Fabien jugeait 300 ms « un peu élevé » —, lissage 0,3, attente
      d'un média sans données 5 s depuis le 2026-11-08 ; par axe et par média) ; muet et recalé en
      arrière ;
      ⚠ mesuré sur des cards RÉELLES (composer #880, transcriber #2522, revérification du même
      soir) : la première forme, une vitesse corrigée EN PROPORTION de l'écart, changeait à chaque
      battement ; chaque changement coûtait au lecteur, et l'audio restait ~30 ms derrière en jouant
      ×1,03 en permanence (l'horloge du média seul est juste : rapport 0,9999). À vitesse fixe :
      écart moyen 2,7 ms (#880) et 4,2 ms (#2522, 2 h 22 d'entretien), vitesse ×1 de 75 à 91 % du
      temps, deux changements de vitesse par rattrapage ; reste le rattrapage du départ (l'audio
      démarre ~60-80 ms après l'axe), ~1,2 s à ×1,05 ;
      un geste sur le média est une COMMANDE ; sa fin n'arrête pas l'axe ; il ne retient pas l'axe
      s'il refuse de jouer ~~ou charge~~ (corrigé le 2026-11-08, ci-dessous) ;
      🔄 **2026-11-08 (décision de Fabien, après la revérification) : un média qui JOUE et attend
      ses données RETIENT l'axe**, partout (aperçu, pages de correction, monde Data) — l'axe
      s'arrête, les autres suiveurs se taisent là où ils sont, tout repart quand il peut jouer ; il
      ne le retient ni s'il refuse de jouer, ni sans métadonnées, en erreur, à sa fin, muet (arrière),
      ni après `SYNC.hold` (5 s) sans rien recevoir. Mesuré (banc de l'aperçu, débit bridé, vidéo HD
      de 9,6 Mbit/s, image figée sur 56 relevés) : l'axe qui courait la figeait 41 fois à 8 Mbit/s
      (`dev` : 5) et 10 fois à 12 Mbit/s, débit pourtant suffisant (`dev` : 0) — il la repositionnait
      plus loin, elle repartait charger ; retenu, il rejoint le lecteur natif à chaque débit. Gardes :
      `AxisTest.test_a_playing_medium_waiting_for_its_data_holds_the_axis`, `…_a_seek_during_play_…`,
      `…_nothing_holds_the_axis_that_is_not_playing_and_loading` (sept contre-épreuves rouges) ;
    - deux suiveurs jouent ENSEMBLE : la lecture exclusive de la page les couperait l'un l'autre,
      ils portent donc l'échappatoire déclarée `data-wama-multiplay` (posée et retirée par l'axe
      seul ; un suiveur seul reste exclusif). ⚠ Deux suiveurs du lecteur commun (`WamaAudioPlayer`,
      hors DOM, sans échappatoire) se couperaient encore — aucun cas aujourd'hui ;
    - une vue de donnée montre l'échantillon le PLUS PROCHE de t (les courbes : `uPlot.valToIdx`,
      légende à l'instant joué) ; ce qui se pose DÉCLARE sa cadence (`axis.cadence(hz)`,
      `attach(el, {fps})`) et le PAS (`axis.step`) est celui de la plus fine — 2 000 Hz ne demandent
      pas 2 000 battements ; sous charge les avis aux abonnés s'espacent (règle 80 % / 20 % de
      `TimerTrip.m:369-376`), jamais la justesse du temps ;
    - ⚠ une SURCOUCHE dessinée sur une vidéo suit l'image affichée (`el.currentTime`), pas l'axe —
      la règle que le cam_analyzer applique déjà ;
    - défaut trouvé au navigateur : la règle du bord ARRIÈRE (`temps ≤ 0` → arrêt) s'appliquait
      aussi en avant, et un premier battement à écart nul arrêtait une lecture partie de 0 — caché
      jusqu'ici parce que le média donnait son temps. Le bord se juge dans le sens de la lecture.
    - défaut trouvé à la revérification (même jour) : un clic dans l'ONDE du lecteur commun PENDANT
      la lecture (visible sur la partition du composer) était recalé là où était l'axe — l'axe
      n'écoutait un positionnement du média qu'à l'arrêt. C'est une commande (événement `seeking`).
      Les positionnements de l'axe lui-même se reconnaissent à la POSITION qu'il a demandée, jamais
      à leur instant : une première version par fenêtre de temps prenait un clic fait juste après le
      départ pour un positionnement de l'axe — vu au navigateur, pas au test, qui attendait avant de
      cliquer. Garde `test_a_click_in_the_wave_of_a_playing_medium_moves_the_axis` (le clic juste
      après le départ), deux contre-épreuves rouges ; geste au scénario `common.axis_follow`
      (37/37, contre-épreuve rouge sur les cinq surfaces).
    - **preuves** : `tests_surfaces.AxisTest` (seule horloge, recalage doux puis repositionnement,
      seuils réglables par axe et par média, N médias avec décalages et marque de lecture commune,
      gestes = commandes et fin d'un média, événements tardifs du navigateur, refus de jouer, pas,
      charge, premier battement) et `DataPluginBricksTest` (cadence des courbes, échantillon le plus
      proche, vue vidéo qui ne détache que son suiveur) ; contre-épreuve : dix-huit mutations, chacune
      rouge. Scénario nocturne NEUF `common.axis_follow` (chaque surface dont une brique attache un
      média : posé, audible et sous le seuil en lecture, arrêté à son temps, muet et recalé en
      arrière, légende des courbes, zéro erreur JS).
    - ⏳ **restes** : le pas image au clavier (touches à choisir avec le clavier commun) ; plusieurs
      flux d'un dataset sur UN graphe et la route qui sert une fenêtre d'un flux (`WAMA_DATA_WORLD
      §8.4`, points 1-2) ; l'aperçu, Comparer et le cam_analyzer à porter sur l'axe (ils gardent
      leurs lecteurs, inchangés).
    - 🗺 **2026-11-03 — CARTOGRAPHIE de tout ce qui LIT DU TEMPS dans WAMA** (demande de Fabien :
      *« un état des lieux complet […] pour envisager un portage, une uniformité et une
      universalité dans tout WAMA. Mais attention, il ne faut pas casser la précision de la
      synchronisation, mais au contraire essayer de l'améliorer »*). Relevé par
      `grep -E "currentTime|timeupdate|<video|<audio|requestVideoFrameCallback|WamaAxis|WamaShuttle"`
      sur `wama/`, `wama_lab/`, `wama_data/` (JS et gabarits, hors `vendors/` et `staticfiles/`),
      puis chaque fichier ouvert. **Aucun lecteur maison n'est nécessaire** : l'axe pilote des
      `<video>`/`<audio>` NATIFS (`attach(el, {offset, fps})`) — un lecteur vidéo commun, c'est
      l'axe + le transport + le clavier commun montés autour d'un élément natif, ce que font déjà
      les surfaces.

      | famille | où | horloge | recalage | surcouche | J/K/L |
      |---|---|---|---|---|---|
      | **sur l'axe** | surfaces `transcriber.correction` (`transcriber/surfaces.py:80-85`), partition `composer` (`composer/surfaces.py:54-66`), analyse `face_analyzer` (`face_analyzer/surfaces.py:27-42`, vidéo + 6 courbes) | `WamaAxis` | 20 ms / 150 ms / ±5 % (`wama-axis.js:72`) | — (courbes : échantillon le plus proche) | ✅ `WamaAxis.bindKeys({shuttle})` |
      | **visionneuse** (volet, modale, plein écran) | `media-preview.js` : faces Entrée / process (Détection…) / Sortie / Pendant ; l'horloge passe d'une face à l'autre (`takeClock`/`giveClock`, l.369-399) | le `<video controls>` natif | Comparer : la Sortie suit la référence par `syncVideos`, repositionnement au-delà de **120 ms**, aucun rattrapage doux, sur `timeupdate` (~4 Hz) (`wama-preview-overlay.js:133-146`) | Détection : `floor(currentTime × fps)` dans une boucle `requestAnimationFrame` (`wama-preview-overlay.js:37-40, 112`) | ❌ la couche clavier de la visionneuse (`media_viewer`, portée `layer`, `media-preview.js:1393`) ne prend que ←/→/↑/↓/Échap — ouverte, elle SEULE reçoit les frappes : J/K/L n'arrivent nulle part |
      | **cam_analyzer** | 4 caméras + vue de dessus + mini-carte + surcouches (`cam_analyzer/js/index.js:1890-1967`) | la vidéo de la 1ʳᵉ caméra présente (`getRefPosition`, « média maître ») | repositionnement au-delà de **300 ms** (`SYNC_THRESHOLD`, l.1893), aucun rattrapage doux | `currentTime − time_offset` de CHAQUE caméra (l.1945-1949) | ✅ `WamaShuttle.bindKeys` (l.2129) |
      | **lecteurs de card** | `WamaAudioPlayer` (onde, cards composer, synthesizer, enhancer audio, transcriber), vidéos des cards anonymizer / avatarizer, médiathèque, `pronunciations.html` | le média lui-même | — | — | ❌ |
      | **anciennes pages face_analyzer** | `face_analyzer/video.html` (vitesse, ±10 s, `timeupdate` l.458-470), `realtime.html` (caméra en direct) | le `<video>` | — | — | ❌ |
      | **temps réel / synthèse** | voix et avatar de l'assistant (`wama-avatar-render.js:45`, horloge `AudioContext`), suivi des mains (`wama-hands.js:288`), bips (`wama-app-base.js:726`) | `AudioContext` / caméra | — | — | sans objet (pas de lecture d'un média enregistré) |

      **Ce que la cartographie dit de la PRÉCISION** :
      1. ⚠ **Aucune surcouche de WAMA ne lit l'image AFFICHÉE.** La règle « une surcouche suit
         l'image affichée » (puce ci-dessus) est appliquée par `el.currentTime` — l'horloge du
         lecteur, qui peut courir devant l'image présentée de la latence du décodage et de
         l'affichage (ordre de grandeur attendu : une image, 40 ms à 25 i/s, 83 ms à 12 i/s —
         ⚠ NON MESURÉ dans WAMA, c'est la mesure de l'étape ① ci-dessous), et lue au battement
         d'écran, pas à l'image. D'où des boîtes justes au ralenti et en léger décalage à ×1 (constat de
         Fabien sur l'anonymizer, 2026-11-03). L'API qui donne l'instant EXACT de l'image
         présentée, `requestVideoFrameCallback` (`metadata.mediaTime`), n'est appelée NULLE PART
         (`grep requestVideoFrameCallback` : 0 hors `vendors/`). C'est le premier levier, et il
         vaut pour les trois familles qui dessinent sur une vidéo (visionneuse, cam_analyzer,
         `brick-image-boxes` le jour où elle suivra une vidéo).
      2. Les recalages hors axe sont plus grossiers que l'axe : 120 ms sur `timeupdate` (Comparer),
         300 ms (cam_analyzer), sans rattrapage doux — chaque correction est un saut visible.
         L'axe : 20 ms de tolérance, rattrapage à vitesse fixe, repositionnement à 150 ms, lu à
         chaque battement.
      3. ⚠ **Le recalage de l'axe ne doit PAS servir d'horloge à une surcouche** : un suiveur
         rattrapé à ±5 % est, par construction, jusqu'à 150 ms à côté de l'axe. La surcouche lit
         l'image présentée de SA vidéo (point 1) ; l'axe ne fixe que l'ordre de lecture.
      4. Une vue de donnée (vue de dessus, mini-carte, courbes) suit l'axe, échantillon le plus
         proche. Quand elle doit coller à une vidéo (vue de dessus du cam_analyzer), elle devrait
         lire l'instant présenté de la vidéo de référence, pas l'axe, pour la même raison
         (proposition, à trancher au portage ③).

      **Ordre de portage proposé** (⏳, rien n'est lancé — chaque étape garde ses preuves avant/après,
      écart mesuré, jamais « ça a l'air mieux ») :
      ① surcouches à l'image présentée (`requestVideoFrameCallback`, repli `currentTime` pour un
         navigateur qui ne l'a pas) dans `WamaPreviewOverlay` puis le cam_analyzer — gain de
         précision sans rien changer d'autre ; mesure : écart entre la frame dessinée et la frame
         présentée, avant/après, sur une card réelle ;
      ② la visionneuse sur l'axe : un axe par face montrée, Comparer = deux suiveurs (la forme
         « N médias sur un axe » existe), le transport et J/K/L/Espace/pas image par la couche
         clavier de la visionneuse qui délègue à `WamaAxis.bindKeys` ;
      ③ le cam_analyzer sur l'axe : quatre suiveurs à `time_offset`, la vue de dessus en vue de
         donnée — son propre chantier, à mesurer contre la synchro actuelle (le constat de Fabien
         du 2026-11-03 : un décalage d'environ 2 m entre la caméra avant et la vue de dessus, sans
         changement de `gps_time_offset` 0,7239 / `gps_time_scale` 0,96 depuis juillet — à établir
         avant tout portage, cf. `CAM_ANALYZER_CHAINE_TRAITEMENT.md`) ;
      ④ les lecteurs de card et les anciennes pages face_analyzer : clavier commun sur le lecteur
         survolé ou sélectionné ; un axe seulement là où il y a plus d'un média ou une donnée.
    - 🔄 **2026-11-05 — ① et ② : LA VIDÉO DE L'APERÇU SUR L'AXE, en bac à sable, non fusionnée** (demande de Fabien :
      *« aligner parfaitement le fonctionnement de la lecture du monde data et de la preview […]
      sans rien perdre, sans rien casser, en vérifiant que la synchronisation est au moins aussi
      bonne que l'actuelle. Aucune régression admise […] puis on reviendra aux apps du monde lab, en
      commençant par le face analyzer »*). Fait en bac à sable (branche `preview-axis`, worktree).
      **Ce que l'aperçu touche** (relevé : appelants de `renderInline`, `faceViewer`,
      `compareView`, `show`/`openForCard`/`openSequence` ; tout passe par `media-preview.js`, que
      `base.html` charge) :
      | surface | entrée | ce qui change |
      |---|---|---|
      | volet de toutes les apps | `wama-inspector.js` → `faceViewer` | sa vidéo suit un axe ; Comparer = deux suiveurs d'un même axe |
      | échange de l'assistant (une ligne par job) | `wama-assistant-chat.js` → `faceViewer` | idem |
      | aperçu DANS les cards, sélection de la médiathèque | `hydrateCardPreviews`, `media-picker.js` → `renderInline` | la vidéo suit un axe (aucune touche : la page n'a pas de magnéto) |
      | visionneuse (cards, gestionnaire de fichiers, médiathèque, assistant) | `show`, `openForCard`, `openSequence` | la vidéo suit un axe ; la couche du clavier passe à l'axe Espace, Ctrl+Espace, J/K/L, Début/Fin (`WamaAxis.keys`) — ←/→/↑/↓/Échap inchangés ; touches DÉCLARÉES (`media_viewer.shortcuts`, `requires` l'axe, le shuttle, la surcouche) |
      | face Pendant (anonymizer) | `followDuring` → `takeClock`/`giveClock` | l'horloge passe d'un partiel au suivant PAR L'AXE |
      | surfaces (pages d'édition) | `surface.html` | ne rechargent plus `wama-axis.js`/`wama-shuttle.js`, scripts de la page de base (`surface_views.page_scripts`, LU dans `base.html`) |
      | cam_analyzer | son gabarit | ne recharge plus `wama-shuttle.js` ; sa synchro est inchangée (③) |
      | **inchangé** | les sons (`WamaAudioPlayer`), les vignettes (`tileHtml`, muettes), la surcouche plein écran (images), texte, PDF, 3D | ⏳ les sons : le lecteur commun s'initialise au PREMIER CLIC (un appel prématuré télécharge et décode le fichier pour l'onde) — l'attacher à l'affichage dégraderait chaque card ; il faut d'abord un rappel « initialisé » au lecteur commun |
      **Les briques** : `WamaPreviewOverlay` dessine l'image PRÉSENTÉE (`requestVideoFrameCallback`,
      `presentedFrameAt` = arrondi de `mediaTime × fps`, repli `currentTime` sans l'API) — le rappel
      NOTE l'image, la boucle du rendu la dessine (à l'arrêt, le rappel la dessine lui-même) ;
      `syncVideos` RETIRÉ ; `WamaShuttle.forAxis` (le shuttle d'un axe, qu'écrivaient le transport et
      la visionneuse) ; l'axe gagne, pour le monde Data aussi : une vitesse choisie sur le média (menu
      natif) est une COMMANDE (`ratechange`, reconnue à la valeur que l'axe a posée) ; un geste de
      position sur le média n'est pas refait par l'axe (deux décodages par geste, mesuré) mais la
      pause repose TOUJOURS (une vidéo peut déjà montrer l'image suivante — mesuré, deux vidéos
      arrêtées sur deux images quand l'axe l'économisait aussi) ; l'axe ne relance jamais un média
      qu'il n'a pas tu (lecture + pause parasites à chaque pause au clavier natif, mesuré) ; un média
      à contrôles natifs qui a le focus garde Espace (double bascule, mesuré) ; `keys(o)` rend le
      magnéto sans l'inscrire.
      **Mesuré** — banc hors Django (vidéos dont chaque image porte son numéro en blocs, jugées à
      l'image PRÉSENTÉE, Chromium sans écran, mêmes gestes natifs sur HEAD et sur la branche, runs
      ALTERNÉS sous la même charge ; machine à charge ~10, rendu souvent à une image sur trois, d'où
      ±15 points d'une passe à l'autre sur une même configuration) :
      | mesure | HEAD | branche |
      |---|---|---|
      | surcouche sur l'image présentée (visionneuse et Comparer, 12/25 i/s, léger et HD 720p bruitée) | 34 à 80 % | **100 %**, tous les runs |
      | Comparer à l'arrêt (pause, positionnement) : même image | 33 à 100 % (une image d'écart RESTE sous le seuil de 120 ms) | **100 %**, tous les runs |
      | Comparer, écart d'horloge entre les vidéos, p95 / max — léger | 1,5-2,5 ms / jusqu'à **16,4 s** (juste après un positionnement en lecture) | 0,7-7 ms / ≤ 24 ms |
      | idem — HD | 64-79 ms / 16,4 s ; un décalage constant de 25 ou 64 ms tenu toute une lecture | 4-44 ms / ≤ 215 ms (décrochage du décodeur, rattrapé en < 3 s) |
      | Comparer en lecture : même image présentée — 5 passes alternées, machine sans autre charge (2026-11-07) | 12 i/s 90,2 % (88-93), 25 i/s 79,8 % (75-86), HD 80,6 % (63-97) | 12 i/s **90,2 %** (89-92), 25 i/s **79,3 %** (64-90), HD **86,2 %** (84-88) |
      | positionnements par geste | 1 | 1 (+1 à la pause : posée au temps de l'axe) |
      | **débit bridé** (2026-11-08, vidéo HD de 9,6 Mbit/s, relevés figés sur 56) — visionneuse | 1,5 / 8 / 12 / 30 Mbit/s : 46 / 5 / 0 / 0 | avant l'attente : 53 / **41** / **10** / 1 ; **après : 46 / 5 / 1 / 0** |
      | idem — Comparer | 51 / 27 / 14 / 0 | avant : 54 / 48 / 44 / 2 ; **après : 52 / 27 / 17 / 0** |
      | Comparer en lecture, débit local, après l'attente (2026-11-08, 5 passes) | 12 i/s 91,2 %, 25 i/s 79,4 %, HD 78,2 % | 12 i/s 91,0 %, 25 i/s **85,2 %**, HD 77,8 % — avec / sans l'attente, 6 passes : HD 86,2 / 83,2, 25 i/s 86,4 / 85,7 (bruit) |
      🔄 **2026-11-08 — revérification à la demande de Fabien : une RÉGRESSION trouvée, corrigée.**
      Le cas jamais mesuré : une vidéo plus lourde que le lien. L'axe courait, la repositionnait plus
      loin, elle repartait charger (lignes « débit bridé » ci-dessus). Décision de Fabien : un média
      qui joue et attend ses données retient l'axe, partout (bloc du 02/11 plus haut, `SYNC.hold`).
      Branche reprise sur dev (`235deb446`, 82 commits), seuls conflits les deux docs générées
      (régénérées, la seule part du chantier gardée) ; `syncVideos` au registre (`R232`). Restent
      hors de la mesure : les navigateurs autres que Chromium (Firefox et Safari passent par
      `requestVideoFrameCallback` aussi, un navigateur sans lui par `currentTime`, non mesuré).
      ⚠ **Deux points dits tels quels** : (a) ✅ **le « bloquant » du 05/11 était mal attribué —
      soldé le 2026-11-07.** Le 05/11 disait la branche en dessous à 12 i/s (83 % contre 93 %) et en
      accusait l'axe. Remesuré à 8 passes alternées sans autre charge : 12 i/s 87 contre 89 et 25 i/s
      81 contre 83 (plages qui se recouvrent), mais **HD 65 contre 90**, sans recouvrement — et les
      horloges à 2 ms. Croisé brique par brique (branche avec la surcouche de HEAD : 86 %, la reprise
      après positionnement remonte de 67 à 100 %) : c'est la SURCOUCHE, qui dessinait DANS le rappel
      d'image de la vidéo de référence, et non l'axe. Dessinée par la boucle du rendu, le rappel ne
      faisant que noter l'image : les chiffres du tableau, la surcouche toujours juste (100 %). Le
      recalage d'un suiveur vidéo sur son image présentée, que le 05/11 prescrivait, a été ESSAYÉ et
      ÉCARTÉ sur mesure : (1) à la position absolue (image présentée contre le temps de l'axe), 25 i/s
      59 % et HD 52 % — le navigateur choisit son image pour un affichage À VENIR (0 à 33 ms sans
      écran, ±½ image en cadence), un écart que l'axe recalait comme un retard, poussant chaque vidéo
      d'un côté, une image d'écart la moitié du temps ; (2) au groupe (les horloges tiennent l'axe, les
      images accordent les vidéos entre elles) : rien de gagné, plus de dispersion (12 i/s 89,3 %
      82-95). Ce qui reste : quand la frontière de deux images tombe au milieu de la fenêtre où le
      navigateur l'affiche, il choisit pour chaque vidéo et s'y tient (mesuré : +8 contre −41 ms à
      12 i/s, horloges égales) — dev comme la branche, d'où le bruit de cette ligne ;
      (b) une vidéo SEULE qui décroche (décodeur saturé) est désormais REPOSITIONNÉE au temps de
      l'axe au-delà de 150 ms (un saut d'images), là où elle reprenait en retard — la règle du monde
      Data (le temps reste juste), vue une fois sur six runs de la visionneuse à 25 i/s.
      **Gardes** (chacune éprouvée À BLANC, règle neutralisée → SA garde rouge) : `AxisTest` +4
      (vitesse du média, pas de double positionnement mais toujours à la pause, pause non relancée,
      `keys` et Espace natif) ; `PreviewOverlayTest` (image présentée, arrondi, plus d'horloge propre
      à Comparer) ; `OneFaceSwitchTest` (l'horloge d'une face à l'autre par l'axe) ;
      `ViewerTransportKeysTest` (vrai répartiteur `wama-keys.js`, vrai axe : la visionneuse ouverte
      passe Espace/J/K/L/Début à l'axe, fermée rien) ; `tests_preview_faces` (Comparer = un axe,
      deux suiveurs) ; `ComposerScoreSurfaceTest` (aucun script chargé deux fois, l'axe avant la
      brique) ; `BrickShortcutsTest` (les touches déclarées de la visionneuse sont traitées par son
      code) ; `PreviewSyncVerdictTest` (les lectures du scénario). Et au NAVIGATEUR, le scénario
      nocturne **`common.preview_sync`** (`ui_smoke_preview_sync.py` : vidéos témoins fabriquées par
      le ffmpeg de WAMA, briques SERVIES, seuils absolus — surcouche ≥ 99 %, Comparer à l'arrêt sur
      la même image, écart d'horloge p95 ≤ 20 ms et max < 150 ms, vitesse choisie tenue, chaque
      touche et son effet) : 16/16 sur la branche ; sur le code de HEAD 8/16 (surcouche 279/418,
      aucune touche) ; ses verdicts de Comparer éprouvés par mutation des briques servies (sortie
      décalée d'une image → arrêt et écart rouges ; vitesse du média ignorée → vitesse rouge).
      Suites du périmètre : 966 tests, 5 rouges tous préexistants dans HEAD (budgets de langue +1,
      survol de `wama-constellation.css`). Pages SERVIES (serveur jetable de la branche) :
      `axis_follow` 22/22 (après recopie de l'avatar `.glb`, ignoré par `.gitignore:142`, absent
      d'un worktree — sans lui 19/22, trois « erreurs JS » 404 : artefact), `preview_layout` 26,
      `preview_navigation` 35, `preview_during`, `preview_chat_job`, `anonymizer.preview`,
      `preview_sync` 16/16.
      **Reste** (⏳) : le recalage sur l'image présentée (point (a), AVANT la fusion) ; les sons de
      l'aperçu sur l'axe (rappel « initialisé » de `WamaAudioPlayer`) ;
      une barre de transport dans la visionneuse (vitesse, pas image) — à décider ; puis le
      face_analyzer (Lab), avant le cam_analyzer (③).
    - 🗺 **2026-11-12 — CARTOGRAPHIE DES ÉCARTS : le transport commun contre tout ce qui lit du
      temps, et ce que le monde Data en attend** (demande de Fabien : *« parfaitement aligné, ne
      rien réinventer, ne rien casser, ni ne rien perdre. Si des fonctionnalités ne sont pas au
      commun, on complète le commun et on porte. Le fonctionnement doit être flexible par options
      à tirer comme c'est déjà fait dans les briques UI existantes »* ; périmètre : aperçus, pages
      d'édition — dont la future page VIDÉO de l'anonymizer —, Studio, Lab, monde Data). Lue au
      code le jour même ; rien joué au navigateur. Elle complète la carte du 03/11 (qui LIT du
      temps) par ce que chaque lecteur SAIT FAIRE. Les raccourcis : `WAMA_VOLETS §3-ter`, bloc du
      même jour.
      **Ce que le commun sait faire** (à ne pas réécrire) :
      | pièce | fonctions |
      |---|---|
      | axe (`wama-axis.js`) | lecture, pause, bascule, `stop`, `seek` (dont le temps NOMMÉ `goto`), `jump`, `playFrom`, vitesse choisie / vitesse signée / cran de shuttle, `cadence` et pas (`step`, `stepSize`), N suiveurs à `offset`, recalage réglable (`SYNC`), attente d'un média qui charge, avis espacés sous charge, touches (`bindKeys`, `keys`) |
      | transport (`wama-transport.js`) | début, saut arrière / avant (`jump`), lecture / pause, vitesse en liste (×0,5 à ×2) ou par pas de 0,25 (`speed: 'steps'`), horloge temps / durée, « aller à » (`goto`, temps illisible signalé), libellé du cran de shuttle ; une seule rangée |
      | brique `media_transport` | la source par le lecteur commun (lecture exclusive, position reposée, onde sur pics serveur ou tue : `wave`), `offset`, sans média (`media: false`), la VERSION écoutée (retenue sur la card, `sources_setting` ; rendue dans la page), l'état du process rejoué et le rechargement à la même position, épinglable (`dockable`) |
      | ligne de temps (`wama-timeline.js`) | onde fenêtrée (4 s à la durée, 240 s à l'ouverture), molette autour du pointeur, glisser, pincer, minimap, fenêtre qui suit, silences hachurés, repères, bande de qualité (clic = écouter), plages MARQUÉES par d'autres briques (bus `bands`, fin ouverte = tête de lecture), outil Bornes (calcul serveur) |
      | outils abonnés | segments (segment joué, défilement, ▶ par segment, verrou de suivi gardé au navigateur, Tab = segment suivant, coupe à la tête), écriture à la lecture (quatre modes, plages, propositions) |
      | clavier (`wama-keys.js`, `Shortcut`) | une touche, un propriétaire ; Espace, Ctrl+Espace, J/K/L (17 crans jusqu'à ±16, arrière silencieux), ←/→ saut, Maj = six sauts, Début / Fin ; l'aide « ? » lit les déclarations des briques de la page |
      `axis.step` et `axis.stop` n'ont aucun appelant (motif `axis\.step\(|axis\.stop\(` sur les
      scripts de `wama/` et `wama_lab/`).
      **Ce que l'existant non porté a, et que le commun n'a pas** — chaque ligne entre au commun
      par une OPTION avant le portage de sa page :
      | existant | fonction |
      |---|---|
      | contrôles natifs des vidéos de l'aperçu | curseur de POSITION, volume et muet, plein écran, image dans l'image |
      | lecteur de son (`wama-audio-player.js` : cards, aperçu) | l'onde cliquable comme position, lecture / pause, temps ; hors de l'axe — d'où Espace et J/K/L MUETS sur un son de la visionneuse (`media-preview.js`, `_viewerTransport` : le magnéto n'existe que si un média suit l'axe), que l'aide annonce pourtant ; aucune touche dans le volet ni les cards |
      | cam_analyzer (`index.js:1890-2185`) | STOP ; image précédente / suivante (←/→, Maj = dix), sur la cadence de la PREMIÈRE caméra ; lecture arrière image par image (R, bouton, minuterie) ; vitesse dès ×0,25 ; crans −4 à 4 ; position gardée toutes les 2 s et restaurée ; barre de position glissée, ses repères d'intersections ; horloge de la première caméra, repositionnement au-delà de 0,3 s |
      | anciennes pages du face_analyzer | saut de ±10 s, vitesse, plein écran (F) |
      | spec du magnéto (`WAMA_DATA_WORLD §5`) | curseur de vitesse continu, logarithmique, symétrique (×32) ; temps restant ; +/- ; ShuttlePro |
      | Studio | aucun lecteur de temps aujourd'hui (rien à porter) ; la ligne de temps de montage de `STUDIO_VISION` s'écrira sur ces briques |
      **Ce que le clavier commun n'a pas** : le RELÂCHÉ d'une touche (Touch de l'écriture et Espace
      écoutent `keyup` de leur côté) ; une seule lecture d'une touche (le registre déclare la
      position, `KeyC`, trois briques lisent le caractère) ; la résolution touche → action depuis
      la déclaration (chaque touche est écrite deux fois : déclarée, et en dur dans la brique) —
      sans laquelle aucune surcharge n'agit.
      **Ce que le monde Data attend en plus** (`WAMA_DATA_WORLD §8.4`, points confiés, inchangés) :
      la brique des courbes lit TOUTE la donnée dans le contexte de la page, une colonne de temps
      par graphe, zoom coupé — ni fenêtre, ni décimation, ni flux à cadences différentes sur un
      graphe ; `view.series()` n'a aucun appelant hors de ses tests ; la ligne de temps demande
      l'onde d'un son et écrit ses couleurs en dur (les courbes lisent le thème) ; il manque les
      vues tableau, valeur à l'instant, bandes d'événements et de situations (le bus `bands` en
      est la forme), carte, et des zones de détection qui suivent une VIDÉO (`image_boxes` ne lit
      qu'une image — c'est la pièce de la page vidéo de l'anonymizer, le dessin à l'image
      présentée existant dans `WamaPreviewOverlay`) ; la conversion d'unités à l'affichage
      (`common/utils/units.py`) n'a aucun appelant ; aucune bibliothèque de grille vendorée.
      **Décidé par Fabien le 12/11** : (1) UNE barre de transport à géométrie variable — la forme
      complète du transcriber, inchangée, et une BANDE FINE pour l'aperçu (son, vidéo, donnée
      temporelle) : une seule ligne étroite, toutes les capacités, tous les raccourcis ; les
      contrôles natifs ne partent qu'à parité mesurée ; (2) dans la visionneuse, Espace et J/K/L
      agissent toujours ; au repos les quatre flèches naviguent ; transport en usage, ←/→ lui
      reviennent et ↑/↓ restent à la navigation ; (3) la partition reprend la stratégie du
      transcriber : qui a la main garde ses touches, Échap les rend.
      **Ordre des marches** (chacune : compléter le commun par option, porter un consommateur,
      geste rejoué avant et après — la règle de la matrice de parité du 01/10) :
      ⓪ l'écart de Comparer à l'arrêt (`common.preview_sync` 15/16 les 10 et 11/11) ;
      ① le clavier : résolution touche → action, relâché, lecture unifiée, surcharges
      (`WAMA_VOLETS §3-ter`) ; ② le transport : pas image, arrêt, arrière, position, volume,
      temps restant, position gardée, vitesse continue — et la bande fine ; ③ l'aperçu : sons sur
      l'axe, bande fine à la place des contrôles natifs ; ④ la ligne de temps sans média, bandes
      de données, couleurs du thème ; ⑤ zones de détection sur vidéo, page vidéo de l'anonymizer ;
      ⑥ première vue Django de `wama_data` : fenêtre décimée, plusieurs flux sur un graphe ;
      ⑦ Lab : anciennes pages du face_analyzer, puis le cam_analyzer (son décalage établi
      d'abord) ; ⑧ réglages typés d'une vue, ajout à chaud, onglets par module.
      ⚠ Non lus en entier : `wama-brick-layout.js`, `wama-gestures.js`, le reste de
      `media-preview.js` ; les chiffres du cam_analyzer hors des lignes citées viennent de la
      matrice du 01/10.
    - ✅ **2026-11-12 — marche ⓪ : Comparer à l'arrêt, un défaut de MESURE et un défaut de
      SURCOUCHE, pas de l'axe.** `common.preview_sync` rougissait les 10 et 11/11 (« pause2 :
      [208, 207] ») et passait de jour : il ne tombe que machine chargée (rejoué 16 cœurs
      occupés : 2 rouges sur 4, puis 1 sur 8). Mesuré à l'instant de la pause : les deux vidéos
      ont le MÊME temps (8,2783 s) et montrent la MÊME image (pixels 206 et 206) — l'axe les a
      bien posées. Mais le navigateur ne rappelle pas toujours l'image qu'un positionnement à
      l'arrêt vient de poser : le dernier rappel d'image de la vidéo de référence restait celui
      de la lecture d'avant (208). Deux conséquences, deux corrections :
      la mesure jugeait « même image » au dernier rappel — elle lit désormais les PIXELS à l'arrêt
      (`rest_frames`) ; la SURCOUCHE des détections suit ce même rappel et dessinait donc les
      cadres de l'image 208 sur une vidéo qui montre la 206 — `WamaPreviewOverlay` tient pour
      périmée, à l'arrêt après un positionnement, une image notée qui ne peut pas être celle du
      temps du média (dans l'image qui contient ce temps, à 2 ms près), et se redessine au
      `seeked` même sans rappel. Mesure NEUVE au scénario : à l'arrêt, la surcouche est sur
      l'image montrée (visionneuse et Comparer ; 18 mesures au lieu de 16). Gardes :
      `PreviewOverlayTest.test_at_rest_a_stale_presented_frame_gives_way_to_the_time_of_the_medium`
      (contre-épreuve : règle neutralisée → rouge, `['f2'] != ['f4']`),
      `PreviewSyncVerdictTest.test_rest_gaps_and_speed`. Rejoué sous charge après correction :
      13 passes, 18/18 chacune. ⚠ Le rouge de la surcouche n'a pas été vu AU NAVIGATEUR avant correction
      (le cas tombe une fois sur huit) : sa preuve est la mesure des rappels et la garde V8.
      ⚠ Sous cette même charge artificielle, l'écart d'horloge de Comparer dépasse parfois son
      seuil (p95 20,6 et 23,9 ms pour 20) ; jamais vu la nuit, laissé tel quel.
    - ✅ **2026-11-12 → 15 — marche ① : le clavier** (résolution touche → action, relâché,
      lecture unifiée, préréglage déclaré d'une page, défauts des flèches, réglage par compte,
      conflits, fiche d'app) — domicile : `WAMA_VOLETS §3-ter`. ⏳ Reste, sur décision de Fabien :
      les préréglages de LOGICIEL au profil.
    - 🔄 **2026-11-15 — marche ②, première moitié : le commun COMPLÉTÉ, par options** — ce que
      d'autres lecteurs avaient et que le transport commun n'avait pas (table ci-dessus). Aucune
      n'est montrée sans son option : les pages d'aujourd'hui gardent leur barre, mesuré
      (`['start', 'skip-back', 'play', 'skip-fwd', 'rate', 'clock']`).
      | option de l'emplacement | ce qu'elle montre | d'où elle vient |
      |---|---|---|
      | `step` | pas précédent / suivant (`axis.step`, touches `,` `.` dites dans l'infobulle) | cam_analyzer |
      | `stop` | arrêt : pause et retour au début ; il REND le shuttle d'abord | cam_analyzer |
      | `reverse` | lecture arrière, un cran de shuttle (J) | cam_analyzer |
      | `position` | curseur de position dans la rangée ; glissé, il ne suit plus l'axe ; relâché, il le suit | contrôles natifs, cam_analyzer |
      | `remaining` | le temps restant dans l'horloge | spec du magnéto |
      | `volume` | muet et curseur de volume | contrôles natifs |
      | `remember` | position gardée par élément (toutes les 2 s, au navigateur) et reprise à l'ouverture | cam_analyzer |
      | `strip` | la BANDE FINE (ajoutée le soir même) : une ligne étroite sans retour à la ligne, sans bouton de début ni de saut (leurs touches restent), boutons sans cadre ; le reste suit les options tirées | spec du magnéto (aperçu) |
      L'AXE gagne le SON (`setVolume`, `setMuted`, dits aux abonnés — `sound`) : il vaut pour tous
      les médias suivis, chacun gardant sa part (un média arrivé muet le reste : la seconde vidéo
      de Comparer ; un média plus bas garde son rapport) ; rien n'est posé tant que personne ne
      règle le son ; un réglage fait sur le média lui-même (contrôles natifs) est une commande,
      comme sa vitesse. Gardes : `AxisTest` (le son ; chaque commande avec son option, jouée en
      V8 sur un vrai axe — elle a trouvé que l'arrêt gardait la vitesse arrière du shuttle).
      ⚠ **Aucune page ne tire encore ces options, et rien n'est joué au navigateur** : le portage
      d'un consommateur est le pas suivant (candidats : la page vidéo de l'anonymizer — pas,
      position, volume —, les analyses du face_analyzer, la bande fine de l'aperçu).
      ✅ **2026-11-16 — la vitesse CONTINUE et le même maximum dans les deux sens** (décision de
      Fabien : *« le même max en positif et en négatif, ça permet de naviguer rapidement dans un
      fichier un peu long »*) : `speed: 'slider'`, un curseur logarithmique SIGNÉ de −32 à +32
      (au milieu ±0,25 ; double-clic : ×1 ; une vitesse avant devient la vitesse choisie, une
      vitesse arrière se dit « ◀◀ ») ; les crans du shuttle J/L vont eux aussi à ±32
      (`WamaShuttle.DEFAULT_LEVELS`, ils s'arrêtaient à ±16). L'axe n'a pas changé : il tenait
      déjà toute vitesse signée, muet en arrière et au-delà de ×4 (`MEDIA_MAX_RATE`).
      ✅ **2026-11-18 — l'arrière S'ENTEND** (décision de Fabien : *« Oui je veux entendre le son à
      l'envers en lecture inversée. C'est un moyen de se repérer dans l'audio de la même façon
      qu'en avant en plus de voir la forme d'onde. […] Tous les logiciels audiovisuels lisent
      l'audio à reculon »*) : option d'attache `reverse` de l'axe — un lecteur à rebours
      (`wama-reverse-audio.js` : le son décodé une fois, retourné, joué par WebAudio à la vitesse
      du recul, jusqu'à ×4) ; un média qui ne la déclare pas reste muet en arrière. Déclarée par le
      lecteur audio commun (cards, volet, visionneuse, transport) et par les lecteurs du mixage
      (à leur niveau). Mesuré dans Chromium sur Plus d'eau (3:41) : décodage 1,2 s au premier
      recul, 78 Mo, départ immédiat ensuite ; tampons gardés sous 600 Mo. ⏳ La VIDÉO : décoder sa
      piste son en entier dans la page coûterait le fichier vidéo (des centaines de Mo) — à faire
      par une copie audio côté serveur, proposé. Garde : `AxisTest`. Et la
      page de correction du transcriber tire `remember` (rouvrir une transcription reprend où
      on s'était arrêté — décision du même jour) : premier consommateur d'une option de la
      marche ②. Gardes : `AxisTest` (bornes égales des deux côtés et égales à celles du
      shuttle), `tests_editor_axis`. ⚠ Rien de cela n'est joué au navigateur.
      Revérifié le jour même : le maximum était écrit deux fois (transport et shuttle) — le
      transport le LIT désormais aux crans du shuttle (`WamaShuttle.DEFAULT_LEVELS`).
      ✅ **La lecture arrière image par image n'est pas une option de plus** (lu le 16/11) : celle
      du cam_analyzer est une minuterie qui recule d'une image par période (`index.js:2059-2072`,
      le navigateur ne jouant pas en arrière) — c'est ce que l'axe fait déjà, pour tout média :
      son temps recule, le média muet est reposé (`follow`, au plus toutes les `SEEK_EVERY_MS`
      = 90 ms, soit ~11 images par seconde, pour ne pas noyer le décodeur), bouton `reverse`
      et crans J jusqu'à −32 ; l'image exacte se prend au pas (`step`, touches , .). La marche ②
      est close côté commun ; la bande fine existe en option mais l'aperçu ne la monte pas
      encore (marche ③). ⏳ Si le portage du cam_analyzer (marche ⑦) montre que 11 images par
      seconde ne suffisent pas en arrière, l'intervalle devient un réglage de l'axe.
    - 🔄 **2026-11-16 — marche ③, premier pas : le SON de la visionneuse suit l'axe.** Le son
      montré en grand restait hors de l'axe (le lecteur commun seul) : Espace, J/K/L, les sauts
      et Début/Fin ne valaient que pour une vidéo. Il est posé sur un axe tenu par sa face
      (`media-preview.js`, `_soundOnAxis` — la forme du transport d'une surface : lecture
      exclusive et position reposée restent au lecteur commun), au temps et dans l'état qu'il
      avait ; le magnéto de la visionneuse le trouve comme une vidéo (`axisOf`). Garde :
      `OneFaceSwitchTest.test_a_sound_of_the_viewer_follows_the_axis_too`. Joué au navigateur
      le jour même sur le WAMA en service (Espace, K, L L à ×1,25, le bouton du lecteur).
    - 🔄 **2026-11-16 — marche ③, deuxième pas : le son d'une CARD et du VOLET suit l'axe, à
      son premier départ.** Poser un son sur un axe s'écrit UNE fois, dans le lecteur commun
      (`WamaAudioPlayer.follow(id, axe, décalage)` : il y joue et s'y positionne par le
      lecteur) — le transport d'une surface (`brick-media-transport.js`) et l'aperçu
      l'empruntent, leurs deux copies retirées. Le lecteur annonce le premier départ d'un son
      que personne n'a posé sur un axe (`wama:audio-started`) ; l'aperçu tient alors un axe
      sur sa boîte (`media-preview.js`, `_delegate`). Rien au montage : une file de cent cards
      ne crée aucun axe. Gardes : `tests_audio_player_js` (l'attache, l'annonce une seule
      fois, jamais pour un son déjà sur un axe),
      `OneFaceSwitchTest.test_a_sound_of_a_card_or_of_the_panel_joins_an_axis_when_it_first_starts`.
      Joué au navigateur : rien avant le
      clic, lecture, pause, clic dans l'onde, fin, relecture depuis le début. ⏳ Reste : rien
      ne PILOTE encore cet axe hors de la visionneuse (ni touches ni bande dans le volet et
      les cards).
    - 🔄 **2026-11-16 — marche ③, troisième pas : la BANDE FINE remplace les contrôles natifs
      de la vidéo de la visionneuse.** Le transport commun et sa feuille sont de la page de base
      (`base.html` : `wama-transport.js` après le shuttle, `wama-transport.css` sortie de
      `wama-surface.css`) ; la visionneuse le monte sous une vidéo seule
      (`media-preview.js`, `_videoWithStrip`, options `VIDEO_STRIP`), sur l'axe tenu par sa
      boîte, SANS inscrire de touches à la page (`cfg.keys: false`, option neuve du
      transport : la visionneuse, une couche, les donne déjà). Parité mesurée au navigateur,
      geste par geste, contre les contrôles natifs : lecture/pause (bouton, clic sur l'image,
      Espace), position (curseur), temps, vitesse (liste), volume et muet, tout l'écran
      (bouton et double-clic, la bande y reste), image dans l'image quand le navigateur
      l'offre — plus le pas, l'arrière (J, muet) et l'arrêt ; le téléchargement reste au pied
      de la visionneuse. Gardes : `OneFaceSwitchTest.test_a_video_of_the_viewer_has_the_thin_strip_instead_of_its_native_controls`,
      `AxisTest.test_the_transport_shows_a_command_only_with_its_option` (`keys: false`),
      `common.preview_layout` (la bande présente et entière sous une vidéo). ⏳ Reste : les deux
      vidéos de Comparer (contrôles natifs sur chacune), la vidéo en ligne du volet et des
      cards, et une bande sous le son du volet et des cards.
    - ✅ **2026-11-17 — le clic sur l'image rentre dans l'axe** (accord de Fabien, écart relevé
      à la revérification du troisième pas : le geste était écrit deux fois, dans la vue vidéo
      d'une surface et dans la visionneuse). Il est une option de l'attache,
      `axis.attach(video, {toggle: true})` (`wama-axis.js`) : un clic lance ou arrête l'axe,
      se tait tant que la vidéo montre ses contrôles natifs (sinon double bascule), part avec
      le média. `brick-video-view.js` et `_videoWithStrip` le demandent ; plus aucun
      `addEventListener('click'` sur une vidéo hors de l'axe. Gardes :
      `AxisTest.test_a_click_on_the_picture_plays_or_pauses_the_axis_when_the_attach_asks_for_it`,
      `test_the_video_view_attaches_its_video_as_a_follower_and_drops_only_it` (l'option
      demandée), `OneFaceSwitchTest.test_a_video_of_the_viewer_has_the_thin_strip_instead_of_its_native_controls`
      (un seul écouteur ; muet sous les contrôles natifs).
  - ✅ **2026-10-21 — LE VOLET DEVIENT UNE ZONE DE BRIQUES, étape 1 : les surfaces** (décision de
    Fabien : *« on passe tout WAMA progressivement en briques UI »*, verrouillé par défaut pour
    tous, le volet en colonne, les réglages en deux colonnes gardés). Domicile : `WAMA_VOLETS
    §3-ter`. Une surface a deux ZONES (`BrickSlot.zone` : la grille, la colonne du volet) ; une
    brique passe de l'une à l'autre sans être remontée ; la disposition par compte porte la zone ;
    toute surface jamais disposée s'ouvre figée. Le transcriber retrouve son volet (actions,
    document, intervenants). Le générateur (`codegen/surfaces_gen`) et la spec du manifeste
    connaissent `zone`. Défaut vu par la parité en cours de route : une seconde `function
    changed()` (la disposition) remplaçait celle de la valeur dans tout le noyau — plus aucun
    geste d'édition ; renommée, et `tests_surfaces` refuse désormais une fonction du noyau
    déclarée deux fois. ⏳ étapes ② sections du volet des pages d'apps, ③ cam_analyzer, ④ centre
    des pages d'apps (`WAMA_VOLETS §3-ter`).
    ✅ *2026-10-28* : ② et ④ faits — les sections du volet, puis la card d'entrée, la progression,
    la barre de la file et la file des pages d'apps sont des briques d'UNE disposition par page et
    par compte (`volet.declaration`, marques posées par les pièces communes, donc héritées par le
    générateur) ; reste ③.
- 🔄 **FACES DU PIPELINE — la preview suit le pipeline (Fabien, 2026-10-12)**. *« Avant, une card
  portait tout le process sans distinction et la preview de même […]. Maintenant, la card porte un
  pipeline de process, les médias intermédiaires sont conservés. Le pipeline étant l'unité commune à
  tout WAMA, la preview pourrait s'adapter au pipeline. »* C'est le volet **FACES** du chantier
  ci-dessus — il ne touche ni au transport ni aux lecteurs (contrainte du 19/08 tenue).
  - **Principe** : une face d'aperçu = un process du pipeline (`§10.6`), dans l'ordre du graphe,
    entre Entrée et Sortie ; son contenu se DÉRIVE de ce que le pipeline déclare déjà — libellé du
    process, ses fichiers (`ProcessSpec.outputs`), et le TYPE du port de sortie de sa fonction au
    catalogue (`AppPipeline.output_type`), qui choisit le rendu. Une app à un seul process garde
    Entrée | Sortie. Le front n'a pas changé : la visionneuse et le volet rendaient déjà toute face
    annoncée par `unified_preview` (`sides.faces`, `?side=<clé>`).
  - **Doublons supprimés** : la face « Détection » de l'anonymizer était DÉCLARÉE À LA MAIN
    (`register(faces=)`, 2026-10-05) alors qu'elle est la sortie de son process `detect` → dérivée,
    déclaration retirée (`REMOVAL_LEDGER R119`, parité tenue par `tests_preview_faces`). Le texte
    enrichi du transcriber (`workers._build_txt_content`) écrivait déjà une section par process :
    ce sont désormais les résultats lisibles de ces process (`transcript_documents`, export octet
    pour octet).
  - **Décision n°1 (Fabien, 2026-10-12) — où se déclare un résultat qui n'est pas un fichier : SUR
    LE PROCESS.** `ProcessSpec.result` = chemin `module:attribut` (forme d'`eta`) vers
    `(élément) -> texte` ; exporté au manifeste `pipeline`, relu par le générateur
    (`function_specs_gen`). `outputs` reste réservé aux champs FICHIER (`reset_outputs` les vide).
  - ✅ **Livré le 2026-10-12** — étape 0 (MESURE) : `tests_pipeline_faces.
    EveryProcessHasAReadableResultTest`, liste des process sans résultat lisible, avec leur raison,
    qui ne peut que DESCENDRE (6 : l'original gardé par la Sortie de anonymizer `blur`, enhancer /
    imager / synthesizer `generate` ; avatarizer `enhance`, qui rend la Sortie elle-même ;
    transcriber `align`). Étape 1 (DÉRIVATION, serveur seul) : `preview_utils._process_faces` —
    anonymizer « Détection » (l'entrée + ses détections, référence de Comparer, options de dessin
    `register(overlay_options=)` ← `Media.draw_options`), composer « Partition » / « Partition
    extraite » (ABC servi en texte sur les deux plateformes, `mime_utils`), avatarizer « Voix »,
    transcriber « Locuteurs », « Résumé », « Cohérence ». Une face qui montre ce que montre déjà
    l'Entrée, la Sortie ou une face précédente n'est pas une étape de plus (le rendu d'un moteur
    gardé tel quel par la Sortie ; la transcription, qui EST la Sortie du transcriber). Le contenu
    PRÉSENT décide, pas l'état de la ligne d'exécution. Contre-épreuves rouges (dédoublonnage,
    côté réservé, surcouche, déclaration retirée).
  - ✅ **2026-11-19 — un onglet peut ÉCRIRE, là où un emplacement le déclare** (décision de Fabien :
    « pas d'objection pour ouvrir la preview en écriture là où c'est justifié » ; intention en
    vision §3.6, édition légère dans l'aperçu). `BrickSlot.face = '<étape>'` : la page d'édition
    pose AUSSI cette brique dans l'onglet de l'étape, avec le transport (`preview_utils._brick_face`
    → `data['bricks']`) ; l'onglet lit l'élément par la route de données de la page
    (`surface_data?only=face` : médias, contexte, réglages, et `surface_views.gesture_config`, les
    routes des gestes que `surface_page` sert aussi) et monte les briques par le noyau
    (`WamaSurface.view` avec `edit`). Les gestes d'écriture — réglages par la route commune, ▶ d'une
    étape avec sa case cochée, suivi — sont UNE fabrique (`wama-surface.js` `gestures`), sortie de
    `mount` ; sans `edit`, une brique hors de la page reste en lecture seule. Premier cas : le mixeur
    des pistes séparées du composer dans l'onglet « Pistes séparées ». Porté par le générateur
    (`surfaces_gen`, une étape inconnue refusée). Gardes : `tests_surfaces.
    BricksOutsideThePageWriteOnlyWhenDeclaredTest` (V8 : les deux routes, le contrat « une étape
    du pipeline »), `SurfacesGeneratorTest.test_a_slot_shown_in_a_tab_is_rendered_with_its_step`,
    `composer.tests_parts…test_the_page_mixes_what_the_remix_renders` ; quatre contre-épreuves
    rouges. ⏳ `Surface.opens_with` (la page qui s'ouvre sur des pistes seules, parce que le mixeur
    y vivait) reste, son retrait touche le manifeste du composer.
  - ✅ **2026-10-13 — ② amorcé, et la modale propre du DESCRIBER retirée** (demande de Fabien : son
    bouton 👁 ouvrait une modale à onglets alors que l'aperçu de la card et du volet ouvrent la
    visionneuse ; `REMOVAL_LEDGER R125`). Vérifié avant de retirer : la visionneuse montre Entrée,
    Résumé, Cohérence (score, remarques, version proposée) et Sortie (la description). Le seul
    écart était la FORME du résumé, écrit en markdown et montré brut : `ProcessSpec.result_format`
    (`''` texte | `'markdown'`, refusé à la déclaration sinon), exporté au manifeste `pipeline` et
    relu par le générateur comme `result` ; le serveur rend le texte par LE rendu markdown de WAMA
    (`docs_catalog.render_markdown`, HTML brut neutralisé) sous `html`, `content` garde le texte
    (Copier) ; visionneuse et volet l'affichent (`.wama-result-formatted`). Déclaré pour les
    résumés du describer et du transcriber. ⚠ Trois rendus de la modale avaient été déclarés
    « perdus, assumés » (le score en couleur, la version proposée en regard de l'original, les
    compteurs de mots) — refusé par Fabien le jour même : *« on ne doit rien perdre, on complète
    le commun »* ; voir le point suivant.
  - ✅ **2026-10-13 — le RAPPORT DE COHÉRENCE et le compte de mots, au commun.** Troisième forme
    de résultat, `result_format='coherence'` : le `result` du process rend alors le rapport de la
    brique commune `verify_text_coherence`, mis en forme par `llm_utils.build_coherence_report`
    (`{score, level, notes, suggestion, original}` — `original` est le texte VÉRIFIÉ, le niveau
    sort des paliers `COHERENCE_LEVELS` 80/50 des deux anciennes modales) ; le serveur le sert sous
    `coherence` avec son texte sous `content` (Copier, `coherence_report_text`) ; la visionneuse
    le dessine (`WamaMediaPreview.coherenceHtml` : score coloré, remarques, original et correction
    proposée en regard ; l'un sous l'autre dans le volet). Déclaré pour la cohérence du describer
    et du transcriber, dont les deux lecteurs texte presque jumeaux (`coherence_text`) sont
    remplacés. Toute face TEXTE de la visionneuse porte son nombre de mots (`wordsLabel`, par
    `WamaApp.wordCount`). Le résumé du transcriber est du VRAI markdown (points clés et actions en
    listes titrées : ses puces indentées se seraient fondues en une ligne) ; l'export TXT garde
    les siennes. Gardes : `tests_pipeline_faces` (rapport servi et niveaux, déclaration des deux
    apps, bout en bout transcriber, dessin et compte en V8), contre-épreuves rouges.
  - ✅ **2026-10-13 (soir) — la PARITÉ de la modale du transcriber, puis son retrait** (Fabien :
    *« porte aussi la diarisation, l'évaluation et txt/srt au commun »* ; `REMOVAL_LEDGER R126`).
    Quatrième forme de résultat, `result_format='segments'` : le `result` rend des tours de parole
    `[{speaker, time_range, text}]` (`transcript_documents.diarization_segments`), la visionneuse
    les dessine un par un, le locuteur dans sa couleur (`WamaMediaPreview.segmentsHtml`, la
    palette de la modale), et leur texte (`process_pipeline.segments_text`) est AUSSI celui de
    l'export TXT. La face « Évaluation » (`preview_utils._evaluation_face`, de la déclaration
    `register_evaluation`) vient APRÈS la Sortie, qu'elle mesure (`sides.after`), dessinée par le
    rendu commun `WamaEvaluation.renderItem` (désormais chargé par `base.html`). La visionneuse
    offre, à son pied, les TÉLÉCHARGEMENTS que l'app déclare (`export_formats` + route
    `<app>:download`, `sides.downloads`) — TXT/SRT/PDF/DOCX pour le transcriber, et le TXT que
    la modale du describer offrait (perdu avec R125, rendu ici). Ce qu'un élément ne peut pas
    rendre se DÉCLARE (`export_formats.register_export_missing`) : le `json` du reader sans
    résultat brut, règle qui vivait dans le seul gabarit de sa card et que le ⬇ lit désormais
    aussi (`item=`). Puis retirés : la modale, son interception du double-clic (l'exemption de
    `tests_preview_entry` est vide), ses `result_tabs`. Puis, décision de Fabien le même jour, le
    MÉCANISME `result_tabs` lui-même (partial, tag, accesseur, clé de spec, critère F3 —
    `REMOVAL_LEDGER R127`) : plus aucun consommateur, les deux jumelles qui le rendaient encore
    (gabarits copiés le 07/10) recréées depuis leurs sources. Les lectures d'un résultat n'ont
    plus qu'une voie : les faces de la visionneuse.
  - ✅ **② pour la PARTITION, 2026-11-16** (`2a6a6fb9e`, demande de Fabien : « on bascule sur la
    partition, la lecture se poursuit sans s'arrêter […] toujours la possibilité de switcher de
    l'audio au midi sans interruption ») : une face dont le fichier est une partition
    (`SCORE_EXTENSIONS`) se GRAVE et se JOUE — le serveur la décrit (`preview_utils._score_face` :
    texte, audios de l'élément et celui dont elle est TIRÉE par `ProcessSpec.depends_on`, page qui
    l'édite par `Surface.fields`/`also_edits`, scripts et feuilles que déclarent les briques
    `score_view` et `media_transport`), la visionneuse la monte par le module commun
    `WamaScorePlayer` (sorti de la brique), le transport commun sur l'axe de la face, l'écoute
    choisie (audio d'origine, autre audio, MIDI calé sur les repères) sans arrêter l'axe, la face
    d'où l'on vient décidant de l'écoute ; « Source ABC », « Éditer » (page ouverte sur ce champ,
    `?field=`). Mesuré au navigateur : Sortie 3,33 s → Partition 5,03 s en lecture → MIDI → Entrée
    7,05 → 9,03 s, 0 erreur. Même jour : le noyau des surfaces protège le montage d'une brique
    (`mountBrick`) — une brique qui lève ne laisse plus la page sans ses autres briques ni erreur.
    ✅ **Un seul fonctionnement, même jour** (Fabien : « on unifie, on universalise, on ne laisse
    pas deux fonctionnements parallèles ») : la face avait sa copie de l'écoute (choix « Écouter »,
    rendu MIDI, calage, lecteur `<audio>` à part). Elle MONTE désormais les deux briques de la page
    d'édition — `score_view` en lecture seule et `media_transport` — par le noyau des surfaces,
    hors d'une page (`WamaSurface.view`) : même contexte de lecture que la page (`readContext` :
    versions écoutables, version choisie, axe, bus — une seule écriture), même montage protégé
    (`mountOne`). Le serveur sert le noyau et les scripts DÉCLARÉS des deux briques
    (`SURFACE_SCRIPT`, `UIBrick.scripts`). La face y gagne ce que la page avait : export, clic sur
    une note, case « Calée sur ses repères », verrou de suivi. Et la page y gagne ce que la face
    avait : changer de version écoutée n'ARRÊTE plus la lecture (`load` du transport ne met plus
    l'axe en pause — le nouveau média s'attache à l'axe qui tourne), le rendu MIDI se dit dans la
    barre d'état. L'horloge passe à l'axe d'une face même avant que son média y soit posé
    (`takeClock`/`giveClock` sur l'axe seul). ⏳ Les aperçus EN LIGNE (cards, volet) montrent
    encore le texte — **décision de Fabien, 2026-11-16** : une GRAVURE FIXE des premières mesures,
    sans lecture ; un double-clic ouvre la visionneuse, qui joue (aller plus loin plus tard). Même
    jour : la partition complète (MuScriptor) ne change pas de mesure en cours de morceau — limite
    ACCEPTÉE pour l'instant (les changements de tempo, eux, suivent les repères).
    ✅ **Le MIXAGE en temps réel, 2026-11-17** (décision de Fabien : « dans la page d'édition, la
    card porte les process » — détail et mesures : `PROSPECTION_PIPELINE`, refusion) : une brique
    commune `stem_mixer` au volet, dont le son (`wama-stem-mix.js`, WebAudio calé à l'échantillon)
    est une VERSION de plus du média lu — le transport sait jouer une version EN DIRECT (un média que
    l'axe suit, sans fichier) et sa liste « Écouter » suit le choix fait par une autre brique. Trois
    pièces communes de plus, déclarées : `Surface.opens_with` (la page s'ouvre quand un champ est là,
    même si ce qu'elle édite est vide), `ctx.run(étape)` (le ▶ d'une étape depuis la page, sa case
    cochée d'abord — « Appliquer » en est un cas) et les niveaux en réglage `mapping` de l'élément.
  - ⏳ **Restes, dans l'ordre** : ② rendus par TYPE (ABC en partition — fait pour la visionneuse, ci-dessus) ; ③ les lignes de la bande des process ouvrent leur face, l'état du
    process (périmé, en échec) se lit sur elle ; ④ Studio (nœuds `StudioRun`, `output_ref`), Lab
    (passes du cam_analyzer, une face par caméra, `instance_key`), Data (Explorer). Et la face de
    l'ORIGINAL gardé par la Sortie (`native_outputs`) pour les quatre process de la liste qui le
    rendent (anonymizer `blur`, `generate` ×3) ; le rendu `segments` sortira `align` de la liste.
  - ⏳ **Décisions ouvertes, à rediscuter avec Fabien** : ~~la place de l'Évaluation du
    transcriber (une mesure contre une référence, pas un process)~~ — **tranché le 2026-10-13** :
    elle est au commun, face « Évaluation » APRÈS la Sortie (point ci-dessus) ; la face d'une fonction PURE du Studio et
    de Data (sortie recalculée, non conservée — décision n°2 du `§10.6`).
    ~~résumé et cohérence du describer (onglets à la demande, pas des process)~~ — **constat faux,
    corrigé le 2026-10-13** : ils étaient calculés DANS la tâche, derrière les interrupteurs
    `generate_summary` / `verify_coherence`, leurs échecs avalés (`describer/workers.py`, version
    d'avant) — des process optionnels comme ceux du transcriber, non déclarés. Ils le sont
    depuis : le describer porte son pipeline (`§10.6`, bloc « Le DESCRIBER en pipeline »).
  - ✅ **La PLACE de la bascule des faces — 2026-10-13** (Fabien : *« elles se superposent à la
    preview dans la modale selon le type de fichier et peuvent masquer des réglages […] un
    emplacement dédié qui ne se superpose pas à la preview et qui soit systématiquement
    en-dessous »*). Mesuré avant le correctif : 10 cas sur 10 en défaut — la barre des faces était
    posée en `position:absolute` DANS l'aperçu de la visionneuse (`media-preview.js`) ; elle
    recouvrait la barre d'outils du lecteur PDF et le haut d'un texte, l'image et la vidéo à tout
    l'écran. Désormais un **emplacement dédié** (`_sidesSlot`) entre la zone d'aperçu (qui défile)
    et le pied : faces puis vues de la face Pendant, jamais sur le contenu, toujours visibles. À
    tout l'écran, l'aperçu prend la hauteur RESTANTE (mise en page souple au lieu des hauteurs
    figées `100vh - 110/130/230px`, qui supposaient la barre posée sur lui) ; la marge commune
    des modales (`app_modern.css`, `margin-top: 70px !important`) ne décale plus la modale à tout
    l'écran — son bas sortait de 70 px. Le **volet** posait déjà sa bascule sous l'aperçu
    (`wama-inspector.js`, `_renderSideToggle`) ; le plein écran d'un élément EST la modale
    agrandie (la surcouche image `#wamaFullscreenOverlay` ne sert qu'aux galeries, sans faces).
    Gardes : scénario nocturne `common.preview_layout` (image, vidéo, audio, PDF, texte, Comparer
    × modale et tout l'écran × deux tailles d'écran : 24 mises en page, contre-épreuve sur HEAD
    ROUGE) ; chaque `<app>.preview` mesure la même règle sur la card réelle ;
    `tests_preview_entry.SidesSwitchHasItsOwnPlaceTest`. ~~⏳ Le volet recopie la construction de
    la bascule (`_renderSideToggle`, sans la face Pendant)~~ — ✅ soldé le jour même, bloc suivant.
  - ✅ **Les faces en ONGLETS AU-DESSUS de l'aperçu, la lecture qui SUIT la face — 2026-10-14→15**
    (`78c4c084` ; Fabien : *« je préférais l'esthétique de la preview du Transcriber avant […]
    quelque chose de moderne, dont le contenu se redimensionne correctement »*, puis : *« les barres
    latérales pour naviguer masquent une partie de la preview »*, *« quand je change d'onglet
    vidéo, la vidéo repart de 0 »*). La règle du bloc précédent change de côté, pas de principe :
    l'emplacement dédié est AU-DESSUS, jamais sur le contenu.
    - **Visionneuse** : `sidesBar` rend des onglets (`role=tablist`), répartis sur la largeur
      (bornés à 280 px à tout l'écran) ; une face texte a son cadre (`_textPane` : mots, Copier,
      Écouter — le même texte lu par la voix commune, `WamaAssistantVoice.speak`, 2026-11-18,
      `WAMA_QUALITE §2 M4` —, colonne de lecture, chasse fixe pour CSV/JSON) ; largeur selon la nature (`viewerKind`),
      hauteur = ce que laisse l'écran (`--wv-stage`) au lieu de 70vh/65vh figés ; ouvrir / plein
      écran / fermer dans l'en-tête ; flèches de navigation dans leurs MARGES (`has-nav`).
    - **Volet** : les mêmes onglets ; trop étroits, ils se RESSERRENT (`_fitFaceTabs` : icônes,
      l'onglet actif garde son nom, bulle au survol, défilement en dernier recours).
    - **La lecture suit la face** (`takeClock` / `giveClock`, volet et visionneuse) : même élément
      → même position et même état ; une face texte met en pause et garde la position.
    - **Défaut corrigé** (`wama-audio-player.js`) : `getAudio` rendait l'audio d'un conteneur
      REMPLACÉ sous le même id — l'onde et la lecture disparaissaient au retour sur l'entrée audio
      du volet pendant que l'ancien audio jouait hors du DOM ; `current` / `release`, et `seek` qui
      pose la position dès que le fichier est positionnable. ⚠ `/media/` n'est positionnable que
      servi par Apache (206) ; gunicorn direct répond 200 — un banc doit servir en 206.
    - Gardes : `tests_preview_navigation` (onglets, resserrement, largeur, lecture qui suit),
      `tests_audio_player_rebuilt` (conteneur reconstruit, position différée — contre-épreuve sur
      l'ancien code rouge), `common.preview_layout` (onglets au-dessus, flèches qui ne recouvrent
      pas l'aperçu, en séquence, 2026-10-16), `<app>.preview` joué sur le site réel (9 apps OK).
    - ⏳ Restes : le nombre de mots dans les onglets (il faudrait charger toutes les faces) ;
      l'habillage de la bascule Détection | Floutage et des encadrés du rapport de cohérence ;
      un geste nocturne de bout en bout pour « la lecture suit la face » (aujourd'hui : briques
      sous V8 + banc navigateur de session) ; l'aperçu construit à partir des BRIQUES UI (décidé :
      après la refonte visuelle).
  - ✅ **UNE brique d'aperçu, UNE bascule, UNE navigation — 2026-10-13** (Fabien : *« une seule
    brique commune de preview devrait suffire, contenant toutes les possibilités et s'adaptant à
    l'appel (filemanager, preview modale de card, volet droit, plein écran) »*, puis *« quand
    j'utilise les flèches pour changer de card, la preview ne se met pas à jour […] l'Imager a
    potentiellement 4 images par card […] et dans le filemanager. Avant c'était le cas »*).
    - **État mesuré avant** (navigateur, compte de test) : la brique était en DEUX morceaux — le
      rendu en ligne, Comparer et le suiveur Pendant vivaient dans `wama-inspector.js` (la
      visionneuse les empruntait à `WamaInspector`), le volet RECOPIAIT la bascule (sans Pendant)
      et Comparer. La visionneuse ouverte d'une card n'avait AUCUNE séquence : ←/→ ne faisaient
      rien, ↓ déplaçait la sélection du volet DERRIÈRE elle ; une génération de l'imager n'y
      montrait que son image représentative (« 4 fichiers »). La navigation inter-cards de
      l'imager avait disparu le 2026-08-31 avec `openImagePreview` (retirée pour « 0 appelant »
      au portage du mécanisme n°30 : la grille du volet ne naviguait plus qu'entre les images
      d'UNE card). Le gestionnaire détournait les flèches (bloc Filemanager ci-dessus).
    - **Désormais** : `media-preview.js` (`WamaMediaPreview`) porte tout l'aperçu — rendu en ligne
      (`renderInline`, `hydrateCardPreviews`), faces (`faceButtons`/`sidesBar` en deux densités,
      `compareFaces`/`compareView`, `followDuring`, `variantToggle`), visionneuse, plein écran, et
      UNE navigation : une SÉQUENCE (les cards de la file — onglet et filtre respectés, lot replié
      joignable ; les fichiers d'un dossier ; une galerie) puis les FICHIERS d'une sortie multiple.
      ←/→ et ‹ › vont fichier par fichier puis à l'élément voisin (en reculant, on arrive sur son
      dernier fichier) ; ↑/↓ sautent d'élément en élément ; la face regardée est gardée (Entrée,
      Sortie, une face de process, Comparer) ; une vignette ouvre l'élément sur SON fichier ;
      refermée sur une autre card, la visionneuse la désigne (`wama:preview-card`) et le volet la
      sélectionne. Le volet (`wama-inspector.js`), le gestionnaire de fichiers et la fenêtre de
      sélection n'en sont plus que consommateurs ; une modale ouverte garde le clavier (le volet
      et la pile de la file s'abstiennent — Échap ne désélectionne plus la card en refermant la
      visionneuse). `WamaInspector` garde les anciens noms en RENVOIS (`renderInlinePreview`…).
      Le CSS du composant a suivi (`media-preview.css`) ; deux règles du gestionnaire qui
      habillaient en fait la surcouche commune y sont reprises telles qu'affichées.
    - **Gardes** : `tests_preview_navigation` (pas de navigation, bascule en V8 ; une définition
      par fonction d'aperçu ; un seul écouteur de flèches) ; scénario nocturne
      `common.preview_navigation` (35 gestes sur cards fictives servies par la page, gestionnaire
      de fichiers réel, galerie et surcouche) et chaque `<app>.preview` passe d'une card réelle à
      l'autre, face gardée, volet resynchronisé, puis ↑/↓ DU VOLET refont son aperçu — 9 apps vertes, avatarizer écarté (sortie vidéo
      seule) ; contre-épreuves sur le JS de HEAD ROUGES (« 3 fichiers », aucune séquence, flèche
      détournée vers `f3.png`). Retraits : `REMOVAL_LEDGER R123`.
    - ✅ **Comparer, fichier par fichier — le même jour** (décision de Fabien sur proposition) :
      le titre nomme les DEUX fichiers confrontés (`compareTitle`, « source.jpg ↔ floutee.jpg ») —
      il gardait celui de la face d'avant, l'entrée ou « 4 fichiers » selon le chemin ; une sortie
      MULTIPLE se compare au fichier MONTRÉ (Comparer prenait toujours le premier) et ←/→ passent
      aux autres fichiers SANS quitter Comparer, puis à la card voisine ; revenir à la Sortie garde
      le fichier. Aucune brique neuve : `compareFaces` et `compareView` inchangés, le rendu
      (`_showCompare`) les appelle sur le fichier courant de la navigation commune. Le volet n'est
      pas concerné (il montre la grille, sans fichier courant : son Comparer prend le représentant).
      Gestes : 6 de plus dans `common.preview_navigation`, qui vérifient aussi que les médias
      AFFICHÉS sont ceux que nomme le titre ; contre-épreuve sur HEAD : ces 8 gestes rouges, les
      27 autres verts.
- **ETA** : `WamaEta` (1 moteur, 3 niveaux carte/batch/global) + backend apprenant `eta_estimator` +
  `ModelRuntimeStat`. ~~~9 apps enregistrent `record_run` (reader/anonymizer = front sans apprentissage).~~
  Les 10 apps apprennent (corrigé le 2026-10-31, mesuré) : `record_run` par `run_item_task`
  (`task_skeleton._record_eta` `:763-772`), clé déclarée par la glu (`'eta'` rendu par le process —
  ex. `reader/tasks.py:188` `reader_eta_key_size`, `anonymizer/tasks.py:23` `anonymizer_eta_key_size`).
- **Manifeste** : inspector adapter (mapping champs→clés canoniques), preview binding sur port,
  capacité `during_preview` (`streaming`, son doublon sans lecteur, retiré le 2026-10-06),
  profil ETA (unit + a-priori load/per_unit).

### F4 — Modèles IA  ⟷ `SPEC §F4`
- 🔴 **AVANT DE TOUCHER AUX CAPACITÉS OU AU TIRAGE — lire [`INPUT_MODEL_MATCHING.md`](../ui/INPUT_MODEL_MATCHING.md)**
  (appariement entrée↔modèle : vocabulaire canonique, `inputs_required`/`inputs_optional`, grisage UI
  `WamaInputMatch`). Ce document était **orphelin du graphe** jusqu'au 2026-07-30 : cité nulle part ici,
  alors que le skill `/port-app` annonce cette route comme « référence unique ». Conséquence vécue le
  30/07 : une session a réinventé des drapeaux de capacité ad hoc (`t2i`/`t2v`/`i2v`) faute d'avoir su
  que le vocabulaire canonique existait. **Une facette qui ne pointe pas vers son document de domaine
  produit exactement la duplication que la route combat.**
- **Catalogue** = `AIModel` (source unique), `capabilities` JSON canonique (`CANONICAL_CAPABILITIES`,
  `wama/common/utils/model_capabilities.py:38`). **Découverte** : `_discover_<app>_models()` importe le `model_config.py` de
  l'app et construit les capabilities (`model_registry.py`). **Déclaration app** : `<APP>_MODELS` + `*_DIR`.
- **Tirage runtime** : `settings.MODEL_PATHS → *_DIR → ~~HF_HUB_CACHE (avant import) →~~ cache_dir → from_pretrained`
  (backends imager conformes AGENTS.md) — **indépendant de `select_model()`**. ⚠ La mutation de
  `HF_HUB_CACHE` est INTERDITE depuis le 2026-09-03 (`AGENTS.md`, « le modèle par `cache_dir=`, ses
  dépendances par le cache partagé ») ; budget de mutations 0 (`tests_hf_cache_routing`).
- **Sélection VRAM-aware** `select_model()` (`model_selector.py:509`) : ~~**adoptée par 2/10** — composer
  (`auto_model.py:43`) + **transcriber depuis 2026-07-24** (`transcriber/backends/manager.py`,
  `_select_backend_via_model_manager` = fin adaptateur, **fallback intégral** sur la priorité statique si
  catalogue vide/model_manager KO ; pont granularité backend↔model_key via `_backend_for_model_key`).
  anonymizer a **son propre** sélecteur (dupliqué).~~ — constat de juillet, périmé : **remesuré le
  2026-10-22, les 9 apps à modèles** passent par la résolution commune (`resolve_model_choice` /
  `resolve_auto_key` / `select_model_id`, puis la porte `backend_for_key` / `backend_instance_for_key`)
  — le détail par app est au §F4b ci-dessous (étapes ②–⑧). Converter = **pas de modèle**
  (ffmpeg/pandoc) → `models: null` doit être toléré.
- **Reclaim/coordination VRAM** — ✅ **UNIFIÉ 2026-07-31** (`1c31c94`). Le diagnostic « adopté 1/10 »
  était trompeur : le problème n'était pas l'adoption mais **TROIS mécaniques concurrentes**, dont deux
  dans le même fichier — (1) le registre `_VRAM_UNLOADERS`, (2) `MemoryManager._unload_<app>_model()` +
  `_unload_all_backends()` qui énuméraient les apps EN DUR (une app adoptant (1) était invisible de (2)
  et réciproquement ; le transcriber était dans les deux, logique écrite deux fois), (3)
  `resource_governor.release_vram(owner)`, **homonyme exact** de `MemoryManager.release_vram(exclude)`
  mais de sémantique opposée (effacer une ligne de comptabilité Redis vs décharger réellement).
  Trois des unloaders en dur (anonymizer, synthesizer, enhancer) faisaient un `gc.collect()` puis
  retournaient **`True`** : succès annoncé, rien libéré, **indétectable**.
  **Levier retenu** : `BaseModelBackend` enveloppant déjà `load`/`unload` à toute profondeur, il tient
  désormais un registre d'instances résidentes (`_LIVE_BACKENDS`, WeakSet) et **enregistre l'unloader de
  l'app à la première résidence réelle** → 6 apps couvertes **sans boilerplate**, présentes et futures.
  Déclaration explicite réservée au hors-contrat (~~describer/BLIP en variable de module,~~
  transcriber/pyannote seul, `transcriber/apps.py:29` — corrigé le 2026-10-31 : BLIP du describer est
  passé au contrat, `common/backends/blip_backend.py:22` `BlipBackend(BaseModelBackend)`), **dans l'`apps.py` de l'app** — auparavant le model_manager devait connaître
  les internes de chaque app. `unload_model()` route par préfixe d'app et répond `False` en l'absence
  d'unloader. Hors process (sous-processus) → `vram_reservation` (avatarizer).
  ⚠ Non applicable au synthesizer : il ne charge **rien** en process (aucun `torch`, aucun
  `from_pretrained` — tout part au service TTS).
- **Redondances** : ~~`ModelType`/`ModelSource` dupliqués (`models.py` + `model_registry.py`)~~ —
  constat périmé depuis le 2026-08-05 (`a28687a8` : une seule énumération, celle du modèle Django,
  ré-exportée par `model_registry.py`) ; relevé et corrigé le 2026-10-22, avec le retrait du
  contrôle qui les comparait (R173) ; capabilities canonicalisées dans la découverte, pas dans les
  `model_config` d'app.
- **Manifeste** : `models.{consumes, selection:{strategy: select_model|app_custom|fixed, requires, classes,
  priority, prefer_loaded}, paths_key, capabilities_vocab}`.
- **Contrat de backend commun** (`common/backends/base.py::BaseModelBackend`) : cycle de vie
  `load/is_loaded/unload/process`, dépendances déclaratives (`REQUIRED_PACKAGES` → `missing_packages()` /
  `is_available()` / `pip_install_spec()`), et **déclaration automatique de l'empreinte VRAM** au gouverneur
  via `__init_subclass__` (cf. `ROADMAP.md` §Gouvernance des ressources). Depuis le **2026-08-12**, cette
  déclaration porte aussi **l'identité du modèle** (clé d'owner `<backend>:<pid>#<model_key>`) et
  `process` est enveloppé à son tour pour horodater l'USAGE — c'est ce qui rend la RÉSIDENCE et
  l'INACTIVITÉ visibles d'un process à l'autre (`resident_models()` / `idle_models()`), là où
  `AIModel.is_loaded` ne pouvait rien dire : rien ne l'écrit, et un singleton Python ne traverse pas
  les process. **ADOPTION 7/10 apps au 2026-07-29** (depuis : + describer, BLIP au contrat ; tous les
  backends vivent sous `wama/common/backends/` — compte non remesuré le 2026-10-31) — imager,
  **transcriber** (2026-07-29 : `SpeechToTextBackend` était un contrat CONCURRENT hérité d'`ABC`, ses
  3 moteurs échappaient donc à tout le mécanisme, + `PyannoteDiarizerBackend`), **anonymizer** (29/07 :
  aucun `backends/`, 3 porteurs de modèle rattachés par `DetectionBackend`), enhancer, reader, composer.
  ⚠ Règle : une app qui a besoin d'un contrat plus riche **spécialise** `BaseModelBackend` (verbe métier +
  capacités), elle n'en redéfinit JAMAIS un à côté. Le point de levier est la **classe intermédiaire** :
  `__init_subclass__` enveloppe les `load`/`unload` à n'importe quelle profondeur, donc rattacher
  l'intermédiaire couvre TOUS les backends concrets sans les toucher (3 classes → 7 backends le 29/07).
  ⚠ **Piège** : mapper le verbe historique par délégation (`def load_model(self, *a, **k): return
  self.load(*a, **k)`), JAMAIS par alias de classe (`load_model = load`) — l'alias capture la fonction
  avant l'enveloppe, et le mécanisme devient présent mais inopérant.
- **Modèles hors process** (sous-processus, service séparé) : l'héritage ne s'y applique pas — rien n'est
  résident dans le worker. Brique dédiée `resource_governor.vram_reservation(owner, gb)` (contextmanager).
  Adoptée par **avatarizer** (MuseTalk + CodeFormer en `subprocess`) ; reste le **service TTS**, dont la
  déclaration doit venir de l'intérieur du service. Cf. `PROJECT_STATUS.md` §0 (3quinquies).
- **⚠ À réintégrer depuis l'archive** : le détail par backend (ex-`BACKEND_CARTOGRAPHY.md`) n'a pas été
  re-tracé en profondeur ici — pointeur `docs/construction/archive/BACKEND_CARTOGRAPHY.md` en attendant sa fusion en F4.

#### ✅ F4b — Les OPTIONS du select viennent du catalogue (ouvert le 2026-08-31 comme « la DERNIÈRE JAMBE manquante », soldé le 2026-10-07 : 9/9 apps à modèles)

> *Titre corrigé le 2026-10-31, mesuré : `options_source="catalog"` déclaré dans les `params.py` des
> 9 apps à modèles (anonymizer, avatarizer, composer, describer, enhancer, imager, reader,
> synthesizer, transcriber — ex. `anonymizer/params.py:99`, `composer/params.py:44`). Le diagnostic
> du 31/08 ci-dessous est conservé comme trace datée.*

> **La route n'est PAS à double sens — et le dire ainsi était une erreur de ma part (recadrage
> Fabien, 31/08).** Le sens est unique et il est celui écrit ci-dessus : *déclaration d'app
> (`<APP>_MODELS`) → `_discover_<app>_models()` → catalogue `AIModel` (source unique, enrichi de
> ce que l'app ignore : licence, VRAM MESURÉE, provenance, `composition`, état d'installation)*.
> Ce qui manque n'est pas une inversion, c'est **une NON-ADOPTION de la dernière jambe** — la même
> maladie que « `select_model()` adoptée par 2/10 » tracée trois lignes plus haut, jamais comptée
> pour les OPTIONS. Le catalogue sert déjà les MÉTA (aide, VRAM, capacités, grisage) ; il ne sert
> pas encore **l'inventaire proposé à l'utilisateur**.

**Mesure (balayage des 10 apps, `file:line` à l'appui)** — d'où vient la LISTE d'options :

| Source de la liste | Apps |
|---|---|
| **Catalogue** (`get_registry_models`) | **imager, domaine VIDÉO seulement** (`imager/views.py:183`) — **1/10** |
| Constante en dur de l'app | synthesizer (`common/tts/constants.py:25`, 4 entrées) · avatarizer (emprunte la même) · enhancer (`models.py:39`) · composer (`COMPOSER_MODELS`) · reader (`models.py:18`) · imager-image (`diffusers_backend.SUPPORTED_MODELS`) |
| Classes de backend | transcriber (`backends/manager.py:51`) |
| **Scan disque** (hors catalogue) | anonymizer (`utils/model_manager.py:317`) |
| Aucun select | describer, converter (N/A) |

⚠ **`get_registry_models` (`model_selector.py:871`) est la SEULE brique catalogue→options, et elle
n'a qu'UN consommateur applicatif** (vérifié par grep exhaustif). Elle existe, elle marche, elle
n'est pas câblée.

**La PREUVE que c'est bien la jambe qui manque, et pas un défaut de conception** : les
« re-clés par app » de [`INPUT_MODEL_MATCHING.md §5`](../ui/INPUT_MODEL_MATCHING.md) — synthesizer
`ENGINE_CATALOG_KEYS` (xtts_v2↔coqui-xtts), enhancer suffixe `_fp16`, transcriber
`_backend_for_model_key`, anonymizer double clé `type/fichier`. **Ces tables de traduction
n'existent QUE parce que les valeurs d'option ne sont pas les clés du catalogue.** Si les options
venaient du catalogue, il n'y aurait rien à re-clé. Elles sont la cicatrice du raccourci, pas une
pièce de l'architecture — et elles disparaissent avec lui.

**Le BLOQUANT technique à traiter en premier (sinon le câblage ne montrera rien)** : `model_sync`
réécrit `capabilities` EN ENTIER depuis la découverte (`model_sync.py:206` au 31/08 ; depuis, la
règle « ne jamais écraser un fait curé par une absence » est en `model_sync.py:411-415`). Un modèle installé
par la prospection et catalogué par le **balayage générique des snapshots HF** naît donc avec
`capabilities={}` et `backend_ref=''` — invisible d'un filtre par capacité. Vécu le 31/08 :
Kokoro-ONNX, chatterbox et Audio8 sont au catalogue, licenciés, avec `composition`… et sans une
seule capacité. **Il faut que le manifeste puisse POSER les capacités d'un modèle qu'aucune app ne
déclare**, et que le sync les préserve — exactement le partage déjà en vigueur pour
`composition`/`license` (projetés par le manifeste, préservés par le sync) ; `capabilities` est le
seul champ resté du côté « découverte seule ».

**Route CIBLE (4 maillons, rien à inventer)** :
`manifeste model (identity + capabilities + composition.runtime)` → `catalogue AIModel` (la
découverte gardant les FAITS : présence, format, taille, VRAM mesurée) → `get_registry_models`
**filtré par CAPACITÉ** (`task`/`modalities`/`inputs`, jamais par `source` — un modèle sert
plusieurs surfaces : l'avatarizer emprunte le parc TTS, l'assistant vocalise, le studio et le Lab
consomment) → `params.py` déclare `options_source: "catalog"` → `WamaParams` rend le select
(mécanisme `OPTION_SOURCES`, `wama-params.js:969`, `PAGE_OPTION_SOURCES` `:1266`, **déjà déclaratif et déjà extensible**).
Au lancement, le backend est dispatché par `composition.runtime.engine` — deux précédents qui
tournent : `AudioCppBackend` (Music3) et `KokoroOnnxBackend` (31/08).

**Ordre de portage** (chaque étape livrable seule) : ① socle sans changement d'UI (capacités au
manifeste + filtre par capacité + source `catalog`) ; ② **synthesizer** (pilote — ⚠ piège :
`VoiceSynthesis.tts_model` porte `choices=`, donc *toute liste dans un champ de modèle exige une
migration* : preuve par l'absurde que la liste ne doit pas y vivre) — ✅ **livrée le 2026-09-01** ;
③ **avatarizer** (valide le multi-surface) — ✅ **livrée le 2026-09-01** ; ④ composer + reader
(déjà rendus par WamaParams : seule la source change) — ✅ reader le 2026-09-08, composer le
2026-10-01 (`composer/params.py:30`) ;
⑤ enhancer (7 modèles déclarés **4 fois**) — ✅ **livrée le 2026-10-06**, cf. ci-dessous ; ⑥ imager (aligner l'image sur la vidéo, replier les
8 `SUPPORTED_MODELS` sur `composition.runtime`) — ✅ **livrée le 2026-09-29**, cf. ci-dessous ; ⑦ transcriber (pont backend↔catalogue) — ✅ **livrée le 2026-09-30**, cf. ci-dessous ;
⑧ anonymizer (scan disque conservé en repli jusqu'à preuve) — ✅ **livrée le 2026-10-07**
(`anonymizer/0036`, `anonymizer/params.py:97-99` ; le scan disque subsiste dans la découverte,
`anonymizer/utils/model_config.list_available_yolo_models` — le second balayage, celui du module
de téléchargement de l'app, est retiré le 2026-11-06, `REMOVAL_LEDGER R221`) ; ⑨ surfaces transverses (assistant,
studio, Lab — `cam_analyzer` n'a **aucun** usage du catalogue : chantier à part).

##### ✅ Étapes ② et ③ LIVRÉES le 2026-09-01 (`c27f134e`, `b039ec51`)

**Mesure d'entrée** : catalogue **7** moteurs TTS, app **4**. Les 3 invisibles étaient installés
et licenciés — dont **Kokoro-ONNX**, posé la veille par la chaîne (3,3 s de chargement contre
87,9 s pour le `.pt`) et inchoisissable. **Après** : 7 servis, `model_options_catalog` **VERT**
sur synthesizer (77/78) ET avatarizer (77/78) ; grille **6 ROUGE / 1 PARTIEL / 2 VERT / 1 N/A**.

- **Espace de clés unifié** : la valeur stockée est la clé catalogue ENTIÈRE
  (`synthesizer:kokoro`) — **103 lignes réelles migrées** (98 `VoiceSynthesis` + 5 `AvatarJob`,
  migrations `synthesizer/0019` et `avatarizer/0012`, transformation PURE). `engine_for_model`
  reste tolérant au suffixe nu, définitivement. Les tables de re-clé perdent leur raison d'être.
- **Dispatch par `composition.runtime.engine` désormais UNIFORME** — il ne l'était pas : les 3
  modèles orphelins en portaient un, les 4 déclarés par une app n'en avaient **aucun**. La
  découverte sait le dire, en lisant `SYNTHESIZER_MODELS[*]['engine']` (aucun 5ᵉ lieu de
  déclaration) ; `model_sync` n'écrase plus `composition` par une absence — **la règle « ne
  jamais écraser un fait curé par une absence » que la clôture du 31/08 signalait manquante**.
  Le service TTS n'ayant pas Django, le moteur déclaré lui est **passé** (champ `engine` du
  contrat HTTP).

⚠ **Deux demi-jambes du socle trouvées EN PORTANT** — le socle du 31/08 les avait laissées
ouvertes sans que rien ne rougisse : (1) **`Param.options_query` n'existait pas** — le lecteur
(`_optionQuery`) et l'endpoint étaient livrés, mais **aucun schéma ne pouvait l'émettre** ;
(2) `ui_meta._engines()` se disait « ce que le select propose RÉELLEMENT » en dérivant d'une
liste en dur — 4 moteurs là où l'utilisateur en voit 7, privant les 3 nouveaux de descriptif et
d'appariement, **en silence**. *Une jambe livrée aux deux bouts et absente au milieu se voit
seulement quand on s'en sert.*

⚠⚠ **Retirer `choices=` n'est pas un geste local** : le champ perd aussi `get_FOO_display()`
(4 appelants en 500, attrapés par les tests) **et** toute option pour un select rendu par
`WamaParams` depuis `derive_from_model` — l'avatarizer, que je croyais hors périmètre, se
serait ouvert sur une **liste déserte**. *Un select vide ne lève pas.* Suivre TOUS les lecteurs
du champ, pas seulement l'app qu'on porte.

~~**Reste ouvert** : 2 des 7 moteurs (`chatterbox-tts`, `transformers-remote-code`) n'ont
**aucun backend** — leur grisage relève de l'arbitrage « défaut constaté ».~~
✅ **TRANCHÉ le 02/09 (Fabien) : pas de grisage à la main — un SYSTÈME qui VÉRIFIE.**
Inventaires de moteurs enregistrés par les producteurs (`common/backends/manager.py` :
`register_engine_inventory` — synthesizer y met `ENGINE_BACKENDS`, la table du dispatch
réel ; composer `audio-cpp`), verdict `backend_missing()` PERMISSIF (seul le POSITIVEMENT
inlançable — moteur déclaré qu'aucun inventaire ne sert — est condamné) et RELU à chaque
appel : **un backend ajouté ré-autorise tout seul**, rien à dégriser. Deux consommateurs :
`select_model` EXCLUT du tirage (un choix inlançable est toujours faux — vécu : chatterbox
prévu à curseur 50) ; le select AFFICHE grisé avec la raison (lister n'est pas pouvoir
choisir). ⚠ Composition des DEUX grisages mesurée au smoke : `wama-input-match` réécrivait
disabled/title à chaque change et effaçait le verdict serveur — marqueur
`data-backend-missing` émis par le fill, respecté par l'appariement. ⚠ Limite ASSUMÉE de
la permissivité : un modèle SANS moteur déclaré (Qwen3-TTS fraîchement tiré) n'a pas de
verdict — déclarer son `composition.runtime.engine` (manifeste) le fait entrer au système.
⚠ **LEVÉE le 2026-09-29 (décision Fabien)** pour les lignes du BALAYAGE GÉNÉRIQUE : remesuré, 2
modèles sur tout le catalogue n'ont pas de moteur, les deux inexécutables — un modèle sans moteur
qu'aucune app ne porte est désormais GRISÉ (`backend_missing`, critère = la source, jamais
`backend_ref`).
⚠ **Un second verdict le 2026-10-28 (décisions de Fabien) : un DÉFAUT MESURÉ**, qui grise et
exclut du tirage aux deux mêmes endroits, avec SA raison (1ʳᵉ entrée : `albert:whisper-large-v3`,
« omet la parole lointaine », `WAMA_QUALITE`). Le matin, une table du code
(`model_quality.DECLARED_DEFECTS`) ; ✅ **le soir, la version SYSTÈME** — et c'est la réponse à
« pas de grisage à la main » : le système MESURE et PROPOSE, un administrateur VALIDE, parce
qu'un score de qualité ne fait jamais un gate automatique (`ROADMAP §16.5`, garde-fou n°2). Une
mesure sans référence d'un process (`ProcessSpec.checks`, toute app) qui déclare un `defect_label`
prend un modèle en défaut quand, sur la MÊME entrée et avec les MÊMES réglages (tous les sélecteurs
de modèle de l'app mis à part, `auto_model.catalog_fields`), un autre modèle franchit le seuil avec
`DEFECT_MARGIN` d'avance (`model_quality.defect_evidence`, lu sur les lignes d'exécution) → un
manifeste `model` portant `quality.defect` entre dans « Propositions à valider »
(`propose_defect`, appelé par `run_checks`) → validé, il se projette sur la ligne du catalogue
(`extra_info['quality_defect']`, collant au sync) que lit `declared_defect`. La table du code est
partie ; le défaut d'Albert vit sur sa ligne, porté par son manifeste. Les résultats d'avant les
mesures se mesurent par la même route (`manage.py measure_checks`).

> ### ✅ SUITE DU 2026-09-04→07 — le lien est passé du DÉCLARATIF au RÉSOLU
>
> Le §ci-dessus décrit le verdict (« ce moteur est-il exécutable ? »). Trois manques y
> subsistaient, tous mesurés puis fermés :
>
> **① L'inventaire n'agrégeait que 2 producteurs enregistrés à la main** (synthesizer, composer)
> alors que les backends déclaraient 18 moteurs. Un modèle exigeant `pyannote` recevait donc
> « moteur sans backend installé » — FAUX, et masqué par `backend_ref`. L'inventaire est
> désormais **DÉRIVÉ** des déclarations `BaseModelBackend.ENGINE`
> (`services/backend_inventory.declared_engines`) : **8 → 25 moteurs exécutables**.
>
> **② `backend_ref` ABSOLVAIT.** Le court-circuit `if model.backend_ref: return None` de
> `backend_missing()` est RETIRÉ (05/09) : le champ porte un nom d'APP, donc une appartenance,
> jamais une exécutabilité. Mesuré avant de toucher — sur 174 modèles, **un seul** change de
> verdict, et il devient juste. La contrepartie tient : un modèle SANS moteur déclaré reste NON
> condamné (sans elle, le retrait en aurait grisé 159 d'un coup). ⚠ *Constat du 05/09 — la
> contrepartie est LEVÉE le 2026-09-29 pour le balayage générique : 2 modèles sans moteur sur
> tout le catalogue (cf. ci-dessus).*
>
> **③ Le moteur seul ne suffit pas comme CLÉ.** `diffusers` est piloté par **8** backends de
> l'imager, `transformers` par **4** de 4 apps : résoudre par moteur rendait « le premier venu »
> — un modèle Mochi servi par CogVideoX, silencieusement. `SUPPORTED_MODELS` tranche, et
> `backend_for_model()` (`common/backends/manager.py`) est le point d'entrée que les apps doivent
> employer : **elles demandent un backend pour leur MODÈLE, plus jamais un module par son chemin**.
> C'est ce qui rendra l'emplacement physique des backends indifférent lors de leur passage au
> substrat transversal.
>
> **Mesure vivante** : `manage.py check_backend_links` — 108/116 modèles déclarent leur moteur
> (14 la veille), **97 résolvent leur backend réel**. Les 11 restants sont NOMMÉS : 10 Ollama
> (le démon n'est pas du code Python qu'on charge) et chatterbox (aucun backend n'existe).
>
> **④ (2026-09-30) « Le moteur est exécutable » ne disait pas « CE modèle l'est ».** FrWhisper,
> LinTO et Kyutai STT, installés « poids seulement » par l'assistant, déclarent `transformers` —
> moteur bien servi, par Qwen3-ASR, **seul** backend de transcription de ce moteur : la règle 1
> (« un seul candidat → c'est lui ») les lui confiait, et le select les proposait lançables.
> Deux règles, **bornées aux contrats de tâche LIANTS** (`TASK_CONTRACTS`) : (a) le candidat
> unique qui DÉCLARE sa liste (`SUPPORTED_MODELS`) ne sert que ses modèles
> (`backend_inventory.resolve_entry`) ; (b) `backend_missing` grise un modèle dont le moteur
> existe mais qu'aucun backend du contrat ne sert — seulement si le VIVIER connaît ce moteur
> (un moteur hors processus, déclaré par un inventaire de noms, reste permissif). Mesuré sur
> tout le catalogue : **exactement FrWhisper et LinTO** changent. Généralisée à toutes les
> tâches, (a) cassait `transcriber:pyannote-diarization` (hors contrat liant). ⚠ Kyutai n'a
> **aucune capacité** au catalogue (tâche vide) : aucune règle ne le voit — donnée à compléter
> à son installation. Coût : la lignée d'une classe est mémorisée pour le processus, le verdict
> une minute (sans quoi une liste d'options coûtait 10 à 15 s sur `/mnt/d`, mesuré).
> Un moteur DISTANT (`albert`) sert toutes les tâches de son fournisseur : un backend lié à un
> contrat n'y exécute que sa tâche (filtre réservé aux moteurs distants — généralisé, il
> déplaçait 8 routages, dont `imager:qwen-image-edit`).
>
> ⚠ **Deux apps gardaient leurs backends HORS de `<app>/backends/`** — anonymizer dans `core/`,
> enhancer dans `utils/` — donc invisibles au registre, et leurs **57 modèles** hors d'atteinte.
> Déplacées le 06/09. *Un invariant ne vaut que sur le périmètre qu'il balaie* : la garde « tout
> backend concret déclare `ENGINE` » passait au vert sans voir ces quatre-là.

##### ✅ Étape ⑥ LIVRÉE le 2026-09-29 — l'imager, image ET vidéo

**Mesure d'entrée** : 30 générations, 19 valeurs distinctes (5 `auto`, 13 identifiants nus présents
au catalogue sous `imager:<id>`, 12 lignes de modèles RETIRÉS du parc) ; aucun réglage de volet
ne stockait de modèle. Le domaine `task=text-to-image,image-to-image` rend **exactement les 8
modèles** de l'ancienne liste (`DiffusersBackend.SUPPORTED_MODELS`) **plus Supra2-IMG**, installé
depuis le model manager et jusque-là inchoisissable ; `text-to-video,image-to-video` rend les 5
modèles vidéo, plus un modèle sans route (grisé par `backend_missing`).

- **Options par TÂCHE, jamais par source** (`params.py`, deux domaines) : `options_source="catalog"`,
  `options_auto=True`. Valeurs = **clés entières** — migration `imager/0023`, transformation PURE
  comme `synthesizer/0019`, lignes orphelines préfixées comme les autres (décision de Fabien),
  écrite en `update()` : le `save()` du modèle normalise désormais lui-même, il déferait
  l'annulation.
- **`options_group="category"`, regroupement GÉNÉRIQUE** (`api_model_options`) : la capacité
  canonique `category` (vocabulaire fermé `CATEGORY_LABELS`) range quelques modèles en optgroup
  — les logos de l'imager, 1ᵉʳ consommateur ; les autres restent hors groupe, en tête, et
  « auto » les rejoint (il n'entre jamais dans un groupe nommé). Remplace les groupes
  Images/Logos/Vidéos écrits dans la vue.
- **Tirage « auto » par capacité, sans `source='imager'`** : il tire dans le MÊME lot que le
  select, donc rend une clé entière (`select_model` exclut déjà un modèle sans backend).
- **Lancement : la classe DÉRIVE du moteur déclaré** (`backend_for_key`, règle dans
  `tasks._image_backend_for`). La liste de PRÉFIXES `qwen-image*`/`flux2-klein*` qui seule
  passait par la résolution est tombée : un backend générique du manager d'app est servi en
  instance partagée (comme avant), un backend dédié s'instancie, une clé d'une autre source non
  résolue ARRÊTE en le disant. Le backend reçoit toujours l'identifiant qu'il connaît.
- **Card** : le modèle est un chip du schéma (`chip=True`) — `card_chips` résout la clé en
  libellé du catalogue ; la ligne qui affichait la valeur brute est retirée du gabarit.
- **Retirés** : `fillModelChoices` (JS), `model_groups_json` (vue + gabarit), le bloc de liste de
  modèles lu sur le backend dans la vue.

⭐ **Brique commune née du portage : `common/utils/model_keys.py`** (mécanisme `model_keys`). La
conversion clé↔identifiant était réécrite une douzaine de fois avec DEUX sémantiques —
`split(':', 1)` rend `qwen3:4b` pour `ollama:qwen3:4b`, `rsplit` rend `4b`. Seul le premier
segment est la source, reconnue au vocabulaire `ModelSource`. Consommée par l'imager, l'ETA
(`make_key` : `huggingface:org/x` devenait `synthesizer:huggingface:org/x`) et
`declaration_for` (rétablie, avec ses appelants cette fois). ⚠ Les autres conversions à la main
s'y rallient au fil des portages — pas en passe aveugle.

⚠⚠ **Un défaut COMMUN latent trouvé en portant** : l'aide du modèle (`wama-model-help.js`) et
`cap_from` (`wama-params.js`) indexaient la méta du catalogue par identifiant NU d'une seule
source — donc **muets pour tout select à clés entières** (synthesizer, avatarizer depuis le
01/09). Corrigé pour tous : la méta est lue sur le DOMAINE du select (`_catalogDomain` =
son `options_query`) et indexée sous les deux formes. *Une brique jugée sur un seul consommateur
ne dit rien des suivants.*

Restent, assumés : le `BackendManager` propre à l'imager (distinct du `BackendManager` commun) ;
pas de prévision « auto » sous les deux selects — une liste multi-tâches se tait plutôt que
d'annoncer un modèle que le lancement ne retiendrait pas (règle du 27/09).

##### ✅ Étape ⑦ LIVRÉE le 2026-09-30 — le transcriber, au grain MODÈLE (décision de Fabien)

**Mesure d'entrée** : 271 cards — 83 `whisper`, 1 `qwen_asr`, 1 `vibevoice` (noms de MOTEUR), 33
`auto`, 153 déjà en clés (posées par l'assistant et `asr_eval_corpus`). Le domaine
`task=transcription` rend 11 modèles, sources confondues (dont FrWhisper/LinTO grisés, ④).

- **Schéma** : `options_source="catalog"`, `options_query={task: transcription}`, `options_auto`,
  `options_cloud` (Albert au menu pour qui a une clé), `help_source` ; plus de `choices` statiques ;
  ~~`options_domain` GARDÉ — la porte des outils valide et annonce (`backend_choice_values` : lançables
  du domaine + distants + anciens noms tolérés).~~ ✅ **RETIRÉ le 2026-10-07** (décision de Fabien,
  « une route unique ») : un seul utilisateur, une règle pour toutes les apps — sans `choices`, la
  porte ne refuse rien et l'outil n'annonce rien (l'assistant passe par `list_ai_models`), `save()`
  normalise, le lancement refuse ce que rien ne sert (REMOVAL_LEDGER R108). Les lectures serveur
  du domaine déclaré passent par `param_schema.catalog_options`.
- **Valeurs = clés** : `Transcript.save()` normalise (`catalogue_value`), migration `0027`
  (champ 32 → 128 : `huggingface:linagora/linto_stt_fr_fastconformer_pc` = 51 ; transformation
  PURE, correspondance recopiée). Un ancien nom de moteur devient le modèle que ce moteur chargeait
  par DÉFAUT — `LEGACY_ENGINE_MODELS` : whisper → large-v3, `qwen_asr` → 1.7B (le JS disait 0.6B :
  faux), `nemo` → Parakeet v3, vibevoice → vibevoice-asr. Les préférences du volet se lisent dans
  le même espace.
- **Lancement** : le moteur se RÉSOUT par le catalogue (`backend_for_key` → nom enregistré) ; la
  table par SOUS-CHAÎNE (`'qwen' in mk` → qwen_asr…) est retirée — elle n'existait que parce que
  les options n'étaient pas des clés. Un modèle que rien ne sert est REFUSÉ, jamais remplacé.
  « auto » : `resolve_auto_key(item=…)` — brique commune, curseur de la card, distants du profil,
  Whisper d'abord, et les entrées que la card FOURNIT (`work_audio`) : `describer:whisper`, qui
  exige `work_file` et s'annonce à 0,3 Go, n'emporte plus le palier Whisper (mesuré).
  ✅ **2026-10-01 — la PRÉVISION dit enfin le tirage** : la politique et l'entrée fournie vivaient
  dans le gestionnaire, lues par le seul lancement ; après la relance, le select annonçait
  Qwen3-ASR quand le lancement tirait Whisper. Elles se DÉCLARENT au schéma
  (`options_resolution` : `priority`, `available_inputs`), le lancement les lit
  (`auto_model.declared_resolution`), le navigateur les transmet à l'endpoint qui les passe à la
  prévision. Garde : `ThePreviewSaysWhatTheLaunchDrawsTest` (avec contre-épreuve).
  ✅ **2026-10-14 — le BESOIN de l'élément, 3ᵉ clé (`needs`)** : `{capacité: champ}` — le modèle
  tiré doit porter la capacité à la VALEUR d'un champ de l'élément (enhancer : `scale` ←
  `upscale_factor`). Le lancement lit le champ sur l'élément, le navigateur le lit dans le
  formulaire (`needs=scale:4`) et rafraîchit la prévision quand il change ; le lot se restreint
  AVANT le classement (`auto_model.need_candidates`), la LISTE jamais. Une liste multi-tâches
  (« agrandir, débruiter ») prévoit dès que ses besoins voyagent. Le filtre par facteur qui vivait
  dans l'enhancer seul (`media_candidates`, `REMOVAL_LEDGER R131`) disparaît : la prévision se
  taisait. ⚠ Trouvé au passage : `select_model_id` passait la chaîne « upscale,denoise » ENTIÈRE à
  `model_type_for_task` → aucune catégorie → `select_model` refusait → l'« auto » de l'enhancer
  rendait son REPLI quel que soit le curseur depuis le 06/10 ; la règle du listage est remontée
  (`models.model_type_for_tasks`, un seul lieu). Gardes : `tests_auto_model.DeclaredNeedsTest`,
  `MultiTaskDomainDrawTest` (contre-épreuves rouges).
  ✅ **2026-10-28 — la SPÉCIALITÉ, 5ᵉ clé (`specialization`)** : `select_model(specialization=…)`
  écarte d'un lot généraliste un spécialiste (translategemma) et ne retient que lui quand on la
  demande. La glu écrite à la main du Translator la passait en argument — sous une graphie
  (`specialisation`) que le sélecteur ne connaît pas. Elle se DÉCLARE au schéma, valeur unique
  (`SCALAR_RESOLUTION_KEYS`, avec `voice`), et dit au rôle `codegen` le MÉTIER de l'app : une
  spécialité déclarée lui montre la brique de ce métier à la place de l'appel LLM nu
  (`run_codegen.BRICKS_BY_TRIGGER`, `translation` → `translator.translate_text` /
  `translate_document`). Garde : `tests_translator.TranslationIsDeclaredNotWrittenTest`.
- **Retirés** : l'endpoint `/transcriber/backends/` et `get_backends_info`, `loadBackendsAsync`,
  les deux recopies d'options vers les modales, `#backendHelp` et son pont `data-selected`, et le
  grisage de la diarisation par `WamaModelCaps` — il la désactivait pour WHISPER (le catalogue dit
  `supports_diarization: False`), avec un motif contradictoire ; tout moteur qui ne diarise pas
  passe par pyannote depuis `ceb247e7`.
- **Card** : le chip montre le modèle QUI A TOURNÉ (`model_key`, libellé du catalogue), signale un
  modèle demandé qui n'a pas tourné ; l'ETA apprend toujours sous le nom du moteur (`engine_name_for`).
- **Gardes** : `transcriber/tests_model_select` (13) + fixtures de catalogue partagées
  (`transcriber/catalogue_fixtures`, les lignes déclarent leur moteur comme en production).

⚠ Deux données du catalogue restaient à corriger À LEUR SOURCE, hors de ce portage : Kyutai STT n'a
aucune capacité (installé sans manifeste — la chaîne d'intégration, rejouée par une autre instance
le 2026-10-01) ; `describer:whisper` s'annonçait « whisper-base » alors que le describer passe par
large-v3 — ✅ **retiré le 2026-10-01** (`REMOVAL_LEDGER` R28) : le describer transcrit par
`transcriber:whisper`, le menu n'a plus de doublon.

##### ✅ Étape ⑤ LIVRÉE le 2026-10-06 — l'enhancer (image/vidéo), sur le patron de l'imager

**Déclencheur** : un agrandisseur installé par la chaîne de prospection (Swin2SR,
`huggingface:onnx-community/…`) était au catalogue, lançable, et absent du select — le domaine
était `source='enhancer'` + `model_type` (2026-09-08). **Mesure d'entrée** : 8 `Enhancement`, une
valeur (`RealESR_Gx4`) ; le domaine par tâche `upscale,denoise` rend exactement les 7 modèles
d'avant plus Swin2SR, tous lançables.

- **Options par TÂCHE, une déclaration** (`enhancer/utils/auto_model.MEDIA_SPEC`, que `params.py`
  reprend et que le tirage lit) ; plus de `choices` ni de domaine de porte — comme l'imager, un
  identifiant nu posté par une surface d'avant est normalisé par `Enhancement.save()`.
- **Valeurs = clés** : migration `enhancer/0018` (champ 32 → 128, transformation PURE, à
  appliquer AU REDÉMARRAGE — l'ancien code recomposerait `enhancer:enhancer:…`).
- **Tirage** : `resolve_model_choice` sur le domaine par tâche (clé entière) ; le facteur filtre par
  le domaine de l'agrandissement de sortie (`output_formats.UPSCALER_SPEC`) — un seul besoin.
- **Lancement** : `media_backend._upscaler_for` lit la clé (`catalog_key` pour un identifiant nu,
  dont la passe de débruitage `IRCNN_Mx1`) et passe `model_id` au backend ; le nom de fichier et la
  clé ETA gardent l'identifiant (historique appris intact).
- **Volet** : pré-rendu par `get_registry_models` (la brique de l'endpoint, même geste que
  `tts_engine_choices`) ; préférence mémorisée lue en clé ; méta d'appariement par tâche
  (`input_match_meta(task=…)`) pour le média, par source pour l'audio (inchangé).
- **Backend** : `AIUpscaler.SUPPORTED_MODELS` nomme un modèle installé par son `model_key` et RIEN
  d'autre ; facteur, VRAM et fichier se lisent au registre (`PROSPECTION_PIPELINE §2026-10-06`).
- **Gardes** : `enhancer/tests.CatalogueKeysTest` + `CatalogueKeysMigrationTest`,
  `common/tests/tests_ai_upscaler`, tests de mémoire du volet et de tâche réalignés.

⚠ Le critère `model_options_catalog` était VERT avant ce portage (domaine par source) : il atteste
que les options viennent du catalogue, pas que le domaine est une capacité. ✅ **Durci le soir
même** : il lit le domaine DÉCLARÉ (tous les schémas de l'app) et passe PARTIEL un select borné
par source — anonymizer `model_to_use`, avatarizer `animation_model`, enhancer `engine` (audio,
`AUDIO_SPEC`), reader `backend`, les restes de l'étape F4b.

##### ✅ Étape ⑤ SOLDÉE le 2026-10-07 — plus aucun select par source, et une PORTE de lancement commune

Les quatre restes ci-dessus listent par TÂCHE et stockent des clés de catalogue entières :
avatarizer `lip-sync` (`89fbdab4`), enhancer audio `audio-enhance` (`76da7c80`), anonymizer
`detect`/`segment` — la mise en page et la détection en vocabulaire ouvert sortant de `detect`
sous les termes standard `layout-detection` et `zero-shot-object-detection` (`9c2b2e8e`,
`d2d83ad0`) —, reader `ocr` (`1e8dbdb9`). Chaque domaine est UNE déclaration que le select, le
tirage `auto` et la méta d'appariement lisent ; `save()` normalise un identifiant nu ; une
migration PURE par app (`avatarizer/0022`, `enhancer/0019`, `anonymizer/0036`, `reader/0012`).
`matches_inputs` exige désormais une tâche DÉCLARÉE quand on en demande une.

⭐ **La porte commune — une app ne connaît plus ses moteurs** (décision de Fabien : *« même si
l'anonymizer n'utilise pas de modèle distant aujourd'hui, ça peut être le cas demain et il faut
que le code l'accepte déjà, toujours avec un peu de glue par LLM pour le backend »*) :
- `backends.manager.backend_instance_for_key(model_key, user)` : la classe par `backend_for_key`,
  une instance par clé, `catalogue_key` posé ; une ligne `execution='cloud'` reçoit la clé
  d'accès de l'utilisateur (`cloud_access`) par `BaseModelBackend.authorize()` — remonté du
  contrat ASR à la base, donc vrai pour TOUTE tâche (précédent : `AlbertTranscriptionBackend`,
  `ENGINE` = le fournisseur). Rien ne sert la clé → `ModelNotServed`, jamais un remplaçant.
- `backends.manager.run_contract(instance, **réglages)` : appelle la méthode de TRAVAIL du contrat
  de tâche (`TASK_CONTRACTS`, sa méthode abstraite propre ; sinon `process`) avec les seuls
  réglages qu'elle nomme.
- Contrat `ocr` (`ocr_base.OCRBackend.run`) adopté par olmOCR, docTR et GLM-OCR — ce dernier
  devenu un backend de moteur `ollama`, appelé par le client commun `llm_chat`. Depuis le
  2026-10-29, une seconde méthode, RÉSERVÉE à qui déclare `supports_text_positions` :
  `read_lines` (les lignes et les mots avec leur boîte) — concrète et levant sinon, comme
  `MusicGenerationBackend.plan_score`, pour que `_work_method` ne voie toujours qu'UNE méthode
  de travail. docTR la porte ; consommée par `document_text` (pages scannées, ROADMAP §10.B).
- Un moteur HORS PROCESSUS qui sert plusieurs tâches (`external_sources.serves_many_tasks` :
  `multi_task` déclaré, ou fournisseur LLM) ne donne son backend lié qu'aux modèles de SA tâche,
  y compris quand aucune tâche n'est demandée — sinon `GlmOcrBackend` devenait le backend de
  tout `ollama:`. Relevé avant/après sur tout le catalogue : seules les lignes glm-ocr changent.

Ajouter un modèle distant à une app = écrire son backend sous le contrat de la tâche (la glu
que le rôle `codegen` produit) ; ni le select, ni la tâche, ni la vue de l'app ne bougent.
Gardes : `tests_backend_by_key`, `reader.tests_model_keys`, `tests_task_declared`.
✅ **Le corps de tâche GÉNÉRÉ sur cette porte (2026-10-08)** — saveur « modèle » de `tasks_gen`
(`model_route`) : quand le schéma choisit un modèle du catalogue pour UNE tâche, que la méthode
du contrat de cette tâche reçoit le PORT de travail de l'app sous son nom (lu sur sa signature,
`work_method_accepts`) et qu'un résultat TEXTE est déclaré, le corps tire « auto » dans le domaine
DE CE SELECT (`resolve_model_choice(spec=…)`, comme l'enhancer et le composer), passe par la porte
et range le texte — aucune glu de lancement. `_work_method` écarte une sonde de classe
(`is_available`) et refuse un contrat ambigu au lieu de trancher par l'ordre alphabétique.
Joué sur le manifeste RÉEL du reader contre une card (`tests_tasks_gen_model_route`, deux
contre-épreuves). ⏳ Un résultat FICHIER (le contrat écrit une sortie) reste un trou de glu nommé.
⚠ **Corrigé le 2026-10-09 (Fabien : « aligner le fonctionnement, ne rien réinventer »)** : la
première version (08/10) faisait déclarer à chaque contrat le nom de son argument d'entrée
(`INPUT_PARAM`) et traduisait des « rôles » (`input_path`, `progress`) dans `run_contract` — un
second vocabulaire des entrées, à côté des PORTS que la card v4, le catalogue
(`inputs_required`) et le studio parlent déjà. Retiré : le fichier arrive sous le nom de son
port, la règle « un port arrive dans l'argument du MÊME NOM » de l'outil `add_to_<app>`
(`generic_runner.port_arguments`) appliquée un cran plus bas ; le contrat OCR (le seul né avec
ses noms propres, le 07/10) reçoit `work_file` — le port que ses modèles déclarent — et
`progress_callback`, le nom de tous les autres contrats et des routes par nature. La parole
(`audio_path`) et la partition rejoindront le nom de leur port quand leur app passera par la
porte ; d'ici là le générateur ne compose pas leur corps (garde
`TheContractTakesItsPortTest`).
✅ **Transcriber rallié (2026-10-09)** — ses instances vivent dans la porte, et ses modèles
distants passent par elle (R110). ⚠ La porte garde **une instance par CLASSE** (corrigé le jour
même, la première version en gardait une par clé) : c'est l'usage établi — moteur par instance au
transcriber, singleton olmOCR du reader, instance partagée des backends génériques de l'imager —
et un moteur à plusieurs modèles change de modèle à son `load(model)` (mesuré : Qwen3-ASR 0,6B puis
1,7B, même instance, 3,81 Go, pas d'empilement). Restent PROPRES au transcriber, parce que c'est sa
politique : le repli transparent d'un moteur indisponible (`honours`), les anciens noms de moteur,
la clé exacte d'après le modèle CHARGÉ. Vérifié le 2026-10-09 par instantanés avant/après sur la
même base (options des selects, grisage, appariement entrées ↔ modèles, langues/voix, tirage
« auto » à trois curseurs, décisions du gestionnaire pour les 15 clés de transcription) : seuls
écarts, le reader (voulu, sauf le tirage — ci-dessous) et la sortie du modèle de diarisation sans
tâche des listes TTS/ASR (voulue, `matches_inputs` strict).
⚠ **Tirage « auto » du reader** : depuis le domaine par tâche, il retient GLM-OCR à TOUT curseur
(qualité max comprise) — `ollama:glm-ocr:latest` est le seul du lot à porter un indice a priori
(structurel, calculé pour les modèles Ollama), et un modèle sans signal passe dernier. Remède prévu
par l'existant : `model_quality.DECLARED_PRIORS` pour la tâche `ocr` ENTIÈRE, valeurs SOURCÉES —
décision de Fabien, en attente.
⚠ **Limite antérieure, constatée au passage** : le tirage commun rend `None` pour un domaine à
tâches COMPOSÉES (`detect,segment`, `text-to-image,image-to-image`, `upscale,denoise`,
`text-to-music,text-to-audio`) — `model_type_for_task('a,b')` ne rend pas de catégorie, et
`select_model` refuse un tirage sans borne. Mesuré identique avant le chantier ; ces apps lancent par
leur propre chemin (domaine par mode, filtre d'agrandissement, auto par groupe, curseur de précision).
⏳ Restent : le ralliement de l'imager et de l'enhancer, qui gardent leur aiguillage écrit à la main
(sur la résolution commune, mais pas sur la porte) ; l'anonymizer, dont le lancement refuse déjà ce
que rien ne sert, mais n'instancie pas encore par la porte.

**Ce qu'il ne faut PAS casser** : la lecture BIDIRECTIONNELLE des capacités dans la card
(entrées⇄modèles, `WamaInputMatch` + `WamaModelCaps`, **8/8 câblées**, adoption SOLDÉE). Elle
n'est pas menacée — elle est *simplifiée* : mêmes clés partout, plus de traduction.

**Garde-fous pour que ça ne revienne jamais** (la demande de fond de Fabien : *« que n'importe
quelle nouvelle application fonctionne de la même façon dès sa construction »*) :
1. un **critère MESURÉ** dans `check_app_conformity` (« la liste de modèles dérive du catalogue »)
   — une règle de doc dérive, un critère de grille rougit tout seul ;
2. **`params_gen` émet `options_source: "catalog"`** pour le paramètre modèle → une app générée
   depuis son manifeste **naît conforme**, sans que personne y pense.

**Corollaire acté (Fabien, 31/08)** : filtrer par capacité fait hériter les PASSERELLES sans
effort (enhancer appelé depuis converter, TTS dans avatarizer…) — une passerelle demande une
capacité, elle n'a aucune liste à tenir.

##### Les TROIS indicateurs d'un modèle — aucun n'a été perdu (vérifié 2026-08-31)

Doute de Fabien : « la confiance était le niveau de confiance de la PROPOSITION ; à côté il y
avait la complexité d'intégration et la performance issue des benchmarks — j'ai l'impression
qu'on a mélangé les deux ». **Sa mémoire est juste, et les trois vivent, distincts :**

| Indicateur | Champ | Qui l'écrit | Ce qu'il dit |
|---|---|---|---|
| **Confiance de la proposition** | `AIModel.confidence` | bouton « Évaluer la confiance » → `assess_proposed` : un **jury multi-agents LLM** rend `{recommend, confidence 0-1, vram_fit, rationale, concerns}`, consolidé par vote | à quel point le jury croit à SA recommandation |
| **Complexité d'intégration** | `AIModel.update_complexity` | `write_candidate` à la prospection | install en place vs backend à créer |
| **Performance / qualité** | `benchmark_index` + `benchmark_meta` (tiers), `quality_index` (a priori) | `manage.py sync_benchmarks` — **Artificial Analysis + Arena** | mesure TIERCE, échelles jamais mélangées |

Le jury **consomme** le benchmark (il lui est donné dans son prompt) mais ne le remplace pas.
⚠ Ce qui a créé le malentendu est le **libellé du bouton** : « Évaluer la confiance » déclenche
le jury LLM (indicateur 1), pas la recherche de benchmarks (indicateur 3).

**🔴 Conséquence qui DÉBLOQUE Fabien** : il dit n'avoir « jamais pu compléter une recherche
benchmark, le PC crashe ». Ce n'est pas la recherche benchmark qui crashe — **`sync_benchmarks`
est PUREMENT RÉSEAU** (API Artificial Analysis avec clé gratuite + dataset Arena sur HF) :
**aucun GPU, aucun Ollama, aucun chargement de modèle**. C'est le **jury LLM** qui charge un
modèle sur l'Ollama hôte, et c'est LUI le déclencheur de crash connu. Les deux mécanismes ont
été confondus à cause du bouton. → `manage.py sync_benchmarks` peut tourner **sans risque**,
et il alimente l'étage qui manque au tirage automatique (voir ci-dessous).

##### Le tirage AUTOMATIQUE : ce qui manque n'est pas le mécanisme, c'est la DONNÉE et l'INTENTION

- **La performance est DÉJÀ dans le classement** (`_rank_key`, 4 étages jamais mélangés :
  sous-indice de domaine → benchmark tiers → a priori → VRAM ; règle de lot — on ne compare
  que si TOUT le lot porte le signal). Ce n'est donc pas un trou de mécanisme.
  ⚠ *Corrigé le 2026-10-29 à la mesure du code* : la « règle de lot » ci-dessus n'est plus vraie
  depuis le 2026-09-26 — chaque étage se juge sur le SOUS-ENSEMBLE qu'il couvre
  (`model_selector._quality_scalars`), mesure interne en tête depuis le 2026-10-14 et rang centile
  inséré entre banc tiers et a priori. Conséquence mesurée (`WAMA_QUALITE §0`) : un seul modèle noté
  gagne à tous les crans du curseur — cinq apps le 29/10.
- **Mais le parc TTS n'a aucun indice** → le classement retombe sur `vram_gb`, c'est-à-dire
  « le plus gros qui tient » : mesuré, une demande TTS nue rend `bark` (4 Go) et non `kokoro`
  (0,5 Go). Pour une PREVIEW RAPIDE c'est l'inverse du besoin. **Remède immédiat et sans
  risque : `sync_benchmarks`.**
- ~~**L'INTENTION manque au contrat commun**~~ → **✅ LIVRÉE le 2026-09-02** (curseur de
  qualité CONTINU 0-100, `select_model(quality_intent=…)` — détail au §brique
  d'auto-sélection ci-dessus).
  ~~Le prototype `precision_level` 0-100 de l'anonymizer (`params.py:107`) reste app-local :
  il pilote AUSSI des couplages propres à l'app (chemin de floutage au-delà de 50) qui ne
  doivent pas monter au commun — son ralliement au curseur commun = chantier séparé.~~ → rallié
  le 2026-09-02 (`anonymizer/params.py:122`, `intent_param`), cf. plus bas.
- **Modèles réputés DÉFAILLANTS** (bark saturé, vibevoice-asr « voix au ralenti » — constats
  de Fabien) : le levier EXISTE et il est déjà documenté comme tel — `is_available=False` est
  une **décision humaine** que la découverte n'a pas autorité pour écraser (`model_sync`).
  Un modèle ainsi marqué sort du tirage ET des selects. ⚠ Manque une **raison déclarée**
  (« rendu saturé, écarté le … ») : sans elle, l'exclusion est muette et personne ne saura
  pourquoi dans six mois — à ajouter avec le portage.

##### ✅ La brique d'auto-sélection est LIVRÉE (2026-09-02) — le mécanisme, pas encore l'intention

`wama/common/utils/auto_model.py` (mécanisme `auto_model`) généralise les deux jumelles
`composer/utils/auto_model.py` + `imager/utils/auto_model.py` (structurellement identiques,
constat du handoff 01/09) — toutes deux recâblées dessus, il n'en reste que leur spécificité
légitime déclarée (correspondance mode→domaine imager, musique/ambiance composer).

- **Un domaine, deux usages** : le tirage « auto » lit le MÊME `options_query` que les
  options du select (`catalog_domain()` — zéro second lieu de vérité). Une app portée au
  catalogue a l'auto-sélection GRATUITE.
- **« auto » en 1ʳᵉ option + PRÉVISION sous le select** (décisions Fabien, 01/09) :
  `options_auto=True` au schéma (OPT-IN — ne le déclarer que si le lancement résout) →
  l'endpoint sert l'option et `auto_preview` (même chemin que le tirage réel), le JS
  affiche « Prévu : … — réévalué au lancement » quand la valeur est `auto`. Depuis le
  2026-10-13 la prévision porte aussi la PROVENANCE (`origin`, = `AIModel.origin_label`) :
  « Prévu : qwen-3.8-27b · Cloud souverain · ILaaS (ESR) · gratuit (quota) — … » (Fabien : le
  nom seul ne disait pas que c'était ILaaS). Texte : `WamaParams.autoPreviewText` ; gardes
  `tests_auto_model.PreviewOriginTest`.
- **Réévaluation au lancement, DITE** : synthesizer (`workers.py`) et avatarizer
  (`workers.py`, mode pipeline) résolvent au lancement et consignent le choix dans la
  console de l'item. Adopteurs : synthesizer + avatarizer (via schéma), imager + composer
  (via leurs jumelles recâblées).
- **✅ L'INTENTION est entrée au contrat commun (2026-09-02) — en ÉCHELLE CONTINUE 0-100**
  (recadrage Fabien le jour même : *« l'intention n'est pas un branchement, c'est un poids
  dans le score »* — la 1ʳᵉ implémentation à 3 politiques discrètes ne savait désigner que
  3 candidats sur N ; remplacée dans la journée, migration de données pure `fast→15 /
  balanced→50 / precise→85`). Arbitrage : `select_model(quality_intent=0-100)` →
  `score = w·qualité + (1−w)·légèreté` (valeurs min-max du LOT, échelle des signaux au
  domicile unique `_quality_scalars` — partagée avec `_rank_key`) ; au-delà de
  `QUALITY_OFFLOAD_THRESHOLD` (80), budget ET résidence s'effacent — l'offload ou
  l'attente `AWAITING_RESOURCES` est le prix assumé. **Deux gardes mesurées** : une VRAM
  inconnue (None/0) vaut le PIRE coût (Audio8 vram=0 battait Kokoro 0,5 sur « rapide »
  par accident) ; à score égal, la qualité départage (sans quoi le score est PLAT à w=0,5
  quand le lot n'a que le proxy VRAM). Les positions NOMMÉES `QUALITY_PRESETS`
  (**Rapide 15 / Équilibré 50 / Qualité 85** — trio canonique acté, « Précis » écarté
  comme trop étroit ; le converter garde sa nuance en sous-libellé « Rapide (web) »)
  servent de graduations au slider et de presets aux LOTS/filemanager — même forme
  utilisateur partout, chaque usage DÉCLINE la valeur selon ses capacités (couche
  d'adaptation locale déclarée : modèles ici, encodage au converter, floutage anonymizer).
  UI : renderer commun `type='intent'` + partial `common/_intent_slider.html` (même
  contrat, liaison déléguée), tricolore par zone, visible seulement sur « auto »,
  PRÉVISION qui suit le curseur en direct. Adopteurs : synthesizer (toutes surfaces) et
  avatarizer (modale item) — champ `quality_intent` (IntegerField défaut 50) ; lecture
  POST par la brique (`read_quality_intent`, bornée, ne lève jamais). ~~Ralliement
  converter/anonymizer = suite du portage (le commun est prêt).~~ → anonymizer rallié le 2026-09-02,
  converter le 2026-09-20 (cf. plus bas).
- **La DONNÉE de qualité reste le maillon faible — et son plan est acté (Fabien, 02/09)** :
  tant que le parc d'une tâche n'a ni benchmark ni indice, le score pondère le proxy VRAM
  (= « le plus gros ≈ le meilleur », faux pour l'usage réel : XTTS/Kokoro, les plus
  utilisés, ne gagnent jamais). `sync_benchmarks` ne couvrira jamais tout le parc (bancs
  tiers = LLM/ASR/vision surtout). La source qui manque est la **MESURE INTERNE** — le
  sommet de l'échelle des signaux, aujourd'hui vide : **qualification nocturne
  COMPARATIVE** — le même job lancé sur TOUS les modèles capables de la tâche
  (`bench` + files nocturnes), sorties confrontées entre elles (contrôle **VLM** pour le
  visuel, métriques objectives quand elles existent), verdicts réingérés en indice par
  tâche. Prérequis : un hôte qui ne crashe plus la nuit (HWiNFO + chantier crashs) ;
  beaucoup d'usages avant que le critère soit solide — c'est une boucle d'accumulation,
  pas un one-shot. À câbler avec `WAMA_APPRENTISSAGE §A2-A4` (WAMA déclare/déclenche/
  réingère) et le mécanisme `bench` existant.
- **✅ Anonymizer RALLIÉ (02/09, même journée)** : `precision_level` passe au renderer
  commun `type='intent'` (volet = partial commun avec `step=5` — les 5 paliers moteur
  restent la vérité du curseur — et `extra_class='setting-button'` pour l'auto-persistance) ;
  les libellés anglais locaux (Quick/Balanced Quick/…) disparaissent au profit des zones
  canoniques. ~~La DÉCLINAISON reste locale et intacte~~ — **remontée au commun le 2026-09-20
  (chantier C, décision Fabien 15/09)** : `model_coverage.size_for_intent` (n/s/m/l/x aux seuils
  20/40/60/80) et `segmentation_for_intent` (≥ 50), `couvrir_classes(quality_intent=)` les
  dérive ; l'anonymizer n'a plus que l'appel, comportement inchangé au cran près
  (`tests_intent_vision`). Réutilisable par la future app Detector.
  Le champ garde son nom `precision_level` (frontière des DONNÉES : tasks et
  model_selector d'app le lisent). Le curseur est devenu CONTRACTUEL le même jour : type
  `intent` borné par `coerce_params`, cascade unique `auto_model.quality_intent_of` (champ de
  l'item → réglage d'app durable → 50) lue d'office par `resolve_model_choice(item=)`, critère de
  grille `quality_intent` (déclaré ET passé dans l'appel). Reader rallié (réglage d'app).
- **✅ Converter CÂBLÉ le 2026-09-20 (`013c8d59`)** — les trois étapes ci-dessous, exécutées :
  presets = positions de l'échelle commune lues chez le sélecteur (Rapide 15 / Équilibré 50 /
  Qualité 85), `values_for_intent` INTERPOLE les réglages d'encodage entre deux positions (table
  exacte aux positions), `quality_intent` remplace le select de lot (traces `quality_intent` +
  `quality_preset`, clés `web/balanced/max` conservées comme données pour filemanager/tool_api),
  `quality` JPEG passe `advanced`. Critère de grille `quality_intent` : converter VRAI.
  ✅ **2026-11-25 (décision de Fabien)** : le curseur S'APPLIQUE aussi à la NAISSANCE, l'utilisateur
  est informé de ce qu'il pose (`Param.effect_source`, la note de `WamaParams`), et chaque réglage
  qu'il écrit se surcharge dans l'« Avancé » (`params.SLIDER_WRITES`) — détail et gardes :
  `WAMA_LLM.md`, bloc « 2026-11-16 — fil web n° 46 », point 7.
- **✅ Imager, composer (`29e9fec4`) et enhancer (`bb301886` + `f2c32146`) RALLIÉS le
  2026-09-21** — les deux premiers : colonne + `intent_param` sur « auto » + `item=` au tirage.
  L'enhancer = son PORTAGE (la décision « l'utilisateur désigne son moteur » est LEVÉE) :
  `backends/ROUTES` au contrat commun, tâches sur `run_item_task`, modales au cycle
  `WamaParams.settingsModal`, « auto » + curseur sur les DEUX branches, le facteur ×2/×4 déclaré
  comme BESOIN (capacité `scale`) filtré AVANT le classement, le NFE de Resemble décliné du
  curseur quand le moteur est auto. Ce qu'un `utils/auto_model.py` d'app a le droit de porter :
  des DÉCLARATIONS (domaine par branche — `catalog_domain` ne lit qu'un schéma par app —, filtre
  de besoin, déclinaison locale), jamais un classement. Lecteurs communs nés de la revérification :
  `auto_model.posted_quality_intent` (le POST, None si absent — trois copies remontées) et
  `auto_model.preset_key_for_intent` (position nommée la plus proche — converter et enhancer).
  ⚠ Le tirage « auto » de l'enhancer image/vidéo reste PLAT tant que la découverte ne projette
  ni `vram_usage` ni un `quality_index` a priori pour les 7 upscalers.
  ~~⏳ Converter : PRÊT À CÂBLER — tout le commun est en place, il ne reste que SES
  fichiers~~ (occupés par une autre session au 02/09 — ne pas se télescoper). Le geste,
  quand le champ sera libre : ① presets de LOT/filemanager `Web (léger)/Équilibré/Maximum`
  → les positions `QUALITY_PRESETS` (15/50/85), relibellés « Rapide (web) / Équilibré /
  Qualité » (arbitrage Fabien : trio canonique, nuance locale en sous-libellé) ;
  ② le slider UNITAIRE 1-100 des cards → `intent_param(...)` au schéma (type='intent' —
  zones/tricolore/graduations gratuits), lecture POST par `read_quality_intent` ;
  ③ la DÉCLINAISON reste chez lui (valeur → réglages d'encodage par format) — même
  motif que l'anonymizer. Aucun mécanisme à créer : c'est une substitution de surface.
- **✅ Les modèles DISTANTS entrent au tirage « auto » par DÉCLARATION (2026-09-30, décision de
  Fabien)** : `resolve_model_choice` reçoit `cloud_keys` pour toute app dont le select déclare
  `options_cloud` — le drapeau qui ajoutait déjà les distants aux OPTIONS (`declared_cloud_keys`,
  un seul lieu de vérité pour « ce que le select propose » et « ce que auto tire »). Le PROFIL
  borne : `allowed_cloud_keys(automatic=True)` — « cloud autorisé » ouvre le tirage, « cloud si
  saturé » seulement le choix manuel (signal de saturation ⏳), « 100 % local » rien. Jusque-là
  seul l'assistant passait `cloud_keys`, à la main (il garde la main : un appelant qui les passe
  n'est pas surchargé). ⚠ La PRÉVISION recevait les clés du choix MANUEL : pour un profil « si
  saturé », elle annonçait un distant que le tirage n'aurait jamais retenu — corrigée
  (`api_model_options`, lot du tirage automatique). ⚠ Reste : un distant a `vram_gb=0`, donc le
  PIRE coût au score (`_best_by_vram`) — sa place dans le classement viendra de sa QUALITÉ mesurée.
- **Ce qui n'est PAS dedans** : la comparaison prévision↔choix réel (la prévision
  n'est pas stockée ; le message de lancement dit le choix ET le curseur, pas l'écart).
- ⚠ **Demi-jambe trouvée EN VALIDANT à l'écran (constat Fabien : « je ne vois pas le
  modèle prévu »)** : `_bindOptionSources` ne vivait que dans `WamaParams.render` — donc
  les MODALES. Le select du VOLET, rendu SERVEUR (`tts_engine_choices()`), n'y passait
  jamais : la page émettait bien la requête `auto=1` (pour la modale), l'endpoint
  répondait juste, et le volet restait sur sa liste serveur. Même famille que les deux
  demi-jambes du 01/09 : *une jambe livrée aux deux bouts et absente au milieu ne se voit
  qu'en s'en servant* — et un smoke qui lit le DOM final tranche là où l'inspection du
  code ne voyait rien. Réglé au COMMUN : `WamaInspector.initFromSchema` lie les sources
  `catalog` du volet (`WamaParams.bindOptionSources` exposé, avec un prédicat).
  ⚠⚠ **Ce paragraphe se terminait par « — les voix du volet restent rendues serveur, leurs
  optgroups clonés ne se remplacent pas », et c'était la QUATRIÈME copie d'une même phrase**
  (schéma du synthesizer, `wama-params.js`, `wama-inspector.js`, ici). Elle a fait REFUSER
  pendant trois semaines de peupler le select de voix du volet par la source commune —
  jusqu'au **2026-09-27**, où ce champ est devenu GÉNÉRÉ (`WamaParams.render(context:'panel')`,
  hôte `#voicePresetHost`, groupes de `get_voice_groups`). Le prédicat, lui, RESTE : il évite
  de lier deux fois un champ que l'app rend elle-même. *Trois affirmations valent une seule si
  elles descendent d'une même phrase — et c'est la copie logée dans la ROUTE qui coûte le plus
  cher, puisqu'on la consulte avant de proposer.*

##### ⚠ INVARIANT À NE PAS CASSER : lister ≠ pouvoir choisir

Rappel de Fabien (31/08), et c'est la règle d'`INPUT_MODEL_MATCHING §2` : le select **affiche
TOUS** les modèles du domaine — l'utilisateur garde l'information — et seuls les compatibles
sont **sélectionnables**, les autres étant **grisés AVEC LA RAISON** (« Incompatible avec votre
fichier de référence »), réversible d'un ✕. **Ne jamais transformer ce grisage en exclusion
serveur.** Concrètement pour l'étape (c) : la source `catalog` liste par CATÉGORIE + TÂCHE
(le domaine), **jamais** par `requires`/`available_inputs` — ces derniers restent le travail
d'affichage de `WamaInputMatch`/`WamaModelCaps`, côté client, sur la liste complète.
✅ Vérifié ce jour : aucune régression introduite — `input_match.py` et les briques JS n'ont pas
été touchées, et tous les appels existants passent `source`, donc rendent l'identique.

##### Avancement du socle (étape ①) et 2 découvertes qui changent la suite

- ✅ **(a) capacités posables par le manifeste, non effaçables par une découverte muette**
  (`model_sync` : un `{}` ne remplace plus un fait ; `write_back_model` : projection SOUS
  CONDITION, seulement si `backend_ref` vide ET capacités vides). Prouvé sur base live.
- ✅ **(b) requête par CAPACITÉ, tous producteurs** — `get_registry_models(source=None)`.
  Constat : la fonction était **déjà** un filtre de capacité complet (`task`, `modality`,
  `available_inputs`, `consumes`, `requires`) ; seul son ancrage `source` manquait d'ouverture.
- ✅ **(c) les options se tirent du CATALOGUE** — `api/models/options/` (par DOMAINE :
  task / model_type / modality / source ; refus 400 sans domaine) + clé `catalog` dans
  `OPTION_SOURCES` et **`options_query`** au schéma : une clé ne portant qu'une URL fixe ne
  pouvait pas savoir DE QUOI elle parle. La querystring entre dans la clé de cache (deux
  domaines sur une page ne se servent pas mutuellement leur liste). `staticfiles/`
  resynchronisé ; JS attesté au navigateur (`new Function` sur le fichier SERVI — aucun
  `node` dans l'environnement, c'est la seule attestation possible).
- ✅ **(d) les deux garde-fous** — critère de grille `model_options_catalog` (F4, 3 états :
  vert = `options_source: 'catalog'` · partiel = `get_registry_models` côté serveur ·
  rouge = liste en dur, avec `file:ligne`) ET `params_gen` qui **signale** (sans corriger —
  il rend le manifeste AU LITTÉRAL, l'injection ferait mentir le manifeste ; la détection
  s'appuie sur une liste de noms OBSERVÉE, elle ne devine pas).

**PHOTO DE DÉPART DU PORTAGE, MESURÉE le 2026-08-31** (et elle corrobore le balayage manuel
par un chemin indépendant) : **8 ROUGE** — anonymizer `models.py:43` · avatarizer
`models.py:12` · composer `model_config.py:38` · describer `model_config.py:44` · enhancer
`params.py:65` · reader `model_config.py:30` · synthesizer `models.py:11` · transcriber
`params.py:39` — **1 PARTIEL** (imager) · **1 N/A** (converter). Rejouable :
`manage.py check_app_conformity`.

> **ÉTAT AU 2026-09-08 — 5 portées sur 8, et les 3 restantes ne sont pas des câblages.**
> Portées : synthesizer + avatarizer (01/09, pilotes), describer (par la chaîne),
> **reader** et **enhancer** (08/09). Le patron d'un portage tient en trois questions, dans
> cet ordre, et la 3ᵉ est celle qu'on oublie :
> 1. **quel DOMAINE ?** — celui que la résolution « auto » de l'app interroge déjà, s'il y en
>    a une (reader : `{source: reader, task: ocr}` = l'appel de `_select_best_backend`) ; sinon
>    la borne la plus étroite qui couvre exactement le parc visé (enhancer média :
>    `model_type: upscaling`, parce que ses 7 modèles se partagent DEUX tâches) ;
> 2. **quel ESPACE DE CLÉS ?** — `source` dans la requête ⇒ identifiants NUS, ce que les
>    colonnes d'app portent déjà ; sans `source` ⇒ clé entière, donc migration des valeurs
>    stockées. C'est ce qui décide si le portage est une déclaration ou un chantier ;
> 3. **le select est-il RENDU par la brique ?** — `WamaParams.render` (modales) et
>    `WamaInspector.initFromSchema` (volet, qui ne lie QUE `catalog`) suffisent ; une app qui
>    peuple son select en JS maison ne verrait rien changer, et le critère serait vert sur une
>    déclaration inerte. Vérifier au NAVIGATEUR (l'appel `api/models/options/` doit partir).
>
> **Restent, chacune sur une décision** — transcriber (le select est au grain BACKEND,
> le catalogue au grain MODÈLE : `qwen` vs `qwen3-asr-0.6b`/`1.7b`) — ✅ **TRANCHÉ par Fabien le
> 2026-09-30 : grain MODÈLE, clés entières, domaine par TÂCHE `transcription`, distants par
> `options_cloud`** (même route que synthesizer/imager ; mesuré : 85 cards portent un nom de
> moteur à migrer — `whisper`, `qwen_asr`, `vibevoice` —, et le domaine rend 11 modèles dont
> FrWhisper/LinTO, désormais grisés, cf. ④ ci-dessus). ✅ **LIVRÉ le même jour** (après le
> commit du chantier diarisation qui occupait les mêmes fichiers) — détail à l'étape ⑦ ci-dessous · composer (deux GROUPES
> avec un « auto » chacun ; l'endpoint n'en rend qu'un) · anonymizer (la colonne stocke un
> CHEMIN `detect/yolov8n.pt`, le catalogue une clé `yolo:yolov8n.pt`). Détail et arbitrages :
> `PROJECT_STATUS §PALIER 2026-09-08 (soir)`.
>
> **Deux défauts SILENCIEUX de la brique, révélés par ces portages** (aucun n'avait
> d'appelant avant) : `get_registry_models` **ignorait un `model_type` explicite** dès qu'une
> `source` était fournie — alors que l'endpoint documente les deux comme bornes de domaine
> (mesuré : 9 options au lieu de 7, dont 2 moteurs audio dans un select d'upscaling) ; et la
> résolution des CHIPS passait `source` deux fois (`TypeError` avalé par son `except`), si
> bien qu'une card serait retombée sur la clé technique. *Une brique n'est éprouvée que par
> son premier appelant réel.*

**⚠ ALIAS DE VOCABULAIRE (arbitrage Fabien : « on modifie avec la taxonomie HFHub ou on gère
un alias ? »)** → **alias, et il existait déjà**. S'aligner sur HF effacerait des distinctions
voulues (`text-to-music` ≠ `text-to-audio`) et des tâches sans équivalent (`obb`, `lip-sync`).
`TASK_TO_PLATFORM_TAGS` se lit donc dans les DEUX SENS — `platform_tag()` (notre tâche → le
tag) et `canonical_task()` (un tag → notre tâche) — sans seconde table : ajouter une
plateforme reste une COLONNE. Mesuré : une requête `automatic-speech-recognition` rendait
**14 options polluées** (bark, kokoro, un débruiteur) faute de correspondance ; **5 vrais ASR**
après. *Deux vocabulaires pour un même fait ne divergent pas bruyamment : ils se rejoignent
sur un repli qui a l'air de marcher.*

**⚠ Ce qui reste AVANT le portage (étape ②)** : ① les VALEURS d'option devront être
réconciliées avec ce que chaque app dispatche — c'est `composition.runtime.engine` qui
répond ; ② durcir la règle en validation BLOQUANTE casserait aujourd'hui les 10 manifestes
(tous encore en dur) : on durcit APRÈS le portage — décision de séquencement, pas un oubli ;
③ ~~l'INTENTION (latence ↔ qualité) manque au contrat commun — le curseur `precision_level` de
l'anonymizer en est le prototype, mais il pilote AUSSI des couplages propres à l'app
(chemin de floutage au-delà de 50) qui ne doivent PAS monter au commun.~~ → l'intention est au
contrat depuis le 2026-09-02 ; anonymizer rallié le 2026-09-02, converter le 2026-09-20 (cf. plus haut).

**⚠ Découverte 1 — `matches_inputs` est PERMISSIF par choix documenté** :
`if task and caps.get('task') and caps.get('task') != task` → **un modèle qui ne DÉCLARE rien
n'est jamais exclu**. Sain pour SÉLECTIONNER (ne pas écarter l'inconnu), faux pour PEUPLER un
select : mesuré, une requête `text-to-speech` a fait remonter `LocateAnything-3B` (vision).
→ Arbitrage proposé (Fabien) : permissif pour la **sélection**, **strict** pour les **options**.
Conséquence vertueuse : *un modèle sans capacités déclarées n'apparaît nulle part* — la
déclaration devient obligatoire au lieu d'optionnelle, ce qui est l'objectif même du chantier.

**⚠⚠ Découverte 2 (leçon de MÉTHODE, vécue le jour même)** : ma première preuve du point (a)
était verte… et **falsifiée 67 secondes plus tard**. Le beat `model-manager-reconcile` a
re-effacé les capacités à 19:45:54 en tournant avec **l'ancien `model_sync` chargé en mémoire**
(workers de 15:39, correctif écrit après). Le piège était déjà consigné (« un contrôle vert
juste après un correctif de catalogue ne prouve rien ») — et il a quand même mordu.
**Le test qui tranche n'est pas de lancer le sync dans son shell, c'est de l'ENFILER dans le
WORKER** (`sync_models_task.delay()` + `.get()`) : c'est SON code qui écrase périodiquement.
Refait après le redémarrage de 21:43 → 100 modèles synchronisés **par le worker**, capacités
**préservées**. *Vérifier un correctif de données dans le process qui ne l'a pas chargé mesure
le passé.*

### F5 — Traitement / cycle de vie  ⟷ `SPEC §F5`
- **Spine item** : `ProcessingTimeMixin` (`common/models.py:167`) + `BatchMixin` (`:256`). Champs communs de
  fait, mais **noms divergents** (`input_file` vs `audio`) ~~et **`error_message` absent de transcriber**~~
  (présent, `transcriber/models.py:95` — corrigé le 2026-10-31).
- **Statuts NON uniformes** [dette réelle] : converter contraint (`STATUS_CHOICES`) / transcriber **libre** /
  reader `DONE/ERROR` → réconciliés à l'affichage par **3 tables d'alias dupliquées** (`detail_registry.
  normalize_status`, `batch_common._ALIAS`, `wama-cycle-button.js stateFor`). ~~Pas d'enum commune.~~
  *(corrigé le 2026-09-15 : l'enum commune EXISTE — `JOB_STATUS_CHOICES`, 5 états dont
  `AWAITING_RESOURCES`, `common/models.py:56` ; les tables d'alias sont à RE-MESURER. Le studio
  (littéraux) et cam_analyzer (`pending/…/stale`) ont chacun LEUR vocabulaire. Cible : un vocabulaire
  commun + `STALE`, et une ligne d'exécution PAR PROCESS — §10.6 point 4.)*
  ✅ *Remesuré le 2026-10-31 : UNE table d'alias, `common/models.JOB_STATUS_ALIASES` (`:140`) /
  `normalize_job_status` (`:156`), à laquelle `detail_registry.normalize_status` délègue
  (`detail_registry.py:37-40`), que `batch_common` ré-exporte (`batch_common.py:253-256`) et que le
  studio emploie ; `stateFor` (JS) classe l'action du bouton, sans alias. Vocabulaire commun +
  `STALE` livré (§10.6 P2).*
- **Task Celery** : `@shared_task`, **dual-write progress** (cache + `.update`), seeding ETA `record_run`.
- **Reprise après crash worker** : `process_control.reconcile_orphaned_running()` (93329c4 puis
  32df89c = bascule en échec sur **preuve positive de mort** du worker propriétaire seulement) —
  adopté ~~**8/11** (2026-07-29 : + imager ; manquent anonymizer, avatarizer, translator + apps lab)~~
  **10/10 apps Médias** (remesuré le 2026-10-31 : appel dans les `views.py` des dix, anonymizer et
  avatarizer compris, et dans la vue générée `codegen/views_gen.py`) ; manquent les apps Lab
  (`cam_analyzer`, `face_analyzer` : aucun appel dans `wama_lab/`).
  *(2026-09-21 : 2ᵉ preuve `is_task_lost` — crash de l'HÔTE entier, Redis repart de son
  instantané, la méta `STARTED` est perdue et l'état retombe `PENDING` ; `is_task_orphaned` ne
  pouvait plus rien prouver (trou consigné le 28/08, vécu sur la transcription #525). Preuve =
  `PENDING` + absente des files ET d'`unacked` + **tous** les nœuds `pidbox` ont répondu + état
  relu après le parcours. Dans la brique : aucune app ne bouge.)* ⚠ Le garde-temps de 30 min
  (`task_skeleton._time_guard`) ne remplace pas cette réconciliation : il vit DANS le process
  worker et meurt avec lui — ~~et le transcriber, pas encore porté sur `run_item_task`, ne l'a pas~~
  le transcriber l'a depuis son portage sur `run_item_task` (2026-09-25, `transcriber/workers.py:268-282` ;
  garde-temps `task_skeleton.py:686`).
- **Garde anti-BOUCLE-de-crash** : `process_control.refuse_crash_redelivery()` — un message
  `redelivered` vient d'un worker mort SANS acquitter (freeze/panic machine) ; le rejouer relance
  l'exécution qui a tué le worker, à CHAQUE démarrage. Distinct de la réconciliation ci-dessus, et
  **non couvert** par les gardes « statut terminal » / « task_id divergent » (le statut reste
  `RUNNING` ET le task_id est identique). Adopté **10 tâches / 42** (610bdd5) — cf. `PROJECT_STATUS` §0
  pour la liste des 32 restantes (dont cam_analyzer ×13 et les sous-tâches GPU de l'anonymizer).
- **Ressources GPU/CPU/RAM** : **`common/services/resource_governor.py` = domicile unique**
  (plafond allocateur CUDA par process, registre VRAM partagé Redis inter-process, table de
  priorités déclarative). Ne JAMAIS re-poser une limite de ressource dans une app ou un backend :
  la version d'origine, posée sur un seul chemin de chargement, laissait passer tous les backends
  qui font `.to('cuda')` en direct. Détail + reste-à-faire : `ROADMAP.md` §Gouvernance des ressources.
- **Rendu HTML→PDF** : brique commune `common/utils/html_render.py` (Chromium headless → WeasyPrint,
  1329638) — consommateurs (corrigé le 2026-10-31) : converter `document_backend`,
  `services/page_pdf.py:64` (page → PDF, `render_page_to_pdf`), avatarizer TalkingHead
  (`common/backends/talkinghead_backend.py:153`, `launch_chromium`).
  **`start` anti-race conforme** (transaction.atomic + select_for_update + revoke, `converter/views.py:243`
  au 30/07 ; depuis, `start = login_required(_iv['start'])` `converter/views.py:361` — l'anti-race vit
  dans la fabrique commune, `begin_processing`).
- **Endpoints** : converter⟷transcriber **~80% de recouvrement** ; nommage : `cancel`↔`stop` seul écart
  restant — la route de réglages d'élément est `update_settings` partout sauf l'anonymizer (convention
  §3.1, 2026-09-26 ; `transcriber/urls.py:58`, `anonymizer/urls.py:25`) ; endpoints spécifiques
  déclarés : `edit` (redirige vers la surface), `save_realtime`… (`waveform_peaks` retiré, R165 —
  corrigé le 2026-10-31).
- **Batch = 2 schémas** : FK directe (converter `ConversionJob.batch`) vs through-model (transcriber
  `BatchTranscript`+`BatchTranscriptItem`). Comportement unifié par `BatchMixin`, schéma non. Helpers communs
  `group_into_batches_by_nature()`, `duplicate_instance()`, `release_card_files()` (retirer une
  card libère ce qu'elle porte — `MEDIA_STORAGE_TIERING` D34/D35), `safe_delete_file()` (relance).
- **Manifeste** : `processing.{item_model + noms de champs réels, statuses + flag normalisation, task/queue/
  progress pattern, batch:{kind:fk|through}, endpoints: socle standard vs spécifiques}`.

### F6 — Prompts/IA & tool_api  ⟷ `SPEC §F6`
- **Prompts** : `PROMPT_TARGETS` (`app_metadata.py:37`) source unique + `process_prompt_for()` + skills
  (`resolve_skill` : `<app>-<domain>` → `<app>` → `default-<kind>`). Adopté sur les apps génératives
  (imager/composer/anonymizer/cam_analyzer/assistant) ; synthesizer=`[]` (choix), describer interne.
- **tool_api = LE pivot** : triade normalisée `add_to_<app>`/`start_<app>`/`get_<app>_status` (`TOOL_REGISTRY`
  `tool_api.py:4046`). **Deux consommateurs du MÊME contrat** : l'assistant IA (`api/v1/views.py:23`) ET le
  studio (~~`build_generic_runner:149` fait `getattr(tool_api,f'add_to_{app}')` + filtre par
  `inspect.signature`~~ — corrigé le 2026-10-31 : `build_generic_runner` `generic_runner.py:292` passe
  `create`/`start` par `execute_tool` `:339`, `:357`, coercition et filtre de signature au commun —
  `sanitize_tool_args`, `primary_arg_name`, cf. ci-dessous — + exige `item_id` en retour). **Le studio ne connaît aucune app en dur.**
  Depuis A4 (2026-08-12) : `start`/`status` d'une app portée sont CONSTRUITS à l'import depuis
  l'entrée déclarative `TRIAD_SPECS` (`tool_api.py:4294`, signature synthétisée — descriptions
  dérivées inchangées) ; ~~`add_to_<app>` reste de la glu d'app (marche B).~~ ~~Converter + reader portés.~~
  Les 10 apps + l'audio de l'enhancer portés (soldé le 2026-10-12, cf. A4).
  ✅ **2026-11-26 — `add_to_<app>` n'est plus une glu** : il est DÉRIVÉ du dépôt de la card de
  toute app qui déclare sa triade, réelle, jumelle ou née d'un manifeste (`tool_api._card_creator`,
  mécanisme `card_creator`, `WAMA_APP_CONVENTIONS §17.2`) — un argument par port, la vue de dépôt
  du domaine postée. Les dix créateurs écrits à la main et leurs alias sont retirés
  (`REMOVAL_LEDGER R250`) ; `input_kwarg`, `fixed_kwargs`, `auto_start` du registre du Studio aussi,
  et `UNWIRED_PORTS_BUDGET` est VIDE (les sept ports qui restaient sont lus).
- ✅ **Point d'exécution UNIQUE (2026-08-01, `86889ca`)** — le studio ne court-circuite plus
  `execute_tool` : `create`/`start` passent par lui. La logique que le runner avait ré-implémentée chez
  lui est promue au commun : `sanitize_tool_args()` (coercition par schéma + filtre de signature) et
  `primary_arg_name()` (nom du 1er paramètre DÉRIVÉ de la signature → plus besoin de connaître
  `media_id`/`transcript_id`/`generation_id`). Deux briques dans `param_schema.py` :
  `schema_for_app()` (accesseur unique F3, résolution par le pointeur déclaratif) et
  `coerce_schema_values()` (délègue les bornes à `coerce_params`). Gains : l'assistant et l'API
  filtrent/coercent comme le studio (avant : `TypeError` sur argument inconnu) ; le studio applique
  enfin les **bornes** du schéma (son `_coerce` local typait sans clamper) ; le cas spécial
  `if tool_name == 'sam3_examples'` disparaît. ~~⚠ Reste à migrer : `manifests/builtin/app.py::_params`
  garde sa propre copie de la résolution (territoire d'une autre instance).~~ ✅ 2026-08-13 : `_params`
  délègue à `param_schema.declared_param_schemas` (`manifests/builtin/app.py:424-430`).
- **Trous** : garde MEDIA_ROOT dupliquée ~8× (non remesuré) ; ~~**pas de test de contrat** sur la triade~~
  → `tests_tool_api_start` (`EveryTriadIsDeclaredTest`, `TriadStatusFormsTest`, 2026-10-12) (bug describer
  output_format→output_style découvert au runtime).
  - ✅ **CONTRAT ALIGNÉ (2026-08-02, `14332b8`) — 34/71 → 71/71 sur les 10 apps.** Avant : anonymizer
    3/17, converter 1/12, describer/transcriber/composer −3 ou −2 ; ces params étaient réglables dans
    l'UI mais **tombaient silencieusement** dès qu'on passait par un outil (le studio les jetait déjà,
    sans le dire).
    **Mécanique descriptive, aucune liste recopiée** : chaque `add_to_<app>` ouvre `**params`, et
    `schema_model_kwargs()` (params déclarés QUI SONT des champs du modèle — 27/37) +
    `schema_extra_params()` (transitoires → champ JSON de l'app, 10 pour `converter.options`) les
    appliquent. `sanitize_tool_args` accepte **signature ∪ noms du schéma** : un param ajouté au
    schéma devient transmissible **sans toucher à la signature** — c'était la dérive à éviter.
    Pièges traités : collision `describer output_format`↔`output_style` (kwarg public ≠ champ modèle) ;
    `converter.media_type` DÉTECTÉ depuis le fichier, exclu pour qu'un appelant ne l'écrase pas ;
    converter auto-démarre → `options` posé À LA CRÉATION, pas après coup.
  - ~~⚠ **3e copie restante** : `converter/views.py:229` re-liste **14 clés d'options en dur** avec son
    propre casting, alors que le schéma les déclare. À faire adopter `schema_extra_params()` (app en
    lecture seule pendant le chantier design des cards).~~ ✅ soldé (vérifié le 2026-10-31) : le
    converter pose ses réglages par la cascade commune (`apply_birth_settings` → `new_element_settings`,
    `converter/views.py:218-242`) et `poser_reglages` (colonnes, `_apply_job_settings` `:418-476`) —
    plus de liste en dur.
  - **Le chantier « supprimer `TOOL_DESCRIPTIONS` » est maintenant DÉBLOQUÉ** : il était nuisible tant
    que le contrat était rompu (on aurait annoncé à l'assistant des params que la fonction refuse).
  - ✅ **Tranché (2026-08-01)** : l'alias `add_to_imager` EXISTE (`tool_api.py:1889`, entrée du registre `:4144`, bloc « aliases
    normalisés » STUDIO_VISION 2026-07-12) — le runner studio fonctionne. Mais il n'a **pas de description**.
- ✅ **CHAÎNE CONCURRENTE SUPPRIMÉE (2026-08-02, `6650617`)** — `TOOL_DESCRIPTIONS` (dict manuel de
  278 lignes) remplacé par `tool_descriptions()`, **dérivé** : `APP_CATALOG` (phrase FR) + docstring +
  schéma + signature réelle. Mesuré : **43/43 outils décrits** (était 40/43), **157 arguments
  documentés** avec types/choix/bornes/défauts (le dict en décrivait 21 sur 71 params).
  `build_tools_list()` itère désormais le registre → le prompt de l'assistant est exhaustif **par
  construction**, et `start_composer` y est enfin. Le nom `TOOL_DESCRIPTIONS` reste importable via un
  `__getattr__` de module (PEP 562) et rend la version dérivée — `manifests/builtin/app.py` (autre
  instance) en bénéficie sans être modifié. **Convention de nommage de la triade rapatriée** dans
  `tool_api` (`app_id_for_tool`, `tool_role`, overrides) ; `accounts/permissions` ne garde que la
  DÉCISION d'accès.

  **Surface outils courante** (couche factuelle auto-générée, ROADMAP §16.9 ①) :

  <!-- WAMA:FAITS(outils) — généré par « python manage.py doc_facts », ne pas éditer -->
- Outils au registre (`TOOL_REGISTRY`), hors bac à sable : **146** — transverses : 79 · apps de WAMA : 35 · surfaces hors catalogue : 32
- Outils décrits (`tool_descriptions()`, dérivé) : **146/146**
- Arguments documentés (types/choix/bornes/défauts) : **496**
- Les jumelles du bac à sable et les apps nées d'un manifeste (en construction) ajoutent leurs outils là où le bac à sable est installé (gitignoré) : le registre « Outils de l'assistant » (`tools`) les compte à l'exécution, ce fait non
<!-- /WAMA:FAITS(outils) -->
- 🔴 **PANNE TROUVÉE ET CORRIGÉE au passage — `describer.output_format`** (signalée par Fabien) :
  `output_style` est un **STYLE de description** (résumé / détaillée / synthèse scientifique / points
  clés / **compte-rendu de réunion**), PAS un format de fichier — celui-ci est choisi par
  l'utilisateur APRÈS le traitement. Le champ a été renommé (migration `0008`) sans alias sur le
  modèle et sans répercussion complète : `get_describer_status` faisait `desc.output_format` →
  **AttributeError dès qu'un utilisateur avait une description** (panne reproduite). De plus la
  validation était une liste EN DUR de 4 styles alors que le schéma en déclare 5 : `meeting` était
  proposé par l'UI et **refusé par l'outil**. Valeurs désormais dérivées du schéma, kwarg public
  renommé `output_style` (son nom entrait en collision de sens avec le `output_format` de
  reader/converter, qui désigne un vrai format de fichier).
  ~~⚠ **Reste** : `describer/utils/text_describer.py:128,172` lisent encore `description.output_format`
  → même AttributeError au traitement (app en lecture seule pendant le chantier cards).~~ ✅ soldé
  (vérifié le 2026-10-31) : `describer/utils/` ne garde que `content_analyzer.py` et `model_config.py`,
  les describers sont des `backends/` ; plus aucune lecture de `.output_format` dans `wama/describer`
  ni `wama/common/backends` hors migration.
- ~~⚠ CHAÎNE CONCURRENTE MESURÉE (2026-08-01) — `TOOL_DESCRIPTIONS` double `PARAMS_JSON`.~~ (soldé)
  Les params sont déclarés une fois, typés, dérivés du modèle Django (`params.py` → `derive_from_model`,
  consommé par les modales, l'inspecteur ET le studio via `params_module/params_attr`). `TOOL_DESCRIPTIONS`
  en est une **recopie manuelle en français**, non typée, qui dérive :
  - **21 / 71 params typés décrits (30 %)** — ex. transcriber : `generate_summary`, `summary_type`,
    `verify_coherence` invisibles pour l'assistant IA.
  - **`build_tools_list()` itère `TOOL_DESCRIPTIONS`, pas `TOOL_REGISTRY`** — malgré son docstring qui
    annonce « source unique → liste exhaustive → plus de divergence prompt↔registre ». L'assistant voit
    **40 outils sur 43**.
  - **Conséquence fonctionnelle réelle** : `start_composer` ET `add_to_composer` sont invisibles et
    `auto_start` n'est pas posé sur composer → **l'assistant peut créer une composition et suivre son
    statut, mais ne peut pas la lancer**. (imager s'en sort : `start_imager` est décrit.)
  - **Cible** : supprimer `TOOL_DESCRIPTIONS`, tirer la description des params du REGISTRE (`params.py`,
    via le pointeur déclaratif `GENERIC_APPS.params_module/params_attr`) — conformément à la chaîne
    `manifeste → ingest → registres → mécanismes` : le manifeste NE DOIT PAS être lu à l'exécution,
    il sert à valider/confronter les registres, qui restent la source des mécanismes.
- **Manifeste** : `prompts.{targets, skills}` + `tool_api.{add,start,status,descriptions}`.

### F7 — Permissions & scope données  ⟷ `SPEC §F7`
- **Gating d'app** (`permissions.py`) : 2 axes **tier** (`TIER_ORDER`, bypass dev/admin) + **rôles** (Groups
  `role:*`). `AppAccessPolicy` DB (DEFAULT = seed). **Point de décision unique `accessible()`** appliqué :
  nav (complet), studio **palette** (oui). Vues = décorateur `@app_access` au cas par cas (pas généralisé).
  *(Retiré le 2026-11-05, R215 : `AppAccessMiddleware` juge TOUTES les routes de chaque app —
  mesuré, `permissions.unguarded_routes` vide pour les dix apps et leurs jumelles ; le
  décorateur redisait sa décision sur une à sept vues. Critère `access_guard_routes`.)*
- **Surface OUTILS gardée ✅ (2026-08-01)** — `tool_accessible()` + `app_id_for_tool()` (`permissions.py`,
  pendant de `app_id_for_path` : dérive l'app de la triade F6, `TOOL_APP_OVERRIDE` pour les noms historiques
  `create_image`/`synthesize_text`/`compose_music`/`convert_file`, alias `audio_enhancer`→`enhancer`).
  **Mesuré : 40 outils gardés / 43 (au 2026-08-01), 3 transverses assumés** (`list_user_files`, `translate_text`,
  `switch_ui_mode`), 0 app inconnue. `TOOL_REGISTRY` a **4 consommateurs** : 2 d'EXÉCUTION (`execute_tool`
  et `generic_runner` qui le court-circuite via `getattr`), 1 de LISTAGE (`ListToolsView`), 1 de PROMPT
  (`build_tools_list`, qui itère en fait `TOOL_DESCRIPTIONS` — cf. divergence F6 ci-dessous).
  Garde appliquée aux 3 premiers :
  `execute_tool` (assistant IA + `POST /api/v1/tools/run/` → **403**, payload aligné sur
  `AppAccessMiddleware._deny`), `ListToolsView` (**`tools/list` filtré** — il annonçait des outils que
  `run` refuse), et la boucle de nœuds de `studio/tasks.py:181` (**clôt le trou #7**, le RUN ne repassait
  pas par `accessible()` et `generic_runner` court-circuite `execute_tool` via `getattr(tool_api, …)`).
  ✅ *État au 2026-10-31 (mesuré — la puce ci-dessus est la photo du 01/08)* : `tool_accessible()`
  reste dans `accounts/permissions.py:289` ; `app_id_for_tool()` (`tool_api.py:4747`) et
  `TOOL_APP_OVERRIDE` (`tool_api.py:4180`) vivent dans `tool_api`. `TOOL_REGISTRY` : 1 point
  d'exécution (`execute_tool`, emprunté par l'assistant, l'API ET le studio — `generic_runner.py:339`,
  `:357`), 1 listage (`ListToolsView`), 1 prompt (`build_tools_list` `tool_api.py:5438` →
  `tool_descriptions()`, donc le registre). La garde locale de `studio/tasks.py` est retirée : c'est
  `execute_tool` qui applique `tool_accessible()` (commentaire `studio/tasks.py:586`). Nombre d'outils :
  fait généré `WAMA:FAITS(outils)` en F6.
  ⚠ Ce n'était pas un trou théorique : `AppAccessMiddleware` ne voit pas `/api/v1/…` (`app_id_for_path`
  → `None`) **et** l'auth DRF par token s'exécute APRÈS le middleware → un token contournait tier+rôles.
- **Scope données** (`ScopedVisibility` : private/project/unit/public + `OrgUnit`/`Project`) = **orthogonal**
  au gating d'app. Consommé par médiathèque, `UserFunction`, `Manifest` sandbox.
- **Manifeste** : `access.{roles,public,min_tier}` (lit la DB via `_policy_for`) ; `data_scope` **absent par
  choix** (ScopedVisibility porte sur les données produites, pas sur l'app) — à trancher.

### F8 — Studio (orchestration)  ⟷ `SPEC §F8`
- **`GENERIC_APPS`** (~10 lignes/app) + `build_generic_runner()` : `create`/`start` via `execute_tool`
  (coercition et filtre de signature au commun : `sanitize_tool_args`, `primary_arg_name` — corrigé le
  2026-10-31, `generic_runner.py:339`, `:357` ; ex-`getattr(tool_api, add_to_<app>)` + `inspect.signature`) ; `poll` via `DetailRegistry.get(app)['model']`. **10/10 normalisées**,
  shim `runners.py` vidé.
- **Graphe** : `StudioPipeline.graph` (nodes/links JSON) + `StudioRun.node_states`. Un nœud référence l'app
  **par string**. `run_pipeline_task` : `topo_order()` DAG, nœuds source (`text_input`/`media_import`) et sink
  (`studio_output`→`UserAsset` médiathèque).
  *(précisé le 2026-09-15) : depuis le 2026-09-09, nœuds `function` (`function:<clé>`) et source
  `dataset_input` ; type de nœud `pipeline` décidé le 15/09 (codé le 2026-11-02 pour les pipelines
  enregistrés, déployé au lancement, posé depuis la section « Pipelines » du canvas — §10.6
  3.1). `node_states` (un JSON par
  run) sera remplacé par une ligne d'exécution PAR PROCESS — §10.6 point 4.1.*
- ~~**Trou** : `renderNodeParams` appauvri (cf. F3).~~ ✅ 2026-10-12 : réglages des nœuds par `WamaParams`
  (§10.6 point 3.3bis, R1). ~~**Cible : E/S du nœud DÉRIVÉES des ports**, pas re-saisies.~~ ✅ résorbé
  le 2026-08-11 (§10.1, `_fill_io_from_ports`) ; reste la sentinelle `'auto'` propre au studio.
- **Manifeste** : `studio.{runnable, primary_input, input_kwarg, fixed_kwargs, auto_start}` — ports/output_type
  **lus depuis `ports`** (fin de la double saisie).

---

## 10. La cible de convergence (careful, ne rien perdre)

**Principe** : le manifeste `app` devient la **source unique dont chacun tire ce dont il a besoin** ; les
registres actuels deviennent des **projections re-synchronisables** (discipline ingest : idempotent /
réversible / `verify`). On préserve tout le riche, on régénère le simplifié.

**Séquence prudente (préalable au code-gen) — c'est la « §10.x » que cite le code :**

### §10.1 — E/S : `GENERIC_APPS` = projection des ports — ✅ FAIT (2026-08-11, `b91f875`)
`_fill_io_from_ports()` dérive `input_kinds`/`primary_input`/`output_type` de `studio_node_ports()`
à l'import, **ordre préservé** (= priorité de résolution de l'entrée primaire). Champs de câblage
runner conservés déclarés. Rétrécissements de nœud déclarés par `io_scope` (imager V1 txt2img,
enhancer média, avatarizer audio) ; E/S manuelle sans `io_scope` → verdict `drift`
(`studio_redundancy`). Correctif de données appliqué : describer `input_types` `text`→`document`
(le `text` fabriquait un port prompt fantôme). Le converter, qui avait perdu `archive` dans la
redéclaration manuelle, le récupère par construction. Mesuré : 10/10 agree (7 derived / 3 narrowed).

### §10.2 — Adopter les briques sous-adoptées — 🔄 (chantier d'homogénéisation, indépendant du manifeste)
WamaParams sur les apps hand-built restantes + modale batch + ~~studio→WamaParams (supprimer
`renderNodeParams` — route : §10.6 point 3.3bis, marche R1)~~ ✅ 2026-10-12 ; chips ; `select_model()` ; **enum de statut commune** (tuer les 3 tables
d'alias) ; `during_preview` émission (9 apps).

> ✅ *État au 2026-10-31 (mesuré, la liste ci-dessus est celle d'août)* : cycle `settingsModal` 10/10
> (§F3) ; rendu de lot `context:'batch'` 10/10 (§F3) ; chips 10/10 (§F3) ; résolution commune des
> modèles par les 9 apps à modèles (§F4) ; UNE table d'alias de statut (`common/models.JOB_STATUS_ALIASES`,
> §F5) ; `during_preview` 10/10 apps émettent (§F3b, `app_registry.py` : 10 `during_preview=True`).
> Reste 🔄 : la coquille de modale à la main, les champs de VOLET générés (§F3, 1/10 au 27/09).

**✅ Ajout du 2026-08-23 — les ACTIONS DE CARD sont sorties de ce chantier.** ⚙ Paramètres et
🗑 Supprimer ont rejoint `queue-actions.js` (déjà domicile de ⧉ Dupliquer) : **11 cards portées**,
six graphies résorbées par action, critères `settings_wiring` et `delete_wiring` verts 10/10, et
les deux gestes PROUVÉS au clic (`<app>.settings` et `<app>.duplicate_delete`, 7 OK / 0 échec).
⚠ **Ne pas confondre avec la ligne WamaParams ci-dessus** : la brique prend le BOUTON et la
DÉLÉGATION ; le CONTENU des modales est déjà schéma-driven partout (`WamaParams.render(host,
schema, {context:'item'})`), ce qui reste à porter est l'ORCHESTRATEUR `WamaParams.settingsModal()`
(2/10 → 10/10 au 2026-09-26, §F3) — deux couches distinctes qu'un raccourci de lecture confond facilement.

**⚠ TROU DE LA ROUTE, fermé le 2026-09-15 — supprimer une card de LOT.** Le portage du 23/08
(`145e738f`) a rendu le rechargement après 🗑 CONDITIONNEL à un champ `batch_changed` que chaque
vue écrivait à la main (8 apps sur 10) et que rien ne mesurait : `delete_wiring` atteste le bouton,
pas la réponse. Converter et imager ne l'écrivaient pas → un lot réduit à une card restait affiché
en lot jusqu'au rechargement manuel (constat Fabien, 14/09). ⚠ La 1ʳᵉ correction (14/09) ajoutait
le champ dans ces deux vues : un correctif APP PAR APP, retiré. Correction AU COMMUN, validée par
Fabien le 15/09 :
- serveur — `batch_common.batch_snapshot` / `batch_state` : la vue dit ce que DEVIENT le lot (les
  11 vues de suppression + `views_gen`, plus aucune recherche du lot écrite à la main) ;
  `is_batch_child` : l'`in_batch` des 11 vues `card_html`, où cinq variantes coexistaient (dont
  une fausse, `.exists()` de l'enhancer, et quatre absentes) ;
- navigateur — `queue-actions.js` met la file à jour SANS RECHARGEMENT DE LA PAGE : lot vidé
  retiré · lot réduit à une card redevenu card simple, redemandée au serveur (`WamaApp.fetchCard`,
  `data-card-url` posé par `_queue_entry.html`) · card mère aux compteurs à jour
  (`data-batch-field` de `_batch_card.html`) ;
- alignements : `imager:card_html` répond du HTML (seule vue en JSON) ; `synthesizer:card_html`
  (ex-`synthesis_card_html`, route `card/<pk>/html/` de `urls_gen`) ; la jumelle `converter_01`
  reçoit `BatchMixin` (glue commune invisible au rendu depuis la facette `data`) ;
- retirés : `batch_changed`, `batch_utils.find_member_batch` (REMOVAL_LEDGER).
Tenu par `common/tests/tests_queue_delete_contract.py` (vue par vue, 11 surfaces + le jumeau
gabarit↔JS de l'entrée unitaire) et le geste navigateur `<app>.delete_from_batch`.
**Et par la GRILLE** (demande de Fabien : « s'il manque des critères dans la grille il faut les
rajouter ») — `delete_wiring` attestait le bouton, jamais la réponse : 5 critères F5 ajoutés,
`delete_batch_state`, `card_in_batch`, `batch_semantics`, `queue_order` (verts 10/10) et
`card_refresh_common` (**0/10** : les copies locales du rafraîchissement de card, 12 sites sous
5 noms, sont le portage restant vers `WamaApp.fetchCard` → 10/10 au 2026-09-22, `AGENTS.md`
§conformité). Au passage, 3 critères existants
rattachés à leur vrai mécanisme (`init_from_schema`, `inspector_actions` → `inspector` ;
`result_tabs` → `result_tabs`), que `mechanisms_without_criterion` (ex-`mecanismes_sans_critere`)
déclarait non vérifiés.

**⏳ PROCHAIN CHANTIER (demande de Fabien, 2026-09-15) : l'inventaire des RECHARGEMENTS DE PAGE.**
Un rechargement ramène l'utilisateur en haut de la file : « quand on peut éviter de recharger la
page, on évite ». Relevé le 2026-09-15 dans le seul JS commun (`location.reload`, hors apps) :
⧉ Dupliquer (`queue-actions.js`), actions de LOT (`groupAction`), sortie de lot au glisser-déposer
(`wama-queue-dnd.js::succeed`), menu « … » (`wama-card-menu.js`, 3 sites), inspecteur
(`wama-inspector.js`, 2), import (`wama-import.js`, et `wama-app-base.js` sur `wama:fileimported`),
lot par fichier (`batch-import.js`), catalogue (`wama-catalog-refresh.js`). Les rechargements
propres aux apps restent à relever. `applyBatchState` et `fetchCard` sont la base commune.

**Prochaine brique sous-adoptée, MESURÉE le 2026-08-23 : `WamaApp.Poller` — 4 apps sur 10**
(transcriber, enhancer, imager, reader). C'est ce que le portage des actions a rendu visible :
le résidu que chaque app garde après une suppression (« arrêter le polling ») n'est pas une
spécificité, c'est la trace de cette brique non adoptée. Il disparaîtra à mesure de l'adoption —
et `WamaApp.emptyState`, adopté par 1 app avant que le converter ne le rejoigne, est le suivant
sur la même liste. *(Retiré le 2026-10-20 : l'état vide est rendu par la FILE commune et basculé
par sa brique — §F3b ; `REMOVAL_LEDGER`.)*

> ✅ **`WamaApp.Poller` ADOPTÉ PARTOUT (2026-10-13)** — constat de Fabien (Imager figé, modales
> ouvertes « d'un coup ») : les boucles relançaient sans attendre la réponse et tournaient en
> onglet caché. La brique tient désormais deux règles — **jamais deux requêtes d'un poller en
> vol** (le tour suivant part à la réponse) et **rien en onglet caché** (un tour au retour) — plus
> `request(id) → Promise` pour un tour qui n'est pas un GET JSON (POST, plusieurs appels, un
> chargeur qui rend lui-même) et l'attente d'un `onData` asynchrone. Portés dessus : les 10 apps
> Médias, le studio, le gestionnaire de fichiers, le model manager (dont la dette
> `createMirrorBackupUI`), le cam_analyzer, et les briques communes (barres de file — UNE boucle
> par endpoint —, console, pied de page, suivi « pendant »). Les copies « de repli si WamaApp
> absent » (enhancer, reader) et les `updateGlobalProgress` neutralisées (4 apps) sont retirées.
> **Garde : `tests_poller_js.EveryPollingLoopIsTheCommonOneTest`** — tout `setInterval` restant
> du code des apps est déclaré avec sa raison (aucun n'interroge le serveur en boucle rapide) ;
> la liste ne peut que descendre. Le générateur garde un balayage DOM (`_pollRunning`, sans
> requête) qui confie les cards lancées ailleurs au Poller.

### §10.3 — Write-back (code-gen) depuis le manifeste — `access` ✅ (DB) + `identity`/`ports`/`capabilities`/`studio`/`modes`/`prompts`/`params` ✅ (2026-08-11) + `inspector` ✅ (A3) + `tool_api` ✅ (A4) ; `processing` = projection PARTIELLE assumée (urls comparable ; tasks A2b et models A5 en CREATE-ONLY — les corps/champs restants = marche B)

> ✅ **MARCHE B1 CLOSE (2026-09-02 soir)** — le corps des tâches se COMPOSE depuis le
> manifeste : `backends/__init__.ROUTES` de l'app (nature → callable au CONTRAT COMMUN des
> backends, normalisé le même jour sur les 5 du converter) monte au manifeste
> (`processing.backend_routes`, ingest `builtin/app.py`) ; `tasks_gen` remplace le stub
> `NotImplementedError` par le corps composé (résolution par la nature, valeurs effectives
> des COLONNES — modèle événementiel `ROADMAP §23.2quater` —, import RELATIF AU PAQUET :
> la jumelle résout ses copies sans citer un nom d'app). **Mesuré : la jumelle a converti
> un PNG réel en JPEG lisible (SUCCESS).** Une app sans `ROUTES` garde son trou marqué.
> Restes B : l'étalement du preset au clic côté généré ; `quick_convert`/profils (endpoints
> 501 de la jumelle) ; B2 (backends de modèles connus — 1er livré : Table Transformer).
>
> ✅ **MARCHE B2 — LE LLM QUI ÉCRIT LE BACKEND EXISTE (2026-09-29, `feef9b7`, `aa0ad6c`)** —
> les trois backends B2 d'avant (Table Transformer, Audio8, Qwen3-TTS) ont été écrits à la main ;
> le « LLM de la marche B » annoncé ci-dessous n'avait pas d'implémentation. Rôle `backend`
> (`wama-dev-ai/run_backend.py` + `prompts/backend.txt`) : matière MÉCANIQUE (manifeste — refus
> sans anatomie ni moteur —, contrat dérivé de la tâche, 1-2 voisins TIRÉS DU VIVIER ci-dessous,
> code d'inférence publié avec le modèle) → UN appel LLM bridé au niveau dev → contrôles
> (`common/services/backend_proposals.py`), résolution SIMULÉE par le vivier, smoke CPU → geste
> « Valider » du model manager, qui ÉCRIT le module dans `wama/common/backends/` (levée ciblée
> de la règle, `AGENTS.md §Collaboration wama-dev-ai`). **1ᵉʳ backend ainsi écrit et validé :
> `supra2_img_onnx_backend.py`** (Supra2-IMG-ONNX, texte→image, `onnxruntime`), par
> gpt-oss-120b (Albert) — correct à l'image, trois défauts de QUALITÉ relevés à la relecture et
> laissés tels quels pour la mesure. Nouvelle règle de RÉSOLUTION née du cas : la tâche voyage
> et un contrat LIANT écarte un backend qui n'en dérive pas (`TASK_CONTRACTS`). Trois briques
> extraites AVANT qu'un LLM ne les recopie : `model_components.component_paths`,
> `onnx_utils.onnx_providers`, `manifests/proposals.py`. Détail et trous :
> `PROSPECTION_PIPELINE.md §Session du 2026-09-29`. ⏳ Rejouer la chaîne par qwen3.8 (comparer).
>
> ✅ **VIVIER DES BACKENDS — registre DÉRIVÉ (2026-09-03, demande Fabien)** — le LLM de la
> marche B doit « piocher dans le vivier pour s'inspirer du plus approchant » : c'est
> `common/services/backend_inventory.py` (12ᵉ registre, page `/common/backends/`, nature
> `DERIVED` — rien de stocké, rien à actualiser). Il balaie le paquet `backends` de chaque app
> INSTALLÉE (ROUTES/RESULT/NATURE_FIELD + classes `BaseModelBackend`, **modules frères compris**
> — s'en tenir à l'`__init__` ratait 4 apps sur 9) et recoupe le catalogue `AIModel`. Chaque
> entrée porte la **signature de voisinage** « natures → saveur » + paquets, VRAM, modèles
> servis : c'est la clé de tri du « plus approchant ».
>
> ⚠⚠ **MIS À JOUR le 2026-09-08 — ce paragraphe décrivait un état RÉVOLU.** Il disait « il LIT
> `wama/<app>/backends/` » et « **0 lien fin déclaré** » : les deux sont faux depuis.
> ① **Les backends ont quitté les apps** (décision Fabien : *« ils ne sont pas censés être dans
> les app, seulement appelés par elles ; s'ils sont dedans, ils gardent un lien avec l'app »*) —
> **11/11**, les 35 classes vivent sous `wama/common/backends/`, et le balayage les y trouve
> parce que `wama.common` est une app installée comme une autre : **le vivier n'a demandé aucune
> adaptation**. Ce qui reste dans une app est sa décision de ROUTAGE (`ROUTES`/`RESULT`/
> `NATURE_FIELD`) et son manager, jamais une classe de backend.
> ② **Le lien fin EXISTE et se mesure** : le modèle déclare son moteur
> (`composition.runtime.engine`, dérivé du snapshot quand personne ne le déclare), le backend
> déclare celui qu'il pilote (`ENGINE`) et ce qu'il sert (`SUPPORTED_MODELS`, **en littéral** —
> l'inventaire lit par AST). **116/116 modèles déclarent un moteur, 100 résolvent un backend**
> (`manage.py check_backend_links`, qui dit aussi le sens inverse : 0 backend orphelin MUET).
> `backend_ref` ne sert plus qu'à la PROVENANCE et son retrait est un ménage en attente.
> *Un chiffre de doc n'est vrai qu'à sa date : celui-ci se relève par une commande.*
>
> ✅ **B1 ÉTENDUE À UNE 2ᵉ APP — describer, 1ʳᵉ À MODÈLES IA (2026-09-03)** — le contrat
> gagne une SAVEUR déclarée par `backends/__init__.RESULT` (→ `processing.backend_result`) :
> `'file'` (défaut, pilote converter — le backend écrit `output_path`) / `'text'`
> (describer — le backend REND le texte : `callable(input_path, options, progress_callback,
> partial_callback, console) -> str`, la tâche le persiste dans la colonne `field` déclarée
> et publie l'aperçu PARTIEL). `NATURE_FIELD` (→ `processing.backend_nature_field`) nomme la
> colonne de nature (describer : `detected_type` ; défaut `media_type`). Portage source =
> TRADUIRE et REMPLACER : les 4 describers d'`utils/` sont devenus `backends/` ORM-free (la
> jumelle copie le paquet et l'exécute tel quel), `workers.py` = 5 lignes + glu
> (`run_item_task`), garde `WAMA_GPU_SAFE_MODE` sur la cascade Ollama AUTOMATIQUE.
> **Mesuré : `describer_01` (5/7 substitués) a DÉCRIT une photo réelle par le corps COMPOSÉ
> (BLIP poids réels, CPU forcé, SUCCESS + result_text).** Deux trous NOMMÉS par la jumelle :
> `views` — le gabarit v1 ne rend que la file à FK DIRECTE (converter), le describer a un
> batch à modèle de LIAISON → refus propre, la jumelle garde sa copie ; `models` — verdict
> `revert` (champs de RÉSULTAT hors spine : summary/coherence_*, trou marche B connu).
> La GRILLE mesure désormais la chaîne côté app (4 critères 03/09 : `backend_routes`,
> `task_skeleton`, `detail_spec`, `triad_specs`) — describer **100 %**, 2ᵉ plein score.

> **⚠ GRILLE RECALIBRÉE après l'externalisation des backends (2026-09-08).** Depuis
> `397cbe25`, aucune app ne porte de classe de backend : les 35 classes vivent sous
> `wama/common/backends/`, et une app **appelle son modèle**, dont le catalogue résout le
> backend (`AIModel.source` → `composition.runtime.engine` → `ENGINE`/`SUPPORTED_MODELS`).
> Six critères F4/F5 lisaient encore `wama/<app>/**/*.py` : remesure du matin =
> `backend_packages` **0/10**, `hf_cache_isolation` 🔶 **9/10**, `backend_contract` rouge sur
> 4 apps, `vram_unloader` en faux N/A sur l'anonymizer — sans qu'une seule déclaration ait
> disparu. Défaut d'INSTRUMENT, 5ᵉ occurrence du précédent `btn_order`/`status_vocab`/
> `batch_card_common`/`hf_cache_isolation` : *un critère doit SUIVRE la règle qu'il mesure
> quand elle change*. Correctif : la résolution est STATIQUE et partagée
> (`backend_inventory.resolve_entry` = la décision de `backend_for_model` sans l'import ;
> `app_backend_paths(app)` = les fichiers des backends que l'app résout) ; la grille lit
> **le code de l'app ∪ ses backends résolus** (`_AppFiles.backend_paths` : lien du
> catalogue ∪ modules de `wama.common.backends` que l'app importe, ∪ leurs bases métier —
> `detection_base`, `tts_base`… — car c'est la base qui nomme `BaseModelBackend`), hors
> commentaires et hors harnais (`tests*`, `nightly_*` : le reader était vert « via
> `tests_table_transformer.py` »). `backend_routes` garde son sens — les ROUTES sont une
> décision d'APP, « ce n'est pas un reste, c'est la frontière » — mais dit la vraie raison
> (« N backends résolus au substrat, aucune ROUTES déclarée » au lieu de « moteur enfoui »).
> Après : les 6 critères verts sur 9 apps applicables (converter N/A), 7 rouges
> `backend_routes` = le vrai reste. Tenu par `wama/common/tests/tests_conformity_backends.py`.

> ✅ **UNE PORTE PAR NATURE (2026-10-05)** — `backends/manager.route_for_nature(package, nature,
> routes=None)`, à côté des portes du catalogue (`backend_for_model`/`backend_for_key`), dont elle
> est l'autre moitié : celles-là vont du MODÈLE au backend, celle-ci suit la décision de ROUTAGE
> de l'app. La résolution « `ROUTES[nature]` → import relatif au paquet → callable » était
> recopiée quatre fois (enhancer `_route`, describer, corps émis par `tasks_gen`, conversion
> inline du converter), et **la tâche du converter CONTOURNAIT ses propres `ROUTES`** par un
> `if/elif` écrit à la main (`converter/tasks.py`, mesuré : ses ROUTES ne servaient qu'au
> manifeste et à la jumelle — vert au critère `backend_routes` sur une déclaration morte). Les
> quatre passent par la porte ; la conversion occupe 0-90 % (le post-traitement IA qui suit
> parle de 90 à 98 : une vidéo montait à 100 puis redescendait). Gardes :
> `tests_route_for_nature` (la porte ; aucune lecture de `ROUTES` à la main ; la glu du
> converter suit sa TABLE, prouvé en la modifiant) — trois mutations tuées.

> ✅ **CRITÈRE `backend_routes` RECALÉ (2026-10-06, décision de Fabien)** — il ne connaissait
> que les `ROUTES` (nature → fonction) et rougissait sur les sept apps dont les process
> choisissent leur backend par le MODÈLE. Or `397cbe25` l'avait tranché : les `ROUTES` sont la
> décision de routage d'APP, **pas** le lien modèle → backend, qui vit au catalogue. Leur
> imposer des `ROUTES` aurait été une déclaration fictive. Mesuré avant : aucun process de ces
> sept apps n'aiguille par nature d'entrée (relevé process par process, lignes revérifiées). Le
> critère reconnaît désormais DEUX déclarations, chacune LUE par sa porte : `ROUTES` lues par
> `route_for_nature`, ou le catalogue par `backend_for_key` / `backend_for_model`. Il dit
> PARTIEL ce qui déclare sans lire (des `ROUTES` mortes — le converter jusqu'au 05/10) ou ce qui
> contourne la porte. Deux restes, nommés par ce qui manque :
> - **synthesizer** — la table `ENGINE_BACKENDS` (moteur → classe) redit le `ENGINE` que chaque
>   backend TTS déclare : la classe ne se dérive pas de la porte `backend_for_model` (laissée en
>   place par `397cbe25` car consommée par le service TTS, sans Django) ;
> - **anonymizer** — SAM3 passe par le catalogue, mais la voie YOLO instancie
>   `anonymize.Anonymize` par son chemin de module (`anonymizer/tasks.py:621` au 06/10 ; *depuis le
>   2026-10-10, l'appel passe par `common/services/detection_ensemble.detect_with_models`
>   (`anonymizer/tasks.py:625-629`), qui importe `Anonymize` (`detection_ensemble.py:59`) — ce reste
>   est à revoir à cette lumière, relevé le 2026-10-31*). Angle mort de
>   `tests_backend_adoption`, qui ne compte que les `from … import Classe` : le critère le voit
>   désormais (`_backend_instantiated_by_path`).
> La mesure est PAR APP : une porte présente suffit au vert, sauf contournement détecté.
> Grille : **957/967**, aucun rouge sur les dix apps. Gardes :
> `tests_conformity_backends.BackendRoutingIsDeclaredAndReadTest` (trois mutations tuées).
>
> ✅ **Soldé le 2026-10-12 — `backend_routes` VRAI 10/10.** ① **synthesizer** : la table n'est
> plus écrite, elle se DÉRIVE — `ENGINE_BACKENDS = engine_classes('text-to-speech')`
> (`backends/manager.py`), lue par AST sur le paquet commun (`backend_inventory.contract_engines` :
> les backends CONCRETS du contrat de la tâche et leur `ENGINE`), sans Django, donc servie au
> service TTS tel quel. Mesuré avant d'écrire : les sept moteurs de la table étaient exactement les
> sept sous-classes de `TTSBackend`, chacune déclarant le même `ENGINE` — dispatch inchangé. Un
> moteur que deux backends du contrat déclareraient est ÉCARTÉ et dit (règle 3 de `resolve_entry`).
> ② **reader** : FAUX rouge — il lance par la porte `backend_instance_for_key` depuis le 07/10
> (`reader/tasks.py:267`) ; le critère ne connaissait que les portes de CLASSE. *Un critère en
> retard d'un mécanisme fait porter une app vers l'ancienne forme pour le verdir* (même leçon que
> `model_caps_ui`, 02/10). Gardes : `tests_conformity_backends` (+2),
> `tests_backend_inventory.EngineTableDerivedFromDeclarationsTest`.
> ③ **anonymizer, `select_model`** (le même jour, décision de Fabien « retirer et arrêter net ») :
> l'ancien sélecteur mono-modèle, son repli écrit en dur (`yolov8m_faces&plates_720p.pt`) et
> l'endpoint mort `model_recommendations` sont RETIRÉS (`REMOVAL_LEDGER R117`). La sélection passe
> par la seule couverture commune (`model_coverage.couvrir_classes`), repli YOLO de SAM3 compris ;
> rien ne couvre → la tâche s'arrête en NOMMANT les classes. Le critère reconnaît `couvrir_classes`
> comme brique commune (multi-modèles, complément de `select_model()`). **Grille : 10/10 à 100 %.**

**Palier `params` (soir, sur dev)** : extract MULTI-SCHÉMAS — tous les attributs `*PARAMS_JSON`
(trou #10 résorbé : imager IMAGE+VIDEO, enhancer MEDIA+AUDIO étaient invisibles), facette
`{primary, schemas}` (forme liste historique acceptée à l'ingest). Projecteur : un `params.py`
écrit MAIN est du code DÉRIVANT (`derive_from_model` + sources dynamiques) → comparaison
SÉMANTIQUE seulement (canonique JSON, tuples profonds) et JAMAIS de réécriture ; module absent →
fichier GÉNÉRÉ marqué (couche de démarrage, à raffiner en `derive_from_model` quand `processing`
génèrera le modèle) ; réversibilité = suppression du fichier marqué. Vérifié : 10/10 noop,
create bac à sable → égalité + `schema_for_app` vivant + idempotence. Roundtrip : **6/10 à 8/12**.

**PASSE INTÉGRÉE du pilote converter (2026-08-11 soir — la « régénération complète » de
l'étape 1)** : suppression EN UNE FOIS de toutes les déclarations régénérables (entrée
APP_CATALOG, entrée GENERIC_APPS, entrée APP_MODES, `params.py`) puis UN SEUL
`write_back(apply=True)` (bac à sable worktree, DB non touchée — `access` inchangé). Jugement
sur les 3 axes actés : **① manifeste** ré-extrait = **8 facettes + enveloppe IDENTIQUES** ;
seuls écarts = drapeaux de la matrice `conventions` dans `capabilities` (7) et `processing`
(anti_race/processing_time/statuses) — tous de la famille MESURÉE du trou #16, sans effet
mesurable ; **② grille** : **93 % (58/62), IDENTIQUE au baseline**, mêmes 4 rouges ;
**③ smoke** : `GET /converter/` 200, `schema_for_app` 17 params, nœud studio E/S dérivées +
`auto_start`, 5 domaines APP_MODES. **Sur le périmètre des 7 facettes, l'app régénérée est
indistinguable de l'app en place.** Ce qui vit encore hors manifeste : le code de `processing`/
`tool_api`/`inspector` (jamais supprimé dans ce test — c'est la marche gabarit ci-dessous).

**Orientation actée pour `processing` (avis critique 2026-08-11, comparaison k8s/Backstage/
ComfyUI/Twenty/Terraform)** : PAS « le LLM génère le fichier » — un **GABARIT** couvre le
squelette conventionnel (models.py/urls/tasks : la grille 72 critères prouve la convention),
le LLM ne génère QUE le corps des backends (la glu d'usage des librairies). Harnais de jugement
= le protocole du pilote (worktree + diff normalisé + grille + smoke), à ériger en process
outillé avant d'ouvrir cette marche.

**Plan d'exécution de la marche (cadré avec Fabien 2026-08-11 soir) — ordre C → A → B :**
- **C. Harnais outillé ✅ LIVRÉ (2026-08-11, 3ᵉ session)** : `manage.py app_regen_check <app>`
  (common/management/commands) érige le protocole de la passe intégrée en commande — gardes
  (fichiers cibles propres, branche ≠ dev/main sauf `--force`, corpus fidèle à l'extraction
  courante hors clés `_` diagnostiques) → baseline → strip (`strip_app_declarations`, nouveau
  geste de harnais dans `builtin/app.py` : retire AUSSI les entrées main, l'inverse assumé du
  contrat du moteur) → `write_back_app(corpus, apply=True, skip=('access',))` (kwarg `skip`
  ajouté : le harnais ne touche JAMAIS la DB) → re-mesure → verdict 3 axes → `git checkout`
  des cibles (sauf `--keep`). Mesure et apply tournent en SOUS-PROCESS FRAIS ancrés sur
  BASE_DIR (dans le process courant, modules params/registres périmés dès le strip ; l'ancrage
  permet `python <worktree>/manage.py …` depuis n'importe quel cwd). Axe ① tolère la famille
  MESURÉE seule (liste explicite `_MESURE_PATHS` : 11 drapeaux capabilities +
  processing.anti_race/processing_time/statuses — trou #16) ; axes ② (conv critère par
  critère, `evidence` exclue car porteuse de numéros de ligne) et ③ (HTTP, schema_for_app,
  nœud studio E/S dérivées, domaines APP_MODES) exigent l'égalité stricte. **Validé sur le
  pilote converter en worktree : VERDICT CONFORME, identique à la passe intégrée manuelle**
  (strip 4 cibles, 10 écarts mesurés tolérés = les 7 capabilities + 3 processing consignés,
  grille 93 % identique, smoke 200/17 params/studio/5 domaines) ; roundtrip 10 apps inchangé ;
  garde branche vérifiée (refus sur dev). Échec ⇒ exit ≠ 0 (chaînable en nightly, trou #19).
- **A. Gabarit (sans LLM)** : `common/manifests/codegen/` — templates du squelette conventionnel,
  trous alimentés PAR LE MANIFESTE : `models.py` (spine user/status/task_id/progress +
  ProcessingTimeMixin + champs DÉRIVÉS de la facette params — l'inverse de `derive_from_model`),
  `urls.py` (STANDARD_ENDPOINTS), `views.py` (fabriques communes : queue_manipulation, anti-race,
  batch unifié), `tasks.py` (gardes crash_redelivery + reconcile + eta), `apps.py` (Detail/
  PreviewRegistry = facette inspector), triade `tool_api` (conventionnelle). Fichiers marqués
  `[manifest-gen]`, mêmes contrats que le moteur commun.
- **B. LLM aux trous restants** (corps des backends) — deux facteurs actés DÈS MAINTENANT :
  1. **Modèle : MESURÉ, pas présumé.** Candidat pressenti par Fabien : `qwen3.6:35b` — vérifié
     2026-08-11 : **MoE** (`qwen35moe`, 36B totaux, 256 experts / 8 actifs, Q4_K_M, 23,9 Go
     tirés sur l'hôte) ⇒ les poids doivent résider (VRAM+RAM) mais l'offload CPU est TOLÉRABLE
     (seuls les experts actifs calculent) — cohabitation partielle avec WAMA envisageable, le
     banc mesurera le débit réel sous offload. Challengers `qwen3-coder:30b` (le verdict « trop
     lourd » de AGENTS.md valait pour l'AGENTIQUE multi-tours — la génération one-shot est un
     autre profil), `gemma4:26b`/`e4b`. Banc indexé sur la TÂCHE canonique (« corps de backend
     depuis manifeste composé + skill »), jugé par le harnais C (compile + contrat
     BaseModelBackend + smoke) — jamais au jugé. Verdict inscrit dans
     `wama-dev-ai/config.py::select_model_for_role()` (chaînes de repli existantes).
  2. **Skill de génération : MISE À JOUR du registre de rôles wama-dev-ai EXISTANT** (cadré
     Fabien — pas de recréation) : `wama-dev-ai/prompts/` porte déjà system/architect/audit/
     debug/dev/librarian + runners (`run_librarian.py` = le patron). Évolution : `dev.txt`
     (générique, sans contrat WAMA) → rôle `codegen` contraint SUR LE MODÈLE DE `librarian.txt`
     (règles strictes, un artefact, jamais inventer) avec contrat `BaseModelBackend` + manifeste
     composé (`requires` app→model→library résolus) + 2-3 backends exemplaires en few-shot (le
     corpus est le matériel d'apprentissage, `ingest.py:43`) + interdits (pas d'import avant
     `HF_HUB_CACHE`, `cache_dir` obligatoire, vocabulaire de statuts canonique).
  Pilote : **transcriber** (composition complète librairie faster-whisper + tous ses modèles).
  **Composition SEMÉE (2026-08-12)** : 8 libraries ajoutées au corpus (extraction mécanique
  importlib.metadata — le librarian LLM reste pour le mode `--repo`, lib non installée) →
  `requires` transcriber = **4 modèles + 9 libraries, 13/13 résolus**. Strates actées
  (SPEC §7.4-5) : socle plateforme (jamais cité) / libraries métier (requires) / outils
  système (trou #15). **Cible finale actée avec Fabien : générer une 11ᵉ app DE ZÉRO —
  Translator sur LibreTranslate** (librarian `--repo` = pilote 2 ; `translate_text` reste le
  verbe tool_api générique, LibreTranslate = backend dédié ; modes realtime + batch dans le
  schéma existant ; le PDF-mise-en-forme = pipeline STUDIO d'abord, app one-click ensuite si
  besoin — *précisé le 2026-09-15 : un pipeline n'appartient pas au studio ; composable au studio,
  lançable depuis une file, §10.6*) — après fin de la route + finalisation du portage.
  Micro-marche AVANT B ✅ LIVRÉE (2026-08-12, question Fabien) : `model` ajouté aux DOSSIERS
  de `manifest_export` — les modèles sont DÉRIVÉS des `requires` des apps (∪ refresh des déjà
  exportés, même logique que les libraries sans semis manuel) → **91 manifestes modèle écrits,
  0 refusé** (le lien `AIModel.source` 91/91 se retrouve exactement), corpus total **110**.
  Noms de fichiers assainis (`:` interdit sous Windows → `transcriber__whisper.json`,
  réversible ; garde anti-collision `__`). L'export fichier ne sert que la revue humaine et
  le few-shot du rôle codegen — la composition résout les requires par extraction LIVE.

- **S. BAC À SABLE — jumelle EXÉCUTABLE (actée Fabien 2026-08-18, marche suivante).** Constat :
  le harnais C régénère EN PLACE (strip→write-back→mesure→restore) — il juge des artefacts,
  jamais une app QUI TOURNE. Or la grille mesure le DÉCLARÉ, le roundtrip le PROJETABLE :
  seule une jumelle exécutable mesure le TOUT — c'est le meilleur détecteur des « trous »
  laissés hors mécanismes (l'écart visuel/fonctionnel entre l'app en place et sa régénérée
  EST la liste des trous). Principe : régénérer une app existante sous un identifiant
  distinct (`converter_01`) qui COEXISTE avec l'app en place → comparaison visuelle
  (Playwright côte à côte) + diff code, puis cycle **ajouter / tester / supprimer**.
  Contrats actés :
  1. **Identifiant** : suffixe `_NN` sur l'app label (`converter_01` — identifiant Python et
     slug URL valides, `/converter-01/`) ; tables Django séparées par construction (préfixe
     app_label) → ZÉRO collision de données avec l'app en place.
  2. **Marqueur déclaratif** : l'entrée APP_CATALOG de la jumelle porte
     `generated_from='converter'` → jumelles ÉNUMÉRABLES (nettoyage sûr, jamais orphelines)
     + badge « BAC À SABLE » dans l'UI. ⚠ Recalé 31/08 : « + l'id du run de génération »
     promis ici n'a JAMAIS été écrit (le registre porte label/created/stage/substituted) —
     contrat amendé plutôt que code ajouté, l'énumérabilité n'en a pas besoin.
  3. **Gating dev-only** (app_access) : invisibles des non-devs.
  4. **Cycle outillé, jamais manuel** : `manage.py app_sandbox` à QUATRE actions (recalé
     31/08 — « create/drop » écrit ici ignorait le cœur de S2) : `create <app>` /
     `drop <app_NN>` (migrate zero + retrait INSTALLED_APPS/urls/registres — symétrique et
     complet, écho staticfiles compris) / `list` / `substitute <label> <cible>` (7 cibles
     codegen, cf. jalon S2).
  5. **La jumelle RÉFÉRENCE le monde, elle ne le duplique pas** : même catalogue `AIModel`
     (lecture), mêmes briques common, mêmes workers — on régénère l'APP, pas la plateforme.
  6. **Diff normalisé** : dé-suffixer avant diff (étend le principe du harnais C — juger des
     artefacts NORMALISÉS, jamais du byte à byte) ; Playwright = pages côte à côte.
  7. **Pilote : `converter_01`** (app la plus simple, 100 % grille, pilote historique de C).
     ~~les facettes encore non-write-back (inspector/models/processing/tool_api)~~ — recalé
     31/08 : cette liste décrivait le matin du 18/08 ; `inspector` et `tool_api` sont
     projetés (A3b/A4), `models` est rendu depuis la facette `data`. Le principe, lui,
     tient : ce qui n'est pas généré apparaît comme manque VISIBLE de la jumelle — c'est
     le but, pas un préalable.
  > ### 🔒 S — CE QU'UNE GÉNÉRATION NE DOIT PLUS REDÉCOUVRIR (posé le 2026-09-03)
  > *Demande Fabien, mot pour mot : « il faut qu'on fasse les choses proprement pour qu'une
  > nouvelle génération ne redécouvre pas les mêmes problèmes et éviter que l'on tourne en
  > rond ».* Chaque ligne ci-dessous est un défaut RENCONTRÉ, transformé en **garde
  > exécutable** — la liste est le contrat d'acceptation d'une jumelle, pas un pense-bête.
  >
  > | Défaut vécu (app, date) | Forme | Garde POSÉE (exécutable) |
  > |---|---|---|
  > | Import filemanager KO (converter_01 30/08, describer_01 03/09) | dérivation impossible : l'importeur SOURCE n'accepte pas `app_label` | **10/10 importeurs paramétrés** + invariant `ToutImporteurEstDerivableTests` (le PROCHAIN importeur doit l'être) |
  > | Consolidation en lot ratée (converter_01 31/08) | 2ᵉ liste écrite à la main (`target_app == 'converter'`) | dispatch résolu par `generated_from` |
  > | Volet PARAMÈTRES vide (converter_01 31/08) | `params.py` COPIÉ, périmé | cible `params` substituable + **ordre : params AVANT views/templates** |
  > | Boutons de card morts (describer_01 03/09) | templates GÉNÉRÉS × views COPIÉES | **couple views↔templates** : `substitute templates` refuse sans `views:ok` |
  > | File vide sur page 200 (describer_01 03/09) | symbole disparu du généré (`PARAMS`), importé PARESSEUSEMENT par le copié | alias `<X> = <X>_JSON` émis + **juge de cohérence de paquet (AST)** + smoke **« file HABITÉE »** |
  > | Cascade `'false'` sur colonne typée (converter_01 31/08) | coercition absente au générateur | coercition + test |
  > | Batterie 0/11 « échecs » (03/09) | **l'INSTRUMENT** : Playwright sans navigateurs | contre-vérifier l'outil avant d'accuser l'app (`playwright install`) |
  > | Helper ÉMIS à côté d'une brique (`_batch_elements` vs `elements_du_lot`, 22/09 — relevé par Fabien) | chemin PARALLÈLE au commun, écrit par le gabarit | le généré APPELLE `batch_elements`/`attach_to_batch` ; `tests_codegen_lot.CheminDeLotTest` + `LinkFormViewsTest` refusent un `_batch_elements` |
  > | Six vues de lot recopiées dans les 10 apps réelles (22/09, question de Fabien « le batch est commun et porté ? ») | corps conventionnels écrits à la main, 60 lectures de lot sous 5 graphies | fabrique `make_batch_views` (le générateur la CONSOMME, les 10 apps l'ont ralliée le 23/09) + critères `batch_read_common`/`batch_views_common` + `tests_batch_views` |
  > | `workers.py` copié à côté d'un `tasks.py` généré (describer_01 22/09) | Celery autodécouvre les deux : tâche double, import mort vers les vues copiées | `app_sandbox` retire le module supplanté (témoin gardé) — `SupersededTaskModuleTest` |
  > | Registre `sandbox_apps.json` écrasé par deux chaînes parallèles (22/09) | liste entière relue au début, réécrite à la fin | `_save_entry` n'écrit que l'entrée mesurée (`RegistryEntrySaveTest`) — et **jamais deux substitutions en parallèle** |
  > | Serveur démarré SANS aucune jumelle (gunicorn de 15 h 26, 02/11 : aucune route, aucune card au catalogue de `/apps/`, pas une ligne de journal) | registre faux au démarrage (deux lignes de test écrites par un test, restauré à 18 h 05) : lecture illisible prise pour « aucune jumelle », lignes sans paquet écartées en silence, écriture non atomique | `save_registry` écrit à côté puis remplace d'un geste ; registre illisible et lignes sans paquet DITS au démarrage (`wama.sandbox`) — `RegistryReadAtBootIsNeverSilentTest` ; le remède reste une relance |
  > | Page 200 avec 🗑/⚙/↻ en 500 (composer_01 22/09) | vues GÉNÉRÉES × templates COPIÉS : le partial `_generic_card.html` n'existe pas | smoke `card_html` dès que le couple est complet ; un échec des templates ramène AUSSI les vues (`reverted-couple`, `CoupleViewsTemplatesTest`) |
  > | Fichiers de résultat laissés sur le disque (`result_file`, `audio_output`, 22/09) | champs FICHIER supposés (`input_file`/`output_file` seuls) | lus à la facette `data` (`FileField`/`ImageField`) ; contrat GÉNÉRIQUE `tests_queue_delete_contract` sur les jumelles |
  > | Page entière tombée sur un `{% url %}` (`batch_create`, `upload`, 22/09) | nom de route SUPPOSÉ | `urls_gen.ROUTE_ALIASES` (`import_batch`, `generate`/`create`), corps émis sous chaque alias par une règle générale |
  > | ⚙ sans effet sur `describer_01` (24/09 — « aucune app n'a déclaré d'ouvreur », mesuré au navigateur ; la vue d'édition était un bouchon 501) | la route d'édition d'élément a QUATRE noms dans le parc (`update`, `update_options`, `update_settings`, `save_settings`), le générateur n'en connaissait que deux ; et `update_settings` est AUSSI la route GLOBALE de l'anonymizer, sans pk | alias ajoutés + `urls_gen.ITEM_ROUTES`/`alias_fits` : un alias de route d'élément n'est retenu que si son motif déclaré prend `<int:pk>` — lu par le gabarit (ouvreur) ET les vues (corps) ; `tests_codegen_lot.ItemEditRouteAliasTest` sur les 10 apps + contre-épreuve anonymizer ; geste `describer_01.settings` vert après régénération |
  > | « nature '' sans backend déclaré » (describer_01 24/09, geste `processing`) | DEUX gabarits DEVINAIENT le même fait : `tasks_gen` lisait la colonne déclarée (`backend_nature_field` = `detected_type`), `views_gen` supposait `media_type` — l'upload n'écrivait jamais ce que la tâche lisait | `views_gen` lit la MÊME déclaration ; le lot ne reçoit la nature que s'il porte la colonne ; `NatureFieldAgreementTest` (10 apps) |
  > | SUCCESS puis téléchargement 501 (describer_01 24/09) | le gabarit ne servait que `output_file` ; le résultat DÉCLARÉ était un texte (`backend_result` = `result_text`) | `download`/`download_all` servent le résultat déclaré (fichier → sa colonne, texte → `.txt` par `compose_output_name`) ; brique `make_batch_views(output_text=…)` ; `DeclaredResultDownloadTest`, `TextResultBatchDownloadTest` |
  > | Lot généré sans `is_unitary` — card en erreur (converter_02 07/10) | la facette `data` re-sérialisait les champs des mixins du substrat À PLAT, la classe générée n'héritait que de `models.Model` : schéma juste, COMPORTEMENT perdu | facette `data` : `bases` (mixins `wama.common.*`), leurs champs non réémis ; `models_gen` émet `class X(<bases>)` — `GeneratedModelBasesTest` (+ contre-épreuves) |
  > | `models` généré « tient » pendant que `tasks.py`/`utils/cross_app.py` COPIÉS lisent `job.CHAMPS_CROSS_APP`, `cross_app_options` (converter_02 07/10) | la glu du modèle (properties, méthodes, constantes) n'est pas dans la facette `data` ; un membre se LIT, il ne s'importe pas — le juge AST des imports ne le voit pas, aucun smoke ne lance de tâche | **juge des membres de modèle PERDUS encore lus** (`_lost_model_members_read`, sur la substitution `models`) — gabarits lus dans leurs balises et seulement s'ils sont encore rendus ; `LostModelMembersJudgeTest`. Il a nommé aussi `elem.output_filename`, lu par la card GÉNÉRÉE : dérivé désormais par `_decorer` du résultat déclaré |
  > | Deux jumelles effacées du registre (anonymizer_01, reader_01, 07/10) | `remove` réécrivait la liste chargée AVANT son `migrate zero` (minutes) ; `create` idem — le trou que `_save_entry` laissait (22/09) | `_drop_entry` + `create` par `_save_entry` : toute écriture relit à l'instant (`RegistryWritesRereadTest`). ⚠ Et la règle de la ligne du 22/09 tient toujours : **une flotte de jumelles se régénère en UNE voie** — chaque juge lance `manage.py check` sur tout le projet, une jumelle à moitié écrite par une autre voie fausserait son verdict |
  > | `tasks` généré « tient » pendant que le `derive` déclaré par `WAMA_INGEST` n'existe plus (converter_01 18/10, vu par `tests_source_ingest` dans la suite seulement) ; même forme mesurée le 19/10 sur `enhancer_01` (`function_specs` déclare `tasks:generate_eta_key_size`, absent du `tasks` généré) | une fonction DÉCLARÉE PAR CHAÎNE (`derive`, `ProcessSpec.eta`/`result`, `impl`) ne s'importe pas : ni le juge des imports ni un smoke ne la voient | `tasks_gen` émet un **TROU DE GLU** pour chaque fonction qu'une déclaration nomme dans le module de tâches (`declared_glue`, rempli par `app_sandbox glue` ; le contrat n'y est pas recopié, le trou nomme l'appelant dont la docstring le fait) ; `function_specs_gen` et `models_gen` re-ciblent sur `tasks` un chemin vers le `workers.py` que le généré remplace (`generated_task_path`, une seule lecture des modules supplantés, `superseded_task_files`, et des deux formes de chemin, `split_declared_path`, que le juge partage) ; **juge des déclarations par chaîne** (`_declared_paths_unresolved`, sur toute substitution — un NOM de tâche Celery n'est pas un chemin) — `DeclaredPathsJudgeTest`, `DeclaredGlueHolesTest`, muet sur les 10 apps réelles |
  > | `params` généré en NameError à l'import, page en 404 (reader_01 07/10) | le manifeste extrait à chaud porte les objets du schéma : un membre de `TextChoices` sortait par son `repr` (`ReadingItem.Backend.AUTO`) | `params_gen._literal` (valeur de l'énumération, chaîne paresseuse → `str`) + chaque schéma rendu doit passer `ast.literal_eval` — `ParamsRenderedAsLiteralsTest` ; les 10 `params` générés s'importent |
  > | Substitution `tasks` plantée APRÈS l'écriture, jumelle sans verdict (describer_01 07/10) | un fichier NEUF n'a pas de témoin : `temoin.exists()` sur None | garde `temoin is not None` — `NewFileSubstitutionTest` (contre-épreuve rouge) |
  > | TOUTES les cibles d'anonymizer_01 refusées (07/10) | deux faux positifs du juge des imports, présents sur la copie INTACTE : nom posé dans un `try:` de tête (`MODELS_ROOT`), import d'un sous-module (`from wama.<jumelle> import tasks`) | le juge lit les blocs de tête et reconnaît les sous-modules ; **invariant `JudgesAreSilentOnSoundPackagesTest`** : le juge se tait sur les 10 apps réelles — un paquet sain ne se dénonce pas |
  > | Toute substitution revertée après un RENOMMAGE de route à la source (converter_01 24/09, `update_job` → `update_settings`) | `urls` généré importe une vue que les vues de la jumelle n'ont pas, `views` généré retire le nom que ses urls importent, les templates générés citent l'ancien nom ; et le revert ramène au TÉMOIN d'ORIGINE, pas à l'état généré précédent | `app_sandbox substitute <jumelle> urls+views+templates` : plusieurs cibles, UNE substitution (générées, mesurées, revertées ensemble) ; `CoupleViewsTemplatesTest` (+2) |
  > | Vues générées important `wama.transcriber_01.tasks`, module absent (20/10) — et l'imager, « aucune tâche lifecycle déclarée » | `app_tasks` ne voyait `run_item_task` que dans le corps même de la tâche : le transcriber et l'imager y passent par une fonction du module (`_run_transcription`, `_run_generation`) — rien n'était généré | le signal de la brique se propage aux fonctions du module appelées par NOM NU (un `backend.transcribe(...)` homonyme ne compte pas) — `LifecycleThroughAModuleFunctionTest` |
  > | Vues générées important `download_voice_refs_task`, absente du `tasks.py` généré (synthesizer_01 20/10) | `views_gen` dispatchait la PREMIÈRE tâche déclarée | il dispatche la tâche lifecycle, la seule que `tasks_gen` émet — `ViewsDispatchAGeneratedTaskTest` (10 apps : la tâche importée est définie par le `tasks.py` généré) |
  > | Route `download_all_media` sans vue, URL de la jumelle tombée à l'import (anonymizer_01 20/10) | l'alias de `ROUTE_ALIASES` renommait `def <canon>(` ; le corps était devenu une vue de fabrique AFFECTÉE (`download_all = _pv[…]`) | les deux formes se renomment, un alias non renommable reste un bouchon visible — `RoutesHaveTheirViewsTest` (10 apps) |
  > | `function_specs` « rien à générer » pour le reader et l'enhancer ; celui du describer déclarant des lectures de résultat qu'il n'émet pas (20/10) | le gabarit exigeait UNE tâche lifecycle au lieu de lire celle que les process DÉCLARENT (`impl` des manifestes `function`) ; le `result` logé dans `function_specs` n'avait pas de trou | `_pipeline_task` lit l'`impl` (refus nommé s'ils divergent ou si la tâche n'est pas lifecycle) ; `declared_glue_holes(modules={'function_specs'})`, la mécanique de `tasks_gen` — `FunctionSpecsReadTheDeclaredTaskTest` |
  > | Vues et tâches revenues malgré l'union (describer_01 20/10) | le `models.py` COPIÉ déclare `WAMA_INGEST['derive']` dans le `workers.py` que le `tasks` généré retire, et le `models` généré seul perd des membres que les cards copiées lisent : le nœud passe par `models` | quatrième tentative de la chaîne : l'union des groupes de code bloqués s'élargit à `models` quand il est revenu aussi (son revert défait ses migrations) — `SubstitutionChainTest` (+2) |
  > | Card générée lisant `elem.input_filename` sur un modèle généré qui ne l'a pas (describer_01 20/10) | deux @property du modèle réel (`input_filename`, `output_filename` d'un résultat texte) | `_decorer` les pose comme `gear_data` : le nom d'entrée par la règle COMMUNE du nom lisible d'un élément (`batch_views.element_label`, le fichier en repli — revérification du même jour : la 1ʳᵉ version ignorait la colonne `filename` du describer), une sortie sans nom pour un résultat texte — `TheGeneratedCardReadsWhatTheViewsSetTest` (10 apps) |
  > | `models` généré en `check` KO (anonymizer_01 20/10) : import circulaire | un `default` CALLABLE du module même, sérialisé `wama.<app>.models.<fn>` : le modèle généré s'importait lui-même, et la fonction que les migrations désignent n'existait nulle part | réémis sous son nom ; sa fonction rend la valeur que la source rend (littéral, règle de `params_gen._literal`), sinon un trou de glu — `GeneratedModelsNeverImportThemselvesTest` (10 apps). Et la chaîne rejoue `models` après une union qui a tenu (il n'était bloqué que par le `params` copié) |
  >
  > **Ordre de substitution recommandé** (recalé le 2026-10-07) : `params` → `apps` →
  > `urls+views+templates` → `tasks` → `models`. Les vues en COUPLE avec leurs gabarits, et avec
  > `urls` quand la SOURCE a renommé une route ; une app dont `views_gen` refuse — file à
  > modèle de LIAISON — garde SES templates copiés, c'est cohérent et déclaré. `models` passe
  > EN DERNIER : les vues et les tâches COPIÉES lisent la glu du modèle réel (`job.options`,
  > `item.filename`…), que le juge des membres perdus refuse tant qu'un lecteur reste copié —
  > mesuré sur `reader_01` : `models` refusé pour six `.filename` du `tasks.py` copié, que le
  > `tasks` généré, accepté juste après, ne lisait plus. L'ancien ordre (`models` avant
  > `views`) datait d'avant ce juge, et le défaut qu'il laissait passer était celui-là.
  > ⚠ **Recalé le 2026-10-18 sur une jumelle FRAÎCHE** (`converter_01` recréée : `remove` +
  > `create` + la chaîne) : `params` et `function_specs` en tête sont **revertés** — ce sont les
  > vues et les tâches COPIÉES qui importent des symboles propres à la source (`GROUPS_JSON`,
  > `_ENGINE_BY_TYPE`, `enhances`), que les gabarits n'émettent pas. Rejoués APRÈS
  > `urls+views+templates` et `tasks`, les deux **tiennent**. Ordre mesuré : `apps` →
  > `urls+views+templates` → `tasks` → `params` → `function_specs` → `models`. *L'argument
  > « params AVANT views » visait un params COPIÉ périmé ; sur une jumelle fraîche, c'est l'inverse
  > qui bloque — le même juge des imports, dans l'autre sens.*
  > ⚠ **Recalé le 2026-10-20 sur la flotte** (reader, anonymizer, synthesizer, recréées) :
  > **`tasks` et `function_specs` ne tiennent qu'ENSEMBLE** — le `function_specs` COPIÉ importe une
  > fonction privée des tâches copiées (`_extract_natural_text`, reader) ou nomme `workers:…`
  > (synthesizer), et le `function_specs` GÉNÉRÉ nomme `tasks:<eta>` que seul le `tasks` généré
  > porte (son trou de glu) : chacun seul est refusé, dans un sens ou dans l'autre. Ils se
  > substituent en COUPLE, `tasks+function_specs`, comme `urls+views+templates`. Et des fichiers
  > copiés qui se citent en BOUCLE (anonymizer : les tâches copiées importent les vues, les vues
  > copiées les tâches) ne se débloquent que par la substitution d'un voisin. D'où, dans
  > l'outil : **la chaîne en UNE commande** — `app_sandbox substitute <jumelle>
  > apps,urls+views+templates,tasks+function_specs,params,surfaces,models` — dont chaque groupe
  > (séparé par une virgule) est une substitution, et **une seconde passe** qui rejoue une fois un
  > groupe revenu au témoin si un groupe placé APRÈS lui a tenu (`Command._substitute_chain`).
  > Mesurés sur la flotte relancée, deux compléments le même jour : une cible qui n'a RIEN à
  > générer sort de son groupe et le reste se joue (`function_specs` d'une app sans pipeline
  > privait `tasks` de l'enhancer et du reader de toute tentative) ; et une **troisième
  > tentative** substitue ENSEMBLE les groupes de code encore revenus (`models` excepté) — la
  > boucle tâches ↔ vues de l'anonymizer, qu'aucune seconde passe ne débloque.
  > **Le coût de la chaîne, mesuré le même jour** (Fabien : *« je ne comprends pas que la
  > génération d'app soit si longue »*) : 39 min par jumelle, et presque rien dans la génération —
  > un démarrage de Django coûtait 58-63 s sous WSL et la chaîne en lançait une trentaine (trois
  > juges par substitution, une commande par cible, l'extraction du manifeste à froid à chaque
  > commande, 87 s). Portés : le démarrage (11 s ; `tests_boot_cost`), UN sous-processus de juge
  > par substitution (`_judge` : `check`, page, file habitée ; `check` à part pour `models`, qui
  > le veut avant `makemigrations`), aucun juge démarré quand un juge statique a déjà décidé, et
  > la chaîne en un processus. ⚠ Un juge charge forcément toute la configuration d'URL (le
  > `check` la vérifie, un smoke rend une page) : ≈ 47 s, dont 20 s de torch/ultralytics/cv2 que des
  > vues tirent par leurs tâches (`anonymizer/views.py` → `tasks.py` → `backends/anonymize.py`).
  > **Deux gestes ajoutés le 2026-10-12** (Fabien : « régénère writer_01 et les static des
  > jumelles »). ① **`substitute <jumelle> static`** — aucune cible ne couvrait `static/` (pas de
  > gabarit JS) : le JS d'une jumelle restait la copie de sa création (`reader_01` interceptait
  > encore le double-clic que le reader avait rendu à la visionneuse commune). Le `static/` SUIT
  > désormais sa source : recopié par le geste de la création (`_copy_package(only='static')`,
  > même renommage), copies orphelines retirées, servi par `collectstatic`. Une jumelle née d'un
  > manifeste n'a pas de source à suivre. ② **`substitute` d'une app NÉE D'UN MANIFESTE** — son
  > manifeste est le fichier d'origine plus l'introspection de ses modèles (le second temps de
  > `create --from-manifest`, `_born_manifest`) ; ses vues générées à la naissance tiennent le
  > couple views↔templates. Avant, seule la paire `remove` + `create` la régénérait — données de la
  > jumelle perdues. Vécu : `writer_01` portait la card au `{# #}` multi-ligne corrigé le jour même
  > dans `templates_gen`. Gardes : `tests_sandbox_coherence` (`TwinStaticFollowsItsSourceTest`,
  > `BornAppSubstitutionTest`).
  > **Gate d'acceptation** : la batterie UI auto-dérivée `run_nightly_tests --id <label>.`
  > (11 scénarios) — `converter_01` 11/11, `describer_01` 11/11. Un scénario qui SKIPPE n'est
  > pas un scénario qui passe : lire le motif, il nomme la cause côté app.
  >
  > **Les tests propres de l'ORIGINAL mesurent la CONVERGENCE (décision de Fabien, 2026-10-07).**
  > Copiés dans la jumelle, ils sont le seul oracle du comportement SPÉCIFIQUE de l'app (sa
  > glu) — les retirer aurait masqué une vraie perte (le `tasks` généré du converter tient pour
  > la conversion simple, mais perd la conversion en place, le post-traitement IA, l'aperçu
  > pendant et la clé d'ETA). Ils ont donc un rôle, et un seul :
  > - ils **ne jugent pas une substitution** : ils visent la glu par ses noms PRIVÉS
  >   (`_convert`, `workers`), qu'une régénération n'a pas à reproduire — mesuré sur la flotte du
  >   07/10, ils bloquaient la majorité des substitutions sur un NOM, pas sur un comportement ;
  > - la **suite complète les écarte** (`runners.prune_copied_twin_tests`, 455 tests le 07/10) :
  >   une jumelle en convergence y serait une DISTANCE comptée comme une régression ; les
  >   contrats génériques, qui bouclent sur les jumelles, restent ;
  > - **`app_sandbox converge <jumelle>`** les lance CONTRE la jumelle et relève les fichiers
  >   encore copiés. *Convergée* = tout fichier substituable généré ET tests de l'original verts.
  >
  > Une app **NOUVELLE** (créée par WAMA ou par l'assistant) n'a pas d'original : elle est jugée
  > par les contrats génériques, la batterie nocturne et les juges de substitution, et son
  > spécifique par des **tests d'usage écrits à sa génération** (avec la glu que le rôle
  > `codegen` écrit et qu'un humain valide), par ses ENTRÉES PUBLIQUES (routes, tâche, outils de
  > l'assistant) — jamais en projetant les tests d'une app existante. ⏳ Réécrire en tests
  > d'usage les tests d'originaux qui visent des noms privés améliorerait les deux cas
  > (chantier app par app, non lancé).
  >
  > **Avenir de la jumelle (Fabien, 2026-10-07).** La convergence des apps HISTORIQUES est un
  > palier : une fois portées et régénérées, leurs jumelles n'auront plus d'usage. Le MÉCANISME
  > reste — une personne qui veut sa propre version d'une app existante, ou essayer une page
  > d'édition dans une app, a besoin de la même chose : une copie isolée, jugée, retirable, et
  > mesurée contre l'original par `converge`.
  > **Tests de ces gardes** : `wama/common/tests/tests_sandbox_coherence.py` (14 à l'écriture ; 71 tests,
  > 22 classes au 2026-10-31) +
  > `wama/filemanager/tests.py` (invariant importeurs).

  **✅ S1 LIVRÉE (2026-08-18)** — jumelle TÉMOIN opérationnelle : `manage.py app_sandbox
  create converter` → `converter_01` qui REND (page 200, reverse OK, tables `converter_01_*`
  migrées, badge catalogue, grille inchangée à 10 apps). Mécanisme : `common/sandbox.py`
  (registre `wama/sandbox_apps.json` GITIGNORÉ + injections boot settings/urls/permissions/
  app_registry, garde anti-registre-orphelin) + commande `app_sandbox` (create/drop/list,
  renommages mécaniques 4 familles + dossiers templates/static, migrations FRAÎCHES en
  sous-process). **3 pièges MESURÉS au pilote** : ① `related_name` des relations vers des
  modèles EXTERNES (User) = collision E304/E305 → suffixés par `_patch_related_names`
  (les relations INTERNES gardent leur nom — `batch.items` consommé par le code) ;
  ② œuf-poule du drop : une jumelle cassée bloque le boot du sous-process → `migrate zero
  --skip-checks` obligatoire ; ③ l'anonyme PASSE le gating (convention plateforme « tier
  anonyme », identique aux autres apps) — le dev-only ne vaut que pour les comptes
  authentifiés. **S2 EN COURS (2026-08-18)** : outil `app_sandbox substitute <label> <cible>`
  LIVRÉ — génère depuis le manifeste LIVE de la SOURCE (jamais modifiée), suffixe, écrit dans
  la jumelle, témoin préservé en `.temoin`, re-mesure (check + makemigrations + smoke),
  ÉCHEC → auto-revert COMPLET (migrations divergentes désappliquées/retirées — défaut du
  1er run corrigé). **Premiers verdicts converter_01** : `apps` ✅ tient (29 lignes d'écart) ·
  `urls` ✅ tient (82) · `models` ❌ TROU — schéma DIVERGENT, 155 lignes (le gabarit A5 ne
  dérive que la facette params ; le schéma réel porte ConversionProfile entier + champs
  batch/options) · `tasks` ❌ TROU — smoke KO, 226 lignes (la glu réelle dépasse le gabarit).
  **RE-VERDICTS (même journée)** — analyse des 2 « trous » : `tasks` était un FAUX négatif
  (collatéral de l'incohérence DB du revert models, réparée) — le gabarit A2b préserve le NOM
  de tâche que les vues importent et délègue au squelette commun : **✅ tient** (le corps =
  trou DÉCLARÉ marche B). `models` était le seul vrai trou → **comblé par la facette `data`**
  (marche S2) : spine de données INTROSPECTÉ — tous les modèles Django de l'app, champs
  sérialisés par `MigrationWriter.serialize` (LE sérialiseur des migrations : upload_to
  déconstructibles, choices, defaults callables — fidélité de schéma PAR CONSTRUCTION),
  manager par défaut capturé (ScopedManager — les vues appellent visible_to()), meta
  ordering/unique_together ; `models_gen` rend depuis `data` quand elle est là (repli
  squelette A5 pour la création DE ZÉRO). **Verdict mesurable atteint : makemigrations « No
  changes » sur la jumelle.** État pilote : **4/4 substitutions TIENNENT** (apps 29 l. d'écart
  · urls 82 · tasks 226 · models 145 — ces diffs = la GLU documentée : properties,
  WAMA_INGEST, corps des tâches), jumelle en service avec les 4 fichiers GÉNÉRÉS.
  2 pièges d'OUTIL mesurés/corrigés en route : sur-suffixage des related_name INTERNES sur
  code généré (kwargs alphabétiques : le `to=` vient APRÈS related_name → lire l'appel
  COMPLET à parenthèses équilibrées), et la famille de renommage `'src.` (réfs par app_label
  des FK sérialisées).
  **S2 — JALON (18/08, RECALÉ à l'audit du 31/08) : 7/7 substitutions TIENNENT** — apps,
  urls, models, params, tasks, views, templates, toutes `verdict: ok` au registre
  `wama/sandbox_apps.json` (⚠ c'est LUI le juge, pas ce paragraphe : les diffs copie↔généré
  y sont datés — ne plus recopier leurs tailles ici, elles bougent à chaque re-substitution
  et « 6/6 / views 1341 l. / templates 404 l. » écrits à cette place étaient tous trois
  devenus faux). ⑤ `views_gen` ÉCRIT (la pièce annoncée au cadrage
  A0) : UNE définition par callable du urls généré — idiomes conventionnels paramétrés par
  le manifeste (item + batch/FK DÉRIVÉS de la facette data, tâche processing.tasks,
  fabrique `make_queue_manipulation_views_direct`, briques begin_processing/stop_instance/
  duplicate_instance/apply_queue_sort_filter/console). Les STUBS 501 « TROU DE GLU » ont
  fondu depuis le 22/08 : `card_html`, `batch_preview`/`batch_create`, `consolidate` sont
  CONVENTIONNELS (trou #22 clos) — **seules les `extra_routes` hors-convention restent
  bouchées**, la page boote et le manque reste VISIBLE. ~~v1 = forme FK-DIRECTE (converter) ;
  la forme à modèle de liaison est un trou déclaré.~~ ✅ **Les DEUX formes sont rendues depuis
  le 2026-09-22** : la liaison est LUE au manifeste (`processing.model_spec.batch` —
  `link_name`, `link_item_field`, `link_batch_field`, `link_batch_related`, déclarée depuis
  l'extract, jamais devinée sur un nom de classe) et les vues générées appellent les briques
  des apps réelles (`make_queue_manipulation_views`, `build_batches_list`, `auto_wrap_orphans`,
  `wrap_in_batch`, et — les deux formes — `batch_elements` pour LIRE un lot dans l'ordre des
  lignes, `attach_to_batch` pour y RATTACHER). Le fichier généré ne porte de sa forme que les
  kwargs déclarés, dans un seul wrapper `_link_to_batch` ; un seul corps par vue de lot.
  ⚠ Remarque de Fabien le jour même, à retenir : ma première version émettait un helper généré
  `_batch_elements` à côté de la brique `elements_du_lot` (08/09, nommée en français) — un
  chemin PARALLÈLE. Retiré : la brique est renommée `batch_elements`, garantit l'ordre des
  lignes et charge l'élément en une requête ; `attach_to_batch` (nouvelle, extraite de
  `wrap_in_batch`) sert AUSSI les deux fabriques de manipulation de file, qui recopiaient
  trois fois le même `objects.create`. Le rendu de la forme directe n'en est changé que de
  quelques lignes (diff contre l'ancien générateur). Les 10 apps
  rendent un `views.py` qui compile (`tests_codegen_lot.LinkFormViewsTest`). Deux défauts
  ANTÉRIEURS du générateur, révélés en le faisant tourner sur le parc : une vue de CLASSE en
  extra (`views.ProcessView.as_view()`, anonymizer) produisait `def as_view()` — bouchon de
  classe désormais ; et `_decorer` posait `gear_data` sur un modèle COPIÉ dont c'est une
  @property sans setter (describer_01 : page vide 200, page habitée 500) — `_set_unless_property`
  laisse parler la glu du modèle réel tant que `models` n'est pas substitué.
  ⑥ `templates_gen` v1 ÉCRIT (multi-fichiers — `substitute` étendu, revert multi-fichiers) :
  index CONVENTIONNEL depuis les briques communes (_global_progress, _new_item_card avec
  `file_accept` RÉTRÉCI aux catégories du port travail, _queue_toolbar, boucle _batch_card)
  + card v3 COMPLÈTE émise du manifeste (5 sections wcv3, chips, cycle, ⬇ commun,
  preview unifiée, `data-param-*` pour TOUS les champs du schéma) — « card générique
  minimale, l'écart visuel est la mesure » a vécu : l'instrument a servi, l'écart est fermé.
  Restent COPIÉS (glu/marche B) : base.html, JS d'app,
  backends/, utils/. ~~params.py (write-back existant, cible à câbler)~~ → **câblée le
  2026-08-31** : cible `params` de `_SUBSTITUTABLE` (`codegen/params_gen.py`, constructeur
  partagé avec write_back). Motif : la jumelle tournait sur une COPIE d'avant le 18/08 —
  sans le contexte `'panel'`, le rendu du volet filtrait TOUT (0 champ, en silence) alors
  que le manifeste était à jour. *Un fichier que les vues générées consomment se substitue
  comme elles, sinon la jumelle mesure un schéma périmé.* La lecture VISUELLE côte à côte
  prévue ici A EU LIEU (Fabien, 29→31/08) : elle a produit S2bis, la card v3, l'inspecteur,
  la génération des RÉGLAGES (bloc ci-dessous) — batterie jumelle **11/11 sans skip**.
  **ARBITRAGE GLU (question Fabien 18/08 : template générique complétable vs glu par app
  sur règles ?) — HYBRIDE, frontière MESURÉE :** ① PAS de template d'app copié-complété
  (un template copié dérive et devient une 2ᵉ source de vérité, irré-générable sans
  écraser les éditions) → le conventionnel est RENDU par les gabarits depuis le manifeste
  (re-rendable, comparable, diffable — c'est ce que S2 a prouvé). ② La glu restante est
  remplie PAR APP par le rôle LLM `codegen` CONTRAINT (marche B telle qu'actée : règles
  strictes façon librarian, contrat BaseModelBackend, manifeste composé requires
  app→model→library, few-shot = le corpus des 10 apps existantes — qui JOUE le rôle de
  « bibliothèque de templates » sans en être un — interdits explicites, jugé par le
  harnais, jamais auto-appliqué), en ne visant QUE les emplacements marqués `TROU DE GLU`
  (stubs 501, commentaires [manifest-gen]). ③ La frontière BOUGE par la mesure : une glu
  qui réapparaît semblable dans 2+ apps au diff du détecteur = candidate /brique ou
  gabarit (promotion vers le commun) — le bac à sable NOURRIT le commun, le template
  figé n'existe jamais.
  La cible « Translator DE ZÉRO » (ci-dessus) devient le cas « create sans generated_from » du
  même outil : le bac à sable est l'étape commune aux deux chemins (régénérer ≈ créer).

  **S2bis (2026-08-29) — trois manques de GABARIT, révélés par la lecture visuelle prévue au
  jalon ci-dessus.** Constat Fabien : « les cards du bac à sable ne sont pas cliquables,
  n'affichent rien, pas d'action — alors que le converter d'origine fonctionne ». Aucun des
  trois n'était un trou de glu, et c'est LA leçon : *une facette DÉCLARÉE au manifeste et non
  projetée est un manque de gabarit ; la marquer « TROU DE GLU » la rend invisible en la
  déclarant normale.* Même famille que `accepts_url` (19/08), déjà traitée au cas par cas.
  1. **Facette `inspector` non lue** (`detail_registered`, `preview_registered`, `detail_spec`)
     → `templates_gen` rend `WamaInspector.initFromSchema` + `WamaCycleButton.wire/autoSync`.
     La brique de cycle n'était PAS en cause : elle DÉLÈGUE l'appel HTTP à l'app par
     construction (chaque app a ses routes) — ce qui manquait était l'appelant.
  2. **Noms de routes SUPPOSÉS au lieu d'être lus** — 8 apps nomment l'arrêt `stop`, le
     converter `cancel` (mesuré sur les 9 manifestes) : `views_gen` ne connaissait que `stop`,
     donc la seule app qu'il sait générer entièrement recevait un 501 sur son ⏹. Idem pour
     l'édition d'item (`update` → `views.update_job`), déjà écrite un cran plus bas en
     `batch_update` sur les MÊMES `params_fields`. Table `urls_gen.ROUTE_ALIASES` +
     `resolve_route()` : le vocabulaire de routes a UN propriétaire, les deux gabarits le
     lisent. Le corps rendu reste la CONVENTION mesurée (`stop_instance` → FAILURE, idiome de
     describer/avatarizer/composer) ; anonymizer et converter remettent en PENDING —
     réconcilier ces politiques est un chantier de PORTAGE, pas l'affaire du gabarit.
  3. **Chemins écrits à la main en JS** (`"/converter/" + id + "/start/"`) : la substitution du
     bac à sable renomme les littéraux `{% url %}` mais PAS une chaîne construite — la jumelle
     POSTait donc sur l'app SOURCE. *Une jumelle qui agit sur son original ne mesure plus rien.*
     Corrigé en `{% url 'app:route' 0 %}` + `urlFor`. (Le 3ᵉ défaut de la même passe était une
     ARITÉ devinée : `csrfFetch(url, csrfToken, opts)` appelé à deux arguments → GET → 405.)
  4. **Vocabulaire d'ENTRÉE non lu** (même jour, 4ᵉ occurrence du motif — et la seule où j'ai
     annoncé un TROU au lieu d'un manque). `views_gen` laissait `media_type` vide à la création
     et portait un commentaire de 24 lignes affirmant qu'aucune déclaration ne dit les types
     d'entrée d'une app, ni aucun détecteur commun la nature d'un fichier. **Les deux existaient.**
     Mesuré : le vocabulaire est déclaré **DEUX fois et les deux sont d'accord sur 10/10 apps** —
     `APP_CATALOG['<app>']['input_types']` (→ `body.ports.inputs[].types`, `PORTS_FIELDS`) et
     `APP_MODES[app].domains[].accepts` (l'axe UX) ; le détecteur est `category_of_path`
     (`common/app_registry.py`), déjà utilisé par `media_probe` ; et `templates_gen.py:46`
     dérivait DÉJÀ le `accept=` de la dropzone d'`identity.input_extensions`. Corrigé : la vue
     générée projette le vocabulaire (`_TYPES_ENTREE`) et dérive la nature via `category_of_path`
     **CONTRAINTE à ce vocabulaire**, dans **LES DEUX** chemins de création (`upload` et
     `batch_create` — n'en doter qu'un est ce qui a produit les trois défauts ci-dessus) ; une
     extension hors vocabulaire laisse le champ VIDE et le DIT (`warning`), au lieu d'écrire une
     valeur plausible. 4 tests dans `common/tests/tests_codegen_lot.py` (dont un qui mute le manifeste
     pour distinguer « dérivé » de « écrit en dur avec la bonne valeur ce jour-là »).
     *Un trou de formalisme s'annonce APRÈS avoir cherché la déclaration, jamais avant : poser un
     formalisme neuf par-dessus une déclaration existante en crée une seconde, qui divergera.*
     Cause racine traitée : la taxonomie n'était **sur aucune carte** → `Mecanisme('media_taxonomy')`
     (`WAMA_MECANISMES.md`).
  5. **L'« écart de DONNÉES sur 7/11 apps » annoncé le matin ÉTAIT MON CADRAGE, pas une donnée
     fausse** (mesure du soir, même jour — cette ligne REMPLACE la précédente, qui restait à lire
     comme un arbitrage dû). Il n'y a pas d'écart : **je comparais deux AXES différents comme s'ils
     n'en faisaient qu'un.** Les entrées d'une app se déclarent sur **trois** axes —
     **NATURE** (`input_types` / `input_extensions`, tous deux PLATS), **RÔLE**
     (`app_modes.INPUT_TYPES` → `studio_node_ports` → `body.ports.inputs[].group` :
     travail / référence / prompt) et **UX** (`APP_MODES[app].domains[].accepts` + slots
     `inputs[]` des modes). Chacune des deux « familles intelligibles » se résorbe par un axe :
     - `.pdf/.docx` chez composer/imager/synthesizer ne sont pas des entrées de travail :
       `TEXT_EXTENSIONS` (`common/app_registry.py:41`) **EST** la liste des formats de FICHIER
       BATCH (identique à `batch_parsers.py`, commentaire à l'appui) — rôle `prompt_file`. Le
       défaut est la **platitude** d'`input_extensions`, jamais sa valeur.
     - `.md/.txt/.csv` → `text` vs `document` : c'est l'**HOMONYME `text`** (sens « texte brut,
       le prompt » dans `input_types`/`accepts`/`INPUT_TYPES['prompt'].kind` ; sens « FICHIER
       texte » dans `category_of_path`). **Le code le savait déjà** : `studio_node_ports`
       (`app_registry.py:153` au 30/08 ; `:233` au 2026-10-31, le filtre est devenu `c != 'prompt'`
       `:251`) doit écrire `c != 'text'` pour le sortir du port travail, et donne
       au port prompt le jeton `'prompt'` — **hors `MEDIA_CATEGORIES` (`:67`, `:78` au 2026-10-31)**. Il a fallu
       inventer un mot pour ce que `text` ne pouvait plus dire.
     *Deux déclarations qui « divergent » sur des axes différents ne divergent pas : elles ne
     répondent pas à la même question. Avant d'appeler un écart une faute, vérifier que les deux
     mesures interrogent la MÊME chose.*
  6. **Défaut de la même passe, introduit et corrigé par moi** (`65a24354`) : `_TYPES_ENTREE`
     unissait TOUS les `ports.inputs[].types` sans regarder le `group` — le port de PROMPT entrait
     donc dans un vocabulaire de FICHIERS. Inoffensif sur le converter (aucun port prompt),
     **faux dès la 2ᵉ app portée** : imager `('image','prompt')→('image',)`, composer
     `('prompt',)→()`, synthesizer `('audio','prompt')→('audio',)`, avatarizer
     `('audio','image','prompt')→('audio','image')`. Correction : on saute `group == 'prompt'` et
     on ne retient qu'un jeton de `MEDIA_CATEGORIES` (repli `accepts` : même filtre + exclusion
     explicite de `text`). 2 tests (12→14 dans `common/tests/tests_codegen_lot.py`), **vérifiés
     DISCRIMINANTS** en rejouant l'ancienne logique sur les mêmes manifestes mutés.
     ⏳ **Ce qui reste réellement ouvert** — reformulé le 2026-08-30 après une objection de Fabien
     (« je ne comprends pas ta formulation ») et **RECADRÉ par la mesure**, car la version
     précédente se lisait comme un défaut de la card d'entrée. Elle n'en est pas un.

     🟢 **Point de départ à ne pas perdre de vue : la card d'entrée commune est FONCTIONNELLE
     dans les 10 apps, et elle SAIT typer par slot.** `common/_new_item_card.html` porte un
     `file_accept` pour le slot de travail (`:94`) ET un `reference_accept` pour le slot de
     référence (`:170`, sous `{% if show_reference %}` `:158` — composer `audio/*` pour la
     mélodie, imager `image/*` pour l'image de référence), plus les modalités URL / médiathèque
     / lot / live. **Rien de ce qui suit ne demande de la toucher** — la brique a la case ; ce
     sont la DÉCLARATION et le GÉNÉRATEUR qui ne la remplissent pas (seuls **2 gabarits sur 10**
     passent `show_reference`, en littéral).

     - **(a) ⚠ RECTIFIÉ le 2026-08-30, question de Fabien** — *« pourquoi et comment le converter
       bac à sable a bien généré sa card d'entrée, qui est fonctionnelle pour l'import depuis
       l'explorateur Windows, si ses entrées ne sont pas déclarées ? Il y a quelque chose qui
       cloche. »* Il y avait bien quelque chose qui clochait : **ma phrase.** J'avais écrit
       « aucune déclaration ne le porte » — c'est FAUX, et la jumelle générée en est la preuve
       vivante. La chaîne est complète et entièrement déclarative :
       `APP_CATALOG['converter'].input_extensions` (`app_registry.py:1474`) → projeté au manifeste
       (`manifests/builtin/app.py:258`, champ retenu par `IDENTITY_FIELDS` `:929`) →
       **LU par le générateur** (`codegen/templates_gen.py:46`,
       `accept = ','.join(ident['input_extensions'])`) → injecté en `file_accept`
       (`templates_gen.py:300`) → **68 extensions dans le sélecteur de
       `converter_01/index.html:31`**. L'import explorateur marche **PARCE QUE** c'est déclaré.
       ⚠⚠ **Et la mesure RETOURNE le constat que le paragraphe voulait faire.** En comparant la
       jumelle à sa source, c'est le littéral ÉCRIT À LA MAIN qui est en défaut :
       `converter/templates/converter/index.html:447` s'arrête à `.tex,.latex` — il **manque 14
       extensions** que l'app déclare et que le serveur convertit réellement (les 10 archives
       `.zip .tar .gz .tgz .bz2 .tbz2 .xz .txz .7z .rar`, plus `.fb2 .mobi .azw3 .azw` — recompte
       mécanique du 30/08 : **15**, `.qt` avait échappé au relevé manuel), alors
       que `input_types` déclare `'archive'` et que `converter/utils/format_router.py:44-49` en
       tient la table d'entrée. **Le sélecteur du converter RÉEL grise des fichiers que l'app
       sait traiter ; celui de la jumelle générée, non.** Un littéral dérive de sa déclaration,
       une génération ne le peut pas. *La déclaration n'était pas le maillon manquant : elle est
       le maillon le plus fiable des deux.*
       ✅ **CORRIGÉ le 2026-08-30 (①bis, même journée)** — par la déclaration, pas par le
       littéral : le gabarit passe `file_accept=current_app_spec.input_extensions|join:','`
       (`current_app_spec` était DÉJÀ posé sur toutes les pages par le context processor
       accounts — la route existait, rien à écrire côté vue) ; rendu vérifié : l'accept servi
       == les 60 extensions déclarées, à l'ensemble près. ⚠ **La mesure mécanique rectifie le
       compte relevé à la main : 15 extensions manquaient, pas 14** — `.qt` (extension vidéo
       DÉCLARÉE) manquait aussi au littéral et avait échappé au relevé. *Même un constat de
       dérive se recompte à l'instrument.* Et le geste demandé (« un contrôle mécanique, pas
       10 patchs ») est en place : `common/tests/tests_catalogues.py::CardEntreeConformiteTest`
       confronte les `file_accept` des 12 cards au catalogue **dans les deux sens** (la card
       n'OFFRE rien d'indéclaré ; ne GRISE rien de déclaré), avec 2 écarts ASSUMÉS à faire
       décroître — avatarizer (slot voix = politique `VOICE_SAMPLE_EXTENSIONS`, avatar via
       galerie) et imager (`.md/.pdf/.docx` grisés, ci-dessous). Discriminance prouvée en
       rejouant le contrôle sur le littéral d'hier (15 manques rendus). Le JS du converter
       n'avait PAS de jumeau : `EXT_TO_TYPE` dérive déjà de `supportedFormats` serveur.
       Ce qui reste vrai, et qui est le SEUL manque : **trois** sources décrivent ce qu'une app
       accepte, et **aucune ne type PAR SLOT hors d'un mode** —
       1. `APP_CATALOG[app].input_extensions` — une liste **PLATE** par app, toutes entrées
          confondues (`app_registry.py:1635` : imager = `TEXT_EXTENSIONS + IMAGE_EXTENSIONS`) —
          **déclarative, lue par le générateur, et la seule qui alimente une card générée** ;
       2. `APP_MODES[app].modes[].inputs[]` + `INPUT_TYPES[slot]['accept']` — le **SEUL** endroit
          qui type par slot (`work_image → 'image'`, `reference_voice → 'audio'`,
          `app_modes.py:62-74`). Il n'est déclarable que **sur un mode**, or **6 apps sur 10 ont
          `modes: []`** (imager, avatarizer, converter, composer, reader, describer) — et le
          fichier assume ce choix (`:91-93` : les modes d'imager ont été retirés « au profit d'UNE
          card d'entrée par domaine »). Son accesseur `resolve_inputs()` n'a **aucun consommateur**
          dans tout le dépôt ;
       3. les valeurs littérales du gabarit d'app — **la seule qui type par slot aujourd'hui**
          (`reference_accept` / `show_reference` : **2 apps sur 10**, composer et imager), et
          celle qui dérive, cf. les 15 extensions perdues du converter ci-dessus (corrigé ①bis).
       ⇒ Le manque n'est pas « la card ne déclare pas ses entrées » — elle les déclare, et ça
       marche jusque dans une app générée. C'est **« la déclaration n'a pas de case pour le SLOT,
       que la card sait pourtant déjà rendre »** : `inputs` est la seule clé du schéma
       d'`APP_MODES` à ne pas être portée par le DOMAINE, alors que tout le reste l'est
       (`accepts`, `variant`, `route_prefix`, et le routage `domain_for_category`).
     - **(b) Conséquence directe sur le portage — c'est là qu'est le vrai défaut.** Le générateur
       lit la source PLATE, et **rien d'autre** : `templates_gen.py:46` fabrique
       `accept = ','.join(input_extensions)` et `:300` l'injecte en **un seul `file_accept`**, sans
       jamais émettre `show_reference` ni `reference_accept`. Une app générée naît donc avec **un
       slot unique**, typé par l'union de toutes les extensions de l'app. ⚠ Ce n'est PAS « en
       dessous des apps écrites à la main » — sur le converter la jumelle est au contraire plus
       fidèle (a) ; c'est en dessous **sur le nombre de slots**, et sur ce seul point. Sur le
       converter c'est indolore (une seule entrée) ; dès la 2ᵉ app portée, le sélecteur de fichier
       du slot « image de travail » proposerait `.docx` et le slot de référence n'existerait pas.
       ⚠ **Mesure du 2026-08-30 (relevé des 12 cards, contrôle ①bis) — la déclaration PLATE est
       INCOHÉRENTE sur les slots de référence, et les deux apps qui en ont tranchent en sens
       inverse** : l'avatarizer INCLUT son image de référence dans `input_extensions`
       (`AUDIO + IMAGE`), le composer EXCLUT son audio de mélodie (`TEXT_EXTENSIONS` seul, alors
       que sa card offre `reference_accept='audio/*'`). Conséquence concrète côté composer : le
       menu « Envoyer vers… » du filemanager (bâti sur `input_extensions`) ne proposera jamais le
       composer pour un fichier audio, alors que la card l'accepte. Aucun des deux choix n'est
       « le bon » : c'est la preuve qu'une liste plate ne peut pas dire « travail » vs
       « référence » — exactement ce que la déclaration PAR SLOT résout.
       ⇒ **Ce qu'il faut réparer avant de porter au-delà du converter** : donner au manifeste une
       déclaration d'entrées PAR SLOT (le vocabulaire existe : `INPUT_TYPES`, cf. amendement ③
       du point 7) et faire émettre à `templates_gen` les paramètres que les gabarits manuels
       passent déjà. Ce n'est pas un chantier de card, c'est un chantier de DÉCLARATION.
       ✅ **LIVRÉ le 2026-08-30 — la moitié RÉFÉRENCE, et la frontière de l'autre moitié est
       MESURÉE.** Le geste suit la clé manquante identifiée ci-dessus : `inputs[]` se déclare
       désormais **au niveau DOMAINE** pour les apps sans switch (règle écrite dans l'encadré
       d'`app_modes.py` : un domaine à switch les laisse à ses modes — c'est ce que le switch
       fait varier). 7 domaines déclarés depuis les cards RÉELLES (composer
       `prompt+reference_melody+prompt_file`, imager ×2, avatarizer `prompt+work_audio` — PAS
       `reference_voice` : l'audio y est l'entrée de TRAVAIL, un slot référence aurait créé un
       port audio EN DOUBLE —, converter/reader/describer `work_file`). `studio_node_ports` lit
       les deux niveaux (3 lignes) → le composer gagne ENFIN son port `reference_melody` audio
       (l'incohérence mesurée ci-dessus se résout PAR LA DÉCLARATION : l'intake, le studio et
       l'appariement le voient sans une ligne), et `templates_gen` émet
       `show_reference`/`reference_accept`/`reference_label` DEPUIS LE PORT — le câblage
       d'attache reste un **TROU NOMMÉ** dans le JS généré (marche B), un 2ᵉ port référence non
       rendu est NOMMÉ aussi. 4 tests (`tests_codegen_templates::SlotDeReferenceGenereTest`,
       dont la chaîne complète déclare→dérive→émet sur le composer VIVANT — baseline : 0
       `show_reference` dans le gabarit sur HEAD) ; corpus régénéré (6 manifestes), roundtrip
       10/10 OK, suite 1216 OK.
       ~~🔴 L'autre moitié — typer le slot de TRAVAIL — est BLOQUÉE par l'homonyme `text` ;
       ne pas tenter ce rétrécissement avant l'arbitrage~~ → **ARBITRAGE TRANCHÉ (30/08,
       §S2bis.6bis : `text` retiré des natures) ET MOITIÉ LIVRÉE le jour même** :
       `templates_gen` RÉTRÉCIT `file_accept` aux catégories du port travail (+ formats de
       lot si `has_batch`), contrôle 2 sens `CardEntreeConformiteTest`. ⚠ L'interdit rouge
       qui vivait ici a survécu 24 h à sa levée (recalé à l'audit du 31/08) — *un interdit
       périmé lu au pied de la lettre ferait DÉFAIRE une livraison* ; le lever dans le
       commit qui livre, jamais après.
     - **(c)** → promu en section propre ci-dessous (`§S2bis.6bis`) : c'est un arbitrage, pas un
       reste de passe.
  7. **Compatibilité avec l'« intake universel »** (chantier d'une autre instance,
     `WAMA_LLM §Intake universel`) — **mesurée, pas supposée.** Le plan est bon dans sa structure
     (sas `temp/`, rôle = ROUTAGE et non colonne en base, outil de ciblage read-only, dialogue
     porté par le skill) mais ses étapes ⓪/① composent sur **exactement les deux déclarations
     PLATES** ci-dessus. Mesure (composition proposée vs composition par RÔLE) :
     `notes.txt` / un `.md` de protocole / `liste.csv` → par nature : avatarizer, composer, imager,
     <!-- ⚠ ne PAS réécrire « un `.md` de protocole » en nom de fichier inventé : `check_docs` lit
          tout nom suivi de l'extension Markdown, entre accents graves, comme une RÉFÉRENCE DE
          DOCUMENT et le compte cassé. Mesuré le 30/08 : l'exemple précédent ouvrait une 2ᵉ CIBLE
          DISTINCTE, donc franchissait le seuil du /reprise sans qu'aucune doc n'ait bougé — et ma
          première rédaction de cet avertissement l'a refait, en citant le motif entre accents. -->

     synthesizer = **100 % de faux positifs** (par extension jusqu'à 6 apps) ; **par rôle :
     aucune**. `rapport.pdf`/`memo.docx` → l'extension ajoute composer/imager/synthesizer (leurs
     `input_extensions` SONT `TEXT_EXTENSIONS`) ; par rôle : converter, describer, reader (port
     travail). `prise.wav` → le rôle **GAGNE** une réponse vraie que la nature rate : synthesizer,
     port `reference_voice`, groupe **référence** — le « fichier de référence » de l'énoncé.
     `donnees.trip` → invisible par extension (monde Data). D'où 4 amendements proposés :
     ⓪ ne pas dériver une allowlist de plus — ne rien filtrer DANS `temp/` ; ① `capabilities_for_path`
     compose sur `studio_node_ports` et rend **quel PORT de quelle app**, pas quelle app ;
     ③ réutiliser `INPUT_TYPES` comme LE vocabulaire de rôles (sa projection texte existe déjà :
     `-i/-p/-r/-o` de `BATCH_FORMAT`) au lieu d'un 3ᵉ enum ; ④ exclure les jumelles de bac à sable
     (`converter_01` est dans `APP_CATALOG`) des cibles de capacité.
  8. **La jumelle `converter_01` rendait 500 sur 🗑 — c'était le PARC, pas l'app.** Symptôme :
     « Suppression impossible », modale et inspecteur vides. `django-errors.log` : `TypeError:
     safe_delete_file() missing 1 required positional argument` à `converter_01/views.py, line
     276` — or sur disque `delete` est en **316** et l'appel est correct : le process servait un
     module PÉRIMÉ. `gunicorn_conf.py` n'a **pas** de `preload_app`, `workers=4`,
     `max_requests=1000` + jitter → après une régénération les workers se recyclent **un par un**
     et le parc est **MIXTE**. L'item avait de surcroît été créé par l'ancienne vue d'upload
     (`media_type`/`output_format` vides en base, jamais rétro-remplis) : d'où la card muette.
     *Corollaire de vérification : un smoke navigateur mesuré sur un parc non redémarré ne mesure
     pas le code qu'on vient d'écrire.* Redémarrer (`pkill -HUP -f "gunicorn wama.wsgi"`, sans
     danger faute de `preload_app`) **AVANT** la mesure, puis re-déposer un fichier.
  9. **`options_source` : DEUX familles de sources, un seul registre existait** (constat Fabien
     après re-dépôt : « la modale s'affiche, mais je vois options "formats" non déclaré »). Le
     resolver généré ne connaissait que les sources **ASYNCHRONES** (`OPTION_SOURCES` de
     `wama-params.js` — un endpoint par clé ; `voices` seul À CETTE DATE, `catalog` l'a rejoint
     avec la route F4b ② le 2026-09-01) ; toute autre clé tombait
     sur un `<option>` d'avertissement, donc pas de format de sortie, donc rien de lançable.
     ⚠⚠ **Et mon premier commentaire de correctif rangeait ça en TROU DU FORMALISME** — « rien, ni
     dans `Param` ni au manifeste, ne dit d'où viennent ces options ». **Faux** : la table
     `CONVERTER_OUTPUT_FORMATS` est posée sur **toutes** les pages par un processeur de contexte
     global (`accounts/context_processors.py:71-72`), et `converter.js` la lisait déjà. C'est la
     **4ᵉ fois cette semaine dans ce seul fichier** (après `accepts_url`, la facette `inspector`,
     puis le vocabulaire d'entrée du point 4) : *ce qui manque n'est pas la prudence, c'est le grep.*
     Corrigé au niveau COMMUN, pas dans le gabarit : 2ᵉ registre `PAGE_OPTION_SOURCES`
     (`wama-params.js`, sources **synchrones tirées des données de page**) + `resolvePageOptions()`
     exporté, `window.WAMA_OUTPUT_FORMATS` posé une fois dans `base.html`, et le resolver généré
     qui interroge **les deux registres** avant de se plaindre — en nommant la clé absente.
     Restent 2 clés non résolues et **assumées explicitement** (`SOURCES_NON_RESOLUES` du module de
     tests) : `backends` (transcriber) et `avatar_gallery` (studio, déclarée hors schéma d'app).
     ✅ **`avatar_gallery` résolue le 2026-10-12** (R1 du §10.6 point 3.3bis) : endpoint
     `avatarizer:api_avatar_gallery` au registre `OPTION_SOURCES` — reste `backends`.
     ✅ **`backends` disparue le 2026-09-30** (transcriber au catalogue, étape ⑦ de F4b ; vérifié le
     2026-10-31 : aucune `options_source` `backends` dans le dépôt) — plus aucune clé non résolue.
     Seule l'exemption du test la cite encore (`common/tests/tests_codegen_templates.py:30`,
     `SOURCES_NON_RESOLUES = {'backends'}`), devenue inutile.
  10. **La barre de file n'était câblable que par une app — donc jamais par un gabarit.** Le
     partial `_queue_actions.html` reçoit des **ids** et son contrat dit « handlers JS de l'app » ;
     or un gabarit ne peut pas écrire de handler, il ne peut que passer une URL. La jumelle naissait
     donc avec ses trois boutons inertes. Corrigé par le **3ᵉ étage** de `queue-actions.js`
     (élément → lot → **FILE**) : `queueAction('data-queue-start-url')` / `('data-queue-clear-url')`,
     attributs émis par le partial **seulement si une URL est passée** — les apps qui gardent leur
     handler par id ne bougent pas (sinon : POST en double). Le ⬇ n'a besoin d'aucun JS
     (`download_all` = GET `FileResponse`) : le gabarit passe `download_url` et le partial rend un
     vrai `<a href>` au lieu du bouton `disabled` par construction (`composer/index.html:87` le
     faisait déjà — la variable existait, une seule app l'utilisait). Routes résolues par
     `resolve_route()` (point 2), jamais supposées.
     **Vérification** : `common/tests/tests_codegen_templates.py` (module neuf — `templates_gen` n'en avait
     aucun), **prouvés DISCRIMINANTS en les rejouant dans un worktree sur HEAD** : 6/11 rouges avant
     correctif. Le 7ᵉ passait **à vide** (il bouclait sur une liste d'URLs vide = l'état défectueux)
     → assertion de cardinalité ajoutée. *Un test qui ne boucle sur rien atteste le néant.*
  11. **⚠⚠ LE BALAYAGE EXHAUSTIF DES 10 APPS A DÉMENTI MA PROPRE JUSTIFICATION** (demandé par
     Fabien le 29/08 : *« vérifier que je n'ai pas réinventé quelque chose du commun »*). J'avais
     écrit — dans le partial, dans le JS **et** dans le message de commit — que ces boutons « ont
     longtemps été DÉCORATIFS chez plusieurs apps », sur la foi d'**un** commentaire lu dans
     `imager/index.html:96`. Mesure :

     | ce qui est câblé à la main | ▶ | 🗑 | ⬇ |
     |---|---|---|---|
     | apps (12 barres incluses dans 10 apps) | **10/10** | **10/10** | **9/10** (composer passe `download_url`) |

     Le commentaire de l'imager parlait de l'imager **seul**, et sa ligne suivante dit que son JS
     « les branche désormais ». *J'ai lu un constat DATÉ et LOCAL comme l'état général du parc* —
     le défaut que `queue-actions.js` documente déjà trois fois (neuf noms de fonctions lus comme
     neuf comportements). **Le vrai constat est l'autre, et il ne change rien au correctif mais
     tout à sa raison** : ~22 handlers recopiés dans 10 apps pour deux actions qui font partout
     POST + rechargement. *Un nommage uniforme (les ids viennent d'un partial commun) peut cacher
     une duplication que rien ne signale — c'est le cas le plus trompeur, déjà rencontré au niveau
     LOT.* Il n'y avait donc pas de « bouton mort » à ranimer : il y avait 22 copies à résorber.
  12. **Et le balayage a trouvé le vrai défaut de MA brique : l'étage du bas était le plus pauvre.**
     `queueAction` était une copie de `batchAction` **amputée de `body` et de `followUp`**. Or le
     relevé des 10 `start_all` montre que la divergence y est RÉELLE, comme au niveau lot :
     6 rechargent, 3 insèrent + pollent (describer/transcriber/enhancer), et **le synthesizer
     PORTE ses réglages dans le POST** (sa vue `start_all` au 29/08 — depuis, vue de
     fabrique `start_all = _iv['start_all']` (`wama/synthesizer/views.py`, décorateur retiré le 2026-11-05, R215) — lit `tts_model`, `language`,
     `voice_preset`, `speed`, `pitch`, `voice_reference` — « démarrer tout » y vaut « appliquer à
     tout »). Sans ces deux hooks, **4 apps sur 10 étaient inportables** et auraient gardé leur
     handler : *une brique dont le contrat est plus pauvre que le code qu'elle remplace ne résorbe
     rien, et ça ne se voit qu'à la migration suivante.* Les deux étages passent désormais par un
     seul `groupAction()` (les deux seules différences — le sélecteur et le `stopPropagation` de
     la card mère repliable — sont des paramètres), et le ▶ de file expose `onQueueStarted` /
     `onQueueStartBody`. 3 tests de PARITÉ, rouges 3/3 rejoués sur HEAD.
     ⚠⚠ **Et le hook ne suffisait PAS** (question de Fabien le jour même : *« est-ce que le
     synthesizer rentre proprement dans la brique ? »*). Non — et le défaut était **muet des deux
     côtés** : `JSON.stringify(new FormData())` vaut `"{}"`, donc un corps multipart (le seul moyen
     de porter `voice_reference`, un **fichier**) serait parti VIDE sans erreur ; et même avec un
     objet plat, `request.POST` reste vide sur un corps JSON, or la vue ne lit **que** `request.POST`.
     `post()` laisse désormais passer un `FormData` tel quel, **sans** `Content-Type` (la frontière
     multipart est posée par le navigateur ; l'écrire à la main casse le parsing Django).
     *Ouvrir un point d'extension ne suffit pas : il faut vérifier que ce qu'une app y mettrait
     PASSE réellement.* Le hook seul rendait le synthesizer portable **sur le papier**.
     ~~⏳ Reste : la brique le rend PORTABLE, pas encore RÉGÉNÉRABLE — piste d'une capacité
     `start_all_applique_les_reglages`~~ → **diagnostic DÉPASSÉ par une livraison côté
     SERVEUR (31/08, §S2ter)** : l'upload généré déroule la cascade de réglages du dépôt
     (défauts applicables du schéma ← user_settings ← POST) — le cas « un dépôt hérite des
     réglages » est couvert par la DÉCLARATION (le schéma), sans hook JS ni capacité
     nouvelle. La piste n'a plus d'objet ; ne pas la rouvrir.
     Effet de bord : le commentaire de `post()` affirmait que l'enhancer audio était « le seul cas
     mesuré » portant des réglages — il l'était **au niveau LOT**, périmètre du relevé du 27/08.
     *Un relevé vaut pour le périmètre où il a été fait ; l'écrire comme une propriété des apps le
     rend faux au premier étage suivant.*
     ✅ **FAIT le 2026-08-30** (ex-pending « le ⬇ de file rejoue en petit
     `common/_download_button.html` »). La brique reçoit `id` / `label` / `split`, sa branche
     `split=False` rend **un bouton + un menu ▾** (pas de `dropdown-toggle-split` : la rangée
     d'actions ne s'élargit pas), et se rend **même quand `ready` est faux** — c'était la
     condition pour que les 3 apps qui basculent `disabled` au runtime continuent de marcher.
     `_queue_actions.html` délègue derrière `{% if app and download_url %}` ; **sans `app`, le
     rendu est inchangé à l'octet près**, donc aucune app n'a eu à bouger.
     Le dropdown JS du transcriber (4 formats **codés en dur**, URL par
     `replace('start_all','download_all')`) est SUPPRIMÉ ; les formats viennent du catalogue.
     Attesté : 46 tests verts (dont 6 neufs, `common/tests/tests_downloads.py`), 112 gabarits compilés,
     grille inchangée, et **fumée serveur** — les 4 `?format=` sont dans le HTML servi, les 10 apps
     répondent 200.
     ⚠ Deux gardes neuves plutôt qu'un commentaire : un test refuse `dropdown-toggle-split` sur la
     barre, un autre **balaie les JS d'app** à la recherche de `classList.add('dropdown-toggle')`.
     La duplication résorbée n'était pas un gabarit recopié mais un dropdown **reconstruit en JS** :
     aucun test de gabarit ne pouvait la voir.

     ⏳ **CE QUI RESTE — et le dénominateur JUSTE n'est pas 12** (rectifié le 2026-08-30, correction
     de Fabien : *« il y a les applications early binding et les late binding »*).

     🔴 **Le menu ▾ multi-format ne concerne QUE les apps `export_binding='late'`.** Ce n'est pas
     une nuance d'implémentation, c'est le sens du geste :

     | | où le format est choisi | ce que ⬇ doit rendre |
     |---|---|---|
     | **`early`** (7 apps) | **AVANT le traitement**, dans les paramètres — le fichier produit EST déjà au format voulu | **un bouton simple.** Un menu de formats y serait un mensonge : il n'y a rien à reformater au téléchargement |
     | **`late`** (3 apps) | **AU TÉLÉCHARGEMENT** — un master est produit, l'export en dérive | **le bouton + le menu ▾** |

     Ma première rédaction disait « les 7 autres n'ont qu'un format, y déléguer ne changerait rien
     à l'écran ». C'était **le bon écran pour la mauvaise raison** — donc une phrase qui aurait fait
     porter le menu à la première app early qui gagne un 2ᵉ format. ⚠ **Un critère qui coïncide avec
     le bon résultat n'est pas pour autant le bon critère** : le nombre de formats est une
     CONSÉQUENCE, `export_binding` est la CAUSE, et il est DÉCLARÉ (`app_registry.py`, défaut
     `'early'`) — donc il n'y avait pas à le déduire.
     ✅ **Rien à durcir dans le code** : l'équivalence `late ⟺ des formats déclarés` est déjà un
     INVARIANT MÉCANIQUE (`common/tests/tests_catalogues.py:349`), donc `entries_for_app()` rend
     naturellement une liste vide sur une app `early` et le tag retombe sur le lien simple. Ajouter
     une garde ici mettrait la même règle à deux endroits. Et `common/utils/export_formats.py`
     énonce la distinction dès son 1ᵉʳ paragraphe : **c'est ma prose qui avait dérivé, pas le code**
     — le module que je venais de renommer portait la bonne réponse en tête.

     **Adoption réelle, sur le bon dénominateur : ~~1 barre sur 3~~ ✅ 3/3 (2026-08-30, 2ᵉ
     session — reader et describer PORTÉS, en commençant côté VUE comme exigé ci-dessous)** :
     leurs `download_all` lisent `?format=` (idiome transcriber : repli txt par item, jamais un
     ZIP en erreur ; sans query, comportement historique inchangé), les 2 gabarits passent
     `app=` + `download_url` (+ `download_ready=True` chez le describer, dont le bouton a
     toujours été actif — aucun toggle JS, contrairement à reader/transcriber), et les 2
     handlers JS `window.location` sont RETIRÉS (ils auraient détourné l'OUVERTURE du menu —
     remplacer, jamais juxtaposer) + `staticfiles/` resynchronisé. Garde attrapée en route :
     `PasDeRecidiveTests` a refusé mes deux `Content-Disposition` composés en f-string →
     `content_disposition_header` (la garde a mordu sur son auteur, c'est sa raison d'être).
     Fumée serveur : les 3 barres late servent EXACTEMENT leurs `export_formats` déclarés
     (reader txt/md/pdf/docx/json · describer txt/pdf/docx · transcriber txt/srt/pdf/docx).
     Le tableau ci-dessous reste la photo du 30/08 MATIN (avant portage) :

     | | mesuré le 30/08 |
     |---|---|
     | apps `export_binding='late'` | **3** — describer `txt/pdf/docx`, reader `txt/md/pdf/docx/json`, transcriber `txt/srt/pdf/docx` |
     | dont la vue `download_all` LIT `?format=` | **1** — le transcriber SEUL (`wama/transcriber/views.py:1256`) |
     | apps `export_binding='early'` (hors périmètre du menu) | **7** |
     | barres `_queue_toolbar` au total | **12** (imager et enhancer en ont 2) — dénominateur du markup, pas du menu |

     ⚠⚠ **Porter describer et reader aujourd'hui afficherait un menu que le serveur IGNORE** :
     `?format=` n'y est lu que par le download d'ITEM (`reader/views.py:441`, `describer/views.py:558`) ;
     leur `download_all` (`reader/views.py:559`, `describer/views.py`, vue retirée le 2026-10-17, R142) construit le ZIP sans
     regarder la query. C'est exactement la famille « vert d'ADOPTION, faux en FONCTIONNEMENT »
     (`WAMA_VERIFICATION §Geste 14`). **Le portage de ces deux-là commence côté VUE.**
     ⚠ Le GÉNÉRATEUR est opté À DEUX NIVEAUX DISTINCTS (recalé à l'audit du 31/08 — « pas
     opté » écrit ici était devenu faux avec la card v3) : la BARRE de file passe
     `download_url` sans `app=` ni `download_ready` (lien toujours actif, voulu) ; la CARD
     générée, elle, appelle `{% download_button %}` avec `ready` dérivé du statut. Une app
     générée `late` devra déclarer les deux.

### §S2bis.6bis — ~~🔴 ARBITRAGE OUVERT~~ ✅ TRANCHÉ le 2026-08-30 : l'homonyme `text`

> **CLÔTURE (Fabien, 30/08, dernier message)** : après vérification du cas transcription (le
> texte brut d'un résultat est un CONTENU en base, qui devient un *document* à l'export via le
> `?format=` late-binding — jamais besoin d'une nature `text`), Fabien valide : *« text n'a a
> priori sa place nulle part [dans les natures d'entrée/sortie]. Dans ce cas, on parle de
> prompt pour une application de traduction, l'imager, le synthesizer, etc. »* — c'est la
> ligne 3 de la table (saisie = `prompt`, fichiers texte = `document`, `text` RETIRÉ), décidée
> comme **quick win du monde Médias, à faire tout de suite**, avec l'ajout de la nature
> `dataset` dans le même geste (plan de compatibilité, item B — le rayon ne se paie qu'une
> fois). ✅ **GESTE EXÉCUTÉ le jour même** (inventaire exhaustif site-par-site AVANT, 32
> fichiers, double et indivisible : sens prompt séparé PUIS nature basculée) — suite 1221 OK,
> roundtrip 10/10, grille sans recul (converter/describer/transcriber 100 %), corpus régénéré,
> `.trip/.wdat/.rec` → `dataset` (poussé par le monde via `register_category_extensions`),
> `.csv/.txt/.srt/.json` → `document`, describer normalisé À LA LECTURE (pas de migration).
> Bénéfice mesuré au passage : les 3 écarts `.md` du vocabulaire généré ont DISPARU, et le
> nœud Sortie du studio gagne `document/dataset/3d` (le `3d` manquait, bug latent). La moitié
> TRAVAIL de (b) — rétrécir `file_accept` par catégories — a été DÉBLOQUÉE puis **LIVRÉE le
> jour même de son déblocage** (`templates_gen`, lecture des catégories du port travail +
> formats de lot si `has_batch` ; contrôle 2 sens `CardEntreeConformiteTest`). **Smoke navigateur ✅ (même soir, parc RELANCÉ par Fabien)** :
> catalogue `/common/apps/` conforme (blocs Texte/Documents rendus via `prompt`, 201 badges,
> couleurs d'identité, 0 erreur console) · barres ⬇ reader/describer servent leurs menus
> `?format=` réels (5 et 3 formats, bouton describer actif) · `accept` du converter DÉRIVÉ vu
> du navigateur (60 jetons, `.zip` et `.qt` présents) · `wama-studio.js` SERVI au nouveau
> vocabulaire (`prompt`/`dataset`, ancien motif absent). ⚠ relevé annexe hors geste : 2
> ressources 403 sur `/reader/` (volet explorateur du compte de test) — à regarder un jour.
> Le reste de cette section = l'HISTORIQUE de l'arbitrage.

> Promu de « reste de passe (c) » à section propre le 2026-08-30, sur remarque de Fabien : *« ça
> semble un chantier à part entière ; une phrase pour une question qui semble complexe et
> fondamentale, ce n'est pas compréhensible »*. Il a raison, et une ligne dans une liste de restes
> laissait croire à un nettoyage de vocabulaire. **C'en est un de DONNÉES.**

**Le problème en une phrase :** le jeton `text` désigne **deux choses différentes** selon l'endroit
où on le lit, et aucune des deux ne peut céder la place à l'autre sans casser l'autre moitié.

| sens | où | exemple |
|---|---|---|
| **« texte brut / le prompt »** — une saisie, pas un fichier | `input_types`, `accepts`, `INPUT_TYPES['prompt'].kind` | imager déclare `input_types=('text','image')` = « on saisit un prompt, on joint une image » |
| **« FICHIER texte »** — une nature de média sur disque | `category_of_path`, `MEDIA_CATEGORIES` | `notes.txt` → catégorie `text` |

**Ce que ça produit déjà, mesuré :**
- `studio_node_ports` (`app_registry.py:153` au 30/08 ; `:233` au 2026-10-31, filtre devenu `c != 'prompt'` `:251`) doit écrire `c != 'text'` pour empêcher le prompt
  d'entrer dans le port de travail, puis **inventer le jeton `'prompt'`, absent de
  `MEDIA_CATEGORIES` (`:67`, `:78` au 2026-10-31)** — le code a fabriqué le mot qui manquait, sans le déclarer ;
- `common/utils/intake.py:10` consigne que `input_extensions` est « FAUX à 100 % sur
  `.txt`/`.md`/`.csv` » **pour cette raison précise** ;
- le repli du vocabulaire d'entrée (point 6 ci-dessus) a dû poser une « exclusion explicite de
  `text` » — une exception codée en dur, symptôme et non correctif.

**Pourquoi ce n'est PAS un renommage ordinaire — le rayon mesuré :** `MEDIA_CATEGORIES`,
`normalize_types`, les ports studio **en entrée ET en sortie**, `media_library.TYPE_GROUPS`,
`derive_category` / `_TEXT_OUTPUTS`, et surtout **`detected_type`, qui est STOCKÉ EN BASE** par le
**describer** (⚠ rectifié le 2026-08-30 : cette ligne l'attribuait au reader, qui n'en a AUCUNE
occurrence — mesuré ; le champ est `describer/models.py:90`, écrit par
`detect_type_from_extension` avec un vocabulaire LOCAL `image/video/audio/pdf/text`, **défaut
`'text'`**, et les vues du describer branchent dessus). Ce point le sort de la méthode
`/renommage-api` : ce n'est pas un grep tokenisé, c'est une **migration de données** — des lignes
existantes portent la valeur ambiguë, et il faut décider ce qu'elles deviennent avant de toucher
au code.

**Ce qui doit être arbitré, dans l'ordre :**
1. **Quel des deux sens garde le mot `text`** (l'autre prend un mot neuf — `prompt` existe déjà
   *de facto* côté ports, ce qui penche pour « `text` = fichier texte, `prompt` = saisie ») ;
2. **ce que deviennent les valeurs déjà en base** (migration de données : réécrire, ou laisser et
   interpréter au vol) ;
3. **où vit la taxonomie qui en découle** — ⚠ **RECTIFIÉ le 2026-08-30 (vérification de
   compatibilité monde Data, `WAMA_DATA_WORLD.md §compat`)** : cette ligne affirmait qu'elle est
   inter-mondes (`common/catalog/data_types.py`) et que l'arbitrage engage le Lab et le monde
   Data. **C'est faux, et mesurable** : `data_types.py` déclare 11 types de DONNÉE
   (geo_track/timeseries/…), d'**intersection VIDE** avec `MEDIA_CATEGORIES`, sans jeton `text`
   (0 occurrence taxonomique dans `wama_data/`), et aucun des 7 sites du rayon mesuré ci-dessus
   n'est hors de `wama/`. La taxonomie des NATURES vit dans `app_registry.py` — **le retrait de
   `text` est un chantier 100 % monde Médias**. Deux taxonomies parallèles coexistent (natures
   média / types de donnée) ; leur éventuel axe commun est l'item B du plan de compatibilité.

> ⚠ **SIGNALÉ le 2026-09-16, PAS TRANCHÉ — l'axe a été EFFLEURÉ, par un port.** Le contrôle des
> types de port n'admettait que les types de DONNÉE et rendait donc rouge `studio.image_to_3d`
> (entrée `image`, écrite le 13/09 — échec PRÉEXISTANT sur HEAD). Corrigé en déclarant le
> vocabulaire ADMIS aux ports — natures média + jetons de rôle + types de donnée — dans
> `app_registry.known_port_types()`, c'est-à-dire **chez les natures, jamais dans la glu
> inter-mondes** (`common/catalog/` ne dépend d'aucun monde). Les deux taxonomies restent
> séparées et d'intersection vide : rien n'est fusionné, aucun type n'est ajouté à l'une ou à
> l'autre. C'est le couple (nature, rôle) du recadrage ci-dessous, appliqué au type d'un port.
> ✅ **TRANCHÉ le 2026-09-17 (Fabien) — l'item B est CLOS, et il l'est par la NÉGATIVE.**
> *« Les types de fichiers du monde média et data n'ont globalement pas de lien. C'est dans le
> FONCTIONNEMENT que je veux une cohérence et un alignement, pas dans la terminologie des
> entrées médias et data, ce qui n'a pas de sens. »* Il n'y aura donc **pas d'axe commun de
> vocabulaire** : les trois listes admises aux ports restent côte à côte.
>
> **LA RÈGLE, à appliquer partout** : un port nomme **ce qui CIRCULE**, dans le vocabulaire du
> monde d'où la chose vient — un port qui porte un fichier nomme une **nature média**, un port
> qui porte une donnée nomme un **type de donnée**. **On ne crée JAMAIS un jumeau dans l'autre
> taxonomie** pour faire correspondre les deux. Premier (et seul) jumeau du dépôt, retiré le
> jour même : `DataType.OBJECT_3D`, créé le 13/09 pour donner une sortie au port studio
> image→3D — 1 producteur, 0 consommateur, et un champ `Nature.data_type` que seul un test
> lisait. La sortie nomme désormais la nature `3d`.
>
> **Ce qui reste ouvert n'est donc PAS la terminologie, c'est le MOTEUR** : trois exécuteurs
> font encore la même chose (squelette de tâche, exécuteur du studio, suivi de passes de
> cam_analyzer) — c'est la marche **P3 de §10.6**, et c'est là que l'alignement se joue. Le
> kind `pipeline` porte déjà le cas mixte : `manifests/pipelines/cam_analyzer.json` (13 process,
> 6 `stage: analyse` qui regardent les pixels avec des modèles du monde MÉDIA, 7 `stage:
> calcul` qui dérivent des données) — la division analyse/calcul que Fabien décrit **existe
> déjà dans le manifeste extrait**.

⛔ **Ne pas le trancher au fil d'un autre chantier** — et ne pas le confondre avec (b) ci-dessus,
qui est réparable sans lui : donner des entrées PAR SLOT au générateur ne demande pas de choisir
le sens de `text`, seulement de ne plus mélanger les slots.

**🧭🧭 RECADRAGE UNIVERSEL (Fabien, 2026-08-30, 2ᵉ passe — PRIME sur le bloc position
ci-dessous, jugé « trop étroit » car raisonné sur le cas .txt/.md/.csv) :**

> *« Il faut revenir au global, à l'universel. Comment gère-t-on tous les rôles et tous les
> types de fichiers média. C'est le seul moyen de trouver une réponse claire et universelle
> qui ne changera plus à l'avenir. »*

1. **Deux axes ORTHOGONAUX, aucun mot ne porte les deux.** La **NATURE** dit ce que le fichier
   EST (taxonomie des médias) ; le **RÔLE** dit ce qu'il FAIT dans un process (les ports :
   travail / référence / saisie / lot / config…). Toute entrée d'un process est un couple
   (nature, rôle). L'homonyme `text` n'existait que parce qu'un seul mot essayait de porter
   les deux axes.
2. **La taxonomie des natures, en langage naturel (Fabien)** : tout fichier est un *document*
   au sens large (« dès que du texte est enregistré dans un support » — une image aussi est un
   document). Parmi eux, les **documents textuels**, avec la distinction historique
   **« mis en forme »** (docx, pdf, tex…) vs **« bruts »** (txt, md, csv). Image, vidéo,
   audio, archive, 3D : autres natures. La sous-distinction formé/brut reste disponible si un
   consommateur en a besoin — son consommateur HISTORIQUE (reconnaître les fichiers batch)
   meurt avec les zones de rôle de la card v3.5.
3. **Le prompt est un RÔLE, pas une nature — et sa matérialisation est un passage, pas une
   ambiguïté** : le texte saisi (rôle saisie) DEVIENT un document textuel brut quand il entre
   en file (pour être exporté avec le résultat). Rôle à l'entrée, nature au stockage : les
   deux axes se relaient, ils ne se contredisent plus.
   🔄 **Révisé par décision de Fabien le 2026-11-26** (cartographie mesurée, avis du concile) :
   seul le CONTENU saisi (jeton `work_text`, rôle travail : texte à dire, à traduire, paroles)
   devient un document `.txt` à l'entrée en file ; la CONSIGNE (port `prompt`) reste une valeur en
   base et s'exporte en `.txt` au moment de l'export. Un contenu VERSÉ garde son fichier d'origine.
   Domicile : `INPUT_MODEL_MATCHING.md §6.13`.
4. **Conséquence dérivée (et non plus « à arbitrer » cas par cas)** : dans le vocabulaire des
   NATURES, `text` disparaît (les fichiers texte sont des documents, éventuellement
   sous-typés bruts/formés) ; dans le vocabulaire des RÔLES, la saisie garde son jeton
   (`prompt`, déjà en place dans les ports).
   ⚠ **« Retirer `text` » retire un JETON de classement, jamais une capacité** (question de
   Fabien, 30/08 : « et les CSV/TSV/Excel du monde Data ? ») : un `.csv` reste accepté partout
   où il l'était — il est classé `document` au lieu de `text` côté Médias, et côté Data il ne
   passe DE TOUTE FAÇON pas par ce vocabulaire : le lecteur tabulaire
   (`wama_data/sources/tabular.py`) déclare ses propres extensions et produit des types de
   DONNÉE (`table`, `timeseries`… — `data_types.py`, intouchée). Un `.csv` a deux vies
   (document-média / source tabulaire-data) ; c'est le GESTE qui départage, pas le jeton. La table « 3 affectations » du bloc ci-dessous
   devient un DÉTAIL D'EXÉCUTION de ce cadre — sa ligne 3 en est la traduction mécanique.
   Restent les gestes déjà identifiés : migration `detected_type` (describer) et balayage du
   rayon mesuré plus haut.

**🧭 POSITION DE FABIEN (2026-08-30, session card v3.5 — une DIRECTION, pas encore le geste) :**
1. **« Le rôle `text` doit s'appliquer au texte brut et non aux documents texte. »** Donc :
   `text` = la SAISIE (le sens prompt) ; les fichiers `.txt/.md/.csv` sont des **documents**.
   ⚠ Le point 1 « ce qui doit être arbitré » ci-dessus notait un penchant CONTRAIRE — non pas
   une raison de fond, mais un MOINDRE-EFFORT : le code ayant déjà fabriqué `prompt` pour la
   saisie, garder `text` aux fichiers semblait le chemin court. La position de Fabien repose,
   elle, sur le SENS (l'exception de catégorie n'existait que pour le batch — point 2) : c'est
   elle qui prime. Les trois affectations possibles du mot, posées à plat :

   | option | la saisie s'appelle | `.txt/.md/.csv` sont | le mot `text` |
   |---|---|---|---|
   | penchant initial (moindre-effort) | `prompt` | `text` | = fichier |
   | position Fabien, au pied de la lettre | `text` | `document` | = saisie |
   | voie sûre (Claude) | `prompt` (inchangé) | `document` | **RETIRÉ** |

   Les deux dernières lignes partagent **LA décision de fond — les fichiers texte deviennent
   des documents** — et ne diffèrent que sur le MOT qui nomme la saisie. Réaffecter `text`
   (ligne 2) ferait changer de sens, en silence, tout code qui lit `'text'` aujourd'hui — *un
   renommage ne casse rien, il rend FAUX* ; le retirer (ligne 3) réalise la même intention sans
   ce risque : le rôle « texte brut » existe, il s'épelle `prompt`. **Reste à Fabien de trancher
   entre les lignes 2 et 3.**
2. **L'origine de l'exception est identifiée** — la catégorie `text` posée sur `.txt/.md/.csv`
   (le `prime sur document` de `_build_cat_of`, `app_registry.py:93`) servait à **différencier
   fichiers de travail et fichiers BATCH**. Malgré l'auto-détection, l'unification des deux dans
   le même encart « reste ambivalente dans certains cas » (Fabien). Or la card v3.5 **sépare les
   rôles de fichiers en zones explicites** (travail / référence / batch…) : le rôle redevient
   porté par LE GESTE de dépôt, et l'exception de catégorie perd sa raison d'être. *La séparation
   des rôles à l'UI et le sens du jeton se résolvent ensemble.*
3. **Conséquence directe si cette direction est confirmée** : `.txt/.md/.csv` redeviennent
   `document` dans `category_of_path` → la moitié TRAVAIL de (b) (rétrécir `file_accept` par les
   catégories du port) **se débloque** — le describer cesse d'être le contre-exemple.
4. **Ce qui reste à trancher AVANT le geste** (inchangé) : la migration des valeurs en base
   (`detected_type`), le sort du jeton `prompt` des ports (fusionne-t-il avec `text` ou
   subsiste-t-il ?), et le domicile inter-mondes de la taxonomie. Le rayon mesuré plus haut
   reste le rayon.

**Cadrage A0 — la convention RÉELLE, mesurée (2026-08-11, balayage 6 cibles × 10 apps) :**
- **urls.py** : AUCUNE app ne colle à `STANDARD_ENDPOINTS` — cette liste était une CIBLE que le
  manifeste affirmait comme réalité pour les 10 apps (mensonge d'extraction, corrigé en A1).
  `status` n'existe QUE chez converter ; la convention réelle est `progress` + `global_progress`.
  Noyau conventionnel réel (~26 routes) : cycle (index/upload/start/stop/download/delete/
  duplicate/start_all/clear_all/download_all) + `card_html`/`console`/`about`/`help` +
  manipulation (reorder/move_to_batch/remove_from_batch/consolidate) + famille `batch_*`.
  Déviants : anonymizer (suffixe `_media`, pas de manipulation), imager (batch inversé
  `import_batch`/`start_batch`), enhancer (surface DOUBLÉE `audio_*`), synthesizer
  (`synthesis_card_html`). Extras légitimes par app (quick_convert, profile_*, edit…) → À DÉCLARER.
- **tasks** : squelette convergent 10/10 — garde `refuse_crash_redelivery` sur la tâche
  principale, `reconcile_orphaned_running` TOUJOURS dans la vue index, `estimate()` en vue +
  `record_run` en tâche (jamais `ModelRuntimeStat` en direct). Trous d'ADOPTION sur les tâches
  secondaires (anonymizer 1/4, reader `analyze`, transcriber `enrich`) → bac « porter ».
- **apps.py** : 10/10 `register_app_detail(app, Model, callable)` — mais le callable est un
  mapping app-spécifique (kwargs de `build_detail`) : rendre `inspector` projetable exige de
  rendre la registration DÉCLARATIVE (detail_registry acceptant une spec-donnée) — bac
  « porter » AVANT gabarit. 3 idiomes preview (wrapper 6/10, `PreviewRegistry.register` bas
  niveau 3/10, absent imager) ; `register_batch_sync` ~~9/10~~ **10/10 depuis le 2026-08-28**
  (converter adopté avec `direct_fk=True`, `converter/apps.py:24` — re-mesuré 31/08).
- **tool_api** : registre CENTRAL (`wama/tool_api.py::TOOL_REGISTRY`) — la cible du gabarit est
  une ENTRÉE de registre, pas un fichier par app. Triade conventionnelle stable ; 4 noms
  historiques rattrapés par alias `add_to_*` ; enhancer = triade doublée.
- **models.py** : 9/10 = spine `Item(ProcessingTimeMixin, ScopedVisibility)` +
  `Batch(BatchMixin, ScopedVisibility)` + table de liaison ; réglages en champs individuels
  9/10. **Le converter est LE déviant double (réglages `options` JSON + batch FK-direct sans
  BatchMixin)** ⇒ le pilote « squelette complet » se juge sur TRANSCRIBER (conforme au spine) ;
  converter reste le pilote des paliers registres/urls. Idiomes déviants → à déclarer
  (`params_storage`, liaison batch).
- **Frontière actée** : gabarit = noyau conventionnel MESURÉ ci-dessus ; le manifeste déclare
  les écarts légitimes ; les corps de backends = marche B. **Ordre des paliers A** : A1 routes
  réelles dans la facette `processing` (extraction URLconf + `extra_routes` déclarés) + gabarit
  `urls.py` ; A2 squelette `tasks.py` ; A3 `apps.py` (après detail déclaratif) ; A4 entrée
  triade tool_api ; A5 `models.py` (dernier : migrations + idiomes de stockage).

**Palier A1 ✅ LIVRÉ (2026-08-11, 3ᵉ session) — routes réelles + gabarit `urls.py`** :
- Paquet **`common/manifests/codegen/`** créé (`urls_gen.py`) : `ROUTE_TABLE` = noyau
  conventionnel MESURÉ (idiome du pilote, ~29 noms) ; `app_routes()` lit les routes RÉELLES de
  l'URLconf et sépare compressées/déclarées ; `render_urls()` régénère un fichier complet
  (JAMAIS partiel : une route non couverte, ou à vue inexprimable, refuse la génération).
- **Extraction corrigée** : `processing.endpoints` = routes réelles (le mensonge
  `STANDARD_ENDPOINTS` × 10 apps est corrigé ; la constante reste comme cible documentaire) +
  `extra_routes` in extenso pour toute déviation. **Canon de vue par IDENTITÉ d'attribut** du
  module `views` — pas par `__module__` : une vue de fabrique commune
  (make_queue_manipulation_views) porte le module de la fabrique, chemin runtime non
  importable ; leçon payée deux fois dans la session (E/S studio, domains liste).
- Projecteur `_project_processing` (cible urls SEULE — la facette reste `codegen_required`
  tant que models/tasks ne se génèrent pas) : mêmes contrats (main comparé sémantiquement
  name→(motif, vue) via ast, jamais réécrit ; absent → généré marqué ; marqué → régénéré).
  Strip et un_write_back étendus au fichier urls.py.
- **Rattrapage auto-critique (même session)** : 4 écarts LATENTS corrigés — ① include()/routes
  anonymes/doublons de nom ne sont plus SAUTÉS mais déclarés `view: None` (ils empoisonnent la
  couverture — les sauter aurait fait mentir l'axe ① du harnais : le fichier régénéré sans eux
  se ré-extrait identique au manifeste qui les ignorait) ; ② import des vues pointées corrigé
  (module porteur, pas un préfixe intermédiaire) ; ③ les extras gardent l'ORDRE de l'URLconf
  (l'ordre est la sémantique de résolution Django, l'alphabétique risquait un shadowing) ;
  ④ `validate_app_body` valide `extra_routes` (corpus = matériel d'apprentissage LLM,
  rejet à l'ingest). Aucun n'était actif sur les 10 apps (vérifié) ; harnais re-CONFORME.
- **Mesuré** : couverture COMPLÈTE 9/10 apps (converter 27/34 compressées + 7 déclarées ;
  synthesizer = 2 vues inexprimables `voice_preview_diagnostic`/`stream_test`, correctement
  refusées) ; fidélité roundtrip 10/10 OK ; corpus régénéré.
  ⭐ **Les deux inexprimables ont disparu le 2026-09-23** : c'étaient deux `lambda` de diagnostic
  du flux vocal, sans aucun appelant — RETIRÉES (`REMOVAL_LEDGER` R139, ex-R65), corpus régénéré. *Ce que
  le manifeste ne savait pas exprimer était du code mort, pas une limite du formalisme.*

**Palier A2a ✅ LIVRÉ (2026-08-11, 3ᵉ session) — brique `task_skeleton` + 1er adopteur converter** :
- Constat A0 : le `tasks.py` d'une app existante contient de la GLU réelle → il ne peut pas
  passer le juge strip-régénération avant la marche B. Mais le squelette conventionnel était
  DUPLIQUÉ 10× avec dérive (tâches secondaires sans gardes : anonymizer 1/4, reader `analyze`,
  transcriber `enrich`). Règle maison appliquée : **brique commune d'abord**, le gabarit
  viendra rendre un fichier mince (brique + trou de glu pour B).
- **`common/utils/task_skeleton.run_item_task`** : close_old_connections → chargement item →
  `refuse_crash_redelivery` → progress 0 → `ensure_local_input` (no-op sans WAMA_INGEST) →
  chrono → glu `process(item, ctx)` → SUCCESS + progress 100 + `processing_seconds` →
  `record_run` + `notify_job` best-effort ; FAILURE + `error_field` + console ✗ sur exception.
  Contrat de glu : `ctx.progress`/`ctx.console`, retour `{fields, eta:(clé,taille,unité),
  label}` ; le nettoyage d'échec (fichiers temp) reste DANS la glu ; `progress_fn` déclarable
  (throttle transcriber) — jamais de `if app ==` dans la brique.
- **Converter porté** (TRADUIRE et REMPLACER) : `convert_media_task` = 5 lignes + glu
  `_convert` (routage format, presets, quick-convert in-place atomique). Critères de grille
  `crash_redelivery_guard` et `eta_seeded` reconnaissent la brique (`|run_item_task`).
- **Validé empiriquement** : exécution RÉELLE synchrone (job PNG→WebP de test : SUCCESS,
  progress 100, processing_seconds posé, sortie créée, artefacts nettoyés) ; grille converter
  93 % identique ; harnais CONFORME. ⚠ Prod : restart des workers Celery WSL2 requis pour
  charger le nouveau `tasks.py`.
- **2ᵉ adopteur : reader ✅ (même session)** — `read_document_task` porté (glu `_read` :
  extraction native PDF en chemin court, sélection backend OCR, mise en forme LLM). La
  pression d'universalité a élargi le contrat DÉCLARATIVEMENT (jamais de cas d'app dans la
  brique) : `ctx.progress(pct, msg=None)` + `progress_fn(item, pct, msg)` (le front reader
  polle un dict `{'pct','msg'}`), `console_success` (ligne ✓ personnalisée), retour anticipé
  = flux de succès standard, `_item_label` (conventions de nommage du spine). **ETA intact
  par construction** : la glu retourne (clé, taille, unité) — mêmes clés
  (`reader:fitz_direct`/`reader:<backend>`, `converter:<type>:<fmt>`), même `process_seconds`
  (chrono post-ingest), `load_seconds=None` — la continuité d'apprentissage
  (`ModelRuntimeStat`/EMA) est préservée, `estimate()` côté vues non touché.
- **Requalification de la « dérive » A0** : `analyze` (reader) et `enrich` (transcriber) ne
  sont PAS des tâches d'item sans gardes — c'est une autre ESPÈCE (enrichissement à la
  demande : ni statut ni progress, contrat `{'ok':…}`). Les forcer dans `run_item_task`
  corromprait l'état (FAILURE sur un item déjà SUCCESS). Hors contrat volontaire, documenté
  dans la brique. ~~La vraie dette gardes restante = tâches de traitement de l'anonymizer~~
  → **SOLDÉE le 2026-08-13** : ces deux tâches n'existent plus. Le second pipeline
  multi-modèles (chaîne Celery + transport Redis des masques) a été supprimé, `Anonymize`
  porte N modèles dans la tâche unique — qui, elle, a déjà les gardes. L'anonymizer n'a plus
  qu'un seul chemin d'exécution.
- **Le harnais a attrapé un écart RÉEL au passage** (reader NON CONFORME au 1er run) : les
  descriptions tool_api rendaient le défaut de schéma par `%r` — `ReadingItem.Backend.AUTO`
  (params main `derive_from_model`) vs `'auto'` (params régénéré littéral), deux surfaces
  pour une même valeur. Normalisé À LA SOURCE (`tool_api._arg_text`, `tool_api.py:4841` — nom corrigé le 2026-10-31, aucun `_describe_arg` dans le fichier : un défaut
  str-compatible se rend par sa valeur). Harnais reader ensuite **CONFORME** (strip 4 cibles,
  grille 87 % identique, smoke identique) — **2ᵉ app à passer le strip-régénération complet**.
**Vérification post-A5 (2026-08-12, 5ᵉ session) — régénération transcriber HORS ARBRE,
3ᵉ app CONFORME au harnais** : rendus des gabarits vers scratch + dry-run write_back + diff
vs réel (jamais d'écrasement). Registres 6/6 noop ; `app_name='wama.transcriber'` = ligne
INERTE (include racine à tuple) ; **piège CREATE-ONLY attrapé et corrigé** — la glu Celery
du transcriber vit dans workers.py (pas de tasks.py) : « absent » = aucune tâche déclarée
ne vit ailleurs, sinon création refusée ; tasks.py/models.py ajoutés au restore du harnais.
Skips ASSUMÉS : detail = adapter code (A3a), triade = vraie glu (routage `preprocess_audio`,
purge segments, aperçu partiel temps réel) — un vocabulaire de hooks déclaratifs
(`start_hook`/`task_router`/sources d'aperçu) reste possible, à trancher pendant B.

**Palier A5 ✅ LIVRÉ (2026-08-12) — gabarit `models_gen`, MARCHE A CLOSE (A1→A5)** :
la facette `processing` porte **`model_spec`** (spine MESURÉ par introspection Django —
identité des classes, user/fichier d'entrée/ingest, ordering, couverture params, batch +
liaison via `batch_sync.SYNCED`). `render_models` rend le squelette COMPLET : spine F5
(user, FileField, WAMA_INGEST, task_id/STATUS_CHOICES/progress/error_message, Meta,
`__str__`, `filename`) + champs d'option = l'INVERSE de `derive_from_model`
(select→CharField+choices, toggle→BooleanField, number/range→Integer/FloatField,
textarea→TextField) + Batch/liaison + TROU marqué pour les champs de RÉSULTAT (marche B).
Projecteur `_project_models` **CREATE-ONLY DURCI** : un models.py existant porte des
MIGRATIONS appliquées — jamais comparé, jamais réécrit ; `makemigrations` reste un geste
MAIN (le moteur ne touche jamais la base, invariant du harnais). **Juge du rendu** (pilotes
transcriber = spine conforme, + reader) : compile, **ZÉRO champ inventé** ; reader 13/18
couverts (5 restants = champs de résultat, le trou B exact), transcriber 15/38 (23 = glu
métier réelle : correction/résumé/segments — bac B). Harnais converter + reader re-CONFORMES
avec l'extraction enrichie ; roundtrip 10/10 ; grille inchangée ; validation `model_spec` à
l'ingest. Le juge complet du squelette neuf = pilote B (Translator).

**Palier A4 ✅ LIVRÉ (2026-08-12) — triades DÉCLARATIVES `TRIAD_SPECS`, facette `tool_api`
PROJETABLE ; A4 CLOS** : mesure A0 confirmée — `start_<app>`/`get_<app>_status` étaient un
squelette conventionnel dupliqué par app. **A4a** : entrée déclarative `TRIAD_SPECS`
(tool_api.py) + `_register_triads()` construit les fonctions à l'import (signature
SYNTHÉTISÉE `__signature__` : descriptions dérivées, `primary_arg_name`, `sanitize_tool_args`
strictement inchangés) ; `add_to_<app>` reste de la GLU (marche B — ✅ dérivé de la card depuis
le 2026-11-26, `tool_api._card_creator`) ; converter + reader
portés (TRADUIRE et REMPLACER) — **parité prouvée byte à byte** (baseline avant/après :
descriptions des 6 outils, signatures, statuts réels, chemins d'erreur) ; critère de grille
`tool_api` passé au registre RUNTIME (le littéral ne dit plus la vérité — présence ≠ vie).
**A4b** : la facette `tool_api` porte `triad_spec` (le déclaratif ; noms + descriptions =
famille mesurée) ; projecteur `_project_tool_api` = entrée-valeur `TRIAD_SPECS` (même moteur
que PROMPT_TARGETS, `_write_value_entry` généralisé `champ`/`main_reason`) ; strip +
`un_write_back` + harnais étendus (tool_api.py aux fichiers cibles) ; validation
`triad_spec` à l'ingest (leçon A1 ④) ; `tool_api` dans PROJECTED_FACETS (sans triad_spec =
skip motivé, précédent inspector). **Harnais : converter CONFORME 7 cibles strippées
(triad_entry compris), reader CONFORME 6 cibles** ; roundtrip 10/10 OK, converter **9/10
projetable** (ne reste que `processing` partiel) ; grille 10/10 identique ; corpus régénéré.

> ✅ **Soldé le 2026-10-12 (« on termine le portage », Fabien) — les DIX apps et l'audio de
> l'enhancer lancent et suivent par `TRIAD_SPECS`** ; critère `triad_specs` VRAI 10/10, plus aucune
> triade écrite main. Le lancement est devenu celui du ▶ de la card : `begin_processing` (la
> brique générique n'en avait pas — ni verrou, ni révocation), puis la remise à zéro et la tâche
> que l'app déclare DÉJÀ pour son ▶ de lot (`make_batch_views(reset_on_start=…, task_for=…)`),
> nommées par chemin (`reset`, `task_for`). Le langage de la ligne de statut gagne quatre formes
> (`url`, `when`/`else`, `default`, `call` ; `basename`) et `progress_key` / `pending` /
> `pending_exclude` — en-tête de `TRIAD_SPECS`. **Ce que le portage a corrigé** (les sept triades
> main avaient DÉRIVÉ de leur ▶) : l'imager envoyait la tâche IMAGE à une génération VIDÉO ; le
> synthesizer effaçait encore l'audio au lancement (son ▶ ne le fait plus depuis le 03/10) ;
> l'anonymizer lisait sa progression sous `anon_progress:` que plus rien n'écrit (la tâche écrit
> `media_progress_`) et rendait des statuts inventés (`done`/`queued`) ; quatre lançaient sans
> verrou. Jumelles : une déclaration n'est injectée que si chacun de ses chemins se RÉSOUT dans
> le paquet de la jumelle (`sandbox.resolves`, lu sur disque sans import) — une jumelle aux vues
> régénérées sans `_task_for` n'a pas de triade, au lieu d'en avoir une qui lève. Gardes :
> `tests_tool_api_start` (`EveryTriadIsDeclaredTest`, `StartImagerTest`, `TriadStatusFormsTest`).

**Palier A3b ✅ LIVRÉ (2026-08-12) — gabarit `apps_gen`, facette `inspector` PROJETABLE ;
A3 CLOS** : `codegen/apps_gen.render_apps` rend le `ready()` complet depuis les déclarations
(batch_sync via le nouveau registre de mesure `batch_sync.SYNCED` → `processing.
batch_link_model` ; preview ; `detail_spec`) + `identity.verbose_name` (AppConfig, extrait,
non projeté vers APP_CATALOG). Rendu REFUSÉ pour une app à adapter code (transcriber —
jamais de fichier qui perdrait une logique) ; fichier main → noop (le runtime qu'il produit
EST la facette) ; `inspector` ajoutée à PROJECTED_FACETS. **Harnais : converter CONFORME
avec 6 cibles strippées (apps.py compris), reader CONFORME 5 cibles (batch_sync régénéré)** ;
roundtrip monte partout (converter 8/10 — reste `processing` partiel + `tool_api`). Limite
consignée : kwargs étendus de preview (describer/enhancer) non retenus par PreviewRegistry —
bac « porter » avant leur régénération.

> **Retombée inattendue de la facette `inspector` (2026-08-20)** — `detail_registry` s'est révélé
> être un **registre `app → modèle` universel**, donc bien plus qu'un mécanisme d'inspecteur : le
> **journal transversal** (`WAMA_MEMORY.md §9bis`) en DÉRIVE ses 12 sources, sans une ligne dans
> les apps ; une app qui enregistre son adapter y entre gratuitement. Même levier proposé pour
> **tool_api §9ter** (`list_my_items` / `get_item_detail` en remplacement des ~10
> `get_<app>_status` écrits à la main). Enseignement pour la route : **un registre `app → modèle`
> a plus de consommateurs que celui pour lequel on l'a écrit** — le déclarer largement (et non
> comme détail d'implémentation d'une facette) est ce qui rend ces retombées possibles.
>
> ⚠ Et un rappel de prudence gagné le même jour : `unified_detail` **est consommé** par
> `wama-inspector.js::fillDetail()` (l.439, dérivation l.444), qui dérive l'URL par
> `replace('/preview/', '/detail/')` — invisible à toute recherche du chemin. Ne pas conclure
> qu'un endpoint dort sans avoir cherché les URL **construites**.

**Palier A3a ✅ LIVRÉ (2026-08-12) — Detail/Preview DÉCLARATIFS (déblocage de la facette
`inspector`)** : `register_app_detail_spec(app, Model, spec)` dans `detail_registry` — la
registration devient une SPEC-donnée (mapping build_detail : champs/constantes,
`extra` étiquetés avec `display`, `extra_from_params` (JSON porteur ou champs individuels),
`aliases` canoniques) résolue par l'adapter GÉNÉRIQUE `detail_from_spec` ; l'adapter code
reste le chemin des logiques irréductibles (transcriber…). **2 adopteurs portés** (converter
spec 5 clés, reader spec avec const/`display`/engine_effective) — **parité prouvée sur 10
items RÉELS** (dicts identiques clé pour clé vs anciens closures). La facette `inspector`
porte désormais `detail_spec` + `preview` (champs PreviewRegistry, déjà des données) au lieu
de 2 booléens. Harnais converter + reader CONFORMES ; fidélité 10/10. **Reste A3b** : gabarit
`apps_gen.py` (ready() rendu depuis inspector.detail_spec/preview + batch_sync) — la facette
passera alors en projetable.

> ✅ **2026-10-03 — la spec devient LA voie : 9 apps sur 10** (décision de Fabien : « aligner les
> applications, uniformiser, porter au commun »). Le transcriber, cité ci-dessus comme « logique
> irréductible », ne l'était pas : lus un par un, cinq adapters code (anonymizer, avatarizer,
> composer, synthesizer, transcriber) ne faisaient que nommer des champs — à quatre formes
> génériques près, ajoutées au langage (premier champ non vide, valeur selon la présence, texte
> tronqué, libellé d'un réglage lu au schéma ; un réglage vrai affiché « Oui » par l'inspecteur).
> Équivalence MESURÉE avant bascule, vocabulaire et gardes : `INSPECTOR_DETAIL_FIELDS.md
> §Le langage de la spec`. Restent À PORTER (pas une exception — Fabien : « on porte tout ») :
> `imager` et `audio_enhancer`, trois formes de plus à la spec (collection de résultats, schéma
> choisi ou nommé, premier élément d'une liste — `INSPECTOR_DETAIL_FIELDS §Le langage`, ⏳).
> Critère `detail_spec` : 9/10 ; grille 912 → 917/939 ; facette `inspector` de cinq manifestes
> d'app enrichie de leur `detail_spec` (fidélité de l'aller-retour inchangée, 10/10).
> ✅ **2026-10-05 — les deux restes PORTÉS** : les trois formes sont au langage (`result_files`,
> `params_schema` nommé ou choisi par élément, premier élément d'une liste) ; imager et
> audio_enhancer sur la spec, mesurés identiques sur tous leurs éléments réels avant bascule.
> Plus aucun adapter code (`tests_detail_spec.CODE_ADAPTERS` vide).

- **A2b ✅ (même session) — gabarit `tasks_gen.py`** : la facette `processing` porte désormais
  `tasks` (AST de tasks.py/workers.py — {function, task_name, lifecycle} ; heuristique
  lifecycle = `run_item_task` ou SUCCESS+FAILURE dans le segment ; limite connue :
  `transcribe_without_preprocessing` classée non-lifecycle par délégation interne — à
  raffiner par déclaration) et `item_model` (accesseur `DetailRegistry.get`). `render_tasks`
  rend le fichier MINCE (une tâche = 5 lignes `run_item_task` + trou de glu
  `NotImplementedError` marqué) ; projecteur `_project_tasks` **CREATE-ONLY** : un tasks.py
  existant — même marqué — n'est JAMAIS comparé ni régénéré (ses trous ont pu être remplis
  par B ; le régénérer effacerait les corps). Vérifié : rendu converter compile, critères
  grille (crash guard, ETA) satisfaits sur le rendu, fidélité 10/10, harnais converter et
  reader CONFORMES. **Le juge COMPLET de ce gabarit est le pilote B** (générer transcriber :
  gabarit → trous → LLM → harnais). A2 est CLOS ; adopteurs task_skeleton suivants au fil
  des chantiers d'app. **Harnais C : VERDICT CONFORME
  avec strip de 5 cibles dont urls.py** — le urls.py généré rend les 34 routes, grille 93 %
  identique, smoke identique, ré-extraction identique. Piège levé : les system checks Django
  chargent l'URLconf racine au démarrage de toute commande → `requires_system_checks = []`
  sur le harnais (la phase apply démarre urls.py strippé).

**Palier `prompts` → PROMPT_TARGETS** : variante ENTRÉE-VALEUR du moteur (l'entrée du registre
EST la liste `targets`, pas un dict de champs) — bornes par AST (lineno/end_lineno, robustes aux
3 idiomes : mono-ligne, fermeture main `    ],`, continuation pprint générée). Seul `targets` se
projette ; `skills` = noms de fichiers (rapport, trou #17) ; une entrée main (commentaires
d'intention) n'est JAMAIS régénérée. Vérifié : noop sur les 3 apps à targets (anonymizer,
composer, imager), create composer → égalité profonde, idempotence, réversibilité ciblée
(seule l'entrée générée serait retirée), roundtrip **7/N** (apps avec modes+prompts).

**Palier `modes` → APP_MODES** : la facette EST l'entrée (littéral profond domains→modes→
inputs/settings) ; comparaison en égalité PROFONDE (ordre des clés indifférent, ordre des LISTES
significatif), rendu pprint sur entrée générée, chirurgie REFUSÉE sur entrée main (multi-ligne
par nature — seule une entrée marquée se régénère). Vérifié : noop intact, create → égalité
profonde ré-extraite, idempotence, roundtrip **6/N** (5/N pour composer/describer/reader, sans
modes — N/A). Reste en code-gen (converter) : `params`, `inspector`, `processing`, `tool_api`
— cibles par-app (params.py, apps.py, urls/tasks/models), la marche suivante.

**Palier `studio` → GENERIC_APPS** : le moteur dict est GÉNÉRALISÉ (`_write_dict_fields`
paramétré par (chemin, assignation, rendu, ordre) — un seul moteur pour APP_CATALOG et
GENERIC_APPS). La facette studio est réduite au DÉCLARATIF (pointeur `params_module/params_attr`,
`auto_start`, `input_kwarg`/`fixed_kwargs`/`extra_params_spec`, rétrécissement `io_scope` + E/S
déclarées) ; les E/S dérivées des ports (`_io_derived`, §10.1) sont EXCLUES de l'extract comme de
la projection — même règle que la couleur. ⚠ Cette correction d'extract a RE-FORMÉ la facette des
10 manifestes (corpus régénéré au même commit) : l'ancienne facette recopiait les E/S effectives
sans distinguer dérivé/déclaré et perdait pointeur params + io_scope. Vérifié : diff studio
manifeste↔ré-extraction AUCUN après régénération, E/S re-dérivées à l'import, `studio_redundancy`
verdict `derived`, idempotence, roundtrip 10 apps **5/N projetables** fidélité OK.
Faire grandir `write_back_app` facette par facette, chaque incrément jugé par le diff
régénéré/existant (pilote de régénération : converter puis transcriber, acté 2026-08-11).

**Moteur commun APP_CATALOG** (branche `regen/converter`, bac à sable worktree) : les 3 facettes
code écrivent la MÊME entrée `APP_CATALOG` avec des champs DISJOINTS —
- `identity` → label/category/icon/url_name/description/input_extensions (`color` EXCLUE : dérivée
  par `_assign_derived_colors()`, l'écrire la figerait en override) ;
- `ports` → input_types/output_types par INVERSION de `studio_node_ports` (ordre = priorité §10.1,
  le port prompt redevient un `text` en queue ; ports `reference` ignorés — ils dérivent
  d'APP_MODES donc de la facette modes) ; comparaison en ESPACE DE FACETTE (`_io_sig`) pour ne pas
  fabriquer de fausses dérives sur la position du `text` ;
- `capabilities` → has_batch/batch_type/has_url_import/has_youtube, le DÉCLARATIF seul
  (`accepts_url` dérivé ; drapeaux mesurés exclus, cf. trou #16).

Contrats tenus (tous VÉRIFIÉS sur le pilote converter) : create = entrée générée marquée
`[manifest-gen app:<id>]` en position alphabétique / update = régénération entière si entrée
marquée (union des champs littéraux relus du FICHIER), chirurgie champ par champ si entrée main
(expression de constantes et multi-ligne REFUSÉES — jamais de mutilation) / noop ; garde
`compile()` avant toute écriture ; réversibilité marqueur-gated (une entrée main n'est JAMAIS
supprimée). ⚠ Vérité d'état lue dans le FICHIER (`ast.literal_eval`), pas dans le module importé
— en apply multi-facettes le module est périmé dès la 1re écriture. Mesuré : diff
identity/ports AUCUN, couleur re-dérivée identique, `studio_redundancy` verdict `derived`,
idempotence (triple noop), chirurgie main = 1 ligne (commentaires intacts), roundtrip 10 apps
**4/N projetables** fidélité OK. `PROJECTED_FACETS` (`builtin/app.py`) = registre des facettes
écrites ; `facet_report`/`codegen_required` le LISENT.

---

### §S2ter — Génération des RÉGLAGES (30-31/08) + relevés d'adoption re-mesurés (31/08)

> Bloc écrit à l'AUDIT du 31/08 : quatre commits de codegen (30-31/08) avaient leur
> consignation dans `PROJECT_STATUS` mais AUCUNE trace ici — la partie la plus dense de
> `views_gen`/`templates_gen` était invisible de la route. Détail d'exécution :
> `PROJECT_STATUS §PALIER 2026-08-31`.

**Ce que le générateur émet désormais pour les RÉGLAGES (constats Fabien 31/08, tout mesuré
sur la jumelle — batterie 11/11 sans skip) :**
- **Hôte UNIQUE du volet** `{app}PanelParams` (`d-none`), rendu au CHARGEMENT du même schéma
  que la modale (context `'panel'`) puis MONTRÉ à la sélection — `panelContainer`
  d'initFromSchema y applique les valeurs de la card. Deux hôtes du même schéma
  dupliqueraient les ids `wp-panel-*` : un hôte, deux moments.
- **Resolver d'options PARTAGÉ** (`resolveOptions`) entre hôte du volet, modale d'élément et
  modale de lot — deux resolvers émis séparément avaient déjà divergé. `formats` sans
  `media_type` → UNION des familles (registre commun `wama-params.js`).
- **Ouvreur de modale de LOT** : `WamaQueueActions.onBatchSettings` → `settingsModal`
  contexte `'batch'` (la brique accepte `context` depuis le 31/08), gaté par la route
  `batch_update` ET la présence de params de contexte batch. Valeurs vides à l'ouverture :
  un lot APPLIQUE ses réglages, il ne les stocke pas.
- **Cascade de réglages du DÉPÔT** dans l'upload généré : défauts APPLICABLES du schéma
  (`param_schema.applicable_defaults`, filtre `show_if` au vocabulaire du moteur JS) ←
  `user_settings` persistés (⚠ `defaults` définit les clés LUES) ← POST non vide,
  re-persisté. La nature détectée n'est jamais écrasée.
- **`gear_data` par brique commune** (`card_gear`, accepte objets Param ET dicts — le `{}`
  muet sur dicts était le ⚙ nu) + **chips générés** (`card_chips`, assiette `values` pour
  les réglages en JSON) + idiome `params_storage` DÉRIVÉ (colonnes ↔ conteneur `options`,
  aplati par `_decorer` — la card, le volet et la modale lisent CE que `update` écrit).
- **Cible `params` substituable** (7ᵉ) : `params.py` généré du manifeste au littéral
  (`params_gen`, constructeur partagé avec write_back).

**Relevés d'adoption RE-MESURÉS le 31/08 (balayage exhaustif des 10 apps — chiffres à ne
recopier NULLE PART, re-mesurer)** :
- `WamaQueueActions.onSettings` (déclencheur) **10/10** · `WamaParams.settingsModal` (cycle
  complet) **2/10** — anonymizer, imager. ⚠ C'est la confusion déclencheur/cycle qui a
  rendu fausses TOUTES les tables précédentes de ce doc.
- `context:'batch'` **10/10** · chips **10/10** (11 décorateurs `_decorate_*`, 6 noms — le
  codegen génère un `_decorer` CONCURRENT : candidat brique) · `gear_data` **10/10** ·
  `initFromSchema`+`panelContainer` **10/10** · `reconcile_orphaned_running` **10/10**
  (bloc quasi identique — candidat brique) · `register_batch_sync` **10/10**.
- **`WamaImport` : 10/10 dans le parc réel depuis le 2026-09-08** (transcriber, converter,
  describer, synthesizer, enhancer image ET audio, reader, anonymizer, composer, imager ×2
  domaines, avatarizer) — **plus aucune boucle d'import propre à une app** ; l'import par URL
  passe par le formalisme de lot commun dans les 10 ; **`_app_scripts.html` : 0/10** (✅ **10/10 le 2026-10-03**, `§11 #25`) — jusque-là ces deux briques ne vivaient que dans le gabarit
  généré et le banc. Une app
  générée et une app à la main ne chargent pas leur JS ni n'importent leurs fichiers par le
  même chemin : toute doc qui décrit la chaîne générée comme « la » voie décrit un parc de
  zéro app. ~~Le transcriber charge `wama-import.js` par une balise DIRECTE dans son gabarit (pas
  par `_app_scripts.html`, qui rechargerait `wama-global-progress.js` déjà inclus)~~ *(depuis le
  2026-10-03, par `_app_scripts.html` comme les neuf autres — §11 #25 ;
  `transcriber/index.html:104`, `common/_app_scripts.html:48`)* — l'adoption
  se mesure désormais par le critère **`import_front`** (F2, jonction `import_front`).
- **`_is_app_owned` (propriété des fichiers) : 1/10** — le converter SEUL protège les
  fichiers utilisateur seulement référencés ; l'avatarizer fait l'OPPOSÉ (rattachement par
  référence voulu). ⚠ **Arbitrage de PLATEFORME non pris** : se caler sur la majorité
  généraliserait la suppression de fichiers utilisateur ; se caler sur le converter sans le
  dire casserait la galerie avatarizer. À trancher AVANT de dériver la suppression dans le
  gabarit.
  ✅ **Tranché le 2026-09-22** : la règle du converter devient commune (`queue_duplication.owns_file`
  `:53`, appelée par `safe_delete_file` / `release_card_files` pour tout le parc ; `_is_app_owned`
  retiré, `converter/views.py:44-48`).
- **Le graphe transverse app→app n'est déclaré nulle part** : `common/` importe 6 apps
  médias, `inline_convert` (converter) sert 5 apps, `speakers` (transcriber) sert
  `document_export`/`llm_utils`, `voice_refs` (jadis `synthesizer/utils/voice_utils`, porté au commun le 2026-09-12) sert l'avatarizer et
  `voice_options`, `UserSettings` (anonymizer) sert la page de profil. **Régénérer une app
  sans ce graphe rompt ces arêtes en silence** — à déclarer (candidat : `requires`
  inter-apps au manifeste).

### Portage F2 — `WamaImport` dans les 10 apps : INVENTAIRE MESURÉ avant de câbler (2026-09-05)

> Question de Fabien : *« revérifier en profondeur cette affirmation qu'aucune app n'est
> câblée dessus à part les jumelles ; ça voudrait dire que la grille n'en tient pas
> compte ? »*. Les deux, vérifiées :
> - **`WamaImport(` n'est instancié que par `templates_gen.py:553`** (grep exhaustif hors
>   staticfiles) ; `_app_scripts.html` (qui charge `wama-import.js`) n'est inclus que par le
>   gabarit généré ; sur `/imager/`, `/avatarizer/`, `/converter/` : `typeof WamaImport ===
>   'undefined'` (mesuré au navigateur). **0/10, confirmé.**
> - **La grille ne mesure PAS l'adoption de `WamaImport`.** Le critère `import_wired` (F2)
>   accepte comme « voie chargée » le JS PROPRE de l'app (`static(_v) '<app>/js/'`,
>   `conformity_checker.py:845-846`) — il est vert **10/10** avec, pour preuve, chaque fois
>   `<app>/templates/<app>/base.html:NNN` et jamais `wama-import.js`. Il mesure « un dépôt
>   non inerte », ce qui est sa prétention ; il ne dit rien de la brique. Un critère
>   d'ADOPTION (`wama_import`) serait à écrire — avec sa nuance « attache » (3 apps ne postent
>   jamais fichier par fichier, cf. ci-dessous).

**Et la brique elle-même n'était PAS ce qu'on a décidé** : jusqu'au 05/09 sa zone de dépôt ne
lisait que `dataTransfer.files` — **un DOSSIER déposé n'était pas traversé** (aucun
`WamaFolderImport.collect`, grep = 0), alors que 8 apps en place le font chacune dans leur
handler, et que le câblage de l'`<input webkitdirectory>` vivait dans le gabarit GÉNÉRÉ, hors
brique. Câbler le parc dessus tel quel aurait **régressé le drop de dossier de 8 apps**.
Corrigé le 05/09 (`wama-import.js` : `collect` sur le drop, `folderInputId` déclaré) ;
mesuré : `converter_01.folder_import` ✓ par la brique seule.

**1ʳᵉ adoption par une app EN PLACE — transcriber, 2026-09-07** (règle Fabien : rien ne
bascule si un geste tombe ; app d'origine, pas de jumelle). Ce qui a été fait, et ce que ça a
appris :
- `index.js` ne DÉCLARE plus que ses spécificités : `extraFields` (paramètres du volet postés
  avec chaque dépôt), `consolidateField:'ids'` (la vue est la fabrique commune, qui lit JSON
  comme champ répété), `folderInputId`. **~90 lignes de boucle maison retirées** (upload
  séquentiel, drop, sélecteur de dossier) ; le bouton « parcourir » qu'elle câblait n'existait
  dans aucun gabarit depuis la card commune.
- **La brique ne posait qu'une classe de survol (`dragover`)** ; la card v3 commune stylise
  `.drop-zone.drag-over` (`app_modern.css`) — le transcriber aurait perdu son surlignage, une
  régression que les 5 gestes ne mesurent pas. La brique pose désormais les deux.
- Preuve : 5 gestes **5/5 avant, 13/13 après** (toute la famille `transcriber.` hors GPU, après
  `kill -HUP`) ; smoke navigateur 0 erreur JS, fichier servi parsé, `window._import` instancié,
  les 3 entrées marquées `wamaImportBound`. ⚠ `wama.transcriber` n'a **aucun** module de tests
  unitaires : son filet est entièrement nocturne + smoke.
- Le contrôle de jonction a réclamé son critère : **`import_front`** (F2, `mecanisme=
  'import_front'`), gate commun `_card_entree_rendue` avec `import_wired` → grille à **89**
  critères ; 9 apps passent ROUGE dessus, c'est la mesure attendue de « 1/10 ».

**2ᵉ adoption — converter, 2026-09-07 (soir)** : `beforeFile` porte le refus AVANT envoi de
l'ancien `uploadFile` (format non supporté, aucun format de sortie) ET la détection de type qui
pilote le volet — posée quand le type CHANGE, alors que l'ancienne boucle re-rendait le volet à
chaque dépôt (ce qui effaçait les « défauts des prochains dépôts » que l'utilisateur venait de
régler) ; `extraFields` = `output_format` + réglages posés ; `consolidateField:'job_ids'`.
Différence assumée : un fichier SEUL n'est plus consolidé par le front (la brique consolide à
partir de 2) — `_auto_wrap_orphans` l'enveloppe au reload, même état à l'écran. Mesuré : 5 gestes
4/5 + 1 skip (garde anti-bouclage de `url_import`, identique avant/après), famille `converter.`
**13/14 + le même skip** dont `processing` et `batch_processing` ; smoke 0 erreur JS ; 77 tests
(converter, import_wired, codegen_templates, sandbox_coherence) OK ; grille converter **100 %**.
*(2026-10-16 : `consolidateField:'job_ids'` est retiré — la `consolidate` du converter est celle de
la fabrique commune, qui lit `ids`, et range à l'arrivée par `consolidate_arrival` ; `REMOVAL_LEDGER
R134`. Le `field=` d'`ids_from_request` évoqué plus bas, resté sans appelant, est retiré le
2026-10-17 avec l'alias `_ids_de_la_requete`.)*

**3ᵉ adoption — describer, 2026-09-07 (soir)** : `extraFields` = les 3 réglages du volet ;
`afterImport` porte la BIFURCATION de l'app (1 élément → card rendue serveur insérée sans reload,
N → reload après la consolidation par nature) — c'est l'évolution 7 de la brique, utilisée pour la
1ʳᵉ fois par une app en place. **La branche « drop depuis le FileManager » est RETIRÉE** : le type
MIME `application/x-wama-file` qu'elle lisait n'est émis nulle part, et un glisser jstree
(vakata) ne produit aucun `drop` natif — il est pris par le canal GLOBAL de `filemanager.js`
(`dnd_stop.vakata`, import serveur pour toute card « crée », `MEDIA_STORAGE_TIERING §8.6 D5`).
Elle ne pouvait jouer que sur un TEXTE glissé contenant « / » (un chemin déposé à la main, sans
garde). Le synthesizer porte la même branche → même verdict. Mesuré : 5/5 avant, famille
`describer.` **12/12** après, smoke 0 erreur JS. ⚠ `wama.describer` n'a pas non plus de tests
unitaires (`Ran 0 tests`) — même dette que le transcriber.

**4ᵉ et 5ᵉ adoptions — synthesizer et enhancer-IMAGE, 2026-09-07 (soir)** : `batchScope:'each'`
(lot testé sur CHAQUE fichier — l'évolution 6 servait pour la 1ʳᵉ fois) ; synthesizer :
`extraFields` = réglages du volet + champs Higgs, par le lecteur `v(id, défaut)` du lot (l'ancien
`uploadFile` lisait `#tts_model` SANS garde) ; enhancer : `afterImport` = 1 → `appendRow` (card
rendue serveur), N → reload — la voie AUDIO (`audio-enhancer.js`, lot maison) reste hors brique.

⚠⚠ **CE QUE LA 4ᵉ ADOPTION A CASSÉ, ET CE QUI L'A VU** : `synthesizer.queue_dnd` et
`batch_actions`, verts à 16:40, sont passés SKIP après le câblage (« deux dépôts n'ont créé
aucun LOT »). Sonde réseau sur un dépôt de 2 fichiers : `POST /synthesizer/consolidate/` → **500**,
`RawPostDataException`. La brique poste la consolidation en **multipart** ; le middleware CSRF lit
`request.POST` sur tout POST (flux consommé) ; la vue lisait ensuite `request.body`, et son
`except (ValueError, TypeError)` ne rattrape pas cette exception. **Le lecteur commun
`_ids_de_la_requete` (fabrique `queue_manipulation`, 22/08) documentait EXACTEMENT ce défaut** —
mais **cinq vues `consolidate` propres aux apps** (describer, synthesizer, enhancer ×2,
anonymizer) gardaient le `try/except` d'origine, invisibles tant que leur front postait du JSON.
Le describer était déjà cassé de la même façon (traceback dans `django-errors.log` pendant sa
famille — son `queue_dnd` avait passé par le REPLI « fichier de lot »). Correctif : lecteur rendu
PUBLIC (`ids_from_request`, anglais parce qu'importé ; `field=` pour le `job_ids` du converter),
adopté par les **six** vues (converter compris : son `except Exception` l'attrapait par chance) ;
`tests_queue_dnd.LecteurDIdsSurMultipartTest` rejoue la forme exacte (`RequestFactory`
multipart + `request.POST` touché comme le middleware) sur les six et interdit `request.body`
dans leur CODE. Après HUP : synthesizer **12/13** (+ `batch_import`, dont la vue
`batch_template` levait `NameError: HttpResponse` depuis mars — import manquant, ajouté),
enhancer **11/12** (skip anti-bouclage inchangé). *Une garde se pose avec ses JUMEAUX* — 2ᵉ
occurrence mesurée ; et **un test qui ne reproduit pas le middleware atteste du code cassé**.

**6ᵉ adoption — reader, 2026-09-07 (soir)** : `multiple:true` (N fichiers en UNE requête, champ
`files`, le SERVEUR groupe → pas de `consolidateUrl`) et réponse `{created:[…], multi}` — les
évolutions 1 et 2 de la brique, écrites POUR lui le 05/09, servent pour la 1ʳᵉ fois ;
`afterImport` = `multi` → reload, sinon `upsertCard` par élément. **La garde « un clic sur un
lien de la zone n'ouvre pas le sélecteur »** (gabarit de lot, lien « importer un dossier »), que
seul le reader avait, est passée DANS la brique : les 5 apps déjà portées en héritent — vérifié
par le geste `.import` de tout le parc après HUP (toutes vertes). Mesuré : 4/5 + skip déclaré
avant, famille `reader.` **11/12** après, smoke 0 erreur JS, 21 tests OK, grille 96 %.

**7ᵉ adoption — anonymizer, 2026-09-07 (nuit)** : jQuery-file-upload n'a plus de consommateur
(3 `<script>` retirés du gabarit ; ⚠ `common/app_base.html:8-10` le charge encore pour rien —
retrait à consigner au `REMOVAL_LEDGER`). Ce que l'inventaire annonçait « ❌ réponse liste + hooks
de progression » a coûté **deux évolutions de brique** et **deux rouges élucidés** :
- **évolution 8 — progression d'envoi** : `fetch` ne dit rien d'un envoi en cours, seul
  `XMLHttpRequest.upload` le fait. ⚠ **Rectifié le 08/09 (question Fabien : « pourquoi une
  spécificité anonymizer ? on uniformise »)** : la 1ʳᵉ version passait par XHR seulement quand
  l'app déclarait `onProgress`, et seul l'anonymizer le faisait — pour garder SA modale. Six apps
  restaient muettes pendant l'envoi. Désormais **la brique envoie TOUJOURS par XHR et affiche
  elle-même une barre commune dans la zone de dépôt** (classes `wama-progress-track/fill` des
  cards, `app_modern.css` chargé par `base.html`, libellé « Envoi i/N · fichier · pct % »),
  retirée à la fin de l'envoi, ids créés ou non. Aucune app n'écrit de markup ; `onProgress` /
  `onSettled` restent des hooks de REMPLACEMENT, qu'aucune app n'utilise.
- **L'import par URL n'est pas propre aux apps non plus** (Fabien, 08/09 : « c'est juste que le
  portage n'était pas terminé ») : l'anonymizer était la SEULE app à poster `media_url` à sa vue
  d'upload par un `$.ajax` maison (téléchargement À L'IMPORT, modale bloquante). Porté sur le
  formalisme commun des 6 autres — `WamaApp.initUrlImport` + `ingestText` : l'URL = un lot d'une
  ligne, stockée en `source_url` par `batch_create` (`WAMA_INGEST` sur `Media`) et téléchargée AU
  LANCEMENT par `ensure_local_input`. La modale `#modal-progress` n'a plus aucun consommateur :
  retirée du gabarit. Mesuré : famille `anonymizer.` **12/12**, `url_import` passe de SKIP (garde
  anti-bouclage sur le téléchargement à l'import) à **OK** (élément créé, résolution différée).

**8ᵉ adoption — composer, 2026-09-08 : le mode ATTACHE (évolution 5), déclaratif.** Fabien :
« Composer prend un prompt, un fichier batch, un audio de référence. Tout est dans les registres,
une app déclare tout ce qui la concerne. » Lu : `input_types=('prompt',)`, `input_extensions` =
formats de LOT, slot `reference_melody` (`#melodyInput`, `accept='audio/*'`, apparié par
`WamaInputMatch`). Donc un dépôt sur sa zone : lot si texte, mélodie de référence si audio, refus
sinon. La brique le fait DÉCLARATIVEMENT : `attach: ['melodyInput']` = les inputs candidats, le
fichier va au premier dont l'attribut `accept` l'admet (`WamaApp.injectFiles`, le `change` réveille
`WamaInputMatch` qui pose sa chip) ; sans `uploadUrl`, ce qui n'est ni lot ni attachable est
REFUSÉ à l'écran — avant, **avalé sans trace** (`batch-import.js:256`). La card déclare
`depot_cree=False`. ⚠ La brique batch ne câble plus la zone (`dropZoneId` retiré de son config) :
deux briques sur une zone = deux écouteurs, deux aperçus. Mesuré (sonde) : WAV → `melodyInput`
1 fichier + chip ; PNG → toast « Fichier non attendu ici » ; TXT → barre de lot (1) ; 0 card créée,
0 erreur ; famille `composer.` inchangée (6/12 + 6 skips déclarés). ⚠ « À faire avec la card v4 »
disait l'inventaire : la v4 ne câble pas la dropzone, l'attache est bien l'affaire de la brique.

**enhancer-AUDIO, 2026-09-08 : « il n'y a rien de maison, c'est encore du portage » (Fabien).**
La voie audio recopiait la barre de lot commune (`_audio_batch_bar.html`, 44 lignes) ET sa
logique (10 fonctions) parce que `WamaBatchImport` ne savait rendre qu'UN jeu d'ids par page, et
la page enhancer porte deux voies. Deux évolutions de brique : `WamaBatchImport({idBase})`
(`audioBatch…`) et `common/batch_detect_bar.html` paramétré (`bid`, `label`) — le gabarit audio
devient une inclusion de 2 lignes avec sa couleur. `audio-enhancer.js` : `WamaImport` +
`WamaBatchImport` avec les endpoints audio (mêmes contrats `items/count/warnings`, `batch_id`),
`beforeFile` = le filtre d'extensions audio d'avant. Mesuré (sonde) : WAV → card audio rendue
serveur ; PNG → refus ; TXT → barre AUDIO ouverte (2) pendant que la barre image reste fermée ;
0 erreur ; 73 tests OK.

**imager (×2 domaines) et avatarizer, 2026-09-08 — le portage est TERMINÉ (10/10).** Lu dans
leurs cards (déclarées `depot_cree=False`) : imager = slot `imgRefInput` / `vidRefInput`
(`accept='image/*'`), lot `.txt/.csv` côté image — **ET côté vidéo depuis le 08/09** (Fabien :
« je ne vois pas de raison de ne pas permettre de fichier batch dans le domaine vidéo », lots
vidéo prévus depuis le studio) : la card vidéo déclare sa barre (`show_batch_bar` + `batch_bid=
'vidBatch'`, passés par `_new_item_card` au partial commun), une 2ᵉ instance
`WamaBatchImport({idBase:'vidBatch'})` poste `domain:'video'` + réglages du volet vidéo, et
`handle_file2img` — qui écrivait `txt2img`/`domain='image'` EN DUR — lit le domaine déclaré
(`txt2vid`, lot vidéo, durée/fps/résolution ; sans déclaration = image, comme avant).
Tests `imager/tests.py` (module vide jusque-là) ; sonde : fichier de prompts sur la card vidéo
→ barre `vidBatch…` (2) pendant que la barre image reste fermée, « Ajouter » → lot **video** de
2 `txt2vid`. ⚠ La veille j'avais écrit « l'imager n'a jamais eu deux barres, donc rien à
changer » en confrontant code et doc — les deux disaient la même chose, et c'était le BESOIN
qui manquait, pas la cohérence. Le studio postera `domain='video'` au même endpoint ; avatarizer = `audio_input`
(`accept='.wav,.mp3,.ogg,.flac'`) qui est À LA FOIS le sélecteur de la dropzone et le slot audio.
Deux compléments de brique : (a) **attache sur soi-même** — quand l'input de la zone est le port,
le fichier y RESTE (pas de ré-injection, pas de vidage) ; (b) **`afterAttach(input, file)`** —
l'app pose son état APRÈS la détection de lot (imager : `matcher.refresh()` ; avatarizer :
`retenirAudio` remplace `handleAudioFile`). `routeFile` (imager) et le câblage maison de
l'avatarizer sont retirés. ⚠ Piège mesuré : `_batchImport` naît dans un `DOMContentLoaded` du
gabarit enregistré APRÈS celui de `input_card.js` → référence PARESSEUSE, sinon un fichier de
prompts était refusé comme « non attendu ». **Enhancer-image, import par URL** : même reste que
l'anonymizer (`media_url` à la vue d'upload, téléchargement à l'import) → `initUrlImport` +
`ingestText`. Mesuré (sonde) : imager PNG → slot + chip, WAV → refus, TXT → barre de lot (2) ;
avatarizer WAV → slot + badge, PNG → refus ; 0 card créée, 0 erreur JS ; familles `imager.`
**7/12 + 5 skips déclarés**, `avatarizer.` **6/12 + 6 skips déclarés** (dépôt « attache » = pas de
scénario de dépôt-qui-crée), `enhancer.` **12/12** (`url_import` passe de SKIP à OK), 0 échec ;
15 tests OK. ⚠ **Défaut d'INSTRUMENT trouvé par le 10ᵉ portage** : `import_front` restait ROUGE
sur l'avatarizer parce que `_sans_commentaires` (grille) retirait les blocs `/* */` AVANT les
lignes `//` — un commentaire de ligne citant `text/*` ouvrait un faux bloc qui avalait 100 lignes
de code, l'instanciation avec. Ordre inversé + test (`tests_import_wired`). *Un instrument qui
rate des correspondances est pire qu'aucun instrument : il rend un verdict.*
  Mesuré (sonde `MutationObserver` persistée à travers le reload) : la barre apparaît puis
  disparaît sur transcriber, anonymizer, converter, 0 erreur JS ;
- **la forme `{media:{id}}`** : l'endpoint répond `media` (objet) pour UN fichier et `added[]`
  pour plusieurs — la brique ne lisait que les listes → `ids` vide, pas de reload, aucune card
  (`anonymizer.import` ✗ « 200 mais aucun élément n'apparaît »). Ajoutée au lecteur tolérant ;
- **Bootstrap ignore un `hide()` pendant l'animation d'ouverture** : un envoi court finissait
  avant les 150 ms de fondu, la modale restait ouverte et interceptait tous les clics (5 scénarios
  en erreur « #modal-progress intercepts pointer events »). jQuery-file-upload ne l'avait jamais
  montré (son `stop` arrivait après). Fermeture différée à `shown.bs.modal` si besoin.
Mesuré : 4/5 + skip anti-bouclage avant ; famille `anonymizer.` **11/12** + le même skip après ;
parc `.import` 0 échec ; smoke 0 erreur JS. La consolidation passe par `anonymizer:consolidate`
(URL déclarée dans la config, elle était EN DUR dans `upload.js`) — vue déjà corrigée le même soir
(lecteur commun). *Une brique adoptée par une app en place révèle ce que les jumelles ne voyaient
pas : ici, deux formes de réponse et une course d'animation.*

**Inventaire par app** (balayage exhaustif des JS d'import, ancres vérifiées sur reader et
anonymizer) — ce que chaque app fait AUJOURD'HUI que la brique ne sait pas faire :

| app | champ POST / réponse | consolidation | lot | après import | ce qui BLOQUE le câblage naïf | verdict |
|---|---|---|---|---|---|---|
| **transcriber** | `file` / `id` | JSON `ids` | si 1 fichier | reload | `_appendPanelParams` → `extraFields` | ✅ câblable (le plus proche du gabarit) |
| **converter** | `file` / `id` | FormData **`job_ids`** | oui (instance `_converterBatchImport`) | reload ×1 | **refus AVANT envoi** (extension, format de sortie obligatoire, `converter.js:171-177`) | ⚠ `consolidateField:'job_ids'` + un hook `beforeFile` |
| **describer** | `file` / `id` | JSON `ids` | si 1 | **1 → insertion DOM, N → reload** | drop FileManager propre (`:71-77`) | ⚠ `afterImport` doit reproduire la bifurcation |
| **enhancer** (image) | `file` / `id` | JSON `ids` | **par fichier** dans la boucle | `appendRow` ; reload si N | politique de lot ≠ brique (« si 1 seul ») | ⚠ option `batchScope` |
| **enhancer** (audio) | `file` / `id` | JSON `ids` | **détection MAISON** (`AUDIO_BATCH_EXTS`, `batch_file`, `#audioBatchDetectBar`) | `appendAudioRow` | filtre d'extension bloquant + lot hors `WamaBatchImport` ; **2 voies sur la même page** | ❌ sans évolution |
| **synthesizer** | `file` / `id` | JSON `ids` | par fichier, instance **locale** | reload | voies FileManager (`server_path`, `confirm()`) | ⚠ exposer `_batchImport` |
| **reader** | **`files` × N en UNE requête** / `{created:[…], multi}` (`views.py:291,351`) | **aucune** (le serveur groupe) | si 1 | `multi` → reload, sinon `upsertCard` | la brique = 1 POST par fichier et un id **scalaire** | ❌ **multi-upload + réponse liste** |
| **anonymizer** | `file` (jQuery-file-upload) / **`added[]`** (`views.py:112`) | JSON, **débouncée**, URL en dur | oui | reload | modale de progression `#modal-progress`, réponse liste | ❌ **réponse liste + hooks de progression** — câblage naïf = page **inerte et muette** (`identifiant()` rend `null` → `ids` vide → sortie silencieuse, `wama-import.js:113` au 05/09 ; `identifiant` `:223`, `identifiants` `:239` au 2026-10-31) |
| **imager** | **aucun upload** — `routeFile` (`.txt/.csv` → lot, image → slot référence, sinon toast) | — | oui | reload après Générer | dépôt = **ATTACHE** au formulaire | ❌ **mode `attach`** |
| **avatarizer** | **aucun upload** — `handleAudioFile` (whitelist MIME, aperçu) | — (route existe, jamais appelée) | oui | insertion DOM | dépôt = **ATTACHE** | ❌ **mode `attach`** |
| **composer** | **aucun upload, aucun handler** : la zone n'est câblée que par `WamaBatchImport.hookDropZone` | — | oui (hook) | — | 🔴 **un fichier NON-lot déposé est AVALÉ SANS TRACE** (`batch-import.js:256` : « let the app deal with it » — personne) | ⚠ **gain net** dès qu'une vue `upload` existe |

**Ce que la brique doit GAGNER avant de couvrir le parc** (par ordre de rendement) —
**5 des 7 LIVRÉES le 05/09 soir**, défauts inchangés (le gabarit généré se comporte comme
avant), contrat vérifié en navigateur avec le réseau intercepté (aucune card créée) :
1. ✅ **réponse LISTE** (`{ids}` / `created[]` / `added[]` / `items[]`, éléments objets ou
   scalaires) — mesuré : `created:[{id:11},{id:12}]` → `ids=[11,12]` ; `added:[{id:3}]` → `[3]` ;
2. ✅ **`multiple: true`** — N fichiers en UNE requête, champ `files` répété — mesuré : 2
   fichiers → **1 POST** à 2 champs, `afterImport` reçoit 1 réponse ;
3. ✅ **`beforeFile(file) → false`** écarte AVANT l'envoi — mesuré : 3 fichiers, le 2ᵉ refusé →
   2 POST puis la consolidation ;
4. ✅ **drop de DOSSIER + `folderInputId`** — `converter_01.folder_import` ✓ par la brique ;
5. ~~⏳~~ ✅ **mode `attach`** — livré le 2026-09-08 (composer, imager, avatarizer ; options `attach`,
   `afterAttach`, `wama-import.js:34-36`, `:149`, `:345` ; statut corrigé le 2026-10-31) — le fichier va dans un `<input>` cible, pas vers `uploadUrl` (imager,
   avatarizer, mélodie du composer) : 3 apps sur 10 ne postent jamais fichier par fichier.
   ⚠ C'est le même mouvement que `WamaApp.injectFiles` (drag depuis l'explorateur) — une seule
   mécanique, deux entrées. **À faire avec la card v4** (c'est sa modalité « attache ») ;
6. ✅ **`batchScope: 'single' | 'each'`** — mesuré : `each` sur `[lot.txt, a.txt]` → le lot sort,
   1 POST pour `a.txt` ;
7. ✅ **`afterImport(ids, reponses)`** — les réponses brutes accompagnent les ids.

🔴 **Règle de câblage (Fabien, 05/09) : rien ne bascule si un geste tombe.** La brique couvre
d'abord chaque comportement existant ; chaque app bascule ensuite UNE par UNE, prouvée par ses
5 gestes nocturnes AVANT et APRÈS. La brique est liée à des **ids** (`dropZoneId`,
`fileInputId`, `folderInputId`) et à `data-wama-depot`, pas à une version de card : une v4 qui
garde ces ids se branche sans changer une ligne de JS — c'est ce qui rend le portage et la v4
indépendants.

**Ordre de câblage proposé** (du sûr au risqué) : transcriber → converter → describer →
synthesizer → enhancer-image → composer (vue `upload` à créer, gain net) → reader (2 et 1) →
anonymizer (1 + progression) → enhancer-audio (lot maison) → imager / avatarizer (5).
Chaque câblage se prouve par les gestes nocturnes `<app>.import` · `batch_import` · `url_import`
· `folder_import` · `send_to` — ⚠ après `kill -HUP` du maître gunicorn (§28), sinon le parc
mixte de workers rend un verdict au hasard.

---

### §10.4 — Marche D (APRÈS B) — CAPACITÉS HÉRITÉES : l'app agrège, le studio est aussi une bibliothèque

> **ACTÉ avec Fabien le 2026-08-12 (5ᵉ session) — chantier NON démarré, séquencé APRÈS la
> marche B** (il en bénéficie : harnais et gabarits jugeront les shims comme le reste ; le
> construire avant serait de la généralisation par anticipation). Cadre : WAMA = **agrégateur
> de capacités** (vision Fabien) — l'homogénéité vient de capacités déclarées et composées,
> pas d'apps qui recopient les capacités des autres.

**La doctrine des trois espèces de chaînage** (classement par PROPRIÉTAIRE, pas par
complexité d'app — c'est elle qui lève l'incohérence « tout chaînage = studio ») :

| Espèce | Définition | Exemple | Domicile |
|---|---|---|---|
| **Agrément** | étape optionnelle qui ne change pas l'identité de l'app | denoise avant transcription | case à cocher DANS l'app, capacité HÉRITÉE d'ailleurs — *précisé le 2026-09-15 : = un process `optional` du pipeline de la card, avec sa propre ligne d'exécution (§10.6)* |
| **Métier** | la chaîne EST l'identité de l'app (UI dédiée) | transcription → diarisation → vérification → correction | dans l'app (l'éditeur de correction ne sera jamais un nœud studio) — *précisé le 2026-09-15 : « dans l'app » = DÉCLARÉE par l'app (process `required`/`optional` de son pipeline) et EXÉCUTÉE par le moteur commun ; seule la page d'édition reste propre à l'app (§10.6)* |
| **Production** | assemblage inter-apps, topologie variable, choix utilisateur | TTS → avatar | studio — *composition de pipelines (§10.6)*. ~~précédent avatarizer : mode TTS RETIRÉ de l'app, le studio chaîne~~ (corrigé le 2026-09-15 : **périmé depuis le 2026-08-28** — TTS→avatar est redevenu un workflow DÉRIVÉ dans l'app, `MODES_QUEUE_UX.md:93-100` ; la composition studio reste valable pour l'orchestration visible) |

**Le mécanisme — déclarer, pas coder** (presque toute la tuyauterie existe) :
1. **Capacités canoniques côté APPS** : le vocabulaire indexé sur la TÂCHE existe côté modèles
   (98 modèles en capacités canoniques) — le porter au niveau app : l'enhancer FOURNIT
   `denoise_audio`, le synthesizer `tts`… (`provides`).
2. **Arête `uses` au manifeste** : nouvelle espèce d'arête à côté de `requires` —
   `uses: {capability: denoise_audio, when: pre_input, optional: true}`. L'UI (case à cocher)
   s'auto-génère de la déclaration, métadonnée-driven comme le reste. Formalisme : SPEC §7.5.
3. **Réalisation par le PIVOT EXISTANT** : une capacité héritée = micro-pipeline (2 nœuds)
   exécuté par `launch_graph`/`execute_tool` — **le studio comme BIBLIOTHÈQUE, pas comme UI**.
   Aucun nouveau moteur (rappel : pas de Ray/Slurm — gouverneur + Celery).
   *Précisé le 2026-09-15 (§10.6) : ce n'est plus « un micro-pipeline studio de 2 nœuds » mais un
   **process `optional` inséré dans le pipeline de la card**, dont le nœud est le pipeline (ou le
   process) de l'app fournisseuse, exécuté par le **moteur commun** — qui réunit l'exécuteur du
   studio, le squelette de tâche et le suivi de passes. « Aucun nouveau moteur » reste vrai : on
   réunit, on n'en écrit pas un quatrième.*
4. **Articulation avec les hooks de triade (débat A4)** : le hook `pre_start` n'est PAS de la
   glu libre — c'est un **shim DÉRIVÉ de l'arête `uses`** (« appelle la capacité héritée »).
   Le 2ᵉ consommateur du vocabulaire de hooks est le système de capacités lui-même — ce qui
   lève l'objection n=1 qui avait fait assumer la triade transcriber en main.
5. **Interop wama-lab ↔ studio** : une `StudioPipeline` SAUVEGARDÉE référencée par une app
   comme capacité composite (construire dans le studio → enregistrer → intégrer dans l'app).
   Le maillon = **write-back du kind `pipeline`** (extract existe, projection à faire).
   *Précisé le 2026-09-15 : l'extract lit DEUX sources (canvas `StudioPipeline` ET registres de
   code, `register_pipeline_source`, cam_analyzer depuis le 2026-09-09) ; ce qui manque pour
   composer est aussi le **type de nœud `pipeline`** (§10.6 3.1).*

**Pilote désigné** : `preprocess_audio` du transcriber → capacité `denoise_audio` héritée de
l'enhancer. ⚠ PAS gratuit : le preprocessing fenêtré disque→disque a été construit contre un
OOM vécu ; le passage par la capacité change l'ordonnancement VRAM (gouverneur), l'ETA et
ajoute un intermédiaire — **A/B OBJECTIF obligatoire** (qualité + VRAM + durée), jamais au jugé.
*2026-10-21 (relevé le 2026-10-31) : l'agrément existe comme process `optional` `denoise` du
pipeline du transcriber (§10.6 4.6, `transcriber/function_specs.py:215-218`, interrupteur
`preprocess_audio`), modèle `enhancer:deepfilternet` tiré par la porte commune
`backend_for_key` (`transcriber/utils/audio_preprocessor.py:57-60`) ; l'arête `uses` / `provides`
au manifeste reste ⏳ (aucune occurrence dans `wama/common/manifests`).*

**Portage wama-lab (séquence actée, du plus outillé au moins formalisé)** :
① modèles → catalogue `AIModel` + manifestes `model` (write-back + export corpus : FAITS) ;
② fonctions mathématiques → kind `function` (write-back `UserFunction` : FAIT ; vision
« fonction = card » du monde DATA) ; ③ pipelines → kind `pipeline` (write-back À FAIRE — LE
maillon de l'interop) ; ④ plugins de visualisation → monde DATA (dernier, le moins formalisé).

---

### §10.5 — « dépôt GitHub → app » : la CHAÎNE COMPLÈTE et son unique point d'arrêt (mesuré 2026-09-07)

> **Pourquoi cette section existe.** Deux sessions d'affilée ont *reproposé* de construire des
> briques **déjà écrites** (le tirage mécanique des faits depuis la source ; le choix « app
> existante vs nouvelle »). La cause n'est pas l'étourderie : les rôles sont documentés dans
> `PROSPECTION_PIPELINE.md` (producteurs de manifestes), la génération l'est ici (manifeste →
> code), et **nulle part la chaîne entière n'était écrite bout à bout**. Chacun voyait son
> tronçon et redécouvrait le reste. *Un maillon manquant se redécouvre ; une chaîne non écrite
> se réinvente.*

**Les six rôles `wama-dev-ai`, relevés dans le code — entrée → sortie** *(six au 2026-09-07 ; DIX
`run_*.py` au 2026-10-31 — les quatre dernières lignes, ajoutées ce jour-là, sont nées après)* :

| rôle | fichier | produit |
|---|---|---|
| `librarian` | `run_librarian.py` | manifeste **`library`** — depuis un dépôt GitHub (`--repo`) **ou** une distribution (`--dist`) : installée, sinon ce que PyPI en publie (2026-11-06, `role_utils.pypi_metadata`) |
| `scout` | `run_scout.py` | manifeste **`model`** — squelette **mécanique** (`squelette()`, « ZÉRO LLM ici ») puis jugement LLM |
| `model` | `run_model_manifest.py` | manifeste **`model`** — `composition.runtime.engine`, `capabilities` |
| `integrator` | `run_integrator.py` | **décision** : app EXISTANTE (vérifiée contre `APP_CATALOG`) vs `new_app` |
| `codegen` | `run_codegen.py` | **corps de glu** d'une tâche, depuis le manifeste COMPOSÉ |
| `audit` | `run_audit.py` | audit read-only |
| `backend` | `run_backend.py` | **module backend** d'un modèle installé dont le moteur n'a pas d'exécutant (marche B2, 2026-09-29) |
| `app` | `run_app_manifest.py` | manifeste **`app`** de départ (2026-10-15, cf. ci-dessous) |
| `repo_app` | `run_repo_app.py` | la chaîne `librarian` → `app` → bac à sable en une tâche (2026-10-15) |
| `task` | `run_task.py` | tâche de développement bornée : réponse citée, ou édits PROPOSÉS (levée du 2026-10-15) |

Tous suivent la même discipline bornée : matière mécanique → **un** appel Ollama → contrôles
mécaniques → `outputs/` en `PENDING_HUMAN_VALIDATION`, jamais d'auto-application.

**La chaîne, et où elle s'arrête** :

```
dépôt  →  librarian ──→ manifeste library ─┐
       →  scout / model ─→ manifeste model ─┤
                                            ├─→ integrator ─→ « new_app »
                                            │                     │
                                            │              ╳ [LE TROU] ╳
                                            │                     ↓
                                            └────────────→  manifeste `app`
                                                                  ↓
                                              7 générateurs (write_back_app) + bac à sable
                                                                  ↓
                                                       codegen (corps de glu)
```

**Le trou est unique et précis : rien ne produit le manifeste `app` lui-même.** `integrator`
s'arrête à `new_app` et renvoie ici ; `codegen` exige une app **déjà déclarée** (`--app
<app>`). Vérifié : aucun `run_app*.py`, aucun `prompts/app*.txt`, et `manifest_kind: 'app'`
n'est écrit que par `manifests/builtin/app.py` (l'extraction d'une app EXISTANTE).

> ✅ **OUTILLÉ le 2026-10-15 — décision de Fabien (levée progressive, `AGENTS.md §Collaboration
> wama-dev-ai`)**, après un échange où l'assistant a relayé ce trou et s'est arrêté à « écris le
> manifeste ». Le constat ci-dessus reste vrai jusqu'à cette date ; l'analyse des deux raisons
> plus bas aussi — un dépôt ne contient pas l'app. Ce qui change : la DÉCISION WAMA qu'est le
> manifeste est PROPOSÉE par un modèle de WAMA et JUGÉE par un humain, au lieu d'être écrite à
> la main.
> - **rôle `app`** (`wama-dev-ai/run_app_manifest.py`, consigne `prompts/app.txt`) : FORME tirée
>   de `manifests/app_drafts/writer.json` (le seul brouillon né de zéro), NATURE de l'app la plus
>   proche (`--like`, extraite), briques `requires` résolues, catalogue et vocabulaires fermés ;
>   enveloppe IMPOSÉE, `ingest.validate` ; une brique pas encore validée ni installée est
>   `pending_bricks`, pas une erreur. Sort `outputs/app_<clé>_<date>.json` + `.manifest.json` ;
> - **`dev_sandbox create manifest=…`** : la surface fait naître l'app DE ZÉRO, depuis un
>   brouillon de `manifests/app_drafts/` ou une sortie du rôle seulement ;
> - **rôle `repo_app`** (`run_repo_app.py`) : la chaîne entière en UNE tâche — `librarian` →
>   `app` → `app_sandbox create --from-manifest` → rechargement —, parce qu'une fin de tâche est
>   ANNONCÉE au fil sans relancer l'assistant (`gateway/core.py::_dev_job_follow_up` à l'écriture ;
>   depuis le 2026-10-18, brique commune passerelle + fil web `common/services/job_follow_ups.py`,
>   `dev_origin_conversation` `:75`) ;
> - ⚠ l'`integrator` ne juge que des manifestes `model` (`run_integrator.py`, refus du kind) : pour
>   un dépôt-LIBRAIRIE, le catalogue montré au rôle `app` et la recherche des décisions déjà prises
>   (skill de l'assistant `assistant-dev.md`) tiennent sa place.
> Restent humains : valider et installer la librairie (route `library`, `ROADMAP §16.7`), juger
> le brouillon et l'app née au bac à sable, la PROMOUVOIR. Gardes : `tests_dev_ai_app_role`.

**Et ce n'est pas un oubli — c'est une difficulté réelle, mesurée.** Deux raisons :

1. **Il n'y a pas de gabarit à hériter.** Sur les 10 manifestes d'app du corpus, les facettes
   `data`, `identity`, `modes`, `params`, `ports`, `processing`, `studio` et `tool_api` ont
   **10 valeurs distinctes sur 10 apps** ; `capabilities`, `inspector` et `models` 9 ; seul
   `access` descend à 4. Aucune convention réutilisable — l'idée « le nouveau manifeste hérite
   du boilerplate » est **fausse**, et elle a été testée avant d'être écartée.
2. **Un dépôt ne contient pas l'app.** Il porte une **capacité** (un modèle, une lib, un point
   d'entrée d'inférence). L'app — l'item de la file, ses entrées, son volet droit, ses modes —
   est une **décision WAMA**, absente du dépôt par nature. La formule « produire un manifeste
   d'app à partir d'un dépôt » demande donc de tirer d'une source une information qui n'y est
   pas : c'est ce qui la fait stagner, pas un manque d'outillage.

**Ce qui, en revanche, est DÉJÀ acquis et ne doit pas être réécrit** :
- le rassemblement mécanique des sources d'un dépôt GitHub — `run_librarian.sources_repo()`
  (README + `pyproject.toml`/`setup.py`/`setup.cfg`/`requirements.txt`/LICENSE, `main` puis
  `master`) ;
- l'extraction des imports par AST — `common/services/library_index._modules_du_fichier()`,
  et `scan_imports()` pour la résolution module → distribution ;
- le choix de l'app cible — `integrator`, avec son contexte mécanique (`APP_CATALOG` +
  descriptions longues + types d'E/S + modèles installés du même type).

> ⚠ **`plan_app_integration` ignorait ces rôles jusqu'au 2026-09-07** : il renvoyait l'humain
> tout faire à la main, y compris l'étape que l'`integrator` outille depuis le 2026-08-27.
> Corrigé — l'outil expose désormais `roles` et `gap`. *Un planificateur qui ignore les outils
> disponibles fait refaire à la main du travail déjà outillé.*

**⭐ PRIORITÉ ACTÉE le 2026-09-30 (Fabien) — éprouver la route « app de zéro » avec les modèles
de WAMA, pas avec Claude.** Cas d'épreuve : l'app **Editor** (`ROADMAP.md §21.5`), qui prend la
place du Translator comme 11ᵉ app de zéro (§10.3). Règles :
- la construction passe par les rôles `wama-dev-ai` sur des modèles **locaux** (`qwen3.8`) ou
  **souverains** (`albert:gpt-oss-120b`) — Claude n'écrit pas l'app ;
- seul le **manifeste `app` de départ** peut être écrit à la main — c'est le trou unique ci-dessus,
  et l'écrire est aussi un instrument de mesure (skill `/manifeste` §2) ;
- l'app naît **dans le bac à sable** (dev seulement) jusqu'à sa promotion.

**Mesuré le jour même, ce qui manque pour que la chaîne tourne de bout en bout** :
1. `app_sandbox create` ne sait que **copier une app existante** (`app_sandbox.py:404-419`) et ne
   génère que depuis le manifeste EXTRAIT d'une source (`:481-485`) — le cas « create sans
   `generated_from` » (§10.3) n'existe pas : il faut une entrée **depuis un manifeste fichier** ;
2. `models_gen` a déjà son **repli « création de zéro »** (squelette A5, §10.3) ; les autres
   gabarits sont à éprouver sans source copiée — aucune jumelle ne l'a jamais fait ;
3. les **trous de glu** (stubs 501 `TROU DE GLU`) sont le terrain du rôle `codegen`, à lancer sur
   `qwen3.8` / `gpt-oss-120b` et à juger par le harnais, jamais auto-appliqués.

**✅ Joué le soir même — la 1ʳᵉ app de WAMA créée DE ZÉRO depuis un manifeste** (`editor_01`, bac
à sable). Manifeste autoré : `manifests/app_drafts/editor.json` (validé par le balayage des
manifestes autorés de `manifest_export --check`). Commande : `app_sandbox create
--from-manifest manifests/app_drafts/editor.json` *(devenu `manifests/app_drafts/writer.json` au
renommage Editor → Writer, cf. plus bas)* — **deux temps**, parce que les vues se
génèrent depuis les MODÈLES : (1) apps / models / params / tasks → `makemigrations` + `migrate` ;
(2) introspection des modèles créés (`_data`, le même extracteur que pour une app existante) →
facette `data` → urls / views / templates / base. Juges : paquet cohérent, `check`, page 200, file
HABITÉE + card seule. **Tout passe** ; restent **5 marques `TROU DE GLU`**, dont une seule vraie
glu (le corps de la tâche) et un geste d'app (joindre le document source à la création).

**Ce que la création de zéro a débusqué — six défauts qu'aucune jumelle ne pouvait voir**, parce
qu'une jumelle COPIE ce qu'un générateur ne sait pas produire :

| défaut | correctif | garde |
|---|---|---|
| champs de résultat DÉCLARÉS (`backend_result`, `detail_spec`) laissés au « trou de glu » ; `apps_gen` enregistrait l'aperçu sur un champ absent | `models_gen.declared_result_fields` / `declared_preview_field` — l'aperçu peut désigner une ENTRÉE (avatarizer, imager : la 1ʳᵉ version le prenait pour un résultat, la contre-épreuve l'a montré) | `tests_codegen_from_scratch` (les deux chemins de génération, sur les apps réelles) |
| `status` figé à `max_length=16` < `AWAITING_RESOURCES` (18) — latent depuis le 17/09 : on relisait les `choices`, on ne construisait jamais | longueur DÉRIVÉE des états | idem |
| `templates/<app>/base.html` : aucun générateur, les jumelles le copient | `templates_gen.render_base` — cible OPT-IN pour une jumelle (son base copié porte encore du propre à l'app) | smoke de la création |
| une app cassée bloquait `app_sandbox` entier, `drop` compris (check système au démarrage) | `requires_system_checks = []` ; `drop` sans migration ne lance plus `migrate zero` | vécu, rejoué |
| l'entrée de catalogue d'une app SANS source | calculée à la création, stockée au registre, relue au boot (`sandbox.py` reste pur) | `ManifestBornAppJoinsTheCatalogTest` |
| le rôle `codegen` ne lisait que l'app VIVANTE (donc sans ses `requires`) et ne montrait AUCUNE brique commune | `--manifest` ; briques DÉRIVÉES du type des modèles requis (`COMMON_BRICKS_BY_MODEL_TYPE` — *table retirée le 2026-10-01 : déclencheur → clé de mécanisme, `run_codegen.BRICKS_BY_TRIGGER` `:162`, cf. la revérification du 01/10 plus bas*) | exécution réelle |

Et une **brique commune manquante** : appeler un LLM désigné par une CLÉ DE CATALOGUE (le réglage
« Modèle » F4b) — le geste ne vivait qu'en privé dans l'assistant →
`llm_utils.chat_with_catalog_model` (`tests_llm_catalog_call`).

**Le rôle `codegen` sur `albert:gpt-oss-120b`** (1 appel, 32 548 caractères de matière) : glu qui
compile, signature juste, **zéro interdit**, et qui emploie la brique commune avec la clé de
l'utilisateur (`chat_with_catalog_model(..., user=item.user)`) au lieu d'appeler Albert en direct —
la matière des briques a porté. Sortie : `wama-dev-ai/outputs/codegen_editor_01_generate_document_
task_2026-09-30_22-43.json` (`PENDING_HUMAN_VALIDATION`, non appliquée). **Juge humain** : le LLM
écrit son texte BRUT dans le `.html` — aucune séparation fond → forme ; un seul message `system` ;
budget court (`num_predict=2048`) pour un modèle qui raisonne ; pdf/docx sources ignorés en silence.
⭐ **La leçon n'est pas contre le modèle** : le manifeste ne déclare nulle part que le traitement se
fait en DEUX temps (fond, puis rendu par format) — c'est écrit au `ROADMAP §21.5`, hors de la
matière du rôle. *Ce que la glu doit faire doit être DÉCLARÉ au manifeste : aucun modèle ne devine
une intention qui n'est pas dans sa matière.* → décision ouverte : déclarer les étapes (process du
pipeline universel, §10.6) plutôt qu'une description en prose.

⏳ **`qwen3.8` (local) non joué ce soir** : le GPU portait une évaluation du Transcriber d'une autre
instance (12 Go libres pour 17 Go requis) — ne pas l'interrompre ; à rejouer quand il est libre.

**2026-10-01 — les étapes DÉCLARÉES, et trois itérations du rôle (décisions de Fabien : déclarer
les étapes, rejouer sur qwen3.8, rejeter la 1ʳᵉ glu).** La glu du 30/09 est `REJECTED` (motif
écrit dans sa sortie, convention de `backend_proposals.reject`). Le manifeste porte désormais la
facette `pipelines` (`WAMA_MANIFEST_SPEC §3.1`, décision n°11 de §10.6) : `draft_content` (le fond,
écrit `result_text`) → `render_format` (la forme, écrit `output_file`). `editor_01` régénéré : UN trou
par process + un enchaînement généré sur `task_skeleton.run_process_steps`.
Chaque itération de `gpt-oss-120b` a débusqué un défaut de l'OUTIL, pas du modèle :

| itération | ce que la relecture a trouvé | correctif de route |
|---|---|---|
| v1 | `render_format` « f-string non terminée » | `extract_code` coupait à la 1ʳᵉ clôture ```` ``` ```` — or une glu qui encadre du Markdown dans son prompt en contient : bloc EXTÉRIEUR, réponse brute gardée (`raw_response`) |
| v1 | `draft_content` lit `source_document_id` / `.result_text` : pris pour une relation vers une card | la matière donnait les NOMS des champs, pas leurs TYPES → `nom (FileField)` |
| v2 | `max_new_tokens=`, `max_tokens=` passés à la brique LLM → `TypeError` au 1ᵉʳ lancement | la brique relayait `**kwargs` : un relais cache la signature au modèle ET au contrôle → signature EXPLICITE ; le contrôle juge les arguments nommés de toute brique montrée (contre-épreuve : rouge sur les deux glues v2) |
| **v3** | compile, 0 avertissement, n'écrit que ses champs déclarés, suit l'intention (fond en Markdown `#`/`##` sans HTML ; HTML autonome, CSS inline, aucune ressource externe, fond non modifié), consigne transmise à la révision (8a) | — reste perfectible : pdf/docx sources lus comme du texte brut ; « une section = une diapositive » non repris ; clôture ```` ```html ```` éventuelle non retirée |

Les glues v3 attendent la validation de Fabien (`PENDING_HUMAN_VALIDATION`, non appliquées).

**`qwen3.8` (local), joué à 01h38 dès que le GPU s'est libéré** (script d'arrière-plan, rien
interrompu) — même matière, mêmes contrôles : **0 avertissement sur les deux process, et les
MEILLEURES glues des deux modèles.** Elle reprend ce que gpt-oss avait perdu de la déclaration : une
consigne de STRUCTURE par type de document (présentation : une section `##` = une diapositive, 5 à 12 ;
rapport ; page), le document source tronqué (12 000 car.), débarrassé de ses balises et signalé quand
illisible, la consigne vide refusée ; côté forme, « une section = une diapositive », la clôture
```` ```html ```` retirée et la présence d'un document HTML vérifiée. **Coût : ~15 min par process**
contre ~1 min sur Albert ; le 1ᵉʳ essai de `draft_content` a échoué sans trace (sortie filtrée par mon
script — probablement le délai de 900 s du rôle), le 2ᵉ a abouti.
⚠ **Défaut commun aux deux modèles** : un pdf/docx source est lu comme des octets. La brique existe —
`common/utils/batch_parsers.py` lit txt/csv/pdf/docx pour les fichiers de lot — mais la matière ne
la montre pas : à ajouter aux briques dérivées des ports (type `document`), comme l'a été la brique LLM.
Sorties : `wama-dev-ai/outputs/codegen_editor_01_{draft_content_2026-10-01_02-17,
render_format_2026-10-01_02-02}.json` (`PENDING_HUMAN_VALIDATION`).

**✅ JUGE PROFOND PASSÉ le 2026-10-01 (GO de Fabien : « poursuivre avec GPU pour la glue »)** —
l'Editor, app créée DE ZÉRO, a produit une **vraie présentation HTML**, écrite de bout en bout par
les glues de `qwen3.8` (aucune ligne d'app écrite par Claude). Le chemin :
1. `batch_parsers.extract_batch_file_text` ajouté à la matière (briques DÉRIVÉES des TYPES DE PORTS,
   `COMMON_BRICKS_BY_PORT_TYPE` — *table retirée le 2026-10-01 : `run_codegen.BRICKS_BY_TRIGGER`*) → la glu `draft_content` régénérée lit désormais pdf/docx par la
   brique, ses deux erreurs prévues traitées et dites ;
2. **geste manquant ajouté** : `app_sandbox glue <label> <sortie.json>` — « valider → appliquer »
   existait pour les modèles et les backends (`backend_proposals.apply`), pas pour une glu d'app.
   Bac à sable seul, trou de glu exigé (une glu écrite n'est jamais écrasée), mêmes renommages que la
   génération, compilation exigée ; sortie `APPLIED` (qui, quand) ; ré-application admise sur une app
   régénérée (`replace_glue_hole`, `ApplyingAGlueTest`) ;
3. **1ᵉʳ vrai passage : fond produit, forme en échec** (`timed out` à 300 s). Le fond, PERSISTÉ par
   `run_process_steps` avant l'étape suivante, a survécu — la « sortie intermédiaire » dont P3 aura
   besoin pour relancer un seul process (§10.6 4.6). Cause : la glu avait RECOPIÉ le `timeout=300` du
   défaut de ma brique. ⭐ *Un défaut écrit dans une signature devient une constante dans tout ce
   qu'un modèle génère à partir d'elle.* → `chat_with_catalog_model` : `timeout=None` et
   `num_predict=None` par défaut — dans une tâche, la borne est la DURÉE MAX du squelette ;
4. glu `render_format` régénérée (sans délai), `editor_01` recréé, paire appliquée → **`SUCCESS` en
   89 s** : fond de 3 424 caractères, `editor_2_20261001_071415.html` — **11 diapositives** (titre +
   une par section `##`), consigne de forme suivie (fond clair, titres bleu foncé), HTML complet
   (`<!DOCTYPE html>` … `</html>`, la fenêtre de contexte d'Ollama n'a rien tronqué), **aucune
   ressource externe, aucun script** ; **révision 1** (marche 8a) avec l'empreinte du fichier.

**Ce que le juge a encore montré** : (a) la révision n'a NI modèle NI instruction (`model_keys=[]`) —
la clé `models` n'était pas écrite au contrat du squelette, donc absente de la matière (ajoutée au
docstring de `task_skeleton`) ; (b) le contenu est GÉNÉRIQUE et parfois inexact sur WAMA (« suivi des
accès », « LIMS ») : le modèle n'avait que la consigne — la vraie valeur de l'Editor (les sources sont
des CARDS, le RAG, `ROADMAP §21.5`) n'est pas branchée ; c'est le prochain chantier de l'app, pas de
la route.

**🔴 REVÉRIFICATION du 2026-10-01 (demande de Fabien : « Comment se fait-il qu'on soit passé à côté
de la route ? »).** Confrontée aux décisions et au code, la session avait **réinventé quatre
mécanismes et dupliqué deux briques** — tous testés, tous verts. Corrigé :

| réinvention | ce qui existait | correction |
|---|---|---|
| facette `pipelines` + nœud `kind: process` | kind `pipeline` (`builtin/pipeline.py:35` au 01/10 ; `register_kind` `:434`, `NODE_KINDS` `:42` au 2026-10-31) ; « un process d'app EST un pipeline à 1 nœud » (30/08) ; étapes internes d'une app Médias = décision n°11 / P4 | retirée (`WAMA_MANIFEST_SPEC §3.1` garde le récit) ; le Writer était UN process jusqu'à la décision n°11 (02/10) — ~~UN process~~ deux process sur le patron composer, position commune du 05/10 (`§10.6` point 9) |
| `pipeline_process_order` | `studio/tasks.py:56`, `pass_tracking.py:220` | retiré |
| `task_skeleton.run_process_steps` | `_run_app_function` (`studio/tasks.py:250`) ; §10.6 4.5 interdit une 4ᵉ pièce | retiré |
| port `source_document` écrit à la main | ports DÉRIVÉS (`app_registry.py:440-497`) des jetons `INPUT_TYPES` | jeton `reference_document` (rôle × nature, règle du `work_object3d`) dans `modes.inputs` |
| clé de catalogue découpée à la main | `model_keys.split_key` (« UNE lecture pour tout WAMA », `mecanismes.py:267-275`) | `chat_with_catalog_model` y passe ; `_resolve_model` rallié à `catalog_key` |
| lecteur de documents (`batch_parsers`) dans la matière | `PROMPT_TARGETS.reference_field` + `reference_comprehension` (`prompt_pipeline.py:194-203`) | cible `prompts` `kind: 'intent'` du Writer ; le rôle reçoit `process_prompt_for` |

Et les briques du rôle `codegen` ne sont plus une table de CHEMINS (second index) : déclencheur →
clé de MÉCANISME, l'emplacement vient du registre (`BRICKS_BY_TRIGGER`). Le geste de l'assistant
vers un fournisseur déclaré est la brique commune `llm_utils.chat_with_source`, adoptée par les deux.
Le bac à sable sert les MODES et les CIBLES DE PROMPTS d'une app née d'un manifeste
(`sandbox.born_declaration`, pendant de `twin_source`) — et depuis le 2026-11-01 sa TRIADE
d'assistant, son créateur et son nœud du Studio, relus à chaque régénération (§11 #43).
**Les quatre causes** (consignées en mémoire `feedback_route_verifiee_a_chaque_brique`) : recherche
faite au départ et pas à chaque brique ; « à formaliser » lu comme « à inventer » ; manifeste autoré
recopié d'un manifeste EXTRAIT (une projection prise pour une entrée) ; tests verts pris pour une
preuve d'alignement. ~~⚠ Et un défaut de la doctrine : le `§S` « ce qu'une génération ne doit plus
redécouvrir » que cite `AGENTS.md` comme source obligatoire **n'existe pas** sous ce titre ici (seuls
`§S2bis`, `§S2ter`) — à corriger dans AGENTS.md (décision de Fabien).~~ *(Corrigé le 2026-11-02 :
il existe depuis le 2026-09-03, titre `🔒 S` dans un bloc CITÉ du §10.3 — une recherche de titres
en `^#` ne le voit pas ; c'est ce relevé, recopié par l'audit du 2026-10-31, qui était faux.)* Le catalogue de fonctions et
l'exécuteur du studio ne figurent pas non plus au registre des mécanismes.
**Renommé : l'Editor est le Writer** (`writer`, décision de Fabien — paire avec Reader).

**Le même soir, deux manques de GABARIT vus par Fabien sur la page (2026-10-01).**
1. **Aucun bouton « Ajouter à la file ».** Les générateurs ne connaissaient que la forme « le dépôt
   crée l'élément ». Une app à CONSIGNE ne peut pas naître d'un dépôt : imager, avatarizer, composer
   et synthesizer déclarent `depot_cree=False` à la main et écrivent chacun le même formulaire.
   Ce n'était pas un trou de glu (le gabarit le marquait comme tel). La forme se DÉRIVE désormais des
   ports du manifeste — une consigne et AUCUN port de travail (`views_gen.prompt_entry`, lu par la
   vue ET le gabarit ; « port prompt ⇒ attache » mesuré FAUX sur l'anonymizer et le synthesizer,
   imager et avatarizer restent déclarés à la main faute de `required` aux ports — ⚠ **dépassé le
   2026-10-19** : la facette `ports` porte l'obligation de chaque port et la forme se DÉDUIT,
   dépôt / attache / mixte, par `app_registry.entry_form`, lue par la card v4, le générateur
   (`views_gen.card_entry`, ex-`prompt_entry`) et le Studio — décision de Fabien « par port »,
   domicile `CARD_DESIGN §11.11`) : la card porte
   la consigne et le bouton, la vue d'ajout passe par `received_inputs` et ne lance rien. La
   consigne ne traverse pas la cascade des réglages : vide, elle aurait repris la dernière
   enregistrée. Le geste est une BRIQUE commune, `WamaApp.addToQueue` (mécanisme `add_to_queue`) :
   consigne + réglages du volet + fichier joint ou désigné par port ; l'URL d'un port n'est postée
   que si l'élément la garde (`source_url`), sinon elle est REFUSÉE avec son motif — une URL
   ignorée en silence était le cas du Writer. Attestée en V8 (parse + comportement).
   ✅ **Adoption (2026-10-01, soir)** : imager, avatarizer, composer et synthesizer portés — leur
   formulaire écrit à la main est retiré, ne restent chez eux que leurs SPÉCIFICITÉS déclarées
   (`generation_mode` dérivé et largeur/hauteur de l'imager, avatar et réglages MuseTalk de
   l'avatarizer, modèle/durée du composer, réglages du volet et titre du synthesizer). La brique a
   gagné ce que les quatre faisaient : `urlInputId`, `onSettled`, `successMessage`, la consigne
   ORIGINALE quand ✨ l'a enrichie (invariant `WAMA_LLM`), le motif JSON d'un refus quel que soit
   son statut. Mesuré au navigateur (serveur jetable, compte de test) : 4/4 — entrée vide refusée
   sans requête, consigne → élément EN ATTENTE, 0 erreur JS. Rejouable chaque nuit : geste n°7
   `<app>.add` (`WAMA_VERIFICATION §3`), 6 OK dont les jumelles `imager_01` et `writer_01`.
   **Ordre des tuiles** : constant sur tous les ports, Importer · Médiathèque · URL (Fabien,
   2026-10-01 — `CARD_DESIGN §11.11 B`).
2. **Le choix « auto » avait deux chemins.** La prévision « Prévu : … » passe par
   `auto_model.resolve_model_choice` ; la brique LLM tirait `auto` d'elle-même par un autre funnel
   (`modele_par_defaut`). Elle REFUSE désormais `auto` (`llm_utils.chat_with_catalog_model`) : une
   app le tire par `resolve_model_choice`, et le rôle `codegen` reçoit cette brique dès qu'un
   select déclare `options_auto` — avec deux contrôles, « brique déclenchée non appelée » et
   « `fields` réécrit un RÉGLAGE » (la 2ᵉ glu écrivait le modèle tiré dans `model`). Mesuré :
   prévision au curseur 20 = qwen3.8, lancé = qwen3.8, réglage resté `auto`. Le curseur rapide/qualité entre au manifeste du
   Writer (`type: 'intent'`, colonne `IntegerField(null=True)` — `models_gen` n'avait pas ce type).

**La chaîne SŒUR « dépôt → MODÈLE exécutable » — bouclée hors terminal le 2026-09-29.** Un modèle
n'a pas le trou de l'app (il ne demande pas de manifeste `app`) ; il en avait d'autres, mesurés sur
Supra2-IMG et comblés : recherche par URL / dépôt nommé (`prospector.named_repo`) → installation
(l'anatomie jugée par le scout y VOYAGE désormais, `record_after_install`) → rôle `model` →
**Valider** (`manifests/proposals.py` : le cycle sandbox → promu reçoit son 1ᵉʳ appelant) → rôle
`backend` (marche B2, §10.3) → **Valider** (écrit le module) → résolution par le vivier. Joué de bout
en bout par gpt-oss-120b le 29/09. ~~⏳ Le dernier maillon est côté APP : l'imager ne lit pas le
catalogue (route F4b non portée), un modèle texte→image validé n'y apparaît donc pas encore.~~
✅ Dernier maillon côté app porté le 2026-09-29 (statut corrigé le 2026-10-31) : l'imager lit le
catalogue par tâche (`options_source="catalog"`, `imager/params.py:66-72`, étape ⑥ de F4b) —
Supra2-IMG y apparaît.

**Variante de cette chaîne : l'architecture absente de notre transformers, publiée en GGUF
(2026-10-10).** Une architecture que notre transformers ne connaît pas (PaddleOCR-VL-1.6,
Chandra-OCR-2, LightOnOCR-3 : 4.57 sans backport, `patches/` n'en porte aucun) **ne demande ni venv
ni backend écrit à la main** quand Ollama l'exécute — c'était déjà le cas de Qwen 3.5/3.6 MoE.
La route ne change pas. Seul le CHOIX DE VARIANTE a été étendu :
- `prospector.spec_for_choice` : un fichier `.gguf` dont la TÂCHE est servie par un backend au
  moteur `ollama` (`backend_for_engine('ollama', task=…)`, jamais une liste tenue à part) devient
  le descripteur `{'kind': 'ollama', 'ref': 'hf.co/<dépôt>:<quant>'}` ;
- `install_candidate`, dans sa branche Ollama existante, tire ce nom (`pull_ollama_model`) ;
- la ligne de catalogue tient sa tâche de `FAMILLES_OLLAMA`, lue sur le NOM DU DÉPÔT
  (`model_registry._ollama_family`) ;
- `GlmOcrBackend` sert tout OCR tenu par Ollama : le modèle arrive par sa clé, et l'exécutabilité
  est la sonde commune du démon.

Les options sont lisibles par l'assistant (`get_install_options` → `install_model`), comme sur la
page. Les projecteurs de vision (`mmproj`) ne sont plus proposés comme variantes. Une tâche
qu'Ollama n'exécute pas, par exemple le GGUF de MiniMax-Music3 lu par audio.cpp, reste un
téléchargement du Hub. Tenu par `tests_ollama_hub_gguf`. Détail :
`PROSPECTION_PIPELINE.md §Session du 2026-10-10`.

**Le choix se RECOMMANDE et une mise à jour SUCCÈDE (2026-10-29).** `install_options` dit de chaque
option si elle tourne ici (format d'un autre moteur, librairie de quantification absente) et désigne
la plus précise qui tient sur la carte (`fits_alone` du gouverneur) — la même pour la page et pour
l'assistant. Une désinstallation retire la ligne des choix des apps (option cochée), et une
proposition de MISE À JOUR installée remplace l'ancienne version partout où elle était choisie
(`model_manager/services/succession.py` : cards, réglages mémorisés, lots, dérivés des schémas).
Détail : `PROSPECTION_PIPELINE.md §Session du 2026-10-29`.

**Une INTERFACE EXISTANTE comme entrée de la chaîne (intention de Fabien, 2026-10-29) ⏳.** À côté
d'un dépôt, une application (web ou logiciel) déjà en service peut inspirer une app WAMA. Elle
s'OBSERVE par **Playwright**, que WAMA emploie déjà (smoke, gestes filmés) — pas par un outil de
rétro-ingénierie (REA, Ghidra : écartés, `WAMA_HARNESS §7.4`). Ce qu'on en tire, c'est sa
**fonction** — entrées, paramètres (type, bornes, choix, défauts), sorties, gestes — traduite dans
le vocabulaire du manifeste `app` (schéma de paramètres, ports, capacités), qui reste le point
d'entrée unique des générateurs ci-dessus. **Jamais son apparence** : l'UI d'une app WAMA est
GÉNÉRÉE des métadonnées par les briques communes (philosophie, points 2 et 3) ; un agencement ou un
geste remarquable vu ailleurs se propose aux briques COMMUNES, pour toutes les apps, pas à une
seule. Rien à construire pour un usage en session de développement : un skill (procédure
Playwright + manifeste), distillé après un premier cas réel (`/skill-forge`). Pour que l'assistant
le fasse seul, il lui manquerait un outil de capture de page (`read_web_page` ne lit que le texte).

### §10.6 — LE PIPELINE, PORTEUR UNIVERSEL DES PROCESS : une card = une instance de pipeline, dans TOUS les mondes (ACTÉ 2026-09-15)

> **Statut : ACTÉ avec Fabien le 2026-09-15 — modèle de CONCEPTION, aucun code écrit à cette date.**
> **Depuis (relevé le 2026-10-31) : P1, P2, P5 et P6 livrés, P3 en grande partie — moteur commun
> écrit et enregistré (`common/services/process_runs.py`, `process_pipeline.py` ; mécanismes
> `process_runs` / `process_pipeline`, `common/mecanismes.py:175`, `:196`) ; état des marches au
> point 11.** Cette
> section est le **domicile unique** du modèle ; les autres documents y RENVOIENT (liste des
> consignations corrigées le même jour au point 12). Elle n'invente rien de ce qui existe : elle
> RELIE des décisions déjà prises (process d'app = pipeline, 30/08, `WAMA_MANIFEST_ARCHITECTURE §8` ;
> D13, 24/08 → codée 09/09, `WAMA_DATA_WORLD §9undecies.2` ; Data Analyzer = app-file, 25/08,
> `WAMA_DATA_WORLD §11.8` ; 3 espèces de chaînage, 12/08, §10.4 ; contrat uniforme du studio, 12/07,
> `STUDIO_VISION` principe directeur) et elle NOMME ce qui manque.
>
> **Pourquoi cette section existe.** Le 15/09, trois exécutions de « suite de traitements » ont été
> relevées côte à côte, écrites trois fois, avec **trois vocabulaires d'états** :
> le squelette de tâche (`common/utils/task_skeleton.py:185`, un process, un statut), l'exécuteur du
> studio (`studio/tasks.py:323`, un état par nœud en JSON, états en littéraux) et le suivi de passes
> de cam_analyzer (`AnalysisPass`, `wama_lab/cam_analyzer/models.py:424-492`, états en minuscules
> dont `stale`). Et une doctrine répétée partout — « un nœud = une app », « la file = une méta-app à
> une app » — qui ne décrit plus le code depuis le 09/09. *Trois moteurs qui font la même chose
> finissent par diverger ; un vocabulaire qui ment fait reproposer ce qui existe.*

#### 1. Vocabulaire — UN nom par chose (à employer tel quel dans le code, les docs et l'UI)

| terme | ce que c'est | ce que ce n'est PAS |
|---|---|---|
| **process** | UN traitement : une transcription, une diarisation, une passe de cam_analyzer, un calcul par segment, une conversion | ni une app, ni une card |
| **pipeline** | ce qui PORTE les process : **entrées + 0..N process chaînés (avec branches) + sorties**. Un pipeline à un seul process est **normal**, pas un cas dégénéré. Un pipeline est une **capacité** : il s'enregistre, se chaîne à d'autres, et un chaînage s'enregistre comme un nouveau pipeline | pas une propriété du studio |
| **nœud** | une card posée sur le **canvas du studio**, quel que soit son type : entrée, sortie, app, fonction, **pipeline** | pas « une app » |
| **card** | l'**UI qui porte UNE instance de pipeline** dans la file d'une app, dans tous les mondes | pas un job : le serveur exécute des process, la card les porte |
| **`elem`** | nom de l'objet affiché par une card dans les gabarits (décision du 24/08, `common/utils/batch_common.py:302-307`) — **inchangé** : l'élément porte désormais une instance de pipeline | — |
| **lot** | **N instances du MÊME pipeline** sur des entrées différentes (surcharge possible par fille) | pas un pipeline différent par fille |
| **file** | la liste des cards et lots d'une app | pas « une méta-app à une app » |
| **app** | une file + ses DÉCLARATIONS : pipeline(s) proposé(s), entrées acceptées, sorties, pages d'édition, monde | pas un process |
| **monde** | la finalité d'une app : `media`, `data`, `lab`, `transverse` (`common/manifests/envelope.py:18`) | pas une frontière de réutilisation |
| **module (Data)** | un rôle du monde Data (`wama_data/modules.py`) : Importer/Connector (entrées), Segmenter/Calculator (process), Exporter (sorties), Explorer/Visualizer (**surfaces**), Analyzer (**l'app**) | pas une app, pas un onglet (`WAMA_DATA_WORLD §11.8 ①`) |
| **surface** | une modale ou une page dédiée ouverte depuis une card (Explorer, Visualizer, éditeur de correction du transcriber) : on y REGARDE et on y FAIT des gestes ; elle n'a **pas d'état d'exécution** | pas un process |

#### 2. Le principe

1. **Une card porte UN pipeline**, et l'app ne fait plus que le DÉCLARER. Ce qui distingue les apps
   n'est plus du code d'enchaînement, c'est le pipeline qu'elles proposent, leurs entrées, leurs
   sorties et leurs surfaces.
2. **Le studio est l'éditeur en graphe du MÊME objet** — et c'est ce qui impose l'uniformité : tout ce
   qui s'exécute dans une file doit pouvoir s'ouvrir, se composer et s'exécuter au studio, et
   inversement. Une app qui ne s'y plie pas n'est pas finie de porter (règle du 12/07 : on finit le
   port, jamais de colle côté studio).
3. **Trois façons pour une card d'obtenir son pipeline** : ① celui que **l'app déclare** par défaut
   (monde Médias, Lab) ; ② un pipeline **chargé** (composé au studio, généré par l'assistant, reçu
   d'un collègue — le manifeste est une modalité de la card d'entrée, `WAMA_MANIFEST_ARCHITECTURE §8`) ;
   ③ un pipeline **composé pas à pas** depuis la card (monde Data exploratoire, point 6.3 B).
4. **Une seule exécution** : un moteur commun, une ligne d'exécution par process, un vocabulaire
   d'états, une règle d'agrégation card → lot → file.

> ⚠ **Mesuré le 2026-09-30 — le point 2 était tenu pour les PORTS AFFICHÉS, pas pour les ports
> LUS** (constat de Fabien : *« si l'app déclare ses capacités, le studio en hérite, c'est tout ; ça
> doit être le même chemin »*). Le nœud montrait tous les ports de l'app (`studio_node_ports`,
> dérivés des modèles), mais le runner n'en transmettait qu'UN, l'entrée principale : un lien sur
> la voix de référence, la mélodie, l'image… était **ignoré sans un mot**. Et la card et l'outil
> du nœud créaient par des chemins DIFFÉRENTS (synthesizer : cinq chemins).
> ✅ **Corrigé par une convention, pas une table** : *un port arrive dans l'argument du MÊME NOM de
> l'outil `add_to_<app>`* (`generic_runner.port_arguments`, `tool_api.tool_arg_names`) ; un lien
> sur un port que l'outil ne lit pas encore est une **erreur dite** au lancement. Un port déclaré
> « l'un OU l'autre » avec le prompt (`one_of`) n'est pas l'entrée principale (le fichier de
> travail du synthesizer). **Pilote : le synthesizer**, dont la card, le lot, l'import et l'outil
> passent par UN service (`synthesizer/services.create_synthesis`, entrées par port, réglages par
> le schéma) — nœud entièrement câblé. **Reste à porter, mesuré et tenu par un budget qui ne peut
> que descendre** (`generic_runner.UNWIRED_PORTS_BUDGET` (geste nocturne `studio.node_ports_wired`)) : composer `reference_melody`,
> imager `work_image`, transcriber `work_result`/`reference_result`, enhancer `work_audio`,
> avatarizer `prompt`/`work_image`/`work_object3d`, anonymizer `prompt` — 9 ports, 6 apps.
> *(2026-10-31 : 7 ports, 5 apps — composer soldé le 03/10, avatarizer `prompt` le 18/10 ; source
> vivante `generic_runner.UNWIRED_PORTS_BUDGET`, `generic_runner.py:243-253`)*
> Le geste par app est celui du pilote : un service de création unique par port, appelé par la
> vue ET par l'outil. Les `io_scope` « le port n'est pas exposé au nœud » (imager, enhancer,
> avatarizer, `generic_runner.GENERIC_APPS`) sont PÉRIMÉS depuis que les ports dérivent des modèles.

#### 3. Couche 1 — la DÉFINITION : le manifeste `pipeline` (existe) et ce qui lui manque

**3.1 Forme.** Le kind `pipeline` existe : nœuds `source | sink | app | function`
(`common/manifests/builtin/pipeline.py:42`, `NODE_KINDS` ; le ⏳ du nœud `pipeline` `:40-41`), liens `from/to/to_port`, graphe ACYCLIQUE (cycle
refusé par `topo_order` — défini `common/manifests/builtin/pipeline.py:253`, ré-exporté par `studio/tasks.py` ; une rétroaction se DÉROULE en nœuds successifs,
`STUDIO_VISION §2bis`). Deux sources d'extraction : le canvas (`StudioPipeline`) et les registres de
code (`register_pipeline_source`, 1er cas `cam_analyzer.PASSES` → `manifests/pipelines/cam_analyzer.json`,
13 process, 18 liens, avec branches et jonctions — **16 process, 22 liens au 2026-09-29**, mesuré ;
**21 nœuds, 29 liens au corpus le 2026-10-31**).
**Ouvrir au studio un pipeline déclaré** — ✅ **2026-09-29** : `pipeline.body_to_graph` (inverse de
`graph_to_body` : disposition automatique en colonnes par profondeur quand le manifeste n'a pas de
`layout`, port d'arrivée résolu par TYPE quand un lien n'en dit pas), routes
`studio/api/declared-pipelines/` ; la liste « Charger un pipeline… » du studio propose les
« Pipelines des apps ». Vus en LECTURE (le code reste l'éditeur du registre) ; les sauvegarder au
studio en fait un pipeline personnel. ⚠ Les liens d'un registre sont des DÉPENDANCES d'ordre, pas des
flux de données : 3 liens du cam_analyzer relient des types incompatibles (`sam3_markings →
ortho_recalage`, `intersection_windows → temporal_segments`, `lane_events → distance`) — dessinés,
mais qu'un utilisateur ne pourrait pas tracer lui-même ; les typer est un travail de spécification
des passes, non fait.
**À ajouter : le type de nœud `pipeline`** — un nœud qui RÉFÉRENCE un pipeline enregistré (clé +
version), sans le recopier. C'est le sous-graphe de ComfyUI, en plus simple : pas de « groupe »
visuel à part, un pipeline est un nœud comme un autre. Pas de nouveau KIND de manifeste (décision du
30/08 maintenue) : un nouveau TYPE DE NŒUD dans le kind existant.
✅ **Marche 1 codée le 2026-11-02** (accord Briques UI ↔ Monde Data, go de Fabien). Le cadrage
d'abord : composer des pipelines À PARTIR DE PIPELINES D'APPS existait déjà — le nœud APP crée une
card qui joue tout le pipeline déclaré de son app (`studio/tasks.py`) ; le manque était le pipeline
qu'AUCUNE app ne porte. D'où :
- **périmètre** : seuls les `StudioPipeline` enregistrés se posent (`app = 'pipeline:<pk>'`). Le
  pipeline d'une app reste le nœud app (deux gestes pour une même chose, sinon) ; les étages du Lab
  restent hors du Studio jusqu'à l'alignement de ses apps (décision n°8, 6.1) ;
- **référence** : par `extract_pipeline` (aucun registre neuf), vue par la règle d'`api_pipelines`
  (`listable_by`), revérifiée au lancement — `studio/services/pipeline_nodes.resolver` ;
- **exécution : DÉPLOIEMENT au lancement, pas de sous-run** — `builtin/pipeline.expand_pipeline_nodes`,
  pure, à côté de `topo_order` : chaque nœud `pipeline` est remplacé par son corps, ids préfixés
  `<nœud>/<id interne>`, récursivement. UN exécuteur, UNE table d'états, des lignes `ProcessRun`
  inchangées ; toutes les vérifications de `launch_graph` portent sur le graphe déployé, que le run
  fige (`StudioRun.graph`) ;
- **ports** = les cards internes : une source alimentée de l'extérieur est remplacée, une source
  non alimentée RESTE avec ses réglages ; la sortie est le nœud UNIQUE qui alimente les sorties
  internes (retirées s'il y a un lien en aval, gardées sinon). Entrée de palette
  (`pipeline_palette_nodes`) : ports dérivés du sous-graphe déployé ; un pipeline dont un nœud
  interne n'est pas offert au compte n'est pas offert ;
- **refus nommés, rien deviné** : cycle (direct ou transitif, pipeline lancé compris), port
  d'entrée non précisé face à plusieurs sources ou inconnu, sortie ambiguë ou absente, réglages
  posés sur le nœud lui-même, référence morte ou non visible, identifiant déployé > 64 caractères
  (`ProcessRun.node_id`). Gardes : `studio/tests/tests_pipeline_nodes.py`.
✅ **Marche 2, le canvas, le 2026-11-02** (même accord, relue par Monde Data) :
- **palette** : pas de seconde section — le pipeline ENREGISTRÉ de la section « Pipelines » (5.4)
  se GLISSE pour être posé comme nœud (`pipeline:<pk>`, quand la palette l'offre), son clic
  l'ouvre toujours ; il n'est plus rangé parmi les Apps ;
- **état replié côté SERVEUR**, par la règle des cards : `pipeline_nodes.folded_states`, appelée
  par la réponse d'état du run — `process_runs.aggregate` lu par l'adaptateur de
  `AppPipeline.shown_state`. Les membres viennent du graphe DÉPLOYÉ figé (un nœud interne jamais
  lancé compte `PENDING`), et un run EN VOL dont le groupe a commencé sans finir montre `RUNNING`
  (`AWAITING_RESOURCES` si un membre l'est) — jamais un retour à « en attente » entre deux membres ;
- **lecture du sous-graphe dans l'inspecteur** : section « Contenu » (ses nœuds, leur état pendant
  un run) et « Ouvrir ce pipeline » par le même `openPipeline` que le clic du catalogue — un seul
  canvas, le pipeline référencé s'édite chez lui ; ses réglages ne se posent pas sur le nœud ;
- **cycle refusé dès l'ENREGISTREMENT** (`api_pipelines`, `PipelineCycleError`) ; un brouillon
  incomplet (référence morte, port ambigu) s'enregistre, le lancement le refuse.
Contre-épreuves : six mutations, six rouges ; page servie vérifiée au navigateur (glisser, nœud
posé à une entrée et une sortie, contenu et ouverture dans l'inspecteur, console sans erreur).
⏳ Restent : l'**état d'un membre IMBRIQUÉ** dans « Contenu » (un membre qui est lui-même un nœud
`pipeline` montre « — » pendant un run : `folded_states` ne replie que le premier niveau) ; le
**coût de la palette**
(chaque pipeline enregistré visible y est déployé : deux requêtes chacun, négligeable à 2 lignes en
base le 2026-11-02 — remesurer par `/audit-lenteurs` avant tout cache) ; la **version** de la référence
(clé seule aujourd'hui — `StudioPipeline` n'a pas de version ; le run, lui, fige le corps déployé) ;
la **surcharge des réglages** d'un nœud interne depuis le parent (refusée en marche 1 — ✅ marche 3,
2026-11-06, plus bas) ; la
**dépendance déclarée** — un manifeste `pipeline` exporté qui contient un nœud `pipeline` n'en dit
rien (`graph_to_body` rend la clé, aucun `requires`) : un export ou un partage perdrait le
sous-pipeline (composition par `requires`, `WAMA_MANIFEST_SPEC`) ; `AppPipeline.extended()` ouvert au
nœud `pipeline` (Monde Data) ; plusieurs ports de SORTIE (un lien ne porte pas de port de départ).
🔄 **Avis du council de l'assistant, 2026-11-04 (demande de Fabien ; déroulé et défauts du council :
`WAMA_HARNESS §7.4`)** — quatre avis de fond, tous **AJUSTER**, aucun ARRÊTER : le déploiement au
lancement confirmé à l'unanimité (le sous-DAG d'Airflow a été retiré pour ces raisons-là) ; la
référence SANS VERSION jugée inacceptable pour une plateforme de recherche — ⚠ l'avis le mieux classé
croyait que le run ne garde pas le corps : il le fige (`launch.py:239`), ce qui manque est l'ÉPINGLAGE
pour les lancements suivants et le signal « le pipeline référencé a changé » ; une SORTIE DÉCLARÉE
par l'auteur plutôt que dérivée (majorité) ; l'export avec sa dépendance déclarée et la vérification
de visibilité AU PARTAGE (unanimes) ; la SURCHARGE de réglages DIVISE (trois pour, un « jamais »).
Ordre proposé : trace de version → export → état imbriqué dans « Contenu » → vérification au
partage. ⏳ Non tranché : la surcharge, l'ordre — décisions de Fabien ; la version passe d'abord par
ce que `WAMA_COLLABORATION` (« versions et variantes ») porte déjà.
✅ **Marche 3, la SURCHARGE, le 2026-11-06** (décision de Fabien ; forme relue par Monde Data, qui
la suppose pour ses méta-process et pour R4 de 3.3bis) — **la forme des valeurs propres d'une fille
de lot** (`batch_settings`, `MODES_QUEUE_UX §5`), sans brique neuve :
- **données** : les `params` d'un nœud `pipeline` sont ceux de ses nœuds internes qu'il surcharge,
  `{<id déployé interne>: {réglage: valeur}}` — `n2`, ou `in/s` un niveau plus bas. La RÉFÉRENCE
  reste le pipeline référencé, lu à chaque lancement : ce que son auteur change suit, sauf ce que le
  nœud a rendu PROPRE (la règle de `batch_settings.own_settings` : propre = différente de la
  référence, comparée en texte) ;
- **déploiement** (`builtin/pipeline.expand_pipeline_nodes`) : la surcharge se pose par-dessus les
  réglages du nœud interne, au-dessus de celle du niveau plus bas ; le run fige le résultat. Refus
  NOMMÉS : clé que le pipeline référencé n'a pas (orpheline — les nœuds existants sont cités), valeur
  qui n'est pas un ensemble de réglages, nœud qu'un lien remplace. L'ancien refus « un nœud pipeline
  n'a pas de réglages » est remplacé par eux ;
- **référence servie** : l'entrée de palette porte ses `members` (id déployé, rôle, libellé,
  réglages) — `studio/services/pipeline_nodes.pipeline_palette_nodes` ;
- **inspecteur** (`wama-studio.js`, `mountPipelineOverrides`) : chaque membre réglable, rendu par le
  rendu COMMUN (`WamaParams.render`, contexte `item`) sur la référence ; le geste n'écrit que le
  réglage touché (règle de `sync`), une valeur rendue égale à la référence n'est plus propre ; sous
  chaque ligne propre, « Propre à ce nœud — le pipeline : … » et **« Reprendre celle du pipeline »**
  (le choix ligne par ligne) ; un bloc **« Alignement sur le pipeline référencé »** reprend tout ; une
  surcharge ORPHELINE se signale avant le lancement, avec « Les retirer » (remarque de Monde Data) ;
  un membre qu'un lien remplace le dit — lu sur le serveur (`graph_flow.node_context`, clé
  `replaced`, obtenue en déployant le seul voisinage du nœud par `expand_pipeline_nodes` lui-même :
  la revérification a retiré du JS une seconde écriture de la règle). UN membre ouvert à la fois :
  le rendu commun nomme ses champs
  `wp-item-<réglage>` dans le document.
Gardes : `studio/tests/tests_pipeline_nodes.py` (`PipelineNodeOverrideTest`, lancement et palette
de `PipelineNodeInTheStudioTest`, fonctions pures du canvas en V8) ; page servie vérifiée au
navigateur (serveur jetable, compte de test développeur : valeur propre affichée, reprise, geste
réel, orpheline signalée puis retirée, console sans erreur). ⏳ Ce que la marche ne fait pas : le
geste inverse de la promotion d'un lot (« porter ces valeurs dans le pipeline référencé », qui
écrirait chez son auteur) ; l'état `STALE` d'un nœud dont la surcharge devient orpheline (signalée
dans l'inspecteur seulement) ; la version de la référence (inchangé).
⏳ **L'ordre de la suite, à Fabien (D5, consigné le 2026-11-10)** : six travaux restent — l'épinglage
de la version référencée (et le signal « le pipeline référencé a changé »), l'export avec sa
dépendance déclarée, l'état imbriqué dans « Contenu », la vérification de visibilité au partage,
l'état `STALE` d'une surcharge orpheline, le geste inverse de la promotion. L'ordre proposé par le
concile (ci-dessus : version → export → état imbriqué → partage) ne place pas les deux derniers.

**3.2 Le degré de liberté de chaque process** (champ à ajouter au nœud) :

| degré | sens | exemple |
|---|---|---|
| `required` | exécuté quand on lance le pipeline | la transcription du transcriber |
| `optional` (+ `default: on/off`) | l'utilisateur l'active ou non — c'est une **option** d'aujourd'hui | diarisation, résumé, cohérence (`transcriber/models.py:32,64-69,75`) |
| ~~`open` (+ catalogue autorisé)~~ | ~~une **place à composer**~~ — **retiré le 2026-10-21, voir ci-dessous** | |

Une app Médias = `required` + `optional` ; ajouter ou retirer une étape à une app = **modifier son
pipeline**, pas son code. Une app Lab = `required` (éventuellement par étages). ~~Le Data Analyzer =
une place `open`. **Un seul formalisme, trois degrés de liberté.**~~

> ⚠ **Corrigé le 2026-10-21 (Fabien) — pas de troisième degré : `open` désalignait.** *« Le
> fonctionnement pipeline est l'unité dans tout WAMA. »* Mesuré : un pipeline est un graphe
> `{nodes, links}`, vide valide (`builtin/pipeline.validate_pipeline_body`) ; le Studio en compose un
> depuis un canvas vide sans aucun degré ; une card sans process est déjà `PENDING`
> (`process_runs.aggregate`). **Une card porte son pipeline dans tous les mondes**, et il FLUCTUE déjà
> en Médias : le composer réalise, par card, une partie de ce que l'app déclare — selon le modèle
> (`applies` : partition planifiée ou extraite), l'installation (`available`) et la card elle-même
> (`toggle` : la partition complète, cochée après coup et jouée seule). Le pipeline RÉALISÉ d'une card
> est `AppPipeline.applicable(item)`, lu par une seule lecture (`pipeline_of`). La card du Data
> Analyzer suit la même règle ; seule la SOURCE de ses process s'étend : ceux que l'app déclare **plus
> ceux que la card a ajoutés** au fil des gestes (un même calcul peut y figurer deux fois, réglé
> autrement). Le degré reste `required` / `optional`. Ce qui s'ajoute se choisit par la palette du
> Studio et le typage des liens — aucune liste « autorisée » à déclarer.
> **Un seul formalisme, deux degrés ; le pipeline d'une card fluctue dans tous les mondes.**

**3.2bis Le pipeline d'une card, AJUSTABLE par l'utilisateur — cadrage du 2026-10-29 (Fabien).**
*« Le fonctionnement actuel est très bien, il ne faut surtout rien casser, ni rien réinventer. On
veut aligner les mondes et permettre aux utilisateurs d'ajuster ou placer leurs propres pipelines
dans une application commune. »* Une card porte déjà son pipeline et il fluctue déjà (3.2) ; ce qui
manque est le GESTE : aujourd'hui le pipeline se déclare en code (`register_app_pipeline`) et ne
s'ajuste, ne se remplace ni ne s'importe sans repasser par lui.

- **Forme** : celle qui existe, le graphe `{nodes, links}` du Studio (`AppPipeline.graph()`), qu'on
  ouvre depuis le pipeline de l'app (manifeste `pipeline`, `extract_pipeline`), qu'on ajuste et
  qu'on enregistre comme pipeline d'utilisateur (`StudioPipeline`).
- **Construction** : `AppPipeline.extended(graph)` — le pipeline ÉTENDU de la card, le mot du 3.2
  (« seule la SOURCE de ses process s'étend ») ; ~~`variant`~~, renommé à la revérification du
  29/10 : une **variante** est une card dupliquée liée à sa source (`WAMA_COLLABORATION §7`), un
  autre objet. Les process DÉCLARÉS gardent leur `ProcessSpec`,
  retrouvé par sa clé — leurs conditions (`applies`, `available`, `eta`…) sont du code, qu'un graphe
  ne porte pas : on ne les reconstruit jamais de lui. Seuls les nœuds AJOUTÉS deviennent des process
  neufs, lus par la lecture qui existe (`pipeline_decl.process_specs`). Un graphe qui n'ajoute rien
  rend **le pipeline déclaré lui-même** (identité) : ouvrir le pipeline d'une app au Studio puis
  l'enregistrer tel quel ne change rien à la card — tenu pour chaque app
  (`tests_process_pipeline.EveryAppPipelineTest`).
- **Règle 1 (validée le 29/10)** : aucun process déclaré ne se retire du pipeline d'une card ; un `optional`
  se décoche déjà (son interrupteur, `toggle`).
- **Règle 2 (validée le 29/10)** : un process s'ajoute EN AVAL ou EN DÉRIVATION des process
  déclarés, jamais avant ni entre eux — les amonts d'un process déclaré restent ceux qu'il déclare.
  C'est ce qui rend l'ajout SÛR : l'amont de chaque process déclaré, donc ce que lit sa glu
  (`upstream_output`, `read_upstreams`), est inchangé.
- **Le PRÉ-PROCESS (question de Fabien, 29/10) — envisageable, pas encore sûr.** Le moteur sait déjà
  en jouer : ce sont des pré-process DÉCLARÉS que le nivellement et le débruitage devant la
  transcription, l'extraction de partition devant le rendu, lus par `upstream_output` / `input_of`.
  Le risque est dans les GLUS : elles lisent leur entrée par le pipeline DÉCLARÉ (la constante
  `PIPELINE` du module : `transcriber/workers.py:495`, `:550`, `composer/tasks.py:563`) ou par le
  champ de la card (les autres apps) — un pré-process ajouté serait joué, puis ignoré sans un mot.
  Il s'ouvrira process par process, quand sa glu lira son entrée par le pipeline DU LANCEMENT ; une
  propriété à MESURER sur la glu, pas à déclarer. ⚠ Un pré-process qui change de type (vidéo → audio)
  étend aussi ce que la card accepte (`covering_inputs`, `_bridges`) : à traiter avec lui.
- **Un process ajouté** est une fonction du catalogue qui n'est l'étape d'aucune app
  (`process_of_function`) ; il ne porte aucun champ de l'élément (interrupteur, sorties, lecture de
  l'amont, modèle de la card, surveillés, chemins de code) — la card n'a pas de champ pour lui.
  Tout refus se dit en nommant le nœud (`ValueError`). Le graphe passe par le validateur du kind
  (`validate_pipeline_body` : identifiants, liens vers un nœud inconnu) ; un cycle est refusé par
  le constructeur d'`AppPipeline`, comme pour un pipeline déclaré.
- **Marches** (une validation de Fabien entre chacune) :
  1. ✅ le moteur — `extended`, ses deux règles, la garde d'identité par app (2026-10-29) ;
  2. ✅ la card PORTE son pipeline étendu — ✅ **forme ci-dessous VALIDÉE par Fabien le
     2026-11-10** (« je valide les marches 2 et les méta-process, on y va »), ✅ **codée le
     2026-11-11 avec la marche 3** : `PipelineExtension` + `common/services/card_pipelines.py` ;
     `pipeline_of(item)` rend le pipeline de la card (lu une fois par card, une requête par page) ;
     le squelette le joue (`card_pipeline(strict=True)` : un ajout que le pipeline d'aujourd'hui
     refuse fait échouer le lancement en le disant) ; la ligne suit `duplicate_instance`, part par
     `release_card_files`, est balayée par `forget_orphans` ; dans un lot, l'ajout voyage dans la
     charge utile promue sous `@pipeline` (gardé par une fille qui s'en écarte, sous la portée
     « garder les valeurs personnalisées »). `extended()` admet le nœud `pipeline` (méta-process :
     déployé pour le compte de la card, `card_pipelines.resolver_for` ; membres = fonctions sous
     les règles d'un process ajouté) et garde les réglages des nœuds ajoutés (`added_params`,
     rendus par `graph()`). Gardes : `tests_process_pipeline` (`ACardExtendedPipelineTest`,
     `ACardCarriesItsPipelineTest`), `tests_batch_views` ; **forme revue à la revérification du 29/10**, avant
     tout code. La proposition d'origine (« une table qui DÉSIGNE un pipeline par sa clé de
     manifeste, numérique → `StudioPipeline` ») ne tenait pas, pour trois raisons mesurées :
     ① un `StudioPipeline` est un objet de TRAVAIL de son auteur, modifiable, supprimable et
     partagé à part (`studio/models.py`) — le désigner ferait changer ou casser la card sans
     elle ; l'exécution du Studio fait déjà l'inverse : graphe FIGÉ au lancement, lien de
     provenance à côté (`StudioRun.graph` + `pipeline`) ; la card « porte un manifeste
     `pipeline` » (6.3), ② chargé, pas désigné (2.3 ②) ; ② garder le graphe ENTIER figerait aussi
     les process déclarés : la première évolution du pipeline de l'app (un process ajouté en
     code) rendrait toutes ces cards illisibles (règle 1) — la card ne garde que ce qu'ELLE
     ajoute (nœuds ajoutés, leurs réglages, leurs liens), recomposé au pipeline déclaré DU
     MOMENT ; ③ dans un lot, le pipeline se règle sur la mère et se promeut (5.3) : la charge
     utile promue (`BatchSettings`, `promote_payload`) doit le porter, une fille ne s'écarte que
     par le geste de surcharge existant.
     Forme proposée, à valider : une table commune adressée comme `ProcessRun` et
     `BatchSettings` (`app`, `object_type`, `object_id` — pas une instance de pipeline neuve,
     décision n°1 : l'instance reste l'élément) qui garde **ce que la card ajoute** (au format du
     body du kind `pipeline`) et sa provenance (`source` `{type, ref}` de l'enveloppe, p. ex.
     `StudioPipeline:12`) ; `pipeline_of(item)` rend `pipeline.extended(...)` ; `run_item_task`
     garde son argument `pipeline=PIPELINE` (le déclaré, aux dix apps et au générateur) et joue
     `pipeline_of(item)` quand il l'étend. La ligne suit la duplication et part avec la card
     (`release_card_files` → `process_runs.forget`, balayage `forget_orphans`), comme les lignes
     d'exécution. ⚠ Couplée à la marche 3 : un process ajouté sans glu est refusé au lancement
     (`_selected_steps`, « process sans glu ») — les deux se livrent ensemble ;
  3. ✅ la glu COMMUNE d'un process ajouté — l'exécuteur de fonction du Studio
     (`studio/tasks._run_pure_function`) remonté au moteur ; sa sortie sur sa LIGNE (`output_ref`,
     la card n'a pas de champ pour elle) ; en Data, écrite dans le `.wdat` de travail
     (`WAMA_DATA_WORLD §11.8 ⑩`). ✅ **Codée le 2026-11-11** : `common/services/function_process.py`
     (`run_pure_function`, que le Studio appelle désormais ; `with_added_glues` donne sa glu à
     chaque process ajouté PUR — une fonction rattachée à une app reste « process sans glu »).
     ⭐ **Révisé par Fabien le même jour : TOUJOURS un `.wdat` transitoire**, bac à sable des
     traitements, quelle que soit la source ; les données TRANSITENT, aucune valeur dans la base de
     WAMA ; écrire dans la source est un geste de l'utilisateur (`WAMA_DATA_WORLD §11.8 ⑩.2`). La
     ligne garde l'ADRESSE (`output_ref` = le fichier de travail de la card, un par card, dossier
     temporaire de son propriétaire ; `output_summary['table']`) et l'empreinte du CONTENU ; le
     FORMAT est celui du monde inscrit (`register_work_store` — le monde Data y inscrit
     `wama_data/work_file.py`), le substrat ne cite aucun monde. Entrées : ce que les amonts LUS
     ont rangé, attribué aux ports par leur type ; un port requis non alimenté est un refus nommé.
     Méta-process : ses membres dans l'ordre de son sous-graphe, une ligne de nature `pipeline` ;
     un lien interne qui NOMME son port y entre, comme à l'exécuteur du Studio pour le même
     sous-graphe. *Revérifié le même jour : la glu ignorait ce `to_port` et la facette estimateur
     n'était posée que par l'exécuteur du Studio — elle l'est désormais par `run_pure_function`
     (`ThePureFunctionDoorTest`) ; l'adresse de la card est celle de `process_runs`, plus une copie.*
     ⏳ Entre deux process AJOUTÉS, la donnée passe par le `.wdat`, qui ne garde que les unités
     des colonnes : la facette estimateur n'y survit pas (elle voyage entre les membres d'un
     méta-process, en mémoire) — à porter au format quand une fusion d'estimateurs sera ajoutée à
     une card.
     Gardes : `AnAddedProcessRunsByTheCommonGlueTest`, `wama_data.containers.tests_containers`
     (`WorkFileTest`, tables non temporelles). ⏳ La recopie d'une table de la SOURCE connectée et
     le geste de REPORT par comparaison viennent avec la card du Data Analyzer ;
  4. ✅ la photo d'un process ajouté lit les réglages de son NŒUD (il ne surveillait que ses
     amonts). **Codée le 2026-11-11** : `AppPipeline.node_settings`, sous la clé `@node` de la photo
     (`NODE_KEY`, une clé en `@` comme l'empreinte des amonts : elle se compare toujours) — les
     réglages du nœud tels que la fonction les reçoit (`FunctionSpec.call_params`, donc typés :
     « 10 » et 10 ne périment rien) ; pour un méta-process, chaque membre de son sous-graphe DÉPLOYÉ
     avec sa fonction — la surcharge de la card comme un changement de l'auteur du pipeline référencé
     (relu à chaque lancement, décision du 2026-11-06) périment sa ligne, puis son aval par la cascade
     commune. Gardes : `test_a_setting_of_an_added_process_stales_it_and_its_downstream_only`,
     `test_a_module_is_stale_when_its_override_or_its_referenced_pipeline_changes` ; contre-épreuves
     (photo retirée, typage retiré, fonction du membre retirée) : rouges. Aucune ligne existante
     concernée (0 ajout en base le jour même) ;
  5. ⏳ le geste à l'écran (ouvrir le pipeline d'une card au Studio, l'enregistrer pour elle).
- **Question de Fabien (29/10) — une card Data à TRÈS nombreux process** (plusieurs découpages,
  plusieurs calculs sur chacun) : *« des méta-process qui portent tous les sous-process — le
  méta-process du Segmenter, et le bouton Paramètres qui ouvre une modale présentant tous les
  process de segmentation demandés ; de même pour les calculs »*. Ce que la route a déjà : les
  **étages = sous-pipelines** (3.4, le cam_analyzer, `analyse` / `calcul`, déclarés comme
  pipelines), le **type de nœud `pipeline`** qui en référence un (3.1 — ✅ codé depuis, marches 1-2
  le 2026-11-02, surcharge des réglages internes en marche 3 le 2026-11-06), la ligne d'exécution qui le connaît
  (`ProcessRun.KIND_PIPELINE`), la ⚙ d'une ligne de la bande réduite aux réglages de son process
  et les sections par process en accordéon dans la modale (5.1, 2026-10-26), la clé d'instance
  pour un même calcul joué une fois par découpage (décision n°3). ⏳ Proposition, à trancher :
  un méta-process = un nœud `pipeline` par MODULE (Segmenter, Calculator), une ligne sur la card,
  sa ⚙ = la modale commune à une section par sous-process. Conséquence pour la marche 2 : la
  règle « seuls des nœuds fonction composent une card » devra admettre ce nœud.
  *Précisé le 2026-11-10 (relecture « a-t-on tout consigné ? ») : la marche 3 du nœud `pipeline`
  donne à cette ⚙ sa forme de DONNÉES (`{<id déployé interne>: {réglage: valeur}}`, celle d'une
  fille de lot) et son rendu par membre (inspecteur du Studio, rendu commun) ; ce qui reste est la
  décision elle-même, puis l'ouverture d'`AppPipeline.extended()` au nœud `pipeline` (⏳ listé en
  fin de marche 2 du 3.1). Toujours à trancher avec la forme de la marche 2 ci-dessus.*
  ✅ **Validé par Fabien le 2026-11-10, avec la forme de la marche 2** : un méta-process = un nœud
  `pipeline` par module, une ligne sur la card, sa ⚙ la modale commune à une section par
  sous-process ; `extended()` admet donc le nœud `pipeline` (ses membres sont des fonctions du
  catalogue, sous les mêmes règles qu'un process ajouté). Même jour, la page d'ÉDITION des
  modules (interfaces de BIND : Segmenter, Calculator) est tranchée : un bouton ✎, un onglet par
  module, onglets COMMUNS à tous les mondes et déduits des surfaces déclarées, la ⚙ et l'onglet
  éditant la même donnée (cette marche 2) ; écrire le pipeline de la card depuis une surface est
  la marche 5 — `WAMA_DATA_WORLD §11.8 ①` ; intention d'ensemble (app complète, site
  simplifié) : `WAMA_VISION_COMPLET §3.6`.

**3.3 Réglages et péremption.** Chaque process porte le schéma de SES réglages (le `params.py` de
l'app pour un process d'app, `FunctionSpec` pour une fonction) et la liste des réglages qu'il
**surveille** (`watched`, repris de `cam_analyzer/utils/pass_tracking.py:38`, `class Pass(ProcessSpec)` `:65`). Un réglage non
surveillé ne rend rien périmé : c'est voulu (yolo ne surveille pas `target_classes`, le filtre est à
la lecture).

**3.3bis UNE forme de réglages, UN rendu, UNE coercition, UNE déclaration de nœud — dans tous les
mondes** (route tracée le 2026-10-11, demande de Fabien : *« trouver la bonne route pour que tout
soit aligné dans tous les mondes en schéma-driven, tout descriptif et auto-généré »*).

Le point 3.3 dit QUE chaque process porte le schéma de ses réglages ; il ne dit pas SOUS QUELLE
FORME. Mesuré le 2026-10-11 : un réglage de process ou de nœud suit **cinq chemins**, sous **quatre
formes** (`Param`, `ParamSpec`, le `params_spec` du Studio, du HTML écrit à la main), rendu par
**trois moteurs**, coercé par **deux règles** — et une seule de ces chaînes est la cible.

| d'où vient le réglage | forme | rendu | coercition |
|---|---|---|---|
| process d'app Médias (card, ⚙ par process, volet) | `Param` (`<app>/params.py`) | `WamaParams` | la borne unique du schéma (`coerce_params`, `coerce_schema_values`) |
| la même app, nœud du Studio | `params_spec` du studio, projeté par `generic_runner._node_params_spec` (`generic_runner.py:190-223`) : contexte `item` seul, un curseur devient un champ texte, un interrupteur un select Oui/Non ; `show_if`, groupes, aides, `cap_from`, `display_format` PERDUS | `renderNodeParams` (`wama-studio.js:606-665`) | la porte des outils (`execute_tool`) |
| fonction (Data ; process d'app au catalogue) | `ParamSpec` (`function_catalog.py:28-38`), projeté en `params_spec` par `studio/views.function_node_params_specs` (`:91-126`) : la description devient le libellé, un nombre un champ texte | `renderNodeParams` | `studio/tasks._coerce_params` (`:229-250`) — le type seul, **bornes ignorées** |
| nœud intégré (entrées, sorties) | listes écrites à la main dans `studio/views.api_run_options` (`:227-270`) | `renderNodeParams` | aucune |
| passe Lab (cam_analyzer) | champs du profil `AnalysisProfile`, **modale écrite à la main** (`cam_analyzer/templates/cam_analyzer/index.html:410-680`) ; ce que surveille une passe est listé à la main (`pass_tracking.py:77-133`), là où une app Médias le DÉRIVE de `Param.stales` (`process_pipeline.declared_stales`, `AppPipeline.watched_of`) | HTML + `index.js` | la vue du profil |

Et un nœud intégré se déclare à **quatre endroits** : la palette (`wama-studio.js:27-74`,
`BUILTINS`), son rôle (`manifests/builtin/pipeline.py:36-37`), ses réglages (`studio/views.py:227-270`, remplacé par R1 — cf. ci-dessous),
son exécution (`studio/tasks.py` : `SOURCE_HANDLERS` et branches par nom de nœud). ⚠ Les deux nœuds
Data de la 1ʳᵉ marche de P7 (`7159838e`) y ont ajouté une **citation du monde Data dans le
substrat** — `studio/views.py` et `studio/tasks.py` importent `wama_data` —, le défaut que
`AGENTS.md` nomme (« le registre ne connaît jamais ses producteurs ») : introduit le 2026-10-11,
retiré par R2 ci-dessous. *(Depuis R1, 2026-10-12, les réglages des nœuds intégrés vivent dans
`studio/services/node_params.py` : c'est lui, et non plus `views.py`, qui cite `wama_data` pour les
formats d'export ; `tasks.py` inchangé.)*

**La route — six règles.**
1. **La forme est `Param`** (`common/utils/param_schema.py`). Tout ce qui a des réglages les EXPOSE
   sous cette forme : process, nœud, passe, profil. Aucun format d'UI propre à une surface.
2. **Une déclaration, des projections SANS PERTE.** `ParamSpec` reste la forme de DÉCLARATION d'une
   fonction : c'est un contrat sérialisé (kind `function`, clés des protocoles Data figées par
   `WAMA_DATA_WORLD`, `UserFunction.params`). Il se PROJETTE vers `Param` par UNE brique de
   `param_schema`, sans perte : tout ce qu'il dit (type, défaut, bornes, choix, unité, aide), `Param`
   sait le dire. Ce que `ParamSpec` ne dit pas encore et que l'interface réclame (un libellé court)
   s'AJOUTE à `ParamSpec` — champ optionnel, corpus régénéré dans le même commit —, jamais au pont.
3. **Un rendu : `WamaParams`**, sur toutes les surfaces : modale ⚙ (card, lot, process), volet droit,
   inspecteur du Studio, modale d'un profil Lab. `renderNodeParams` disparaît (§11 #3, §10.2). Un type
   de champ qui manque — choisir un média de la médiathèque, aujourd'hui `media_picker` propre au
   Studio — devient un renderer COMMUN (`WamaParams.registerRenderer`), offert à toutes les surfaces.
4. **Une coercition : `coerce_schema_values`** (types + bornes du schéma), au lancement d'un nœud de
   fonction comme à la porte des outils. `studio/tasks._coerce_params` disparaît.
5. **Le PORTEUR des valeurs se déclare ; le schéma ne change pas avec lui** : l'élément (Médias, une
   colonne par réglage), le profil (cam_analyzer), les `params` du nœud dans le graphe (Studio, et la
   card du Data Analyzer, qui porte un pipeline composé). `process_runs.snapshot` lit déjà les trois
   (`process_runs.py:87-98`). Ce que surveille un process se DÉRIVE de `Param.stales` partout, Lab
   compris.
6. **Un nœud intégré = UNE déclaration**, enregistrée par son MONDE (comme une fonction l'est par son
   `function_specs`) : rôle `source`/`sink`, ports, schéma `Param`, exécuteur. La palette,
   `node_kind`, l'inspecteur et l'exécuteur la LISENT.

Ce qui en résulte, sans une ligne par app ni par monde : le ⚙ d'un process Data sur la card du Data
Analyzer, le volet droit, l'inspecteur du Studio et la modale du profil Lab rendent le MÊME champ,
avec les mêmes bornes, depuis la même déclaration ; le générateur n'a qu'une forme à émettre.

**Marches** (§11, ligne P7a) :
- **R1** — le pont `ParamSpec → Param` ; l'inspecteur du Studio par `WamaParams` pour TOUS ses nœuds
  (apps : leur schéma ENTIER au contexte `item` ; fonctions : le pont ; intégrés : un schéma `Param`) ;
  la coercition unique ; `media_picker` en renderer commun. Retire `_node_params_spec`,
  `function_node_params_specs`, `with_catalog_options` (un select `catalog` se remplit seul, par
  l'endpoint commun, transverse — `accounts/tests/tests_access_points.py:83`), `renderNodeParams`,
  `_coerce_params`. L'`extra_params_spec` de l'avatarizer (`generic_runner.py:86-89`) devient un
  `Param`. N'arbitre rien de neuf : applique 3.3, F3 et §10.2.
- **R2** — la déclaration unique des nœuds intégrés (règle 6) ; les deux nœuds Data s'enregistrent
  depuis `wama_data` ; la palette lit le registre.
- **R3** — Lab : un module `params` du cam_analyzer (à créer), dérivé d'`AnalysisProfile` (`derive_from_model`, `stales`
  par passe) ; `Pass.watched` ne garde que le hors-schéma ; la modale du profil passe au cycle commun
  (`settingsModal`). Puis le face_analyzer (réglages écrits à la main dans `video.html` et
  `realtime.html`, aucun schéma).
- **R4** — la card du Data Analyzer : le ⚙ d'un process rend le schéma de sa fonction (pont,
  `stales=(process,)`), les valeurs vivent dans les `params` de son nœud ; dépend du pipeline porté
  par la card.

**À valider par Fabien avant R2-R4** : (a) un `label` court ajouté à `ParamSpec` (règle 2) ; (b) le
domicile du registre des nœuds intégrés (proposé : à côté de `SOURCE_NODES`/`SINK_NODES`,
`manifests/builtin/pipeline.py`) ; (c) l'ordre de R3 (Lab) et de R4 (Data).
**Gardes à écrire avec R1** : tout nœud que le Studio offre a un schéma `Param` que `WamaParams` sait
rendre (aucun type inconnu) ; puis un critère de grille « aucun écran de réglages hors `WamaParams` »,
sur le modèle de `settings_modal_cycle`.

✅ **R1 LIVRÉE le 2026-10-12** (demande de Fabien : *« méticuleusement, en profondeur et parfaitement
aligné sur le fonctionnement de WAMA, universel, commun et portable à tous les mondes »* ;
`REMOVAL_LEDGER R116`). Ce qui est en place, règle par règle :
- **Règle 1-2 — la forme et le pont.** `param_schema.param_from_spec` projette un `ParamSpec` en
  `Param` sans rien perdre ni inventer : `float`/`int` → nombre (grille de 1 pour un entier, `step:
  'any'` pour un décimal — sans lui un champ nombre n'accepte que des entiers), `bool` → interrupteur,
  `enum` → select, `str` → texte, `json` → zone de texte ; défaut, bornes, unité, choix ; la
  description devient l'AIDE, le libellé est la CLÉ tant que (a) n'est pas tranchée. Un type inconnu
  LÈVE (plus de repli en champ texte). `FunctionSpec.param_schema()` l'expose.
  ⚠⚠ **Mesuré en écrivant le pont** : 20 déclarations sur 131, dans quatre fichiers
  (`depth_geometry`, `lane_map_matching`, `road_zones`, `cam_analyzer/function_specs`), passaient
  `ParamSpec(k, t, d, lo, hi, 'm', 'Profondeur…')` : l'unité tombait dans `choices`, la description
  dans `unit`, la description restait vide — sérialisé tel quel au corpus (`"choices": "m"`), affiché
  par le Studio comme une unité. Corrigé à la SOURCE, et rendu IMPOSSIBLE par la forme : tout ce qui
  suit `max` se nomme (`KW_ONLY`). `json` entre au vocabulaire déclaré (`PARAM_TYPES`), où il était
  employé sans y figurer.
- **Règle 3 — un rendu.** L'inspecteur du Studio rend app, fonction et nœud intégré par
  `WamaParams.render(context:'item')` ; une app y apporte son schéma ENTIER et ses groupes
  (`groups_for_app`, convention `<X>GROUPS_JSON`). `media_picker` est un renderer COMMUN (désignation
  `onPick`, plus de téléchargement du fichier choisi) ; un nombre affiche son UNITÉ ; `isGesture`
  distingue une décision de l'utilisateur d'une recharge d'options (le graphe et son historique
  d'annulation n'enregistrent que les décisions). Les selects `catalog`, `voices` et désormais
  `avatar_gallery` (endpoint `avatarizer:api_avatar_gallery`, la liste que résout
  `designate_named_avatar`) se remplissent par l'endpoint COMMUN de leur source.
- **Règle 4 — une porte.** `param_schema.schema_refusals` / `checked_values` refusent en nommant ce
  qu'aucune coercition ne rend applicable — choix hors liste, nombre ILLISIBLE (la coercition le
  remplaçait par le défaut), nombre hors de sa grille (jugée sur la valeur bornée) — puis typent et
  bornent. Lue PARTOUT : la porte des outils (`execute_tool`, qui composait à la main), le lancement
  d'un graphe (AVANT dispatch), l'exécution d'une fonction (`FunctionSpec.call_params`, pure ou
  rattachée), d'un nœud intégré (ses interrupteurs arrivaient en `'1'`/`''`), et le moteur de vue du
  monde Data (`wama_data/view.apply`).
- **Règle 5** : le porteur des valeurs reste les `params` du nœud ; l'ex-`extra_params_spec` de
  l'avatarizer est un `Param` (son avatar est une ENTRÉE de la card, pas un réglage de l'app : il reste
  propre au nœud tant que le nœud ne lit pas son port image).
- **Gardes** : `studio.tests.tests_node_settings` (tout nœud offert — 141 — a un schéma que `WamaParams`
  sait rendre, toute source d'options résolue ; refus avant dispatch, contre-épreuve ; plus aucun
  rendu propre au Studio ; V8 sur le script SERVI), `tests_param_bridge` (déclarations bien formées,
  projection sans perte, porte), `tests_wama_params_fields` (V8 : unité, `media_picker`, geste).
- ⏳ **Reste, nommé** : le **critère de grille** « aucun écran de réglages hors `WamaParams` » — il
  mesure les APPS, et sa première cible est la modale écrite à la main du profil Lab (R3) : il
  s'écrit avec R3. Les libellés des nœuds intégrés vivent encore à deux endroits (palette JS,
  `node_params`) : R2.

✅ **R2 LIVRÉE le 2026-10-18** — arbitrages (a) et (b) actés par Fabien le 2026-10-14, ordre R2 → R4
→ R3 ; puis D1, D2, le point 5 et le périmètre élargi le 2026-10-18 (*« ce qu'on veut, c'est pouvoir
régler les nœuds dans le Studio, ce qui n'est pas le cas actuellement »*), après confrontation avec
la session Studio. Mesuré le jour même, sur le serveur vivant et en base : un nœud sélectionné dans
les 10 à 15 premières secondes ne montrait AUCUN réglage, sans rien dire ; un réglage montré
n'atteignait pas toujours l'élément ; un geste enregistrait l'instantané de tous les champs.
- **Règle 6 — un nœud intégré, une déclaration.** `manifests/builtin/pipeline.BuiltinNode` +
  `register_builtin_node` (registre `pipeline_nodes` de `registries.py`) : rôle, libellé, icône,
  ports, réglages `Param`, exécuteur. Le Studio inscrit texte, médiathèque, ~~jeu de données~~ et
  sortie (`studio/services/builtin_nodes.py`), le monde Data sa base connectée et son export
  (`wama_data/functions/io/nodes.py`) — le substrat du Studio n'importe plus `wama_data`.
  ⚠ **Corrigé le 2026-10-22** (revérification, décision de Fabien) : le « Jeu de données » se
  déclarait `data` et restait inscrit par le Studio — R2 l'y avait laissé parce qu'il n'importait
  pas `wama_data`, et il lisait son fichier par un second décodeur (`pandas.read_csv`, CSV seul). Il
  est inscrit par le monde Data et lit par son lecteur tabulaire, via le pont
  (`frames.frame_from_table`, capacité `SourceReader.table`) ; la garde lit le monde DÉCLARÉ de
  chaque nœud au module qui l'inscrit (`tests_node_settings.test_each_world_registers_its_own_nodes`),
  plus une liste de clés. La palette
  (le catalogue `/studio/api/nodes/` les sert), `node_kind`, l'inspecteur, le lancement (libellés du
  refus compris) et l'exécuteur les lisent. Retirés : `SOURCE_NODES`/`SINK_NODES`, `BUILTINS` du JS
  (avec « Batch de prompts », que rien n'exécutait), `SOURCE_HANDLERS` et les branches par nom de
  nœud, la liste de libellés du refus (`REMOVAL_LEDGER R144`). Les types qu'accepte la sortie et
  que produit l'import de médias dérivent de `app_registry.MEDIA_CATEGORIES` (la palette JS en
  recopiait une partie, sans `archive` ni `score`) ; les ports ont la forme de `studio_node_ports`.
- **D1 — la déclaration d'un process hors des valeurs.** Un nœud de pipeline porte `params` (les
  VALEURS décidées) et `process` (la DÉCLARATION exportée par un registre : degré, surveillés,
  sorties, GPU, part, étage…). `AppPipeline.graph`, `pass_tracking.pipeline_graph`, l'aller-retour
  canvas ↔ manifeste, le générateur (`pipeline_decl.process_specs`), le canvas JS et le corpus
  (13 pipelines + le brouillon Writer) suivent ; le point 3.2 le prévoyait.
- **D2 — un process Médias est l'étape de sa card.** Le nœud `function:<app>.<process>` montre les
  réglages de la ⚙ de cette étape (`watched_of`, lus au schéma de l'app —
  `process_pipeline.process_of_function`) ; l'exécuteur les écrit sur l'élément désigné puis lance
  l'étape par `start_<app>(id, process=…)`, comme le ▶ de l'étape (`tasks._run_app_process`). Avant :
  l'identifiant que réclame la tâche, en champ texte, et la tâche ENTIÈRE de l'app. L'écriture
  passe par l'ÉCRIVAIN de réglages de l'app, celui que sa route d'élément et son lot partagent,
  inscrit par sa fabrique de lot et lu hors requête (`batch_views.write_element_settings`) —
  ramené à la revérification : un premier jet posait les valeurs par `setattr`, sans les règles
  propres aux apps. Contrat générique : il écrit ce que la route ⚙ écrit, pour chaque app
  (`tests_item_settings_contract`).
- **Ce qui est affiché arrive.** Trois outils de création sans `**params` (enhancer, reader,
  avatarizer) perdaient en silence 11 réglages que l'inspecteur montrait : portés sur la forme des
  sept autres (`schema_model_kwargs`). Le composer réduisait toute durée à 30 s (`min(30.0, …)`) :
  plafond désormais celui du modèle (`clamp_duration`).
- **Seul le réglage décidé s'enregistre** (point 5) : un geste écrit LA clé touchée (la ligne
  `data-param-row` la nomme, curseur composé compris), jamais l'instantané qui figeait les défauts
  de l'app ; le reste suit la cascade, comme la ⚙ d'une card. L'exécution type les valeurs par la
  porte commune.
- **Les réglages arrivent avec le catalogue** (points 1 et 4) : `api_nodes` les sert, sous son
  filtre d'accès (`api_run_options` l'ignorait, `REMOVAL_LEDGER R143`) ; l'inspecteur dit toujours
  « chargement », « catalogue indisponible » ou « aucun réglage ». Les 9,6 s venaient de
  `function_catalog.load_all`, appelé 142 fois et qui recherchait chaque fois les modules déclarants
  absents (9 697 `stat` sur `/mnt/d`) : balayage mémorisé (0,58 s puis 0,09 s), `rescan=True` pour
  l'actualisation du registre `functions`.
- **Les jumelles** (point 2) : une jumelle sans outil de création n'est plus offerte à la palette
  (la règle du lancement, `runners.runner_for`) — elle y figurait sans réglages et le lancement la
  refusait. ~~⏳ Les rendre exécutables est un manque du GÉNÉRATEUR (l'outil `add_to_<jumelle>`).~~
  ✅ 2026-10-29 : `add_to_<jumelle>` dérivé de l'outil de la source, re-ciblé par `app_label`
  (`tool_api._register_twin_creators` `tool_api.py:4707`, `generic_runner._twin_can_create` `:110`,
  §11 #40) — par dérivation, pas par le générateur.
- **Gardes** (`studio.tests.tests_node_settings`, toutes à contre-épreuve rouge sur HEAD) : chaque réglage
  affiché d'un nœud d'app arrive sur l'élément créé par le runner (création réelle, valeurs
  DÉCIDÉES ≠ défaut) ; durée du composer ; réglages de chaque étape = ceux qu'elle surveille (50
  étapes) ; étape lancée comme le ▶, élément d'un autre compte refusé ; registre lu par la palette,
  chaque monde inscrit les siens, aucun nœud écrit en JS, aucun import de `wama_data` dans le
  Studio ; un seul réglage enregistré par geste ; `process` gardé par le canvas.
  `tests_function_catalog_scan` (balayage mémorisé). Geste nocturne **`studio.node_settings`** —
  déposer le Converter, le régler au clavier, enregistrer, recharger, lancer : l'élément porte la
  valeur. Vert sur un serveur de dev au code neuf, rouge avec le script d'avant.
- ~~⏳ **Reste, nommé** : le Converter, au Studio, ne montre que 2 de ses 20 réglages […] décision à
  prendre (déduire la nature de l'entrée branchée, ou la faire choisir au nœud).~~ ✅ Soldé le même
  jour par **R2bis** ci-dessous (le graphe porteur des valeurs) — « la faire choisir au nœud » était
  exclu par `MODES_QUEUE_UX §2bis` (la machine classe, pas l'utilisateur). Le libellé court de
  `ParamSpec` (arbitrage (a)) n'est pas encore posé : il vient avec R4, son premier consommateur.

✅ **R2bis LIVRÉE le 2026-10-18 — le GRAPHE porteur des valeurs (règle 5)**. Demande de Fabien : *« ça
doit être universel, applicable partout et parfaitement aligné sur le fonctionnement de WAMA ; ça
m'étonne que seul le converter soit concerné »*. Diagnostic revérifié : un problème de TYPAGE DES
ENTRÉES, commun à toutes les apps — un nœud connaissait les types que son port ACCEPTE, jamais ceux
de ce qui lui est BRANCHÉ. Mesuré avant : Converter 1 réglage visible sur 19 ; Avatarizer 4 sur 9 (la
voix jamais, et un lien « Texte » refusait le lancement) ; les étapes `summarize` / `diarize` /
`coherence` cachaient leurs réglages pour toujours (leur interrupteur absent du nœud).
- **Aucune déclaration neuve** : ce que reçoit un nœud se range dans les champs que l'app déclare
  DÉJÀ — `source_type` / `source_text` de sa spec de détail (`detail_registry`), `ProcessSpec.toggle`
  pour une étape, les porteurs cachés (`type='hidden'`) que lisent les conditions de sa ⚙. Seul ajout :
  `source_text: 'text_content'` à la spec de l'avatarizer, dans la forme existante. Un `from_input`
  envisagé d'abord aurait été un second langage pour la même donnée.
- **Un parcours, pas deux** : `studio/services/graph_flow.node_flows` est le parcours topologique que
  faisait seul `launch.diagnostiquer_chainage` (champs des fonctions pures, `champs_apres` : « c'est
  CE parcours qu'on étend ») ; il porte aussi les TYPES de chaque sortie et le TEXTE d'une saisie, et
  le diagnostic lit ses champs ici. Une source dit ce qu'elle fournira d'après ses seuls réglages
  (`BuiltinNode.emits` : la nature du média choisi par la même règle que son exécuteur, le texte
  saisi). `node_context` (route `studio:api_node_context`) rend ce que reçoit un nœud ; l'inspecteur
  le pose SOUS ses réglages — conditions et listes d'options s'en déduisent, un champ fourni par un
  lien est désactivé et dit d'où il vient ; rien ne s'enregistre (l'élément déduit les siennes à sa
  création, comme sur une card).
- **« Inconnu n'est pas vide »** (`launch.diagnostiquer_chainage`) : une nature pas encore connue —
  aucun média choisi, aucun lien, un amont image OU vidéo, une étape sans élément — se porte en
  LISTE, lue « l'une de » par les deux juges de `show_if` (`param_schema._show_if_met` et
  `wama-params.js::met`, champ caché `data-any-of`) et par la source `formats` (formats réunis) :
  le nœud montre les réglages de CHAQUE nature possible, chaque élément appliquera les siens.
- **Une étape de card montre la ⚙ de son étape, par la règle de la card** : `param_schema.
  scoped_names`, jumeau serveur de `wama-params.js::scopedSchema` (garde de parité) — ce qu'elle
  surveille, le champ qui COMMANDE un réglage retenu (l'interrupteur du résumé), les porteurs
  cachés. `node_params.step_schema` la sert au nœud, au contexte et à l'EXÉCUTEUR, qui écrit
  désormais l'interrupteur décidé. L'élément désigné porte ses valeurs (`graph_flow.
  _step_carriers`) : un porteur caché est FOURNI, un réglage montré prend sa valeur ACTUELLE sous
  ce que le nœud décide ; l'élément d'un autre compte n'est jamais lu. ⚠ Ramené à la
  revérification : un premier jet (commité dans `ae4d6db7`) avait sa propre règle — interrupteur
  caché « vrai », jamais écrit —, si bien qu'une étape éteinte sur l'élément (`AppPipeline.
  takes_place`) ne partait pas, quoi que le nœud montrât.
- **Le port de saisie** arrive dans le champ que l'app déclare porter son texte source
  (`generic_runner.port_argument_name` : le port du même nom, sinon `source_text`) — l'avatarizer
  parle depuis un nœud « Texte » (budget `UNWIRED_PORTS_BUDGET` descendu d'un port) ; un nœud
  « l'un OU l'autre » ne réclame plus son entrée principale quand un autre port l'apporte.
- **Le format de sortie du converter est AUTOMATIQUE selon la nature** (décision de Fabien : *« ça
  dépend simplement de l'entrée, il faut reproduire le fonctionnement des applications »*). Six
  voies le décidaient de quatre façons — premier format de la liste (JS du dépôt), dernier employé
  (repli serveur), dernier ou rien (« Envoyer vers »), refus d'un format absent (outil de
  l'assistant, donc le Studio ; conversion rapide), aucun (import par lot). Une règle :
  `format_router.output_format_for` — choix explicite (refusé s'il n'est pas offert) ← dernier format
  employé pour la nature ← défaut de la nature (premier déclaré). Seul un format CHOISI se retient
  (au dépôt comme sur un nœud). L'option vide se lit « Automatique (selon l'entrée) », « — inchangé
  — » en modale de lot seulement (vide = ne pas toucher) ; sur la route d'un élément elle recalcule
  le format (`read_settings_payload(empty_is_value=…)`). Des résultats de natures différentes n'ont
  pas de format commun : le ZIP commun (`batch_views.zip_elements`) range chaque fichier dans le
  sien — le ZIP d'un run du Studio est la passe suivante, acceptée par Fabien.
  ✅ **Livré le 2026-10-20** (consigne de Fabien : *« aligné avec le reste de WAMA, on ne réinvente
  rien »*) : le ⬇ « Télécharger tout » de la barre du Studio (la brique `_download_button.html`,
  `queue=True`, basculée par `WamaGlobalProgress.setDownloadReady`) sert le ZIP des RÉSULTATS d'un
  run — le bout de chaque branche, process dont rien ne part sinon vers une sortie
  (`studio/services/run_results.py`). Chaque card y est écrite par l'écrivain du ⬇ de la file,
  extrait en `batch_views.ResultArchive` pour ranger les cards de PLUSIEURS apps dans une archive
  (rendu late-binding, sorties déclarées, noms déclarés, `?format=`) ; un fichier hors card se
  prend si la LIGNE d'exécution du nœud le désigne (`process_runs.line(run, nœud).output_ref`,
  posé par l'exécuteur — ramené à la revérification : un premier jet le redéduisait du libellé de
  `node_states`) et s'il est lisible par le compte (`resoudre_chemin_lisible`, la règle de
  l'assistant et de l'API). Une donnée calculée en mémoire (fonction pure) ne survit pas au run : elle est NOMMÉE au
  canvas comme non conservée, jamais tue. Garde `studio.tests.tests_run_results` (contre-épreuves
  rouges : bouts = tous les process, card hors écrivain de file, fichier lu sans la règle commune).
- **Le nœud Sortie** ne fait plus CLASSER à la main : les usages admissibles sont ceux du geste
  commun de la médiathèque (`media_library.services.candidate_asset_types`, sa politique
  d'acceptation — ramené à la revérification, un premier jet comparait des catégories) ;
  « Automatique » prend le défaut déclaré pour un puits du Studio (`natures.CATEGORY_DEFAULT` de la
  catégorie du fichier) s'il est admissible ; un usage non admissible est refusé en le disant (le
  défaut fixe `video` rangeait une image comme une vidéo).
- **Mesuré après** (mêmes règles que l'écran) : Converter non branché 19/19 réglages, branché sur une
  image ou une vidéo 10/19 (ceux de sa nature) ; Avatarizer relié à « Texte » 8/9 ; les étapes
  `transcriber.summarize` / `diarize`, `describer.summarize` montrent tous leurs réglages.
- **Gardes** : `studio.tests.tests_graph_flow`, `converter.tests_output_format`,
  `tests_cap_from_js` (liste « l'une de » des deux côtés, formats d'une nature inconnue, parité
  `scoped_names` / `scopedSchema`), `studio.tests.tests_node_settings` (chaque étape = la ⚙ de la card ;
  l'interrupteur décidé au nœud atteint l'élément) — chacune à contre-épreuve rouge, brique
  neutralisée en mémoire ou JS de HEAD rejoué.
- ⏳ **Reste** : la nature qui SUIT l'amont (anonymizer, enhancer : la sortie a la nature de l'entrée ;
  converter : celle de son format) — un amont ambigu se porte en liste d'ici là ; les deux tables
  d'extensions recopiées (`converter/format_router.detect_media_type`, `describer/views.
  detect_type_from_extension`) à ramener à `category_of_path` — ✅ celle du describer le 2026-11-01
  (`REMOVAL_LEDGER R199`) ; celle du converter est sa POLITIQUE d'acceptation, gardée
  (`ROUTE §11 #42`) ; le grisage des modèles par les entrées
  branchées (`WamaInputMatch`) et les colonnes d'une table branchée pour un réglage `column` (Data,
  R4) — le parcours `node_flows` porte déjà ces champs. Relevés à la revérification, ANTÉRIEURS à
  R2bis : `detail_registry.MEDIA_CATEGORY_ROLE` traduit une catégorie en nature d'asset à côté de
  `natures.CATEGORY_DEFAULT` (domicile A′, déclaré pour les puits du Studio) ; le nœud Sortie
  écrit son `UserAsset` lui-même au lieu de passer par `media_library.services.add_file_to_library`,
  et ne lit pas encore l'usage DÉCLARÉ par l'app amont (`result_role`, que `admissible_roles`
  ferait primer) — à ramener avec le ZIP d'un run. ⏳ Toujours dû au 2026-10-20 : le ZIP lit les
  CARDS, pas les assets de la Sortie, donc il n'en dépendait pas ; reste aussi que la Sortie
  COPIE, là où le geste commun DÉPLACE (`export_item_to_library`, décision du 2026-09-27).
  Relevé à la revérification du ZIP, ANTÉRIEUR : le ⬇ d'une card de l'imager à plusieurs images
  écrit son propre ZIP (`imager/views.py`, `download`) à côté de l'écrivain commun
  (`batch_views.ResultArchive.add_elements`, qui lit les mêmes sorties déclarées).

**3.4 Étages = sous-pipelines.** Le champ `stage` de cam_analyzer (`analyse` / `calcul`,
`cam_analyzer.json` lignes 105 et 195) devient une STRUCTURE : deux pipelines (« analyse d'image »,
« calculs ») chaînés et enregistrés comme un pipeline complet. Lancer un étage = lancer un
sous-pipeline.
🔄 **2026-09-29** : les deux étages sont DÉCLARÉS comme pipelines (`cam_analyzer.analyse`,
`cam_analyzer.calcul`, `pass_tracking.PIPELINES`) à côté du complet, et une analyse ne dépend plus
d'aucun calcul (`ortho_recalage` dépendait de `global_tracking` pour ses seuls marquages monde ; elle
les agrège elle-même) — garde `studio/tests/tests_declared_pipelines`. ⏳ Le complet reste À PLAT tant que le
type de nœud `pipeline` (3.1) n'existe pas pour le composer de ses deux étages.

**3.5 Où vivent les pipelines.** Dans le code (registre, pour ceux qu'une app propose), en base
(`StudioPipeline`, ceux d'un utilisateur), au corpus (`manifests/pipelines/`). Une app DÉCLARE son
pipeline dans son `function_specs.py` (`register_app_pipeline`, clé = celle de l'app) — décision
n°11, tranchée le 2026-10-02 (point 9) ; 1ᵉʳ cas hors Lab : `manifests/pipelines/composer.json`.

**3.6 Entrées et sorties.**
- **Entrées** — Médias : les modalités de la card d'entrée (dépôt, URL, médiathèque, lot, dossier,
  live, manifeste). Data : le **registre des lecteurs** (`wama_data/sources/__init__.py:181-236` :
  `tabular`, `trip`, `rtmaps`, `wdat`), selon deux modules **déjà décidés par Fabien** — l'**Importer**
  rassemble des fichiers volants (`.xdf`, `.rec`, `.ros`, `.xlsx/.csv/.txt`) dans un **nouveau
  `.wdat`** ; le **Connector** connecte une base déjà constituée (`.wdat`, `.trip`…), sans la copier,
  récursivement sur un dossier de fichiers de travail (`WAMA_DATA_WORLD §7` du 19/08, `§11.5` du
  24/08). ~~La différence entre connecter et importer est un GESTE non encore décidé — décision
  ouverte n°5.~~ Corrigé le 2026-10-11 : cette phrase du 15/09 présentait comme ouverte une
  distinction consignée depuis août. Une base connectée qui change sous la card relève de `STALE`
  (point 4.3) ; reste à lui donner l'empreinte des entrées connectées (point 9, n°5).
- **Sorties** — un pipeline peut avoir **plusieurs nœuds de sortie**, chacun avec SA déclaration.
  Médias : fichier(s) + formats de téléchargement (`export_binding`). Data : **l'Exporter est un nœud
  de sortie qui porte une `Declaration`** (`wama_data/core/export.py:198-211` : nom, colonnes
  ordonnées, identité, décimation, format) — N exports (tables de données, événements, situations)
  = N nœuds de sortie. La finesse de configuration vit dans la déclaration, pas dans le pipeline, qui
  n'a donc aucune limite à ce sujet.
- **Un pipeline SANS process (entrée → sortie) est valide** : c'est l'export sans traitement
  (« je connecte une base et j'en extrais les tables de situations »). ✅ **Accepté depuis le
  2026-10-11** (§11 #35) : `launch_graph` admet un graphe sans process dès qu'une entrée est reliée à
  une sortie, et le cas cité est exécutable de bout en bout — entrée **`data_connector`** (une base
  ou un dossier de bases, branché sans copie, `wama_data/functions/io/connector.py`) → sortie
  **`data_export`** (ses déclarations sérialisées, `functions/io/export.export_lots` ; destination
  choisie, sinon le dossier connecté — règle `WAMA_DATA_WORLD §11.1` ; aucun fichier remplacé sans
  le demander). Garde : `studio/tests/tests_data_nodes.py`. ⏳ Une base qui entre dans une FONCTION
  (choisir son flux) reste à écrire : c'est un geste de la card du Data Analyzer.

#### 4. Couche 2 — l'EXÉCUTION : une ligne par process, un vocabulaire d'états, un moteur

**4.1 La ligne d'exécution d'un process** — généralisation d'`AnalysisPass` (le suivi de passes
du cam_analyzer ; ses passes sont passées sur cette ligne et le modèle est retiré le 2026-10-04),
qui remplace aussi `StudioRun.node_states` et le couple
`status`/`progress` porté aujourd'hui par chaque modèle d'item :
instance de pipeline (la card) · identifiant du nœud · process référencé (type + clé + version) ·
**clé d'instance** (généralise la colonne `camera` : un process exécuté N fois dans la même card,
une fois par caméra, par fichier…) · état · **photo des réglages surveillés au lancement** · sortie
(pointeur persisté + résumé) · début, fin, durée · erreur · identifiant de tâche.
Nom anglais de l'objet : décision ouverte n°1.
> ⚠ **Lignes ORPHELINES — leur élément n'existe plus.** `process_runs.forget` n'a qu'un appelant,
> `queue_duplication.release_card_files` (le retrait d'une card) : une suppression en cascade, un
> nettoyage de témoins du nocturne ou une jumelle du bac à sable retirée laissent leurs lignes,
> qui ne se relisent plus jamais. ~~318 005 mesurées le 2026-10-27~~ : **mesure FAUSSE** — un
> `values_list(…).distinct()` sans `.order_by()` faisait entrer l'ordre par défaut du modèle dans le
> `DISTINCT`, chaque (app, type) revenait par ligne et les mêmes orphelines se recomptaient. Mesure
> juste le 2026-10-28 : **1 366 sur 2 454**.
> ✅ **Réglé le 2026-10-28** (Fabien : « si c'est sûr, il faut régler ça ») : `process_runs.forget_orphans`
> — balayage, pas de signal `post_delete` (`common/middleware.py` dit pourquoi) —, quotidien
> (`common.forget_orphan_process_runs`, 01:50). Sûr parce que rien ne relit une ligne sans élément
> (lectures par l'élément ; `eta_estimator.relearn_lines_from_runs` l'écarte), une ligne de moins
> d'une heure est gardée, une jumelle encore au registre aussi, et l'existence se lit au gestionnaire
> de BASE. Purge appliquée : 1 366 retirées, table sauvegardée avant (`backups/db/`, non versionné).
> Garde : `tests_process_runs.OrphanLinesTest` (deux contre-épreuves rouges : marge, jumelle).

**4.2 Les états — UN vocabulaire, au commun** (`common/models.py` : `JOB_PENDING` `:42`, `JOB_STATUS_CHOICES` `:56`, `JOB_STALE` `:98`, `PROCESS_STATUS_CHOICES` `:102`, étendu) :

| état | sens | posé par |
|---|---|---|
| `PENDING` | pas encore lancé, ou son tour n'est pas venu | création, remise à zéro |
| `AWAITING_RESOURCES` | son tour est venu, la VRAM libre ne suffit pas (décision du 01/09) | gouverneur |
| `RUNNING` | ça tourne | moteur |
| `SUCCESS` | résultat produit et valide | moteur |
| `FAILURE` | a échoué — le message est dans la ligne | moteur |
| **`STALE`** | **résultat produit, mais plus à jour** (4.3) | calcul de péremption |

Le studio (`studio/tasks.py`, littéraux `'RUNNING'`/`'SUCCESS'`/`'FAILURE'`, sans
`AWAITING_RESOURCES`), son JS (3 couleurs, `wama-studio.js:653-655`) et cam_analyzer
(`pending/running/completed/failed/stale`, ex-`AnalysisPass.Status`) s'alignent sur ce
vocabulaire — ✅ cam_analyzer aligné le 2026-10-04 (ses passes sont des lignes `ProcessRun`, son
panneau parle `JOB_*`).

> ✅ **P2, 1ʳᵉ pièce LIVRÉE le 2026-09-17** — le vocabulaire commun porte enfin les SIX états.
> `JOB_STALE` + `PROCESS_STATUS_CHOICES` sont déclarés dans `common/models.py` ; gardes dans
> `common/tests/tests_process_states.py` (dont la correspondance 1-1 avec les cinq états du Lab, d'où
> `STALE` est repris). **Deux frontières tenues par les tests** : `STALE` n'entre PAS dans les
> `choices` des FILES — ces `choices` sont ceux de 13 modèles, y ajouter une valeur qu'aucune file
> ne sait produire ferait naître 13 migrations pour rien (les files le recevront à **P6**) — et il
> n'est **ni « pas commencé » ni « terminal »** : il a produit un résultat, mais il appelle une
> relance ; l'agrégation le traite à part (4.4).
> ✅ **P2, 2ᵉ pièce LIVRÉE le 2026-09-17 — les TROIS tables d'alias convergent.** La dette nommée
> plus haut (`§10.3` : « 3 tables d'alias dupliquées ») est soldée côté Python : la table vit au
> domicile du vocabulaire (`common/models.JOB_STATUS_ALIASES` + `normalize_job_status`), et les
> deux portes publiques la consomment sans changer de signature — `detail_registry.normalize_status`
> (journal, générateur de vues) et `batch_common.normalized_statuses` (lots).
> ⚠ **Ce que la mesure a révélé** : les deux tables DIVERGEAIENT. Celle de `detail_registry` — la
> plus consommée — n'avait que `DONE` et `ERROR` : un état du monde **Lab** (`completed`, `failed`)
> lu par le journal ressortait donc BRUT à l'écran, et aucune des trois ne connaissait `stale`.
> **Aucune n'était couverte par un test** (grep : zéro). Le journal, lui, ne libellait que 4 états
> sur 6 — `AWAITING_RESOURCES` s'affichait « Awaiting_resources ».
> 🔴 **On TRADUIT, on ne renomme pas** : mesuré le jour même, le Lab a **72 lignes** en base
> (`completed` 57, `stale` 13, `pending` 2) et le studio **13 runs** dont les états vivent aussi
> dans un JSON persisté. C'est la frontière des DONNÉES, déjà tranchée deux fois ailleurs
> (`data_types.LEGACY_TYPE_ALIASES`, `content_analyzer`).
> ✅ **P2, 3ᵉ pièce LIVRÉE le 2026-09-17 — l'exécuteur du studio ET la CHAÎNE DE GÉNÉRATION
> parlent le vocabulaire commun.** `studio/tasks.py` n'écrit plus aucun état en littéral (17 sites)
> et **TRADUIT** l'état rendu par le runner de l'app cible (`normalize_job_status`) au lieu de
> comparer une chaîne brute. ⚠ Défaut latent fermé au passage : une app répondant `DONE`/`ERROR`
> — le vocabulaire de trois apps historiques, que la table d'alias connaît — ne satisfaisait
> AUCUNE des deux comparaisons, et la boucle tournait **jusqu'au délai de 30 minutes** avant de
> lever « délai dépassé » : un symptôme qui accuse la lenteur du modèle, jamais la lecture de
> l'état. Les VALEURS sont inchangées — `node_states` est un JSON persisté, donc une donnée : on
> la source, on ne la renomme pas.
> ⚠⚠ **La mesure a trouvé DEUX écritures de plus que les trois que `§10.3` comptait**, toutes deux
> dans la chaîne de GÉNÉRATION et toutes deux figées à **QUATRE** états — écrites avant
> `AWAITING_RESOURCES` (02/09) et jamais suivies : `manifests/builtin/app.py::STATUS_VOCAB` (l'ex-`STATUS_VOCAB`,
> retirée depuis — `common/models.py:109`) et le
> repli codé en dur de `codegen/views_gen.py`. La première tenait **deux rôles à la fois** — ce que
> chaque manifeste DÉCLARE *et* ce que le validateur ACCEPTE : un manifeste énonçant l'état du
> gouverneur de ressources aurait été **rejeté « hors vocabulaire canonique »**, et une app
> RÉGÉNÉRÉE déclarait moins d'états que son propre modèle réel. Les deux lisent désormais
> `common/models.job_status_values()`. **Garde** : les DEUX chemins de `render_models`
> (introspection et squelette A5) sont éprouvés ENSEMBLE — c'est par leur divergence que
> `WAMA_INGEST` s'était déjà perdu une fois (`tests_codegen_lot`).
> ✅ **P2, 4ᵉ pièce LIVRÉE le 2026-09-17 — le FRONT connaît `STALE`**, la décision ouverte n°4 ayant
> été tranchée par Fabien le jour même : **violet `#9b59b6`** (5ᵉ couleur franche, distincte de
> l'orange `#fd7e14` de l'attente de ressources), bouton de cycle à l'action ↻ d'un terminé mais au
> **libellé distinct** — « Recalculer ce qui est périmé », parce que « Relancer » laisserait croire
> qu'on refait tout alors que le résultat existe et reste téléchargeable.
> ⚠⚠ **Ce n'était pas « deux écritures »** comme écrit ici le matin même : la mesure en compte
> **HUIT surfaces**, et le précédent `AWAITING_RESOURCES` (02/09) les avait déjà toutes payées,
> ligne pour ligne — classe de racine des **11** gabarits de card, `_card_state.html`,
> `_card_progress.html`, les deux maps de `wama-app-base.js`, trois règles de `app_modern.css`, une
> de `wama-inspector.css`, le compteur de lot, le filtre de file et son option de barre, plus la
> resynchro de `staticfiles/` (le dossier réellement SERVI). *Compter les surfaces AVANT d'annoncer
> un reste : c'est le même relevé qui avait fait dire « deux » là où il y en avait huit.*
> **Gardes** : `common/tests/tests_status_ui.py` porte désormais deux familles SYMÉTRIQUES — celle de
> l'attente de ressources et celle du périmé —, la seconde se lisant comme la liste de contrôle du
> prochain état. Dont une **contre-épreuve** : un `SUCCESS` doit continuer de dire « Relancer »,
> sans quoi un libellé changé partout passerait le test en cassant le sens.
> ✅ **P2, 5ᵉ pièce LIVRÉE le 2026-09-18 — la PRÉSENTATION d'un état dérive au lieu d'être
> recopiée** (question de Fabien : « on ne peut pas refactoriser ça pour éviter les duplications
> d'écriture ? À minima, dériver plutôt que réécrire »).
> ⚠⚠ **Le générateur FABRIQUAIT la duplication, et en version périmée** — c'est le trou, pas la
> propreté : `templates_gen.py` émettait la chaîne de classe d'état **à trois états** (ni
> `AWAITING_RESOURCES` ni `STALE`) et **sa propre table de libellés** dont le repli affichait la
> valeur BRUTE. Toute app générée naissait donc aveugle à l'état du gouverneur. Le test qui
> interdit les libellés en dur ne l'attrapait pas : il lisait une **liste figée de 11 chemins**.
> ⭐ **Ce que la mesure a renversé** : la classe d'état était **redondante**, pas dupliquée — les
> 11 cards portent `data-status` sur la balise MÊME qui recevait la classe. Il ne fallait donc
> pas « dériver » cette chaîne mais la **supprimer**. Retirés : 11 chaînes de gabarit, celle du
> générateur, 4 sites JS (composer, transcriber ×2, describer) et 9 règles CSS de classe
> réparties sur 3 feuilles ; le CSS lit `[data-status]`. Le libellé vient de
> `get_status_display`. ⚠ Ordre tenu pour ne rien éteindre : règles d'attribut ajoutées **à
> côté** des règles de classe d'abord (déclarations identiques, donc aucune fenêtre sans
> couleur), retraits ensuite, anciennes règles en dernier.
> ⚠ Deux pièges trouvés en chemin, qui auraient cassé en silence : le **bord animé du composer**
> (identité d'app, `index.css`) et deux règles `.processing` **nues** portant la pulsation —
> migrées, pas supprimées. Et `transcriber/index.js` écrivait « RUNNING » en dur dans un badge :
> il lit désormais les maps communes.
> **Attestation** : gardes de source retournées (le contrat est l'ATTRIBUT) et étendues **au
> générateur** ; plus un **geste nocturne** (`common.card_state_color`, `ui_smoke_states.py`) qui
> mesure au `getComputedStyle`, dans un vrai navigateur, les 5 couleurs sur une card semée, leur
> **distinction**, et — contre-épreuve — que l'ancienne classe ne colore PLUS. Vert : 8/8.
> *Aucun test Python ne voit une règle CSS qui ne gagne pas : c'est ainsi que le bord d'état
> était resté GRIS jusqu'au 02/09.*
>
> ✅ **P2, 6ᵉ pièce LIVRÉE le 2026-09-18 — la présentation d'un état est DÉCLARÉE une fois, et
> elle atteint le client.** `common/utils/state_presentation.py` (l'apparence : classe de badge,
> de texte, icône) IMPORTE le vocabulaire et ne le réécrit pas ; le processeur de contexte global
> la sérialise et `base.html` la rend en `window.WAMA_STATES`, **par le mécanisme déjà en place**
> (`WAMA_APP_CATALOG`). `WamaApp` gagne `normalizeStatus` — **le jumeau client de
> `normalize_job_status`**, sans lequel le navigateur ne savait pas lire un `completed` du monde
> Lab — plus `statusLabel` et `statusBadge`.
> ⚠ **La 5ᵉ écriture était DANS le commun** : `wama-inspector.js` refaisait sa mise en majuscules
> et son propre ternaire, qui ne connaissait que **4 états sur 7**. Il consomme désormais les
> accesseurs. ⚠ Piège mesuré en le branchant : sa ligne composait `'badge bg-' + cls`, alors que
> l'accesseur rend la classe COMPLÈTE — préfixer aurait produit `bg-bg-success`, donc un badge
> **gris sans aucune erreur**.
> ⚠ `DRAFT` n'appartient à aucun des deux vocabulaires mais les maps JS l'affichaient : dériver
> naïvement l'aurait fait DISPARAÎTRE. Il est déclaré comme état d'AFFICHAGE, et un test tient la
> distinction. Les maps JS restent en REPLI (un filet, pas une seconde source : elles ne portent
> pas les alias).
> **Attestation** : 4 gardes Python + le geste nocturne passé de 8 à **12 verdicts** — la charge
> atteint le client, `completed` s'y lit « Terminé », `stale` rend `bg-stale`, un état inconnu
> ressort brut.
> ⏳ **Restent DEUX écritures, déclarées** : `reader/js/reader.js:34` (6 entrées, dont `DONE`/
> `ERROR` annotées « tolérance ancien vocabulaire » — alias retirés le jour même) — fichier
> **modifié par une autre instance**, donc non touché ; et les **QUATRE tables du Lab**
> (recomptées à la revérification du 18/09 — j'en avais annoncé trois) :
> `wama_lab/cam_analyzer/static/cam_analyzer/js/index.js` en porte **trois** — icônes, libellés
> courts, badges, chacune à SIX clés dont `never` (« Jamais »), un état d'affichage propre au Lab,
> jumeau exact de `DRAFT` côté Médias : une dérivation naïve le ferait DISPARAÎTRE — et
> `wama_lab/face_analyzer/templates/face_analyzer/index.html` une. Laissées à dessein
> (décision de Fabien) : le Lab s'alignera quand il adoptera le fonctionnement commun, à **P3** —
> les y câbler ce soir serait du travail à refaire. La brique existe : leur adoption sera une
> ligne par site.
> ✅ **cam_analyzer : adoptée le 2026-10-04** (étape 3 du passage à `ProcessRun`) — le panneau des
> passes a perdu ses tables d'icônes et de libellés (il n'en restait que DEUX) : point d'état
> `.wama-status-dot` et `WamaApp.statusLabel`, comme la bande des process d'une card ; `never`
> n'a pas été dérivé mais RENDU à ce qu'il est dans le modèle commun — une passe sans ligne est
> `PENDING` (`AppPipeline.card_rows`). ⏳ Reste la table de `face_analyzer`.
>
> ✅ *Soldé (relevé le 2026-10-31)* : 1. agrégation écrite au palier A de P3 le 2026-10-02
> (`process_runs.aggregate`, `process_runs.py:579`) ; 2. canvas du Studio à six états le 2026-10-03
> (P5 ; `wama-studio.js:1148-1155`, `RUN_STATES`, `run-<état>`). Restent deux tables déclarées hors
> du vocabulaire commun : `reader/js/reader.js:40-41` (`DONE`/`ERROR`, tolérance) et
> `face_analyzer/index.html:205-211`.
>
> ~~⏳~~ **RESTE de P2 — DEUX morceaux, tous deux suspendus à P3** (rectifié le 17/09 au soir : la
> première rédaction disait « la brique d'agrégation seule », ce qui omettait le second) :
> 1. la **brique d'agrégation** (« l'état d'une card se déduit de ses process », 4.4) — sa règle est
>    **validée telle quelle** depuis le 17/09, il reste à l'écrire, et elle s'appuie sur la ligne
>    d'exécution PAR PROCESS que P3 apporte ;
> 2. le **JS du canvas studio** (`wama-studio.js::setNodeRunState`, 3 couleurs de nœud), que le
>    début de ce §4.2 nomme parmi ce qui doit s'aligner. ⚠ Différé POUR UNE RAISON, pas par oubli :
>    l'exécuteur ne PRODUIT aujourd'hui ni `AWAITING_RESOURCES` (il faudrait le gouverneur) ni
>    `STALE` (il faudrait la règle de péremption) — colorier ces deux états serait du code que rien
>    ne peut atteindre. Il s'aligne quand P3 les lui donne.
>
> ⚠ Renommés au passage, deux relevés de Fabien le même jour : `JOB_STATUS_EN_ATTENTE`/`_FINAUX`
> (français) → `JOB_STATUS_NOT_STARTED`/`JOB_STATUS_TERMINAL`. Et **pas** `WAITING` : un ensemble
> nommé ainsi CONTIENDRAIT `AWAITING_RESOURCES` — deux noms de la même racine pour deux choses
> différentes.
>
> 🔄 **P3, palier A LIVRÉ le 2026-10-02 — la LIGNE D'EXÉCUTION existe, et la brique
> d'agrégation avec elle** (le 1ᵉʳ des deux restes de P2 ci-dessus est donc écrit).
> - **`ProcessRun`** (`common/models.py`, migration additive `common/0022`) : une ligne par
>   (élément, nœud, clé d'instance), RÉÉCRITE à chaque lancement — un état, pas un journal
>   (`RunOutcome` reste le journal des faits, `ItemRevision` l'état que chaque résultat a donné).
>   Elle porte l'état du process sur les six états, la photo des réglages surveillés, le modèle
>   EMPLOYÉ, la sortie, les dates, la durée, l'erreur, la tâche. Adressage : `app` = label Django
>   du modèle de l'élément, `object_id` en texte (une session Lab a une clé UUID).
> - **`common/services/process_runs.py`** : `start`, `await_resources`, `succeed`, `fail`,
>   `close_open`, `forget` ; `stale_nodes` (réglage surveillé changé, puis cascade — la
>   sémantique de `pass_tracking.recompute_stale`, sans dépendre du cam_analyzer) ; `aggregate`
>   (la règle de 4.4). ⚠ Cas que la règle ne nommait pas : un process OPTIONNEL en échec ne rend
>   pas la card `FAILURE` mais l'empêche d'être `SUCCESS` — elle reste `PENDING`, « reste à
>   compléter ». C'est le cas que le transcriber avalait ; à confirmer par Fabien à P4.
> - **Le squelette écrit la ligne de son unique process** (`task_skeleton.run_item_task`) aux
>   mêmes instants que l'élément : départ (avec le modèle résolu — lisible PENDANT le traitement
>   d'un élément resté « auto », le trou d'ETA relevé par l'instance « portage »), attente de
>   VRAM, succès (avec le modèle que la glu déclare), échecs. Les apps du squelette gagnent leur
>   ligne sans rien changer.
> - **Trois réserves de l'instance « portage », intégrées** (elle a porté le composer le jour
>   même) : ① tout écrivain qui sort un élément de « en cours » sans sa tâche — `stop_instance`
>   et les réconciliations de `process_control`, toutes par `_mark_reconciled` — REFERME les
>   lignes ouvertes ; **l'élément reste la vérité lue par l'interface** tant qu'il porte `status`
>   (jusqu'à P6), la ligne dit l'état d'UN process ; ② le lanceur garde sa marque atomique
>   (`begin_processing` : `RUNNING` sous verrou), le moteur ne posera `RUNNING` que pour les
>   process suivants ; ③ sous « auto », le modèle tiré est ÉCRIT sur la ligne, et un process aval
>   relancé seul reprend celui de son amont.
> - Retirer une card retire ses lignes (`release_card_files`, le verbe commun du retrait).
> - Gardes : `common/tests/tests_process_runs.py` — service, péremption, agrégation, et pour
>   CHAQUE app du squelette : ligne écrite au succès et à l'échec, modèle lisible pendant le
>   traitement, ligne refermée par un arrêt et par une réconciliation ; contre-épreuve : fermeture
>   neutralisée → la divergence apparaît.
>
> 🔄 **P3, paliers B et C LIVRÉS le 2026-10-02 — une card d'app Médias porte PLUSIEURS process,
> et le composer en est le pilote** (décision n°11 tranchée le jour même, point 9).
> - **`common/services/process_pipeline.py`** — le registre des passes du cam_analyzer rendu
>   indépendant de la session : `ProcessSpec` (les champs de `pass_tracking.Pass` : `key`,
>   `depends_on`, `watched`, `function`, `gpu` ; plus `degree` du point 3.2, `share` = part de la
>   barre de progression, `applies(item, model_key)` = le process a-t-il lieu pour cet élément)
>   et `register_app_pipeline(app, specs)`, qui inscrit le registre comme source de manifeste
>   `pipeline` sous la clé de l'app. `graph()` rend la forme CANVAS de `pass_tracking.
>   pipeline_graph` — le studio l'ouvre sans rien apprendre.
> - 🔧 **Ce qu'un process SURVEILLE se DÉRIVE des réglages depuis le 2026-10-05** (forme demandée par
>   la session pipeline, appliquée aux sept apps) : le réglage déclare les process qu'il périme
>   (`Param.stales`, `('plan', 'render')`), `ProcessSpec.watched` ne porte plus que les champs HORS
>   schéma (fichiers d'entrée, `prompt_processed`…), et `AppPipeline.watched_of(spec)` réunit les
>   deux — ordre du schéma, puis la liste ; c'est lui que lisent la photo, l'export et la bande.
>   Pas de défaut implicite : un réglage d'AFFICHAGE se DÉCLARE sans péremption (`stales=()`, les
>   `show_*` de l'anonymizer) ; les interrupteurs (`toggle`) et les réglages de sortie
>   (`output_spec`) restent ce qu'ils étaient. Garde générique `tests_process_watched` (tout réglage
>   d'élément rendu compte, `stales` qui nomme un process connu, aucun réglage recopié à la main).
>   Né de `check_redundancy`, qui relevait ces listes comme des noms recopiés du schéma dans les six
>   pipelines. Une jumelle de bac à sable garde ses listes explicites : l'union les accepte.
> - **Un seul tri** : `topo_order` est remonté de `studio/tasks.py` dans
>   `manifests/builtin/pipeline.py` (à côté de `graph_to_body`) ; le studio l'importe de là, le
>   moteur ordonne par lui. Pas de troisième fonction d'ordre.
> - **Ce qu'un lancement JOUE** (`steps_to_run`) : les process qui ne sont plus à jour, et tout
>   leur aval. Une card dont tous les process sont à jour, relancée, rejoue TOUT (l'utilisateur
>   redemande un résultat). ⚠ « Tous à jour » se lit sur les ÉTATS avant les fichiers : le
>   lanceur a déjà retiré l'ancienne sortie quand la tâche pose la question (`reset` de
>   `begin_processing`) — lire le fichier d'abord ferait d'une relance complète une reprise du
>   dernier process.
> - **Un résultat ANTÉRIEUR au pipeline reçoit ses lignes après coup — BACKFILL** (2026-10-13,
>   `backfill_prior_runs`, appelé par `preload` ET, depuis le 2026-10-14, par `begin_processing`) :
>   un élément réussi avant que son app ne déclare son pipeline n'avait aucune ligne, donc rien
>   d'« à jour » — le ▶ « Locuteurs » d'une transcription du 28/09 réécoutait tout l'audio
>   (constat de Fabien). Son succès prouve ses `required` : ils reçoivent une ligne `SUCCESS`
>   (photo des réglages du jour, `output_summary.backfilled`) à la première lecture de la card ou
>   à son lancement ; un `optional`, dont on ignore s'il a tourné, reste à jouer. **Commun à toutes
>   les apps en pipeline, sans exception.** ⚠ Nommé d'abord « adoption » (`adopt_prior_result`,
>   marqueur `adopted`) : le mot se lisait comme l'ADOPTION D'UNE BRIQUE par une app, et « 9 apps
>   touchées » (un compte de lignes écrites, non de code) a fait croire le transcriber à part.
>   Renommé le 14/10, marqueur des 546 lignes déjà posées compris.
> - **Les trois causes de péremption de 4.3 sont écrites** (`refresh`) : réglage surveillé
>   changé ; amont périmé ou en échec (cascade) ; **entrée remplacée** — la photo d'un process
>   garde l'EMPREINTE de la sortie de chaque amont (`@upstream` : `provenance.sha256_of`, la
>   même que la révision garde de chaque sortie), donc une
>   partition corrigée à la main périme le rendu sans qu'aucun réglage n'ait bougé. Un amont
>   qui n'a jamais tourné (process sans objet pour ce modèle) ne périme personne.
>   ⚠ **Une sortie DISPARUE n'est pas une entrée remplacée** (décision de Fabien, 2026-10-27,
>   après la perte de `media/` — `MEDIA_STORAGE_TIERING §10`) : sans fichier il n'y a pas
>   d'empreinte (`missing:`), donc pas de changement (`process_runs._fingerprints_changed`) ; la
>   sortie perdue se REJOUE à la relance (`steps_to_run`) et se DIT — prédicat commun à tout monde
>   qui écrit ses lignes, `process_runs.output_lost` : « sortie perdue » dans la bande des process
>   d'une card (`card_rows` → `lost`) et dans les résultats d'un run du studio. Avant, son absence
>   périmait l'aval à SENS UNIQUE : 79 process restés périmés une fois les fichiers restaurés à
>   l'identique.
>   ⏳ **Deux décisions de Fabien (2026-11-19, « oui aux deux »)**, nées des cards de pistes du
>   composer (`PROSPECTION_PIPELINE §Cohérence des cards de pistes`) : (a) **un réglage repassé
>   sur « auto » qui TIRE LE MÊME MODÈLE ne périme pas l'étape** — vécu : la ⚙ du lot 904 a écrit
>   `separation_model = auto` sur sept cards et périmé une séparation faite avec le modèle que
>   « auto » aurait tiré ; la comparaison porte sur le modèle résolu, pas sur la valeur écrite ;
>   (b) **un amont COÛTEUX n'est jamais rejoué en silence** — `steps_to_run(only=…)` rejoue les
>   amonts périmés (« Rendre le mixage » relancerait Demucs) : le geste le DEMANDE avant, jamais
>   après. Rien d'écrit à cette date.
> - **Le squelette joue N process dans UNE tâche** : `run_item_task(pipeline=…,
>   processes={clé: glu})`. Chaque glu garde le contrat d'un process ; ses `fields` sont écrits
>   dès qu'elle a rendu (la suivante les lit sur `item`, et ils survivent à l'échec d'un aval) ;
>   une ligne `ProcessRun` par process (`process_kind = function`, clé du catalogue, photo,
>   modèle employé, `output_ref`) ; ETA apprise PAR PROCESS ; la barre de la card est partagée
>   selon `share`. Les lanceurs, `begin_processing`, l'arrêt (une tâche à révoquer) et la
>   réconciliation ne changent pas. Une app à un seul process passe toujours `process=` : rien
>   ne bouge pour elle.
> - **⚠ La frontière de P2 est tenue** : `STALE` reste l'état d'une LIGNE. L'élément garde ses
>   cinq états tant que l'interface le lit (P6) ; `AppPipeline.card_state(item)` rend l'état
>   DÉDUIT (règle 4.4) à qui veut l'afficher — c'est ce que P5 lira.
> - **Pilote — le composer** (`composer/function_specs.py`, `composer/tasks.py`) : deux process,
>   `plan` (consigne → partition ABC) puis `render` (→ audio). `plan` n'a lieu que si le moteur
>   du modèle DÉCLARE `supports_score_planning` (capacité de moteur neuve, portée par
>   `BaseModelBackend` et le vocabulaire commun ; YuE2 la déclare et expose `plan_score()`, qui
>   appelle le `plan()` de son pipeline vendorisé) ET si l'utilisateur n'a pas fourni sa propre
>   partition. Tous les autres modèles gardent un seul process, `render`, et le comportement
>   d'avant. La partition écrite est un fichier de la card (`ComposerGeneration.planned_score`,
>   migration additive `composer/0014`, colonne nullable) : retrait, rétention et index des
>   fichiers la voient par les mécanismes existants ; la ligne n'en garde que le pointeur
>   (décision n°2). Mesuré par `composer/tests_pipeline.py` : un rendu en échec se relance sans
>   réécrire la partition ; changer la durée ne rejoue que le rendu ; changer la consigne rejoue
>   les deux ; une partition corrigée à la main se rend sans être replanifiée ; sous « auto »,
>   un rendu relancé seul emploie le modèle qui a écrit la partition qu'il reprend (réserve ③),
>   une relance complète retire au sort.
>   **3ᵉ process le 2026-10-03, `extract_score`** (coordonné avec l'instance du pipeline) :
>   l'audio du morceau à reprendre → sa partition, mélodie seule (SheetSage2, tâche
>   `audio-to-score`, contrat `ScoreExtractionBackend`) — ⚠ **complète depuis le 2026-10-16**
>   (accords compris, pour la page d'édition ; le rendu n'en reçoit que la mélodie, voir `§F3b`,
>   bloc « 3ᵉ SURFACE »). Il a lieu pour un COVER par un modèle
>   qui suit une partition sans prendre l'audio (YuE2), quand un modèle d'extraction est
>   installé, et REMPLACE alors `plan` : deux amonts ALTERNATIFS du rendu, exclusifs par
>   `applies` (`render.depends_on=('extract_score', 'plan')`). Il emploie un AUTRE modèle que
>   celui de la card — tiré par tâche, déchargé avant le rendu, nommé sur sa ligne (`models`) —
>   et ne surveille que l'audio (`watched`) : changer le modèle de rendu ne le périme pas.
>   Sortie `extracted_score` (`composer/0015`, additive). Le pipeline ÉTEND les entrées d'un
>   modèle : `model_choice.accepts_input` dit à la card, à la création et à l'outil de
>   l'assistant que YuE2 prend l'audio d'un cover ; YuE2 joue une partition sans accords en
>   `cot="melody"`, avec accords en `full` (mesuré sur une partition planifiée réelle).
>   ✅ **Généralisé le soir même** (demande de Fabien) : les ENTRÉES ÉTENDUES se dérivent des
>   déclarations — `ProcessSpec.available` (le process peut-il avoir lieu ICI : un modèle de sa
>   tâche est installé), `AppPipeline.covering_inputs(port)` / `extended_inputs(ports)` (types
>   des ports lus sur les `FunctionSpec`), et `AppPipeline.takes_place` comme LIEU UNIQUE où
>   l'on décide qu'un process a lieu (activé, disponible, applicable — `applicable()` et le
>   rival `plan` le lisent). Le composer n'écrit plus la règle : sa card, sa création, l'outil
>   de l'assistant et son tirage « auto » (candidats = ceux qui acceptent l'audio AU SEIN DU
>   PIPELINE) la lisent. Tenu par `tests_process_pipeline.InputsThePipelineBringsTest` (pipeline
>   fictif) et `composer/tests_extract_score.py`.
> - **Ajustement de la réserve ②** (dit à l'instance « portage ») : le lanceur pose toujours
>   `RUNNING` sur l'ÉLÉMENT sous verrou ; c'est le moteur qui pose `RUNNING` sur la ligne de
>   CHAQUE process, à son départ — sous « auto », le premier process à jouer n'est pas connu
>   avant le tirage.
> - **1ʳᵉ génération YuE2 RÉELLE, le soir du 2026-10-02 (accord de Fabien ; élément #281 du
>   compte de test, lancé par l'outil de l'assistant `compose_music`)** — en deux temps :
>   - **Par le worker en service : ÉCHEC, et deux manques du composer mis au jour.** La tâche est
>     partie sur une carte pleine (modèles de transcription résidents dans le même worker, après
>     une campagne d'évaluation) : `CUDA out of memory` au process `plan`. La mécanique du
>     pipeline, elle, a tenu (ligne `plan` en cours puis en échec avec son message, card en échec
>     relançable). Mais ① le composer ne déclarait AUCUN besoin de VRAM au squelette — il
>     n'attendait donc pas ; ② son moteur n'était jamais RELÂCHÉ : YuE2 est resté chargé dans le
>     worker avec le plafond mémoire que son pipeline pose au process, et la tâche suivante (une
>     transcription d'une autre session) a manqué de mémoire à son tour. Corrigé (`c0b69b84`) :
>     `vram_needed` déclaré (cascade commune `auto_model.vram_needed_gb`, remontée de
>     l'enhancer), moteur rendu en `finally` (`unload()`), `YuE2Backend.unload` ferme le pipeline
>     vendorisé et rend au process le plafond du GOUVERNEUR (il posait 1.0), et l'attente de VRAM
>     d'une app à pipeline n'écrit plus de ligne `main` (l'élément la porte).
>   - **Sur le moteur réel avec le code corrigé : RÉUSSITE** — jouée dans un process à part
>     (`compose_task.apply`, lanceur `begin_processing` des vues), le worker en service tournant
>     encore l'ancien code. Relance de #281 : `plan` 191 s (dont ~140 s de chargement du modèle)
>     puis `render` 52 s ; partition ABC de 86 lignes (voix + accords, sections intro / verse /
>     chorus), audio de 157 s en 48 kHz stéréo ; **pic de 8,0 Go de VRAM**, 0,03 Go restant
>     après la tâche. Puis le cas d'usage du pipeline : durée changée (réglage du seul rendu) →
>     ligne `render` `STALE`, état déduit `STALE`, élément toujours `SUCCESS` (frontière de P2) ;
>     relance → **`render` SEUL** (232 s dont le rechargement), ligne `plan` intacte, même
>     partition suivie.
>   - **Ce que la mesure dit de plus** : YuE2 ne suit pas la durée demandée (30 s demandées,
>     157 s rendues — le backend le disait) ; le chargement (~140 s) domine chaque lancement,
>     le moteur étant rendu à la fin ; la pipeline de prompts a « traduit fr→en » une consigne
>     déjà anglaise et l'a ENRICHIE (215 → 253 caractères) alors qu'elle porte des paroles — à
>     arbitrer côté `WAMA_LLM`, pas ici.
>   - **Par le WORKER EN SERVICE, workers relancés par Fabien (élément #282, lancé par
>     `compose_music` à 21:47, joué à 00:37 le 2026-10-03)** : `plan` 159 s puis `render` 54 s,
>     mêmes sorties qu'en process à part ; puis durée changée par la VRAIE vue (`update_settings`,
>     « Enregistrer et relancer ») → `render` SEUL (131 s dont le rechargement), ligne `plan`
>     intacte. **Le pilote est joué de bout en bout par la chaîne réelle.**
>   - ⚠ **Ce que l'attente réelle a montré, et corrigé (`ec4a900d`)** : à 23:09, son tour venu
>     sur une carte pleine (résidents de la campagne de transcription), #282 est bien passé « en
>     attente de ressources » (le correctif de l'après-midi) — mais Celery a REFUSÉ la 3ᵉ
>     re-livraison : `task.retry(max_retries=None)` veut dire « le défaut de la tâche » (3,
>     `site-packages/celery/app/task.py:720`), pas « illimité ». La règle du 20/09 n'était pas tenue, et son
>     test exigeait précisément `None`. L'élément est resté « en attente » SANS tâche jusqu'à une
>     relance à la main. Désormais : plafond explicite hors de portée (`WAIT_RETRIES_UNLIMITED`),
>     et filet — une re-livraison refusée devient un ÉCHEC dit, jamais un élément abandonné.
>     *Une « attente illimitée » qui n'a jamais attendu n'a jamais été mesurée.*
> - **Revérification du 2026-10-02 (demande de Fabien : « rien réinventé, tous les tests, tout
>   consigné »)** — passée contre la carte des mécanismes, `§10.5`, le registre des registres et
>   le code des briques voisines. Trois écarts trouvés DANS ces paliers, corrigés :
>
>   | ce que j'avais écrit | ce qui existait | correction |
>   |---|---|---|
>   | une empreinte de fichier à moi (taille + condensé du début) pour « entrée remplacée » | `provenance.sha256_of` — la brique commune, celle que la révision garde déjà de chaque sortie (`revisions.output_references`) | `output_fingerprint` l'appelle ; un fichier trop gros est suivi par sa taille |
>   | `process_runs.plain()` pour écrire un réglage sous sa forme JSON | `revisions._json_safe` — même besoin, même règle (« telle qu'un JSONField la gardera ») | rendue publique (`json_safe`), `process_runs.snapshot` l'emploie ; `plain` retirée |
>   | `process_pipeline.app_pipeline()` | — aucun lecteur | retirée ; `APP_PIPELINES` a un lecteur : la garde générique ci-dessous *(réintroduite le 2026-10-26, `9f8bacf8`, avec un lecteur : `accounts/context_processors.py:211`, sections par process — `process_pipeline.py:1197`)* |
>
>   Vérifié SANS écart : l'adressage de `ProcessRun` suit la convention de `RunOutcome` et
>   d'`InputProvenance` (`app` + `object_type` + `object_id`) ; le drapeau de moteur se lit sur
>   la CLASSE comme `supports_vad_filter` (`transcriber/backends/manager.py:465`) ; relâcher le
>   moteur passe par `unload()`, que l'enveloppe du contrat commun relie au gouverneur
>   (`backends/base.py`, registre `_LIVE_BACKENDS`) — le dictionnaire `_OPEN_BACKENDS` du
>   composer ne le double pas, il garde l'instance le temps de la tâche pour pouvoir la rendre ;
>   `file_cache` (date + taille, en mémoire) et `task_progress` (tâches hors file) ne couvrent
>   pas ces besoins ; la capacité de modèle `pipeline_stage` (29/09) désigne le MODÈLE d'une
>   étape interne et reste compatible — quand l'avatarizer déclarera son pipeline, ce sont ces
>   modèles que ses process emploieront.
>   **Gardes ajoutées** : `EveryAppPipelineTest` (générique sur `APP_PIPELINES` : chaque process
>   est une fonction du catalogue liée à son app, manifeste valide et monde de l'app, fichier du
>   corpus égal au registre, ouverture au studio avec chaque lien posé sur un port) ; ETA apprise
>   par process ; durée maximale qui referme la ligne du process interrompu.
>   **Trous que la revérification nomme sans les combler** : le générateur de tâches
>   (`manifests/codegen/tasks_gen.py`) ne sait produire qu'une tâche à UN process — la jumelle
>   du composer n'a pas son pipeline ; aucun critère de grille ne mesure « déclare son besoin de
>   VRAM », alors que deux tâches seulement passent `vram_needed` au squelette (enhancer,
>   composer — relevé par `grep vram_needed=` sur le dépôt) — à décider avec le portage ;
>   `YuE2Backend.load()` construit le pipeline sans charger les poids (chargement paresseux,
>   `vendor/yue/src/yue2/pipeline.py:156`), donc la mesure que le contrat commun fait autour de
>   `load()` retombe sur la VRAM recommandée (`backends/base.py:59-61`) : besoin déclaré 7,3 Go,
>   pic réel 8,0 Go.
> - **Limites déclarées** : ① la card n'AFFICHE pas ses process (P5) : la partition écrite
>   n'est visible que dans l'explorateur de fichiers ; ② « rapatrier les entrées avant de
>   résoudre modèle et VRAM » reste à faire dans le moteur. ~~Et une conséquence assumée :
>   `ProcessRun.output_ref` n'est pas suivi par le gestionnaire de fichiers (`repoint`) — une
>   partition DÉPLACÉE ou une card transférée fait rejouer le process (sortie lue comme
>   disparue), jamais reprendre un fichier qui n'est plus là.~~ **Levée le 2026-10-28 (décision
>   de Fabien, « un comportement universel »)** : `repoint` fait suivre les lignes d'exécution
>   de tous les mondes, comme les champs fichier — `output_ref` recopie le champ de la card
>   (mesuré : 99 sur 99), le laisser derrière faisait dire « sortie perdue » à un fichier
>   seulement déplacé. Une SUPPRESSION ne le touche pas : la ligne garde l'adresse, la bande dit
>   « sortie perdue », la relance la refait. L'ETA du process `plan` n'est pas
>   apprise (sa glu ne rend pas de taille).
> ⏳ **Restent de P3** : les entrées rapatriées avant de résoudre modèle et VRAM, l'adoption par
> le cam_analyzer (`Pass` → `ProcessSpec`, `AnalysisPass` → `ProcessRun`, coordonnée avec
> l'instance qui y travaille — ✅ faites les 2026-10-03 et 04, cf. « ALIGNEMENTS » plus bas) et par l'exécuteur du studio (`node_states` — ✅ 2026-10-03, lignes `ProcessRun` : `studio/tasks.py:393-405`, `:672` ; relevé le 2026-10-31), le type de nœud
> `pipeline`, ~~le pipeline sans process (§11 #35)~~ (✅ 2026-10-11, point 3.6).

**4.3 `STALE` — ce que c'est exactement** (repris de cam_analyzer, décision du 07/05,
`ROADMAP §9.2.bis` ; code `pass_tracking.py:250-302` à l'écriture — au 2026-10-31 `recompute_stale`
`pass_tracking.py:795`, qui délègue à `process_runs.stale_nodes` `process_runs.py:531`).
Un process est `STALE` quand il a **réussi**, mais qu'une de ses conditions a changé depuis :
1. **un réglage qu'il surveille a changé** — la photo prise au lancement ne correspond plus aux
   réglages courants ;
2. **son amont n'est plus valide** — un process en amont est lui-même `STALE`, `FAILURE`, absent ou
   a été relancé : la péremption se **propage en cascade** vers l'aval ;
3. **son entrée a été remplacée** (geste « remplacer les entrées », `CARD_DESIGN §11.8` exigence 7).

Ce que `STALE` n'est pas : un échec. **Le résultat reste lisible et téléchargeable** ; l'UI dit
seulement « ce résultat ne correspond plus à tes réglages » et propose de relancer **uniquement ce
qui est périmé** (geste « compléter manquant + périmé », 4.5), au lieu de tout relancer.
⚠ **4ᵉ cas, à traiter dès la conception : le résultat CORRIGÉ À LA MAIN** (relevé par Fabien le
2026-09-16 ; le transcriber en porte déjà le précédent, à généraliser). Aujourd'hui l'ASR brut est
**immuable** et la correction vit à part (`corrected_segments_json` + `correction_status`,
`transcriber/models.py:149-150`, décision de `TRANSCRIBER_CORRECTION §4`) ; l'éditeur lit la
correction si elle existe, sinon l'ASR (`transcriber/views.py:589-609`) ; et quand une nouvelle
génération existe, il propose « charger la dernière transcription », **en remplaçant la correction**
(`transcriber/views.py:653-663`, `templates/transcriber/edit.html:232-236` (supprimé le 2026-10-21, R166)). Relancer la
transcription ne détruit donc rien (`_reset_for_relaunch`, `views.py:49`, ne touche pas la
correction), mais **l'utilisateur n'a que deux issues : garder sa correction périmée, ou la perdre**.
Dans le modèle : la correction est un **process** (« correction manuelle ») dont l'amont est
l'ASR ; relancer l'ASR le rend `STALE`, ce qui **NOMME** l'état au lieu de forcer le choix, et la
règle « rien n'est altéré sans validation » (même §4) interdit l'écrasement automatique.
Réconcilier les deux versions (report des corrections sur la nouvelle génération) est un **chantier
propre au transcriber**, hors de ce modèle : `STALE` en règle la moitié — savoir QUE c'est périmé et
sur quoi — pas la fusion. À ne pas engager sans décision (Fabien, 16/09).

Exemples : *transcriber* — on change le type de résumé : seul le résumé devient `STALE`, la
transcription reste valide ; on relance la diarisation : résumé et cohérence, en aval, deviennent
`STALE`. *cam_analyzer* — on change le modèle YOLO du profil : `yolo_detect` et tout son aval
(profondeur, événements de voie, distances, indicateurs, conflits) deviennent `STALE`, l'extraction
non. *Data* — on change les offsets d'une segmentation : les indicateurs par segment calculés dessus
et les exports qui les contiennent deviennent `STALE`.

**4.4 Agrégation — l'état d'une card se DÉDUIT de ses process**, comme l'état d'un lot se déduit de
ses cards (`common/utils/batch_common.py::status_counts`, écrit le 15/09). UNE brique d'agrégation,
appliquée à tous les étages (process → card → lot → file). Règle proposée, **à valider à
l'implémentation** (décision ouverte n°4) : un process `RUNNING` → card `RUNNING` ; sinon un
`AWAITING_RESOURCES` → `AWAITING_RESOURCES` ; un process `required` en `FAILURE` → `FAILURE` ; tous
les `required` et `optional` activés en `SUCCESS` → `SUCCESS` ; au moins un `STALE` → `STALE` ;
~~une place `open` vide~~ une card sans process → `PENDING` (« à composer » — corrigé le
2026-10-21, pas de degré `open`, cf. 3.2) ; les `optional` désactivés sont ignorés.

**4.5 Le moteur commun** — il RÉUNIT trois pièces existantes, il n'en écrit pas une quatrième :
- **de l'exécuteur du studio** (`studio/tasks.py`, `studio/services/launch.py`) : validation avant
  lancement, ordre topologique, dispatch sur le type de nœud (app = job de file lancé puis suivi ;
  fonction `pure` = transformation synchrone ; fonction liée à une app = tâche lancée puis suivie ;
  **pipeline = même moteur, récursivement**) ;
- **du squelette de tâche** (`common/utils/task_skeleton.py`) : gardes (`refuse_crash_redelivery`,
  anti-race), ingest, progression, chrono, ETA (`record_run`), console, notification ;
- **du suivi de passes** (`cam_analyzer/utils/pass_tracking.py`) : photo des réglages, péremption,
  cascade, lancement ciblé.

Il ajoute ce que le commun sait déjà faire ailleurs : attente de ressources (gouverneur), ETA **par
process** (clé ETA du process, pas de l'app), signal `RunOutcome` par process, annulation.

> ✅ **ETA par process — LIVRÉE le 2026-10-05 pour les sept apps à pipeline** (anonymizer,
> avatarizer, composer, enhancer, imager, synthesizer, transcriber). Mesuré avant : UN triplet par
> app dans la vue (`make_progress_views(eta_for=…)`) — le rendu seul du composer estimé à partition
> + rendu, une transcription diarisée et résumée à la seule transcription — et 13 process sur 22
> n'apprenaient aucune durée (les 5 sorties, la voix, les deux partitions du composer, l'import et
> les quatre process secondaires du transcriber). Ce qui est en place, sans pièce neuve :
> - **le plan du lancement est écrit sur les lignes** (`process_runs.plan`, appelé par le squelette
>   après `steps_to_run`) : les process retenus passent `PENDING` — « son tour n'est pas venu »,
>   la table des états — et portent la tâche. C'est ce qui dit ce que joue CE lancement (un ▶ borné
>   n'en joue qu'une partie) ; un process prévu après un échec reste `PENDING`, il ne s'affiche
>   plus « réussi » sous un amont en échec ;
> - **chaque process DÉCLARE son ETA** (`ProcessSpec.eta`, chemin `module:attribut` résolu par
>   `function_catalog.resolve_impl`, exporté au manifeste `pipeline`) : la fonction du module de
>   tâches de l'app que sa glu rend aussi à `record_run` — un lieu, lu par l'estimation et par
>   l'apprentissage ; forme `(clé, taille, unité[, modèle chargé[, a priori de l'app]])`, le 5ᵉ
>   étant le `fallback_seconds` de `eta_estimator.estimate` ;
> - **la règle d'un process est celle des passes du cam_analyzer**, remontée dans
>   `process_runs` (`row_eta_seconds`, `last_duration`, `ETA_SIZE_KEY` — `pass_tracking` y
>   délègue) : sa dernière durée sur la card, mise à l'échelle de la taille, sinon l'appris, sinon
>   l'a priori de l'estimateur. ⚠ **Une clé de PROCESS (`<app>:<process>`) n'a pas d'a priori de
>   domaine** — ceux de l'estimateur décrivent des MODÈLES (6 s par seconde de vidéo : faux d'un
>   ordre de grandeur pour un floutage) : floutage, partitions du composer, alignement, locuteurs,
>   résumé, cohérence déclarent `0.0` (appris seulement) ;
> - **la card est estimée à la SOMME de ce que joue son lancement** (`process_runs.launch_eta`) :
>   un process déjà rendu pendant ce lancement compte sa durée MESURÉE ; avant le départ, ce que
>   `steps_to_run` retiendrait. La vue de progression la lit en premier ; `eta_for` ne sert plus
>   qu'aux trois apps à un seul process (converter, describer, reader). La card du composer
>   (`estimated_seconds`) lit la même somme — c'était la 3ᵉ copie de sa formule ;
> - la ligne garde la **taille** sur laquelle sa durée a été mesurée (de l'`eta` de la glu, sinon
>   de la déclaration : une glu qui apprend elle-même, chargement à part, n'en rend pas).
>
> Mesuré en chemin : la vue de l'avatarizer estimait une photo « qualité » sous
> `avatarizer:quality`, que plus rien n'apprenait depuis que « Visage » est un process à part ; la
> voix de l'avatarizer apprend désormais sous la clé du service TTS commun
> (`tts.service_client.tts_eta_key_size`), la même que le synthesizer. Gardes :
> `tests_process_eta` (règles prouvées par mutation ; chaque process de chaque app réelle déclare
> son ETA dans son module de tâches, exemptions dites : `output` — la taille de son entrée
> n'existe pas avant le moteur — et `transcriber.import` ; aucun triplet littéral dans une glu).
> **Reste** : 6 process sur 22 n'apprennent toujours rien d'une card à l'autre — la sortie commune
> (`output`, ×5) et l'import du transcriber : ils ne pèsent que leur dernière durée sur la card.
>
> ⚠ **Revérification du même jour — un coût que la livraison n'avait pas mesuré.** L'`applies`
> du composer et du transcriber RÉSOUT le backend du modèle (`backend_for_key` → inventaire :
> **0,56 s l'appel** sur ce poste, `FileCache` relisant chaque fichier `backends/` — choix voulu du
> 2026-09-14 : un fichier modifié est relu). `launch_eta` passant par `steps_to_run`, la question
> était posée DEUX fois par card : page du composer **7,5 → 15 s** pour 10 cards (profilé). Remède
> dans le moteur, sans toucher à ce choix : la fenêtre de `preload` retient aussi les réponses de
> `applies` par (process, modèle) (`AppPipeline.applies`, `release` referme la fenêtre), et la vue
> de progression lit l'ETA et la bande dans UNE fenêtre. Mesuré après : **5,6 s** (la bande seule,
> avant ce chantier, en coûtait 7,5). La tâche, qui ne précharge pas, repose la question à chaque
> fois. Garde : `tests_process_eta.AppliesIsAskedOncePerReadTest`.
> ⚠ Reste mesuré, hors de ce chantier : 0,56 s par résolution de backend reste le coût de TOUTE
> surface qui en enchaîne (la bande du composer, 10 cards = ~5 s) — c'est le choix de fraîcheur du
> `FileCache` qui le fixe, il se tranche à part.
>
> ✅ **Joué en réel par le worker en service** (copie de la card anonymizer #1026, une image,
> supprimée ensuite) : pendant la détection, `blur` et `output` sont `PENDING` avec la tâche du
> lancement ; chaque ligne garde sa durée et sa taille (27,8 Mpx) ; la clé neuve
> `anonymizer:blur:img` apprend (0 → 1 échantillon) ; l'estimation passe à 24,4 s dès la détection
> rendue (réel 24,5). Avant le départ elle annonçait 741 s : l'apprise de `anonymizer:img:sam3`
> valait 26,7 s/Mpx pour 0,68 mesuré, séquelle d'un apprentissage antérieur (l'ancienne vue disait
> 736) ; elle converge (14,7 après ce run, α = 0,3).

> ✅ **Attente de ressources et FILE par process — LIVRÉES le 2026-10-14** (décision de Fabien,
> question du jour : *« une conversion vidéo longue se fait sur le GPU, ou sur le CPU en réservant
> un créneau sur le GPU ? »* — sur le CPU, mais la card entière était déclarée « tâche GPU »
> pendant que son post-traitement IA, lui, chargeait ses modèles depuis la file par défaut sans
> rien attendre). Le gouverneur était au grain de la CARD : déclaration, attente de VRAM et durée
> max posées une fois avant tous les process (`task_skeleton`), et la file était celle du MODULE
> de la tâche. Ce qui est en place, sans pièce neuve — le drapeau `ProcessSpec.gpu`, posé depuis
> le 02/10 sur chaque process GPU mais lu par le seul manifeste, devient la GARDE :
> - **un process GPU** se déclare au gouverneur pendant qu'il tourne (`task_started(process=…)`,
>   « qui tient quoi » le nomme) et attend sa VRAM avant de partir ; **un process sans GPU**
>   (conversion, floutage, sortie, import) ne tient pas la carte et n'attend rien ;
> - **le besoin** est celui que l'app déclare (`vram_needed`), sinon celui du modèle de la card au
>   catalogue (`auto_model.vram_needed_gb`), MOINS ce que le worker en tient déjà
>   (`resource_governor.resident_here_gb`) ; ce besoin du catalogue est le pic EN DÉCHARGEMENT
>   (plus gros composant) quand le backend du modèle le déclare (`BaseModelBackend.OFFLOADS`,
>   2026-11-01), la somme sinon — FLUX.1-dev, 31,4 Go de somme et 22,2 au plus gros composant,
>   était refusé « il ne tiendra jamais » ; un test par AST tient la déclaration égale au code
>   qui décharge (`tests_vram_wait.OffloadDeclarationTwinTest`) — sans ce décompte, le rendu du composer attendrait pour
>   toujours le modèle que sa partition vient de charger (et le même cas existait d'une card à la
>   suivante). Le composer et l'enhancer déclaraient ce besoin à la main, à l'identique : copies
>   retirées (`REMOVAL_LEDGER R129`) ; le transcriber et l'imager, qui disent leur modèle,
>   attendent désormais aussi ;
> - **chaque process se joue sur SA file** — GPU s'il sollicite la carte, par défaut sinon : la
>   tâche se RE-LIVRE à l'autre file entre deux process (`task.retry(queue=…)`, le geste de
>   l'attente de VRAM — pas une chaîne Celery à côté du moteur, 4.8). Les process rendus ne se
>   rejouent pas (`steps_to_run`), leurs lignes portent la tâche (`plan`), Celery garde son
>   identifiant : la barre, les secondes mesurées (`processing_seconds`, que lit la file globale)
>   et les modèles employés (signal `produit`) du lancement sont reportés (`_launch_done`), et la
>   PHOTO du dernier rendu offerte aux glues (`ctx.previous_snapshot`) survit au plan : `plan`
>   garde le statut qu'il remplace (`output_summary.planned_from`), `process_runs.rendered_before`
>   reconnaît les lignes que CE lancement a annoncées (2026-10-14, `b20a3957` — mesuré sur le
>   live : sans elle, chaque « Appliquer » du Writer refaisait toute la mise en forme). Une
>   longue conversion CPU ne réserve plus la file GPU ; le post-traitement IA du converter y entre
>   à son tour ; la sortie d'une card GPU rend la file GPU dès que le modèle a rendu ;
> - **la priorité** d'une re-livraison est celle de l'app (`celery_priority_for`, la source des
>   routes), jamais celle du message : MESURÉ sur un worker jetable, un message envoyé sans
>   priorité se relit `priority: 0` — le converter serait entré en tête de la file GPU.
> - **la MÉMOIRE DU LANCEMENT** (2026-10-21, transcriber #2522) : re-livrée, la tâche continue
>   dans un AUTRE worker, dont la mémoire de processus est vide. Le squelette garde donc, au cache
>   et sous l'id du lancement, le modèle qu'il a retenu (`ctx.model_key` — un « auto » n'est plus
>   retiré à chaque livraison) et ce qu'un process DÉCIDE pour le suivant (`ctx.remember` /
>   `ctx.recall`) ; elle s'oublie à la fin RÉELLE du lancement (succès, échec, durée max), jamais
>   à une re-livraison, et un nouveau lancement retire le reste d'un lancement interrompu. Mesuré
>   avant : une transcription distante (Albert, file par défaut) suivie des locuteurs (file GPU)
>   nivelait 141 min d'audio DEUX fois (~110 s chacune). Gardes :
>   `tests_process_governance.TheLaunchRemembersAcrossDeliveriesTest`, contre-épreuves (mémoire et
>   fermeture neutralisées : rouges). ⚠ **Un FICHIER n'y a pas sa place** (corrigé le soir même,
>   décision de Fabien) : l'audio nivelé y vivait comme fichier temporaire (`ctx.keep_file`) ; il
>   est devenu la SORTIE DÉCLARÉE d'un process (`level`, `denoise`), gardée sur la card — voir
>   « Une préparation devient un process » ci-dessous. `keep_file` retiré (`REMOVAL_LEDGER`).
>
> **Le sens du drapeau, tranché** : `gpu` = le process sollicite la carte, par un modèle chargé
> dans le worker OU par un service local qui en charge un (Ollama hôte, service TTS). Les huit
> process LLM ou TTS passent à `True` (voix de l'avatarizer ; description, résumé, cohérence du
> describer ; résumé et cohérence du transcriber ; mise en forme et analyse du reader) : ils
> tournaient déjà sur la file GPU avec leur card, les laisser `False` les aurait fait charger
> l'Ollama hôte EN CONCURRENCE des traitements — la cause de la chute de l'hôte du 2026-08-19
> (route de `model_manager.assess_proposed`). Mesuré avant : le drapeau suivait l'étiquette `gpu`
> du catalogue sans exception, mais les deux voix divergeaient et tout process `llm` était
> `False` (sauf la jumelle du Writer, générée `True`). Garde : le drapeau égale les étiquettes
> `gpu` / `llm` / `tts` de la fonction, pour chaque process des dix apps.
> Gardes : `tests_process_governance` (13), `tests_process_pipeline` (l'attente dite sur la ligne
> du process), `composer.tests_pipeline`, `enhancer.tests` ; contre-épreuves par mutation.
> ⏳ **Restes, nommés** : (a) un appel LLM vers un modèle DISTANT compte encore comme GPU — la
> source n'est connue qu'à l'appel ; (b) le besoin VRAM est celui du modèle de la CARD, appliqué à
> chaque process GPU (la diarisation après la transcription) — un process ne déclare pas son
> modèle ; (c) le post-traitement IA du converter ne déclare pas son modèle (`conversion_model`
> rend `auto`) : il est sérialisé et déclaré, il n'attend pas sa VRAM ; (d) la DURÉE MAX reste
> celle de la card ; (e) le cam_analyzer route ses passes par la même règle (`Pass.gpu`, garde
> `tests_calc_routing`) mais hors squelette, sans le gouverneur.
>
> ✅ **(a) soldé pour le modèle de la CARD, (b) en partie — 2026-10-14, passation à la session du
> routage cloud** (`ROADMAP §8d` étape 4, décision de Fabien : *« si la tâche est prévue en
> distant, il ne faut pas réserver de créneau »*). **Mesuré d'abord** : le squelette TIRE déjà le
> modèle de la card avant la boucle des process (`run_item_task(model_key=…)`, « auto » résolu —
> le transcriber le tire une fois par lancement, `workers._model_key`, et sa glu relit ce même
> tirage) ; et les process LLM d'aujourd'hui (résumé, cohérence, mise en forme, analyse) passent
> par les aides de `llm_utils` vers l'Ollama hôte, en LOCAL quel que soit le profil — ils sont
> donc réellement GPU. Le seul process qui part en distant est celui qui emploie le modèle de la
> card, et la seule app qui ouvre les distants à ses cards est le transcriber (`options_cloud`).
> D'où une DÉCLARATION, pas une devinette : `ProcessSpec.card_model` — le process emploie LE
> modèle de la card. Tiré distant, il ne tient pas la carte (`task_skeleton._holds_the_card`) :
> file par défaut (`queue_of(spec, gpu)`), aucune attente de VRAM, aucune déclaration au
> gouverneur. Les AUTRES process GPU de la card restent GPU sans hériter du besoin du modèle
> distant (b, pour ce cas). Une glu sans déclaration emploie le modèle de la card par
> définition. Posé sur `transcriber.transcribe` ; exporté au manifeste `pipeline` (seulement
> quand il est vrai), relu (`pipeline_decl`) et réécrit par le générateur. Le test « modèle
> distant ? » a UN domicile, `cloud_models.is_cloud_key` (la copie en ligne de
> `backends/manager.backend_instance` le lit). Gardes : `tests_process_governance.
> TheDrawDecidesWhoHoldsTheCardTest` (7), sept contre-épreuves rouges.
> ⏳ **Ce qui reste de (a)** : un process LLM dont le modèle se tire À L'APPEL — le jour où les
> aides de `llm_utils` passeront par le tirage commun (`ROADMAP §8d` étape 5, enrichissement
> compris), il faudra que ce process résolve SON modèle avant le choix de file, comme la card.
> **De (b)** : un process GPU qui n'emploie pas le modèle de la card hérite toujours du besoin
> d'un modèle de card LOCAL (la diarisation après Whisper) — même remède : que le process
> déclare son modèle. (c), (d), (e) inchangés.

**Gestes de lancement** : un process · un étage (sous-pipeline) · tout · **compléter manquant +
périmé** (les deux boutons de `ROADMAP §9.2.bis`, généralisés).

**4.6 Sorties intermédiaires.** Relancer un process seul suppose que son amont soit disponible. La
sortie d'un process qui alimente un autre est donc **persistée** ou **recalculable à la demande**
(le monde Data a déjà posé « on persiste la DÉCLARATION, les valeurs sont un cache »,
`WAMA_DATA_WORLD.md:1529-1538`). Aujourd'hui un `TypedFrame` ne vit qu'en mémoire entre deux nœuds
fonction d'un même run (`studio/tasks.py:17`). L'anonymizer, lui, PERSISTE ses détections
depuis le 2026-10-04 (document `detections`, `common/utils/detections.py` — corrigé ce jour-là :
cette ligne disait qu'il n'en gardait aucune). Choix par process : décision ouverte n°2.

> **Une préparation devient un process — 2026-10-21, décision de Fabien** (*« rendre le
> pré-traitement en tant que process déclaré […] On garde le média intermédiaire comme pour toute
> chaîne de process […] Les jobs existants restent valables […] l'étape peut être facultative »*).
> Le nivellement et le débruitage du transcriber se faisaient DANS `transcribe`, dans un fichier
> temporaire, une fois par livraison (#2522 : nivelé deux fois). Ce sont deux process `optional`
> du pipeline — `level` (calcul sur le signal, file par défaut) et `denoise` (DeepFilterNet,
> GPU, interrupteur `preprocess_audio`, comme la partition complète du composer) — : deux
> process et non un, parce qu'ils ne tiennent pas les mêmes ressources et que `gpu` est un
> drapeau statique, exporté au manifeste. Chacun GARDE son audio (`leveled_audio`,
> `denoised_audio`, `ProcessSpec.outputs`) : sans lui, sa ligne n'aurait rien à reprendre. Ce que
> le moteur commun a gagné pour cela, et qui vaut pour toute app :
> - **une ligne compte tant que l'élément demande son process** (`AppPipeline.still_counts`) :
>   l'interrupteur ET `applies` au modèle que la card demande — pas la disponibilité (désinstaller
>   un modèle ne change pas une card). MESURÉ avant : un amont qui n'avait plus lieu (nivellement
>   décoché ; dans le composer, audio de cover retiré) laissait son aval périmé À JAMAIS, même
>   rejoué sans lui (`refresh` → `{'render'}` après la relance). Désormais l'aval est périmé UNE
>   fois — sa photo portait l'empreinte de cet amont —, valable dès qu'il est rejoué ;
> - **un aval lit la sortie de son amont par UN geste** : `output_of` (le fichier, tant que le
>   process a lieu — un vieux fichier d'un process décoché n'est plus écouté) et
>   `upstream_output(item, process, type)` — la donnée suit les liens DÉCLARÉS : le plus proche
>   amont qui rend ce type et l'a rendu (débruité, sinon nivelé, sinon l'entrée de la card ; un
>   amont qui a échoué laisse la place au précédent). Le composer l'a adopté pour la partition que
>   suit son rendu (`_score_to_follow`, écrit à la main jusque-là) ;
> - **un process DÉTACHÉ de son aval** (`ProcessSpec.split_from`) : une ligne de cet aval rendue
>   avant le détachement — sa photo porte encore les réglages du process détaché et son
>   interrupteur — a fait le travail en elle-même et VAUT pour lui tant que ces réglages n'ont pas
>   changé. C'est ce qui garde valables les transcriptions d'avant : sans lui, changer le type de
>   résumé d'une card nivelée aurait rejoué le nivellement PUIS la transcription entière ;
> - **la place d'un fichier de sortie** : `ctx.output_place(ext, nature=, model=, source_name=)`
>   (dossier de sortie de l'app au domicile de l'utilisateur, nom commun) — écrit dans le composer,
>   recopié par chaque glu qui rangeait un fichier ; adopté par le composer et le transcriber, la
>   consigne du rôle `codegen` le nomme ;
> - **une copie garde ce que l'utilisateur a DONNÉ et repart sans ce que ses process ont ÉCRIT**
>   (`AppPipeline.produced_fields`, lu par `duplicate_instance`) : le champ déclaré d'un process
>   qui a lieu pour la card, ou qu'une de ses lignes a rendu (un ancien résultat). MESURÉ avant :
>   chaque app recopiait ces champs à la main, DEUX fois (`clear_fields` de la vue ⧉,
>   `make_batch_views(output_fields=…)`), et les deux avaient dérivé (`parts_score` du composer
>   absent des deux ; les audios préparés du transcriber). Les listes ne nomment plus que ce
>   qu'aucun process ne déclare (texte, réponse d'un LLM, fichier d'une app sans pipeline).
>   ⚠ **Deux formes fausses écartées le même soir, à retenir** : (1) « vider TOUTE sortie
>   déclarée » — l'audio d'un avatarizer est la sortie de `speak` en mode « pipeline » mais
>   l'audio DONNÉ par l'utilisateur en mode « standalone » (`avatarizer/function_specs.py:33`) :
>   la copie l'aurait perdu (contre-épreuve rouge sur ce seul cas) ; (2) revenir aux listes à la
>   main, au motif que les tests de contrat rougissaient — ils supposaient que la copie désigne
>   TOUS les champs fichier ; l'invariant qu'ils tiennent (un fichier que la COPIE désigne survit
>   à l'original et n'est libéré qu'avec la dernière card) est désormais écrit tel quel, et un
>   résultat que seul l'original désignait part avec lui ;
> - **2026-10-22 — une relance COMPLÈTE retire ce qui ne compte plus** (`AppPipeline.
>   release_absent`, appelé par le squelette quand le lancement n'est pas borné) : la ligne et la
>   sortie d'un process que l'élément ne demande plus (prétraitement désactivé) quittent la card —
>   la sortie LIBÉRÉE (sur le disque, l'utilisateur prévenu), jamais effacée. Un ▶ borné garde
>   tout : le cas de Fabien — « tâche complète sans prétraitement, puis le prétraitement SEUL, puis
>   les étapes suivantes sur l'audio préparé » — tient tel quel (garde `…test_leveling_added_later
>   _and_run_alone_then_feeds_the_next_steps`) ;
> - **2026-10-22 — un process peut ne pas LIRE ses amonts** (`ProcessSpec.upstream_switch`, un
>   booléen de l'élément, déclaré au schéma) : à faux, il lit l'entrée de la card pour le type qu'il
>   consomme ; ces amonts ne le concernent plus (`read_upstreams` : photo, péremption, relance,
>   `upstream_output`). Demande de Fabien : l'audio préparé sert AUSSI l'intelligibilité pour la
>   correction humaine — « Transcrire l'audio préparé » décoché, il reste produit et écoutable,
>   la transcription et les locuteurs écoutent l'original. Exporté au manifeste `pipeline`, relu
>   et régénéré (`pipeline_decl`, `function_specs_gen`) ;
> - **les versions d'un média lu** (`Surface.sources_of`) : la page de correction propose
>   « Original / Nivellement / Débruitage » — dérivé du pipeline et de ce que CONSOMMENT les briques
>   qui lisent le rôle ; le transport recharge à la même position et le dit au bus (`source`), la
>   ligne de temps relit les pics de la même version. Aucune app ne nomme ses versions.
>   ✅ **2026-10-26 — et l'ENTRÉE de la card** (Fabien : « comme pour le Transcriber, avoir le
>   choix de l'audio à jouer entrée/sortie pour comparer ») : quand elle est du type lu et n'est
>   pas déjà l'une des versions, elle vient EN TÊTE sous la clé `surfaces.INPUT_SOURCE`, libellée
>   « Entrée ». Elle se lit par la déclaration de la face Entrée de l'aperçu
>   (`preview_utils.work_input_name` : la clé `source_file` de la spec de détail, filtrée par
>   `is_work_input` — la règle « jamais une référence » que `_input_preview` applique, sortie en
>   fonction pour ses deux lecteurs). Le composer fait donc écouter le cover à côté du rendu ; le
>   transcriber, dont le champ lu EST l'entrée, n'en gagne rien. Le défaut reste le champ lu.
>   Garde : `tests_surfaces.ComposerScoreSurfaceTest.test_the_transport_offers_the_input_beside_the_render`.
> - **2026-10-22 — relancer une card EN COURS, après confirmation** (décision de Fabien : « on
>   accepte l'enregistrement des réglages pendant un traitement et on permet de relancer le job
>   complet ou par étapes […] demander confirmation à l'utilisateur »). Quatre pièces, communes :
>   ① les routes de réglages des dix apps (et le générateur, `views_gen.corps_update`) acceptent
>   un élément en cours, et n'écrivent que les colonnes CHANGÉES (`batch_views.columns_changed`,
>   aussi pour `write_element_settings`) — un `save()` complet réécrivait le statut et les sorties
>   que la tâche venait de poser ; ② la confirmation vit dans `queue-actions.js` (phase de
>   capture sur « Enregistrer et relancer », ↻ et le ▶ d'une étape) : elle demande, obtient un
>   accord à usage unique (`api/replace-grant/` → `process_control.grant_replace`), puis REJOUE
>   le geste — le lancement reste celui de l'app ; ③ `begin_processing` consomme l'accord (de CE
>   compte seulement) au lieu de refuser, referme les lignes ouvertes, révoque la tâche (une
>   re-livraison en attente ne repart pas) ; ④ l'arrêt est COOPÉRATIF, un worker `--pool=solo`
>   ne pouvant pas être tué en cours de tâche : le squelette vérifie qu'il est toujours le
>   lancement de l'élément (à la progression, au plus toutes les 2 s, avant chaque process, avant
>   d'écrire le succès) et se retire sans rien écrire sinon (`LaunchSuperseded`). Le même geste
>   rend enfin ⏹ effectif sur la file GPU. ⚠ Tant que la tâche n'a pas vu SA tâche sur
>   l'élément, une autre ne prouve rien (la vue la pose juste après `.delay()`) ; une
>   re-livraison reprend ce qu'elle avait vu (mémoire du lancement). Hors squelette (studio,
>   cam_analyzer), l'arrêt reste celui d'avant.
> Gardes : `tests_relaunch_during_processing` (squelette, accord, vue, routes des dix apps en
> cours, colonnes changées, geste JS en V8 — contre-épreuves rouges : vérification neutralisée,
> accord ignoré, un refus rétabli, bloc JS coupé, sauvegarde complète). `tests_process_pipeline` (`AnUpstreamThatNoLongerTakesPlaceTest`,
> `WhatADownstreamReadsTest`, `AProcessSplitFromItsDownstreamTest`), `tests_task_skeleton_contract`
> (la place d'une sortie, pour les dix apps), `tests_process_pipeline.ADuplicateStartsWithout
> WhatItsProcessesWroteTest` (toutes les apps à pipeline, l'audio de l'avatarizer, l'ancien
> résultat, aucune liste de vue ne recopie un champ dérivé), `tests_queue_delete_contract` et
> `tests_retention` (l'invariant de partage), `transcriber.tests_pipeline.
> ThePreparationIsDeclaredTest` (8, dont la vue ⧉), `composer.tests_pipeline.…a_duplicate_starts_
> without_any_output_of_its_processes` ; scénario `transcriber.editor_parity` (66/66 + « Versions »
> 5/5) ; contre-épreuves en mémoire, toutes rouges.
> - **2026-10-22 — un process DÉCLARE les mesures sans référence de sa sortie**
>   (`ProcessSpec.checks`, registre `result_evaluation.register_check`) : jouées par le squelette
>   à la fin du lancement, gardées sur SA ligne (`process_runs.annotate`), montrées par la bande
>   des process (taux, « Relancer avec » le réglage qu'elles proposent) et par la face
>   « Évaluation ». Exportées au manifeste et relues par le générateur (comme `upstream_switch`).
>   1ʳᵉ : la part de la parole qu'une transcription couvre (`WAMA_QUALITE §9bis`, garde (b)).
>   `AppPipeline.input_of` : LE geste « ce que ce process a écouté » (amont, sinon entrée de la
>   card), que la glu du transcriber emploie aussi.
> ✅ **Restes soldés le 2026-10-22** (demande de Fabien : « aligner les restes ouverts ») :
> (a) **toutes les glues placent leur sortie par `ctx.output_place`** — anonymizer (détections,
>   floutage), converter (sortie et conversion brute ; la conversion rapide « à côté de la source »
>   reste la sienne), avatarizer, enhancer, imager, synthesizer, et la glue générée (`tasks_gen`).
>   La brique a pris les trois variantes qu'elles écrivaient à la main : `folder` (`output/media`,
>   `output/image`…), `index`/`total` (les images de l'imager), `card_id=False` (l'enhancer, dont
>   les noms ne changent pas). Le synthesizer rangeait par `FieldFile.save()`, qui ENREGISTRAIT
>   L'ÉLÉMENT ENTIER en cours de tâche — il aurait réécrit des réglages enregistrés pendant le
>   traitement ; le texte extrait qu'il écrivait au passage va désormais dans `fields`. Seule
>   exception déclarée : l'amélioration faciale de l'avatarizer, placée à côté de la copie que lui
>   tend la brique de sortie (`output_step`). Garde : `tests_task_skeleton_contract.
>   …no_glue_composes_its_output_place_by_hand` (par AST, toute fonction qui reçoit `ctx`) ;
> (b) ✅ tranché (relance complète → libéré, `release_absent`) ; entre la désactivation et la
>   relance, l'aperçu le montre encore (« le contenu PRÉSENT décide ») ;
> (c) **la version écoutée est gardée sur la card** (`Surface.sources_setting`, réglage
>   `listened_sources` du transcriber) ;
> (d) **le générateur suit la règle des apps** : `views_gen.champs_sortie` ne nomme plus une sortie
>   déclarée d'un process (la brique de duplication la dérive) — garde étendue au code GÉNÉRÉ.
> ⚠ Trouvé en passant, corrigé : « Transcrire l'audio préparé » (`upstream_switch`) avait sa
> surcharge mais pas sa place dans `include` — ni la modale ni la route ne le connaissaient.
> `derive_from_model` refuse désormais une surcharge sans champ exposé.
> ⏳ **Reste NOUVEAU, nommé** : le générateur compte encore comme SORTIES les entrées de
> référence (`voice_reference` du synthesizer, `reference_image` de l'imager, `reference_score` du
> composer, `avatar_upload` de l'avatarizer) — ses ports d'entrée (`reference_voice`, `work_image`…)
> ne disent pas leur CHAMP, donc `ports_entree` ne les écarte pas : un ⧉ d'une jumelle vide la voix
> de référence que l'utilisateur avait donnée. À porter : le champ du port au manifeste, puis la
> liste du générateur dérivée de lui.

**4.7 Les enrichissements deviennent des process optionnels.** Le résumé à la demande du
transcriber (`enrich_transcript`) et l'analyse du reader sont aujourd'hui **hors contrat** du
squelette, parce qu'ils corrompraient l'état de l'item (`task_skeleton.py:30-32`). Avec une ligne par
process et un état de card DÉDUIT, cette corruption n'existe plus : ce sont des process `optional`
comme les autres.
✅ *Réalisé (relevé le 2026-10-31)* : `summarize` (transcriber, 03/10, `transcriber/function_specs.py:240`)
et `analyze` (reader, 13/10, `reader/function_specs.py:101`) sont des process `optional` ; reste à
retirer la route et la tâche `enrich_transcript` (`transcriber/workers.py:964-965`,
`transcriber/views.py:1032-1033`).

**4.8 La leçon à ne pas refaire.** Les étapes vivent DANS le moteur commun, jamais dans une chaîne
posée à côté. L'anonymizer a eu une vraie chaîne Celery (détection × N → floutage), supprimée le
13/08 : elle avait perdu l'interpolation, le format de sortie, le statut RUNNING, l'ETA, la
notification et l'annulation, et décodait la vidéo N+1 fois (`anonymizer/tasks.py:289-296`).

> ✅ **P4, 2ᵉ pilote LIVRÉ le 2026-10-03 — le TRANSCRIBER en QUATRE process** (`transcriber/
> function_specs.py`, glues `workers.PROCESSES`) : `transcribe` (requis) → `diarize`,
> `summarize`, `coherence` (optionnels, interrupteurs `enable_diarization` / `generate_summary` /
> `verify_coherence`). Ce que le pilote a demandé à la brique, et qu'elle sait désormais pour
> toute app :
> - **l'interrupteur d'un optionnel** (`ProcessSpec.toggle`, un champ booléen de l'élément) :
>   désactivé, le process n'a pas lieu et ne pèse plus sur l'état de la card (règle 4.4) ; la
>   bande en fait une **case à cocher** (`settings_url`, écrite par la route de réglages de la
>   card) — le dernier reste de 5.1 ;
> - **un optionnel qui échoue ne fait plus échouer la card** (squelette) : sa ligne passe en
>   échec, la console le dit, la suite continue ; l'état déduit est « à compléter » et ▶ ne
>   rejoue que lui. C'est le cas que le transcriber avalait (résumé en échec sous une card
>   « terminée ») ;
> - **l'empreinte d'une sortie qui n'est pas un fichier** (`output_fingerprint` au contrat de
>   la glu) : le texte d'une transcription périme son aval quand il change ;
> - **le résultat d'un process s'efface quand CE process est rejoué** (dans sa glu), plus au clic
>   du lanceur : changer le type de résumé ne doit pas effacer la transcription ;
> - **les lignes d'une page se lisent en UNE requête** (`process_pipeline.preload`) — la bande
>   coûtait six requêtes par card.
> **A/B objectif, 5 min d'audio réel, Whisper + locuteurs + résumé + cohérence** : texte,
> segments et locuteurs IDENTIQUES entre la tâche unique (worker en service, 155,6 s, modèles
> chauds) et les quatre process (207,7 s dans un process FROID : 86,8 + 104,8 + 11,8 + 3,6 s,
> dont le premier chargement de Whisper et de pyannote) ; type de résumé changé → le résumé SEUL
> est rejoué (2,5 s) ; ▶ des locuteurs seuls → 3,7 s, résumé et cohérence deviennent périmés.
> Gardes : `transcriber/tests/tests_pipeline.py` (14), `tests_process_pipeline` (interrupteur,
> optionnel en échec, empreinte déclarée, une requête par page).
> ⏳ Restes : `enrich_transcript` (résumé à la demande, hors contrat) est remplacé dans les faits
> par le ▶ du process `summarize` mais sa route et sa tâche existent encore ; la CORRECTION
> manuelle comme process (4.3, 4ᵉ cas) n'est pas engagée (décision à part) ; le manifeste `app`
> du transcriber est à régénérer (il porte aussi le travail d'autres sessions).
>
> ✅ **ALIGNEMENTS du 2026-10-03 (étape ③ du brief)** :
> - **l'exécuteur du studio écrit les lignes communes** (`ProcessRun`, adressées par le run, une
>   par nœud app ou fonction) et le nœud fautif passe `FAILURE` — une table d'exécution pour les
>   files ET le studio ; `node_states` reste ce que le canvas lit ;
> - **le cam_analyzer UTILISE le moteur dont il était le modèle** : `Pass` est un `ProcessSpec`
>   étendu (étage, par caméra, tâche, taille ETA), `topological_order` délègue au tri commun —
>   qui a repris SON algorithme, stable par ordre de déclaration (le tri d'avant, par vague, ne
>   tenait pas la promesse dont le registre dépend : placer un recalage avant le tracking sans
>   en faire un amont) —, `recompute_stale` délègue la règle à `process_runs.stale_nodes` (un
>   nœud par ligne type × caméra). Rien ne change pour les données ni pour l'interface.
> - 🔄 **`AnalysisPass` → `ProcessRun`, en trois étapes** (session cam_analyzer, à la demande de
>   Fabien) : **étape 1/3 faite le 2026-10-03** (`7b7ccd83`) — chaque écrivain de passe du Lab
>   écrit AUSSI sa ligne commune (élément = la session d'analyse, nœud = la passe,
>   `instance_key` = la caméra, statuts traduits à l'écriture) ; **étape 2/3 faite le
>   2026-10-04** — l'historique repris (`manage.py backfill_pass_lines` : 77 lignes créées,
>   79/79 passes concordantes) PUIS les LECTEURS basculés sur `process_runs.lines` (panneau,
>   péremption par ligne, réutilisation du tracking, ETA, calcul interrompu ; le panneau garde
>   son vocabulaire par `lab_status`) ; **étape 3/3 le 2026-10-04 (GO de Fabien)** — `ProcessRun`
>   est la SEULE trace des passes (écrite directement, plus sous `safely`) ; libellés dans le
>   registre (`Pass.label`) ; panneau, « compléter les passes » et ETA en `JOB_*` ;
>   `process_runs.start` garde la taille de la durée précédente (`eta_size_s`), que l'étape 2
>   avait perdue ; modèle `AnalysisPass` retiré (`REMOVAL_LEDGER` R97-R99) ; sa TABLE est
>   supprimée (`cam_analyzer/0032`, 2026-10-04) et sauvegardée — **`AnalysisPass` → `ProcessRun` :
>   ✅ CLOS**. ✅ L'exécuteur du studio RELAIE `AWAITING_RESOURCES`
>   depuis le 2026-10-04 (un nœud `app` montre l'attente de son élément, qui ne compte pas dans
>   son délai — `studio/tests/tests_node_states.py`) ; ⏳ il ne produit pas `STALE` (rejouer un run
>   nœud par nœud : décision ouverte n°4).
>
> 🔄 **P6 ENGAGÉE le 2026-10-03 — les apps hors squelette y entrent, une par une** :
> - **synthesizer** (`44064f5b`) : `synthesize_voice` → `run_item_task`, un seul process. Le
>   squelette a gagné `ServiceNotReady` : une glu qui dépend d'un SERVICE encore en chargement
>   (le microservice TTS) le dit, et la tâche est re-livrée (60 × 10 s, puis un échec DIT) —
>   la politique que deux apps tenaient à la main autour de `self.retry()`, dont l'épuisement
>   laissait l'élément « en cours » pour toujours.
> - **avatarizer** : pipeline de DEUX process, `speak` (texte → audio, mode pipeline seulement,
>   sortie `audio_input`) → `animate` (MuseTalk / TalkingHead + CodeFormer). Changer l'avatar,
>   le cadrage ou la qualité ne re-synthétise plus la voix ; une animation en échec se relance
>   sans refaire l'audio. Le modèle TTS tiré par « auto » n'est plus écrit dans le réglage (il
>   est sur la ligne `speak`). Joué en réel : speak 2,0 s + animate 245 s, puis cadrage changé →
>   `animate` seul. ✅ La card montre sa bande « Voix → Animation » avec ▶ et ⚙ par process
>   (`d78d115e`, smoke navigateur vert). ✅ **CodeFormer est le process `enhance`
>   (« Visage ») depuis le 2026-10-04** : TROIS process pour une photo. Il a toujours lieu pour
>   une photo, comme « Sortie » — demandée, l'amélioration garde la vidéo animée à côté
>   (`native_outputs`) ; retirée, la vidéo animée reprend sa place sans rien recalculer ; sans
>   objet pour un avatar 3D. C'est la glu du process de sortie avec une transformation d'app
>   (`output_step(transform=, apply=)`) — aucune seconde mécanique. Joué en réel (compte de
>   test) : voix 108 s + animation 255 s ; amélioration demandée → CodeFormer SEUL, 112 s ;
>   retirée → 0,4 s. ⏳ L'ETA d'une card « qualité » reste lue sous une clé (`avatarizer:quality`)
>   que plus aucun process n'apprend : chaque process apprend la sienne (`avatarizer:fast`,
>   `avatarizer:codeformer`), la vue n'en additionne pas deux. ✅ *2026-10-05 (relevé le 2026-10-31) :
>   la vue lit la clé de l'animation (`avatarizer_eta_key_size`, `avatarizer/workers.py:109-125` :
>   `avatarizer:fast` / `talkinghead`, plus de clé de qualité) — cf. 4.5.*
> - **transcriber, process `import`** (demande de Fabien) : une card qui porte un document
>   (port `work_result`) joue le MÊME pipeline, `import` à la place de `transcribe` — deux
>   process `required` qui s'excluent par `applies`, et dont dépendent locuteurs, résumé et
>   cohérence (un amont sans objet est ignoré : rien à ajouter au moteur). Une transcription
>   reprise d'un autre outil peut donc être résumée, vérifiée, attribuée à ses locuteurs —
>   sans charger de moteur de transcription. Le dépôt du document écrit la ligne `import` (un
>   ▶ ultérieur ne ré-importe pas un document inchangé) et retire celle de `transcribe`. La
>   tâche `import_existing_result_task` et sa route Celery disparaissent. Locuteurs d'une card
>   importée : l'interrupteur décide seul ; un document sans heures n'a rien à attribuer.
>   ✅ **L'étage B de l'alignement est le process `align`** (`dc6fedeb`, décisions de Fabien du
>   03/10) : optionnel sans interrupteur, après `import`, AVANT les locuteurs (pyannote
>   attribue par le temps) et la cohérence (qui écrit ses marques sur les segments que
>   l'aligneur réécrit) ; il a lieu pour un document SANS heures (propriété du document : pas
>   SRT ni VTT) et **ne part qu'au lancement de la card, jamais au dépôt** — un document posé
>   sur une card jamais lancée ne mobilise pas le GPU. Joué en réel : dépôt sans GPU, puis ▶ →
>   import, alignement (Whisper pour les repères, aligneur du catalogue), 133 s. ⚠ ▶ sur une
>   card importée passe par la file GPU (la tâche du pipeline), plus par `default`.
> - **anonymizer** (`ea423d57`) : `process_single_media` → `run_item_task`, un seul process. L'app
>   garde ce qui lui est propre (verrou de dédoublonnage, arrêt demandé, simulation de
>   progression, aperçu « pendant », couverture multi-modèles — inchangée). La ligne nomme le
>   modèle EMPLOYÉ sous « auto ». Corrigé au passage : verrous non rendus quand la tâche sortait
>   par l'arrêt ; média sans fichier qui sortait sans rien dire.
> - **imager** : `generate_image_task` et `generate_video_task` → `run_item_task`, chacune sa
>   glu ; onze échecs écrits à la main (`status='FAILURE'` + `save()` + `return`) deviennent des
>   exceptions, neuf écritures de progression deviennent `ctx.progress`. L'app garde ses deux
>   gardes (génération déjà terminée, tâche fantôme re-livrée). *(Retirées le 2026-11-05,
>   R215 : elles refusaient le lancement du nœud du Studio, qui envoie la tâche sans
>   `begin_processing` ; celles du squelette tiennent les deux cas.)* ⚠ L'imager n'avait AUCUNE durée
>   max : le défaut du squelette (30 min) aurait arrêté une vidéo réelle de 74,7 min et une image
>   de 39,2 min — `TASK_MAX_MINUTES['imager'] = 120`, mesuré ; un modèle plus lent se règle au
>   model manager.
> - ✅ **Plus aucune app Médias hors squelette** (les dix passent par `run_item_task`).
> - ✅ **Le process « SORTIE », commun aux cinq apps qui rendent un fichier** (décision de
>   Fabien du 03/10 : « garder l'image d'origine dans la brique de sortie, pour les cinq apps à
>   la fois ») — imager, composer, synthesizer, anonymizer, enhancer (ses deux files). Chaque
>   card joue « <moteur> → Sortie » ; **changer le format, la qualité ou l'agrandissement ne
>   rejoue plus le moteur**.
>   - La brique : `common/services/output_process.py` (`output_spec`, `output_step`, et pour la
>     glu du moteur `drop_previous_outputs`, `generated`, `forget_lost_generation`) sur
>     `output_formats.render_outputs`. Tant que la sortie TRANSFORME le fichier, l'original est
>     gardé à côté du rendu (`<nom>.native<ext>`, champ `native_outputs` du mixin
>     `NativeOutputsMixin`, déclaré à la rétention) ; sans transformation, UN seul fichier.
>     `output` a TOUJOURS lieu : c'est en revenant au format d'origine qu'il rend l'original.
>   - Ce que la glu d'un moteur déclare : une EMPREINTE (`output_fingerprint`), plus
>     d'`output_ref` — la sortie déplace son fichier, un chemin se perdrait et ferait rejouer.
>     Des originaux disparus font rejouer le moteur (sa ligne est oubliée avant le squelette).
>   - Ce qui a changé de comportement : les LANCEURS ne retirent plus la sortie au clic
>     (composer, synthesizer) — c'est la glu du moteur qui remplace ; le modèle tiré par
>     « auto » n'est plus ÉCRIT dans le réglage (imager, synthesizer — il se lit sur la ligne
>     du moteur) : un réglage surveillé qui changerait pendant son propre process se périmerait
>     lui-même ; une copie de card repart sans originaux gardés.
>   - ⚠ **Trois défauts trouvés par les essais RÉELS**, invisibles aux tests à doublures :
>     l'agrandissement de sortie échouait toujours en service (temporaire dans `/tmp`, sortie
>     sur un autre système de fichiers) ; un échec en cours de sortie laissait un original
>     orphelin ; et, dans le MOTEUR COMMUN, une glu qui AJUSTE un réglage qu'elle surveille (le
>     composer plafonne la durée : 5 s → 10 s) rendait son process périmé par son propre
>     résultat — la photo des réglages est désormais prise à la FIN du process
>     (`process_runs.succeed(settings_snapshot=)`).
>   - Joué en réel : imager (SDXL 153 s ; WebP + ×2 → sortie seule 56 s ; retour 0,02 s),
>     composer (rendu 144 s ; MP3 1,2 s ; retour 0,6 s), anonymizer (3,1 s ; WebP 0,7 s),
>     enhancer image (14 s ; WebP 0,6 s) et audio (3,3 s ; MP3 0,6 s). ⚠ Le synthesizer n'a PAS
>     été joué en réel avec ce découpage (service TTS arrêté au moment de l'essai).
>   - ⏳ Restes : dans la modale ⚙ « Sortie », l'imager et l'anonymizer montrent encore des
>     champs hors périmètre (consigne et taille ; classes) — ce sont des champs que l'app pose
>     hors schéma (✅ soldé le 04/10 : une modale à portée ne rend que le schéma, `§11 #38`) ;
>     CodeFormer de l'avatarizer est séparé (✅ 04/10, ci-dessus) ; ✅ **détection et floutage de
>     l'anonymizer séparés le 2026-10-04** (décision de Fabien, ci-dessous).
> - ✅ **ANONYMIZER — « Détection » → « Floutage » → « Sortie » (2026-10-04, décision de
>   Fabien : « on sépare détection/segmentation et floutage… et ça nous permettra de faire un
>   switch en during_preview entre détection et floutage »).**
>   - **Le format n'est pas neuf** : c'est le type de donnée commun `detections` (glu
>     inter-mondes, `catalog/data_types`), écrit sur disque par la brique
>     `common/utils/detections.py` — JSON, une ligne par frame qui a des détections (boîte,
>     contour en polygones quand le modèle segmente, piste préfixée du rang du modèle). Champ
>     fichier de la card `detections_file` (migration 0033 additive, `db_default`), vidé à la
>     duplication, libéré au retrait comme la sortie.
>   - **Les moteurs DÉTECTENT** : `Anonymize.detect` (YOLO, une passe par modèle EN FLUX — la
>     passe unique d'avant gardait toute la vidéo en mémoire pour la flouter ensuite) et
>     `SAM3Processor.detect` (masques → polygones, libellé = concept) rendent le document ;
>     `DetectionBackend.process` = `detect` (point d'entrée du contrat commun). Ils n'écrivent et
>     ne floutent plus rien.
>   - **Le floutage se joue SANS MODÈLE** depuis le document : `blur_utils.blur_detections`
>     (contour, sinon rectangle) et `detections.rewrite_media` (image par image, audio recollé ;
>     `render_media` jusqu'au 2026-10-05 — `check_redundancy` la rapprochait par le nom de la
>     colle `_render` du composer —, puis `paint_media` le même jour, abandonné à la question de
>     Fabien : « paint » désigne dans WAMA la GÉNÉRATION par IA, l'inpainting de l'imager ;
>     elle ne fait que réécrire le média en appliquant une fonction aux images qui ont des
>     détections).
>     L'interpolation des trous d'un objet se fait À LA LECTURE (`by_frame`) : la couper ou la
>     régler ne redétecte pas. Réglages surveillés : détection = fichier, mode, classes, prompt,
>     modèle, précision, segmentation, seuil ; floutage = intensité, bords, agrandissement,
>     flou progressif, interpolation. Les réglages d'AFFICHAGE (`show_*`) ne périment rien :
>     ils pilotaient une fenêtre OpenCV côté serveur que personne ne voyait, ils pilotent
>     désormais la vue « Détection » de l'aperçu.
>   - **Deux défauts trouvés en séparant** : l'agrandissement de la zone (`roi_enlargement`)
>     de la card n'était JAMAIS appliqué (le moteur lisait `ROI_enlargement`, la tâche passait
>     `roi_enlargement` — 1,05 en dur) ; les bords arrondis (`rounded_edges`) n'étaient pas
>     transmis. Les deux suivent désormais la card.
>   - **Aperçu « pendant » à plusieurs vues** (brique commune, pas un mécanisme d'app) :
>     `preview_utils.publish_partial(variant=, label=)` + `PartialFrames` (frames JPEG limitées
>     dans le temps) ; la face PENDANT liste les vues et sert celle demandée (`?variant=`) ;
>     l'inspecteur affiche le bouton [Détection | Floutage] et garde le choix d'un tick à
>     l'autre. Pendant la détection, la frame avec ses détections ; pendant le floutage, les
>     deux vues de la même frame.
>   - **Mesures** : en réel (GPU, compte de test) — image YOLO : détection 2,2 s, floutage
>     0,2 s ; flou changé → floutage seul 0,4 s. Vidéo de 6 s : détection 8,1 s (150 détections,
>     une piste), floutage 5,3 s, aperçus publiés 5 « Détection » + 2 « Floutage » ;
>     interpolation coupée → floutage seul. SAM3 (« face ») : un contour, flou au contour (vu à
>     l'écran). Navigateur (serveur de dev jetable WSL) : bande « Détection → Floutage →
>     Sortie », bouton de bascule, vue par défaut = floutage, choix tenu, 0 erreur JS.
>   - ~~⏳ Restes : une face « Détection » APRÈS le traitement~~ — ✅ **livrée le 2026-10-05**
>     (ci-dessous) ; l'ETA par process est soldée par l'entrée « ETA par process » plus haut.
>   - ✅ **Retours de Fabien sur la card #1026 (2026-10-05)** — trois défauts vus à l'usage :
>     - **L'interpolation laissait les trous** : `by_frame` ne reliait que deux détections de la
>       MÊME piste, et `max_gap_for` plafonnait le réglage à 0,5 s de vidéo SANS LE DIRE (50
>       valait 7 à 15 images). Les détections sans piste (SAM3, ou YOLO qui réattribue un id
>       après une perte) restaient isolées : **18 trous sur 19** subsistaient sur #1026.
>       Désormais deux détections sont le même objet par la piste, OU par la place
>       (recouvrement, ou déplacement du centre borné par l'écart — un petit objet rapide est
>       suivi, un saut lointain non) ; le plus proche est le successeur ; **le réglage est la
>       seule limite** (libellé et aide le disent). Mesuré sur #1026 : **1 trou sur 19** (67
>       images, au-delà du réglage de 50).
>     - **Les primitives de trajectoire sont COMMUNES** (recadrage de Fabien le jour même : « les
>       fonctions du cam analyzer sont censées être dans le commun ») : le recouvrement
>       `geometry.shapes.box_iou` et le trou comblé en COURBE `kinematics.gap_fill.hermite_gap`
>       vivent dans la bibliothèque de fonctions `wama_data/functions`, où le cam_analyzer prend
>       déjà son lissage (`kalman_rts_cv`) et son extrapolation. Portés depuis le cam_analyzer
>       (`hermite_ghost` de ses fantômes, `box_iou`) ; les seuils de la courbe sont devenus des
>       paramètres (mètres là-bas, pixels à l'échelle de l'objet ici). Le centre d'une détection
>       déduite part à la vitesse d'ARRIVÉE de l'objet et rejoint sa vitesse de REPRISE, au lieu
>       d'une droite. Trois copies de l'IoU (cam, `placement_metrics._iou`, la mienne) → une ;
>       ✅ les anciens noms du cam_analyzer et du monde Data DÉLÈGUENT (`0b5ea0c4`, session
>       cam), gardé par `tests_gap_fill.TheOldCopiesDelegateTest` (la fonction commune
>       substituée, l'ancien nom la suit).
>     - ✅ **EXTRAPOLATION aux bouts d'un objet** (décision de Fabien le même jour, `80d7af0c`) :
>       un objet reste flouté `max_extrapolation_frames` images (défaut **5**, `0` = jamais)
>       avant sa première détection et après sa dernière — là où un visage entre dans le champ
>       sans être encore vu. **Réglage SÉPARÉ de l'interpolation** (question de Fabien : un
>       seul nombre ou deux ?) : encadrée par deux observations, l'interpolation comble 50
>       images sans inventer ; l'extrapolation n'a qu'un côté et dérive au-delà de quelques
>       images — un nombre commun aurait forcé à mal régler l'un des deux. Vitesse de bord sur
>       3 maillons tenue CONSTANTE, par `kinematics.extrapolate_speed_accel` (commune) nourrie
>       de deux points (aucune accélération devinée d'un seul côté) ; immobile sans vitesse ;
>       bornée à la vidéo (longueur inconnue : pas de borne, le rendu ne lit pas au-delà).
>       Marquée `interpolated` (le floutage la ramène dans l'image) + `extrapolated`. Migration
>       0035 additive (`db_default`), `stales=("blur",)` : le changer rejoue le floutage seul.
>     - ✅ **Retours de Fabien sur SAM3, card #1034 (2026-10-05)** — « l'interpolation mélange
>       les segmentations », « un visage segmenté devient un rectangle », « les finitions ne sont
>       pas appliquées », « le floutage dure autant que la détection ». Tous MESURÉS, tous vrais :
>       SAM3 ne donne aucune piste et ses objets « clignotent » (2 à 7 par image) ; la liaison par
>       la place tolérait UNE TAILLE PAR IMAGE MANQUANTE sans borne → **394 trous reliant deux
>       objets différents** (jusqu'à 26 tailles), **10 916 détections déduites, toutes
>       rectangulaires** ; le floutage au contour ignorait agrandissement et bords, fondait VERS
>       L'INTÉRIEUR — **0,2 % des pixels des formes entièrement floutés au flou progressif 100,
>       des plaques LISIBLES** (vu sur l'image) —, et flouait l'image entière par détection
>       (**656 ms/image** ; floutage 458 s contre 500 s de détection).
>       Corrigé : liaison `_link_cost` (même classe, tailles comparables, position près de celle
>       que PRÉDIT la vitesse de l'objet, ou près de sa dernière position avec une tolérance
>       bornée à 3 images) ; une détection déduite garde la FORME de la plus proche relevée
>       (`_moved_polygons`) ; floutage des formes `blur_utils.blur_shapes` — couvertures réunies,
>       UN flou de la zone qui les contient, mêmes finitions qu'un rectangle, fondu VERS
>       L'EXTÉRIEUR. Mesuré sur les 100 premières images de #1034, réglages de la card : formes
>       entièrement floutées **0,2 % → 100 %**, **656 → 47 ms/image** ; déduites 10 916 → 4 067,
>       aucune rectangulaire ; sauts de plus de 2 tailles 394 → 54 (dans la tolérance bornée) ;
>       #1026 inchangée (1 trou sur 19). Identique au pixel près à l'ancien flou sans finitions
>       (garde `BlurShapeTest`). ⚠ Le protocole du 19/08 prévoyait une bascule
>       `feature_flags` : `Media` n'a pas de champ de configuration, le retour arrière est un
>       `git revert` ; la comparaison chiffrée, elle, est faite. Retraits : `REMOVAL_LEDGER` R103.
>       ⚠ **Revérification du 2026-10-06 (« rien réinventé ? »)** : `blur_shapes` refaisait trois
>       gestes des détections — rectangle englobant, mise à l'échelle autour du centre, dessin du
>       masque. Il les PREND désormais : `Bounds.scale` (non borné à l'image, `shape=None` : la
>       forme garde ses proportions), `detections.fit_polygons` (le SEUL transport d'une forme
>       d'un rectangle à un autre, que `_moved_polygons` prend aussi), `polygons_to_mask`.
>       Gardes `BlurShapeTest` (dont la forme agrandie au bord de l'image), mutations prouvées.
>     - ✅ **La modale d'aperçu et son plein écran (2026-10-06, demande de Fabien : « mettre la
>       during_preview en plein écran », puis « la modale et le plein écran avec entrée,
>       détection, comparaison, sortie »)** — brique COMMUNE (`media-preview.js`), toute app.
>       Quatre trous, aucun ne levait d'erreur : la face PENDANT du volet n'ouvrait pas la
>       modale (le double-clic rouvrait la face précédente) ; la modale ignorait cette face (une
>       image figée) ; ouverte d'une VIGNETTE de card, elle n'avait jamais ses faces (adresse de
>       l'élément non transmise par `openPreview`) ; le plein écran était une surcouche réservée
>       aux images, sans faces. Désormais : la modale suit la face Pendant EN DIRECT (même
>       cadence et même vue que le volet, barre des vues À PART sous celle des faces — la vue
>       « Détection » n'est pas la face « Détection »), ouvre sur Pendant un élément en cours,
>       repasse à la Sortie à la fin ; le PLEIN ÉCRAN d'un élément est la modale agrandie
>       (`modal-fullscreen`, bouton d'en-tête, ou l'image), médias à toute la hauteur — faces,
>       surcouche des détections, Comparer et direct compris ; la surcouche image seule reste
>       pour les galeries sans élément. Au passage : la navigation au clavier de la modale
>       levait une `ReferenceError` depuis le 2026-07-21 (`data` au lieu de `item`). Vérifié au
>       navigateur (serveur jetable, card témoin traitée en réel puis repassée « en cours » avec
>       deux vues publiées comme le worker) : faces depuis le volet et la vignette, plein écran
>       remis à zéro à la fermeture, vue changée et gardée en direct, 0 erreur JS. Gardes
>       `tests_cap_from_js.PreviewModalTest` (adresse d'élément en V8, chemins vers la modale,
>       navigation — prouvées par mutation).
>     - ✅ **Relecture « rien réinventé ? » (Fabien, 2026-10-06)** — trois réinventions de ma
>       main, retirées : la modale avait SA copie du suiveur de la face Pendant (adresse, cadence,
>       déduplication, fin) à côté de celle du volet → UN suiveur `WamaInspector.followDuring`,
>       employé par les deux ; sa barre de vues maison → `WamaInspector.variantToggle` ; son
>       adresse « pendant » de repli → `WamaInspector.duringUrl` (l'inspecteur est global,
>       `base.html`). La fin se lit à l'ÉTAT de la card (`isRunningCard`, retrouvée par
>       `cardOfPreview` depuis la modale), pas à la disparition des partiels : l'anonymizer les
>       retire entre la détection et le floutage, un suiveur qui s'y fiait aurait coupé le direct
>       au milieu du traitement. Garde V8 du suiveur (rendu des seuls changements, vue gardée, un
>       trou entre deux process n'est pas la fin, fin unique) prouvée par mutation ; smoke
>       navigateur rejoué, 0 erreur JS.
>     - ✅ **L'agrandissement de la zone RÉDUIT aussi : 0,75 – 1,25** (Fabien, 2026-10-06 : « à la
>       base 0,5 à 1,5 »). Deux bornes CONCURRENTES vivaient pour ce réglage : le volet, écrit en
>       gabarit, 0,5–1,5 ; la modale, rendue du schéma, 1,0–2,0 (agrandir seulement). Le relevé sur
>       les dix apps en a trouvé deux autres, alignés le même jour : `progressive_blur` (volet
>       3–31 pas 2, sans le 0 qui désactive ; schéma 0–100) et `bbox_shift` de l'avatarizer (le
>       SCHÉMA seul à −9–9 contre le moteur, le modèle et le volet à −10–10). Le gabarit ne peut
>       pas se passer de bornes (un curseur sans bornes arrondit 1,05 à 1 avant tout script) :
>       garde générique `tests_settings_surfaces.PanelBoundsFollowTheSchemaTest`, toute app.
>       ⏳ Le remède de fond reste le « volet rendu du schéma » (reste du 2026-09-27). `16f4795a`.
>     - ✅ **Comparer dans la modale et son plein écran = la forme du volet** (Fabien,
>       2026-10-06 : « une superposition avec le slider comme dans la preview de l'inspecteur ») :
>       la modale juxtaposait deux médias. UNE fabrique `WamaInspector.compareView` (sortie
>       superposée à la référence, rognée par un curseur, deux vidéos jouées ensemble, détections
>       dessinées sur la référence, le calque suit les changements de taille) construit Comparer
>       pour le volet ET la modale ; en grand dans la modale, la place du curseur réservée en
>       plein écran. Vérifié au navigateur : superposition, curseur 50 % → 80 %, détections, curseur
>       visible, 0 erreur JS. Gardes `tests_preview_faces.CompareLetsBothVideosPlayTest` (prouvée
>       par mutation). ⚠ Un passage sur six du smoke a échoué sur l'apparition de la barre de vues
>       du volet (card témoin « en cours » SANS tâche réelle) ; non reproduit ensuite, cause non
>       établie.
>       ⚠ **Ce passage n'était PAS fini — corrigé le même jour** (Fabien : « l'image de sortie
>       s'étire et s'agrandit au lieu de se superposer »). Les règles média génériques de la
>       modale (`max-width: 100%`, hauteur du plein écran en `!important`) descendaient dans le
>       calque Sortie et le bornaient à la largeur ROGNÉE : le curseur redimensionnait au lieu
>       d'effacer. Le smoke mesurait le CONTENEUR du calque, jamais le média dedans. **Règle :
>       le composant possède sa géométrie** — l'hôte (volet, modale, plein écran) ne règle que
>       la RÉFÉRENCE, ses règles média excluent `.wama-compare` ; le calque garde la boîte de la
>       référence (`contain`, aucune borne d'hôte) et, en vidéo, porte aussi les contrôles qu'il
>       couvre. Mesuré au navigateur, image ET vidéo × volet, modale, plein écran : média du
>       calque = boîte de la référence à 20 % et 80 % du curseur, détections à la taille de la
>       référence, barre des faces dégagée, clic des contrôles atteignant la référence. Garde
>       `test_compare_owns_its_geometry_whatever_the_host`, sélecteur par sélecteur (prouvée par
>       mutation). `8043c9a0`.
>     - ✅ **Une vidéo source illisible dans WAMA depuis toujours (`SEQ08-01.mp4`, 2026-10-06)** —
>       RÉSOLU le jour même par la COPIE DE LECTURE, décision de Fabien (créée à l'import, dossier
>       caché de l'utilisateur) : domicile `MEDIA_STORAGE_TIERING §Ce que media/ a le droit de
>       contenir`, mécanisme `playback_copy`. Le constat d'origine : conteneur **AVI** sous
>       une extension `.mp4`, H.264 profil **High 4:4:4 Predictive** (65 Mb/s, quasi sans perte).
>       Deux obstacles indépendants : aucun navigateur ne lit l'AVI, Chrome ne décode pas ce
>       profil — remuxer sans réencoder ne suffit pas. Les sorties de WAMA, elles, se lisent (H.264
>       High, MP4). La brique `common/utils/video_compat.py` juge la compatibilité au SEUL nom du
>       codec (`h264` réputé lisible) : elle laisse passer ce fichier — et son `ensure_h264`
>       réencode EN PLACE (l'original disparaît). Piste proposée : une COPIE DE LECTURE (H.264
>       High 4:2:0, MP4) servie par l'aperçu seulement, l'original intact pour les traitements ;
>       et un verdict de lisibilité qui lise conteneur + profil + format de pixels.
>     - **Curseur à 50 et rectangles** : la segmentation de visage du catalogue
>       (`face_yolov8m-seg_60.pt`) n'est pas installée, la détection s'est faite en boîtes. Rien
>       ne le disait ; la console le dit après la détection (`_segmentation_note`) et nomme le
>       modèle manquant. Aucune installation faite (décision de Fabien).
>     - **Face « Détection » après le traitement, et Comparer « comme les autres apps »** :
>       brique commune, pas un mécanisme d'app — `PreviewRegistry.register(faces=)` déclare des
>       faces d'aperçu entre Entrée et Sortie (adaptateur, icône, `compare_base`) [⚠ retiré le
>       2026-10-12 : les faces sont DÉRIVÉES des process du pipeline, `§F3b` « faces du
>       pipeline », `REMOVAL_LEDGER R119`] ;
>       l'anonymizer y déclare « Détection » = l'ENTRÉE + le document `detections` dessiné
>       par-dessus dans le navigateur (`overlay`, réglages d'affichage `show_*` de la card),
>       sans réencodage. Une face `compare_base` est le côté de référence de Comparer, qui
>       s'ouvre aux **VIDÉOS** (deux vidéos synchronisées : lecture, pause, position), au volet
>       comme au plein écran. JS commun `WamaPreviewOverlay` (`attach`, `syncVideos`, `frameAt`,
>       `contentRect`). Les deux surfaces posent `data-wama-multiplay`, l'échappatoire DÉJÀ
>       prévue de la lecture exclusive commune (`wama-app-base.js`) — sans elle la vidéo
>       comparée mettait la référence en pause. Badges du curseur Comparer inversés depuis
>       l'origine (le calque Sortie est rogné depuis la gauche), corrigés pour toutes les apps.
>     - **Vérifié** : navigateur sur serveur de dev jetable (vidéo témoin H.264 traitée en réel,
>       retirée) — Entrée | Détection | Comparer | Sortie, surcouche à la taille de la vidéo,
>       positions [2, 2], lecture [3,22, 3,22], 0 erreur JS. Gardes : `tests_detections`
>       (liaison par la place, petit objet rapide, plus proche candidat, aucun plafond caché),
>       `tests_preview_faces` (face après détection, repli sur l'entrée, réglages d'affichage,
>       `data-wama-multiplay` — prouvée par mutation), `tests_cap_from_js.PreviewOverlayTest`
>       (V8). `651f7b8f`.
>     - ~~⏳ Ouvert — réutiliser la cinématique du cam_analyzer~~ → fait, ci-dessus (les
>       primitives sont communes). ⚠ Ma première réponse proposait de les loger dans
>       `wama/common/` « parce que le substrat n'importe pas les mondes » : c'était lire la règle
>       des mondes plus largement qu'elle n'est écrite — elle vise le REGISTRE de fonctions (qui
>       ne connaît pas ses producteurs), et la bibliothèque `wama_data/functions` est déjà la
>       brique commune où le Lab se sert (`WAMA_DATA_FUNCTION_CARDS §7`, et le plan du floutage
>       acté le 19/08 : « fonctions pures dans `wama_data/functions/` »).
> - ✅ **Joué par la chaîne EN SERVICE après relance (03/10 soir, compte de test)** : anonymizer
>   (3,1 s, modèle tiré nommé), transcriber `import` + résumé (18,2 s, aucun moteur ASR), image
>   en « auto » (98,7 s), **vidéo en « auto »** (LTX fp8, 273 s — jamais jouée avant par le
>   nouveau code), avatar `speak` 116 s → `animate` 225 s (`PROJECT_STATUS §PALIER` du jour).

> ✅ **Le DESCRIBER en pipeline — LIVRÉ le 2026-10-13** (décision de Fabien : *« toutes les
> applications doivent fonctionner en pipeline »*, et *« plusieurs modèles peuvent faire ces
> process, il faudrait aussi porter ça »*). Il passait pour une app « à un seul process » alors
> que sa tâche enchaînait transcription, légendes des images-clés, rédaction, résumé et
> cohérence — dans une fonction, sans ligne d'exécution, les deux derniers en échec AVALÉS.
> - **CINQ process selon la NATURE de l'entrée** (`describer/function_specs.py`, glues
>   `workers.PROCESSES`) : `transcribe` (audio, piste son d'une vidéo) → `frames` (images-clés
>   d'une vidéo) → `describe` (toute card) → `summarize`, `coherence` (optionnels, leurs
>   interrupteurs d'avant). Une image ou un document : un seul process.
>   Les sorties intermédiaires sont gardées sur la card (`transcript`, `frame_captions`,
>   migration `describer/0015`, `db_default` partout) : la rédaction les REPREND
>   (`options['transcript']`, `options['frame_captions']`), un process relancé seul aussi.
> - **Le MODÈLE de chaque rôle se choisit** (patron des deux selects de l'avatarizer, route
>   F4b) : transcription (`asr_model`, le domaine du transcriber, sa politique « Whisper d'abord »
>   et le curseur rapide/qualité), vision (`vision_model` : BLIP et les modèles de conversation
>   qui lisent une image), langage (`llm_model`). « auto » garde le comportement d'avant : la
>   cascade vision, les tiers du style (`get_describer_model`) — ces deux selects se TAISENT
>   (`options_auto="silent"`), une prévision du catalogue ne dirait pas cette règle. Un modèle
>   DÉSIGNÉ n'est jamais remplacé en silence (règle du transcriber) ; un modèle distant est
>   refusé en le disant (les aides de `llm_utils` ne portent pas la clé d'un utilisateur).
>   Lecture commune aux quatre backends : `backends/model_choice.py`.
> - **Ce qui n'a pas été réécrit** : les backends gardent leur contrat commun « texte » (la
>   jumelle et `route_for_nature` les appellent seuls — sans les résultats d'amont, ils les font
>   eux-mêmes) ; la brique de transcription commune (`whisper_utils.transcribe_audio`) prend une
>   clé de catalogue et la confie au gestionnaire du transcriber (`get_backend`,
>   `model_for_request`, découpage `_transcribe_maybe_chunked`) — sans clé, Whisper large-v3
>   comme avant. Le lanceur ne vide plus les résultats (`_reset_for_relaunch`), la triade de
>   l'assistant prend la remise à zéro du ▶ de la card ; la duplication vide tous les résultats
>   (une liste, `DUPLICATE_RESET`). Faces de l'aperçu : Transcription, Images-clés, Résumé,
>   Cohérence (`ProcessSpec.result`) ; un optionnel désactivé ne montre rien (règle 4.4).
> - Gardes : `describer/tests_pipeline.py` (34) ; contre-épreuves ROUGES (description qui ne
>   reçoit plus la transcription, modèle de langage qui ne périme rien, modèle de vision muet
>   remplacé par BLIP, lanceur qui efface, brique qui ignore la clé, rapport d'un optionnel
>   désactivé).
> - ⚠ **Grille : 100 % → 97 %**, et c'est une mesure, pas une régression : en gagnant des
>   selects de modèle, le describer entre dans `input_match_ui` et `model_caps_ui`. Le grisage par
>   entrées (`WamaInputMatch`) n'est PAS câblé à dessein sur les selects vision et langage : le
>   catalogue déclare `prompt` comme entrée requise des modèles de conversation, il les griserait
>   tous ; sur la transcription, il ne griserait rien (tous exigent l'audio que la card fournit).
>   Question posée à Fabien plutôt que de verdir le critère.
>   ✅ **Tranché le 2026-10-13** (Fabien : « méticuleusement, aligné avec le fonctionnement de
>   WAMA ») : l'appariement juge le fichier par sa NATURE et le modèle par ses `modalities`
>   (`WamaInputMatch.modalitySlot`), sans les entrées que le pipeline compose
>   (`select_match_meta(inputs=False)`) ; `model_caps_ui` est NON APPLICABLE, dérivé — aucune
>   capacité des modèles de ses selects ne nomme un réglage du describer. Détail et gardes :
>   `INPUT_MODEL_MATCHING §6.12` et `§7` (2026-10-13). Grille : describer **100 %**.
> - ✅ **Le compte-rendu de réunion est un TYPE DE RÉSUMÉ** (même jour, « il faut tout
>   aligner ») — comme au transcriber, et non plus un style de description que chaque backend
>   rédigeait à la place de la description. Réglage `summary_type` (structuré / réunion, visible
>   quand le résumé est demandé, il ne périme que `summarize`) ; le compte-rendu lit la parole
>   ENTIÈRE (audio, vidéo — la description, elle, la condense) ou le texte du document
>   (`workers._meeting_source`), avec le modèle lourd sous « auto ». Les quatre branches
>   « meeting » des backends sont retirées ; une vidéo en compte-rendu légende désormais ses
>   images-clés (sa description est une description). Migration `describer/0016` : les cards
>   posées en style « meeting » deviennent type « réunion », résumé activé, style « détaillé »,
>   et leur compte-rendu déjà rédigé passe dans `summary` (1 card sur 19 en base). Un style
>   mémorisé « meeting » retombe sur « détaillé » à la création. Gardes : `MeetingReportTest`.
> - ⏳ **Restes** : le découpage des backends (vidéo : images-clés et piste son sont des process, la
>   combinaison reste au backend) ; le nom d'une card dans sa notification est le libellé du
>   DERNIER process (« cohérence 90/100 »), transcriber compris.

> ✅ **Le READER en pipeline — LIVRÉ le 2026-10-13** (même décision). Sa tâche lisait le document
> PUIS le mettait en forme par un LLM dont l'échec était AVALÉ (le texte brut rendu sous une card
> « terminée », sans un mot) ; son analyse LLM vivait dans une tâche à part que rien dans
> l'interface n'appelait (l'analyse n'apparaissait qu'aux exports PDF/DOCX).
> - **TROIS process** (`reader/function_specs.py`, glues `tasks.PROCESSES`) : `read` (texte natif
>   d'un PDF numérique, sinon le moteur OCR — la porte commune, inchangée) → `format` (Markdown,
>   OPTIONNEL et COCHÉ par défaut : il avait toujours lieu ; le texte natif d'un PDF reste tel
>   quel, comme avant ; il lit le texte LU, `raw_result`, jamais une mise en forme d'avant) →
>   `analyze` (résumé, points clés, actions — OPTIONNEL). Interrupteurs `format_markdown` /
>   `generate_analysis` et modèle de langage `llm_model` (migration `reader/0013`, `db_default`
>   partout, appliquée en base avant `models.py`) ; « auto » = le comportement d'avant (gabarit de
>   mise en forme ; défaut de l'instance pour l'analyse), le select se TAIT (`options_auto="silent"`).
> - Ce qui en sort : une mise en forme en échec se voit sur SA ligne, le texte lu reste ; changer
>   de modèle de langage ne relit pas le document (olmOCR : ~10 min de chargement) ; la route
>   `analyze/` est le ▶ du process `analyze` (interrupteur activé) ; `analyze_document_task` est
>   gardée pour un message en vol (jumeau par chaîne) ; un optionnel décoché ne se sert ni ne
>   s'exporte plus (règle 4.4, `document_export`).
> - **Une brique au passage** : la lecture d'un modèle de langage DÉSIGNÉ par un select de card
>   (`llm_utils.designated_local_model`, `card_llm`, `ollama_catalog_key`) sort du describer
>   (`backends/model_choice.py`, qui y délègue) — deux apps, une lecture.
> - **Défaut trouvé au geste** : le ⚙ de la card du reader ouvrait sa modale DEUX FOIS (un câblage
>   d'`init()` resté à côté de la délégation commune de `queue-actions.js`) — deux modales de même
>   id, et le ⚙ d'un process ouvert ensuite remplissait le select catalogue de l'ANCIENNE. Retiré.
>   La modale de LOT lit ses valeurs par le lecteur commun (`gearValues`, `WamaParams.read`) au lieu
>   de trois champs écrits à la main (le format de sortie y était ignoré).
> - Gardes : `reader/tests_pipeline.py` ; contre-épreuves ROUGES (mise en forme avalée, lanceur qui
>   efface, modèle de langage qui ne périme plus la mise en forme). Grille : reader **100 %**.

> ✅ **Le CONVERTER en pipeline — LIVRÉ le 2026-10-13** (même décision ; relevé par Fabien : « les
> cards du converter n'affichent pas le pipeline »). Sa tâche convertissait PUIS appliquait le
> post-traitement IA (agrandissement, débruitage, amélioration audio — des modèles GPU) sur le
> fichier converti, réécrit en place, dans la même étape.
> - **DEUX process** (`converter/function_specs.py`) : `convert` (toute card) → `enhance`, qui n'a
>   lieu que si un post-traitement est DEMANDÉ et que le compte y a droit (pas un visiteur :
>   décision du 2026-08-30). `enhance` reste REQUIS : demandé, son échec fait échouer la card —
>   mais la conversion reste.
> - **La conversion BRUTE est gardée** quand un post-traitement suit (`converted_file`, migration
>   `converter/0013`, nullable — **option 1 de Fabien**, 13/10, contre « reconvertir à chaque
>   fois ») : `enhance` repart d'une COPIE d'elle, il se rejoue donc seul (×2 → ×4) sans reconvertir
>   et sans retraiter un fichier déjà traité. Sans post-traitement, la sortie EST la conversion
>   (rien de plus sur disque). Libérée avec la card (FileField : `release_card_files`).
> - **Retirer le post-traitement** se lit sur la conversion : elle surveille la DEMANDE
>   (`ConversionJob.ai_postprocess_requested`, champ hors schéma de son `watched`) — la retirer la
>   périme, la sortie redevient la conversion simple ; passer de ×2 à ×4 ne la touche pas. Les
>   réglages déclarent leur péremption en une règle (`params.py`) : encodage → `convert`,
>   post-traitement (dérivé de `CROSS_APP_OPTIONS`) → `enhance`, curseur → les deux.
> - Le lanceur n'efface plus la sortie au clic (`views.start`) : la glu qui réécrit une sortie
>   remplace l'ancienne (`safe_delete_file`). ▶ par process (`<pk>/start/<process>/`), bande des
>   process, état montré ; ETA par process (`convert` garde sa clé par type de conversion).
>   Une conversion simple n'a qu'un process : pas de bande (règle commune, « rien sous deux »).
> - ⚠ **Conséquence pour la génération** : le converter était le DERNIER sujet réel de la
>   composition B1 (`tasks_gen` ne compose le corps que d'une app à UN process qui route ses
>   backends ; une app à pipeline reçoit des trous `NotImplementedError`). Depuis ce jour, **aucune
>   des dix apps n'a son corps de tâche composé** : la marche suivante est la composition des
>   GLUES par process (une glu = un appel de backend sur ROUTES). B1 et l'accord de la colonne de
>   nature restent tenus sur leur forme « à un process » (`tests_codegen_lot._as_single_process`).
>   ⚠ **Mesuré le 2026-10-19 : cette marche ne se COMPOSE pas sans inventer.** Les deux apps à
>   pipeline qui déclarent des `ROUTES` ont bien un process racine routé par nature, mais sa glu
>   n'est pas QU'un appel de backend : le converter choisit où va la conversion selon l'aval
>   (`converted_file` brute si un post-traitement suit, `output_file` sinon — option 1 de Fabien,
>   `converter/tasks.py:113-128`), l'enhancer tire le modèle « auto » avant l'appel
>   (`enhancer/tasks.py:169`). Un corps composé ferait autre chose que la glu, sans le dire : ces
>   process gardent leur TROU marqué (marche B, `app_sandbox glue`). Ce qui se génère ce jour-là,
>   ce sont les fonctions que d'autres déclarations nomment par chaîne (§S, ligne du 19/10 — le titre
>   `🔒 S` du bloc cité du §10.3 ; la note du 2026-10-31 qui le disait absent est retirée le 2026-11-02, elle était fausse).
> - Gardes : `converter/tests_pipeline.py` ; contre-épreuves ROUGES (post-traitement qui repart de
>   la sortie, conversion qui ne surveille plus la demande, lanceur qui efface). Grille :
>   converter **100 %** (86/86).

#### 5. Couche 3 — l'UI : la card affiche son pipeline, le studio affiche le même objet en graphe

**5.1 Anatomie de la card** (même ordre que `CARD_DESIGN §11.8` : Entrée / Réglages / Sortie) :
**Entrées** (modalités de la card d'entrée) · **Process** — une ligne par process : état, ▶ (le
lancer seul), ⚙ (réglages générés de son schéma), case à cocher s'il est `optional`, résumé de sa
sortie ; pour une card qui compose son pipeline (Data Analyzer), le bouton « ajouter un process »
ouvrant la palette (corrigé le 2026-10-21 : ~~une place `open`~~, cf. 3.2) ·
**Sorties** (onglets de résultat, téléchargement, exports). En tête : ▶ tout / compléter manquant +
périmé, et la rangée d'actions commune (décision 6 du `PROJECT_STATUS §PALIER 2026-09-15`), dont le
bouton de cycle lit l'état AGRÉGÉ par un adaptateur unique, jamais `item.status` en dur.
**5.2 Générée**, jamais écrite par app : de la définition du pipeline + des schémas de réglages.
Objectif : les gabarits d'app ne portent que l'emballage.

> 🔄 **P5, 1ʳᵉ pièce LIVRÉE le 2026-10-03 — la card AFFICHE ses process, et UN état** (pilote :
> le composer).
> - **La bande des process**, commune : `common/_card_processes.html`, GÉNÉRÉE des lignes
>   d'exécution par `AppPipeline.card_rows(item, model_key)` — une ligne par process (point
>   d'état commun, libellé court `ProcessSpec.label`, durée ou « périmé » / « échec », modèle et
>   sortie en infobulle). Elle n'apparaît qu'à partir de DEUX process : une card à un seul
>   process (le cas normal, et le composer sur un modèle qui ne planifie pas) n'en a pas. Rendue
>   pleine largeur sous les cinq sections de la grille v3 (comme la barre) : les pistes restent
>   alignées entre cards. Pendant le traitement, `WamaApp.updateProcessRows(card, rows)`
>   (commun, `wama-app-base.js`) met les points à jour depuis les `processes` que la vue de
>   progression renvoie — le re-rendu complet n'arrive qu'à la fin.
> - **L'adaptateur unique de l'état montré** : `AppPipeline.shown_state(item)`. L'élément reste
>   la vérité de ce qui est EN VOL (`RUNNING` / `AWAITING_RESOURCES`, posés par le lanceur avant
>   toute ligne) ; hors de ces deux états, dès qu'un process a tourné, c'est l'état DÉDUIT des
>   lignes (règle 4.4) — un rendu périmé se voit donc sur la card (`data-status="STALE"`, point
>   violet, « Périmé », bouton de cycle « Recalculer ce qui est périmé ») alors que l'élément
>   garde ses cinq états en base : la frontière de P2 tient, c'est l'affichage qui lit plus loin.
>   Le gabarit du composer lit `elem.shown_state` et `elem.shown_state_label` (repli
>   `elem.status`), posés par `_decorate_generation` / `_pipeline_view` ; la garde
>   `tests_status_ui` accepte les deux formes de `data-status`.
> - **Nom de la partition** (remarque de la session partitions/MIDI) : une sortie d'une AUTRE
>   nature que celle de l'app se nomme par sa nature — `compose_output_name(nature='score')` →
>   `score<id>_<modèle>.abc`, plus `audio<id>_…` (brique commune, pas une exception du composer).
> - ✅ **▶ par process (2026-10-03, 2ᵉ et 4ᵉ pièces)** : `steps_to_run(only=)` (ce process + ses
>   amonts périmés, jamais son aval), `run_item_task(only=)`, `ProcessSpec.outputs` +
>   `reset_outputs` (seules les sorties du process relancé sont remplacées), un ▶ par ligne de la
>   bande commune (`card_id`) ; composer : `compose_task(process=)`, vue `start_process`, route
>   `start/<pk>/<process>/` (inconnu / sans objet → 400 qui le dit ; « auto » → la tâche
>   tranche). « ▶ tout / compléter manquant + périmé » EST le ▶ de la card depuis P3
>   (`steps_to_run` sans `only`) — pas de pièce à part.
>   ✅ **L'assistant a le même ▶ d'étape (2026-10-14, décision de Fabien)** : `start_<app>(id,
>   process=…)`. Le geste est UNE fonction, `process_views.start_one_process`, derrière le bouton
>   (`make_process_start_view`) et derrière l'outil (`tool_api._triad_fns`) ; une étape inconnue
>   est refusée en nommant celles du pipeline — c'est ce qui les apprend à l'assistant. La remise
>   à zéro propre à l'étape se déclare à `TRIAD_SPECS` (`reset_for_process`, le nom du paramètre
>   de la vue ; le composer seul). ⏳ Les actions PROGRAMMÉES passent par le même outil mais ne
>   retiennent pas d'étape : non ouvert, faute de besoin (on y programme des traitements
>   complets) — l'ajout se limiterait à retenir l'étape et à l'offrir au menu « Programmer… ».
>   ✅ **Le même ▶ d'étape sur tout un LOT (2026-11-18, décision de Fabien : « le plus simple
>   pour permettre de relancer un sous-process sur toutes les cards filles »)** — il n'avait
>   jamais existé (recherché dans `git log -S` : la ⚙ du lot ligne par ligne, 05/11, et le clic
>   droit sur une sélection, 16/11, sont deux gestes voisins ; le ▶ du lot ne refait que le
>   périmé). La card mère porte la bande « Étapes du lot » (`common/_batch_processes.html`,
>   incluse par `_batch_card.html`), lue sur les lignes que les filles portent déjà
>   (`wama_actions.batch_process_rows` : étapes qui ont lieu sur au moins une fille, dans l'ordre
>   du pipeline, « à jour sur n / m ») ; son ▶ poste la route commune
>   `common:api_process_on_batch` → `process_views.start_on_batch`, qui joue `start_one_process`
>   fille par fille avec le lancement DÉCLARÉ de l'app (comme `start_on_selection`) — une fille
>   où l'étape n'a pas lieu, déjà en cours ou d'un autre compte est passée et dite. Le clic
>   (`queue-actions.js`, `.batch-proc-run`) reprend la suite que l'app déclare au ▶ du lot.
>   Outil `start_process_on_batch`. Garde : `tests_process_views.BatchStepRunTest`.
> - ✅ **⚙ par process (2026-10-03, 5ᵉ pièce)** : chaque ligne de la bande porte le MÊME
>   `.settings-btn[data-id]` que la card, avec `data-only` = les réglages que le process
>   SURVEILLE (`ProcessSpec.watched`, remonté par `card_rows`) ; `queue-actions.js` le passe à
>   `WamaParams.scopeNextModal`, et la modale commune (`settingsModal`) rend le schéma RÉDUIT à
>   ces noms (+ les porteurs `hidden`), groupes vides retirés, titre suffixé du process — l'app
>   garde son unique ouvreur, zéro ligne par app. Portée consommée par la modale suivante
>   seulement, périmée seule après 3 s (garde V8 `tests_cap_from_js.ScopedSettingsModalTest`).
> - ✅ **SECTIONS PAR PROCESS dans la modale et le volet (2026-10-26, demande de Fabien : « des
>   sections automatiques en accordéon par sous-process »)** : sans groupes déclarés
>   (`ParamGroup`), `WamaParams.render` range chaque réglage dans la section du SEUL process
>   qu'il périme (`Param.stales`, la part du schéma de `watched_of` : la même lecture que le ⚙
>   d'une ligne) ; un réglage qui en périme plusieurs reste en tête, sauf s'ils sont tous
>   optionnels (le modèle des deux partitions complètes du composer va avec la première).
>   Sections repliables, ouvertes ; rien à structurer (une seule case) → rendu à plat comme
>   avant. Les process de l'app viennent de la page de base (`window.WAMA_APP_PROCESSES`, posé
>   par `accounts.context_processors` depuis `process_pipeline.app_pipeline`, qui charge les
>   déclarations d'un processus web neuf — revérification du même jour : la première version
>   lisait `APP_PIPELINES` sans elles, le défaut du 2026-10-03). Gardes :
>   `tests_cap_from_js.ProcessSectionsTest` (V8) et `ProcessesOfThePageTest`.
> - ✅ **UNE SECTION PAR ÉTAPE, DANS L'ORDRE CHRONOLOGIQUE, SON INTERRUPTEUR EN TÊTE — pour TOUTES
>   les apps (2026-11-07, décisions de Fabien sur la cartographie des dix apps)**. Mesuré avant :
>   l'avatarizer seul suivait l'ordre chronologique ; les interrupteurs sans `stales` (transcriber,
>   describer, reader) tombaient en tête, ceux qui en ont (composer) dans leur section ; les
>   réglages de sortie (aucun `stales`) passaient EN TÊTE (composer, synthesizer, enhancer) ;
>   l'imager, l'anonymizer et le converter rangeaient par thème (ParamGroup), hors process ; un
>   seul « Avancé » global. Désormais, dans `WamaParams.render` (code commun, rien par app) :
>   un réglage rejoint le process qui le SURVEILLE (`WAMA_APP_PROCESSES[].watched` = `watched_of`,
>   la donnée du serveur — la sortie surveille ses réglages communs) ; l'interrupteur d'un process
>   (`toggle`) devient l'EN-TÊTE de la section de son étape (`_processSectionHtml`), qui existe même
>   sans autre réglage ; sections REPLIÉES par défaut — leurs en-têtes forment la rangée des
>   interrupteurs —, une étape qu'on active s'ouvre (`_bindProcessSwitches`), coupée elle est
>   estompée ; un réglage avancé va dans un « Avancé » replié de SON étape ; les groupes déclarés
>   (ParamGroup) vivent DANS la section de chaque étape (un sous-groupe homonyme de sa section perd
>   son titre, pas sa condition). Décision 2 (« grisée ») : un réglage ou une section que le modèle
>   choisi ne sert pas (`needs`) se GRISE avec sa raison au lieu de se cacher (`_bindProcessNeeds`
>   — elle cachait depuis le 2026-11-05), la règle d'`INPUT_MODEL_MATCHING §2`. Gardes V8 :
>   `tests_cap_from_js.ProcessSectionsTest.test_one_folded_section_per_step_…`,
>   `…test_declared_groups_live_inside_the_section_of_each_step`,
>   `SettingsFollowWhatTheModelServesTest` (grisé, jamais caché ; étape imposée).
> - ✅ **LA BANDE MONTRE TOUTES LES ÉTAPES, TOUJOURS (2026-11-07, Fabien : « toujours afficher toutes
>   les étapes […] indiquer les sous-process actifs de ceux qui ne le sont pas »)** :
>   `card_rows` rend chaque process avec un `state` — `active` (il a lieu, ou peut avoir lieu sous
>   un modèle à tirer), `off` (coupé par sa case) ou `na` (« sans objet », pointillé, sans ▶) — et
>   sa `reason` (`AppPipeline.REASONS` : rien d'installé, entrée coupée en amont, modèle, tirage à
>   venir, élément). Avant, une étape sans objet disparaissait — et sous « auto », toute étape à
>   `applies` : la partition complète activée n'apparaissait pas (vécu sur la card #1355). Gardes :
>   `tests_process_pipeline.WhatTheCardShowsTest` (raisons, branches, auto).
>   ✅ **PRÉCISÉ LE 2026-11-08 (Fabien : « une étape inutile n'a pas lieu d'apparaître et il faut
>   gérer ça dynamiquement en fonction des entrées/modèles »)** : une étape `na` par l'ÉLÉMENT ou
>   par le MODÈLE DÉSIGNÉ (`AppPipeline.HIDDEN_CAUSES`, le filtrage entrée/modèle), sans ligne,
>   sort du flux — `card_rows[…]['hidden']`, colonnes calculées sur les seules étapes montrées — et
>   se replie en fin de bande, « + n sans objet » (`<details>`, la ligne commune
>   `_card_process_step.html`). Restent montrées : coupée par sa case, dépendante du tirage, sans
>   modèle installé, privée par une case coupée en amont, ou qui a déjà produit. Pour que le repli
>   ne trompe jamais sous « auto », `step_state` juge l'élément AVANT le tirage — d'où la règle :
>   **`applies` juge l'élément, une capacité du modèle est un `needs`** (mesuré : trois `applies`
>   lisent le modèle, tous répondent oui sous « auto » ; le `plan` du composer exigeait un modèle
>   connu, retiré). Garde : `WhatTheCardShowsTest.test_a_useless_step_leaves_the_flow_…`.
>   Même jour : la ⚙ d'une étape range sous elle (`processSections(…, focus)`), sa case porte le
>   libellé de l'étape, et elle montre aussi ce que l'étape ÉCRIT (`ProcessSpec.writes`,
>   `AppPipeline.step_settings`, lu aussi par le nœud du Studio) — `PROJECT_STATUS §PALIER
>   2026-11-08 (après-midi)`.
> - ✅ **Trois notions du moteur pour une étape FACULTATIVE (même jour, « rendu facultatif »,
>   « partition réduite autonome »)** :
>   1. un process REQUIS peut porter un interrupteur (`toggle`) : requis activé (son échec fait
>      échouer la card), ignoré coupé — `optional`, un rendu raté aurait laissé la card « à
>      compléter » (`process_runs.aggregate`) ;
>   2. `ProcessSpec.required_by` : un optionnel IMPOSÉ par le modèle de la card (la grammaire de
>      `needs`) — son degré effectif est alors requis (`degree_of`, lu par l'agrégation et par le
>      squelette) ; l'écran coche et verrouille sa case en le disant, `read()` poste la valeur de
>      l'utilisateur ;
>   3. `AppPipeline.starved` : une étape dont une entrée REQUISE n'est rendue que par des amonts
>      COUPÉS par l'utilisateur n'a pas lieu — sauf quand l'amont transforme une entrée de la card
>      (il prend un port du même nom : la lecture des pages scannées, la préparation audio), dont
>      l'aval lit alors l'original. Mesuré sur les dix apps : seul le rendu du composer prive son
>      aval (sortie, partition et paroles de sortie) ; sans la précision, couper l'OCR de
>      l'anonymizer aurait retiré la détection du texte. Garde sur les pipelines RÉELS :
>      `…test_a_cut_switch_starves_only_what_reads_a_link_from_it_in_every_real_app`.
>   4. ✅ **2026-11-18 (Fabien, sur le nivellement du transcriber : « il a un toggle, mais il est
>      dans l'accordéon au lieu d'être en en-tête […] on aligne »)** — `ProcessSpec.required_by_steps` :
>      le jumeau de `required_by`, jugé sur l'ÉLÉMENT (l'interrupteur d'une autre étape) au lieu du
>      modèle. L'étape est imposée quand une étape qui la LIT, à interrupteur, est activée
>      (`AppPipeline.imposing_step`, lu par `switched_on`) ; l'écran coche et verrouille sa case en
>      nommant l'étape (`card_rows[…]['imposed_by']`, `wama-params.js` `IMPOSED_BY_STEP_NOTE`, mêmes
>      phrases — garde V8) ; `read()` poste la valeur de l'utilisateur. Le pendant de `starved` dans
>      l'autre sens : couper un amont PRIVE son aval, activer un aval qui ne peut s'en passer
>      MAINTIENT l'amont. Exporté au manifeste, relu par `pipeline_decl`, rendu par
>      `function_specs_gen`. **Cause** : la règle « le débruitage nivelle d'abord » (banc du
>      2026-10-01) vivait dans l'`applies` du nivellement — qui jugeait alors un CHOIX de
>      l'utilisateur, contre « `applies` juge l'élément » —, son interrupteur `level_speech`
>      n'était pas déclaré (`toggle`) et portait `stales=("level",)` : la page le rangeait dans le
>      corps de la section, et la bande disait l'étape coupée « sans objet » (repliée) au lieu de
>      « coupée ». Comportement inchangé (64 cards débruitées sans nivellement coché le jour même
>      continuent de niveler). Gardes : `WhatTheCardShowsTest.test_a_step_another_step_imposes_…`,
>      `tests_cap_from_js` (verrou et rendu), `tests_codegen_agreement` (rendu du générateur).
>   5. ✅ **2026-11-18 (Fabien : « le cover peut se faire à partir de l'audio d'entrée ou de la
>      refusion » ; « si on utilise l'audio d'entrée ou un stem en particulier la refusion n'est pas
>      imposée […] la refusion n'est à proposer que sur la card qui permet la refusion »)** — quatre
>      précisions des mécanismes ci-dessus, aucun neuf : (a) `ProcessSpec.switched_types` — les types
>      que l'interrupteur de lecture (`upstream_switch`) aiguille ; vide = tous ceux que le process
>      consomme (le transcriber, inchangé) ; le rendu du composer n'aiguille que son AUDIO, sa
>      partition et ses paroles restent lues ; (b) une étape n'en IMPOSE une autre que si elle la
>      LIT (`imposing_step` → `read_closure`) : le cover sur l'audio d'entrée n'impose pas la
>      refusion ; (c) une étape imposée et lue, privée de son entrée, prive celle qui l'impose
>      (`starved`) — jamais l'entrée de la card en silence ; (d) un interrupteur de lecture dont les
>      amonts aiguillés sont TOUS exclus par l'élément est sans objet (`inapplicable_settings`) :
>      « Le cover reprend la refusion » quitte la ⚙, le volet et les écritures de lot d'une card
>      piste. Et une sortie MULTIPLE (`PortSpec.cardinality='many'` : les pistes séparées) n'est jamais
>      lue comme UN fichier par un aval (`AppPipeline.renders_many`, `upstream_output`) — sans cela la
>      refusion absente aurait passé au rendu l'index JSON des pistes. Composer : `cover_from_remix`
>      (réglage de la section « Rendu »), `remix.required_by_steps=('extract_score', 'render')`,
>      glu `tasks.cover_audio`. Exporté au manifeste, relu par `pipeline_decl`, rendu par
>      `function_specs_gen`. Gardes : `tests_process_pipeline` (`…imposes_only_what_it_reads_and_starves_with_it`,
>      `…switch_toward_steps_the_card_excludes_leaves_it_too`, `…renders_many_is_never_read_as_one_file`,
>      `…switched_types_need_a_read_switch`), `composer.tests_parts…test_the_cover_takes_the_input_audio_or_the_remix`.
> - ✅ **5.2 Gabarit GÉNÉRÉ (même jour)** : la card émise par `templates_gen` inclut la bande
>   (`_card_processes.html`, vide sous deux process) et lit `elem.shown_state|default:
>   elem.status` ; `views_gen._decorer` appelle `process_pipeline.decorate(item)` — le point
>   d'attache commun (`card_view` / `decorate` : rien sans pipeline déclaré), que le composer
>   consomme aussi (`_pipeline_view` n'est plus qu'un appel). Une app générée qui déclare un
>   pipeline a donc sa bande, son état montré et ses ⚙/▶ par process sans rien écrire.
> - ~~⏳~~ **Reste de 5.1** : case des process `optional` (aucune app n'en déclare encore —
>   transcriber à P6) — ✅ livrée le 2026-10-03 (`ProcessSpec.toggle`, P4 ; ex.
>   `transcriber/function_specs.py:216`, `toggle='preprocess_audio'` ; relevé le 2026-10-31) ;
>   studio (5.4) — lot (5.3) : ✅ ci-dessous.
> - ✅ **Les BRANCHES dans la bande (2026-10-26, demande de Fabien : « la dérivation comme c'est
>   natif dans le studio »)** : la bande se dispose comme le canvas du studio, une colonne par
>   profondeur du graphe — la MÊME fonction, `manifests/builtin/pipeline.node_depths` (ex-
>   `_depths`, devenue publique pour ce second lecteur). `AppPipeline.card_rows` rend chaque
>   ligne avec `column` (rang sans trou parmi les colonnes montrées), `after` (amonts montrés
>   les plus proches, à travers un process qui n'a pas lieu) et `branch_end` (ne nourrit rien
>   alors qu'une colonne suit : une sortie de côté, icône de branche) ; ordre par colonne puis
>   par graphe, donc toujours topologique. Aucune déclaration de plus : le graphe est celui des
>   `depends_on` que l'élément LIT (`read_upstreams`). Composer : « Partition extraite »,
>   « Partition complète » et « Partition » empilées → « Rendu » → « Sortie » et « Partition du
>   rendu » empilées. Une chaîne sans branche garde une seule ligne. Gardes :
>   `tests_process_pipeline.WhatTheCardShowsTest` (colonnes, chaîne, process absent).
>   ✅ **Même jour, deux retouches demandées par Fabien** : ① les LIBELLÉS — « Partition
>   extraite » et « Partition complète » étaient deux partitions extraites ; ce sont désormais
>   « Partition réduite » / « Partition complète » (comme la bascule de la vue partition) et
>   « Partition de sortie » pour celle du morceau produit (process, case du schéma, titre de la
>   seconde vue, noms au catalogue ; le `help_text` du modèle reste, il demanderait une
>   migration) ; ② la « Partition de sortie » n'était que dans les réglages : parmi les apps
>   réelles, le composer est la seule dont `model_of` rend `None` sous « auto » (les autres
>   rendent `'auto'` pour que leurs process se montrent avant le premier lancement), parce que
>   ses `applies` dépendent du modèle tiré — et le générateur écrit la même forme pour TOUTES les
>   jumelles (`function_specs_gen`, `_requested_model`) ; *revérification du même jour : la
>   première version de ce paragraphe disait « la SEULE app », ce que le générateur dément*.
>   ⏳ **Reste relevé à la même revérification** : les messages « Pas encore de partition… :
>   cocher « … (instruments) » » des deux vues partition (`composer/surfaces.py`, options
>   `empty`) RECOPIENT le libellé de la case du schéma — ce renommage a dû toucher trois endroits
>   pour un nom. À dériver du process qui écrit le champ et de son interrupteur
>   (`ProcessSpec.toggle` → libellé du `Param`), comme `Surface._producer_label` le fait déjà
>   pour « Rien à éditer : lancer d'abord … » ; c'est une option de brique, d'où le report. `card_rows` montre désormais, le modèle inconnu, les process qui n'ont pas de
>   `applies` — ils ont lieu quel que soit le tirage : rien n'est deviné, et la case d'un
>   optionnel est sur la card. Elle reste À CÔTÉ de la Sortie, pas après : elle lit le rendu
>   original, un changement de format ne rejoue pas MuScriptor. Garde :
>   `test_under_auto_a_process_that_needs_no_model_shows_with_its_checkbox`.
>   ✅ **Revérification au navigateur, même jour : la ligne était là, SANS sa case.** La case
>   (et le « Relancer avec » d'une mesure) n'est dessinée qu'avec `settings_url` ; les cards du
>   transcriber, du describer et du reader le passaient, celle du composer NON, ni la card
>   générée (`templates_gen`, `process_strip` : la route `update` résolue). Gardes :
>   `EveryAppPipelineTest.test_a_card_with_a_switch_or_a_check_passes_its_settings_route_to_the_strip`
>   (toute app réelle dont le pipeline déclare un `toggle` ou des `checks`, chaque gabarit qui
>   inclut la bande), `EmissionsDuGabaritTest.test_the_process_strip_gets_the_settings_route_for_its_checkboxes`
>   et `composer.tests_pipeline…test_under_auto_the_output_score_has_its_checkbox_on_the_card`.
>   ⏳ Les jumelles du bac à sable (`composer_01`, `describer_01`, `reader_01`,
>   `transcriber_01`) gagneront la case à leur prochaine régénération.
**5.3 Lot** : le pipeline se règle sur la mère ; une fille peut le surcharger ; **promouvoir ↑ /
réaligner ↓** (`MODES_QUEUE_UX §5ter`) — la charge utile promue EST le pipeline (les réglages Médias
en sont un cas), avec le garde-fou Data « entrées requises ⊆ ∩ des catalogues des filles », refus
qui DIT quelle fille manque de quoi (`WAMA_DATA_WORLD.md:2913-2916`).

> ✅ **5.3 CONSTRUIT le 2026-10-03 (P5, 3ᵉ pièce — cas Médias ; le cas Data attend son
> `promote_payload`).** La décision du 25/08 attendait une MÉMOIRE : aucun modèle de lot ne porte
> de réglages, la ⚙ de la mère POSAIT et oubliait, donc « ↓ réaligner » n'avait rien à reposer.
> - **Mémoire** : `BatchSettings` (`common/models.py`, UNE ligne par lot, adressée comme
>   `ProcessRun` : app + type + id de lot ; migration `common.0025`, additive) + service
>   `common/services/batch_settings.py` (`remember` / `stored` / `forget` / `references_for` /
>   `settings_of`). Une table commune, pas une colonne sur dix modèles de lot.
> - **Trois gestes, UN chemin d'écriture** (`batch_views._apply_to_elements`, extrait de
>   `batch_update`) : la ⚙ de lot RETIENT désormais ce qu'elle pose ; `batch_promote` (POST
>   `source=<fille>`) fait des réglages d'une fille la référence et les pose sur ses sœurs ;
>   `batch_realign` repose la référence sur toutes les filles (400 qui DIT quoi faire si le lot
>   n'en a pas). Deux temps, un refus n'écrit rien, une card EN COURS n'est pas touchée, la
>   référence suit la duplication du lot et part avec sa suppression.
> - **Charge utile DÉCLARÉE** : `make_batch_views(promote_payload=)` ; défaut = les réglages du
>   SCHÉMA de l'app lus par la règle de la révision (`revisions.settings_snapshot`), bornés aux
>   réglages déclarés au contexte `batch` — ce que la ⚙ de lot poserait, rien de plus : ce qui
>   appartient à la card seule ne se promeut pas (mesuré au smoke navigateur du 03/10 : le
>   `prompt` du composer, contexte `item`, écrasait celui des sœurs ; corrigé le jour même,
>   garde `test_what_belongs_to_the_card_alone_is_not_promoted`). Jamais une liste de champs
>   écrite dans la fabrique. Le monde Data y
>   déclarera son protocole et son garde-fou : même geste, deux charges (`§5ter`).
> - **Surfaces** : bouton **↓** sur la card mère (`_batch_card.html`, après ⚙ ; désactivé ET
>   titré « réglez le lot (⚙) ou promouvez une de ses cards » tant que `batch_info.reference`
>   est vide — posé par `build_batches_list`, une requête par page) ; entrée **« Promouvoir ses
>   réglages au lot »** dans le menu « … » d'une fille (`wama-card-menu.js`, lit
>   `data-batch-promote-url` sur l'en-tête du lot — une app non câblée ne se voit rien proposer).
>   Les deux URL se DÉRIVENT du nom d'app et du domaine, comme ▶ ⧉ 🗑.
> - **Adoption** : routes `batch_promote` / `batch_realign` dans 9 apps + `ROUTE_TABLE` du
>   générateur et ses corps conventionnels (`views_gen`) ; le composer suit avec son câblage
>   pipeline (ses fichiers étaient réservés par la session partitions/MIDI au moment de la pièce).
>   `batch_views_common` reconnaît les deux nouvelles graphies locales.
> - **Gardes** : `tests_batch_views.PromotionBetweenChildAndMotherTest` (8 : écriture sur les
>   sœurs + mémoire + lecture de page, charge utile par défaut du schéma, card hors lot refusée,
>   réalignement sans référence refusé en le disant, ⚙ = référence puis écart effacé, EN COURS
>   épargnée, refus → aucune référence, duplication / suppression) et
>   `BatchCardReferenceRenderTest` (2 : ↓ désactivé et parlant sans référence, vivant avec).
> - ⏳ **Restes déclarés** : la file AUDIO de l'enhancer (ses réglages voyagent avec son ▶, elle
>   n'a pas de ⚙ de lot — ni promotion ni réalignement, à décider) ; la charge utile Data ;
>   l'« override détache la fille » du §5ter n'est pas MARQUÉ sur la card (une fille réglée à part
>   ne se distingue pas visuellement — c'est le volet des indicateurs de card, pas de la mémoire).
**5.4 Studio.** Le canvas édite le même objet. Trois corrections relevées le 15/09 :
- le **catalogue** de gauche s'intitule « Apps » (`studio/templates/studio/index.html:47`) → le
  renommer **« Catalogue »** (pas « Library » : ce mot désigne déjà les paquets pip, modèle `Library`
  `common/models.py:1159` et route `library`), en **sections repliables** (Entrées · Sorties ·
  Pipelines — mes pipelines et ceux des apps · Apps · Fonctions par catégorie · Modules Data) ;
- les **pipelines sauvegardés** n'y apparaissent pas : la palette ne lit que les apps et les fonctions
  (`studio/views.py:18-70`), les pipelines passent par une autre API (`api_pipelines`, `:131`) ;
- l'ajout se fait **au clic** (`wama-studio.js:93`) et empile les nœuds à `40 + (n % 5) × 30`
  (`:122-123`) → **glisser-déposer** à l'endroit voulu.

> ✅ **5.4 CONSTRUIT le 2026-10-03 (P5, 6ᵉ pièce)** — les trois corrections, plus les états :
> - la palette s'intitule **« Catalogue »** et se rend en **sections repliables** (`<details>`,
>   repli retenu par navigateur) : Entrées · Sorties · **Pipelines** · Apps · Fonctions par
>   catégorie (`renderPalette` / `paletteSection`). « Modules Data » attend un nœud de ce type —
>   aujourd'hui les fonctions Data sont des nœuds `function`, rangées par catégorie ;
> - les pipelines **sauvegardés ET déclarés par les apps** sont DANS le catalogue, lus des deux
>   mêmes API que le sélecteur de la barre (`refreshPipelineList` alimente les deux), ouverts par
>   UN chemin (`openPipeline(<id> | declared:<clé>)`) ;
> - un nœud se **glisse** à l'endroit voulu (drag natif, type MIME `text/wama-node`, `drop` sur
>   le canvas → `addNode(id, {x, y})`) ; le clic empile comme avant ;
> - le canvas montre les **six états communs** du point 4 (`run-pending`, `run-awaiting_resources`,
>   `run-running`, `run-success`, `run-failure`, `run-stale`, mêmes teintes que le point d'état
>   des cards) — il n'en connaissait que trois.
> Gardes : `studio/tests/tests_catalogue.py` (contrat lu par la page, copies servies = sources, parse
> V8). ⚠ Le geste de glisser et le repli se VOIENT au navigateur — à valider par Fabien.
> Reste du 5.4 : les nœuds du canvas ne portent pas encore la bande des process d'une card
> (un nœud-app = une card, `§10.6` 5.1) — c'est le même partial, à inclure quand le studio
> rendra ses nœuds depuis le serveur.
>
> ✅ **Réaligné le 2026-10-07 (demande de Fabien)** — la ligne « le clic empile comme avant »
> ci-dessus s'écartait de la décision du 15/09, qui disait glisser-déposer **au lieu** du clic
> (`STUDIO_VISION.md:25`) : un nœud ne s'ajoute plus qu'en le glissant ; un pipeline du catalogue
> s'ouvre toujours au clic (c'est un document, pas un nœud). Le geste nocturne
> `common.history.studio`, qui ajoutait ses nœuds au clic, glisse désormais — sinon il serait
> tombé en SKIP « palette inopérante » sans que rien ne soit cassé. Même jour : le canvas
> **défile et zoome** (glisser le fond ou bouton du milieu, molette sous le curseur, barre
> −/%/+/Ajuster) ; le graphe reste en coordonnées du monde (arrondies), donc le `layout` des
> manifestes et les graphes sauvés sont inchangés de forme. Survol de dépôt : classe propre
> `is-drop-target`, pas la `.drag-over` globale, qui est celle des FICHIERS. Gardes :
> `studio/tests/tests_catalogue.py`. ⚠ Le glisser HTML5 natif ne marche pas au doigt (tablette) :
> le retrait du clic y laisse le catalogue sans geste d'ajout — non traité, à décider.
> ✅ **Traité le 2026-10-16** (`ROADMAP §27` étape 3) : la brique commune `wama-gestures.js`
> traduit l'appui long puis le glisser d'un doigt en glisser HTML5 (le catalogue s'ajoute au
> doigt, sans code dans le studio), et le canvas défile, zoome au pincement et déplace ses nœuds
> par `WamaGestures.track` — souris, stylet et doigt par le même code. Mesuré sur de vrais
> événements tactiles : scénario nocturne `common.gestures.touch`.

#### 6. Les mondes

**6.1 Chaque app DÉCLARE son monde** (décision du 15/09 — c'était le « préalable n°1 » de
`WAMA_VISION_COMPLET §2.4`). Le vocabulaire existe (`envelope.py:18` : `media | data | lab |
transverse`) ; ce qui manque est la DÉCLARATION. Aujourd'hui le monde d'une app est **déduit** du
groupe de la matrice d'accès (`GROUP_TO_WORLD`, `manifests/builtin/app.py:36-44`), avec des valeurs
fausses mesurées dans le corpus : transcriber, reader et describer en `data`, converter en
`transverse` (`manifests/apps/*.json`). Cible :
- une clé `world` sur chaque entrée d'`APP_CATALOG` ; les surfaces hors catalogue la déclarent dans
  leur `AppConfig.ready()` (règle « le monde pousse, le substrat ne connaît pas ses producteurs »,
  `AGENTS.md`) ; le monde d'une fonction se déduit de son app (fin du `'data'` en dur,
  `builtin/function.py:55`) ;
- `category` ne garde que Comprendre / Créer / Transformer, **sous-groupes à l'intérieur d'un monde** ;
  `data`, `lab`, `platform` d'`APP_CATEGORIES` (`app_registry.py:531-560`) étaient des mondes ;
- **dérivent de la déclaration** : menu Applications (`accounts/context_processors.py`), accueil
  (blocs Studio et Lab écrits en dur, `home.html`, alors), page `/apps/` et sa grille, catalogue du
  studio, journal (`common/services/journal.py:31-41`, qui force les apps en `media`), explorateur de
  fichiers — **son arborescence d'apps est écrite EN DUR, app par app** (`filemanager/views.py`,
  la liste `app_folders_config` : un bloc par app avec ses libellés, icônes et sous-dossiers, et le
  nœud `wama_lab` en catégorie, `:100-191`), avec ses jumeaux JS (`filemanager.js:1004-1039`) —,
  matrice d'accès, futur accès par monde.
  ⚠ Cette arborescence est donc bien DANS le périmètre (question de Fabien, 16/09) : une fois le
  monde déclaré, l'arbre se dérive du catalogue (monde → app → ses dossiers d'entrée/sortie
  déclarés), au lieu d'être maintenu à la main à chaque app ajoutée.
- **Le Data Analyzer entre dans `APP_CATALOG`, monde `data`** (arbitrage F de
  `WAMA_DATA_WORLD.md:4539`, tranché voie (a) le 15/09). ⚠ Les apps Lab entrent-elles aussi au
  catalogue ? La raison écrite de leur exclusion (`app_registry.py:509-517` : `APP_CATALOG` est le
  CONTRAT d'une app générique de traitement de fichiers, une surface au contrat presque tout N/A
  fausserait le dénominateur de conformité) est à reconfronter au modèle pipeline, qui redéfinit ce
  contrat — décision ouverte n°8.

> 🔄 **P1, 1ʳᵉ pièce LIVRÉE le 2026-10-02 — la DÉCLARATION des apps du catalogue.** Les dix
> entrées d'`APP_CATALOG` portent `world: 'media'` ; l'accesseur est `app_registry.app_world()`
> (aucun repli : une app sans monde rend None, et l'enveloppe refuse le manifeste) ;
> `extract_app` le lit, et `GROUP_TO_WORLD` est RETIRÉ. Le monde entre dans la facette d'identité
> (`IDENTITY_FIELDS`, `CATALOG_FIELD_ORDER`, `_identity_target`, `manifests/builtin/app.py`) : une
> app générée ou créée de zéro naît avec le monde de son manifeste. Corpus corrigé : transcriber,
> reader, describer et converter passent à `media`. Gardes :
> `tests_catalogues.AppCatalogConformiteTest`, quatre tests — dont la contre-épreuve « changer une
> app de groupe d'accès ne change pas son monde » et « sans monde déclaré, le manifeste est refusé ».
> ⚠ L'app `writer_01` du bac à sable, créée avant cette pièce, n'a pas la clé à son registre :
> elle la reçoit à sa prochaine création.
>
> 🔄 **P1, 2ᵉ pièce LIVRÉE le 2026-10-02 — les apps HORS catalogue se déclarent, et tout le
> monde LIT la même déclaration** (GO de Fabien sur trois points : le studio est `transverse`,
> n°9 ; les apps Lab restent hors catalogue jusqu'à leur alignement après P3, n°8 ; une seule
> déclaration poussée remplace les `extra_links`).
> - **La brique** (`app_registry.py`) : `register_app_world(app, monde)` pour une app sans page
>   (`wama_data`), `register_surface(app, world=, label=, url_name=, icon=, …)` pour une page —
>   appelées depuis le `ready()` de l'app. Lecteurs : `app_world()`, `surfaces()`,
>   `surface_for(app)`. Un monde hors vocabulaire ou qui contredit le catalogue LÈVE.
> - **Les `extra_links` d'`APP_CATEGORIES` sont RETIRÉS** : le substrat ne cite plus les apps Lab
>   par leur nom. Cinq surfaces se déclarent : cam_analyzer et face_analyzer (`lab`), studio,
>   médiathèque et gestion des modèles (`transverse`). L'ordre dans une section est déclaré
>   (`order`), il ne suit pas `INSTALLED_APPS`. **Le menu et `/apps/` sont inchangés à l'écran.**
> - **Le journal et le calendrier lisent le monde** : `enregistrer_source()` n'a plus d'argument
>   `monde` (il LÈVE si l'app n'a rien déclaré), les constantes `MONDE_STUDIO/LAB/DATA` et
>   `LIBELLES_MONDES` sont retirées. Une exécution du studio se range sous « Transversal ».
>   Seule reste `MONDE_MEDIA`, pour une clé de `detail_registry` qui n'est pas un identifiant
>   d'app (`audio_enhancer`).
> - **Le monde d'une fonction se déduit de l'app qui la porte** (`builtin/function._spec_world`) :
>   l'app nommée pour une fonction liée, l'app Django qui contient l'implémentation pour une
>   fonction pure. Les fonctions du cam_analyzer passent de `data` à `lab`. Une fonction
>   UTILISATEUR reste `data` (elle naît dans le Calculator).
>   ✅ **Le 2026-10-19, la même lecture dit aussi son ACCÈS et sa PROVENANCE** (`ROADMAP §29`
>   étape 4) : elle vit dans `function_catalog.spec_app`, que lisent le monde, l'export au corpus
>   (une fonction de jumelle n'y entre pas), la palette du Studio, la page du catalogue de
>   fonctions, le lancement d'un graphe et `accessible(user, 'function', clé)`. Une fonction du
>   code n'a pas d'auteur à elle : système dans une app réelle, à son créateur dans une jumelle.
>   Mesuré ce jour : 93 des 143 fonctions nomment leur app (35 dans des jumelles), les 50 autres
>   sont pures et vivent dans `wama_data`. Les champs `FunctionSpec.visibility` / `owner`, que
>   rien ne remplissait, sont retirés (`REMOVAL_LEDGER R154`).
> - Gardes : `tests_catalogues.DeclaredWorldsTest` (six tests) ; mécanisme `app_worlds` au
>   registre des mécanismes.
> - ✅ **Complément du 2026-10-16 — l'IDENTITÉ a sa lecture, comme le monde** (Fabien : *« des
>   infos des apps ne vivent pas dans le calendrier »*). Cette pièce avait donné au monde UNE
>   lecture (`app_world`) et des déclarations (`register_surface`…) qui portent aussi l'identité,
>   mais aucune lecture commune de cette identité. Le trou s'était comblé SEPT fois : la fonction
>   `calendar.app_identity` (née pour le calendrier le 28/09, empruntée par la scène des droits et
>   l'historique d'installation), et six lectures locales — « Mon RAG » (une clé `name` qu'aucune
>   entrée ne porte : la CLÉ de toutes les apps s'affichait), les filtres du journal (la clé),
>   `journal.app_queue_url`, la page des droits, le menu « Envoyer vers », les phrases des outils
>   de l'assistant, les onglets À propos / Aide. **`app_registry.app_identity(app)`** rend
>   libellé, couleur, icône COMPLÈTE (une surface déclare `fa-…`, le catalogue `fas fa-…`), page,
>   description et monde (lu par `app_world`) ; tous l'appellent, `calendar.app_identity` est
>   retiré (`REMOVAL_LEDGER` R133). Ne PAS en faire un détour : les PARCOURS de groupes (menu,
>   `navigable_pages`, explorateur) lisent `get_app_groups()`, et la projection JS
>   `WAMA_APP_CATALOG` reste le contrat des apps de fichiers. Garde : `tests_catalogues.
>   AppIdentityTest` (dont « rien ne lit une déclaration hors du registre »).
>   ⏳ **Reste, consigné le 2026-10-20 (Fabien : « on verra ensuite pour le filtre, il y a
>   peut-être des alignements »)** — le filtre « App » du model manager affiche
>   `AIModel.source` BRUT (`model_manager/templates/model_manager/index.html:2237`, comme le
>   badge de card `:1167` et la ligne « App / source » de l'inspecteur `:1659`). Cette clé a
>   trois natures, et chacune a déjà sa lecture : une app (→ `app_identity`), un fournisseur
>   distant (→ `external_sources.remote_origin_label` — l'abonnement Claude Code reste distinct
>   de l'API Anthropic, précision voulue par Fabien), un modèle trouvé par balayage hors app
>   (Hugging Face, Ollama, GitHub → le libellé du registre des sources). Alignements relevés au
>   même moment : les libellés de `ModelSource` (`model_manager/models.py:543`) recopient des
>   noms d'apps et de sources, `AIModel.platform_label` (`:1077`) recopie des noms de
>   plateformes, et la page d'admin des droits affiche la clé de l'app
>   (`app_access_matrix.html:45`). Rien n'est décidé.
>   ✅ **Livré le 2026-10-20 (Fabien : « on passe au filtre Source »)** — UNE lecture,
>   `model_manager.models.source_identity(source)` → `{key, nature, label}` : une app par
>   `app_identity`, une source du registre par son nom déclaré (`remote` pour un fournisseur
>   `llm`, `platform` sinon), `custom` par le libellé de l'énumération, seule déclaration de
>   cette clé. Mesuré : 19 sources au catalogue, toutes nommées (10 apps, 6 fournisseurs,
>   Hugging Face Hub, Ollama, GitHub, `custom`). Servie par `AIModel.to_dict`
>   (`source_label`, `source_nature`) ; lue par le filtre « Source », groupé par nature
>   (`SOURCE_NATURES` : Apps WAMA, Fournisseurs distants, Plateformes), le badge de card,
>   l'inspecteur, la liste d'admin, le résumé de `sync_models`. La page des droits affiche le
>   nom de l'app, la clé en petit. Garde `tests_source_identity` (9 tests, dont le filtre sous
>   V8) et `AppIdentityTest.test_the_rights_matrix_names_an_app_by_its_identity` ; quatre
>   contre-épreuves rouges. ⏳ **Reste, à décider** : les libellés de `ModelSource` (le filtre
>   et le formulaire de l'admin les lisent encore, ils divergent — « Claude Code
>   (abonnement) », « HuggingFace ») ; les aligner est une migration sans SQL (choix seuls).
>   `AIModel.platform_label` et `_URL_PAR_PLATEFORME` (`models.py`) redisent les noms et les
>   adresses des plateformes que porte `external_sources`, mais la clé de plateforme
>   `ollama` désigne `ollama_site` du registre, pas `ollama` : aligner demande que le
>   registre déclare l'adresse d'une fiche de modèle. Relevé à la revérification du même
>   jour : les outils de l'assistant `list_ai_models` et `get_ai_model` (`wama/tool_api.py:1992`,
>   `:2138`) rendent la source sous la clé `app`, valeur brute — la confusion de l'ancien
>   filtre, sur une surface que lit le LLM (`anthropic` ou `huggingface` y passent pour une
>   app) ; renommer la clé touche le contrat de l'outil, donc à décider avec le reste.
>   **Mesuré le même jour, pour décider** : (1) 13 libellés de `ModelSource` sur 19 diffèrent du
>   nom servi (« WAMA Imager » / « Imager », « HuggingFace » / « HuggingFace Hub », « Ollama » /
>   « Ollama (hôte) », « Claude Code (abonnement) » / « Claude Code ») ; ils ne sont lus que par
>   le filtre et le formulaire de l'admin, mais chaque migration de `source` les fige (six
>   `AlterField` déjà, 0008 → 0024, une par source ajoutée). (2) `platform_label` n'est lu que
>   par l'info-bulle du lien de card ; `_URL_PAR_PLATEFORME` sert aussi de vocabulaire des
>   plateformes (validation du manifeste `model`, `backfill_platform_refs`), et `platform_url`
>   lit l'adresse d'ollama.com DEUX fois — en dur dans le gabarit, par le registre
>   (`ollama_registry.BASE_SITE`) dans son repli. 29 lignes et 9 manifestes portent le
>   préfixe `ollama:` : on l'associe à `ollama_site`, on ne le renomme pas. (3) Rien dans le
>   code ni dans les tests ne lit la clé `app` rendue par les deux outils ; sur les 200
>   premières lignes de `list_ai_models`, 120 y portent une source qui n'est pas une app.
>   🔴 **Corrigé le 2026-10-22 — la livraison du 20/10 s'était ÉCARTÉE de ce qui est consigné
>   trois paragraphes plus haut** (Fabien : *« je dois connaître la provenance exacte des
>   modèles, donc savoir si c'est Claude API ou Claude abonnement »*). La route disait « un
>   fournisseur distant → `remote_origin_label` » ; le code a pris le nom court du registre, qui
>   a perdu « (abonnement) » le 10/10 parce que le coût se dit par `remote_origin_label`. Mesuré :
>   le filtre, le badge et l'inspecteur affichaient « Claude Code » — Claude Code peut aussi
>   tourner sur l'API — là où l'énumération qu'on remplaçait disait encore « Claude Code
>   (abonnement) » ; et le test (`tests_source_identity`) EXIGEAIT le nom court. *Le trou de la
>   clé brute bouché, celui du coût ouvert.* Repris sur les lectures existantes, rien d'écrit :
>   - un fournisseur se nomme par `remote_origin_label` (« Cloud commercial · Claude Code ·
>     abonnement » / « … API Anthropic (Claude) · facturé à l'usage ») — la phrase des
>     sélecteurs de modèle ; une card distante affiche l'ORIGINE du modèle (`origin_label` : son
>     coût, qui peut s'écarter de celui de sa source — les gratuits d'OpenRouter) ;
>   - les groupes du filtre ne s'écrivent plus (`SOURCE_NATURES` retiré) : une app se range dans
>     son MONDE (`WORLD_SECTIONS`), une source dans sa FAMILLE (`external_sources.KINDS`) —
>     `models.source_groups()` ; `custom`, que rien ne déclare, reste choisissable hors groupe ;
>   - les PLATEFORMES se déclarent au registre des sources (`ExternalSource.model_page`,
>     `platform_ref_prefix` : `ollama:` → `ollama_site`), lues par `model_platforms()` /
>     `model_page_url()` ; `_URL_PAR_PLATEFORME` et la table de noms de `platform_label` sont
>     retirés (`REMOVAL_LEDGER` R173), les adresses rendues sont IDENTIQUES (garde
>     `tests_model_platforms`, l'ancienne table recopiée à la lettre) ; la validation du
>     manifeste `model` et `backfill_platform_refs` lisent la même liste ;
>   - l'inspecteur dit l'Origine, la Plateforme, l'Auteur et la Licence (déjà servis par
>     `to_dict`, jusque-là jamais affichés) ; l'admin filtre par le même nom (`SourceFilter`) ;
>   - les outils `list_ai_models` / `get_ai_model` rendent `source` et `origin` au lieu de `app` ;
>   - le candidat YOLO (`seed_yolo_candidate`) pose l'identité que posera son installation
>     (`identity_for_spec`) — il écrivait `github:ultralytics/assets:<nom>`, page inexistante ;
>   - `model_manager/checks.py` (W001) est supprimé : depuis la fusion des deux énumérations
>     (`a28687a8`, 2026-08-05), il comparait `ModelSource` à lui-même (R173).
>   Contre-épreuves : six mutations de fichier et quatre neutralisations, toutes rouges.
>   ~~⏳ **Reste une DÉCISION** : les libellés de `ModelSource` ne sont plus lus que par le
>   formulaire de l'admin ; retirer `choices=` du champ (une migration sans SQL, la dernière
>   d'une série de six) ferait de l'énumération un vocabulaire sans libellés. ⏳ Constat sans
>   geste : 12 lignes portent `hf_id` sans `platform_ref` (le lien se dérive déjà de `hf_id`) —
>   `backfill_platform_refs --ecrire` les poserait, hors manifeste ; à faire passer par
>   `set_identity` si on le veut au corpus.~~
>   ✅ **Aligné le même jour (Fabien : « il faut aligner ce qui ne l'est pas… tout doit être
>   parfaitement aligné »)** — sur ce que la route déclare déjà, rien d'ajouté :
>   - `ModelSource` est un VOCABULAIRE sans libellés (le premier segment d'une clé) et le champ
>     `AIModel.source` n'a plus de `choices=` — migration `model_manager/0027`, sans SQL : une
>     source de plus ne demande plus de migration. Chaque valeur, `custom` mis à part, est la clé
>     d'une déclaration (app ou source du registre) ; l'admin ne laisse plus changer une source,
>     premier segment d'une clé elle-même en lecture seule. Mesuré avant : une app NEUVE n'a pas
>     de source à elle — une jumelle lit les modèles de sa source (`sandbox.declaring_app`), une
>     app générée tire les siens par tâche (§F4b) ; le vocabulaire ne bloque donc pas la route.
>   - L'IDENTITÉ passe toute par le manifeste (`provenance.set_identity`) : `backfill_platform_refs`
>     écrivait `platform_ref`, `hf_id`, licences, auteurs et régime d'accès en base, à côté de la
>     règle de `provenance.py` (« l'identité transite par le manifeste, sinon le corpus reste à
>     l'écart ») ; il les pose désormais par elle — export au corpus d'un modèle installé, jamais
>     d'un candidat. Trou trouvé en route : le régime d'accès (`gated`), lu par
>     `huggingface_identity` à l'installation, n'était recopié par personne — une installation le
>     perdait ; `set_identity` le pose, et porte aussi la règle « `other` n'écrase pas une licence
>     qualifiée », qui ne vivait que dans la commande. Les 12 lignes ont reçu leur `platform_ref`
>     par cette route (`backfill_platform_refs --ecrire`).
>   - Un candidat Ollama naît avec la provenance que posera son installation (`write_candidate`,
>     l'écrivain unique, `identity_for_spec` kind `ollama`) ; un candidat YOLO a pour source la
>     plateforme de ses poids (`github`), plus `yolo`, clé hors du vocabulaire.
>   Gardes : `tests_source_identity.SourceVocabularyTest`, `tests_identity_route` ; contre-épreuves
>   par mutation, toutes rouges (`REMOVAL_LEDGER` R176).
>   🔎 **Revérification du même jour (`/reverif`), quatre recopies de plus, ramenées** — par la
>   question « qui déclare DÉJÀ cette donnée ? » : l'adresse d'une fiche du Hub écrite en dur trois
>   fois (`sam3_manager` ×2, la prospection du Hub) → `model_page_url` ; la dérivation
>   `hf_id`/clé `ollama:` → `platform_ref` écrite dans `backfill_platform_refs` ET dans `AIModel`
>   → UNE règle, `AIModel.platform_refs()`, qui appelle `provenance.ollama_identity` ; la règle
>   `other` recopiée pour les COMPTES de la passe `--licenses` → les comptes lisent ce que
>   `set_identity` déclare poser (`posed`). Garde de forme : `tests_model_platforms.
>   NoPageAddressByHandTest`. Et un défaut VISIBLE de `29b9fd28`, vu au navigateur (serveur
>   éphémère, compte de test) : la phrase d'origine s'écrasait sur quatre lignes dans le badge
>   d'en-tête d'une card distante et chassait le badge « Distant » hors de la card — elle a sa
>   ligne propre (`cardSource`). Contre-épreuves : trois mutations, rouges (`REMOVAL_LEDGER` R177).
>   🧹 **Les deux fantômes Albert, supprimés par la route** (Fabien : « si le modèle n'existe pas
>   on supprime la ligne fantôme par la route, mais on vérifie d'abord ») — vérifié EN DIRECT
>   (`GET /models`, trois clés relues le jour même) : Albert sert `qwen3-coder-30b-a3b-instruct`
>   (l'ancien `…-A3b-…` n'est plus servi) et déclare `openai/gpt-oss-120b` comme alias de
>   `gpt-oss-120b` ; aucun historique (0 exécution, 0 carte). Deux RENOMMAGES, pas deux modèles :
>   `cloud_models.drop_renamed`, appelée par `retire_unlisted` (la route qui sait qu'un
>   fournisseur a changé sa liste), supprime l'ancien nom — jamais un modèle vraiment retiré (16
>   chez OpenRouter, laissés marqués), jamais une ligne à historique ; le corpus n'est pas touché
>   (le fichier de `…-A3b-…` EST celui de la ligne vivante). Appliqué : exactement ces deux lignes,
>   manifeste vivant intact. Garde `tests_cloud_models.RenamedModelTest`, trois mutations rouges
>   (`REMOVAL_LEDGER` R178).
>   🔗 **`platform_ref` SEUL, 2026-10-27** (Fabien : « ne garder que `platform_ref` », étapes 1 à 3)
>   — le dépôt d'un modèle se lit par UNE règle, `external_sources.hf_repo(platform_ref)` ; `hf_id`
>   n'a plus de lecteur, les déclarations d'app et de moteur disent `platform_ref` (trois noms
>   avant : `hf_id`, `hf_model_id`, `model_id`), et le canonique d'un GGUF a le nom de la carte du
>   Hub, `base_model` + `base_model_relation: quantized` (`AIModel.quantized_base`). ✅ La colonne et
>   `identity.hf_id` sont partis le même jour avec le corpus (étape 4 : `WAMA_MANIFEST_SPEC §7.1 bis`,
>   R179 + R181, migration `model_manager/0031`, budget AST `tests_platform_ref_only.HF_ID_BUDGET`).
>   🗂️ **`custom` RANGÉ, même jour** (Fabien : « il faut corriger le rangement ») — « chaque valeur,
>   `custom` mis à part, est la clé d'une déclaration » n'a plus d'exception : un modèle de BRIQUE
>   se range sous la source d'où viennent ses fichiers déclarés (`pytorch_download:lpips-alexnet`,
>   `mediapipe_models:gesture-recognizer`, comme `github:CAIC-AD/YOLOPv2:V0.0.1`) ; les sources du
>   balayage générique se DÉRIVENT des familles « catalogue » et « poids » du registre
>   (`generic_scan_sources`). Migration `model_manager/0030`, R180.
>
> 🔄 **P1, 3ᵉ pièce LIVRÉE le 2026-10-02 — une catégorie n'est plus un monde, et le menu,
> l'accueil et `/apps/` lisent UN groupage.**
> - **`APP_CATEGORIES` ne garde que Comprendre / Créer / Transformer** ; `data`, `lab` et
>   `platform` en sortent. Les mondes ont leur table, `WORLD_SECTIONS` (libellé, icône, ordre,
>   teinte, accroche — une entrée par monde du vocabulaire, tenu par un test). Elle remplace
>   `WORLD_LABELS` et la clé `world` posée sur les sections à la 2ᵉ pièce ; `category_surfaces`
>   et `category_color` sont retirés (`surfaces(monde)`, `world_color(monde)`).
> - **`get_app_groups()`** : par MONDE dans l'ordre, et dans un monde par catégorie pour ses apps
>   du catalogue, plus une section au nom du monde pour ses surfaces hors catalogue. Le menu
>   (processeur de contexte) et `/apps/` la lisent tous deux — `apps_catalog_view` refaisait le
>   groupage à la main. Elle remplace `get_apps_by_category()`.
> - **L'accueil est DÉRIVÉ** : les blocs Studio et Lab écrits en dur dans `home.html` sont retirés,
>   leurs cards sont générées des surfaces déclarées (`description` ajoutée à `register_surface`).
>   Effets visibles, assumés : la Médiathèque gagne une card à l'accueil ; la card du Face Analyzer
>   passe en français ; les badges « Bêta » (Studio) et « Research » (Lab) disparaissent, n'étant
>   déclarés nulle part.
> - **Ce qui ne change PAS à l'écran** : le menu Applications et `/apps/` gardent les mêmes
>   sections dans le même ordre. Aucun en-tête « Médias » n'est ajouté au-dessus des trois
>   catégories — la donnée le permet (`group.world`), l'afficher est un choix de présentation
>   laissé à Fabien.
> - **Mesuré au navigateur** (serveur de dev jetable, compte de test développeur) : accueil,
>   menu et `/apps/` rendus, sections et cards attendues, **zéro erreur console**.
>   Gardes : `tests_catalogues.DeclaredWorldsTest` (huit tests, dont le rendu réel des trois pages).
>
> ✅ **P1, 4ᵉ pièce LIVRÉE le 2026-10-02 — l'explorateur de fichiers est DÉRIVÉ.**
> - **Une déclaration de plus : les dossiers d'app.** `app_registry.app_media_folders(app)` —
>   `Input` / `Output` par défaut pour une app du catalogue (`DEFAULT_MEDIA_FOLDERS`), ou ce
>   qu'elle déclare (`media_folders` : l'enhancer et l'imager, dont c'étaient les deux blocs
>   spéciaux) ; une surface hors catalogue n'a de dossiers que si elle les déclare
>   (`register_surface(media_folders=…)` : les deux apps Lab).
> - **`filemanager/views.py::_app_folders_config` ne nomme plus aucune app** : il lit
>   `get_app_groups()` (monde → app), l'identité de l'app et ses dossiers. Les apps Médias sont
>   listées à plat, un autre monde est un dossier à son nom (`world_<monde>`). L'autorisation
>   d'accès aux dossiers (`_allowed_app_prefixes`) lit la même déclaration au lieu de citer les
>   deux apps Lab.
> - **La table jumelle du client est RETIRÉE** : `autoExpandCurrentAppFolder` reconnaît les
>   nœuds d'app et de monde aux drapeaux posés par le serveur (`app_node`, `world_node`). Elle
>   avait déjà divergé — dossiers de l'enhancer jamais ouverts, galerie de l'avatarizer disparue.
> - **Visible** : l'icône d'une app dans l'arbre prend sa couleur d'IDENTITÉ (celle du menu) au
>   lieu d'une couleur écrite à la main ; « Reader » devient « Reader (OCR) » (le libellé du
>   catalogue) ; les dossiers de l'imager ont l'icône de dossier commune ; trois identifiants de
>   nœuds changent (`imager_input_prompts`, `imager_input_references`, `world_lab`), donc leur
>   état plié/déplié mémorisé repart de zéro, une fois.
> - **Mesuré** : gardes `filemanager.tests.DerivedAppTreeTests` (six tests) ; script servi analysé
>   par V8 ; navigateur (serveur jetable) sur transcriber, enhancer, cam_analyzer et l'accueil —
>   arbre rendu, dossier de l'app courante ouvert, « WAMA Lab » ouvert sur le Cam Analyzer, zéro
>   erreur console.
> - ⚠ Non changé, relevé : l'arbre ne filtre pas par droit d'accès (un utilisateur sans accès au
>   Lab voit ses dossiers Lab, vides) — c'était déjà le cas ; `media_folders` n'est pas une
>   facette du manifeste (une app générée a les dossiers par défaut).
>
> **P1 est TERMINÉ pour ce qu'il nommait** (déclaration + menus, accueil, `/apps/`, journal,
> calendrier, fonctions, explorateur). Le catalogue du studio relève de **P5** (point 5.4) ; le
> futur accès par monde et l'entrée du Data Analyzer au catalogue viennent avec leurs marches.

**6.2 Le pipeline dans chaque monde**

| monde | forme du pipeline | exemples mesurés |
|---|---|---|
| **Médias** | `required` + `optional` | transcriber : transcription → diarisation → résumé → cohérence, ~~aujourd'hui des blocs `if` dans une fonction (`transcriber/workers.py:402-592`) dont les échecs optionnels sont avalés et l'item passe `SUCCESS` (`:484`, `:551`, `:567`, `:592`, `:601`)~~ — *état livré (relevé le 2026-10-31) : 8 process déclarés, `level`, `denoise`, `transcribe`, `import`, `align`, `diarize`, `summarize`, `coherence` (03/10 puis 21/10, `manifests/pipelines/transcriber.json`)* ; anonymizer : détection/segmentation → floutage, ~~aujourd'hui fusionnés en mémoire~~ *Détection → Floutage → Sortie depuis le 2026-10-04 (`anonymizer/function_specs.py:70`)* ; avatarizer : TTS (optionnel, dérivé du texte, `MODES_QUEUE_UX.md:93-100`) → animation → amélioration (optionnelle) |
| **Lab** | `required`, par étages | cam_analyzer : 13 process au 15/09 (21 nœuds au corpus le 2026-10-31), étages analyse / calcul, clé d'instance = caméra. **Cible (Fabien, 17/09)** : la SESSION Lab devient une **card qui porte le pipeline**, l'UI de l'app s'ouvre par « Éditer » comme dans Médias — **non câblé tant que le Lab n'est pas aligné** sur les autres mondes (y compris pour le partage, `docs/construction/exploitation/WAMA_COLLABORATION.md §3`) |
| **Data** | ~~place `open`~~ pipeline composé par la card, vide au départ (corrigé le 2026-10-21, cf. 3.2) | Data Analyzer : la card porte une source (`.wdat`, `.trip`, dossier d'expérimentation…) et un pipeline composé de modules |
| **Studio** (transverse) | tout, en graphe | compose et enregistre des pipelines de tous les mondes |

⚠ Deux points de granularité à ranger : la diarisation déjà fournie par certains moteurs du
transcriber (`workers.py:472`, « VibeVoice has its own ») = un process optionnel parfois satisfait par
le modèle ; le « par caméra » de cam_analyzer = la clé d'instance (4.1).

**6.3 Le monde Data — deux façons de travailler (Fabien, 15/09), un seul objet à la fin**

**A. On sait ce qu'on veut.** L'utilisateur donne à l'AI-Assistant un document en langage naturel
(protocole, avec le RAG du labo) ; l'assistant **propose** le manifeste `pipeline` (et `dataset` si
le corpus n'est pas décrit) ; l'utilisateur **connecte ses entrées** (dossier de stockage d'une
expérimentation, `.trip`, `.wdat` existant, import dans un nouveau `.wdat`…) et **définit ses
sorties** (déclarations d'export) ; les cards naissent `PENDING`, rien ne se lance seul.
Existant : la doctrine « le LLM propose, la machine dispose » et la place exacte de l'IA
(`WAMA_DATA_WORLD §9bis.4`, lignes 957-971) ; le contrôle `verify` ; la validation structurelle du
kind. **Manques** : aucun rôle ne produit de manifeste `pipeline` ni `dataset` (aucun rôle de §10.5 n'en
produit — six au 15/09, dix au 2026-10-31), aucun lien RAG → génération de pipeline n'est écrit, et un manifeste reconnu par
l'intake ne peut pas encore être ingéré (`common/utils/intake.py:112-114`).

**B. On explore.** La card naît avec **ses entrées et un pipeline vide** (~~place `open`~~ —
corrigé le 2026-10-21 : un pipeline vide, sans degré propre, cf. 3.2). Chaque geste
fait dans une surface **AJOUTE un process déclaré** au pipeline de la card :
- une **sélection** dans le graphe ou le tableur de l'Explorer = un process « sélection » dont les
  réglages SONT la sélection (intervalles, occurrences) — rejouable sur cette card ; une curation par
  fichier ne se promeut pas au lot (`WAMA_DATA_WORLD.md:3052-3053`) ;
- une **segmentation** (Segmenter : autour d'un événement, jonction, chaîne de conditions, états,
  codage) = un process de la famille `segment_*` du catalogue ;
- un **calcul** (Calculator : colonne dérivée ou indicateur par segment, `calc_*`) = un process ;
- un **script utilisateur** (Python ou MATLAB écrit dans un champ du Calculator) = un process de type
  « script » à ports typés, appliqué à la card puis promu au lot.
⚠ **Règle : aucun geste d'exploration ne modifie les données sans devenir un process déclaré.** Sinon
le résultat n'est plus rejouable et « une représentation, deux éditeurs » (D13,
`WAMA_DATA_WORLD.md:2931-2934`) tombe. C'est le « protocole accumulé sur la card »
(`WAMA_DATA_WORLD.md:2925-2927`), rendu concret.
**Le code écrit par l'utilisateur est une FONCTION, pas un « script »** (précisé par Fabien le
2026-09-16 — ma première rédaction en faisait un type de process à part, c'était faux).
- **Rien de neuf dans le formalisme.** L'utilisateur **nomme** sa fonction et n'écrit **que son
  code** — le champ `impl`. Tout le reste suit le formalisme des fonctions déjà en place : ports
  typés, `params`, `category`, visibilité et portée (`UserFunction`, `common/models.py:913`,
  scopée par `ScopedVisibility`), kind `function` avec `binding: user` et sa projection
  manifeste → registre (`manifests/builtin/function.py:112-173`, réversible par le tag
  `_manifest-gen`). Le code peut être **écrit à la main ou généré par le LLM** : c'est la même
  voie « le LLM propose, la machine dispose » que les autres manifestes.
- **Elle est appelable dans un pipeline comme n'importe quelle fonction** du registre — rien à
  ajouter au modèle : c'est un nœud `function`, donc un process, avec sa ligne d'exécution, son
  état, sa photo de réglages et sa péremption.
- **Ce qui est NOUVEAU est l'ÉDITEUR DE CODE dans le Calculator**, ouvert depuis une card du Data
  Analyzer : on y crée/édite la fonction, on l'applique à sa card, puis on la promeut au lot (même
  garde-fou qu'en 5.3).
- **Les trois manques, mesurés le 2026-09-16** (le formalisme est là, le chemin d'exécution non) :
  ① le code ne connaît que deux bindings — `Binding.PURE` et `Binding.APP`
  (`common/catalog/function_catalog.py:210-211`) ; ② une `UserFunction` n'est **jamais fusionnée au
  `FUNCTION_CATALOG`** (ses seuls lecteurs sont l'admin, le kind `function` et la page
  `/model-manager/functions/` — `model_manager/views.py:2123-2125`), donc l'exécuteur refuse sa clé
  (« absent du catalogue », `studio/tasks.py:465`) ; ③ `impl` est aujourd'hui un **chemin**
  (`"cam_analyzer.tasks:compute_distance_task"`, `function_catalog.py:208`) et le champ du modèle
  porte encore « référence/code (à venir) » (`models.py:930`) — pour une fonction utilisateur, `impl`
  EST le code, et personne ne l'exécute.
- **Décision ouverte n°7** : comment on exécute ce code (bac à sable Python, runtime MATLAB, droits,
  quotas, dépendances autorisées) — c'est le seul vrai verrou, et il ne touche ni au formalisme ni au
  modèle de pipeline.

**A et B convergent** : dans les deux cas, la card porte un manifeste `pipeline` — rejouable,
promouvable au lot, téléchargeable avec ses résultats, partageable, ouvrable au studio.
L'**export** est un nœud de sortie par déclaration (3.6) : multiple, entièrement configurable, et
possible **sans aucun process**.

#### 7. Articulation avec la doctrine existante — ce qui reste, ce qui est précisé

- **Les 3 espèces de chaînage (§10.4) restent**, précisées : *agrément* = un process `optional` ;
  *métier* = une chaîne **déclarée par l'app et exécutée par le moteur commun** (plus « codée dans
  l'app ») — seule la page d'édition reste propre à l'app ; *production* = une composition de
  pipelines (studio).
- **Arête `uses` (`WAMA_MANIFEST_SPEC §7.5`)** = insérer dans le pipeline d'une app un process
  `optional` dont le nœud est un pipeline (ou un process) d'une autre app. Ce n'est plus « un
  micro-pipeline studio de 2 nœuds ».
- **« Un process d'application EST un pipeline à 1 nœud » (30/08)** reste vrai et devient : une card
  porte un pipeline de 0..N process ; 1 est un cas normal.
- **D13** reste intacte (un seul kind `pipeline`) ; elle gagne le nœud `pipeline`.
- **`WAMA_DATA_WORLD §11.8`** reste intacte : l'Analyzer est l'app-file du monde Data, **pas le
  moteur** (la ligne « Orchestre les modules » de `wama_data/modules.py` est corrigée le 15/09).
- **Le contrat uniforme du studio** est renforcé : il s'étend de « l'app est orchestrable » à « l'app
  déclare son pipeline ».
- **`elem`** ne change pas.

#### 8. Décisions actées le 2026-09-15 (Fabien)

1. Vocabulaire du point 1 ; **une card = une instance de pipeline** dans tous les mondes.
2. Un pipeline porte 0..N process ; il est une capacité ; il se chaîne et s'enregistre ; **un
   pipeline peut être un nœud**.
3. Chaque process déclare son degré de liberté : `required` / `optional` ~~/ place `open`~~ —
   **amendée le 2026-10-21 (Fabien)** : pas de troisième degré ; une card porte son pipeline, qui
   fluctue (déclaré qui a lieu + ajouté par la card), vide valide (point 3.2).
4. **Un vocabulaire d'états commun, `STALE` compris**, au commun ; état de card déduit des process.
5. **Un moteur commun**, réunion de l'exécuteur du studio, du squelette de tâche et du suivi de passes.
6. Porter au commun la gestion de pipeline de cam_analyzer.
7. **Le Data Analyzer est l'app-file du monde Data et entre dans `APP_CATALOG`** (arbitrage F voie a).
8. **Chaque app déclare son monde** ; menus, accueil, pages et catalogues en dérivent.
9. Data : deux façons de travailler (6.3 A et B) ; export multiple et configurable, possible sans
   process ; composition exploratoire à partir d'un pipeline vide.
10. Studio : catalogue renommé « Catalogue », sections repliables, pipelines sauvegardés visibles,
    glisser-déposer.
11. Le chantier est **primordial pour l'homogénéité de WAMA** ; le studio, point commun à tous les
    mondes, en impose l'uniformité.

#### 9. Décisions OUVERTES (à trancher avant le code qui en dépend)

1. ~~Nom anglais de la ligne d'exécution et de l'instance de pipeline.~~ ✅ **TRANCHÉE le
   2026-10-02 (Fabien)** : la ligne d'exécution s'appelle **`ProcessRun`**. Pas de table neuve
   pour l'instance de pipeline : c'est l'ÉLÉMENT que la card porte déjà (une transcription, une
   génération du composer, une session Lab, une exécution du studio), référencé de façon
   générique (type + identifiant — les sessions Lab ont une clé UUID).
2. ~~Sorties intermédiaires : persistées ou recalculées, par type de process (4.6).~~ ✅
   **TRANCHÉE le 2026-10-02 (Fabien)** : PERSISTÉE pour un process d'app (il écrit déjà son
   résultat : fichier ou champ) ; RECALCULÉE pour une fonction pure (son `TypedFrame` ne vit qu'en
   mémoire), sauf déclaration contraire du process.
3. ~~Forme de la clé d'instance (caméra, fichier…) dans la ligne d'exécution.~~ ✅ **TRANCHÉE le
   2026-10-02 (Fabien)** : une colonne TEXTE libre, `instance_key`, vide par défaut ; une ligne
   est unique par (élément, nœud, clé d'instance). Ce qu'elle règle : un MÊME process peut
   tourner plusieurs fois pour une même card — le cam_analyzer lance la détection une fois PAR
   CAMÉRA (avant, arrière, gauche, droite) : quatre lignes pour un seul process, distinguées par
   la position de caméra. Sans elle il faudrait soit une seule ligne pour les quatre (impossible
   de dire laquelle a échoué, ni d'en relancer une seule), soit un process par caméra dans la
   DÉFINITION du pipeline (qui dépendrait alors du nombre de caméras d'une session). Pour une
   app Médias, un process ne tourne qu'une fois par card : la clé reste vide.
4. ~~Règle d'agrégation exacte (4.4), et affichage de `STALE` sur la card et le bouton de cycle.~~
   ✅ **TRANCHÉE le 2026-09-17 (Fabien).** `STALE` s'affiche en **violet `#9b59b6`** ; le bouton de
   cycle garde l'action ↻ d'un terminé avec un **libellé distinct** (« Recalculer ce qui est
   périmé ») ; la **règle d'agrégation de 4.4 est validée telle quelle**. L'AFFICHAGE est livré le
   jour même (8 surfaces, gardes dans `common/tests/tests_status_ui.py`) ; la brique d'agrégation reste
   à écrire — c'est le dernier morceau de P2.
5. ~~Data : « connecter » ou « importer » — que fait-on d'une source qui change sous la card ?~~
   ✅ **N'ÉTAIT PAS OUVERTE — corrigé le 2026-10-11 (relevé de Fabien).** La distinction est
   consignée depuis août : l'Importer rassemble des fichiers volants dans un nouveau `.wdat`, le
   Connector connecte une base déjà constituée (`WAMA_DATA_WORLD §7`, `§11.5`). Une source connectée
   qui change sous la card est un cas de `STALE` (4.3), pas une décision. ⚠ Ce qui manque est
   MESURÉ : la photo des entrées surveillées ne garde que leur VALEUR, donc le chemin d'un fichier
   (`process_runs.snapshot`) ; seules les sorties d'amont ont une empreinte
   (`process_pipeline.output_fingerprint`). Une entrée DÉPOSÉE est une copie — nouveau fichier,
   nouveau chemin —, mais une base CONNECTÉE est référencée : modifiée sur place, elle ne périme
   rien. À écrire : l'empreinte des entrées connectées (la même brique, `provenance.sha256_of`).
6. ~~Forme du nœud d'export : nœud de sortie à déclaration (proposé ici).~~ ✅ **DÉJÀ PRÉCISÉE par
   Fabien le 2026-09-15** (`WAMA_DATA_WORLD §11.8 ⑨`) — corrigé le 2026-10-11 : l'Exporter est un
   nœud de sortie qui porte sa `Declaration`, N exports = N nœuds, et un pipeline sans process est
   valide. ✅ **IMPLÉMENTÉE le 2026-10-11** (point 3.6) : nœud de sortie `data_export`. L'abstention
   de l'Exporter au catalogue de FONCTIONS reste juste et reste gardée
   (`functions/io/tests_export.py`, `PasDeDeclarationAuCatalogueTest`) : un puits n'est pas une
   `FunctionSpec`, il est un nœud `sink` du kind `pipeline` — c'était la réponse que l'abstention
   attendait de D13.
7. **Exécution du code d'une fonction utilisateur** (`binding: user`, `impl` = le code) : bac à sable
   Python, runtime MATLAB, droits, quotas, dépendances autorisées. Prérequis mécaniques, sans
   décision : `Binding.USER` au catalogue, fusion des `UserFunction` visibles dans le
   `FUNCTION_CATALOG`, branche d'exécution dans le moteur. L'éditeur de code vit dans le Calculator
   (monde Data) — cf. `WAMA_DATA_FUNCTION_CARDS.md §8`.
8. ~~Les apps Lab entrent-elles dans `APP_CATALOG` (6.1) ?~~ ✅ **TRANCHÉE le 2026-10-02
   (Fabien)** : pas maintenant. Elles restent hors catalogue et déclarent monde et page depuis
   leur `ready()` (`register_surface`) ; elles entreront au catalogue quand le Lab s'alignera sur
   le fonctionnement commun, après P3.
9. ~~Monde du studio (`transverse` dans `WORLDS` ; le journal invente un monde `studio`).~~
   ✅ **TRANCHÉE le 2026-10-02 (Fabien)** : le studio est `transverse`. « Studio » est le libellé
   d'une app, pas un cinquième monde ; le journal et le calendrier le rangent sous « Transversal ».
10. Rôle assistant produisant `pipeline` / `dataset` (où, avec quel RAG).
11. ~~Facette « pipelines proposés » du manifeste `app` (`WAMA_MANIFEST_SPEC`).~~ ✅ **TRANCHÉE le
    2026-10-02 (Fabien)** : *« le cam analyzer est déjà sur le fonctionnement pipeline. Si c'est
    réutilisable pour le monde media, c'est ok. On ne réinvente rien, on suit la route où ce qui
    est déjà en place »*. Les process internes d'une app Médias se déclarent **comme les passes du
    cam_analyzer** : un registre de process en code (`ProcessSpec`, la généralisation de
    `pass_tracking.Pass`), chaque process un `FunctionSpec binding: app` du catalogue, le registre
    inscrit comme source de manifeste `pipeline` (`register_pipeline_source`) sous la clé de l'app.
    **Aucune facette neuve au manifeste `app`** : le pipeline d'une app se retrouve par SA clé
    (`process_pipeline.APP_PIPELINES[app]`, `manifests/pipelines/<app>.json`).
    Ce que cela corrige : la phrase « les FONCTIONS du catalogue sont des process du monde Data,
    pas les étapes internes d'une app Médias » (ici et `WAMA_MANIFEST_SPEC §3.1`) était un constat
    du 01/10, pas une règle — le cam_analyzer déclarait déjà ses étapes internes en fonctions liées
    à l'app depuis le 09/09. Ce qui reste établi : un process d'app est un pipeline à UN nœud
    (30/08), et c'est le cas normal — une app ne déclare un pipeline que si sa card porte
    plusieurs process.
    ⚠ **Recadré le 2026-10-13 (Fabien)** : *« Toutes les applications doivent fonctionner en
    pipeline. »* — mesuré le même jour, le describer passait pour « un seul process » alors que
    sa tâche en enchaînait cinq, invisibles. La question n'est plus « la card porte-t-elle
    plusieurs process ? » mais « quels process la tâche enchaîne-t-elle ? » : toute étape qui a
    son modèle, son coût ou son échec propre est un process DÉCLARÉ. ✅ describer (13/10) ;
    ✅ reader (13/10 : lecture, mise en forme, analyse) ; ✅ converter (13/10 : conversion,
    post-traitement IA) — les dix apps.
    Historique : une facette `pipelines` à nœuds `process` avait été écrite le 2026-10-01 pour le
    Writer, puis RETIRÉE le jour même (elle doublait le kind `pipeline`, un tri topologique
    existant et le moteur commun — `WAMA_MANIFEST_SPEC §3.1` garde le récit).
    **Position COMMUNE, 2026-10-05 (Fabien, sessions Writer et pipeline confrontées)** — question
    de Fabien : *« les fonctions sont les fonctions de calcul du monde data — on a fait rentrer le
    monde media dans les fonctions ? »*, puis *« faut-il rester sur process d'app ? »*.
    - **UN catalogue pour tout ce qui devient un NŒUD** — calculs Data, passes du Lab, process
      d'une app Médias. Le kind `pipeline` ne connaît que `source | sink | app | function`
      (`builtin/pipeline.py:42`, `NODE_KINDS`) : un process n'est dessinable au Studio (`5dcfdea1`, pipelines
      déclarés ouverts en diagramme) que s'il est au catalogue. C'est la « glu INTER-mondes »
      d'`AGENTS.md`, pas un catalogue du monde Data.
    - **La CATÉGORIE est le rôle, le RATTACHEMENT une propriété.** Le cam_analyzer range ses passes
      GPU en `DETECTOR` / `INDICATOR`, le composer ses process en `TRANSFORM` ; l'app n'est que
      `binding=APP, app=…` — OÙ ça s'exécute et où ça range. « Process d'app » n'est PAS une
      catégorie : le mot garde un sens comme propriété d'exécution (décision n°2 : sortie
      persistée pour un process rattaché, recalculée pour une fonction pure ;
      `ProcessRun.process_kind`).
    - **Palette du Studio** : la catégorie reste l'axe (« Fonctions par catégorie », 5.4) ; l'app
      d'un process rattaché s'y lit en ÉTIQUETTE et se FILTRE — aucune donnée neuve,
      `FunctionSpec.binding` / `.app` suffisent. ✅ 05/10 : étiquette d'app sur chaque process
      rattaché et filtre « toutes / calcul (sans app) / app : … » en tête des fonctions
      (`wama-studio.js`, `functionAppFilter`), mesuré au navigateur (95 fonctions, 51 étiquetées,
      4 pour le composer, 44 pures).
    - **Affiché n'est pas exécutable — au Studio.** La card a son ▶ par process (`only=`, P5) ;
      le Studio non : un nœud `function` rattaché lance son `impl` avec les paramètres du nœud
      (`studio/tasks.py:234-267`) — donc la tâche ENTIÈRE d'une card déjà existante
      (`generation_id`, `session_id`), pas le process nommé, et ce que l'amont lui envoie et que
      la tâche n'accepte pas est JETÉ sans un mot (`studio/tasks.py:245-252`). Même `impl` pour
      deux process : `composer.plan` / `.render` (`compose_task`), `yolo_detect` / `yolopv2_lanes`
      (`process_session_task`). La réponse n'est pas un `impl` par process (le squelette JOUE le
      pipeline) mais le lancement borné de P5 (`compose_task(process=)`, `steps_to_run(only=)`)
      que le nœud du Studio renseignerait, sur un élément CRÉÉ depuis ses ports par le runner des
      nœuds `app` (`generic_runner`). ⏳ reste du 5.4 ; d'ici là, une ligne de console dit l'entrée
      jetée — ✅ 05/10 (`_run_app_function(console=)`, avertissement dans la console du Studio,
      tenu par `tests_image_to_3d`). ✅ **Résolu le 2026-10-18** (D2, point 3.3bis ; relevé le
      2026-10-31) : l'étape se lance comme son ▶ (`studio/tasks.py:219-227`, `_run_app_process`).
    - **Trois formes au Studio** : entrée → app → sortie (nœud `app`, existe) ; entrée → UN
      process → sortie (le nœud `function` du process — affiché, exécution ci-dessus) ; entrée →
      pipeline de l'app → sortie (le diagramme déclaré, chargé à PLAT aujourd'hui ; le nœud
      `pipeline` qui le RÉFÉRENCE sans le recopier, 3.1, laissé à la première session qui en a un
      besoin réel — prévenir la session pipeline avant de toucher `builtin/pipeline.py`).
    - **Le Writer** suit le patron du composer à l'identique : deux process `TRANSFORM` rattachés
      (`write` : consigne + document de référence → le FOND ; `layout` : fond + consigne de forme +
      port `reference_layout` → le HTML), le FOND dans un FICHIER de la card (l'empreinte
      « entrée remplacée » ne suit que des fichiers, comme les révisions et le partage), une
      colonne par port nommée comme lui. Né d'un manifeste : c'est le GÉNÉRATEUR qui doit
      produire `function_specs.py`, les `FunctionSpec` et une glu par process depuis un manifeste
      `pipeline` autoré — `tasks_gen` ne savait qu'une tâche à un process.
    - ✅ **Le générateur sait une app à plusieurs process (2026-10-05, session Writer).** Le
      pipeline se lit par la CLÉ (`codegen/pipeline_decl.py` : corpus, sinon brouillons
      `manifests/app_drafts/{pipelines,functions}/`), jamais par une facette du manifeste `app` ;
      sans pipeline déclaré, tout est rendu comme avant (un process, le cas normal).
      `function_specs_gen` écrit les `FunctionSpec` (label réel `_APP`, lu du paquet) et
      `register_app_pipeline` ; le process « Sortie » commun y est `output_spec`, jamais recopié.
      `tasks_gen` écrit la tâche à `process=` (▶ d'un process, `only=`) et UN trou par process ;
      `models_gen` une colonne `FileField` par sortie déclarée et par port fichier ; `views_gen`
      la route `start_process` (`make_process_start_view`, `reset_outputs`) et le dépôt d'attache
      qui reçoit chaque port SECONDAIRE sous son nom (le principal reste sous `file`) ;
      `templates_gen` câble ces ports dans `addToQueue` (ids lus sur l'onglet de la card v4) ;
      le rôle `codegen` vise un process (`--process`, nom imposé `_process_<tâche>_<process>`,
      contrôles : sorties écrites, `output_ref` rendu, aucune sortie d'un autre process, sorties
      d'amont lues, réglages SURVEILLÉS lus, aucun réglage lu SANS être surveillé — sa sortie ne
      se périmerait pas). Tenu par `tests_codegen_from_scratch.AnAppWithSeveralProcessesIsGeneratedTest`.
      Le rôle a gagné un **tour de RÉPARATION** (`--repair-rounds`, défaut 1) : le modèle relit sa
      proposition et les avertissements, la chaîne rejuge, les deux essais restent dans la sortie
      — et deux contrôles généraux (attribut inexistant d'un module importé : `os.mkstemp` ;
      temporaire hors du dossier cible puis `os.replace`, `EXDEV` sous WSL). **Mesure** : glus de
      `write` et `layout` par Albert (gpt-oss-120b ; qwen3.8 a dépassé 900 s deux fois sur une
      matière de ~50 000 caractères), appliquées par `app_sandbox glue` ; génération réelle sous
      le compte de test : SUCCESS en 22 s (deux lignes, qwen3.5:4b tiré en auto), forme du modèle
      de mise en page reprise sans son texte, puis consigne de forme changée → seul `layout` à
      jouer, ▶ borné en 5 s, fond intact (même fichier), mention demandée présente.
    - ✅ **Les PROCESS COMMUNS se déclarent une fois (2026-10-30, Translator).** Le process
      « Sortie » était une exception écrite par clé dans `function_specs_gen` et `tasks_gen` ; à la
      2ᵉ occurrence (l'« OCR des scans et des images », brique `ocr_process`), elle devient une
      déclaration lue par les deux : `pipeline_decl.COMMON_PROCESSES` — clé → libellé, fabrique de
      déclaration (`spec`, la Sortie : `output_spec`), appel de la glu, et `renders` quand TOUS les
      arguments de la brique sont au manifeste (l'OCR : champ d'entrée de l'élément, sortie
      déclarée du process) : la glu est alors RENDUE par `tasks_gen`, plus laissée au rôle. Mesuré
      avant : trois propositions du rôle sur ce trou recopiaient ou inventaient la brique (moteur
      écrit en dur, attribut inexistant, signatures fausses). La Sortie garde son trou (le domaine
      n'est pas au manifeste), qui nomme désormais la brique depuis la même déclaration. Un process
      commun de plus = une entrée. Tenu par `tests_translator.TranslationIsDeclaredNotWrittenTest`
      et, sur la jumelle régénérée, `TwinTranslatesAScanTest` (dépôt → interrupteur proposé →
      OCR rendu → traduction écrite à la place du scan).
    - 🔎 **Revérification « rien réinventé » (05/10, demande de Fabien), après le commit
      `f98aa625`** — sept écarts, tous corrigés :
      1. `pipeline_decl` lisait `node['kind']`/`node['function']` → `node_kind()`/`function_key()`,
         « les DEUX seuls lecteurs » de la convention (`builtin/pipeline.py:30`, docstring ; `node_kind` `:158`) ; ses dossiers
         viennent de `manifest_export.DOSSIERS` ; la clé du process « Sortie » est importée
         d'`output_process`, plus recopiée ;
      2. `function_specs_gen` recopiait les catégories → dérivées de `FunctionCategory` ; une
         catégorie inconnue devenait `transform` sans un mot → refusée, raison à l'appui ;
      3. **`Param.stales`** (session pipeline, le même jour) : le générateur écrivait des listes
         `watched` complètes, que `tests_process_watched` interdit aux apps réelles. Le brouillon
         déclare `stales` sur ses réglages, le pipeline ne garde que les ports hors schéma,
         `function_specs_gen` retire ce que le schéma déclare (`pipeline_decl.schema_stales`), le
         rôle `codegen` juge l'union (`pipeline_decl.watched_of`) ; la règle de la garde est tenue
         sur le brouillon (`tests_codegen_from_scratch`), la garde réelle écartant les jumelles ;
      4. le relevé des ports de la card vivait DEUX fois (composer, gabarit généré) → brique
         `WamaApp.addToQueue({ports: 'card', portOptions})`, relu à chaque envoi ; chaque port
         reçu sous son nom (`file` en repli pour une dépose `WamaImport`). Mesuré au serveur
         jetable : writer_01 reçoit contenu + mise en page, `composer.add` vert ;
      5. `reference_comprehension._html_text` refaisait `url_ingest.html_to_readable_text` ;
      6. `run_codegen` recalculait le label d'origine d'une jumelle → `sandbox.LABEL_RE` ;
         `app_sandbox` recalculait le nom de la base de test → Django
         (`connection.creation._get_test_db_name`) ;
      7. la palette du Studio montrait les process d'une app non ouverte au compte (et ceux des
         jumelles dev-only) → un process rattaché suit `accessible(user, 'app', spec.app)`
         (`PROFILES_PERMISSIONS §8.9.4`) ; le test qui figeait l'ancien comportement est réécrit.
      Constats périmés corrigés : `WAMA_MANIFEST_SPEC §3.1` (« le Writer, un seul process »),
      `WAMA_LLM` (1ᵉʳ adopteur réel de `reference_field`, lectures `content`/`form`). Restes
      DÉCLARÉS, non soldés : les chemins du corpus écrits en dur dans six modules antérieurs (un
      domicile commun reste à créer) ; le lancement d'un nœud rattaché depuis le Studio n'est
      pas gardé par l'accès de l'app.
      Deux trous de route fermés au passage : une jumelle n'entre plus au corpus (`manifest_export`
      écarte ses fonctions et son pipeline, comme `non_sandbox_apps` pour le kind `app`), et
      `app_sandbox remove` désapplique aussi la base de TEST conservée (une jumelle recréée y
      gardait l'ancien schéma, et les tests d'autres apps tombaient — signalé par une autre session).

#### 10. Pièges relevés — à ne pas refaire

- Poser une chaîne d'étapes À CÔTÉ du moteur commun (4.8).
- Déduire le monde d'un libellé de navigation (`GROUP_TO_WORLD`) : un renommage déplace une app de
  monde en silence.
- Écrire « un nœud = une app » ou « la file = une méta-app à une app » : faux depuis le 09/09.
- Garder trois vocabulaires d'états.
- Traiter une surface (Explorer, Visualizer) comme un process.
- Laisser un geste d'exploration modifier des données sans process déclaré.
- Exiger un process pour exporter (`launch.py`, refus levé le 2026-10-11 — ne pas le rétablir).
- Projeter un schéma de réglages vers un format d'UI propre à une surface (`params_spec` du studio) :
  la projection perd ce que le schéma déclare — bornes, conditions, aides (point 3.3bis).
- Déclarer un nœud intégré à plusieurs endroits, ou depuis le substrat pour le compte d'un monde
  (point 3.3bis, règle 6).
- Appeler « library » le catalogue du studio.
- Qualifier de « pipeline » l'exécution multi-modèles de l'anonymizer : c'est une tâche unique depuis
  le 13/08. *(Précisé le 2026-10-31 : depuis le 2026-10-04 l'app déclare un pipeline Détection →
  Floutage → Sortie, `anonymizer/function_specs.py:70-78` ; la couverture multi-modèles reste
  INTERNE au process `detect` — c'est elle qu'on ne qualifie pas de pipeline.)*

#### 11. Ordre du chantier — et le portage des apps Médias EN PARALLÈLE

| marche | contenu | dépend de |
|---|---|---|
| **P0** ✅ 15/09 | consigner le modèle (cette section) + corriger les consignations (point 12) | — |
| **P1** ✅ 02/10 | déclarer le monde (`world`) et dériver menus/accueil/pages/catalogues — quatre pièces livrées (point 6.1) : déclaration (catalogue ET hors catalogue), journal / calendrier / fonctions, groupage par monde du menu, de l'accueil et de `/apps/`, explorateur de fichiers | — (indépendant, petit) |
| **P2** ✅ 04/10 | vocabulaire d'états commun + `STALE` + brique d'agrégation ; studio et cam_analyzer alignés — *statut posé le 2026-10-31 (mesuré) : six états 17-18/09, agrégation `process_runs.aggregate` 02/10, canvas du Studio à six états (`wama-studio.js:1148`) 03/10, cam_analyzer aligné 04/10 ; restent deux tables déclarées (`reader/js/reader.js:40-41`, `face_analyzer/index.html:205-211`)* | — |
| **P3** 🔄 | moteur commun + ligne d'exécution, **extraits de cam_analyzer** (1er utilisateur : sémantique complète et testée) et de l'exécuteur du studio ; type de nœud `pipeline` ; pipeline sans process accepté — *statut posé le 2026-10-31 : livrés la ligne d'exécution (`ProcessRun`), le moteur multi-process (`process_runs.py`, `process_pipeline.py`, paliers A-C 02/10), les alignements studio / cam_analyzer (03-04/10), le pipeline sans process (11/10) ; restent le type de nœud `pipeline` (`builtin/pipeline.py:40-42`) et le rapatriement des entrées avant modèle/VRAM (`task_skeleton.py` : modèle résolu `:915-923`, `ensure_local_input` après, `:932` — atténué : une entrée par URL est téléchargée dès la création depuis le 2026-10-13, `source_ingest`, commentaire `:928-930`)* | P2 |
| **P4** ✅ 03/10 *(statut posé le 2026-10-31 : les deux pilotes livrés et joués)* | pilote Médias — ✅ **arbitré le 2026-10-02 (Fabien) : le COMPOSER**, YuE2 en deux process (`plan` consigne → partition, `render` partition → audio ; éditer la partition rend le rendu `STALE`). 🔄 **Code livré le 02/10** (point 4, « paliers B et C ») ; génération réelle JOUÉE le soir même sur le moteur (plan → render, puis render seul) — rejouée par le worker en service le 03/10 (dont ▶ du rendu seul). ✅ Le **transcriber** en 4 process livré le 03/10, A/B objectif fait (point 4, bloc « P4, 2ᵉ pilote ») | P3 |
| **P5** ✅ 03/10 | UI de card générée du pipeline ; studio (catalogue repliable, glisser-déposer, pipelines sauvegardés, états communs) — livré en six pièces le 03/10 (point 5 : bande des process, état montré, ▶ / ⚙ / case à cocher par process, gabarit généré, promotion fille ↔ mère, catalogue du studio) | P3 (le renommage et le glisser-déposer : à tout moment) |
| **P6** ✅ 03/10 | les autres apps Médias sur le moteur commun — **remplace** l'adoption du squelette actuel par les apps qui ne l'ont pas. ✅ Les dix apps passent par `run_item_task` ; SEPT déclarent un pipeline et le montrent sur leur card : transcriber (6 process dont `import` et `align`), avatarizer, et les cinq apps du process « Sortie » commun (imager, composer, synthesizer, anonymizer, enhancer) — point 4, bloc « P6 ENGAGÉE ». ~~Restent à un seul process : describer, reader, converter (rien à ne pas rejouer)~~ — *corrigé le 2026-10-31 (mesuré : `register_app_pipeline` dans les dix `function_specs.py`, corpus `manifests/pipelines/*.json`) : DIX déclarent un pipeline (describer, reader, converter le 13/10) ; transcriber à 8 process (`level`, `denoise` le 21/10)* | P4 |
| **P7a** | une forme de réglages, un rendu, une coercition et une déclaration de nœud dans tous les mondes (point 3.3bis) : R1 pont `ParamSpec → Param` + inspecteur du Studio par `WamaParams` — ✅ **2026-10-12** (+ porte commune des refus, porte des outils comprise) ; R2 déclaration unique des nœuds intégrés — ✅ **2026-10-18** (+ R2bis ; `builtin/pipeline.py:126` `register_builtin_node`, `studio/services/builtin_nodes.py`) ; R3 profil Lab au schéma ⏳ ; R4 ⚙ des process de la card Data ⏳ | R1 : — ; R2-R4 : les arbitrages (a)-(c) du point 3.3bis |
| **P7** | Data Analyzer (app-file, monde `data`) : entrées, exports en nœuds de sortie, composition exploratoire, script. 1ʳᵉ marche ✅ 2026-10-11 (`7159838e` : entrée `data_connector`, sortie `data_export`, pipeline sans process) | P3, P5, P7a (R1, R2 ; R4 pour le ⚙ des process) ; décision n°7 pour le seul process « script » (les n°5 et 6 n'étaient pas ouvertes — corrigé le 2026-10-11) |
| **P8** | rôle assistant → manifeste `pipeline` / `dataset` | P3 |

> 📍 **BRIEF DE SESSION DÉDIÉE — état MESURÉ le 2026-10-01** (demande de Fabien : *« l'idée du
> pipeline porté par une card n'est pas encore complètement intégrée dans les apps média […] ça
> ferait 2 chantiers dédiés à lancer »* — l'autre est le chantier SURFACES, `§F3b`).
> - **Fait** : P0 (15/09) ; P2, six pièces (17-18/09 : six états dont `STALE`, alias unifiés,
>   présentation déclarée) — son reste attend P3. Depuis : passes du cam_analyzer ouvertes au
>   studio (`5dcfdea1`), ETA par process du pipeline cam (`df66efae`), capacité `pipeline_stage`
>   (`220db0e8`), card « les ENTRÉES, le volet les RÉGLAGES » (`53c837de`).
> - **Pas commencé** : **P1** — `APP_CATALOG` ne porte aucune clé `world` (mesuré : seuls les
>   manifestes et le calendrier en parlent) ; **P3** — l'exécution par process n'existe que dans
>   le cam_analyzer (`AnalysisPass`, `pass_tracking.py`), le studio garde son exécuteur
>   (`studio/tasks.py`), les apps Médias leur tâche unique (`task_skeleton` pour celles qui l'ont).
>   **Aucune card d'app Médias n'affiche de lignes de process** (P5). La décision n°11 (étapes
>   internes déclarées) reste OUVERTE : la facette écrite le 01/10 a été retirée comme réinvention
>   (point 11 ci-dessus).
> - **Ce que la session doit lire AVANT de proposer** : cette section en entier (vocabulaire,
>   3 couches, décisions ouvertes n°1-11, pièges §10) ; la revérification du 2026-10-01 (table
>   « réinvention / ce qui existait », plus haut dans ce fichier) — quatre mécanismes avaient été
>   réinventés en voulant aller vite sur ce sujet précis.
> - **Candidat pilote apparu le 2026-10-01, à arbitrer par Fabien** : **YuE2 en deux temps** —
>   process `plan` (consigne → partition ABC) puis `render` (partition → audio) ; éditer la
>   partition rend le rendu `STALE`. Deux process au lieu des quatre du transcriber (P4), et le cas
>   d'usage même de `STALE`. Le pipeline vendorisé l'expose déjà (`pipeline.plan()`, `abc=` —
>   `wama/common/backends/vendor/yue/src/yue2/pipeline.py:255-269`). Sa page d'édition relève du
>   chantier SURFACES.
> - **Ordre recommandé** : P1 (petit, indépendant) ; P3 en extrayant cam_analyzer + exécuteur
>   studio (« on RÉUNIT les pièces ») ; puis le pilote (transcriber P4 ou YuE2) ; P5 ensuite.
> - **Mise à jour du 2026-10-02 (session dédiée ouverte)** : **P1 est LIVRÉ** en quatre pièces
>   (point 6.1). La suite est P3, qui attend les décisions n°1-3. Pour l'arbitrage du pilote :
>   le transcriber ET le composer sont sur le squelette commun — le composer depuis `30cd431e`
>   (le jour même, instance « portage » : `compose_task` passe par `run_item_task`,
>   `composer/tasks.py:31` ; la nuance du 15/09 ci-dessous est confirmée par Fabien — une app à
>   un seul process l'adopte sans attendre P3). Un pilote YuE2 n'a donc plus ce préalable.
> - **État au soir du 2026-10-02** : P1 fait ; P3 paliers A, B et C livrés (point 4 : ligne
>   d'exécution, moteur à plusieurs process, pilote composer `plan` → `render`) ; décisions n°1,
>   2, 3, 8, 9 et 11 tranchées. **La prochaine session reprend par** : ~~① la génération YuE2
>   en deux process rejouée PAR le worker en service~~ (✅ jouée le 03/10 à 00:37, point 4) ; ② P5 — la card qui AFFICHE ses process
>   (`AppPipeline.card_state`, lignes `ProcessRun`) ; ③ l'alignement du cam_analyzer et de
>   l'exécuteur du studio sur `ProcessSpec` / `ProcessRun`, à coordonner avec les instances qui y
>   travaillent ; ④ le transcriber en 4 process.
> - **Trois entrées de conception pour P3, relevées le 2026-10-02 par l'instance « portage »** en
>   portant le composer :
>   1. *(vérifié dans le code)* le squelette résout `vram_needed` (`task_skeleton.py:358-365`)
>      puis `model_key` (`:384-391`) AVANT de rapatrier l'entrée (`ensure_local_input`,
>      `:393-397`) *(lignes du 02/10 ; au 2026-10-31 : `run_item_task` `:824`, modèle résolu
>      `:915-923`, `ensure_local_input` `:932-933` — l'ordre reste vrai)*. Pour un process dont le modèle tiré dépend d'une entrée téléchargée (mélodie
>      par URL du composer), l'ordre compte : le moteur commun devra rapatrier les entrées d'un
>      process avant de résoudre son modèle et son besoin en VRAM. Le composer le contourne en
>      comptant une mélodie DÉCLARÉE par URL dans son tirage, sans toucher au squelette.
>   2. *(rapporté, non revérifié ici)* le modèle EN COURS d'un élément resté « auto » n'est
>      lisible nulle part pendant le traitement : la vue de progression estime l'ETA sur le
>      réglage (`auto:…`), donc sur l'a-priori ; l'enhancer a le même trou. C'est ce que porterait
>      la ligne d'exécution (4.1 : process référencé = type + clé + version).
>   3. *(vérifié pour le squelette)* « en cours » est posé par les LANCEURS (`begin_processing`),
>      pas par le squelette, qui ne bascule qu'un élément revenu d'une attente de ressources
>      (`task_skeleton.py:370-375`). Un créateur de `tool_api` qui envoie la tâche seule laisse
>      l'élément `PENDING` pendant son traitement (`compose_music` corrigé ; les autres créateurs
>      ne sont pas relevés). Dans le moteur commun, l'état d'un process est posé par le moteur.

**Le portage des apps Médias continue EN PARALLÈLE** sur tout ce qui ne dépend pas de la façon dont
une tâche s'exécute (classement des critères rouges de la grille au 15/09,
`logs/conformity_report.json`, fonctions de `common/services/conformity_checker.py`) :
- **à faire maintenant** : ~~`card_refresh_common` (10 apps)~~ (10/10 le 22/09), `settings_modal_cycle` (~~8~~ ~~1 au 24/09 : transcriber~~ 10/10 le 26/09), rangée
  d'actions commune (décision 6, avec l'adaptateur d'état du bouton de cycle), défauts du trou #29,
  `_app_scripts.html` (#25), code mort (#27), `model_caps_ui` (3), `model_options_catalog` (4),
  `recursive_import` (2), `user_settings` (2), `detail_spec` (7), lecture front de `during_preview`,
  partie vues de #30 ;
- **à mettre en attente de P3** : `task_skeleton` (7 apps, `conformity_checker.py:1758`),
  `backend_routes` (8, `:1755`), `triad_specs` pour `start`/`get_status` (7 partiels, `:1899`),
  harmonisation des statuts (#6), émission de `during_preview`, partie `tasks_gen` de #30 — le moteur
  commun les redéfinit ; les porter maintenant serait les faire deux fois ;
- **au cas par cas** : `output_naming` et `select_model` de l'anonymizer.

~~⏳~~ ✅ **Nuance confirmée par Fabien le 2026-10-02** (cf. le brief du 01/10 ci-dessus, mise à jour
du 02/10 ; les dix apps sont sur `run_item_task` — statut corrigé le 2026-10-31). **Nuance PROPOSÉE le 15/09, à confirmer par Fabien (coordination avec l'instance « squelette / VRAM »,
commit `5d9e7bdc`)** : l'attente ci-dessus vaut pour les apps dont le traitement a PLUSIEURS étapes
(transcriber, anonymizer, avatarizer, enhancer vidéo) — leur glu sera redécoupée en process. Une app à
**un seul process** (le composer : une seule tâche, `composer/tasks.py:29-30`) peut adopter
`run_item_task` **dès maintenant sans travail perdu**, À CONDITION que le moteur commun garde
`process(item, ctx)` (`task_skeleton.py:14-29`) comme contrat d'un process d'app — ce que la présente
section recommande (4.5 : on RÉUNIT les pièces, on n'en réécrit pas). Même règle pour `vram_needed` :
à déclarer au grain du **process** (4.5, ETA et attente de ressources par process), ce qui coïncide
avec l'app tant qu'elle n'a qu'un process. ✅ **2026-10-14** : l'attente, la déclaration au
gouverneur et la file sont au grain du process (4.5, bloc du même jour) ; le besoin se dérive du
modèle de la card quand l'app n'en déclare pas.

#### 12. Consignations corrigées ou précisées le 2026-09-15 (elles renvoient ici)

Cette route (§0, F5, F8, §10.4, §11 #6 et #32-#35) ; `WAMA_MANIFEST_ARCHITECTURE §8` ;
`WAMA_MANIFEST_SPEC` (kind `pipeline`, statuts, composition, §7.5) ; `STUDIO_VISION` ;
`WAMA_DATA_WORLD` (§7, §9bis, §11.8, table de compatibilité et plan de convergence) ;
`WAMA_DATA_FUNCTION_CARDS` ; `WAMA_VISION_COMPLET` (§2.4, §4, §6.1, §8, §10.1) ; `MODES_QUEUE_UX`
(§5bis, §6) ; `CARD_DESIGN §11.8` ; `ROADMAP` (§9.2.bis, §15, reprise) ; `PROJECT_STATUS` ;
`AGENTS.md` (table des domaines) ; en-têtes de code (`wama_data/modules.py`,
`common/manifests/builtin/pipeline.py`, `studio/tasks.py`, `studio/views.py`,
`studio/services/launch.py`, `wama-studio.js`, `studio/models.py`, `common/utils/task_skeleton.py`,
`cam_analyzer/utils/pass_tracking.py`, `cam_analyzer/models.py`) ; notes mémoire.

#### 13. Le QUAND — actions programmées, placement, plages réservées (plan ACTÉ le 2026-09-28)

> Demande de Fabien (2026-09-28) : un calendrier général à WAMA pour planifier tâches et process
> inter-mondes, *« comme dans l'idée du gouverneur […] mais appliqué au temps et à la
> planification »*, et qui puisse un jour programmer l'envoi de mails ou de posts. La **VUE**
> (projection de ce qui existe, étape 1 livrée le 28/09) vit à `WAMA_MEMORY §9bis.1`. Ce point porte
> ce qui relève de l'EXÉCUTION : **quand** une instance de pipeline part. Le gouverneur actuel
> décide **si** un process peut partir maintenant ; ce point décide **quand** il part.

> ✅ **Étape 3 LIVRÉE le 2026-09-28** (`common/services/scheduled_actions.py`, modèles
> `ScheduledAction` + `CalendarFeed`, migration additive `common/0016`). Arbitrage de Fabien sur la
> surface : **« Programmer… » vit dans le menu de card** (clic droit et « … »), pas sur le ▶, qui garde
> UNE action ; le ▶ lance maintenant et **annule la programmation sans confirmation**. Détail et
> gardes : 13.7 ci-dessous.
>
> ✅ **L'ASSISTANT passe par la même porte depuis le 2026-11-18** (13.1 le promettait, aucun outil ne
> le faisait) : `schedule_items`, `reschedule_action`, `cancel_scheduled_action` postent les vues
> `common:schedule_*`, avec le schéma de 13.7 déclaré sur eux (`tool_api.tool_schema`) ; le
> calendrier lu par l'assistant rend le `schedule_id`. ⏳ Reste de 13.1 et 13.5 : programmer autre
> chose qu'un `start_<app>` (`run_studio_pipeline`, une récurrence) — `scheduled_actions.target_of`
> ne prend encore que le lancement d'une card. Détail : `WAMA_HARNESS §9`, « Plan du 2026-11-18 », D1.

**13.1 La seule table neuve : `ScheduledAction`** (étape 3, ✅). Tout le reste du calendrier dérive.
- `user` + `ScopedVisibility` (un planning de projet ou d'équipe se partage comme le reste) ;
- **le QUOI = un nom d'outil `tool_api` + ses arguments** (`start_transcriber`, `run_studio_pipeline`,
  plus tard `send_mail`, `post_to_<canal>`). La programmation **n'embarque aucun code de lancement** :
  elle passe par la triade `add/start/status` (`tool_api.tool_role`), donc par les MÊMES contrôles
  d'accès que l'assistant (`app_id_for_tool`) — une seule porte d'entrée pour la main, l'assistant et
  l'horloge ;
- **le QUAND** : `run_at` ou une récurrence `rrule` (RFC 5545, `dateutil`), et une fenêtre
  `not_before` / `deadline` ;
- **`placement` ∈ `manual | asap | off_peak`** (+ `auto`, par défaut depuis l'étape 4 du 2026-09-28 —
  `scheduled_actions.py:77`, `PLACEMENT_AUTO`) — le motif « auto + curseur + manuel », jamais un faux
  choix ;
- **les réglages se lisent AU LANCEMENT** (décision de Fabien, 28/09) : la card reste éditable
  jusque-là ; programmer n'en fige pas une photo.

**13.2 Le distributeur.** UNE entrée beat `common.dispatch_due_actions` (toutes les 60 s, queue
`default`) appelle l'outil au nom de l'utilisateur ; ensuite la card vit sa vie ordinaire (`PENDING`,
`AWAITING_RESOURCES` si la VRAM manque — le gouverneur reste seul juge de l'admission). On garde le
`PersistentScheduler` : pas de bascule vers `DatabaseScheduler`, pas de deuxième ordonnanceur (le
verdict déjà rendu pour Letta et Hermes, `WAMA_MEMORY §9`, vaut ici aussi : un 2ᵉ ordonnanceur à
côté du `resource_governor` est un corps étranger).

**13.3 Les PLAGES RÉSERVÉES** (✅ posées le 28/09). Une entrée beat peut déclarer les ressources
qu'elle retient (`calendar.BEAT_WINDOWS[...]['reserves']`) ; sa durée réservée est MESURÉE sur ses
exécutions quand une mesure existe. Aujourd'hui : les deux campagnes nocturnes (cohérence : `cpu` ;
fonctionnelle : `gpu`, `cpu`). **Règles pour les étapes 3-4** : le placement automatique n'entre
jamais dans une plage réservée ; une programmation manuelle qui y tombe est **signalée** et propose
la fin de la plage — décision de Fabien : les tests nocturnes ne se partagent pas, une tâche
superposée les rallonge et fausse leurs durées. `calendar.reserved_windows()` et
`calendar.reserved_window_conflicts()` sont les deux lectures que le placement consommera.

**13.4 Le placement automatique — le « gouverneur du temps »** (étape 4, ~~⏳~~ ✅ 2026-09-28 — cf. 13.8 ; statut corrigé le 2026-10-31). Il choisit un créneau
à partir de ce qui est déjà mesuré : durée prévue (`eta_estimator`, `ModelRuntimeStat`), empreinte
VRAM mesurée et `fits_alone`, plages réservées, et activité habituelle des utilisateurs (histogramme
de `RunOutcome`). ⚠ **Il ne réserve pas la VRAM à l'avance** : l'admission reste celle du
gouverneur au moment du départ — une réservation temporelle de VRAM serait une seconde vérité qui
divergerait de la mesure.

**13.5 Ce qui en découle sans code propre.** Mails et posts = des outils `tool_api` ; dès qu'ils
existent ils sont programmables. Une relance périodique d'un pipeline = une `ScheduledAction`
récurrente sur `run_studio_pipeline`. L'abonnement `.ics` (jeton révocable) s'appuie sur la même
migration que l'étape 3.

**13.6 Dépendances.** L'historique complet des exécutions sur le calendrier attend la ligne
d'exécution par process (4.1, moteur P3) ; tout le reste est indépendant de P3.

**13.7 Ce que l'étape 3 a posé (2026-09-28) — et comment elle reste schéma-driven.**
- **UN schéma, trois surfaces** (demande de Fabien : *« on le fait bien schéma-driven »*). Les deux
  champs de la programmation — `when` (placement, choix LUS du modèle) et `at` (date et heure) — sont
  déclarés une fois (`scheduled_actions.schedule_params`, des `param_schema.Param`). La fenêtre est
  RENDUE par `WamaParams.render` (nouveau type générique `datetime`, posé par `registerRenderer`),
  l'API les lit par `read_schedule` (bornes de choix = `invalid_choice_values`, la brique
  d'`execute_tool`), et le FICHIER BATCH les porte comme options de ligne.
- **Le fichier batch programme ses lignes** (remarque de Fabien) : `--when off_peak`,
  `--at 2026-10-01T22:00`, ou les colonnes `when` / `at` d'un CSV (`BATCH_FORMAT.md §Programmer une
  ligne`). **Aucune ligne par app** : le middleware des gestes reconnaît la création d'un lot par son
  CONTRAT DE DONNÉES — un POST qui envoie `batch_file` et rend `batch_id` (mesuré : onze apps, quatre
  noms de route) —, relit le fichier archivé et les éléments DANS L'ORDRE DES LIGNES
  (`batch_common.batch_elements`). ⚠ Si l'app a écarté des lignes, l'alignement n'est plus sûr : rien
  n'est programmé et l'utilisateur est notifié (viser le mauvais élément serait pire). Le gabarit de
  fichier batch de chaque app documente ces options d'office (`build_batch_template`, lu au schéma).
- **L'outil** est dérivé une fois (`start_tool_for`) — par la file (`queue_dnd_attrs` émet
  `data-schedule-url`/`-tool`, jamais pour une jumelle de bac à sable) et par le fichier batch. Son
  argument d'identifiant vient de sa signature (`tool_api.primary_arg_name`).
- **Le distributeur** (`dispatch_due`, entrée beat `dispatch-scheduled-actions`, 60 s) verrouille les
  lignes dues et les marque AVANT tout appel (jamais deux lancements), passe par `execute_tool` au nom
  de l'utilisateur, **ne relance jamais un élément lancé à la main depuis** (`skipped` — filet des
  routes que le middleware ne reconnaît pas : lots, file audio), notifie un échec DANS WAMA, et
  reprogramme une récurrence (`rrule`, RFC 5545 — le champ existe, l'interface ne l'offre pas encore).
- **Surfaces** : entrée « Programmer… » / « Programmer (N)… » / « Programmer le lot… » du menu commun ;
  pastille « Programmé · … » (Modifier, Annuler) posée dans la section État par `wama-schedule.js`
  (observateur de mutations : elle suit les cards redessinées) ; couche **Programmé** du calendrier ;
  abonnement `.ics` à jeton régénérable (`CalendarFeed` — régénérer révoque).
- Gardes : `tests_scheduled_actions` (30, dont le vrai `batch_create` du describer ; contre-épreuve :
  branchement batch neutralisé → rouge).
- ⏳ Reste : ~~étape 4 (placement MESURÉ sur l'activité au lieu des heures creuses déclarées)~~
  (✅ 2026-09-28, 13.8 ; `scheduled_actions.py:288`, `quiet_hours` `:171`) ; la
  récurrence à l'interface ; les mails et posts quand leurs outils existeront.

**13.8 Étape 4 (2026-09-28) — la FILE GLOBALE : placer d'après elle, et dire où en est chaque tâche.**
Demande de Fabien : *programmer automatiquement en fonction de la file globale de WAMA, et que
l'utilisateur puisse savoir où en est sa tâche*. Brique `common/services/global_queue.py`.
- **La file se LIT, elle ne se devine pas** : ce qui tourne au gouverneur (`running_tasks`, départ
  horodaté par le squelette) ; ce qui attend dans les listes du broker, dans l'ORDRE de consommation
  (un palier de priorité après l'autre, `priority_steps`/`sep` des settings ; dans un palier, le plus
  ancien d'abord). Message → élément par son `task_id`.
- **Heures prévues = somme de durées MESURÉES** : la file GPU est SÉRIELLE (`--pool=solo`,
  `scripts/wama_services.sh:87`) ; durée typique = médiane des `processing_seconds` récents du même
  modèle ; ce qui tourne finit au débit observé ; ~~une campagne nocturne dure sa plage réservée~~
  *(plus vrai depuis le 2026-10-13 : la campagne a quitté la file `gpu` pour sa file `nightly`, et
  `_system_task_seconds` rend la durée déclarée — sa plage reste celle du calendrier)*.
- **Confidentialité** : la PLACE et la DURÉE des traitements des autres, jamais leur titre.
- **Placement `auto`** (nouveau, par défaut dans la fenêtre — le schéma le déclare, la fenêtre,
  l'API et le fichier batch le reçoivent sans autre changement) : pas avant que la carte se libère ;
  une tâche LONGUE (≥ 30 min typiques) part en heures creuses ; et **aucune tâche ne DÉBORDE sur une
  plage réservée, sa durée entière comprise** (l'étape 3 ne regardait que l'heure de départ — le
  manuel aussi est refusé s'il déborde).
- **Heures creuses MESURÉES** sur l'activité des VRAIS utilisateurs (`TEST_USERNAMES` exclus : ils
  travaillent la nuit par construction) — gestes `RunOutcome` + dépôts d'éléments — ; une heure est
  creuse à ≤ 10 % de l'heure la plus chargée. ⚠ Mesuré le 2026-09-28 : 48 gestes et 29 dépôts réels
  en 60 jours, sous le seuil de 100 → **repli déclaré (22 h – 07 h)**, et la fenêtre le DIT. La mesure
  prendra le relais d'elle-même avec l'usage.
- **Où en est ma tâche** : pastille « ⏳ En file · N tâches avant · début ~… · fin ~… » sur la card
  (relue toutes les 15 s tant qu'un élément attend) ; au calendrier, l'élément à son heure PRÉVUE et
  les traitements des autres en blocs anonymes « GPU occupé » (couche de l'instance).
- Gardes : `tests_global_queue` (15 ; contre-épreuves : comptes de test réintégrés → rouge, durée
  ignorée face aux plages → rouge).
- ⚠ **2026-10-13 — « la file se LIT » ne lisait que deux endroits sur trois.** Une campagne de tests
  RE-LIVRÉE (plus longue que les 6 h de visibilité) a occupé le worker GPU tout un après-midi sans
  être déclarée au gouverneur : la pastille d'un OCR disait « 3 tâches avant » et une heure fausse,
  et l'assistant lisait « RUNNING, 0 % ». La file lit désormais aussi ce que le worker TIENT
  (`held_messages`, table `unacked`) — MESURÉ sur un worker jetable : en pool `solo` la tâche en
  cours y reste jusqu'à sa fin, et au repos un message à échéance (report « faute de VRAM ») y est
  tenu hors des listes. En cours non déclaré → compté (nommé s'il est système) ; orphelin d'un worker
  mort → écarté (délivré avant le démarrage noté au `worker_ready`) ; différé → placé à son échéance,
  devant la liste dès qu'elle est atteinte. **Quatrième lecteur** : l'API de l'assistant
  (`place_of` → `queue` dans `get_<app>_status` et `get_item_detail`), la même ligne que la
  pastille. Détail et restes : `WAMA_LLM.md` §« 2026-10-13 — les tests bloquent-ils ma tâche ? ».
  Gardes : `tests_global_queue` (+21 ; six contre-épreuves par mutation, rouges).
- ✅ **2026-10-14 — la file ne compte plus une conversion CPU comme une tâche GPU.** Le reste
  « tâches déclarées au gouverneur hors file GPU (converter) » du 13/10 venait de la déclaration
  au grain de la CARD : depuis que le gouverneur est au grain du process (point 4.5, bloc du même
  jour), seul un process GPU se déclare — et il se joue sur la file GPU.
- ✅ **Relevés en chemin, TRAITÉS le même soir (GO de Fabien)** : (1) `settings.py` réaffectait
  `CELERY_BROKER_TRANSPORT_OPTIONS` depuis `8360b3e2` (29/07) et PERDAIT le `visibility_timeout` de
  6 h — redélivrance au défaut Redis d'une heure, sous la durée de la suite nocturne GPU : le bloc
  des priorités FUSIONNE désormais, garde `tests_calendar.BrokerTransportOptionsTest` (le délai doit
  dépasser la plus longue plage réservée ; contre-épreuve : réaffectation → rouge) ; effectif au
  redémarrage des workers. (2) Le Redis que joint `venv_win` (Redis 5 pour Windows, distinct de celui
  de WSL où tournent les workers) portait **446 messages `gpu`** jamais consommés (444
  `synthesize_voice`, 2 `compose_task`) : listes `gpu*` vidées, contenu SAUVEGARDÉ avant. ⚠ Le même
  Redis porte encore 1 399 messages `default` et 27 `celery`, NON touchés.
  *(Vidés à leur tour le 28/09 au soir, puis 18 restes le 29/09 ; depuis `02e7b540` et `84fa80f7`,
  un processus Windows n'y écrit plus ni tâche ni cache.)*

**13.9 LA RÉPÉTITION — tranchée le 2026-09-30 (Fabien) : pas d'interface de répétition sur les
cards.** Le champ `rrule` et sa reprogrammation (`dispatch_due`) existent depuis l'étape 3 ; il
manquait l'interface, et d'abord la question : *que veut dire répéter ?* Réponse, cas par cas :
- **Une card** : une occurrence relance la MÊME card sur la MÊME entrée, et réécrit sa sortie —
  sans intérêt si rien n'a changé. Programmer une fois suffit (les fichiers batch le permettent déjà,
  `--when` / `--at`).
- **Une publication** (réseaux sociaux du labo : un texte + un PDF ou une image) : elle change à
  chaque fois — c'est une SUITE de publications, pas une répétition. Même auto-générée, elle passe
  par une **validation humaine** : brouillon → validation → programmation ponctuelle, quand l'outil
  de publication existera (13.5).
- **Les réunions, visios** : là, la répétition a du sens — mais c'est un RENDEZ-VOUS, pas une tâche.
  Une future couche « agenda » du calendrier, éventuellement reliée au transcriber (enregistrer puis
  transcrire). ⏳ **Pas prioritaire** : *« on a déjà plein d'outils pour ça »*, et beaucoup à faire
  avant.
- **L'évaluation des modèles** (le cas principal) : on ne refait pas deux fois le même test, on
  réévalue **ce qui a changé** — nouveau modèle intégré, nouveau corpus. Ce n'est pas une récurrence
  mais une mise à jour : la rythmique existe déjà (la campagne nocturne), il lui manque de ne
  recalculer que les cases PÉRIMÉES (`STALE`, §10.6). Domicile : `WAMA_QUALITE.md` P4.
Donc : le champ `rrule` reste en base, sans interface, pour l'agenda futur ; aucune garde ni code
de répétition n'est ajouté pour les cards.

---

### §10.7 — LE TEMPS ET L'IMBRICATION, COMMUNS À TOUS LES MONDES : axe, marques, pistes, familles (réflexion du 2026-11-24 — décisions prises puis RÉVISÉES le soir même : lire 10.7.12 ; marche 1 livrée)

> 📜 **Demande de Fabien (23 et 24/11)**, après la livraison de la famille d'une card
> (`MODES_QUEUE_UX §5quater`) : *« approfondir la réflexion sur l'imbrication des cards mères/filles
> et l'alignement vidéo »* — un film, ses séquences, ses plans ; ce que chaque card porte ; une page
> de montage simplifiée ; *« aligner tout le fonctionnement temporel de WAMA : ligne de temps,
> marqueurs temporels (événements/segments) »* ; la notion de **fragment** ; le découpage
> phrases/mots du Transcriber, *« qui horodate déjà ses données »* ; les segments de données sous une
> card `.wdat` ; *« peut-on envisager que le Segmenter soit universel et uniforme dans tout WAMA
> média/data/lab »*.
>
> Cette section est le DOMICILE de cette réflexion, comme `§10.6` l'est du pipeline : les docs
> Data, Studio, file et vision y renvoient. Elle dit ce qui EXISTE (mesuré), ce que font les outils
> comparables (sourcé), une PROPOSITION, l'avis du concile et sa lecture, puis les décisions à
> prendre. ✅ Les décisions D1 à D14 (10.7.7) sont validées par Fabien le 2026-11-24, puis RÉVISÉES
> par lui le soir même après relecture : **10.7.12 dit ce qui remplace quoi, et prime sur 10.7.3 et
> 10.7.7 là où ils diffèrent.** ⚠ Seuls sont construits 10.7.8 (le rangement) et la marche 1 (le
> lecteur de marques, 10.7.6).

#### 10.7.1 Ce qui existe déjà — mesuré

| brique | ce qu'elle porte | où |
|---|---|---|
| **l'axe** | UNE horloge, indépendante ; médias et vues la SUIVENT, chacun avec un décalage | `wama-axis.js` (`ROUTE §F3b`) |
| **la famille** | une card + LE LOT de ses cards dérivées, rangé sous elle ; le lien n'a pas de profondeur | `derived_cards.family_lot`, `batch_common.nest_derived_lots` |
| **variation / composition** | la variation est le LOT (N modèles sur un audio), la composition est le lien `derived_from` | `MODES_QUEUE_UX §5quater` (décision du 23/11) |
| **deux primitives de marque** (monde Data) | l'ÉVÉNEMENT (`time`) et le SEGMENT (`start`, `end`, `end = None` = segment OUVERT), origine tracée | `common/catalog/data_types.py:16,42` ; `wama_data/core/segmentation.py:26,31` |
| **le Segmenter** | fonctions pures sur ces tables : autour d'une ancre, jonction de deux flux, condition avec hystérésis, « présent dans », chevauchement, marges, appariement, filtre, codage (humain ou modèle, `replay`) | `WAMA_DATA_WORLD §9ter`, `§11.9` |
| **la hiérarchie Data** | projet → expérimentation → participant → essai (un `.wdat` = une CARD) → événements / situations (des TABLES dans le fichier) | `WAMA_DATA_WORLD §11.6`, `§11.8` |

⭐ **L'unification est déjà ÉCRITE, pas encore FAITE.** `data_types.py:20-26` dit du type
`SEGMENTS` : *« le Transcriber manipule des segments (début, fin, texte, locuteur) […] Une
transcription EST donc une collection de segments au sens de ce type : le même outillage
(segmenter, calculer par segment, exporter par segment) s'applique sans traduction. »* Mesuré le
24/11 : la traduction manque. Le Transcriber écrit `start_time` / `end_time`
(`transcriber/models.py:255-256`), ses mots `start` / `end` avec la provenance du minutage
(`timing` : exact, aligné, estimé, interpolé) ; le monde Data lit `start` / `end` et ne connaît
aucun `start_time`.

**Relevé des graphies** (balayage du 24/11 sur les trois mondes — une liste par motif : elle
oriente, chaque ligne se relit avant d'être portée) :

| monde | objet | début / fin / instant | unité |
|---|---|---|---|
| Data | segment, événement | `start`, `end` (`None` = ouvert) / `time` | secondes |
| Data | conteneur `.trip` (hérité) | `startTimecode`, `endTimecode` / `timecode` | secondes |
| Médias | Transcriber — phrase | `start_time`, `end_time` | secondes |
| Médias | Transcriber — mot | `start`, `end`, `timing` | secondes |
| Médias | Composer — sections, paroles minutées | `start`, `end` | secondes |
| Médias | Composer — repères de partition | paires (temps écrit en ms, temps audio en s) | ms ↔ s |
| Médias | détections (anonymizer, vues) | `i` (indice d'image) | images |
| Médias | Describer — légendes de vidéo | `frame`, `time` | image, secondes |
| Lab | cam_analyzer — fenêtres, conflits, segments | `t_enter`/`t_exit`, `t_start`/`t_end`, `start_time`/`end_time` | secondes |
| Lab | traces, images analysées | `ts`, `timestamp` + `frame_number` | secondes + images |
| commun | bandes de la ligne de temps | `start`, `end` (`null` = jusqu'à la tête de lecture) | secondes |

Neuf façons d'écrire « début », sept « fin », douze « instant ». Les SECONDES sont presque
partout ; restent les indices d'image (détections), les millisecondes écrites d'une partition, les
échantillons (détection de parole). La brique de règles de segments (`wama-segments.js`) ne parle
que `start_time` / `end_time` ; aucune app ne coupe ni ne rogne un média aujourd'hui (aucun point
d'entrée / de sortie trouvé) ; le Studio n'a rien de temporel ; **aucun objet temporel ne s'appelle
« fragment »** (le mot désigne un morceau de document du RAG et des bouts de trajectoire).

#### 10.7.2 Ce que font les outils comparables — sourcé (recherche web du 24/11)

**Montage.** Partout DEUX repères distincts : la coupe sur la source (entrée / sortie), et la
place dans le parent. Le média n'est jamais modifié.

| outil | hiérarchie | la place d'un élément | vide, transition |
|---|---|---|---|
| OpenTimelineIO | Timeline → Stack (en parallèle) → Track (en série) → Clip ; une composition imbriquée « se comporte comme un clip » | DÉRIVÉE de l'ordre et des durées (`range_in_parent()`) ; la coupe est `source_range` | un objet `Gap` ; une `Transition` ENTRE deux clips, qui consomme la matière au-delà de la coupe |
| FCPXML | projet → séquence → `spine` ; clip composé par référence | l'ordre ET un `offset` stockés | `gap` ; transition dans le fil |
| CMX3600 (EDL) | à plat | des temps explicites seulement | aucune imbrication |
| suivi de production (ShotGrid) | Projet → Séquence → Plan → Version | le PLAN (identité stable), la VERSION (un rendu) et l'ÉLÉMENT DE MONTAGE (sa place dans un montage) sont trois objets | — |

**Outils de film par IA** (LTX Studio, Google Flow, MovieAgent, VideoDirectorGPT…) : tous suivent
scénario → scènes → plans → image clé → vidéo ; le projet porte le style, le format et la
distribution, la scène le lieu et la lumière, le plan la consigne, le cadrage, la durée ; un plan
peut surcharger. Le plus proche de WAMA est ComfyUI-Spool (un clip = la recette de génération + ses
prises, une seule prise « jouée », export OpenTimelineIO) — une ligne de temps à plat, sans
imbrication. ComfyUI n'a pas de ligne de temps native ; n8n n'a ni temps ni imbrication d'éléments.

**Annotation.** Point ou intervalle partout ; trois écritures (deux types de piste, deux types
d'événement, ou un seul type à durée nulle).

| outil | ce qu'il apporte |
|---|---|
| ELAN | des PISTES typées par leur rapport au parent : « Time Subdivision » (les enfants couvrent le parent, sans trou), « Included In » (dans les bornes du parent, trous permis), et des types symboliques ; imbrication récursive ; des séries liées ; un extrait de média par annotation |
| BORIS | événement ponctuel / événement d'état, fin possible non appariée ; sujets, modificateurs, exclusion mutuelle ; jusqu'à 8 lecteurs avec décalage ; ni piste ni imbrication |
| Praat | pistes d'intervalles et pistes de points, indépendantes |
| NWB (neurosciences) | `TimeIntervals` ; une extension hiérarchise phrases > mots > syllabes > phonèmes |
| normes | IIIF (une structure imbriquée de plages d'un média), WebVTT (chapitres : imbriqués ou disjoints), MPEG-7 (décomposition temporelle récursive, drapeaux `gap` / `overlap`) |

**Montage par le texte** (Descript, Premiere) : la transcription pilote la coupe. Un mot retiré
connaît quatre sorts : supprimé, remplacé par un vide de même durée, IGNORÉ (barré, réversible, non
destructif), ou retiré du texte seul.

**Ce que personne ne fait** (cherché, non trouvé) : un même objet qui soit à la fois un lot de
traitements et un clip dans la ligne de temps de son parent, avec imbrication ; un modèle temporel
commun aux plans et aux mots d'une transcription dans un format ouvert ; une segmentation unique
partagée par un média, une série temporelle et une analyse vidéo, dont les segments sont des
éléments d'une file de traitement ; **un type « fragment » défini par sa brièveté** — partout, une
plage à écarter est un RÔLE (un préfixe `bad`, une table des temps invalides), jamais un type.

#### 10.7.3 La proposition

**① Un seul mécanisme d'imbrication : une card porte le lot de ses parties.** À la question *« une
séquence est-elle une card mère de lot de plans, ou une card qui porte un lot de plans ? »* : depuis
le 23/11 c'est la même chose, et c'est la seconde formule qui est juste. Film, séquence et plan
sont trois CARDS, à trois profondeurs de la même relation de composition. Pas de « lot-film » :
un lot n'a ni résultat, ni pipeline, ni page d'édition ; une card les a — et un film a un résultat
(le film monté), un pipeline (scénario → découpage → storyboard → plans → assemblage), une page
(le montage). Les PRISES d'un plan (N essais de génération) sont les résultats multiples de sa
card, un seul retenu — pas un étage de plus.

**② Posséder n'est pas référencer.** Une card a UN parent (la file et l'héritage restent un arbre).
Un plan repris dans deux séquences ou deux montages n'a pas deux parents : c'est la distinction
plan / version / élément de montage du suivi de production. Première marche : la copie de card
(elle existe). Une RÉFÉRENCE (une place dans un autre parent, vers la même card) viendra si l'usage
le demande.

**③ Une famille déclare sa loi d'agencement.** EN PARALLÈLE : les pistes d'un morceau, toutes sur
la durée du parent — c'est la famille d'aujourd'hui, et la card source sait déjà les recomposer
(refusion, mixage). EN SÉRIE : les plans d'une séquence, l'un après l'autre. C'est la distinction
Stack / Track d'OpenTimelineIO. En série :
- **l'ordre des cards EST l'ordre du montage** — réordonner dans la file ou sur la page de montage
  est le même geste sur la même donnée (une représentation, deux éditeurs) ;
- **la place d'une partie sur l'axe du parent se DÉRIVE** (somme des durées précédentes, moins les
  transitions) : elle ne se stocke pas. Aux *« événements début/fin »* qu'une séquence devrait
  porter, la réponse est donc : elle porte sa DURÉE et ses coupes ; ses bornes dans le film se
  calculent, et se LISENT comme une piste de segments du parent (« la piste des parties ») — sur
  laquelle tout l'outillage des segments s'applique ;
- **un vide est un objet** (une partie « vide » de durée propre), jamais un trou dans l'ordre ;
- **une transition vit à la JONCTION** de deux parties (type, durée) et consomme la matière
  au-delà de leur coupe ;
- **deux durées, à ne pas confondre** (réserve du concile) : la durée PROPRE d'une partie, et celle
  qu'elle OCCUPE dans le parent (un plan ralenti occupe plus que sa matière).

**④ Ce que porte chaque étage.**

| étage | porte | hérite / n'hérite pas |
|---|---|---|
| film | scénario, « bible » (style, personnages, décors — `STUDIO_VISION §2bis`), format commun (résolution, cadence, rapport d'image, son), génériques (des séquences d'un rôle donné), liste des décisions de montage, bande son | — |
| séquence | lieu, moment, résumé, personnages présents, raccords, transition de sortie | hérite le format et la bible ; peut surcharger, de façon VISIBLE |
| plan | consigne, cadrage, mouvement, durée visée, images clés d'entrée et de sortie, références à la bible, son propre au plan, coupe de début et de fin (non destructive), prise retenue | n'hérite JAMAIS les réglages d'exécution (modèle, graine) ; un plan d'un autre format se cadre, il ne s'écrase pas |

L'héritage porte l'INTENTION (style, format, bible), pas l'exécution. La surcharge des réglages
d'un pipeline imbriqué a déjà sa règle (`§10.6`, point 3.1) : elle s'applique telle quelle.

**⑤ Un vocabulaire temporel pour les trois mondes** — celui du monde Data, qui l'a déjà :

| mot | ce que c'est | existe sous la forme |
|---|---|---|
| **axe** | la base de temps d'une card qui a une durée | `wama-axis.js` ; le temps d'un essai |
| **placement** | la place d'un axe enfant dans l'axe du parent : décalage, vitesse, ou repères par morceaux | le décalage d'un suiveur de l'axe, d'une vidéo dans un `.wdat` ; les repères d'une partition |
| **événement** | un instant | `EVENTS` |
| **segment** | un intervalle, fin éventuellement ouverte | `SEGMENTS` |
| *(plage)* | PAS un concept de plus : les deux bornes d'un segment. Le mot sert ici pour « la plage qu'une partie couvre dans son parent » et pour le type natif de PostgreSQL ; l'objet, lui, s'appelle toujours un segment | — |
| **piste** | un ensemble nommé de marques de même niveau sur un axe | une table d'un `.wdat` ; les phrases, les mots d'une transcription |
| **piste parente** | une piste déclare son parent et sa contrainte : PARTITION (sans trou : plans d'une séquence) ou INCLUSION (trous permis : mots d'une phrase) | `within()` (« présent dans ») ; les deux types de piste d'ELAN |

Mot, phrase, tour de parole, plan, séquence, mesure, situation, état, zone à flouter : des RÔLES
de segment, déclarés — la règle de `data_types.py:28-34` (« un seul type, plusieurs producteurs,
plusieurs libellés »), étendue.

**⑥ Le fragment n'est pas une troisième primitive.** Réponse à *« faut-il ajouter la notion de
fragment ? »* : non comme TYPE, oui comme GESTE. Un type défini par la brièveté n'existe nulle
part, et un seuil ferait un mauvais type. Ce que Fabien décrit — retirer un bout de segment — est
un segment d'une piste de **décisions de montage**, enfant du segment qu'il entame, qui porte une
ACTION : retirer (le reste se resserre), remplacer par un vide de même durée, ignorer à la lecture
(réversible). La source n'est jamais modifiée ; le rendu applique la piste ; la piste se versionne.
C'est la liste de décisions du montage et le mot barré du montage par le texte, en un seul objet,
pour un film comme pour une transcription (retirer des hésitations) ou un essai (écarter une plage
de signal invalide). Le MOT « fragment » peut rester celui de l'écran. ⚠ Précision du concile,
retenue : rogner le DÉBUT ou la FIN d'un plan déplace ses bornes de coupe (repère de la source), ce
n'est pas une décision posée à l'intérieur — même geste à l'écran, deux données.

**⑦ Segment-ligne ou segment-card.** Un segment est par défaut une LIGNE d'une piste (vingt mille
mots pour deux heures de parole, des centaines de situations par essai). Il devient une CARD
dérivée quand il doit porter son PROPRE traitement — pipeline, réglages, résultat, état, versions :
un plan à générer, une piste, un extrait à retranscrire avec un autre modèle, une situation à
analyser à part. La card dérivée garde le lien vers sa source et la PLAGE qu'elle en couvre ; pour
une donnée c'est une VUE (source + plage), jamais une copie (« les données transitent »). La
promotion est un geste EXPLICITE et réversible, pas l'effet de bord d'un lancement.
Sous une card `.wdat` : non pas une card par segment, mais une entrée par PISTE (« Situations 0_15
— 69 segments »), dépliable — la réponse à *« faut-il que les segments de données apparaissent
imbriqués sous une card de base de données »*. Les calculs par segment n'ont pas besoin de cards
(`calc_per_segment` travaille déjà ligne à ligne).

**⑧ Le Transcriber.** Ses phrases et ses mots sont deux pistes, la seconde enfant de la première
par INCLUSION ; ses tours de parole une troisième ; `timing` est l'ORIGINE de la marque (entendu,
aligné, estimé, interpolé), comme `origin` / `coder` côté Data ; scinder et fusionner (page de
correction) sont des opérations de piste. L'alignement des noms se fait par un LECTEUR qui rend les
pistes d'une card sous les noms communs, sans toucher au stockage (frontière des données : ce qui
est stocké reste) ; une migration ne viendrait qu'ensuite, par décision.

**⑨ Le Segmenter, universel par son MODÈLE, pas par ses producteurs.**

| commun aux trois mondes | propre à un monde |
|---|---|
| le modèle de marques (événement, segment, piste, parenté) | les PRODUCTEURS : conditions sur signaux (Data) ; reconnaissance de parole → phrases et mots, diarisation → tours, changement de plan, temps et mesures, activité d'une piste (Médias) ; détections → interactions (Lab) |
| les opérations d'ensemble (présent dans, chevauchement, marges, appariement, filtre) | les VUES : signaux, onde, partition, vidéo, trajectoire |
| le codage, manuel ou par modèle (`replay`) | |
| la page d'édition temporelle : axe, transport, N vues, N pistes | |
| les consommateurs par segment : calculer un indicateur, exporter un extrait, retranscrire, flouter, dériver des cards, monter | |

Une brique n'est commune que si deux mondes s'en servent. Conséquence d'emplacement (à décider) :
le modèle de marques et ses opérations d'ensemble sont de la glu INTER-mondes, comme
`common/catalog/data_types.py` — pas une pièce du monde Data, où ils vivent aujourd'hui.

**⑩ Une seule page d'édition temporelle.** La page de correction du Transcriber, le codage vidéo
du Segmenter (`WAMA_DATA_WORLD §9ter.4`), la partition du Composer et le montage d'un film sont la
MÊME page, composée de briques (`ROUTE §F3b`) : l'axe, le transport, des vues, des pistes. Le
montage simplifié en est un cas : la piste des parties d'une card, des blocs à la durée, des
poignées (la coupe), un glisser (l'ordre), une jonction (la transition).

#### 10.7.4 L'avis du concile de WAMA (2026-11-24) — et sa lecture

> Cinq agents (développement, contradicteur, idées, méthodologie, bénéfices) sur le dossier transmis
> mot pour mot, relecture croisée, décideur : 264 s, cinq modèles distants de deux serveurs
> souverains. ⚠ Un avis, pas une mesure : une seule lecture outillée sur onze passages, aucun agent
> n'a relu le code.

| point du concile | lecture |
|---|---|
| ① retenu ; mais un plan repris dans deux séquences demande de distinguer POSSÉDER et RÉFÉRENCER | ✅ repris en ② — c'est aussi ce que fait le suivi de production |
| la bande son traverse les séquences : un second lot, en parallèle, porté par le film | ⏳ décision D3 ci-dessous (une card porte-t-elle plusieurs lots de parties ?) |
| la place dérivée suffit, à condition que le vide soit un objet et la transition une donnée de la jonction | ✅ repris en ③ — conforme à OpenTimelineIO |
| ne pas confondre durée propre et durée placée (ralenti, étirement) | ✅ repris en ③ ; le placement porte une vitesse |
| ne jamais hériter les réglages d'exécution ; surcharge explicite | ✅ repris en ④ |
| il manque au film la liste des décisions de montage, au plan son propre son, à la séquence l'écran partagé | ✅ les deux premiers repris ; l'écran partagé est un agencement en parallèle DANS une série — hors du montage simplifié |
| pas de fragment comme primitive ; rogner un bord n'est pas poser une décision | ✅ repris en ⑥ |
| un contradicteur : annotation et décision de montage ne tiennent pas dans le même objet | ⚠ écarté : ce sont deux PISTES de rôles différents, du même type — c'est ce que font déjà les tables d'un `.wdat` |
| ligne par défaut ; la promotion en card doit être explicite et réversible | ✅ repris en ⑦ |
| une interaction à deux participants demande deux axes | ⚠ écarté : le codage porte déjà des SUJETS sur l'axe de l'essai (`WAMA_DATA_WORLD §9ter.4`) |
| Segmenter : commun pour le modèle, la page et les consommateurs ; par monde pour les producteurs et les vues | ✅ repris en ⑨ |
| le piège : la sur-généralisation ; l'imbrication doit être explicite et rare | ✅ gardé comme règle : une card n'a un lot de parties que si son app le DÉCLARE |
| ordre : le vocabulaire d'abord, la loi d'agencement en dernier | ✅ c'est l'ordre de 10.7.6 |
| une provocation : plus de lots, tout est piste de marques | ❌ écarté : le lot porte la VARIATION, que les pistes ne disent pas |

#### 10.7.5 Ce que cela permettrait, que n'offre aucun outil trouvé

Le même segment serait ANNOTABLE (codage, humain ou modèle), CALCULABLE (un indicateur par
segment), TRAITABLE (un modèle lancé dessus, avec file, état et versions), MONTABLE (ordre, coupe,
transition, rendu) et DÉRIVABLE (il devient une card). Les outils d'annotation s'arrêtent à
l'extrait et à la moyenne ; les logiciels de montage n'analysent rien ; les outils de flux n'ont
pas de temps. Exemples croisés : retirer d'un entretien filmé tous les passages où le participant
ne parle pas (tours de parole → décisions de montage) ; ne retranscrire avec le meilleur modèle que
les situations d'un essai où un événement de conduite a lieu (situations Data → cards du
Transcriber) ; les mots prononcés pendant une fixation du regard (« présent dans » entre une piste
de mots et une piste d'oculométrie).

#### 10.7.6 Les marches proposées — de la moins risquée à la plus structurante

1. **Le vocabulaire et un lecteur de pistes.** Rendre les marques d'une card sous les noms communs
   (`start`, `end`, `time`, origine, piste, piste parente), sans changer aucun stockage : phrases,
   mots et tours du Transcriber d'abord, puis sections et paroles du Composer, fenêtres du
   cam_analyzer. Garde générique : toute marque déclarée d'une app se lit par ce lecteur.
   ✅ **Livrée le 2026-11-24** — `wama/common/catalog/marks.py` : une app DÉCLARE ses pistes
   (`register_tracks`), un lecteur les rend (`read_tracks` : `start`, `end` absent = ouvert, ou
   `time` ; `origin` ; `parent`, le rang de la marque parente). Trois écritures de l'imbrication
   lues de la même façon : en document (les mots dans la phrase), par référence (le conflit qui
   nomme sa fenêtre par son rang), par contenance (la phrase dans son tour) ; une piste peut être
   dérivée (les tours de parole). Déclarants : le Transcriber (tours, phrases, mots) et le
   cam_analyzer (fenêtres, conflits, situations) — deux mondes. Mesuré sur les cards réelles :
   58 transcriptions, 329 tours, 4 669 phrases, 36 676 mots lus en 0,6 s, aucun mot hors de sa
   phrase (l'inclusion est donc déclarée) ; 184 conflits sur 3 316 débordent leur fenêtre
   (aucune contrainte déclarée). La déclaration est une FACETTE du manifeste d'app
   (`inspector.tracks`, `WAMA_MANIFEST_SPEC`), rejouée par le générateur (`apps_gen`) et passée au
   contrôle de sûreté (`source_safety`). Preuve croisée : les marques lues passent telles quelles
   par `within` et `overlapping` du Segmenter (`wama_data/core/tests_segmentation`).
   ✅ **Complétée le 2026-11-24 (nuit)** — deux des restes :
   - **les pistes d'un fichier de données**, sans déclaration d'app : la source est le fichier.
     `wama_data/frames.referential_tracks` dit comme des pistes les flux d'événements et de
     segments d'un référentiel chargé (`.wdat`, `.trip`, tout ce qu'un lecteur du registre
     charge ; un signal échantillonné n'en est pas une), et `read_referential_tracks` les rend par
     le lecteur COMMUN — `read_tracks(porteur, pistes)` lit désormais des pistes dites sur place,
     contrôlées comme à l'enregistrement. Temps de session (le décalage du flux appliqué), fin
     inconnue restée ouverte, origine tracée par chaque ligne quand le Segmenter l'a produite.
     Les lignes canoniques d'un flux ne s'écrivent qu'une fois (`_session_rows`, que lit aussi le
     cadre typé). Preuve : un conteneur `.wdat` écrit puis rouvert rend les mêmes marques, et
     elles passent par `within`, `times_within`, `open_ones`. Aucune piste parente n'est dite :
     le conteneur ne range pas encore ce lien, et le deviner en inventerait un ;
   - **le registre commun** : `tracks` (`registries_builtin`), dérivé des déclarations à chaque
     lecture — par `app.modèle.piste` : axe, famille, piste parente, contrainte, et la façon dont
     ses lignes se trouvent (rangées, écrites dans la marque parente, déduites). Les pistes d'un
     fichier n'y entrent pas : elles appartiennent à un essai, pas à WAMA.
   ⏳ Restent : les jumelles à régénérer pour qu'elles portent la facette ; sections et paroles du
   Composer ; la piste parente dans un conteneur `.wdat` ; l'index des pistes d'un essai en base
   (10.7.11).
2. **Un premier consommateur croisé** : les opérations du Segmenter sur les pistes d'une
   transcription (« présent dans », filtre), et l'export d'un extrait par segment.
3. **La plage sur une card dérivée et la promotion ligne → card** : une card dérivée dit quelle
   plage de sa source elle couvre ; premier cas réel, retranscrire un extrait avec un autre modèle.
4. **La loi d'agencement déclarée et la page de montage simplifiée** : en parallèle (ce que font
   déjà les pistes d'un morceau), en série (ordre = montage, place dérivée).
5. **Le Movie Director** (`STUDIO_VISION §2bis`), qui ne demande alors plus que ses apps.

#### 10.7.7 Décisions — ✅ validées par Fabien le 2026-11-24

> *« Ok pour D1 à D14, on lance la marche 1. »* Chaque décision est prise dans la position de la
> troisième colonne. ⚠ D3 proposait deux formes sans en retenir une : elle reste à CHOISIR (avis
> donné à Fabien : la card « image » et la card « son » côte à côte, qui ne changent rien au lien
> de composition) ; aucune marche avant la quatrième n'en dépend.
>
> 🔁 **RÉVISÉES le soir même** : D1, D2, D3, D4, D5 et D10 sont reprises en 10.7.12, qui prime.
> D6, D7, D8 confirmées telles quelles ; D9 gardée pour les familles de cards ; D11 à D14 non
> rediscutées.

| # | question | position proposée |
|---|---|---|
| D1 | film, séquence, plan : trois cards à trois profondeurs de la même relation (①) ? | oui |
| D2 | un plan repris ailleurs : copie d'abord, référence plus tard (②) ? | oui |
| D3 | la bande son d'un film : une card peut-elle porter PLUSIEURS lots de parties (l'image en série, le son en parallèle), ou une card « image » et une card « son » dans un lot en parallèle ? | à trancher — la seconde ne change rien au lien, la première est plus directe à l'écran |
| D4 | le fragment : un rôle de segment sur une piste de décisions, le mot gardé à l'écran (⑥) ? | oui |
| D5 | la promotion d'une ligne en card : un geste explicite (⑦) ? | oui |
| D6 | où vit le modèle de marques commun : la glu inter-mondes (`common/catalog`) plutôt que `wama_data` (⑨) ? | oui, au moment de la marche 1 |
| D7 | les noms communs `start` / `end` / `time`, lus par un lecteur, le stockage du Transcriber inchangé (⑧) ? | oui |
| D8 | les gestes d'un lot (▶, ZIP, réglages) portent-ils aussi sur les lots rangés sous ses filles ? | non par défaut — c'est le comportement livré ; une option « avec ses parties » si l'usage le demande |
| D9 | l'affichage de la profondeur : en retrait jusqu'à deux étages, puis on ENTRE dans une card (fil d'Ariane film › séquence 3 › plan 12) ? | oui |
| D10 | reconnaître un lot de segments d'un lot de pistes : par le RÔLE déclaré (libellé de l'en-tête, pictogramme de l'agencement, plage affichée sur chaque card), sans couleur par app (10.7.9) ? | oui — une teinte par RELATION au plus, jamais seule |
| D11 | « une partie est une plage de son parent » : toute card dérivée dit la plage qu'elle couvre, et les parties d'une card se lisent comme une piste de segments (10.7.9) ? | oui — c'est ce qui fait de l'imbrication des cards et de celle des segments UNE relation |
| D12 | la cible PostgreSQL (10.7.11) : un lien de composition commun à tous les modèles, puis une table de marques à plage native ; les tables de lot par app rejointes plus tard, derrière les accesseurs existants ? | oui sur la cible ; l'ordre et le moment sont à décider, rien n'est urgent |
| D13 | une piste déclare son AXE dès le premier jour (temps, distance, texte, page, image), même si seul le temps sert d'abord (10.7.10) ? | oui — le déclarer coûte un mot, l'ajouter après coûterait une migration |
| D14 | le dictionnaire des concepts clés (`WAMA_CONCEPTS.md`) : un index, la définition qui fait foi restant au domicile de chaque concept ? | oui |

#### 10.7.8 Livré le 2026-11-24 — le rangement à toute profondeur

La seule pièce de code de cette section, et son préalable : le lot des cards dérivées se range sous
sa card source, qu'elle soit seule, la fille d'un lot, ou elle-même une card dérivée
(`batch_common.nest_derived_lots`, `common/_queue_entry.html`) ; les dérivées d'une fille de lot
naissent dans LEUR lot (`derived_cards.family_lot`) au lieu de rejoindre à plat celui de leur
source ; tout ce qui lit « les filles d'un lot » passe par un seul lecteur
(`WamaQueueActions.ownCards`) ; ouvrir un lot rangé ne referme pas le lot qui le contient
(`WamaQueue.pilesToClose`). Détail : `MODES_QUEUE_UX §5quater`.

#### 10.7.9 L'imbrication, UN concept pour tout WAMA (complément du 2026-11-24, seconde demande)

> 📜 **Fabien, le même jour** : *« un `.wdat` porterait des cards de segments temporels. Faut-il un
> code couleur entre des cards de segments imbriqués et des pistes dans le composer ? Le Segmenter
> aurait une page d'édition de segments sur le même principe que le Transcriber, avec le ciseau et
> les poignées. On pourrait aussi supprimer virtuellement un segment en le masquant par ses bornes.
> Un segment pourrait avoir des sous-segments imbriqués. Donc l'imbrication doit être un concept
> universel, uniforme et transversal dans tout WAMA […] sans limite d'imbrication idéalement. Il
> faut que la base PostgreSQL soit aussi parfaitement alignée sur ces concepts. »*

**Où WAMA imbrique déjà** (mesuré le 24/11 — sept endroits, sept écritures) :

| ce qui s'imbrique | comment c'est écrit aujourd'hui |
|---|---|
| des cards dans un lot | une table de lot et une table de lignes PAR app |
| des cards sous une card (les pistes d'un morceau) | un lien d'un modèle vers lui-même (`derived_from`), porté par le seul composer |
| des mots dans une phrase | un document JSON dans la card (`segments_json`) |
| un événement de voie dans une fenêtre d'intersection (cam_analyzer) | un INDICE dans une liste JSON (`intersection_window_idx`) |
| un pipeline dans un pipeline (méta-process, `§10.6`) | un nœud `pipeline` dans le graphe déclaré |
| une exécution du Studio dans une autre ; une unité dans une unité | deux autres liens vers soi-même (`StudioRun.parent`, `OrgUnit.parent`) |
| projet → expérimentation → participant → essai → situations (monde Data) | manifeste, puis fichier, puis tables dans le fichier |

**La définition commune.** Une imbrication est un ARBRE DÉCLARÉ, qui dit six choses — les mêmes
pour des cards, des marques ou des process :

1. **un parent unique** (un arbre ; reprendre un élément ailleurs est une référence, pas un second parent) ;
2. **des enfants ordonnés** (un rang) ;
3. **une loi d'agencement** : en parallèle, en série, ou libre ;
4. **une contrainte** des enfants sur le parent : partition (sans trou), inclusion (trous permis), ou aucune ;
5. **ce qui s'hérite**, déclaré (l'intention, jamais l'exécution) ;
6. **aucune borne de profondeur dans la donnée** ; la borne est d'AFFICHAGE (en retrait, puis on entre).

**Le pont entre cards et segments : une partie est toujours une plage de son parent.** Une card
dérivée EST un segment de sa source auquel on a donné un traitement propre : une piste couvre
toute la durée du morceau, sur une couche en parallèle ; un plan couvre une plage consécutive de sa
séquence ; un extrait couvre une sous-plage. L'imbrication des cards et celle des segments sont
donc UNE relation vue deux fois — les parties d'une card se lisent comme une piste de segments du
parent, et un segment se promeut en card (⑦). Les sous-segments d'un segment sont une piste
enfant, sans limite d'étages (tour de parole > phrase > mot ; film > séquence > plan ; essai >
situation > sous-situation).

**Reconnaître des segments de pistes — la question du code couleur.** Non par une couleur par app,
et jamais par la couleur seule (`CARD_DESIGN` réserve déjà la couleur à l'état d'une card, le cyan
à la famille d'un lot, et note « trop de couleurs »). Ce qui distingue est DÉCLARÉ et se lit sans
légende : le libellé de l'en-tête du lot rangé (« Pistes — 6 », « Situations 0_15 — 69 »,
« Plans — 12 »), un pictogramme de l'agencement (couches superposées pour le parallèle, bande pour
la série), et sur chaque card de segment sa PLAGE (« 0:12 → 0:45 ») — qu'une piste n'a pas,
puisqu'elle couvre tout. Si une teinte s'ajoute, c'est une par RELATION (variation, parties en
parallèle, parties en série), posée une fois dans les jetons de design. Décision D10.

**La page d'édition des segments.** Celle du Transcriber, généralisée : le ciseau (scinder), les
poignées (déplacer une borne), fusionner — les règles existent (`wama-segments.js`, « scinder » à
un instant), mais ne parlent que `start_time` / `end_time` : c'est la marche 1 (le lecteur de
pistes) qui les ouvre aux tables d'un `.wdat`. S'y ajoutent la piste enfant (sous-segments) et le
masque.

**Masquer un segment par ses bornes.** C'est la décision « ignorer » de ⑥, posée sur les bornes
exactes du segment : même piste de décisions, même réversibilité, la source intacte. Les
consommateurs lisent « la piste moins ses masques ». C'est aussi la CURATION du monde Data —
écarter une occurrence à l'œil, « un geste par fichier, tracé » (`WAMA_DATA_WORLD §11.9 ④`) —
qui trouve là sa forme commune.

#### 10.7.10 L'axe n'est pas que le temps — segmentation temporelle et spatiale

Déjà consigné, et tranché, dans `WAMA_DATA_WORLD §9septies` (2026-08-23) et `§11.9 ①` (2026-08-26) :
la segmentation spatiale n'est PAS un mode ; la zone à rayon du cam_analyzer est une colonne
dérivée (la distance) suivie de la chaîne conditionnelle ; une marge spatiale est une marge sur
une colonne monotone (les mètres parcourus) au lieu du temps. Ce que cette réflexion y ajoute :
trois choses s'appellent « spatial », et elles ne sont pas de même nature.

| ce qu'on appelle « spatial » | ce que c'est | dans le vocabulaire commun |
|---|---|---|
| être DANS une zone (rayon, rectangle, plus tard polygone) | une CONDITION sur la position | elle PRODUIT des segments temporels — un producteur de plus |
| compter en mètres parcourus | un AUTRE AXE que le temps (l'abscisse le long du trajet) | des segments sur un axe de distance, reliés au temps par un placement à repères |
| une boîte, un polygone, un masque dans une image | une ZONE, en deux dimensions | PAS un segment — `data_types.py:35-40` avertit déjà de l'homonymie avec la « segmentation » d'image |

**Généralisation.** Un axe est une coordonnée qui ne fait qu'avancer : le temps (secondes), la
distance (mètres), le temps écrit d'une partition, l'indice d'image, la position dans un texte, la
page d'un document. Un segment est un intervalle sur UN axe ; un placement relie deux axes (la
cadence relie images et secondes ; les repères relient partition et audio ; le minutage des mots
relie texte et audio ; l'abscisse relie secondes et mètres). Les plages de texte que l'Anonymizer
masque dans un document, les pages que lit le Reader, sont alors des segments sur d'autres axes,
et la même imbrication s'y applique (document > page > paragraphe > phrase). Une détection suivie
est une zone sur un segment. ⚠ Règle de prudence : on ne construit que l'axe du temps d'abord ;
mais une piste DÉCLARE son axe dès le premier jour (D13), pour qu'un second axe ne soit jamais une
migration.

#### 10.7.11 PostgreSQL — ce que la base porte, et la cible

**Mesuré sur la base réelle le 24/11** (PostgreSQL 16.10 ; extensions installées : `vector` ;
disponibles et non installées : `btree_gist`, `ltree`) :

| | constat |
|---|---|
| lots | une table de lot et une table de lignes par app : une trentaine de tables, jumelles comprises — lues par des accesseurs COMMUNS (`batch_of`, `batch_elements`) |
| composition | un seul modèle porte `derived_from` (le composer) ; le lien va d'un modèle vers LUI-MÊME : un plan produit par l'Imager ne pourrait pas être la partie d'une card d'une autre app |
| marques en tables | quatre graphies dans cinq tables : phrases du Transcriber (`start_time`/`end_time`, 158 540 lignes), cam_analyzer — événements de voie (`t_enter`/`t_exit`, 28 148), conflits (`t_start`/`t_end`, 3 316), segments (`start_time`/`end_time`, 2 695) |
| marques en documents | mots et phrases corrigées (JSON de la card), légendes de vidéo, fenêtres d'intersection, traces GPS |
| type « plage » natif | AUCUN champ de plage dans toute la base |
| fin ouverte | impossible dans les tables du Transcriber (bornes à 0 par défaut) |

La base n'est donc pas alignée : trois écritures de l'imbrication sans rapport entre elles, quatre
du temps. **La cible, en trois pièces** — chacune additive, chacune derrière un accesseur :

1. **Un lien de composition COMMUN à tous les modèles.** Une table : le parent (n'importe quel
   modèle de card), l'enfant (n'importe lequel, UNIQUE : un arbre), le rôle, le rang, la plage
   couverte. L'adresse d'une card y sera celle que les tables communes emploient déjà (`app`,
   `object_type`, `object_id` : `InputProvenance`, `RunOutcome`, `ItemRevision`), et le vocabulaire
   rôle / rang celui de la table des ENTRÉES d'un élément proposée le même jour
   (`INPUT_MODEL_MATCHING §6.13`) — deux tables distinctes pour une raison mesurée (une partie a
   UN parent, un fichier d'entrée peut nourrir plusieurs cards), une seule convention. Elle remplace le lien d'un modèle vers lui-même, et permet qu'un plan de l'Imager soit
   la partie d'un film. La profondeur est sans borne : une liste d'adjacence, parcourue par une
   requête récursive (`WITH RECURSIVE`, avec sa clause `CYCLE` depuis PostgreSQL 14) ; `ltree` est
   disponible si un jour les sous-arbres se lisent en masse.
2. **Une table de marques à PLAGE NATIVE.** PostgreSQL a le type exact du segment : une plage
   numérique (`numrange`). Sa borne haute peut être ABSENTE — c'est le segment ouvert, sans
   sentinelle ; `[t, t]` est un événement ; ses opérateurs sont ceux du Segmenter : contenu dans
   (`<@`, « présent dans »), chevauche (`&&`), adjacent (`-|-`) ; une contrainte d'exclusion
   interdit le chevauchement dans une piste en partition (elle demande `btree_gist`) ; un index
   GiST sert les requêtes par instant. Une marque porte sa piste, sa marque PARENTE (l'imbrication
   des segments, sans borne), son rôle, son origine, ses attributs ; une piste porte son axe, sa
   piste parente et sa contrainte.
3. **Les lots rejoignent l'arbre commun en dernier**, app par app, derrière `batch_of` et
   `batch_elements` qui cachent déjà leurs tables : c'est le plus gros déplacement et le moins
   urgent — aucune app n'aurait à changer.

**Ce qui reste HORS de PostgreSQL, à dessein** : les marques d'un essai vivent dans son `.wdat`
(« les données transitent »), sous le même modèle logique (`start`, `end` absent = ouvert) ; la
base n'en garde que l'INDEX des pistes (nom, nombre, étendue), ce qu'il faut pour afficher
« Situations — 69 » sans ouvrir le fichier. Et les données DENSES (une ligne par image : 997 980
détections du cam_analyzer) sont des signaux, pas des marques.

**Le lecteur d'abord, les tables ensuite.** La marche 1 (10.7.6) rend les marques sous une forme
commune quelle que soit leur écriture ; c'est elle qui permet de déplacer ensuite une écriture
vers la table commune sans qu'aucun consommateur le voie. Aucune migration n'est proposée avant
qu'un consommateur croisé (marche 2) ait prouvé le modèle. Décision D12.

#### 10.7.12 RÉVISION du 2026-11-24 (soir) — ce que Fabien a changé à la relecture, et ce qui remplace quoi

> 📜 **Fabien**, après le rappel des quatorze décisions : *« si des segments temporels deviennent
> des cards, j'ai peur que ça ajoute de la confusion dans tout WAMA […] Des cards s'empilent avec
> la même forme, la même longueur : ce n'est pas représentatif du temps. Je verrais plutôt une
> façon d'afficher les segments temporels directement sur la card […] Dans un film, les séquences
> sont des enchaînements de plans, donc plutôt des informations de segments temporels, alors qu'un
> plan est un rendu de média avec un début et une fin, mais nécessite une génération de vidéo. J'y
> vois une différence importante qui pourrait nous aider à formaliser notre fonctionnement
> universel […] Un segment vidéo ou audio n'est qu'un type de signal […] Il faut remanier les
> choses en conséquence. »* Ce qui suit REMPLACE les points nommés de 10.7.3 et 10.7.7.

**① Le critère — remplace D1 et D5.** Ce qui demande une GÉNÉRATION ou un traitement propre (qui
produit un média ou un signal) est une CARD ; ce qui ne fait que DÉLIMITER le temps est un SEGMENT.
Un film est une card ; ses séquences sont des SEGMENTS du film (une piste) ; ses plans sont des
cards — chacun un rendu à générer —, placées sur l'axe du film et regroupées par les séquences.
Une séquence n'a de card que si elle reçoit un traitement à elle. Précision du concile, retenue :
**un segment ne DEVIENT jamais une card.** Exporter une séquence seule, retranscrire un extrait,
analyser une situation à part : c'est le TRAITEMENT qui est une card, dérivée, qui POINTE vers le
segment (la source et ses bornes). Le segment reste ce qu'il est ; il n'y a plus de « promotion ».

**② Une source, des pointages — remplace D2.** Pas de copie : le précédent existe, celui des
fichiers d'entrée (une card copiée PARTAGE le fichier de sa source, `queue_duplication`). Un plan
est une card unique ; chaque EMPLOI (dans une séquence, dans un autre montage) est un segment qui
pointe vers elle et porte SA coupe sur la source. Une card pointée ne part pas en cascade : son
emploi devient ORPHELIN, de façon lisible (c'est aussi la décision du 19/11 sur les pistes
disparues).

**③ Une card = un axe + des FLUX en parallèle + des pistes de segments — remplace D3.** Vidéo,
audio et signaux de données sont des flux de même nature, chacun PLACÉ sur l'axe de la card
(décalage, vitesse, repères). C'est déjà la forme d'un `.wdat` (ses tables de flux, ses médias
avec leur décalage) ; un film porte son image et sa bande son ; un morceau, ses pistes
d'instruments. La bande son n'est donc ni un second lot ni une card à côté : un flux de la card.
Un flux ne devient une card dérivée que s'il reçoit son propre traitement (la piste d'instrument
dont on tire une partition). Le rangement peut différer (fichier `.wdat`, base SQL) : c'est le
formalisme qui est commun.

**④ Les segments se montrent SUR la card, dans une ZONE TEMPORELLE — remplace ⑦ de 10.7.3.**
Plus de cards de segments empilées. La card a deux sous-zones : réglages et étapes, avec leur
ligne de progression dessous ; aperçu, avec dessous la LIGNE DE TEMPS de la card — les segments à
leur place et à leur durée, les niveaux hiérarchiques superposés (la rangée des séquences, dessous
celle des plans), les informations d'un segment au survol, ses actions au clic droit. La même zone
partout : file, aperçu, page d'édition. Le rangement des cards dérivées sous leur source (10.7.8)
reste, pour ce qui EST une card (une piste d'instrument, un plan).

**⑤ Des gestes DÉCLARÉS par piste — remplace D4.** Déplacer, changer une borne, scinder,
fusionner, masquer (retirer virtuellement, par ses bornes, de façon réversible), supprimer,
étiqueter. Chaque piste dit lesquels elle permet. Le « fragment » n'est qu'un mot pour un petit
segment : aucun geste ne lui est propre. Dans un film on déplace et on réordonne ; dans le monde
Data on ne déplace ni ne supprime un segment mesuré (le temps est un fait) — on le consulte, on le
scinde, on en fusionne deux, on le masque, on lance une action dessus. Vouloir « grouper des
segments pour n'analyser que ceux-là » est une SÉLECTION (un filtre, une étiquette, une piste
dérivée), jamais un déplacement.

**⑥ Pas de code couleur pour le temps — remplace D10.** Si la zone temporelle est bien identifiée
et la même partout, elle suffit. Les couleurs restent au SENS des segments (locuteur, sévérité,
type).

**L'avis du concile sur cette révision** (seconde consultation, 196 s, cinq agents dont un
contradicteur et un agent de design ; ⚠ le décideur n'a rendu qu'un classement, la lecture ci-dessous
est faite sur les cinq avis ; un agent a cité une source qui n'existe pas dans le dossier — écarté) :

| point du concile | lecture |
|---|---|
| le critère ① est bon comme règle d'OBJET : le segment est immuable, la card dérivée pointe vers lui | ✅ repris en ① |
| ③ ne tient que si le PLACEMENT (décalage, vitesse, repères) est une primitive de premier rang : une vidéo qui démarre à 3 s ne se dit pas « en parallèle » | ✅ repris en ③ — 10.7.3 ⑤ le nommait déjà |
| la zone temporelle : UNE rangée par défaut, la piste PRINCIPALE que l'app déclare, et un compteur (« + 2 pistes, + 20 000 segments ») ; deux rangées en mode ligne, une seule ou une miniature en mosaïque ; jamais vingt mille mots dans la file | ⏳ proposition E1 ci-dessous |
| pas de zoom sur la card de la file : on y survole ; le zoom est un geste de l'aperçu et de la page d'édition | ⏳ E2 — Fabien demandait de pouvoir zoomer « dans cette zone » |
| sur la card on regarde, on déclenche, et on MASQUE (trois avis) : masquer est réversible et sans effet sur la structure ; tout le reste est à la page d'édition | ⏳ E3 |
| monde Data : scinder, fusionner et masquer produisent une piste DÉRIVÉE, la piste source n'est jamais modifiée ; chaque geste est tracé (qui, quand, avant, après) | ⏳ E4 — cohérent avec l'origine déjà tracée de chaque segment |
| un emploi porte sa coupe ET ses réglages locaux ; un avis préfère deux cards quand le traitement diffère | ⏳ E5 |
| la liste des gestes oubliait ÉTIQUETER | ✅ repris en ⑤ |
| un contradicteur veut une couleur pour distinguer le temps du signal | ⚠ non retenu : quatre avis sur cinq suivent ⑥, à condition que la zone ait un style constant |
| le piège : la card devient un petit éditeur et perd son rôle de tuile de suivi | ✅ c'est la raison de E1 à E3 |

**Ce qui reste à trancher par Fabien** :

| # | question | position proposée |
|---|---|---|
| E1 | dans la file, combien de rangées sur la card ? | une — la piste principale DÉCLARÉE par l'app (tours de parole, séquences, situations) — et un compteur ; deux en mode ligne ; une miniature en mosaïque |
| E2 | le zoom de la zone temporelle : sur la card de la file aussi ? | non dans la file (survol et clic) ; oui dans l'aperçu et la page d'édition |
| E3 | que permet la ligne de temps hors de la page d'édition ? | regarder, se placer, déclencher une action par segment, masquer ; changer la structure (bornes, ciseau, fusion, déplacement) reste à la page d'édition |
| E4 | monde Data : un geste modifie-t-il la piste, ou en produit-il une dérivée ? | une dérivée, la piste mesurée intacte ; chaque geste tracé |
| E5 | un plan employé deux fois avec des réglages différents : réglages locaux sur l'emploi, ou deux cards ? | la coupe sur l'emploi ; un traitement différent = une autre card (deux rendus) |

**Les marches, réordonnées** : ① ✅ le lecteur de marques (10.7.6) ; ② la zone temporelle en
lecture seule sur la card — piste principale déclarée, survol, clic, clic droit —, d'abord pour le
Transcriber et le cam_analyzer qui déclarent déjà leurs pistes ; ③ les gestes déclarés par piste et
la page d'édition des segments rendue commune (la brique des segments lit les noms communs), le
masque en piste dérivée ; ④ le placement des flux et les emplois (pointages) ; ⑤ le film.
⚠ Ordre REVU en 10.7.13 (maquettes d'abord, couleurs avec la zone temporelle).

#### 10.7.13 RÉVISION 2 du 2026-11-24 — la SÉLECTION qui contextualise, le monde Data, les couleurs du temps, la card de lot (⏳ propositions, concile consulté, rien de tranché)

> 📜 **Fabien**, après la révision de 10.7.12 (« globalement d'accord ») : *« J'aimerais être sûr que
> ce qu'on construit ne sera pas bloquant [pour le monde Data] […] un lot pourra porter une
> expérimentation, les cards filles seraient les bases `.trip` ou `.wdat` […] Si on clique sur un
> segment de la timeline affichée sous la preview, la preview affiche les données correspondant à
> cette zone temporelle […] ce fonctionnement de timeline avec segments serait universel dans tout
> WAMA et permettrait de contextualiser certains affichages […] la sélection d'un segment devrait
> mettre le focus sur la ou les cards filles correspondantes […] dans le monde Data, un segment qui
> porte des traitements ne devrait-il pas devenir une card fille ? C'est une réflexion, pas une
> affirmation […] est-ce que la preview contextualisée est une manière d'éviter de créer des cards
> filles ? […] un système de tri/filtrage/recherche complètement dynamique. La card mère porterait
> les infos des cards sélectionnées ou restantes […] un code couleur commun à tout ce qui est
> temporel, s'il est consistant partout […] Il faut y aller pas à pas, du plus sûr au moins sûr, en
> s'aidant de maquettes. »*

**Ce qui a été relu avant de proposer.** `WAMA_DATA_WORLD.md` EN ENTIER (5188 lignes, quatre
lectures par tranches, les passages porteurs relus à la ligne) et le code de l'interface.

| fait | source |
|---|---|
| hiérarchie du monde Data : projet → expérimentation (manifeste `dataset`) → participant (une méta) → passation (UN `.wdat` = UNE card) → événements et situations (des tables DANS le fichier) | `WAMA_DATA_WORLD §11.6` ; `§11.8` (« un `.wdat` est une card ») |
| la file est CURATÉE : on connecte un dossier dans l'explorateur, on trie par AXES du plan d'expérience, on ENVOIE — chaque envoi crée un lot ; le tri par axes est « un group-by sur un axe […] rien à inventer, un câblage » | `§11.8 ②`, l.3169-3183 |
| « une SEULE brique de filtre pour les deux mondes » (facettes simples côté Médias, facettes d'axes côté Data) — ⚠ dit « ✅ déjà relié » en `§13.9` (l.4067-4068) et « non câblée » en `§compat 6` ; mesuré : la file ne filtre que par statut (`common/utils/queue_view.py`) | ⏳ câblage |
| l'aperçu d'un `.wdat` a TROIS niveaux déjà décidés : coup d'œil dans la card (mini-tableur, mini-courbes), aperçu développé (tables feuilletables), page Explorer dédiée | `§11.8 ⑤`, l.3214-3218 |
| l'indicateur par segment est LIVRÉ et il s'écrit en COLONNES de la table de segments (« une ligne = un participant × un événement × une fenêtre, avec tous ses indicateurs ») ; un sous-segment est une opération ensembliste (`within`) | `§6.7`, `§11.9` (`calc_per_segment`), `§9ter` |
| calculer sur une portion ≠ calculer puis masquer (bords d'une fenêtre glissante) : « le contexte doit être tracé sur la colonne » | `§9quater.4`, l.1675-1686 |
| rien du monde Data n'entre en base WAMA ; un process n'écrit que dans le `.wdat` de travail de sa card ; « on persiste la déclaration, pas les valeurs » ; « regarder ne crée rien » ; « sélectionner des lignes EST une segmentation » | `§11.8 ⑩.2`, l.3285 ; `§11.2` ; `§compat` |
| le découpage d'ACQUISITION (la frontière d'un fichier) n'est pas le découpage d'ANALYSE : une situation peut être à cheval sur deux fichiers, ce que le Segmenter ne sait pas lire ; le participant n'est « pas modélisé » ; concaténer les passations d'un lot est une opération de LOT, ouverte | `§13.14`, l.4242-4255 ; `§11.6` ; `§11.8 ⑩.3` |
| ⚠ le mot « axe » a DEUX sens : l'axe de lecture (le temps, `wama-axis.js`) et l'axe du plan d'expérience (« pas un axe temporel, pas un axe de graphe ») | `§13.0` |
| l'axe de lecture ne porte PAS de plage : son état est (instant, durée, lecture, vitesse) | `common/js/wama-axis.js:49` |
| la lecture d'un flux sait déjà se borner à une fenêtre début / fin ; le monde Data n'a encore aucune interface | `wama_data/frames.py:143,187` ; `wama_data/view.py` |
| couleurs existantes, trois familles aux teintes DIFFÉRENTES : sévérité d'un segment de transcription (3 niveaux + inconnu) ; proximité du cam_analyzer (5 paliers), temps avant collision (3) ; états d'une card (6) | `common/js/wama-segments.js:21,67-73` ; `cam_analyzer/js/index.js:2939-2944` ; `common/css/wama-theme.css:88-100` |
| la card de lot n'a PAS d'aperçu ; sa barre est UN pourcentage (réussies / total), sans les en-cours ni les échecs | `common/_batch_card.html:141` |

**⑦ Segment ou card fille dans le monde Data — la réponse à la question de Fabien : NON par défaut,
et le critère ① s'affûte.** Une card est ce qui produit un média ou un signal AVEC son cycle de vie
(un réglage, un état dans la file, une relance). Un traitement qui produit des VALEURS par segment
est UNE étape de la card, appliquée à toute la piste, et ses résultats sont des colonnes de la
table de segments — ce qui est livré, et c'est la forme que la statistique attend : une table
longue, une ligne par participant × scénario × segment, concaténée sur les cards du lot. Un
sous-segment est une autre piste (sa piste parente déclarée), jamais une card. Mille situations sur
soixante passations ne font jamais soixante mille cards. L'exception reste celle de ① : exporter
l'extrait, relancer un modèle dessus — une card dérivée qui POINTE vers le segment. L'aperçu
contextualisé (⑧) est bien ce qui dispense des cards filles : on regarde un segment sans rien créer.

**⑧ La plage active — cliquer un segment contextualise l'aperçu, partout.** Cliquer un segment de
la zone temporelle d'une card pose une PLAGE ACTIVE (début, fin, piste et segment d'origine) ;
recliquer ou Échap la lève. Tout ce que montre cette card s'y restreint : les données de la plage,
le texte du segment de transcription, le plan ou la séquence d'un film, les indicateurs du segment,
et ses cards dérivées dont le pointage recouvre la plage sont mises en avant (pas filtrées). C'est
un état d'AFFICHAGE : rien n'est enregistré, rien n'est calculé. Précision retenue du concile : la
plage appartient à LA card (ou au lot à axe commun) qui l'a posée, elle se voit rattachée à elle, et
elle ne se propage ni à l'horloge ni aux autres cards de la file — c'est une focalisation, pas un
filtre de la file.

**⑨ De regarder à CALCULER : un geste explicite.** Vouloir un calcul « seulement sur cette plage »
fait de la plage un segment NOMMÉ (une segmentation déclarée) et du calcul une étape du pipeline de
la card, tracée avec son contexte. Jamais par glissement : sinon les cards par segment reviennent
par la porte du calcul.

**⑩ Deux sélections complémentaires, un CONTEXTE.** La sélection de CARDS (tri, filtre, recherche
par facettes déclarées : statut, app, modèle côté Médias ; axes du plan côté Data — la brique
unique déjà prévue) vaut pour la page ; la sélection d'une PLAGE vaut pour une card. Chaque vue
(aperçu, onglets, volet, résumé de la card mère, statistiques) est une fonction de ce contexte, et
les vues ne se parlent pas entre elles — la règle de l'horloge, étendue.

**⑪ Le lot du monde Data reste PLAT, et il est un ENVOI.** L'expérimentation est la déclaration (le
manifeste, le dossier connecté) ; le lot est ce qu'on en envoie dans la file — tout, ou une
sélection —, et il garde le lien vers son expérimentation et le filtre qui l'a fait. Grouper par
participant, groupe ou scénario est une VUE (un regroupement dynamique sur les axes déclarés),
jamais des lots imbriqués. Deux imbrications à ne plus confondre : la COMPOSITION (une card dérivée
de sa source — structurelle, enregistrée, 10.7.9) et le CLASSEMENT (les axes du plan — dynamique,
jamais enregistré comme une imbrication ; un même fichier appartient à autant de regroupements
qu'il y a d'axes).

**⑫ L'aperçu de la passation, par onglets — les trois niveaux déjà décidés, rendus par l'Explorer.**
Tables, aperçu d'une table, graphe : ce sont les vues de l'Explorer, bornées par la plage active.
« Calculs » : les étapes de la card et, pour le segment actif, la ligne de ses indicateurs.
« Statistiques » : l'agrégat des tables de segments des cards du contexte — au niveau du lot —,
rafraîchi quand une étape finit. Ce sont des VUES de tables du `.wdat`, pas des objets de plus.

**⑬ La card mère résume le contexte — et sa barre dit l'avancement.** La card de lot affiche
l'agrégat de ses filles RESTANTES après filtrage. Son aperçu, discret et repliable, ne recopie
jamais ceux des filles ; il dépend de l'agencement déclaré du lot : filles en PARALLÈLE sur un même
axe (N transcriptions d'un audio, les pistes d'un morceau) → une rangée par fille sur une ligne de
temps commune ; en SÉRIE (les plans d'une séquence) → bout à bout, largeur = durée ; INDÉPENDANTES
(les passations) → pas de ligne de temps, un résumé (effectifs par axe, par état). Sa barre de
progression devient segmentée : une case par fille, à la couleur de son état, les échecs en tête ;
au-delà d'une vingtaine de filles, une barre empilée par proportions d'état, le détail au survol.
La barre dit l'AVANCEMENT (cases égales, couleurs d'état, un libellé « 12/15 ») ; la ligne de temps
dit le CONTENU (largeur = durée, couleurs de sens) : jamais les mêmes couleurs.

**⑭ Un vocabulaire de couleurs commun aux zones temporelles — remplace ⑥ de 10.7.12.** Défini une
fois, choisi par DÉCLARATION de la piste (« colorer par tel attribut, selon telle échelle ») :
ÉTAT (les six couleurs, réservées à l'avancement) ; SÉVÉRITÉ, ordinale, trois niveaux plus inconnu
(confiance, cohérence, risque — celle de la page d'édition du Transcriber) ; INTENSITÉ, continue,
du vert au rouge (la ligne de proximité du cam_analyzer) ; CATÉGORIE (locuteur, type, passage).
Deux marques constantes : masqué (hachuré), sélectionné (contour). Jamais la couleur seule : un
pictogramme ou un motif double chaque niveau, la valeur se lit au survol, et tout reste lisible en
niveaux de gris. Les teintes divergentes d'aujourd'hui s'unifient. À étudier (concile) : une marque
« validé par un humain », une échelle pour une grandeur numérique sans seuil.

**⑮ La base.** Segments, indicateurs et statistiques du monde Data vivent dans le `.wdat`, jamais
dans la base de WAMA (règle existante, inchangée). La base de WAMA porte les cards, les lots, le
lien de composition — une card dérivée → sa source ET sa plage sur l'axe de la source : c'est ce
pointage qui rend ⑧ possible —, les marques du monde Médias et les déclarations de pistes. Un
formalisme, un lecteur, deux rangements (10.7.11 inchangé, sauf l'ordre : voir T7).

**L'avis du concile** (troisième consultation, 282 s, cinq avis lus un à un ; ⚠ un avis s'appuie
sur la « promotion » d'un segment en card, retirée en 10.7.12, et un autre cite une source absente
du dossier — écartés sur ces points ; le décideur attribue mal certains points, la lecture est
faite sur les avis) :

| point du concile | lecture |
|---|---|
| unanime : des colonnes, pas une card par segment ; le critère opérationnel « y a-t-il un réglage, un état de file, une relance ? » | ✅ repris en ⑦ |
| la plage active ne va PAS sur l'horloge commune (deux avis, et le décideur) ; deux autres la veulent à la page, projetée sur chaque card | ✅ repris en ⑧ : à la card qui la pose ; une projection d'une card à l'autre n'a de sens que sur un axe commun (lot en parallèle ou en série) |
| le lot est l'ENVOI, l'expérimentation la déclaration ; le regroupement est une vue, pas une structure ; le lot rappelle d'où il vient | ✅ repris en ⑪ |
| aperçu de lot : utile s'il est minimal et agrégé ; aucune ligne de temps pour des filles indépendantes | ✅ repris en ⑬ |
| barre segmentée : bonne jusqu'à quinze à cinquante filles, puis proportions par état ; échecs en tête ; cases égales contre largeurs en durée | ✅ repris en ⑬ |
| couleurs : ne pas fusionner sévérité et intensité ; jamais la couleur seule ; manquent une marque de certitude ou de validation humaine (trois avis) et une échelle numérique sans seuil | ✅ repris en ⑭, les deux manques notés à étudier |
| statistiques : modéliser le PARTICIPANT (unanime) ; tracer l'origine de chaque ligne pour une situation à cheval sur deux fichiers ; porter les effectifs avec les agrégats (plan déséquilibré) ; dire si un segment masqué est ignoré ou manquant ; garantir la clé de la table longue | ⏳ T5 — trois de ces points sont déjà ouverts dans `WAMA_DATA_WORLD` |
| les couleurs AVANT ou AVEC la zone temporelle (trois avis) | ✅ repris dans l'ordre ci-dessous |
| première maquette : la passation du monde Data pour deux avis (le plus risqué), le Transcriber pour deux autres (il existe, les données sont réelles) | ⏳ T6 |
| décider la FORME du lien de composition avant d'écrire les vues (trois avis) | ⏳ T7 |
| mesurer, pas supposer : le clic sur un segment avec deux cents segments, le filtrage de soixante passations × mille situations | ✅ à éprouver par les maquettes et la marche ② |
| provocation : supprimer la card du monde Data | ⚠ non retenu : la card y porte le pipeline, l'état et la relance (`WAMA_DATA_WORLD §11.8`) |

**Ce qui reste à trancher par Fabien** (E1 à E5 de 10.7.12 restent posées) :

| # | question | position proposée |
|---|---|---|
| T1 | monde Data : un traitement par segment est-il une card fille ? | non — une étape de la card, des colonnes sur la table de segments ; une card dérivée seulement s'il y a réglage, état et relance propres (⑦) |
| T2 | à qui appartient la plage active ? | à la card (ou au lot à axe commun) qui la pose ; jamais un filtre de la file (⑧) ; calculer dessus = un geste explicite (⑨) |
| T3 | le lot du monde Data | plat ; un envoi (toute l'expérimentation ou une sélection) lié à son expérimentation ; regroupements = vues sur les axes (⑪) |
| T4 | la card de lot : aperçu et barre segmentée | oui, minimal et repliable ; barre par cases d'état puis proportions (⑬) — à juger sur maquette |
| T5 | ce que la statistique exige | modéliser le participant dans le manifeste de l'expérimentation et décider la concaténation des passations AVANT la card du Data Analyzer |
| T6 | les maquettes, et la première | quatre cas réels (Transcriber, cam_analyzer, passation et lot du monde Data, film) ; le Transcriber d'abord (réel), la passation aussitôt après (le plus risqué) |
| T7 | le lien de composition (10.7.11) : quand ? | sa FORME (source, plage sur l'axe de la source, rôle, rang) décidée avec les maquettes ; la table posée quand une vue la lit |
| T8 | les couleurs du temps | quatre échelles déclarées par piste, jamais la couleur seule (⑭) |

**Les marches, réordonnées du plus sûr au moins sûr** : ⓪ les MAQUETTES sur cas réels (aucun code
touché) ; ① ✅ le lecteur de marques ; ② la zone temporelle en lecture seule sur la card
(Transcriber, cam_analyzer) AVEC le vocabulaire de couleurs et la plage active ; ③ la barre de lot
par états et la card mère qui résume ses filles filtrées (facettes existantes) ; ④ le monde Data —
la card de passation, ses aperçus et onglets, les facettes d'axes, les onglets calculs et
statistiques : l'entrée du Data Analyzer ; ⑤ les gestes déclarés par piste et la page d'édition
commune ; ⑥ le lien de composition en base, les pointages, les emplois, le film.
⚠ Ordre REVU en 10.7.14 : la construction fonctionnelle d'abord, les maquettes juste avant l'interface.

#### 10.7.14 DÉCISIONS du 2026-11-24 (suite) — T1 à T8 validées, E1 à E4 tranchées, la COUPE virtuelle, et l'ordre : le fonctionnel d'abord

> 📜 **Fabien** : *« Ok pour T1 à T8, mais ne vaut-il pas mieux parfaire la construction avant de
> commencer les maquettes et l'UI/UX ? […] Pour T2 : c'est la contextualisation par segment
> temporel sélectionné. Il faut pouvoir désélectionner pour revenir à la ligne de temps complète
> […] la card doit garder sa ligne complète pour y revenir facilement et une ligne segmentée.
> Ajouter une nouvelle ligne de sous-segments resterait un geste utilisateur dédié […]
> Actuellement, on n'a pas la possibilité de découper ou redimensionner des médias dans WAMA. Ce
> qu'on est en train de construire pourrait le permettre nativement dans chaque application, y
> compris le Converter […] La vidéo serait virtuellement découpée. Exporter la vidéo découpée dans
> le Converter permettrait de récupérer la vidéo réagencée […] On pourrait aussi prévoir une découpe
> automatique des segments de plans par simple analyse des coupes. »*

| # | décision | état |
|---|---|---|
| T1 à T8 (10.7.13) | validées telles que proposées | ✅ Fabien, 2026-11-24 |
| T2, précision | la plage active est « la contextualisation par segment sélectionné » ; on DÉSÉLECTIONNE pour revenir à la ligne complète | ✅ |
| E1 | la zone temporelle d'une card = sa LIGNE COMPLÈTE (toujours là : toute la durée, y cliquer lève la plage active) + UNE ligne segmentée (la piste principale que l'app déclare) ; toute autre ligne se déplie par un geste DÉDIÉ de l'utilisateur | ✅ position de Fabien — c'est bien de cela qu'il s'agissait (une « rangée » = une piste, pas un empilement de segments) |
| E2 | un ZOOM sur la zone temporelle de la card, pour plonger dans la ligne de temps et atteindre un segment trop petit — la ligne complète sert alors de repère de la fenêtre zoomée | ✅ Fabien (remplace « pas de zoom dans la file ») |
| E3 | hors page d'édition : regarder, se placer, déclencher, masquer | ✅ Fabien |
| E4 | monde Data : un geste produit une piste DÉRIVÉE, la piste mesurée intacte, chaque geste tracé | ✅ Fabien — précisé en ⑰ |
| E5 | un plan employé deux fois avec des traitements différents : l'emploi ne porte que la COUPE ; un traitement différent (noir et blanc, ralenti) est une AUTRE card, dérivée — deux rendus, deux cards | ✅ Fabien, 2026-11-25 (« Ok pour E5 ») |
| la coupe et la table des entrées | l'emploi d'un fichier par une card s'écrit dans la table commune des ENTRÉES (`INPUT_MODEL_MATCHING §6.13`) : c'est là que se range la coupe d'un fichier par une card | ✅ Fabien, 2026-11-25 (« Ok pour […] la table des entrées ») — la table elle-même est le chantier de la session « valeur d'un port » |

**⑯ Ce qu'est une ligne de la zone temporelle.** Soit une PISTE de marques (les tours de parole,
les séquences), soit les PLACEMENTS des cards filles sur l'axe de leur mère (les plans d'un film).
Les deux se dessinent pareil — un segment à sa place et à sa durée — et se cliquent pareil : la
plage active se pose ; si le segment est le placement d'une card fille, cette fille reçoit le
focus. La ligne complète n'est pas une piste : c'est l'axe lui-même (durée, tête de lecture,
fenêtre du zoom).

**⑰ Scinder n'est pas sous-segmenter — E4 n'empile rien.** SCINDER coupe un segment en deux au MÊME
niveau, sur la même ligne. Les gestes faits sur une piste mesurée s'accumulent dans UNE piste
dérivée — la piste source et la LISTE ordonnée des gestes (« on persiste la déclaration, pas les
valeurs ») —, et cette dérivée REMPLACE sa source à l'affichage, sur la même ligne, avec une
marque « retouchée » et le retour à l'original : le nombre de lignes ne bouge pas. Créer un niveau
en dessous (des sous-segments, piste fille d'une piste parente) est AUTRE CHOSE : un geste dédié
(un raccourci du type Ctrl+clic, à fixer avec l'interface), et la ligne créée reste repliée par
défaut (E1).

**⑱ La COUPE virtuelle — découper, raccourcir, réagencer un média dans toute app, sans toucher au
fichier (⏳ proposition).** Mesuré : WAMA ne sait pas découper un média aujourd'hui (aucun réglage
de bornes dans `wama/converter/*.py` : motifs `trim|start_time|-ss|clip_start|cut_`, zéro
résultat) ; la brique de ligne de temps sait déjà zoomer, montrer un repère d'ensemble et retoucher
des bornes (`transcriber/surfaces.py:82-84`, `media_timeline` : `zoom`, `minimap`,
`boundaries: 'retime'`). L'idée de Fabien est le modèle déjà posé, employé jusqu'au bout : la coupe
est une piste dérivée de segments GARDÉS, MASQUÉS ou AJOUTÉS (et réordonnés, là où la piste le
permet) sur l'axe de la source — ② (« une source, des pointages ») et ⑤ (masquer par ses bornes).
- La coupe appartient à l'EMPLOI du fichier par une card (l'entrée de la card), pas au fichier :
  deux cards peuvent couper différemment la même source.
- L'aperçu LIT à travers la coupe (il saute ce qui est masqué) ; c'est le montage simple, dans
  l'aperçu.
- Chaque app TRAITE son entrée telle que coupée : une étape COMMUNE matérialise la coupe avant le
  traitement (une fois, au commun, jamais par app) ; le Converter, dont c'est le métier, exporte
  le média réagencé. Dans le monde Data c'est déjà la règle (« calculer sur la restriction »).
- Le fichier source n'est jamais modifié ; retirer la coupe rend le média entier.
✅ Décidé le 2026-11-25 : l'emploi d'un fichier par une card s'écrit dans la table commune des
ENTRÉES (`INPUT_MODEL_MATCHING §6.13` : une entrée = un fichier + sa coupe), même convention
d'adresse que le lien de composition (10.7.11). La coupe y est la LISTE DES GESTES d'une piste
dérivée (⑰, marche ①ter) dont la source est la ligne complète du fichier — jamais des valeurs.

**⑲ Les plans détectés automatiquement (✅ serveur et assistant le 2026-11-25, ⏳ écran).** Un
PRODUCTEUR de segments du monde Médias : l'analyse
des changements de plan d'une vidéo remplit une piste « plans », sur laquelle on masque, on garde,
on réordonne. Comme tout producteur, il reste propre à son monde et passe par la route (une
fonction déclarée ; la librairie, s'il en faut une, par la route d'installation).
- **Ce qui est commun** (`common/utils/media_marks.py`) : les PISTES AUTOMATIQUES d'un média. Une
  app inscrit son producteur (`register_producer` : la piste qu'il remplit, les natures qu'il
  analyse, son analyse) depuis son module déclarant, avec sa fonction du catalogue — le commun
  n'en nomme aucun. La piste appartient au FICHIER, pas à une card : elle est rangée une fois par
  version du fichier, comme les pics fins de l'onde et par le même cycle, écrit une fois
  (`derived_json` : fichier dérivé au dossier caché, tâche commune CPU, « en file » et « échec »
  lus d'une marque de cache, parti avec son original) ; elle se lit par le lecteur commun des
  marques, pistes dites sur place (`media_tracks`, le pendant pour un média de
  `wama_data.frames.referential_tracks` pour un fichier de données). D'autres réglages que ceux
  qui l'ont produite la REMPLACENT.
- **Le premier producteur** : `converter.shots` (`converter/functions.py`) — le filtre `scdet` de
  ffmpeg, aucune librairie de plus ; les plans couvrent la vidéo sans trou, chacun dit la force de
  la coupe qui l'ouvre ; un plan plus court que la durée minimale rejoint son voisin. La piste
  déclare ses gestes (scinder, fusionner, étiqueter, masquer, réordonner, extraire), en piste
  dérivée : la détection reste intacte. Fonction au catalogue, donc nœud du Studio ; outil de
  l'assistant `get_file_marks`.
- **Mesuré le 2026-11-25** sur 15 des 49 vidéos que portent des cards (lecture seule, rien de
  rangé) : aucun trou ; 0,3 à 1,3 s pour une vidéo de moins d'une minute, 35 s pour 2 h 20
  (1 Go). Ces vidéos sont presque toutes des prises CONTINUES (un plan).
- **Le seuil par défaut vient d'une mesure À L'ŒIL** (revérification du même jour : les images de
  part et d'autre de chaque coupe, regardées). Le disque ne porte aucun film monté ; trois vidéos
  ont pourtant des coupes : un clip du banc des plaques (un montage de caméras de véhicules), une
  vidéo de démonstration, une séquence avec un pictogramme inséré en fondu. Au seuil par défaut de
  ffmpeg (10), le détecteur ne trouvait que 6 des 22 coupes du clip et 1 des 2 de la démonstration,
  et manquait les deux fondus ; les 13 candidates regardées entre 6 et 10 étaient TOUTES de vraies
  coupes ou de vrais fondus (des scènes qui se ressemblent — route, ciel, capot — notent bas).
  D'où le seuil par défaut à 6, et la règle des coupes proches : de deux coupes à moins de la
  durée minimale (un fondu se dit souvent en deux fois), la plus forte dit où le plan change.
  ⚠ Limite MESURÉE d'un seuil fixe : une caméra embarquée de 2 h 20, prise continue, rend 14
  fausses coupes au seuil de 10 et 66 au seuil de 6 (des changements de lumière) — une toutes les
  deux minutes. Le seuil par défaut sert les vidéos montées, celles qu'on coupe par leurs plans ;
  il se règle (`threshold`), et les fausses coupes se fusionnent. Trois vidéos ne sont pas un
  banc : la justesse sur un long métrage reste à mesurer.
- **⚠ Constat corrigé le soir même (prospection du détecteur, 2026-11-25) — deux choses dites
  ci-dessus étaient fausses.** (1) Le « clip du banc des plaques » n'est pas un montage : toutes
  ses images regardées (320, en planches), c'est une suite d'images échantillonnées où presque
  CHAQUE image change de lieu. « 6 coupes sur 22 » y mesurait donc autre chose qu'une justesse (la
  règle de ffmpeg — le minimum entre l'écart à l'image précédente et la variation de cet écart —
  écarte par construction une suite où tout change). Le seuil de 6 tient quand même, sur un TÉMOIN
  À VÉRITÉ CONNUE fabriqué pour l'occasion (30 extraits de 3 s de deux caméras embarquées, mis bout
  à bout hors de `media/` : 29 coupes franches, une sur deux dans la même caméra — même capot,
  autre lieu) : 28 sur 29 au seuil de 6, 26 au seuil de 10, aucune fausse. (2) Les fausses coupes
  de la prise continue ne sont pas « des changements de lumière » : images regardées, ce sont des
  SAUTS D'EXPOSITION de la caméra (un véhicule blanc entre, toute l'image s'assombrit en une
  image). C'est un pic isolé, comme une coupe. (Les comptes de la prise continue, refaits image par
  image et après fusion des coupes proches : 73 au seuil de 6, 15 au seuil de 10.)
- **Ce que la prospection a mesuré** (lecture seule ; 33 coupes de vérité connue sur trois vidéos,
  et la prise continue de 2 h 20, 100 588 images, où toute coupe est fausse) :

  | règle | coupes retrouvées | fausses sur 2 h 20 | durée d'analyse des 2 h 20 |
  |---|---|---|---|
  | aujourd'hui : écart entre images, seuil 6 | 32 / 33 | 73 | 48 s |
  | seuil 10 (défaut de ffmpeg) | 27 / 33 | 15 | 48 s |
  | + « pic face à ses 3 voisines de chaque côté » (×2,5) | 32 / 33 | 63 | 48 s |
  | écart diminué de l'écart des luminances moyennes, seuil 6 | 16 / 33 | 6 | 106 s |
  | image ÉGALISÉE avant comparaison, seuil 5 | 32 / 33 | 13 | 135 s |
  | CONTOURS comparés (les formes), seuil 2 (2 fausses aussi sur la vidéo de démonstration) | 30 / 33 | 4 | 217 s |
  | deux temps : candidates au seuil 6, confirmées par l'image égalisée (≥ 4) | 32 / 33 | 15 | — |
  | deux temps : candidates au seuil 6, confirmées par les contours (≥ 2) | 30 / 33 | 2 | — |

  Lecture : un pic comparé à ses voisines (l'« adaptatif ») ne sert presque à rien ici, parce
  qu'un saut d'exposition est lui aussi un pic isolé ; la luminance moyenne retranchée écarte les
  sauts mais aussi les coupes entre une scène claire et une scène sombre ; ce qui sépare, c'est de
  comparer les FORMES (contours) ou l'image rendue insensible à l'exposition (égalisée). Les deux
  coupes que les contours perdent sont les deux fondus d'un pictogramme incrusté, qui ne sont pas
  des changements de plan. Le coût n'est pas un obstacle : l'analyse simple va 175 fois plus vite
  que la lecture, et la confirmation ne concerne que les candidates (114 images sur 100 588) — la
  faire sur ces seules images, plutôt que par une passe entière (2,8 à 4,5 fois plus longue), est
  ⏳ à construire et à chronométrer. Limites : un témoin fabriqué de deux caméras, des coupes
  franches seulement, aucun fondu enchaîné ni film ; les durées ont été prises pendant qu'une autre
  mesure occupait la machine. Aucun modèle n'a été essayé (TransNetV2 est le candidat connu, non
  mesuré ici) : ⏳ décision de Fabien, la règle en deux temps d'abord.
- **La même porte pour ce qui se segmente tout seul** (📜 Fabien, le même jour : *« segmenter
  automatiquement ce qu'il est possible de segmenter automatiquement, comme les parties d'un
  morceau (intro, couplet, refrain, bridge) »*) : un producteur de plus, inscrit par l'app dont
  c'est le métier (le Composer), sans rien changer au commun. **Prospecté le 2026-11-25 : le modèle
  est déjà là.** SheetSage2 (au catalogue, appelé par le Composer et le Reader pour la partition)
  rend à chaque extraction la STRUCTURE du morceau — `labs['structure']`, que
  `sheetsage2_backend.extract_score` ne lit pas (il ne garde que la partition et `labs['beat']`).
  Mesuré sur trois morceaux de 5 à 6 minutes (un enregistrement public, deux générés) : 10 à 12
  parties nommées (intro, couplet, refrain, pont, interlude, outro),
  34 à 37 s par morceau, 3,5 Go de carte graphique ; avec, dans la même passe, les temps, les
  premiers temps, la tonalité et les accords. Non jugé à l'oreille, ni contre une vérité. Les
  autres candidats, pour mémoire (lus sur leurs pages le même jour, rien d'installé) : SongFormer
  (meilleur sur ses propres bancs, mais il dépend des poids de MuQ, sous licence non commerciale,
  et son code ne vient pas de PyPI) ; All-In-One (licence MIT, mais sa notice installe `madmom`
  depuis un dépôt git, ce que la route des librairies refuse). ⏳ Reste : garder ce que l'extraction calcule déjà (une piste « parties », une
  piste « mesures ») au lieu de le jeter, et un producteur qui le demande pour un audio sans
  partition.
- ⏳ Restes : montrer la piste sur une card (quelle entrée de la card pose son axe : le lecteur des
  ports, `port_fields`, avec la coupe de ⑱) ; le Describer légende une image toutes les 10 s, il
  pourrait légender une image par plan ; l'analyse automatique à l'import (aujourd'hui à la
  demande) ; un producteur sur la carte graphique passera par la file de son app ; l'inscription
  d'un producteur vit en CODE (`functions.py` de son app) — sa fonction a son manifeste, lui
  aucune facette : une app née d'un manifeste ne peut pas encore en inscrire un.

**⑳ Extraire et recomposer — deux gestes symétriques, déjà dans le modèle (⏳).** 📜 Fabien, le
même jour : *« un clic droit sur un segment pourrait permettre d'extraire le segment en une nouvelle
card ajustée à ce segment. Recomposer des cards pourrait les imbriquer dans l'ordre où elles sont
[…] tout ce côté édition simple via la ligne de temps et la file d'attente. »* EXTRAIRE est le
geste qui crée la card dérivée de ① : elle POINTE vers le segment (la source et ses bornes — une
coupe d'un seul segment, aucune copie du fichier) ; c'est un geste qu'une piste déclare
(`extract`), et il ne change pas la piste. RECOMPOSER est l'inverse : des cards rangées en SÉRIE
sous une card mère, l'ordre de la file faisant le montage (la loi d'agencement de 10.7.3 ③, la
place dérivée de l'ordre). Les deux ensemble donnent l'édition simple : la ligne de temps découpe,
la file réordonne.

**㉑ Ce qui se découpe déjà tout seul dans WAMA — cartographie du 2026-11-25 (🔄 forme décidée, première marche commencée, deuxième livrée).**
📜 Fabien : *« intégrer ça dans toute application qui traite des médias temporels […] pour le
Translator, le découpage des phrases et des paragraphes […] cartographier tout ce qui existe
actuellement pour envisager l'universalité et l'uniformité de tous ces mécanismes
d'auto-segmentation »*, et : *« ce travail servirait à l'annotation automatisée des vidéos, à
adjoindre aux évolutions de l'anonymizer et qui serviront le Detector »*. Relevé par une lecture
déléguée du code des trois mondes (chaque ligne citée ; recontrôlés à la main : les pistes
déclarées, le process optionnel, les tours de pyannote, le cache des temps, la chaîne d'un objet,
les sections d'une partition, les instants du Describer, le déclenchement de l'onde — le reste est
à relire avant de s'y appuyer) : une soixantaine de découpages automatiques, **sept pistes déclarées**
(Transcriber : tours, phrases, mots ; cam_analyzer : fenêtres, conflits, situations ; Converter :
plans). Le reste se range en quatre familles.

| famille | ce qu'on y trouve (domicile) | ce qui manque pour l'uniformité |
|---|---|---|
| **A. calculé et GARDÉ, mais pas déclaré comme piste** | Describer : une légende par image (`Description.frame_captions`) ; Composer : mots chantés datés (`input_lyrics_timed`), mesures posées sur l'audio (ligne `% wama-sync` de la partition) ; cam_analyzer : passages par voie (`LaneEvent`), tables d'insertion et de dépassement ; Reader et documents : pages, lignes lues, paragraphes ; Writer : sections | une déclaration (`Track`), rien à recalculer |
| **B. calculé puis JETÉ** | parties d'un morceau, temps, tonalité, accords (SheetSage2, ⑲) ; tours de parole bruts de pyannote (seul le locuteur de chaque phrase est gardé) ; présence d'un objet d'une image à l'autre dans l'Anonymizer (`detections.object_chain`, refait à chaque floutage) ; temps d'un audio (`audio_rhythm`, cache de 7 jours) ; sections d'une partition (`yue2_3b_backend.score_sections`) ; clignements du face_analyzer | le garder — une piste du FICHIER (`media_marks`) ou de la card |
| **C. découpe TECHNIQUE, à ne pas montrer** | audio long coupé à une pause pour un moteur, texte coupé pour une voix ou une traduction, fenêtres de débruitage, fragments de la mémoire | une seule règle écrite une fois : « couper à une pause (ou à une fin de phrase) sous une longueur maximale » existe en trois écritures pour l'audio (`workers._split_audio_chunks`, `speech_activity.pause_windows`, `speech_to_text_base.segments_from_words`) et en sept pour le texte (`tts_text.pause_segments`, `speech_render.split_text_into_chunks`, `translator._chunk`, `memory.index.split_text`, `document_text.read_segments`, `document_sections.split_sections`, `describer.text_backend`) |
| **D. le monde Data a déjà la boîte complète** | `wama_data/core/segmentation.py` : autour d'un événement, par condition, par état, par paires, avec hystérésis, marges, durée minimale — chaque fonction au catalogue avec ses réglages déclarés | c'est le modèle à suivre : une fonction déclarée, des réglages déclarés, des noms communs |

Ce que la lecture montre encore : **huit conventions de bornes** (`start`/`end`,
`start_time`/`end_time`, `t_enter`/`t_exit`, `t_start`/`t_end`, `t0_s`/`t1_s`, un rang d'image, une
plage de caractères, des paires de synchronisation) — la déclaration d'une piste sait déjà les
ramener aux noms communs ; **cinq moments de calcul** (dans la tâche de la card, à l'ouverture
d'une page, à la demande de l'assistant, dans la requête, dans le navigateur) ; des réglages
presque toujours écrits en constantes, sauf au monde Data. Un défaut vu au passage, ✅ corrigé le
soir même avec la déclaration de la piste (plus bas) : le Describer datait ses légendes
`rang × 10` secondes, même quand il avait étiré l'intervalle au-delà de 10 s.

**✅ Décidé par Fabien le 2026-11-25 (soir) — une seule forme pour tout ce qui découpe**
(📜 *« c'est l'usage que l'on rend optionnel et ça suffit, activé par défaut comme tu le
recommandes »* ; l'ordre ci-dessous validé le même soir ; SongFormer écarté tant qu'on peut faire
sans — *« on ne se rajoute pas de boulot inutile »* —, la question des licences non commerciales
étant portée par une autre session) **:**
- **L'analyse appartient au FICHIER, pas à la card** (⑲) : faite une fois, hors du travail de la
  card, donc sans allonger aucun traitement. Une règle sur le processeur (les plans : moins d'une
  seconde par minute de vidéo) peut tourner dès l'arrivée du fichier, par défaut, désactivable ; un
  producteur à modèle (les parties d'un morceau : 35 s et la carte graphique) seulement à la
  demande, ou quand une card en a besoin.
- **L'EMPLOI de la piste est un process de la card**, par le mécanisme existant (`ProcessSpec`,
  `toggle` : un process optionnel qu'une case active, son défaut étant celui du champ) : « par
  plans » pour le Describer (une légende par plan au lieu d'une toutes les 10 s), pour l'Anonymizer
  (un objet suivi ne traverse pas une coupe), pour l'Imager ; le process déclare la piste qu'il lui
  faut, et le squelette l'attend comme il attend un modèle absent.
- **Rapide / qualité, comme partout** (Auto, curseur, manuel) : rapide = la règle, sur le
  processeur ; qualité = un modèle SPÉCIALISÉ quand il existe (structure musicale, locuteurs, et un
  détecteur de plans appris si la règle ne suffit pas). Un modèle de vision généraliste n'est pas
  l'outil des BORNES (lent, imprécis dans le temps) ; il est celui des ÉTIQUETTES — nommer et
  décrire chaque segment une fois trouvé, ce qui est le métier du Describer, et le découpage d'un
  texte par le sens pour le Translator et le Writer.
- **L'annotation automatique d'une vidéo** (le Detector, `ROADMAP §17bis`) est alors la somme de
  pistes du même fichier : plans, présence de chaque objet (famille B), situations, légendes.
- **Ordre validé** : déclarer la famille A ; garder la famille B (la structure musicale d'abord) ;
  la règle en deux temps des plans (⑲) ; une brique pour la famille C ; puis les emplois « par
  plans ».

**Première marche de cet ordre — la famille A, 🔄 commencée le 2026-11-25 (deux pistes
déclarées, aucun stockage changé) :**
- **Describer — `captions`, « Images décrites »** (`describer/apps.py`) : les légendes des images
  d'une vidéo, en ÉVÉNEMENTS datés. ⚠ Leur instant était faux, corrigé dans le même geste : ffmpeg
  (`fps=1/intervalle`) rend l'image du MILIEU de chaque intervalle — mesuré sur une vidéo dont la
  luminance dit le temps, pour 2 s puis 5 s d'intervalle : (rang + ½) × intervalle, à une image
  près. Les légendes annonçaient `rang × 10` : 5 s trop tôt dans le cas courant, sans rapport avec
  la vidéo au-delà de 3 minutes (`video_backend.instant_of`). Aucune légende n'est rangée en base
  aujourd'hui (mesuré) : rien à reprendre. Manifeste réexporté, jumelle `describer_01` régénérée.
- **cam_analyzer — `lane_passes`, « Passages par voie »** (`cam_analyzer/apps.py`) : le temps
  qu'un objet suivi reste dans une voie, rangé par caméra (`LaneEvent`) et lu pour la session
  entière dans l'ordre du temps (`AnalysisSession.lane_events`), chaque passage nommant sa fenêtre
  par son rang. Lu sur les cinq sessions réelles : 28 148 passages (jusqu'à 11 532 par session),
  tous dans l'ordre, aucun rang hors de la fenêtre nommée ; l'index des pistes d'une session passe
  d'environ 0,1 s à 0,2 s. Les deux pistes se lisent par `get_item_marks`.
- **⏳ Pas déclarés, et pourquoi** : les mots chantés datés et les mesures du Composer portent sur
  DEUX audios de la même card (la source et le rendu) — une piste ne dit pas encore sur quel média
  elle court (c'est « quelle entrée pose l'axe », ⑲, avec la table des entrées — *levé pour les
  mesures le soir même : elles se rangent au FICHIER audio, deuxième marche ci-dessous*) ; les tables
  d'insertion et de dépassement du cam_analyzer ont trois instants par ligne, pas deux bornes ;
  les pages, lignes et paragraphes d'un document et les sections du Writer ne sont pas rangés en
  lignes (recalculés, ou écrits dans le rendu) — ils relèvent de la famille B.

**Deuxième marche — garder ce qui est jeté : la STRUCTURE d'un morceau, 🔄 livrée le 2026-11-25
(nuit), au FICHIER audio** (📜 Fabien : *« Ok pour ranger au fichier audio […] ça me semble le plus
logique »*).
- **Ce qui était jeté** : à chaque partition réduite (`extract_score`, `rendered_score`), le modèle
  de la tâche `audio-to-score` (SheetSage2) décode aussi les parties du morceau, sa grille de temps,
  sa tonalité et ses accords ; seule la partition était gardée.
- **Quatre pistes de l'audio**, déclarées par le Composer (`composer/functions.py`, fonction
  `composer.music_marks`), leurs clés et ce que portent leurs marques étant le CONTRAT du moteur
  (`common/backends/score_extraction_base.MUSIC_TRACKS`, `ScoreExtractionBackend.marks`) :
  `structure` « Parties » (`label` : intro, verse, chorus, bridge, interlude, outro — tels que le
  moteur les nomme ; corrigeables dans une piste dérivée), `measures` « Mesures » (`number`, `meter`,
  `tempo`), `tonality` « Tonalité » (`key`), `chords` « Accords » (`chord`).
- **Deux portes, un rangement** (`composer/utils/music_marks.py`) : un process de card qui fait
  déjà passer le modèle DÉPOSE ce qu'il a décodé aux pistes de l'audio qu'il lit (`keep` →
  `media_marks.deposit`, rien n'est recalculé — l'entrée du cover ou sa refusion, le rendu) ; un
  fichier jamais passé par là s'analyse pour lui-même (`tasks.music_marks_task`, file GPU de
  l'app, modèle amené par la route, déchargé aussitôt ; nœud du Studio, `get_file_marks`).
- **Ce que le commun a gagné** (`common/utils/media_marks.py`), pour tout producteur à MODÈLE :
  `analysis` — une passe remplit PLUSIEURS pistes (un fichier par piste, une seule mise en file ;
  une piste laissée vide est prête et vide) ; `task` — la tâche de l'app quand l'analyse ne tourne
  pas sur la file commune ; `on_demand` — l'analyse ne part que si SA piste est demandée par son
  nom, jamais parce qu'on liste les pistes d'un fichier (toute parole enregistrée est un « audio » :
  la lister n'occupe pas la carte graphique) ; `deposit` et `mark_failed` ; et UNE porte pour tout
  chemin reçu (`media_rel`, sur la garde commune de confinement
  `media_paths.resolve_under_media_root` — la fonction des plans, livrée le matin, rendait son
  chemin relatif à la main, sans garde : ramenée ici à la revérification). C'est la forme décidée
  plus haut : la règle tourne dès qu'on regarde le fichier, le modèle à la demande.
- **Mesuré sur trois morceaux** (un enregistrement public de 5 min 50, deux morceaux générés de
  5 et 6 min ; sorties brutes gardées hors de `media/`, non jugées à l'oreille) : 10 à 12 parties,
  139 à 159 mesures, une tonalité, 107 à 163 accords (141 à 239 lignes brutes : le moteur répète
  un accord à chaque mesure, la piste garde ses changements) ; 31 à 39 s et 3,4 Go de carte
  graphique par morceau ; les quatre pistes sont IDENTIQUES en partition complète et en mélodie
  seule (l'analyse demandée passe donc en mélodie seule, la notation la plus sûre — sur l'un des
  trois, la complète n'a rendu aucune partition). **Les 33 bornes de parties tombent
  toutes sur une barre de mesure** (écart 0,000 s) — une partie se dit donc aussi « mesures 24 à
  31 ». **La partition de la même passe nomme déjà ses parties** (une ligne `% intro`, `% verse`…
  avant la mesure où chacune commence) : ses 30 sections commencent toutes à la mesure où la
  partie commence dans l'audio, `number` étant le numéro de mesure de CETTE partition — une levée
  y est la mesure 1 (⚠ trouvé à la revérification : numérotée 0, elle décalait d'une mesure toutes
  les parties du morceau à levée). Deux parties voisines de même nom (deux couplets) n'y font
  qu'une section ; la piste de l'audio garde les deux.
- **La partition et les paroles** (📜 remarque de Fabien : *« la partition et les paroles aussi sont
  concernées par la structure »*, faut-il *« une nature audio_structure »* ?) : pas de nature
  nouvelle. Une nature dit ce qu'EST un fichier (audio, partition) ; la structure n'est pas un
  fichier, c'est une piste — et la même pour les trois : sur le temps pour l'audio (livré), en
  numéros de mesure pour la partition (elle la porte DÉJÀ, écrite par la même passe en lignes
  `% <partie>`, aux mêmes mesures : mesuré ci-dessus — il reste à la LIRE comme une piste), par
  ligne pour les paroles (un morceau généré se demande par sections, `[verse]`, `[chorus]` : une vérité
  à confronter à ce que le moteur détecte — pas fait, les consignes des deux morceaux mesurés
  n'ont pas été retrouvées en base). ⏳ Pour que la partition
  et les paroles portent la piste : l'axe d'une partition (`AXES` ne nomme pas la mesure) et une
  inscription par (clé, nature) — aujourd'hui une clé de producteur est unique.
- **Tempo et chiffrage** (📜 *« la structure pourra aider à la détection des changements de tempo et
  signature »*) : ils viennent de la même passe, mesure par mesure, sans la structure (`meter` dit
  par le moteur, `tempo` mesuré d'un temps fort au suivant ; None pour une mesure incomplète — un
  temps isolé en bout d'audio donnait 400 et 1 500 à la minute). Sur les trois morceaux : aucun
  changement de chiffrage ; un changement de tempo net sur l'enregistrement public (93 → 106 à la
  mesure 112, 287,8 s), AU MILIEU d'une partie, et un ralenti dans la coda d'un morceau généré
  (190 → 150), moins de 4 s après le début de sa dernière partie. Non jugé à l'oreille ; ⚠ les deux tombent vers 285 s
  et le moteur travaille par fenêtres de 300 s — un artefact de raccord n'est pas écarté. La
  piste « changements de tempo » (une règle sur `measures`) n'est pas construite.
- **✅ L'EMPLOI par une card (2026-11-26, lecture)** : une card lit, avec les pistes que son app
  déclare, celles des fichiers médias qu'elle porte (`media_marks.card_tracks`) — clé
  `<place>.<piste>`, la place étant le PORT qui garde le fichier (`port_fields` : colonne
  déclarée, homonyme, ou table commune des entrées), sinon le champ d'un résultat
  (`audio_output`, `output_video`) ; deux audios d'une même card ne se confondent donc pas
  (`work_audio.structure`, `audio_output.structure`), ce qui répond à « quelle entrée pose
  l'axe » sans colonne de plus. Rien n'est copié sur la card ; aucune piste d'un fichier n'est
  la piste principale (celle-là, l'app la déclare). `get_item_marks` les rend, et met en file
  l'analyse d'une piste de fichier qu'on lui NOMME (la règle de `get_file_marks`). Mesuré en
  lecture seule sur 569 cards réelles de 16 apps : 440 portent un média qu'un producteur sait
  analyser (places : `work_audio`, `work_file`, `work`, `output_file`, `audio_output`,
  `output_video`, `native_outputs`…) ; AUCUNE piste de fichier n'est encore prête (aucune
  analyse n'a tourné : services pas relancés) ; l'index des pistes d'une card coûte 8 ms en
  médiane — 62 ms avant d'avoir remplacé, pour les chemins RANGÉS par la card, la garde qui
  résout les liens (une lecture du disque par dossier) par la règle pure des chemins rangés
  (`file_references.relative_to_media`) ; ~200 ms pour une transcription, par ses pistes
  DÉCLARÉES (tous les mots lus et recopiés : `transcriber/views._editor_segments`) ; le
  premier appel d'un processus paie le chargement des fonctions (`load_all`, ~15 s).
- **✅ 2026-11-26 — décisions de Fabien du même jour, et ce qu'elles ont donné** (📜 *« Peut-on
  ajouter la lecture en boucle au Transport […] ça servira partout »* ; *« la piste doit suivre le
  médias concerné par la preview »* ; *« Pour les fichiers d'entrée, on analyse à l'ajout de la
  card. Pour un média généré, dès que le média est généré »*) :
  - **La lecture EN BOUCLE, à l'axe** (`wama-axis.js`) : il porte une SÉLECTION — des plages de
    son temps posées par une vue (`setSelection`, triées, fusionnées quand elles se touchent) — et
    la boucle la parcourt dans l'ordre, revient à la première, à l'envers en lecture arrière ;
    sans sélection, tout l'axe (`setLoop`, `toggleLoop`, Maj+L, déclaré au registre des
    briques). Le bouton est sur TOUT transport (`loop: false` le retire) : surface, visionneuse,
    magnéto du monde Data. La liste des segments dit à l'axe le segment choisi. ⏳ la sélection
    MULTIPLE (Ctrl+clic, Maj+clic, petit sélecteur sans clavier, comme sur les cards) se fera sur
    la zone temporelle : l'axe la prend déjà (plusieurs plages).
  - **La piste principale d'un FICHIER** : un producteur la déclare (`Track.main`, une par nature
    — les plans d'une vidéo, les parties d'un morceau) ; la face de l'aperçu qui montre un média
    porte ses pistes et sa principale (`media_marks.face_marks`, `marks` de la réponse de
    l'aperçu) : la ligne segmentée suit le média montré — l'entrée, la refusion, le rendu du
    Composer ont chacun les leurs. La principale qu'une app DÉCLARE pour ses données (une
    transcription) reste celle de sa face.
  - **L'analyse à l'ARRIVÉE d'un fichier sur une card** (`media_marks.schedule_on_arrival`) : le
    récepteur commun des fichiers d'une card (celui des copies de lecture, `video_compat`) la
    déclenche, quelle que soit la voie — une entrée déposée, un résultat rendu. Toute RÈGLE part
    pour tout fichier de sa nature ; une analyse à MODÈLE pour les apps qui la demandent
    (`Producer.apps` : la structure musicale pour le Composer, pas pour la parole du
    Transcriber), une fois par version et par passe. ⏳ pendant la génération (`during_preview`) :
    un média partiel change à chaque instant, son analyse serait refaite d'autant — après.
    ⏳ désactivable (la décision « emploi optionnel activé par défaut ») : le réglage reste à poser.
  - **Un texte sans temps** : ses pages et paragraphes sont une piste sur l'axe `page` ou `text`
    (déjà nommés, `catalog/marks.AXES`) — un producteur de la nature `document` ; et sa lecture
    audio (le bouton de lecture de tout texte) lui donnerait un temps. ⏳ les deux.
  - **Les GESTES** (masquer, scinder, étiqueter : rejoués par `read_derived`) attendent leur
    rangement : la coupe se range dans la table commune des entrées (décision du 25/11), qu'un
    port gardé par une COLONNE n'atteint pas encore (mesuré le 26/11 : seul l'avatar de
    l'avatarizer y vit). ⏳ **Proposition (a'), d'accord avec la session qui porte la table, à
    valider par Fabien** : la ligne d'`ElementInput` devient l'EMPLOI d'un port par une card et
    gagne `edits` (JSON, défaut `{}` en base : le code en service crée des lignes sans le
    connaître) ; un port gardé par une colonne a une ligne d'emploi SANS fichier, qui ne porte que
    ses gestes, le fichier restant lu dans sa colonne ; au portage de l'app, le fichier entre dans
    CETTE ligne — rien à rapatrier. Écarté : une table à côté (un second chemin, à rapatrier
    ensuite). À tenir avant : les lecteurs d'un fichier (`port_files`, `port_value`), le retrait,
    la copie et le balayage des orphelins ignorent une ligne sans fichier pour le fichier et la
    gardent pour ses gestes ; un test générique (une coupe sur un port à colonne et sur un port
    de la table, relue, dupliquée, libérée avec la card). Hors de (a') : les gestes sur la piste
    d'un RÉSULTAT (`audio_output` n'est pas un port) — question ouverte.
    **Concile du 2026-11-26 (4ᵉ consultation, cinq avis, consultatif)** : (a') accepté par trois
    avis sur cinq, sous conditions — dont une qu'aucun de nous n'avait vue : la liste `edits` d'un
    FICHIER sert plusieurs pistes (parties, mesures, tonalité, accords), chaque geste doit donc
    NOMMER sa piste ; une contrainte d'unicité (card, port, rang) ; le test de la migration (le
    fichier d'un port porté entre dans la ligne d'emploi existante). Contre : la ligne sans fichier
    est « un fantôme » (deux avis — l'un propose un objet d'EMPLOI abstrait). Les résultats : même
    table avec un CÔTÉ (entrée / sortie) plutôt que des « ports de résultat ». La ligne segmentée
    qui suit l'onglet : risque de désorientation, d'où le NOM de la piste affiché à côté et la
    plage active qui ne se lève pas au changement d'onglet. L'analyse à modèle à l'arrivée : un
    réglage UTILISATEUR global, pas par card. La boucle : désaccord (sélection changée appliquée
    tout de suite, ou au cycle suivant ; sélection levée = boucle sur tout l'axe, ou arrêt). Ctrl+Z
    obligatoire sur la card, par retrait du dernier geste de la liste (le même que la page
    d'édition). L'état d'analyse et « Analyser » au volet, pas sur la card ; aucun geste en
    mosaïque ; le ZOOM avant les gestes (139 mesures sont illisibles sans lui). Ordre : l'avis le
    mieux classé (unanime) met la zone en LECTURE SEULE d'abord, puis (a') avec la piste par geste
    et l'annulation — le décideur tiré (un petit modèle) a recopié l'ordre inverse : écarté.
    Maquette (artefact « Ligne de temps sur la card », quatre planches sur marques réelles) faite
    le même jour, à valider.
  - **✅ Décisions de Fabien du 2026-11-28** (sur le concile et la maquette) :
    - *La boucle suit la sélection tout de suite* (📜 « quand la sélection change, la boucle
      s'ajuste de suite ») : hors du segment qu'on vient de choisir, la lecture repart à son
      début ; un segment ajouté plus loin est parcouru à son tour, la lecture reste où elle est ;
      le segment sous la tête de lecture désélectionné, elle repart au début du PREMIER segment
      choisi. Livré le jour même (`wama-axis.js`, `setSelection`) ; sélection levée : la boucle
      parcourt tout l'axe, sans saut.
    - *L'ordre* : la zone temporelle en LECTURE SEULE d'abord, puis le rangement des gestes.
    - *La place de la zone* (📜 « comme on veut en faire une brique autonome complète et
      réutilisable partout, je pense qu'il vaut mieux la mettre en-dessous et repliable
      rapidement, voire même repliée par défaut ») : SOUS l'aperçu, pas dedans ; repliable d'un
      geste, repliée par défaut ; la ligne de transport reste dans l'aperçu — une zone repliée ne
      change rien à l'aperçu d'aujourd'hui. À ajuster à l'usage.
    - *La densité* : elle s'applique à la zone comme à l'aperçu. ✅ confirmé par Fabien le
      28/11 (📜 « Ok pour 1 et 2 ») : pas de mode de plus — la zone suit l'aperçu (là où il est
      montré : card détaillée, volet, visionneuse), son repli étant gardé d'une fois sur l'autre.
    - *Le rangement des gestes* (proposition (a') ci-dessus) : ✅ validé par Fabien le 28/11
      (même message), avec les conditions du concile — chaque geste NOMME sa piste, unicité
      (card, port, rang), test de la migration. ⏳ à construire après la zone en lecture seule,
      la session qui porte la table des entrées prévenue d'abord.
    - *Le rangement et le monde Data* (📜 « attention à garder un minimum d'alignement avec ce
      qui est fait dans le monde data ») : mesuré le 28/11 — la FORME est déjà la même. Un
      segment est une LIGNE : ses bornes d'abord, puis ses colonnes. Le `.wdat` range `start`,
      `end` (un événement : `time`) puis les colonnes de données (`containers/wdat.py:93`) ; le
      `.trip` hérité `startTimecode`, `endTimecode` ; le lecteur du monde Data rend les deux sous
      `start` / `end` / `time` (`wama_data/frames._session_rows`), les noms communs des marques ;
      les indicateurs d'un segment sont des colonnes de plus sur sa ligne, et l'étiquette du
      codage la colonne `label`. La piste d'un média est rangée sous cette forme même (lignes
      `start`, `end`, puis `label`, `number`, `meter`, `tempo`…). Ce qui diffère est le
      CONTENANT (un fichier dérivé JSON à côté du média, une table du `.wdat`), pas la forme :
      une piste de média s'exporte en table de segments sans traduction, et un indicateur par
      segment y serait une colonne de plus. Et deux choses distinctes à ne pas confondre : les
      PISTES (ce que l'analyse a trouvé) accompagnent le FICHIER ; les GESTES (ce qu'une card en
      fait : masquer, couper, renommer) accompagnent l'EMPLOI du fichier par la card — la table
      des entrées côté Médias, le `.wdat` de travail côté Data, sous la même forme (une liste de
      gestes rejouée).
  - **✅ 2026-11-28 — la ZONE TEMPORELLE en lecture seule, premier jet (E1, E2)**.
    - *Servir les pistes à la page.* La face de l'aperçu nomme ses pistes sous les clés de la
      CARD (`media_marks.card_face_marks`) : celles du fichier montré (`<place>.<piste>`) et, sur
      la face qui montre l'AXE de la card — le média de son entrée —, celles que son app
      déclare ; ces dernières sont DITES sans être lues (un aperçu se demande pour chaque card
      d'une file, et une transcription porte des dizaines de milliers de mots : leur nombre vient
      avec leurs lignes). `held` dit si la card lit leurs lignes (un fichier qu'elle ne porte pas :
      l'index seul). Les LIGNES viennent d'une route sœur de l'aperçu, `common:unified_marks`
      (`/common/marks/<surface>/<clé>/`, même adresse, même règle d'accès — `_viewed_item`), sur
      le corps de l'outil `get_item_marks` (`media_marks.marks_answer`, désormais commun) :
      marques ALLÉGÉES (`light_mark` : les bornes et ce que la piste déclare, un texte coupé à
      120 caractères, rien de ce qui sert à suivre une marque), pages de 2 000 (5 000 au plus),
      fenêtre `start` / `end` ; une piste de fichier pas encore analysée répond son état, une
      règle part d'une page qui s'ouvre, une analyse à MODÈLE ne part pas d'un dépliage. Au
      passage, une piste lue entre deux bornes ne lit plus qu'elle (`read_span` les lisait
      toutes).
    - *La vue.* La ligne de temps commune (`wama-timeline.js`, « montable hors surface » depuis
      le 21/10) gagne les PISTES plutôt qu'une seconde vue n'apparaisse : `cfg.tracks` — une
      ligne par piste, sur canevas (aucun élément par segment), la marque sous le pointeur
      retrouvée par le temps ; la teinte de chaque marque est celle que sa piste DÉCLARE
      (`colorOf` : catégorie dans l'ordre d'apparition, sévérité par ses trois repères, intensité
      de sa borne calme à sa borne critique, deux tons alternés sans attribut coloré — les
      teintes sont celles que WAMA montre déjà, palette des locuteurs de l'aperçu et bande de
      qualité, tenues égales par un test) ; le texte de la marque dans le segment quand il est
      assez large, ses bornes et ses attributs au survol ; `overview` — la LIGNE COMPLÈTE (l'axe :
      durée, tête de lecture, plages choisies, fenêtre du zoom ; y cliquer place la lecture et
      LÈVE la sélection, y glisser promène la fenêtre) ; `wave: false`, `window: 'all'`,
      `minView`, `wheel: 'ctrl'` (dans une file la molette fait défiler la page), boutons
      « boucle » et « plusieurs ».
    - *La sélection.* Un clic choisit un segment et y place la lecture (un second clic sur le
      seul segment choisi le lève) ; Ctrl+clic — ou le sélecteur « plusieurs », pour qui n'a pas
      de clavier — l'ajoute ou le retire ; Maj+clic prend la plage depuis le dernier clic. C'est
      la sélection de l'AXE (`setSelection`) : la boucle la parcourt, avec les règles du 28/11.
      Une sélection vit sur UNE ligne à la fois.
    - *La brique* (`wama-time-zone.js`, mécanisme `time_zone`) : un titre replié (« Ligne de
      temps — Parties · 12 · + 3 pistes ») sous le média ; repliée elle ne crée aucun axe et ne
      lit aucune marque (un son n'est posé sur un axe qu'à l'ouverture — une file montée n'en
      crée toujours aucun) ; dépliée, la ligne complète, la piste principale, et une pastille par
      autre piste, qui la déplie et lit ses lignes à ce moment. Une piste plus longue qu'une page
      se relit par la FENÊTRE montrée (« zoomer pour tout voir »). Elle ne se montre que si la
      card lit des lignes et qu'une piste en a (ou en aura sans qu'on le demande) : un son dont
      rien n'a été analysé n'a pas de ligne de temps à déplier. Montée par l'afficheur de faces
      commun (`media-preview.js`, `faceViewer`) : card détaillée, volet, échange de l'assistant ;
      elle est DANS l'hôte de l'aperçu, donc absente là où il est masqué. Le repli se retient
      par NAVIGATEUR (`localStorage`), pas encore par compte. Le clic d'une vue qui suit ses
      gestes n'est plus un geste de sélection de la card (`wama-queue-dnd.js`).
    - *Vu au navigateur* : geste nocturne `common.preview_time_zone` (élément fictif servi par la
      page, 15 gestes, capture lue), joué sur un serveur jetable ; ses verdicts tombent sous
      leurs mutations (le script servi modifié à la volée, rien sur le disque).
    - *⏳ Restes de la zone* : la VISIONNEUSE (elle a son propre rendu) et une surface ; le repli
      gardé par compte ; lancer une analyse à modèle depuis la zone (le concile la veut au
      volet) ; la piste principale d'une transcription n'est pas colorée (`sentences` ne déclare
      pas `color_by`) ; la ligne complète ne montre pas encore la piste principale en fond ; une
      piste de plus de 2 000 marques ouvre sur ses 2 000 premières ; les gestes (masquer,
      scinder, étiqueter) et Ctrl+Z, après leur rangement.
  - **✅ 2026-11-29 — les GESTES rangés dans l'emploi du fichier (proposition (a'), fonctionnel)**.
    - *Le rangement* (`INPUT_MODEL_MATCHING §6.13`, « La ligne est l'EMPLOI d'un port ») : la
      ligne d'`ElementInput` gagne `edits` — `{'file', 'tracks': {clé de piste: [gestes]}}`. Les
      trois conditions du concile : chaque liste NOMME sa piste ; l'unicité (card, port, rang)
      est celle de la table ; le test de la migration (`port_fields.adopt_file` : le fichier d'un
      port qui rejoint la table entre dans la ligne d'emploi existante — la forme d'avant l'aurait
      sauté). Un port que garde une colonne a une ligne sans fichier, le temps de ses gestes ;
      tout lecteur d'un fichier l'ignore. Des gestes posés sur un fichier remplacé ne se lisent
      plus. La copie d'une card garde sa coupe ; deux cards coupent chacune à leur façon le même
      fichier, dont la piste n'est jamais modifiée.
    - *Poser un geste* (`media_marks.edit_card_track`) : la piste de card `<place>.<piste>`
      désigne son emploi (`card_uses` : le port, le rang) ; le geste passe par la porte des gestes
      (`marks.extend_edits` : refusé s'il ne peut pas se faire, la piste ne le déclare pas, la
      marque n'est pas là), daté et signé (`on`, `by`) ; `undo` retire le DERNIER geste de la
      piste (le Ctrl+Z demandé par le concile), `reset` les retire tous. Refusé et DIT : la piste
      d'un résultat (pas d'emploi), une piste déclarée par l'app (une transcription se corrige
      sur sa page), une piste pas encore analysée.
    - *Lire* : la piste se lit telle que la card la MONTRE — `marks_answer(edits=card_edits(…))`,
      la dérivée à la place de sa source (index compté sur la dérivée, `edited` = nombre de gestes ;
      marques `masked`, et `touched` pour la marque « retouchée »), pour l'assistant
      (`get_item_marks`) comme pour la page (`unified_marks`). Une card sans geste coûte une
      requête de plus.
    - *Les deux portes, un corps* : l'outil `edit_item_marks` de l'assistant et la route d'action
      `common:api_marks_edit` (`POST /common/api/marks/<surface>/<clé>/edit/`) ; il faut pouvoir
      MODIFIER l'élément (`scoping.can_edit`), le voir ne suffit pas.
    - *⏳ Restes* : les gestes À L'ÉCRAN (la zone les dessine déjà — hachuré, « retouché » — mais
      n'offre encore aucun bouton) ; la COUPE matérialisée avant un traitement et lue par l'aperçu
      (②fonc : aujourd'hui un segment masqué reste traité et joué) ; les gestes sur la piste d'un
      résultat (un côté entrée / sortie de la table, à décider) ; `extract` (une card dérivée
      ajustée au segment) ; le monde Data (`.wdat` de travail).
- **⏳ Restes** : les temps (`beat.lab`) ne sont pas gardés en piste (les mesures le
  sont) ; les noms de parties sont ceux du moteur, en anglais ; aucune pièce classique sur le
  disque pour dire ce que vaut ce découpage hors de la chanson ; relance des services et passage
  réel par un worker ; la suite « charger le modèle d'une tâche pour une passe, le décharger » est
  écrite une fois de plus dans le Composer (ses glus de partition, de pistes et de paroles la
  portent chacune) — une brique du squelette la porterait.

**L'ordre, revu à la demande de Fabien — le fonctionnel d'abord.** Les questions restées ouvertes
après 10.7.13 étaient des questions de MODÈLE (ce qu'est une ligne, dérivée ou niveau en dessous,
qui porte la coupe) : elles se règlent par la construction et ses tests, pas par des images. Les
maquettes viennent juste AVANT la première marche d'interface, par le skill de design, en artefacts,
dessinées sur des marques réelles que le fonctionnel saura alors rendre.

| marche | contenu | dépend de |
|---|---|---|
| ①bis ✅ (2026-11-24) | la DÉCLARATION d'une piste dit tout ce que l'écran et les gestes auront à savoir : piste principale (E1), échelle de couleur et attribut coloré (T8), gestes permis, édition dérivée ou en place (E3, E4) — Transcriber, cam_analyzer, pistes d'un `.wdat` ; registre et facette du manifeste. Livré : `Track.main`, `color_by` + `scale` + `steps` (catégorie, sévérité, intensité), `gestures`, `edits` (`common/catalog/marks.py`), contrôlés à l'enregistrement. ⏳ restes : la sévérité d'une phrase du Transcriber se calcule encore dans le script (`wama-segments.js:67-73`) ; la piste principale d'un `.wdat` n'est pas dite ; la jumelle du Transcriber à régénérer | rien — tout est décidé |
| ①ter ✅ (2026-11-25) | la PISTE DÉRIVÉE : une source + une liste de gestes, rejouée par le lecteur commun ; la « ligne effective ». Livré (`common/catalog/marks.py`) : un geste est une DONNÉE (`gesture`, `was` — les bornes de sa cible au moment du geste, l'« avant » de la trace —, `mark` — le rang où elle était —, ce que le geste demande, et qui / quand) ; il désigne sa cible par sa PLACE, pas par un rang ni des bornes exactes — la règle que WAMA applique déjà aux corrections humaines de détections (`utils/detections.apply_corrections` : « vivre à part pour survivre à une détection relancée »), au même seuil de recouvrement (`CORRECTION_MIN_IOU`, mesure `utils/intervals.overlap_ratio`) : un geste survit donc à une piste remesurée ; `read_derived` / `apply_edits` rejouent la liste sans toucher à la source et rendent un COMPTE RENDU par geste qui ne s'est pas fait tel quel — SAUTÉ (sa marque n'est plus là, la piste ne le déclare pas), jamais fait à côté, ou fait sur une marque dont les bornes ont bougé (`was`, `now` : à montrer pour qu'on le revoie) ; `extend_edits` est la porte d'entrée d'un geste dans une liste (refusé s'il ne peut pas se faire) ; défaire = retirer de la liste ; une marque dérivée dit d'où elle vient (`source_ranks`, les rangs des marques de la source — pas `source`, que le monde Data emploie déjà sur un segment pour son origine d'avant une marge, `segmentation.margins`), les gestes qui l'ont changée (`touched`), si elle est masquée ; une marque ajoutée a pour origine le nom de son geste (`add`), comme une production du Segmenter celui de son mode ; `effective_line` rend ce qui reste après les masques, chaque segment à sa place ; `violations(…, edits=)` contrôle la contrainte sur la dérivée. Avec : aucun attribut ne se lit sous un nom que le lecteur écrit (`RESERVED`, contrôlé à la déclaration ; une colonne `masked` ou `parent` d'un fichier de données se lit `masked_`, `parent_`) ; un événement ne déclare ni scinder, ni fusionner, ni retailler ; « dérivée » réservé à source + gestes, les tours de parole sont une piste CALCULÉE (registre : `rows = computed`). ⏳ restes : OÙ se range la liste (la table des entrées pour une coupe ; le `.wdat` de travail d'une card du monde Data) ; les pistes FILLES d'une piste dérivée gardent les rangs de la source (`source_ranks` permet de les suivre, rien ne le fait encore) ; aucune interface | ①bis |
| ①quater ✅ (2026-11-25) | la lecture d'une piste bornée à une plage (la PLAGE ACTIVE côté serveur, ⑧) ; l'outil de l'assistant qui rend les marques d'une card. Livré (`common/catalog/marks.py`) : `read_span` pose la plage par ses bornes ou par UNE marque (piste et rang — le segment cliqué) et rend, pour chaque piste de la card, les marques qui y sont ou la traversent (`bounded` : leur RANG dans la piste entière, la marque TELLE QUELLE, et `inside` — elle y tient, ou elle déborde l'une de ses bornes) ; c'est une sélection, rien n'est rogné ni calculé (calculer sur la plage reste le geste explicite de ⑨, au Segmenter). BORNES : une marque qui ne fait que toucher la plage n'y est pas — la convention de la contenance (`_holder`) et de la partition, celle de la plage native visée en base (`numrange`, `&&`) ; `overlapping` du Segmenter, lui, compte les bornes (preuve croisée : `wama_data/core/tests_segmentation`) ; en deçà de la tolérance deux bornes sont la même ; un segment ouvert court toujours ; une plage réduite à un instant (celle d'un événement) rend ce qui le contient. PARENTÉ avant le temps : posée par une marque, la plage rend dans les pistes qui DESCENDENT de la sienne les marques dont elle est la parente ou l'aïeule, et sa marque parente à chaque étage au-dessus — décidé sur mesure (462 transcriptions réelles, 158 183 phrases : par le temps seul, 5 % des phrases ne retrouvaient pas exactement leurs mots — 10 098 mots sans durée posés sur la borne de fin de leur phrase, 7 007 rendus à la phrase voisine ; par la parenté, sur un échantillon de 6 800 phrases de ces transcriptions et 56 fenêtres de 5 sessions du cam_analyzer, chaque plage rend exactement ses marques filles, et dit débordantes celles qui sortent de ses bornes — 78 conflits, 2 mots). Une piste lue dérivée (`edits`) se borne telle qu'on la montre. `outline` rend l'INDEX des pistes d'une card (10.7.11 : ce que chacune dit d'elle-même — `describe`, que lit aussi le registre `tracks` —, le nombre de ses marques, leur étendue ; une fin ouverte reste inconnue). Les pistes d'un fichier de données se bornent par le même lecteur (`wama_data/tests_frames`). OUTIL : `get_item_marks` (`tool_api`, lecture, garde d'ownership des lectures d'un élément — `_foreign_item`, écrite une fois pour `get_item_detail`, `get_item_result` et lui) : sans piste, l'index des pistes (et, avec une plage, le nombre de marques de chacune dans la plage) ; avec une piste, ses marques, entières ou bornées par `start`/`end` ou par une marque d'une autre piste, par pages (100 au plus : mesuré, 200 phrases dépassaient le budget d'un résultat d'outil). Il ne nomme aucune app : le modèle d'un élément est celui du journal (les trois mondes), les pistes celles que l'app déclare. ⏳ restes : sous une piste DÉRIVÉE la parenté n'est pas suivie (ses rangs sont ceux de la source — le reste de ①ter) ; une card du monde Data n'a pas encore de modèle, ses pistes ne se lisent que du fichier ; les cards DÉRIVÉES dont le pointage recouvre la plage (⑧) attendent le lien de composition (T7) ; aucune interface | ①bis |
| ②fonc | la COUPE portée par une entrée, sa matérialisation commune avant traitement, l'export du Converter (⑱) | ①ter ✅ ; la table des entrées (décidée le 2026-11-25, à construire par la session « valeur d'un port ») |
| ③fonc ✅ (2026-11-25) | le producteur automatique de plans (⑲). Livré : les pistes automatiques d'un média au commun (`common/utils/media_marks.py` : producteurs inscrits par leur app, piste rangée une fois par fichier par le cycle des pics fins — `derived_json` —, lue par le lecteur commun), le producteur `converter.shots` (ffmpeg), l'outil `get_file_marks`. ⏳ restes : la piste montrée sur une card (avec ②fonc), la justesse sur un film monté, la confirmation des candidates par les formes (mesurée, ⑲) ; ✅ les parties d'un morceau, ses mesures, sa tonalité et ses accords gardés au fichier audio le 2026-11-25 (㉑, deuxième marche : premier producteur à MODÈLE — une passe pour plusieurs pistes, sur demande, ou déposée par le process qui l'a déjà calculée) | ①bis |
| ④fonc | le résumé d'un lot sur ses cards filtrées, les facettes déclarées (T3, T4) | — |
| ⑤fonc | les préalables du monde Data (T5 : participant, assemblage d'un lot) | décisions du monde Data |
| puis | les maquettes ; la zone temporelle ; la barre de lot ; le Data Analyzer ; la page d'édition commune ; le film | le fonctionnel ci-dessus |

---

## 11. Trous prioritaires (liste actionnable, confrontée au code)

> **Passe de confirmation du 2026-08-22.** Les statuts ci-dessous ont été re-mesurés contre le
> code, pas relus. Résultat : **2 trous étaient CLOS sans que la table le dise** (19, 21), **1
> était faux sur ses chiffres ET sa liste** (2 — avatarizer n'avait jamais adopté la brique
> qu'on lui attribuait), **1 avait changé de camp** (24 : le générateur est normalisé, le trou
> est passé au parc existant). Les autres re-mesurés (23, 25, 26) sont **exacts** — 25 au
> détail près (4+2+1+1 = 8 doubles inclusions, inchangé).
>
> Leçon récurrente : une table de trous se périme **par le haut** — ce sont les lignes qu'on a
> refermées sans y revenir qui trompent, plus que celles qu'on n'a pas traitées. Re-mesurer
> avant de planifier, jamais l'inverse.

| # | Trou | Facette | Nature |
|---|---|---|---|
| 1 | ✅ **fait (2026-08-11, §10.1)** — describer `input_types` `text`→`document` : le port travail porte `document`, le port prompt fantôme a disparu | F2 | ✅ |
| 2 | ✅ **clos comme trou d'adoption — RE-MESURÉ 2026-08-31 : `context:'batch'` est à 10/10** (avatarizer compris, `index.html:367` — la ligne précédente « 5/10, avatarizer jamais » était périmée par le bas ; 3ᵉ recomptage de cette ligne, toujours faux). Le générateur émet désormais l'ouvreur de lot COMPLET (`onBatchSettings` + `settingsModal context:'batch'`, §S2ter). Le déficit RÉEL a changé de nom : le **cycle complet** `settingsModal` n'est qu'à **2/10** (8 apps gardent leur coquille + save maison) — c'est la ligne « cycle » de la table F3, pas celle-ci. ✅ *Cycle complet 10/10 au 2026-09-26 (transcriber rallié, `transcriber/js/index.js:430` ; relevé le 2026-10-31)* | F3 | ✅ re-qualifié |
| 3 | studio `renderNodeParams` appauvri (réinvente WamaParams en dégradant) — **re-mesuré le 2026-10-11 et élargi** : le studio projette TROIS sources (schéma d'app, `ParamSpec`, listes de nœuds intégrés) vers son format propre, et coerce les fonctions sans bornes ; la route qui le résorbe dans tous les mondes est le **§10.6 point 3.3bis** (marche R1) — ✅ **soldé le 2026-10-12** : `WamaParams` pour tous les nœuds, une porte commune, `REMOVAL_LEDGER R116` | F3/F8 | ✅ résorbé (§10.6 3.3bis R1) |
| 4 | ✅ **périmé (2026-07-30)** — le front consomme bien `?side=during` (`wama-inspector.js::_startDuring`). Trou RÉEL reformulé : l'**émission** de partiels n'existe que dans le composer (1/10). ✅ *Émission adoptée par le parc : 10/10 apps émettent depuis le 2026-10-06 (§F3b ; `app_registry.py` : 10 `during_preview=True`, critère `during_preview` ; relevé le 2026-10-31)* | F3b | ✅ adoption |
| 5 | `select_model()` : composer, transcriber, imager, **reader** (2026-07-31, `61a666f`). Reclaim VRAM ✅ **unifié** (cf. F4). Ce qui restait n'était PAS un trou : enhancer/avatarizer/synthesizer n'ont **aucune sélection automatique à faire** (l'utilisateur désigne, ou le modèle vit hors process) ; describer = unification différée par AGENTS.md (Phase 4) ; anonymizer = `select_best_models()` couvre un **jeu de classes avec plusieurs modèles** là où la brique n'en choisit qu'un, et lit déjà le catalogue → sur-ensemble légitime | F4 | ✅ pour l'essentiel |
| 5b | **Capacités canoniques** ✅ (2026-07-31, `8ffac24`) : `inputs_required/optional` n'était produit que par **2 découvertes sur 9** → `WamaInputMatch` n'avait rien à comparer (c'est la cause de `input_match_ui` 9/10 KO, pas un défaut d'UI). Les 98 modèles portent désormais `task` + `modalities` + `inputs_*`, zéro clé hors `CANONICAL_CAPABILITIES`. ⚠ La canonicalisation se fait **à la DÉCOUVERTE**, pas dans les `model_config` d'app : frontière **délibérée** (l'app déclare en son vocabulaire, le catalogue est la source unique) | F4 | ✅ |
| 6 | **statuts non uniformes** → 3 tables d'alias. *Précisé le 2026-09-15 : l'enum commune existe (`common/models.py:56`, `JOB_STATUS_CHOICES`) ; s'y ajoutent les vocabulaires propres du studio et de cam_analyzer. Traité par la marche **P2** de §10.6 (vocabulaire commun + `STALE` + agrégation) — ne pas le traiter isolément avant.* ✅ *Soldé (P2, 17/09-04/10 ; relevé le 2026-10-31) : UNE table, `common/models.py:140` `JOB_STATUS_ALIASES`, `:156` `normalize_job_status` ; restent `reader/js/reader.js:40-41` et `face_analyzer/index.html:205-211`* | F5 | ✅ soldé (§10.6 P2) |
| 7 | ✅ **clos (2026-08-01)** — gating ré-appliqué **par nœud** au RUN (`studio/tasks.py:181`) ET sur toute la surface outils (`tool_accessible`, cf. F7). Le trou était plus large que décrit : `/api/v1/tools/run/` n'était gardé par RIEN (middleware aveugle à `/api/v1/`, auth DRF postérieure au middleware) et `tools/list` annonçait 43 outils à tous. Mesuré après correctif : 22/43 annoncés à un compte `recherche` seul, `create_image` → 403 | F7 | ✅ |
| 8 | **pas de test de contrat** sur la triade tool_api — 🔄 *partiellement couvert (relevé le 2026-10-31) : `tests_tool_api_start` (`EveryTriadIsDeclaredTest` `:218`, `TriadStatusFormsTest` `:259` — `start_*` des dix apps), `tests_item_views`, `tests_tool_api_lectures`, `tests_tool_api_twins` (§11 #40) ; reste un contrat `add`/`status` complet à mesurer* | F6 | robustesse |
| 9 | imager : ✅ résolu — alias `add_to_imager` (`tool_api.py:1889`, inscription au registre `:4144`, `functools.wraps(create_image)` + remap `generation_id`→`item_id`) | F6 | clos |
| 10 | ✅ **résolu (2026-08-11, palier params)** — la facette capte TOUS les `*PARAMS_JSON` (`{primary, schemas}`) ; imager 2 schémas, enhancer 2 schémas | F3 | ✅ |
| 19 | **Divergence store⟷réalité non détectée** (avis critique 2026-08-11) : l'apply est un geste explicite (voulu, sûreté §2.1) mais RIEN ne signale une dérive entre manifestes ingérés et registres — discipline Terraform : jamais d'apply auto, mais un plan/verify qui TOURNE et signale. Brancher `manifest_roundtrip --all` + `verify` dans les contrôles nocturnes (charpente §18 existante). → ✅ **CLOS — confirmé le 2026-08-22** : le scénario `common.consistency.manifest_roundtrip` est enregistré dans la charpente (`nightly_scenarios.py:338-340`, étage `consistency`, timeout 300 s) et `doc_facts` l'appelle aussi (`doc_facts.py:77`). La détection TOURNE ; l'apply reste un geste explicite, comme voulu | transverse | ✅ |
| 11 | `APP_MODES` (hand-maintained) à dissoudre : domaine=hint UI, mode=dérivé capacités | F2 | dette de conception |
| 12 | anonymizer : refactor yolo/SAM3 en sélecteur modèle groupé + switch capacités (pas un « mode ») | F2/F3 | refactor UX |
| 13 | avatarizer (rapide/qualité=param) + composer (music/bruitage=sélection modèle) : sortir du mécanisme modes | F2 | simplification |
| 14 | **ingest média** (`source_url`→fichier local). ✅ **Mécanisme commun bâti** (2026-07-22, `d8960e5`) : `common/utils/source_ingest.ensure_local_input(instance)`, piloté par une déclaration modèle `WAMA_INGEST = {source, target, mode: media\|audio\|smart, name_field?, size_field?, title_field?}` (stopgap). Les 2 wrappers describer/transcriber sont **fusionnés** dessus (le transcriber **crashait** sans ce maillon). Réutilise `url_ingest.fetch_url_content` / `video_utils.upload_media_from_url`/`download_youtube_audio`. **Reste (côté instance manifeste) :** capacité **F2** `accepts_url`/`accepts_local_path` (→ génère la card au lieu du `show_url` manuel) + **facette F5** `ingest:{…}` qui *projette* vers `WAMA_INGEST` (remplacer le stopgap). Adopter l'URL sur une app = déclarer `WAMA_INGEST` + appeler `ensure_local_input` en tête de tâche. **✅ EXTRACT fait 2026-07-23** : `extract_app` capte `capabilities.accepts_url` + `processing.ingest` (lit `WAMA_INGEST` du modèle d'item via DetailRegistry ; transcriber/describer remontent leur spec, apps sans ingest → None). Reste = la **projection write-back** (manifeste → `WAMA_INGEST`), avec le reste de l'app_gen. ✅ *Projection faite le 2026-08-22 (relevé le 2026-10-31) : `codegen/models_gen.py:159-194` émet `WAMA_INGEST` depuis `processing.ingest` (« les 10 apps … toutes le perdaient ») ; la capacité `accepts_url` est lue par le générateur (`codegen/templates_gen.py:406`)* | F2/F5 | extract ✅, projection ✅ |
| 16 | **drapeaux de `capabilities` non régénérables** (mesuré 2026-08-11, pilote converter) : la facette mélange 3 natures — (a) 4 scalaires déclaratifs (✅ projetés), (b) drapeaux d'ÉTAT de conformité (inspector, layout, during_preview… : `_conv()` écrasé par la grille — ils convergeront par la MESURE une fois le code de l'app régénéré, ne JAMAIS les projeter), (c) N/A déclarés (`None` dans `_conv`, ex. `model_help=None` du converter) qui SONT du déclaratif mais vivent dans l'appel `_conv(...)` — leur projection exigerait d'écrire un appel `_conv(model_help=None, …)`, à trancher | F2 | manifeste/frontière déclaré-mesuré |
| 18 | **Couverture tool_api hors catalogue** (audit 2026-08-11 : 43→46 outils ; re-vérifié RUNTIME 2026-08-17 : 46→**48**) : les 10 apps du catalogue ont leur triade COMPLÈTE (+ double triade enhancer/audio_enhancer, + verbes primaires aliasés) ; le **studio** est ✅ ; **model_manager LECTURE ✅ (2026-08-17)** — `list_ai_models` (filtres app/task/modality/downloaded, proposés exclus par défaut) + `get_ai_model` (fiche complète licence/auteur/capacités/empreintes), **transverses** (alignés sur l'ouverture du méta-catalogue à tous les selects via WamaModelHelp ; une future action d'ÉCRITURE serait gardée `model_manager`). Restent à trancher par usage réel : **wama_lab** (cam_analyzer, face_analyzer — 13 tâches Celery sans surface outil), **media_library en écriture** (import ; la lecture existe). ⚠ À VÉRIFIER (constat 17/08) : `/model-manager/api/models/db/` (source de WamaModelHelp) est sous le gating PAR CHEMIN de l'app model_manager (dev-only) — l'aide-modèle est-elle silencieusement INERTE pour un compte non-dev ? (le fetch avale l'échec sans erreur console). NB : la facette `tool_api` du manifeste ne capte que la triade canonique — la double triade enhancer lui est invisible (rattacher à #17) | F6 | couverture |
| 17 | **3 facettes dont l'extract ne capte pas (que) du déclaratif** (mesuré 2026-08-11) : `inspector` = booléens de PRÉSENCE (detail/preview_registered) — rien à projeter, le déclaratif réel est la spec Detail d'`apps.py` (même diagnostic que `studio` avant correction) ; `prompts.skills` = NOMS de fichiers `.md` sans contenu ; `tool_api` = présence de la triade + descriptions DÉRIVÉES (les fonctions elles-mêmes = code, tier difficile avec `processing`) | F3/F6 | trous d'extract |
| 15 | **`system_tools` non déclarés** (chromium, ffmpeg, rsvg…) — le volet **librairies** du manifeste est CLOS (2026-08-03/11 : `requires:{kind:library}` dans l'enveloppe, résolu et bloquant, kind + registre `Library` + `write_back_library` livrés, 1er lien transcriber→faster-whisper) ; ce qui manque encore est la déclaration des **outils système** et leur provisionneur commun (cf. `PROJECT_STATUS` §23.6, qui annonçait ce trou sans qu'il ait été reporté ici) | F4/F5 | manifeste |
| 20 | ✅ **clos (2026-08-13, le jour de sa découverte)** — Routes par-outil `/api/tools/*` NON gardées par le gating F7 : les **10** vues individuelles de `wama/tool_api.py` (« for manual testing ») appelaient les fonctions d'outil DIRECTEMENT — sans `execute_tool`, donc sans `tool_accessible` — et `app_id_for_path('/api/tools/…')` → None (segment `api`) : le middleware ne les couvrait pas non plus. Seul `@login_required` s'appliquait : tier + rôles contournés — **jumeau exact du trou #7** (même mécanique, autre surface). **Correctif** : les 10 vues passent par un adaptateur unique `_vue_outil` → `execute_tool` (LA porte : gating, sanitisation, coercition, bornes de choix), `forbidden` → 403. Mesuré : user sans rôle → 403 sur anonymizer/status, 200 sur converter (ouvert) et list-files (transverse) | F7 | ✅ |
| 21 | **Couche JS d'APPLICATION non générée** (mesuré 2026-08-22, converter_01) : le gabarit généré n'émet AUCUN bloc `app_scripts`, alors que le socle l'offre (`app_modern_base.html:294`). Le JS de l'app existe dans `static/` mais n'est jamais chargé → aucun écouteur posé, aucune voie d'import n'émet de requête, **zéro erreur console** (rien ne plante quand rien n'est chargé). C'est ce silence qui l'a rendu invisible au banc codegen, qui ne compare que des facettes projetables. Brique livrée : `common/_app_scripts.html` (noyau mesuré sur 10 apps + options). → ✅ **CLOS — confirmé le 2026-08-22** : `templates_gen.py:116-117` émet désormais `{% block app_scripts %}` + l'inclusion de `common/_app_scripts.html`, suivis des seules URL propres à l'app (lot, progression globale). L'avertissement « le générateur ne l'émet toujours pas » est PÉRIMÉ — il décrivait l'état d'avant le portage dans `templates_gen`. | F1/F3 | ✅ |
| 22 | ~~**`batch_create` encore bouchonné (501)**~~ → ✅ **CLOS le 2026-08-22**. Vue conventionnelle rendue par la fabrique (parse → création → `group_into_batches_by_nature`), zéro brique nouvelle. **Une URL n'y est PAS téléchargée** : la source est enregistrée et `ensure_local_input` la résout en tête de tâche — la requête ne part pas chercher N fichiers distants, et le seul chemin de téléchargement reste celui qui passe par la garde SSRF. Mesuré de bout en bout sur `converter_01` : 2 éléments créés, rattachés à un lot (`wama/common/tests/tests_codegen_lot.py`, 8 tests). **Deux défauts trouvés en le câblant** : ① la 2ᵉ passe d'assemblage (`extra_routes`) ne consultait pas les corps conventionnels — une route déclarée en extra recevait un 501 alors que la fabrique savait la rendre (3ᵉ occurrence du motif « deux chemins, deux apps », après `WAMA_INGEST` et le `pk` de `batch_preview`) ; ② la clé d'ingest est `source`, pas `source_field`. | F1 | codegen |
| 23 | **`auto_wrap_orphans` sans variante FK-DIRECTE** : la brique commune suppose un modèle de LIAISON ; converter est la seule app à FK directe et réécrit une boucle de 6 lignes, désormais reproduite dans le gabarit généré. Motif écrit à 4 endroits (converter, avatarizer, synthesizer, codegen) → extraction justifiée. Même angle mort pour `build_batches_list`, que 9 apps sur 10 utilisent et qui ne couvre pas la FK directe (prefetch `items__work_attr`). | F1/F5 | brique |
| 24 | **Contrat de réponse d'`upload` non normalisé** : converter renvoie `job_id`, le gabarit généré `id`, d'autres `pk`. `converter.js` lisait `data.job_id` là où la vue générée renvoyait `id` → identifiant `undefined`, liste vide, pas de rechargement, **aucune card, sans erreur**. `wama-import.js` lit désormais les trois graphies (filet), mais la normalisation des vues reste à faire — l'affichage ne doit pas dépendre d'un nom de clé. **Précisé le 2026-08-22 :** le trou n'est plus côté GÉNÉRATEUR — `views_gen.py` renvoie uniformément `{'id': …}` sur toutes ses vues. → ✅ **CLOS côté parc aussi (constaté à l'audit du 2026-08-31)** : `grep "'job_id':" wama/*/views.py` = 0 occurrence — le converter a TRADUIT vers `id` avec la justification écrite (`converter/views.py:261-272`). Le filet à trois graphies de `wama-import.js` n'a plus de cas connu ; il reste comme ceinture, plus comme nécessité. | F1 | ✅ |
| 25 | **8 doubles inclusions de JS** (mesuré 2026-08-22) : `wama-model-help` ×4 (composer, converter, reader, transcriber), `wama-queue` ×2 (composer, describer), `wama-cycle-button` ×1 (composer), `console` ×1 (anonymizer) — tous DÉJÀ chargés globalement par `base.html`/`app_modern_base.html`. Même famille que le bug du player audio muet du 18/08 (deux BroadcastChannel). Disparaissent à l'adoption de `_app_scripts.html` — ⚠ **adoption à 0/10 dans le parc réel au 31/08** (le partial ne vit que dans le gabarit GÉNÉRÉ) : ce trou ne se refermera pas tout seul, il attend le portage. ✅ **SOLDÉ le 2026-10-03 (demande de Fabien)** : socle adopté **10/10** — 74 balises du socle recopiées remplacées par une inclusion par app, à la place de la PREMIÈRE balise du socle (aucun script ne se charge plus tard qu'avant), options mesurées app par app ; **les 8 doubles du global retirés**, exactement ceux du relevé (`wama-model-help` ×4, `wama-queue` ×2, `wama-cycle-button`, `console`). Trouvés en route : l'anonymizer ne chargeait pas `wama-global-progress.js` (barre figée, corrigé avant l'adoption) ; deux doubles légitimes DÉCLARÉS (`wama-new-item-card.js`, `wama-input-slots.js`, gardés contre la double initialisation, portés par la card d'entrée qui vit aussi hors des apps). Mécanisme `app_scripts` au registre (il n'était qu'une annexe d'`import_front`) et critère `app_scripts_common` **10/10** ; garde `tests_item_lifecycle_contract.test_every_app_page_loads_the_common_app_scripts_once` (contre-épreuve : un double remis → rouge) ; `eta_individual` et `batch_import` reconnaissent désormais le socle et le partial commun (ils n'étaient verts que par la balise). Smoke 8011 : 10 pages, globaux du socle tous définis, 0 erreur console | F3 | ✅ soldé |
| 26 | **Aucun critère ne voit une zone de dépôt que rien n'écoute** : la grille mesure la présence du markup, pas l'existence d'un écouteur. C'est ce qui a laissé converter_01 inerte sans qu'aucune mesure ne baisse. Critère à écrire : une app qui rend `[data-wama-nic]`/dropzone sans charger de voie d'import échoue. ~~Confirmé OUVERT le 2026-08-22~~ → ✅ **LE CRITÈRE EXISTE (constaté à l'audit du 31/08)** : `Criterion('import_wired', 'F2', « Voie d'import CHARGÉE par le gabarit (dépôt non inerte) »)`, `conformity_checker.py` — avec exactement les subtilités réclamées ici (`data-wama-depot`, exemption « aucune card d'entrée »). La ligne « confirmé ouvert » a survécu à l'écriture du critère qu'elle spécifiait — le réécrire aurait fait un doublon pur. Reste vrai le corollaire : ⚠ Devenu plus facile à écrire depuis : la card d'entrée commune porte `data-wama-depot` (`cree`\|`attache`), donc le critère peut distinguer « rien n'écoute » (défaut) de « le dépôt joint, le bouton primaire crée » (conception légitime d'avatarizer/imager) — distinction qu'aucune heuristique de DOM ne savait faire, et qui est la raison pour laquelle ce critère n'avait pas été écrit. **⚠ Le PATRON existe désormais (2026-08-23) : `settings_wiring`** mesure exactement cette forme — le markup ET l'écouteur, en exigeant les DEUX (`.settings-btn[data-id]` dans le gabarit + `WamaQueueActions.onSettings` déclaré), et rend `partial` quand un seul des deux est là (« bouton au contrat, mais AUCUN ouvreur déclaré — clic inerte »). Le critère de dépôt se calque dessus. Corollaire appris le même jour : un critère de ce genre est passé **vert 10/10 le jour de son écriture** — il faut donc l'accompagner d'un scénario qui CLIQUE, sinon il atteste une adoption qu'on prendra pour un fonctionnement. | F3 | grille |
| 27 | **`compact_preview` (reader) orphelin + 3e copie** : le filtre templatetag n'a plus d'appelant depuis le portage du 22/08 (le commun rend l'extrait), et la MÊME logique existe une troisième fois dans `reader/views.py::_compact_preview`, toujours utilisée pour la charge d'API. Candidat REMOVAL_LEDGER. Idem `imager` : `openImagePreview`/`openVideoPreview` sans appelant depuis le portage du mécanisme n°30. ✅ *Filtre et fonctions imager retirés le 31/08 (`reader/_item_card.html:175-176`, `imager/index.html:273` ; relevé le 2026-10-31) ; reste la copie serveur `reader.views._compact_preview` (`reader/views.py:29`, servie par l'API `:66`)* | F3 | ✅ pour l'essentiel |
| 28 | **La boucle codegen exige un REDÉMARRAGE** : `gunicorn_conf.py` n'a ni `reload` ni `preload_app`, donc aucune modification Python (`apps.py`, `views.py`, briques communes) n'est prise sans relance. Trois diagnostics de la session du 22/08 s'y sont heurtés — **un QUATRIÈME le 2026-08-23**, et sous une forme plus traître : `max_requests = 1000` recycle les workers **un par un**, donc la pile se retrouve MIXTE (mesuré : 2 workers sur 4 dataient d'avant la modification). Une route Python ajoutée existait donc pour la moitié des requêtes seulement, et un gabarit qui la référence rendait `NoReverseMatch` → **500 INTERMITTENT**. Coût : un A/B complet contre HEAD pour écarter une fausse régression. ⚠ **Une hypothèse « workers périmés » avait d'abord été REJETÉE à tort sur 6 sondes toutes vertes** — il en fallait 30 pour voir les 2/30 en 404 : sur un parc mixte, un petit échantillon ne décide rien. **Remède mesuré : `kill -HUP <maître>`** — sans `preload_app`, les workers réimportent l'application, le socket n'est pas lâché, et c'est instantané ; inutile de relancer la pile. ~~Les gabarits, eux, se relisent à chaque requête~~ ⚠ **FAUX, mesuré le 2026-09-05** : en production Django met le **loader de gabarits en cache PAR WORKER** (`DEBUG=False`, `APP_DIRS=True` → `cached.Loader` implicite). Après `app_sandbox substitute converter_01 templates`, **5 requêtes sur 6** servaient le gabarit régénéré et **1 sur 6** l'ancien — 4 workers d'âges 37 782 s / 26 344 s / 3 667 s / 311 s. Trois gestes nocturnes (`url_import`, `folder_import`, `batch_import`) tombaient sur la jumelle **au hasard du worker touché**, avec des symptômes qui accusaient le gabarit précédent — j'ai d'abord cherché la cause dans le code. **Un gabarit régénéré exige le même `kill -HUP <maître>` qu'une modification Python.** Après HUP : 6/6 à jour, 4/4 gestes verts. À écrire dans la recette de génération — et à trancher : `reload = True` en dev ? | — | outillage |
| 29 | **Actions de card et barre de file : trous de PORTAGE relevés le 2026-09-15** (inventaire des 10 apps, vérifié ligne à ligne) — reader : actions de lot déclenchées DEUX fois (`reader.js:610-623` + `actions_communes=True`) ; converter : 🗑 sans `data-id` (`_job_card.html:135-137`) ; transcriber : cycle perdu au rafraîchissement d'une card (`index.js:1212`, `:276`) ; barre de file : **0/12** passent `start_url`/`clear_url` au partial commun, « Télécharger tout » désactivé à vie sur plusieurs apps. → ✅ **barre de file SOLDÉE le 2026-10-17** : **12/12** passent les deux URLs, les handlers des dix apps sont retirés (`REMOVAL_LEDGER` R136), les spécificités déclarées aux hooks `onQueueStarted` / `onQueueStartBody` ; tenu par le critère `queue_actions_common` (il lit le câblage, là où `start_all`/`clear_all` ne lisent que la route) et par la page RENDUE (`tests_declared_conventions`). → ✅ **« Télécharger tout » SOLDÉ le même jour** (R141) : le ⬇ des 12 barres est la brique `_download_button.html` (`queue=True`, formats DÉCLARÉS par `app`), « prêt » = au moins un élément terminé, compté par le serveur et appliqué par la barre de progression globale de la file ; six clics morts et quatre bascules locales retirés, `anonymizer.download_all_media` en GET ; le critère couvre désormais les trois boutons. → ✅ **et le ZIP qu'il sert** (R142, #37) : la vue de la fabrique, sur la file déclarée — l'imager zippe enfin ses vidéos, et gagne son ZIP de lot. ⚠ Les critères `delete_wiring`/`settings_wiring` restent VERTS sur ces défauts : ils mesurent l'adoption du bouton, pas l'absence d'écouteur local ni le rafraîchissement — gestes navigateur à écrire avec le portage. Détail : `PROJECT_STATUS §PALIER 2026-09-15`, suite. | F5 | portage |
| 30 | ~~**Jumelles incomplètement générées** (mesuré par la marque `[manifest-gen]`, 2026-09-15) : `converter_01` 8 fichiers conventionnels, `describer_01` 4, `composer_01` 1, `imager_01` 0. Bloquant commun : `views_gen` v1 = forme FK-DIRECTE seule~~ → ✅ **Le bloquant est LEVÉ le 2026-09-22** (forme à liaison LUE au manifeste, §10.3 marche S). État MESURÉ au registre `sandbox_apps.json` le soir même, par régénération seule (jamais une jumelle retouchée à la main) : **`describer_01`** views + templates GÉNÉRÉS (reste `models:revert`, champs de résultat hors spine — marche B) ; **`composer_01`** views + templates GÉNÉRÉS (reste `apps` refusé : détail en adapter CODE → `register_app_detail_spec`, portage) ; **`converter_01`** 7/7 régénérés ; **`imager_01`** urls + tasks générés, **views/templates REVENUS en couple** — ses routes portent `<int:generation_id>` et des vues `*_generation` là où la convention dit `<int:pk>` (`card_html() got an unexpected keyword argument 'generation_id'`), et son `params.py` porte de la glu (`USER_SETTINGS_DEFAULTS`, `panel_values_by_name`, `*_GROUPS_JSON`) que les vues copiées importent : deux chantiers de PORTAGE de l'imager, pas du gabarit. Ce que la régénération a révélé et corrigé dans le COMMUN et l'OUTIL ce jour-là : `workers.py` copié à côté du `tasks.py` généré (Celery autodécouvre les deux), `gear_data` @property sans setter, champs FICHIER lus à la facette `data`, `b.delete()` sur un lot déjà purgé, aliases de routes `import_batch`/`generate`/`create`, `index` en fonction, `default:reference_hint` d'un partial commun, registre non concurrent, cause d'un smoke illisible, couple views↔templates mesuré par `card_html`. Gate suivante : la batterie `run_nightly_tests --id <label>.` sur les trois jumelles générées (non lancée ce jour). | codegen | ✅ levé ; imager = portage |
| 31 | **Registre des mécanismes : 18 fichiers portés par plusieurs mécanismes** (mesuré 2026-09-15) — relation cachée dans des annexes croisées, consommateurs comptés deux fois. Décision Fabien : champ `depends_on` (posé), un fichier = un mécanisme. Rangement NON appliqué ; `wama_actions.py` (4 balises de 4 briques) et mémoire/RAG à trancher d'abord. | — | registre |
| 32 | **Trois exécutions de « suite de traitements », trois vocabulaires d'états** (mesuré 2026-09-15) : squelette de tâche (`task_skeleton.py:185`, un process), exécuteur du studio (`studio/tasks.py:323`, littéraux, sans `AWAITING_RESOURCES`), suivi de passes cam_analyzer (`AnalysisPass`, `pending/…/stale`). Aucune ne connaît les deux autres ; le moteur commun et la ligne d'exécution par process ne sont pas enregistrés au registre des mécanismes (`mecanismes.py` n'a d'entrée ni pour l'exécuteur du studio ni pour `pass_tracking`). Chantier : **§10.6 marches P2-P6**. ✅ *Moteur commun livré et enregistré (relevé le 2026-10-31 : `common/mecanismes.py:175` `process_runs`, `:196` `process_pipeline` ; P2, P5, P6 livrés, P3 en grande partie) ; restent hors registre l'exécuteur du studio et `pass_tracking` (cité seulement en commentaire, `mecanismes.py:173`)* | F5/F8 | ✅ moteur commun ; reste registre |
| 33 | **Le monde d'une app n'est pas déclaré, il est DÉDUIT** du groupe de la matrice d'accès (`GROUP_TO_WORLD`, `manifests/builtin/app.py:36-44`) → corpus faux : transcriber, reader, describer en `data`, converter en `transverse` ; menus/accueil/`/apps/` regroupent par `category` (qui mêle nature d'opération et pseudo-mondes), blocs Studio et Lab écrits en dur (`home.html`, alors), journal qui force `media`. Décision du 15/09 : chaque app déclare son monde, tout en dérive — **§10.6 point 6.1, marche P1**. 🔄 2026-10-02 : la déclaration est livrée — dix apps du catalogue (`app_registry.app_world()`, `GROUP_TO_WORLD` retiré, corpus corrigé) et surfaces hors catalogue (`register_surface` depuis leur `ready()`, `extra_links` retirés) ; le journal ne force plus `media` et n'invente plus de monde `studio`, le monde d'une fonction se déduit de son app ; `category` réduit à trois sous-groupes, menu / accueil / `/apps/` lisent un seul groupage par monde (`get_app_groups`), les blocs en dur de l'accueil sont retirés ; l'arborescence d'apps de l'explorateur est dérivée (`app_media_folders`). ✅ SOLDÉ le 2026-10-02 | F1 | déclaration |
| 34 | **Catalogue du studio** : titre « Apps » (`studio/templates/studio/index.html:47`), pipelines sauvegardés absents (`studio/views.py:18-70` ne lit que apps + fonctions), ajout au clic avec empilement (`wama-studio.js:93`, `:122-123`), aucune section repliable. Décisions du 15/09 : « Catalogue », sections repliables, pipelines sauvegardés, glisser-déposer — **§10.6 point 5.4** (le renommage et le glisser-déposer ne dépendent de rien). ✅ *Livré le 2026-10-03 (point 5.4 ; relevé le 2026-10-31 : titre « Catalogue » `studio/index.html:55`, sections `paletteSection`, garde `studio/tests/tests_catalogue.py`), glisser-déposer seul le 07/10* | F8 | ✅ UX studio |
| 35 | ~~**Un pipeline sans process est refusé** : `studio/services/launch.py` exige au moins un nœud app ou fonction → l'export seul (entrée → sortie, ex. extraire les tables de situations d'une base connectée) est impossible, alors qu'il est valide dans le modèle du 15/09 — **§10.6 point 3.6**~~ ✅ **2026-10-11** : accepté, et le cas cité s'exécute (`data_connector` → `data_export`, `studio/tests/tests_data_nodes.py`) | F8 | moteur |
| 36 | **Les six VUES DE LOT n'ont pas de fabrique commune** (mesuré 2026-09-22, question de Fabien « le fonctionnement batch est commun et porté ? ») : le MODÈLE de lot (`BatchMixin`, `register_batch_sync`), la FILE (`build_batches_list`, `_queue_entry.html`) et la MANIPULATION (`make_queue_manipulation_views` : réordonner/déplacer/sortir/fusionner) sont communs et à 10/10 ; mais `batch_start`, `batch_delete`, `batch_duplicate`, `batch_download`, `batch_update`, `batch_status` sont écrites À LA MAIN dans les 10 apps, même forme à chaque fois — 60 lectures de lot recopiées sous cinq graphies (`.items.select_related(fk).order_by('row_index')`, `.all()`, sans ordre là où l'ordre compte), **0/10** sur la brique `batch_elements`. ~~La fabrique manquante est DÉJÀ ÉCRITE : ce sont les corps conventionnels de `views_gen`~~ → ✅ **BRIQUE LIVRÉE le soir même** : `common/utils/batch_views.make_batch_views` (les six vues, paramétrée comme la fabrique de file — `task`, champs FICHIER, sorties vidées à la duplication, réglages + schéma, forme par `item_model`/`fk_name` ou `batch_attr`/`row_field`, `batch_extra`) + `read_settings_payload`/`apply_item_settings` partagés avec la vue `update` d'un élément. Le générateur la CONSOMME (plus aucun corps de lot émis : le fichier généré du describer perd 80 lignes) ; `tests_batch_views` (12, les deux formes) ; mécanisme `batch_views` au registre. **Portage des apps réelles — pilote describer FAIT le soir même** (1ʳᵉ app après le générateur) : cinq vues remplacées par `_bv = make_batch_views(...)`, spécificités en kwargs (`reset_on_start` = `_reset_for_relaunch` + cache à 0, `progress_of`/`on_delete` sur le cache `describer_progress_<id>`, `result_text` vidé à la duplication, `@app_access` gardé sur le démarrage) ; `update_options` passe par `read_settings_payload`/`apply_item_settings` (l'ancien typage à la main `int`/`bool` = ce que le schéma déclare) ; `batch_list` et `batch_download` lisent le lot par `batch_elements` (qui lit désormais le CACHE d'un lot préchargé : 0 requête). `batch_download` reste LOCAL (multi-format `?fmt=`, §9.10) → `batch_views_common` = partiel ASSUMÉ, `batch_read_common` VRAI ; describer 87/89. **Puis reader et transcriber (23/09)** — même recette, deux hooks de plus nés du réel : `empty_is_value` (reader : `language` vide = auto-détection, une VALEUR) et `task_for` (transcriber : la tâche se choisit par élément, avec ou sans pré-traitement) ; les réponses portent `success: True` (le front du reader le lit). Trois apps à `batch_read_common` VRAI et `batch_views_common` partiel ASSUMÉ (`batch_download` multi-format local, §9.10). **Puis avatarizer et composer (23/09)** — quatre hooks de plus, tous nés d'une spécificité MESURÉE : `start_only_pending` (composer : « créer ≠ démarrer » ; le défaut de la fabrique = l'idiome majoritaire, ▶ de lot RELANCE tout ce qui ne tourne pas, échecs et succès compris — mon premier jet ne lançait que les PENDING, corrigé), `after_update` (avatarizer : `quality_mode` dérivé de `use_enhancer`), `item_extra(copie, original)` (composer : `output_filename` de la ligne de liaison), `read_lookup` (avatarizer : un lot PARTAGÉ se télécharge par `visible_or_404`). Avatarizer : les cinq vues par la fabrique, plus aucune lecture locale (86/93). Composer : `batch_update` (validation du modèle contre le catalogue, `generation_type` dérivé, curseur) et `batch_download` (nom d'archive = ligne de liaison) restent LOCAUX, écarts assumés, lus par `batch_elements` (89/97). **Puis enhancer et imager (23/09)** — deux hooks de plus : `start_reset_for(request)` (enhancer : la remise à zéro du ▶ audio se fabrique depuis la requête) et `output_name` (nom de fichier dans l'archive). Enhancer = DEUX files, donc deux fabriques sur la même page (`_bv` média, `_abv` audio), `batch_update` local (91/94). Imager : ses routes passent de `<int:batch_id>` à `<int:pk>` (dernière graphie déviante des 10 apps) ; start/delete/duplicate par la fabrique (`start_only_pending`, `task_for` image/vidéo, cache de progression oublié au démarrage et à la suppression, `generated_images` purgées par `_forget_outputs` — extrait de `_purger_generation`, qui supprimait aussi la LIGNE ; `domain` du lot conservé à la duplication) ; `batch_update` (un schéma PAR élément) et `get_batch_children` (lecture PARTAGÉE) restent locaux, lus par `batch_elements` (88/98). **Puis synthesizer, anonymizer et converter (23/09) — 10/10.** Deux ajouts au commun, nés du réel : `startable(élément)` (converter : un job sans format de sortie n'est ni lancé ni compté) et **`batch_link`**, posé par `batch_elements` sur chaque élément — la LIGNE qui le porte (ligne de liaison, ou l'élément lui-même en FK directe) — ce qui permet aux hooks de nommer d'après la ligne (`output_name`/`item_label`/`item_extra` = `s.batch_link.output_filename`) : c'était la seule raison pour laquelle composer et synthesizer gardaient un `batch_download` local. Synthesizer : les CINQ vues par la fabrique, `batch_utils.duplicate_synthesizer_batch` (une « brique commune » à un seul appelant, qui importait l'app) RETIRÉ (`REMOVAL_LEDGER` R68), fichier de lot partagé à la duplication par `batch_extra` ; `batch_update_settings` et `batch_list` locaux, lus par la brique (88/94, `batch_views_common` VRAI). Anonymizer : quatre vues, réglages = `PARAMS_JSON` coercé + `MSValues_customised` par `after_update`, purge des verrous/cache/sortie floutée par `on_delete` ; `batch_download` local (la sortie n'est pas un FileField, 89/98). Converter (FK directe) : quatre vues, `@login_required` gardé ; `batch_update` local (`poser_reglages` + geste de qualité, 81/83). Le ZIP commun est DEFLATED (idiome des trois). **Restent locaux, assumés** : `batch_download` multi-format (describer, reader, transcriber, §9.10), `batch_update` à logique propre (composer, enhancer, imager, converter) et `batch_download` de l'anonymizer (sortie hors FileField). Celui du composer est passé sur la fabrique dans la foulée (`output_name=_link_name` par `batch_link`). ✅ **2026-10-02 — le `batch_download` multi-format n'est PAS une spécificité (décision de Fabien : « ce ne sont pas des spécificités, on uniformise au mieux »).** Confronté au code : les trois vues locales (describer, reader, transcriber) étaient la MÊME vue, à trois détails près — et ces trois détails étaient déjà DÉCLARÉS ailleurs : les formats au catalogue (`export_formats`, `export_binding='late'`), le rendu par app au registre (`export_formats.register_export_builder`), tous deux lus depuis le 23-30/08 par le bouton ⬇ de la card et celui de la barre de file. Seul le niveau LOT ne les lisait pas : il recopiait les formats en dur dans la vue ET dans un partial `_batch_download_menu.html` par app, avec une query à lui (`?fmt=` contre `?format=`). La fabrique lit désormais ces deux déclarations (aucun paramètre neuf : `export_formats.requested_format` borne le format aux déclarés ; `output_name` donne la souche de chaque entrée) ; la card mère rend son bouton ZIP par la brique du ⬇ commun (`_batch_card.html` → `download_button … split=False`), les trois partials et les trois vues sont retirés (`REMOVAL_LEDGER` R91). Gardes : `tests_batch_views.LateBindingBatchDownloadTest` (chaque app late-binding du catalogue par sa VRAIE route, jumelle comprise), `tests_downloads.BatchCardZipButtonTests`. Describer **100 %**. ✅ **2026-10-02 (suite) — les `batch_update` « à logique propre » n'en étaient pas non plus.** Confronté au code, app par app : la vue de lot RÉÉCRIVAIT les règles de la route d'élément à côté d'elle (sa lecture de `request.POST`, sa validation, ses champs dérivés) — deux codes pour une règle, et celui du lot avait perdu des validations en route (composer : modèle invalide ignoré en silence ; converter : format validé deux fois, par deux messages ; synthesizer : JSON seul, `speed`/`pitch` remis à 1.0 quand ils n'étaient pas postés). La fabrique reçoit `apply_settings` : LA fonction de l'app qui pose des réglages sur UN élément, celle que sa route `update_settings` appelle aussi (`_apply_job_settings`, `_apply_generation_settings` ×2, `_apply_enhancement_settings`, `_apply_synthesis_settings`, `_apply_reading_settings`) ; `schema` peut dépendre de l'élément (imager : image ou vidéo) ; l'écriture est en DEUX TEMPS (poser sur toutes les filles, puis sauver) : un réglage refusé (`ValueError`) répond 400 et n'écrit AUCUNE fille. Six vues locales retirées (`REMOVAL_LEDGER` R92) : composer, converter, enhancer, imager, synthesizer (sous le nom `batch_update_settings`, que le critère ne voyait pas : l'app était VERTE avec une vue à la main — motif élargi) ; route du synthesizer alignée (`batch/<pk>/update/`, nom `batch_update`, comme les neuf autres). ⚠ Trouvé par la garde, pas par la lecture : le **reader**, déjà sur la fabrique, déclarait ses champs à DEUX endroits (route d'élément : quatre ; fabrique : trois) — sa modale de lot affichait un format de sortie que le serveur n'écrivait pas. Garde GÉNÉRIQUE, aucune app nommée : `tests_item_settings_contract.BatchSettingsFollowTheItemRouteTest` poste chaque réglage postable par un lot à la route d'élément ET à la route de lot et compare ce qui est écrit (9 apps à lots, toutes mesurées) ; `tests_batch_views` tient le crochet (deux temps, schéma par élément) et le critère sous ses deux graphies. `batch_views_common` : **VRAI 10/10** | F5 | brique ✅ ; portage **10/10** |
| 37 | **La PROGRESSION n'a pas de fabrique commune** (mesuré le 2026-10-03, question de Fabien « dix apps ont chacune leur propre fonction de progression, à centraliser ») : DEUX familles écrites à la main dans chaque app. ① `global_progress` ×10 (+ `process_progress` de l'anonymizer, + `audio_global_progress` de l'enhancer) : chacune recompte total / en cours / terminés / échoués et une progression d'ensemble — **trois formules** (moyenne de tous les `progress` ; terminés = 100 + cache des en-cours ; moyenne SQL `Avg`) et **quatre vocabulaires** de clés (`done`/`success`, `failed`/`failure`/`error`) que le JS COMMUN `wama-global-progress.js` absorbe en acceptant toutes les graphies. ② `progress(request, pk)` ×8 (+ audio enhancer) : même squelette partout — `visible_or_404` (lecture → partage F7), progression lue au cache `<app>_progress_<id>` sinon en base, `status`, erreur (sous `error` OU `error_message`, parfois seulement en échec), `estimated_seconds` par `eta_estimator.estimate(clé, taille, unité)` dont le triplet est écrit à la main dans chaque vue (trois apps ont déjà un helper `*_eta_key_size` ; le composer ajoute un repli a-priori `gen_factor`) ; autour, les clés PROPRES que son JS lit (`partial_text`, `status_message`, URLs de résultat, `processes`/`shown_state`, split image/vidéo de l'imager) ; le reader rend `_item_to_dict` entier. **La forme commune** : `make_progress_views(work_model, get_user, cache_prefix, eta_for=…, extra=…, error_key=…, queryset=…)` → `{'progress', 'global_progress'}`, UNE formule de progression globale et un payload au vocabulaire COMPLET (`total, pending, running, success, failure, done, failed, overall_progress`), les spécificités en crochets — le modèle de `make_batch_views` (#36), et le triplet d'ETA DÉCLARÉ une fois par app (le squelette de tâche le rend déjà à `record_run` : `'eta': (clé, taille, unité)` — un seul lieu pour l'a-priori et l'appris). Méthode : équivalence MESURÉE par app sur témoins avant bascule (payload clé pour clé, comme B et C), contrat générique « chaque `<app>:progress` et `<app>:global_progress` rend les clés communes », URL de l'imager `<int:generation_id>` → `<int:pk>`. ✅ **BRIQUE LIVRÉE et PORTÉE 10/10 le 2026-10-03 (soir)** : `common/utils/progress_views.make_progress_views` → `{'progress', 'global_progress'}`. ⚠ La formule n'est PAS une nouvelle décision : c'est celle du CONTRAT de la barre commune (`wama-global-progress.js` dérive `done / total`, sa ligne de stats sépare « terminé » et « échoué ») et de l'app de référence (describer) — réussi = 100, en cours = sa progression vivante, échec et attente = 0 : **un échec est échoué, pas terminé** (Fabien, 03/10 ; le composer, qui comptait un échec 100, et les apps qui le comptaient à sa progression étaient en DÉRIVE). Crochets : `eta_for` (le triplet d'ETA déclaré une fois, `(clé, taille, unité[, modèle chargé])`), `eta_fallback` (a-priori du composer), `extra` (clés propres que lit le JS), `progress_of` (même crochet que `make_batch_views` : le dict `{'pct'}` du reader, `media_progress_<id>` de l'anonymizer), `progress_field`, `pipeline_model` (bande des process : `processes`/`shown_state` rendus seulement si l'app déclare un pipeline), `queryset` (converter : sans les jobs éphémères), `domains` (imager : image / vidéo, le premier à plat). Erreur : `error` ET `error_message`, vides hors échec (un message d'un échec passé ne se montre plus sur une card relancée). **Équivalence MESURÉE avant bascule** sur 200 éléments réels de 10 files, en lecture seule (ancienne vue contre fabrique) : clés ajoutées seulement, valeurs communes identiques, barres de file à quelques points près (l'alignement sur la formule). Lecteurs locaux de la barre (describer, enhancer, reader, synthesizer) déjà neutralisés : seul le composant commun la lit. URL de l'imager `<int:generation_id>` → `<int:pk>` ; l'anonymizer gagne `progress/<int:pk>/` au format commun, `process_progress/?media_id=` retiré (`REMOVAL_LEDGER` R95). Le générateur la CONSOMME (`_pv` en tête du module généré). Gardes : `tests_progress_views` (formule, crochets), `tests_item_lifecycle_contract` (clés d'une card et de la file, TOUTES les apps), critère `progress_views_common` **VRAI 10/10**. Le **composer** est passé le même soir, dès son `views.py` libéré par la session cover YuE (équivalence mesurée : sa barre comptait les éléments EN ATTENTE comme « en cours », écart aligné ; bande des process identique) — l'exemption `NOT_YET_ON_THE_FACTORY` est vide. ✅ **Revérification du même soir (demande de Fabien) — deux restes du plan soldés** : ① le **triplet d'ETA est déclaré UNE fois par app**, dans le module de tâches (`<app>_eta_key_size(item, model=None)`, l'idiome qu'enhancer et anonymizer avaient déjà ; describer : `eta.py`) — la glu le rend à `record_run` avec le modèle tiré, la vue le lit. Six apps l'écrivaient deux fois, et l'avatarizer DIVERGEAIT : la vue estimait un avatar 3D sous `avatarizer:<qualité>`, la tâche apprenait sous `avatarizer:talkinghead` (la vue lit désormais la nature de l'avatar par `input_match.work_token_for`, la brique du tirage). Garde générique `tests_progress_views.OneEtaPlacePerAppTest` + `avatarizer/tests_pipeline.OneEtaKeyForTheTaskAndTheViewTest` ; ② la règle « connecté, sinon anonyme » est le DÉFAUT de la fabrique (`progress_views.request_user`) — recopiée en lambda dans six apps au portage, retirée. ⚠ **2026-10-05** : pour une card à PROCESS, l'ETA est celle de ses process (`process_runs.launch_eta`, §10.6 4.5) — `eta_for` / `eta_fallback` ont quitté les vues des sept apps à pipeline, ils ne servent plus qu'aux trois apps à un seul process. ✅ **2026-10-17 — troisième vue, `download_all`** : le ZIP de la file que compte `global_progress`, sur la MÊME déclaration (`queryset`, `domains` ; `?domain=` pour l'imager) — onze vues d'app et celle du générateur retirées (`REMOVAL_LEDGER` R142) ; les entrées s'écrivent par `batch_views.zip_elements`, l'écrivain du ZIP de lot, qui lit les sorties DÉCLARÉES de la card (`send_to.sorties_de`). Critère `download_all` (il lisait la route), `tests_queue_zip` | F5 | ✅ brique | portage 10/10 |
| 38 | **Le ▶ d'UN process n'avait pas de fabrique commune** (relevé le 2026-10-04 en relisant le chantier pipeline, question de Fabien « on n'a rien réinventé ? ») : la vue `start/<pk>/<process>/` (§10.6 5.1) était écrite à la main dans six apps (composer, transcriber, avatarizer, imager, synthesizer, anonymizer) et greffée sur `start` dans l'enhancer — trois formes de refus (400 / 409 / message d'app), quatre formes de réponse. ✅ **BRIQUE LIVRÉE et PORTÉE 7/7 le jour même** : `common/utils/process_views.make_process_start_view(work_model, task_for, reset_on_start \| reset_for_process, model_key)` — mêmes crochets que `make_batch_views` ; le pipeline se lit de l'app de l'élément (`pipeline_of`), il n'est pas un argument ; `model_key` peut rendre `DECIDED_AT_LAUNCH` (composer sous « auto » : la tâche tranche). Réponse unique `{success, id, task_id, status: 'RUNNING', process}` ; déjà en cours → **409** partout. URL de l'imager `<int:generation_id>` → `<int:pk>`. Critère `process_start_common` : VRAI 7/7, non applicable aux trois apps à un seul process (converter, describer, reader). **Même relecture, deux autres écarts soldés** : ① la brique de sortie (`output_process`) retirait un ancien rendu sous la seule règle de PARTAGE — elle pose désormais les deux règles de `safe_delete_file` (propriété `owns_file` + partage) et son `relative()` a laissé la place à `file_references.relative_to_media` ; ② une modale ⚙ À PORTÉE (le ⚙ d'un process) ne rend plus les zones d'app hors schéma (`decorate` : prompt de l'imager, classes à flouter de l'anonymizer) — règle posée dans `WamaParams.settingsModal`, rien par app. **Les deux restes nommés ce jour-là, soldés le soir (`3dde07fb`)** : ① « le modèle que la card demande » est DÉCLARÉ une fois par app (`register_app_pipeline(model_of=…)`, `AppPipeline.requested_model`) — chaque app le redisait à la bande des process, à la vue de progression et au ▶ d'un process, et le composer en avait deux versions ; `card_view`/`decorate`, `make_progress_views` et `make_process_start_view` le lisent par défaut (`None` = connu au lancement, la tâche tranche — l'argument `model_key` et `DECIDED_AT_LAUNCH` ont disparu) ; ② `process_pipeline.decorate_cards(items, each)` (lignes lues en une requête, puis décoration) remplace la boucle recopiée dans six vues, et `WamaCycleButton.processOf` / `processUrl` (+ `wire` qui passe le process au handler) le câblage JS recopié dans huit fichiers. Vérifié au navigateur sur les six files à process « Sortie » (modale à portée réduite au schéma, ▶ « Sortie » → `start/<id>/output/`) | F5 | ✅ brique | portage 7/7 |
| 39 | **Le ▶ d'une card, le ▶ et le 🗑 de la file n'avaient pas de fabrique commune** (relevé le 2026-10-29 en comparant les jumelles à leurs sources, question de Fabien « les apps portent le moins de code possible ? ») : `start`, `start_all` et `clear_all` écrits à la main dans les dix apps — trente copies du même corps (`begin_processing`, tâche, `task_id`), quatre formes de refus, six vocabulaires de réponse (`started`, `started_ids`, `launched`, `ok`, `cleared_ids`…) — et un QUATRIÈME exemplaire du ▶ dans l'outil `start_<app>` de l'assistant (`tool_api._triad_fns`), dont « tout lancer » avait divergé du bouton dans cinq apps (avatarizer, transcriber, composer, enhancer, synthesizer : l'outil ne lançait que l'attente). Trouvés en route : le « tout lancer » du describer était MORT (`@require_GET` puis `@require_POST` : le POST de la barre recevait 405) ; celui du converter et celui du générateur lançaient SANS verrou ; l'imager avait une vue « relancer » au corps identique au ▶. ✅ **BRIQUE LIVRÉE et PORTÉE le 2026-10-29** : `common/utils/item_views.make_item_views(work_model, app_id, task \| task_for, reset_on_start, startable, pending, pending_exclude, queryset, progress_key, queue_settings, apply_settings, on_queue_settings, on_delete, batch_model)` → `{'start', 'start_all', 'clear_all'}` — les crochets et leurs noms sont ceux de `make_batch_views` (#36), de `make_progress_views` (#37) et de `TRIAD_SPECS`. Réponses : ▶ `{success, id, task_id, status: 'RUNNING'}`, refus 404 / 409 / 400 (`startable`) / 503 (tâche non envoyée : l'élément revient en attente) ; « tout lancer » `{success, started, count, errors, skipped}`, les réglages postés (enhancer, synthesizer) VÉRIFIÉS sur toute la file avant le premier lancement, le geste à effets (voix remplacée, l'ancienne libérée) sous le verrou seulement (`on_queue_settings`) ; « tout effacer » `{success, deleted}`, SANS les éléments en cours (la règle du composer — les autres retiraient sous une tâche qui écrivait encore, l'avatarizer refusait toute la file), chaque élément par LE geste de retrait (`discard_element`, que `batch_delete` emprunte désormais), lots vidés retirés fichier compris. UN GESTE, DEUX PORTES : `start_one_item` / `start_queue` ; la fabrique INSCRIT sa déclaration par modèle (`declaration_for`) et l'outil `start_<app>` la lit — même sélection que le bouton ; la remise à zéro PAR PROCESS s'inscrit de même (`process_views.process_reset_for`). `TRIAD_SPECS` ne porte plus ni tâche, ni remise à zéro, ni sélection (repli seulement pour une app hors fabrique) : c'est ce qui faisait refuser la triade d'une jumelle, dont les vues générées n'ont pas les fonctions nommées — **triade injectée 10/10 jumelles le jour même**. Le manifeste porte la sélection déclarée à côté de la triade (`tool_api.start_selection`, dérivée, jamais réécrite dans `TRIAD_SPECS`) ; le générateur appelle la fabrique (`_iv` en tête du module généré) au lieu d'écrire ses trois corps. Portage : dix apps + la file audio de l'enhancer ; lecteurs JS de `started_ids` (transcriber, enhancer ×2) passés à `started`. Au passage, `wama-eta.js` n'est plus chargé deux fois (`_app_scripts.html` le reprenait après `base.html`, depuis `defab85a`). ✅ **Le même jour, décision de Fabien : « un menu déroulant pour que l'utilisateur précise son choix »** — la barre de file commune (`_queue_actions.html`) rend chaque action en bouton + ▾ : le clic principal suit la règle DÉCLARÉE de l'app, le ▾ offre les périmètres de la fabrique (`START_SCOPES` : En attente · Échecs · Non réussis · Tout relancer ; `CLEAR_SCOPES` : Terminés · Échecs · En attente ; `?scope=`, un périmètre inconnu = 400), aucun élément EN VOL (`IN_FLIGHT` : en cours, en attente de ressources) n'étant jamais relancé ni retiré. Les entrées sont grisées quand leur périmètre est vide, avec leur nombre — compté par le SERVEUR (`queue_progress` publie `unfinished` et `relaunchable`, `wama-global-progress.js` bascule les entrées au même tour que le ⬇) ; la confirmation de l'effacement annonce les fichiers libérés de CE périmètre (`api_released_files_preview` lit `ItemStart.to_clear`). Aucun JS de câblage neuf : `queue-actions.js` câble tout élément qui porte `data-queue-start-url` / `data-queue-clear-url`. L'anonymizer est alors porté entier : sa « chaîne de lot » (`ProcessView` → `process_user_media_batch`) ne chaînait rien — elle lançait déjà une tâche par média par `begin_processing` après avoir remis TOUTE la file en attente ; ce cas est l'entrée « Tout relancer » (`REMOVAL_LEDGER` R189). Critère `item_views_common` (10/10) ; `anti_race` reconnaît la fabrique (sans quoi une app portée devenait « non applicable », aveugle) ; `app_access_view` lit aussi la forme appliquée à une vue de fabrique. Gardes : `tests_item_views` (garde générique du catalogue, sans exemption — contre-épreuve : rouge sur l'anonymizer tant qu'il en portait une ; menus sur la PAGE servie des dix apps — contre-épreuve : tables vidées → rouge). ✅ **2026-11-08, décision de Fabien : « ajouter la modalité périmés aux boutons lancer et effacer »** — `START_SCOPES` et `CLEAR_SCOPES` gagnent « Périmés » (`stale`) ; un filtre de périmètre peut être une FONCTION (`item_views.narrowed`) quand ce qu'il juge ne vit pas sur l'élément : `stale_only` lit les lignes de process par `process_runs.stale_ids`, la MÊME requête que le compteur `stale` de la barre de file (`progress_views._counts` : des CARDS, une card à deux lignes périmées compte une fois) — le périmètre lance ou efface exactement ce que la barre compte. Gardes : `QueueScopesTest.test_the_stale_scope_…`, `StaleCountTest` (contre-épreuves rouges) | F5 | ✅ brique | portage 10/10 |
| 40 | **Une jumelle n'avait pas d'outil de création** (mesuré le 2026-10-29 : `tool_api`, `tool_api_item_id`, `studio_runnable`, `studio_params_module` rouges sur les DIX jumelles — sans `add_to_<jumelle>`, pas de triade complète pour l'assistant, et pas de nœud du Studio : `generic_runner._twin_can_create`). Le précédent existait depuis le 2026-08-30 pour « Envoyer vers… » : l'importeur d'une jumelle est DÉRIVÉ de celui de sa source, re-ciblé par `app_label` (`filemanager.views.importer_for`). ✅ **Même mécanisme le 2026-10-29 (décision de Fabien : option A)** : les dix créateurs de `tool_api` (`add_to_anonymizer/enhancer/describer/transcriber/reader/avatarizer`, et les façades `create_image`, `synthesize_text`, `compose_music`, `convert_file`) reçoivent `app_label` — fichier désigné, modèle résolu (`django_apps.get_model(app_label, …)`) et naissance sous ce nom ; leurs aides de naissance aussi (`anonymizer.views.process_media(app=)`, `synthesizer.services.create_synthesis(app=)` et son lot, le lot d'un élément du composer). `add_to_<jumelle>` est dérivé au chargement de `tool_api` (`_register_twin_creators`, là où `start`/`status` d'une jumelle sont injectés) : l'outil de sa source, `app_label` FIXÉ ; une source non re-ciblable n'en donne pas (plutôt pas d'outil qu'un outil qui écrirait dans l'ORIGINALE). La règle est UNE, partagée avec les importeurs d'« Envoyer vers… » (`filemanager.importer_for`) : `sandbox.retarget_callable` — la revérification du 2026-10-29 l'a trouvée écrite deux fois. `app_label` est un paramètre INTERNE (`INTERNAL_TOOL_PARAMS`), retiré par l'accesseur unique des signatures (`_tool_signature`) : jamais annoncé (description, schéma MCP, ports du Studio), jamais accepté d'un appelant — un modèle de langage ne choisit pas l'app dans laquelle il écrit. Au passage, `compose_music` et `convert_file` lancent par LE ▶ de la card (`item_views.start_one_item` sur la déclaration du modèle de l'élément — une jumelle lance donc sa propre tâche ; `convert_file` posait « en cours » à la main, sans verrou) ; `add_to_reader` rend le nom REÇU au lieu de relire la propriété de glu `filename`. Vérifié de bout en bout sur les dix jumelles installées : chaque `add_to_<jumelle>` crée son élément dans le modèle de la jumelle. ✅ **Option B, les RÉGLAGES (2026-10-29, décision de Fabien)** : la fonction de naissance de chaque app (`new_<élément>_settings`, cascade `new_element_settings` : défauts du schéma ← réglages retenus de l'auteur ← ce qui est donné) est désormais celle des QUATRE gestes — le dépôt et le lot l'avaient, l'import d'« Envoyer vers… » depuis le 2026-10-13, l'outil de l'enhancer le matin même ; les huit autres outils de création écrivaient leurs propres défauts dans leur signature et ignoraient les réglages retenus (mesuré : le composer naissait `musicgen-small`/10 s contre « auto »/210 s au schéma, l'imager `hunyuan-image-2.1` contre « auto », 512×512 au lieu des dimensions du modèle). Un argument donné devient le « posté » de la naissance (`tool_api._given`) ; un choix hors schéma reste refusé à la porte unique (`execute_tool` → `schema_refusals`), jamais remplacé en silence. L'avatarizer dérive `quality_mode` de `use_enhancer` et valide son modèle d'animation comme sa card ; le converter avait déjà sa voie unique (`apply_birth_settings`). Garde : `tests_birth_settings.ToolsAreBornLikeACardDepositTest` (contre-épreuve sur le `tool_api` d'avant : 8 rouges, l'enhancer vert). ✅ **Et le FICHIER reçu propose ses réglages aux originales aussi (2026-10-29, option de Fabien « brique + gestes à fichier »)** : `d6f88032` donnait `inputs=` (`Param.default_from`, `input_proposals`) aux seules naissances GÉNÉRÉES. Les dix naissances d'origine l'acceptent et le transmettent ; `user_settings.inputs_by_port(app, *fichiers)` range chaque fichier sous le port de travail dont les natures contiennent la sienne (`app_registry.file_ports_for`, la lecture de l'intake — la revérification l'a trouvée écrite deux fois) et ne lit aucun port quand l'app ne déclare aucun `default_from` (la première lecture, à froid, coûte ~8 s). Le passent : le dépôt de la card (anonymizer par `process_media`, describer, reader par fichier, transcriber, enhancer image/vidéo et audio, converter et sa conversion rapide, synthesizer, composer — la naissance refaite avec le morceau à reprendre, modèle inchangé —, avatarizer pour son audio, imager `describe2img`/`img2img`/`img2vid`), « Envoyer vers… » (huit importeurs) et les outils de l'assistant (un chemin donné se lit par `designated_file`, sans rien copier). Au passage, deux importeurs naissaient hors de la cascade : le synthesizer (valeurs du VOLET, `synthesis_panel_values`) et l'imager (défauts du modèle) — ralliés. Restent tels quels, par décision : les lots et les créations sans fichier (URL, texte). Gardes : `tests_birth_settings.FilesProposeAtBirthTest` (contre-épreuve : 14 gestes rouges, brique neutralisée). ⏳ Reste de B : le CODE de création autour (fichier désigné, élément créé, propriétés lues) est encore écrit par geste ; seuls les réglages sont communs. Gardes : `tests_tool_api_twins` | F6/F8 | ✅ dérivation | 10/10 jumelles |
| 41 | **Les jumelles s'écartaient de leur source de −4 à −12 points** (mesuré le 2026-10-30, question de Fabien : « combler les trous du générateur » ; écart cumulé des dix jumelles **−92**). Relevé critère par critère, VERT dans la source et pas dans la jumelle, puis départagé : ✅ **trois aveuglements de la GRILLE**, pas du générateur — `tool_api_item_id` (l'outil d'une jumelle est DÉRIVÉ à l'exécution, `_register_twin_creators` : le critère lit désormais le registre des outils et ce qu'il enveloppe, sans repli sur la source), `quality_intent` (le schéma généré déclare le curseur en dictionnaire, `'type': 'intent'`, que le motif ne voyait pas), et `reconcile_orphans`, remis à jour quand les sources ont adopté la brique ci-dessous ; ✅ **quatre trous du GÉNÉRATEUR**, comblés en lisant le commun : la réconciliation des orphelins (`IndexView` générée → `process_control.reconcile_queue_of`, brique écrite pour l'occasion et lue aussi par les dix sources, R191), la garde `app_access` des gestes qui LANCENT (`start`, `start_all`, `batch_start`, `start_process` — retirée du générateur le 2026-11-05, R215 : le middleware juge toutes les routes), le pied COMMUN des modales ⚙ (`_settings_modal_footer.html` greffé par `footerTplId`, « Enregistrer et démarrer » enchaîné sur le lancement de l'élément ou du lot) et le bloc `console_app_name` de l'index. Écart cumulé après régénération : **−50** (sources 1069/1070). ✅ **Palier du 2026-10-31 (−50 → −46)** : `download_all` TOUJOURS émis par la fabrique (`_pv`), qui lit d'abord les fichiers de résultat de la spec de détail (`sorties_de`) — le bouchon 501 tombait faute de colonne déclarée ; `card_gear` : le modèle généré expose `gear_data` (brique `card_gear`, une propriété : aucune migration, `makemigrations --check` vide sur les huit jumelles), le bouton ⚙ le porte, la racine de la card ne recopie plus ses `data-*` et l'ouvreur lit par `WamaInspector.gearValues`, comme les dix apps ; route d'un geste MULTIPLEXÉ par la source sur sa page (`upload/` → `IndexView.post` chez l'anonymizer) : la vue conventionnelle générée (`urls_gen.routes_target`) — `anonymizer_01.import` rendait 405. Ce dernier geste a rendu VISIBLE un écart de la SOURCE : l'anonymizer n'a pas de route d'édition d'élément conventionnelle (`save_media_settings/`, l'id dans le POST — `settings_route` FAUX, AGENTS.md), donc la ⚙ de sa jumelle n'a pas d'ouvreur : c'est un PORTAGE de l'anonymizer (§3.1), pas un trou du générateur. ✅ **Porté le 2026-10-31** (`REMOVAL_LEDGER R192`) : `settings/<int:pk>/` nommée `update_settings` (lecteur commun + LA fonction de réglage que la fabrique de lot reçoit, « Enregistrer & relancer » enchaîné sur le ▶ côté page) et `duplicate/<int:pk>/` nommée `duplicate` (le kwarg `media_id` faisait rendre 500 à la vue générée ; l'alias `duplicate_media` du générateur retiré) — `settings_route` **10/10**, l'anonymizer entre au contrat `tests_item_settings_contract`, jumelle régénérée : `POST /anonymizer_01/settings/<pk>/` → 200. ✅ **Puis le 2026-11-01, les RÉVISIONS GARDÉES d'une jumelle** : la source du composer les déclare dans son `apps.py` (`keep_outputs('composer', …, fields=…)`), l'EXTRACTION ne les portait pas au manifeste, et `composer_01` naissait avec le champ `kept_outputs` sans sa déclaration à la rétention (`tests_kept_revision_outputs` rouge). L'extraction lit désormais la déclaration (`revisions.kept_declaration` → `processing.revisions`, `fields` compris) et `apps_gen` la rejoue avec ses `fields` ; garde `tests_codegen_from_scratch.KeptRevisionsAreExtractedTest` (contre-épreuve : extraction neutralisée → rouge). ⏳ **Restent, mesurés** : la PORTE DES VOIX (relevé le 2026-11-01, `tests_voice_refs` rouge sur synthesizer_01 et avatarizer_01 — la régénération n'y peut rien) : les sources résolvent la voix de référence par `speaker_wav_for` dans leur glu (`synthesizer/workers.py:240`, `synthesizer/views.py:930` pour l'aperçu, `avatarizer/workers.py:81`) ; les jumelles n'ont plus de `workers.py` depuis la substitution des tâches du 29/10 et rien de généré n'appelle la porte, `output_naming` (6 — sortie nommée à la main par la glu), `download` d'UN élément (aucune fabrique commune : chaque source écrit la sienne), `input_match_ui` (5 — la politique de chaque source vit dans son `_input_match_meta`), `during_preview` (5), `media_paths` (5 — `upload_to` du modèle généré, migrations), `backend_routes` / `backend_packages` / `hf_cache_isolation` (glu des tâches), `model_caps_ui` (4), `item_views_common` (imager_01, transcriber_01 : vues RECOPIÉES, pas générées). Gardes : grille (`sandbox_apps`, écart par jumelle), `tests_codegen_lot`, `tests_sandbox_coherence.TwinGridReadsWhatIsInjectedTest`. ✅ **Palier du 2026-11-06 (demande de Fabien : « compléter codegen pour arriver à 100 % sur les jumelles, puis les apps en bac à sable » ; « fais d'abord les paliers déterministes, on verra la glu après »)** — les dix jumelles RECRÉÉES avec le générateur du jour (`remove` / `create` / chaîne complète, elles dataient du 29/10), puis : ① **les gestes de card générés sont ceux de la fabrique** — ⏹ ⬇ 🗑 ⧉ ⚙ `= _iv['<geste>']` sous le nom que la route déclare, la colonne de progression déclarée remise à zéro par la déclaration d'élément (`reset_on_duplicate`), la file à FK directe par `auto_wrap_orphans` / `build_batches_list(work_attr=None)` comme le converter depuis R207, une FK directe nommée autrement que `batch`/`batch_row_index` REFUSÉE (`REMOVAL_LEDGER R218` ; garde `tests_codegen_lot.GeneratedCardGesturesTest`, contre-épreuve rouge) ; ② **un gabarit généré qui ne compilait pas** : depuis `c689ab639` (2026-11-03) le gabarit « attache » citait une balise `url` nue dans un commentaire JS — Django la lit, `'url' takes at least one argument` : synthesizer_01, composer_01, imager_01 et avatarizer_01 revenaient au témoin sur `urls+views+templates` ; aucun test ne compilait les gabarits rendus (`tests_codegen_templates.GeneratedTemplatesCompileTest`, rouge sur trois sources avant correction) ; ③ **les angles morts de huit critères de la GRILLE**, chacun avec sa garde et sa contre-épreuve en mémoire : `media_paths` (la forme qualifiée `wama.common.utils.media_paths.UploadToUserPath(…)` du `models.py` généré), `model_caps_ui` (la forme littérale `'cap_from': {…}` du `params.py` généré), `catalog_entry` / `filemanager_import` / `access_policy` d'une app NÉE d'un manifeste (fiche et accès injectés au démarrage, `_born_catalog_entry`), `tool_api_item_id` (créateur dérivé `_born_creator`), `user_scope` (le compte passé aux fabriques, `get_user=` — les douze apps rougissaient d'avoir confié le scope à la brique) et `output_naming` (le résultat texte déclaré `output_text=` nommé par la fabrique ; la forme FICHIER n'est pas reconnue, elle garde le nom de la glu) ; ④ **le squelette des apps nées** (`models_gen`, chemin sans facette `data`) émet `gear_data` (une émission pour les deux chemins, `_gear_data_lines`) et `QueueOrderMixin` sur le lot, comme les dix sources — la fabrique `queue_manipulation` écrivait `queue_index` sur une colonne absente (`tests_codegen_from_scratch`, deux contre-épreuves rouges ; writer_01 et translator_01 régénérés, migrations `queue_index` additives et `upload_to` sans SQL). **Mesuré** : écart cumulé des dix jumelles **−45 → −38** (recréées puis régénérées : converter −3, anonymizer −4, composer −4, enhancer −4, synthesizer −4, reader −5, describer −6, avatarizer −8, imager 0, transcriber 0) ; apps nées : translator_01 **89 → 95 %**, writer_01 **84 → 91 %**. *Constats corrigés le même jour* : « `download` d'UN élément (aucune fabrique commune) » est faux depuis `make_item_views` (R200/R201) ; `media_paths` et `model_caps_ui` n'étaient pas des trous du générateur, mais de la grille. ⏳ **Restent, mesurés et départagés** : la GLU (marche B, reportée) — membres de modèle écrits par la source et encore lus (`get_tts_model_display`, `update_metadata`, `filename`, `get_type_icon`, `SCORE_FIELDS`… : `models` revient au témoin sur converter, synthesizer, composer, imager, avatarizer, transcriber), symboles d'app importés entre fichiers (`stop_process`, `CLASSES_SETTING`, `REFERENCE_GUIDED_MODES`, `VOICE_SETTINGS`), la page de correction du transcriber (`surfaces.py` copié importe `_editor_segments` / `correction_saved` des vues : `urls+views+templates` revient au témoin), et la glu des tâches (`backend_routes`, `backend_packages`, `hf_cache_isolation`, `output_naming` fichier, `during_preview`) ; le domaine audio de l'enhancer (#42 ⑦) ; `input_match_ui` (5 — le câblage `wireMatch` du Studio à extraire en brique, puis à faire adopter par les sources avant que le générateur l'émette) ; la remise à zéro de copie PROPRE à chaque source (`reset_on_duplicate` déclaré dans `make_batch_views` de huit sources, absent du manifeste : à extraire comme les révisions gardées) ; pour les apps nées, des DÉCLARATIONS de leur manifeste — `help_source` du sélecteur de moteur (`model_help`), `ingest` (`url_ingest`), le champ prompt (`prompt_*`, writer) — et `toast`, rouge sur une ABSENCE (aucun JS d'app, aucun `alert()`) : applicabilité du critère à trancher. *Revérification du même jour* : la grille réécrivait le prédicat « app née » au lieu de lire `sandbox.born_apps` — ramené (`conformity_checker._born_catalog_entry`, mesure inchangée) ; *seconde revérification* : ses deux copies antérieures à ce palier ramenées aussi (`app_registry`, défaut de `conventions` au chargement, 2026-10-01 ; `tests_surface_witness`) — mêmes apps désignées, `from_manifest` étant posé à toute naissance (`app_sandbox._create_from_manifest`, recopié par `inject_sandbox_catalog`) —, et les clés exigées d'une fiche dites une fois (`_CATALOG_REQUIRED`). ⏳ Reste consigné : la remise à zéro d'une copie dont la progression porte un autre nom (`bv_reset`, anonymizer_01) écrit en littéral les clés de `batch_views.DEFAULT_RESET` — repris de l'ancienne vue ⧉ générée ; `make_batch_views` n'a pas de `progress_field` (celui de `make_progress_views` existe), c'est là qu'il se comblerait. ✅ *Comblé le 2026-11-09* : `make_batch_views(progress_field=…)` — ses remises à zéro par défaut (▶ et ⧉ du lot, ⧉ d'une card par `_ELEMENT_DECLARATIONS`) visent la colonne déclarée (`batch_views.default_reset`), et `batch_status` la lit ; la jumelle la passe au lieu de recopier les clés. Mesuré au passage : le ▶ de lot de la jumelle laissait `blur_progress`, et le `batch_status` de l'anonymizer RÉEL disait 0 (il lisait `progress`) — l'anonymizer déclare désormais sa progression une fois pour ses deux fabriques (`views.PROGRESS`). Garde `tests_batch_views.DeclaredProgressColumnTest`. *Même jour, suite* (« compléter au mieux les jumelles les plus basses, sans décision ») : ✅ l'appariement entrée ↔ modèle (`input_match_ui`, rouge sur cinq jumelles) — la page générée n'appelait jamais `WamaInputMatch` ; la vue d'index lit désormais `input_match.card_match` (la lecture que sert la modale d'entrée du Studio, `studio/views.py`) et le gabarit appelle la brique comme `wama-studio-entry.js` (`wireMatch`), sur le select du volet et les ports de la card (`WamaInputSlots.filePorts`), ligne d'état rendue par la card v4 (`match_status_id`) ; garde `tests_codegen_templates.GeneratedInputMatchTest`, contre-éprouvée rouge. Page servie mesurée : appariement réel sur reader_01 (8 modèles), anonymizer_01 (42), enhancer_01 (11), synthesizer_01 (10), imager_01, composer_01. ⚠ **describer_01 passe VERT sans rien apparier** : `card_match` n'y juge aucun port (sa source apparie les MODALITÉS de sa cascade de vision, `describer/templates/describer/index.html:167`) — un vert d'adoption, pas de fonctionnement (`WAMA_VERIFICATION`). ⏳ Trouvé à la /reverif : le câblage JS de l'appel est écrit DEUX fois (le gabarit généré et `wama-studio-entry.js`, `wireMatch`) — sa place est `wama-input-match.js`, adoptée par les deux (`INPUT_MODEL_MATCHING §6.4`, ligne du 2026-11-06). ✅ *Soldé le 2026-11-09* : `WamaInputMatch.fromCardMatch`, appelé par `templates_gen` et `wama-studio-entry.js` (`wireMatch` n'y garde que ce qui est au Studio) ; `input_match_ui` reconnaît ses deux entrées ; garde `tests_input_match_card_match`. Restes NON sans décision, relevés un par un : la glu des tâches (`hf_cache_isolation`, `backend_*`, `select_model`, `quality_intent`, `during_preview`, `output_naming` — marche B) ; la seconde famille d'éléments de l'enhancer (`audio_*`, un second modèle d'élément que le générateur ne porte pas) ; le process « Sortie » de l'avatarizer, déclaré par `output_spec(key='enhance')` dans la source et aplati en `ProcessSpec` par le manifeste — le reconnaître au seul `watched` serait deviner ; le nommage de sortie du reader (`output_name=_output_stem`, fonction d'app) ; aux apps nées, `url_ingest`, `model_help`, `prompt_*` (déclarations à décider), `toast` (aucun `.js` d'app généré). Et ce que « complète par génération » exige au-delà de la grille — le `requires` d'une app n'énumère pas ce qu'elle exige pour tourner : `ROADMAP §18.3`, point 4 | F1/F3/F5/F6/F7 | 🔄 9 critères refermés, puis palier du 2026-11-06 | −92 → −46 ; recréées : −45 → −38 → −33 |
| 42 | **Le DOMAINE est un niveau de STRUCTURE : ses sous-structures se lisent à la déclaration, rien n'est rebranché par app** (cartographie du 2026-11-01, question de Fabien « les applications originelles sont-elles parfaitement alignées et gèrent-elles bien leurs domaines ? » ; plan accepté le même jour : « le domaine n'est qu'un niveau de structure qui contient des sous-structures »). Mesuré : la DÉCLARATION est complète et gardée (`app_modes`, `tests_domain_declaration`), les briques de page se restreignent à un domaine (`card_domain`, `queue_context`, `centre_slots`) — mais à partir de DEUX domaines, l'imager et l'enhancer rebranchaient à la main, chacun à sa façon : ① le domaine d'un élément (l'imager redisait sa liste de modes vidéo quatre fois à côté de sa spec) ; ② la bascule d'onglet (enhancer `WamaModes` + bascule en ligne, imager onglets Bootstrap) et la barre de progression du 2ᵉ domaine (recopiée en HTML, `_global_progress.html` à identifiants fixes) ; ③ le domaine d'un fichier arrivé hors de la card (`domain_for_category` sans appelant ; trois listes d'extensions à l'enhancer, l'importeur de l'imager tout en image) ; ④ les vues d'un élément (dix `audio_*` et quatre paires de fonctions à l'enhancer) ; ⑤ la clé des réglages retenus (fil ⑥, trois règles de clé, noms de domaine à fixer par une règle dérivable) ; ⑥ le nœud Studio (domaine principal seul), l'assistant (`audio_enhancer` en dur) et la grille (`audio_` en dur) ; ⑦ le générateur, qui ignore les domaines (`enhancer_01` : 31 bouchons 501). ✅ **① le 2026-11-01** : `ImageGeneration.VIDEO_MODES` (la liste, une fois) ; la spec désigne le domaine par un CHAMP (`{'field': 'generation_mode', 'map', 'default'}`, forme `spec_value` gagnant `default`) ; `app_modes.domain_filter` / `domain_filters` en tirent les éléments EN BASE, et `make_progress_views` en déduit les barres par domaine (l'imager ne les écrit plus) ; naissance, card et modale lisent `element_domain` / `domain_schema` (`REMOVAL_LEDGER R195`). Gardes : `tests_domain_declaration.DomainsAreFoundInTheDatabaseTest` (filtre exact par domaine, barres déduites, une card partagée nomme ses domaines par un champ) — trois contre-épreuves rouges. ✅ **② le 2026-11-01** : la pièce `common/_domain_tabs.html` (`WamaModes.domainTabs` / `showDomain` : un onglet par domaine déclaré, avec son nombre d'éléments, ses volets de file `.tab-pane[data-domain]` et ses réglages `[data-domain-settings]`, le domaine retenu par app) ; `common/_global_progress.html` reçoit `app` / `domain` / `queue_id` et lit son adresse et sa clé de la déclaration (`queue_context` : `progress_url`, `progress_key`, la règle du ⬇ de la file), puis démarre seule — une barre par domaine, l'ETA de SA file, les compteurs de la page par l'onglet montré ; les dix pages et le générateur l'incluent avec `app`, plus aucune n'écrit `WAMA_GLOBAL_PROGRESS_URL` (`REMOVAL_LEDGER R196`). Gardes : `tests_domain_page` (quatre contre-épreuves rouges). ✅ **③ le 2026-11-01** : le domaine d'un fichier arrivé hors de sa card est celui de sa NATURE — `app_modes.file_nature` (extension déclarée par l'app, `category_of_path`, `accepts` du domaine ; la lecture propre d'un domaine DÉCLARÉE, `extension_natures` : le GIF de l'enhancer par sa route vidéo), `arrival_domain` (le premier domaine déclaré qui le prend) et `surface_file_nature` (la porte d'une surface) ; l'importeur de l'enhancer et celui de l'imager, les vues de dépôt et de lot de l'enhancer, sa dérivation au téléchargement et les deux outils de l'assistant les lisent, à la place de leurs listes d'extensions (qui refusaient ce que « Envoyer vers » offrait) ; la réponse de l'import dit le domaine qui a reçu et « Envoyer vers » le retient pour la page de l'app (`WamaApp.rememberDomain`, la clé de `WamaModes.domainTabs`) (`REMOVAL_LEDGER R198`). Gardes : `tests_domain_arrival` (quatre contre-épreuves rouges). Reste à l'étape ⑦ : le générateur ne lit pas encore `extension_natures` (la colonne de nature d'une jumelle s'écrit par `category_of_path`, `views_gen`). Jumeaux de `file_nature` relevés à la revérification, ✅ portés le 2026-11-01 (Fabien : « Pour le Describer, on aligne… `.ico` est un icône, plutôt image… Et on porte pour le reader ») : le describer lit la nature d'un fichier à la taxonomie commune par son domaine (`content_analyzer.file_nature`, sur `app_modes.domain_nature` — la lecture sans la porte, pour un fichier reçu d'une URL ; un `.aiff`, un `.heif`, un `.qt`, un `.ts` acceptés étaient décrits comme des documents) ; `.ico` est une image de la taxonomie (`ICON_EXTENSIONS`), qu'aucune app n'accueille encore (aucun moteur éprouvé) ; la porte des importeurs est UNE, au répartiteur (`accepts_file`), celles du reader et du synthesizer retirées (`REMOVAL_LEDGER R199`). Le converter garde `detect_media_type`, sa POLITIQUE d'acceptation (`SUPPORTED_CONVERSIONS`), qui n'est pas une copie. ✅ **④ les 2026-11-01 et 02** : les gestes d'une card — ⏹ ⬇ 🗑 ⧉ ⚙ — par la fabrique commune (`item_views.make_item_views`), lus à la déclaration que l'app donne déjà à sa fabrique de lot (`batch_views.element_declaration`) ; la copie rangée par `batch_common.place_copy` (sœur dans un vrai lot de celui qui duplique, sinon son propre lot d'un), le résultat servi comme son ZIP l'écrit (`ResultArchive`), « tout effacer » par le nettoyage déclaré au lot. Portés : l'enhancer (ses deux domaines — cinq vues `audio_*` et leurs cinq jumelles image / vidéo), le describer, le reader (`REMOVAL_LEDGER R200`). Critère `element_views_common` ; garde `tests_element_gestures` (`NOT_YET_PORTED`, ne peut que rétrécir). Le 2026-11-02, les sept autres (`REMOVAL_LEDGER R201`) — Fabien : « il faut terminer d'aligner et porter les apps originelles ». Mesuré avant : quatre règles de placement de la copie pour dix apps (sœur dans tout lot : describer, synthesizer, avatarizer ; dans un vrai lot seulement : transcriber, composer ; jamais : l'audio de l'enhancer ; aucun lot : reader, anonymizer, converter, imager), trois ⏹ (en échec ; en attente sans le dire, process ouverts — anonymizer, converter ; « réinitialisé » — imager), et une ⚙ de lot qui écrivait ce que la ⚙ d'une card refusait (la voix d'un job standalone de l'avatarizer, les classes à flouter réduites à la première). Chaque app n'a gardé que sa SPÉCIFICITÉ, déclarée : `on_stop` (les verrous de l'anonymizer, le message d'état du transcriber), `item_settings` + `item_empty_is_value` (titre, date et intervenants du transcriber ; format vide = automatique au converter ; paroles vidées au composer), `settings_file` (la voix du synthesizer), et au lot `list_settings` (les classes de l'anonymizer) et `batch_extra` (la nature du lot d'un : `media_type`, `domain`) ; le dossier de job de l'avatarizer passe au nettoyage du lot (« tout effacer » et la 🗑 de lot le laissaient). Restent deux vues qui DÉLÈGUENT au geste commun, pour leur adresse : `cancel` du converter (une conversion rapide est retirée, pas arrêtée) et `force_reset` de l'imager (ancienne adresse du ⏹). Le « Enregistrer et relancer » du composer enchaîne le ▶ côté page, comme les neuf autres. Grille fonctionnelle : `<app>.duplicate_delete` juge où la copie atterrit (`ui_smoke._copy_placement_verdict`) — il dépliait le lot de deux né d'une card seule au lieu de le dire. ⏳ ⑤ → ⑦, dans cet ordre ; puis le domaine `document` de l'anonymizer, qui se réduit à le déclarer. Les NOMS de domaine (étape ⑤) suivent la règle tranchée le 2026-11-01 : l'objet du verbe de l'app (`action_label`, à déclarer à `APP_CATALOG`), ses natures dans l'ordre de la taxonomie — ce que le domaine reçoit pour Comprendre / Transformer, ce qu'il produit pour Créer (`APP_CATEGORIES`) ; avatarizer `video`. ⏳ ⑦ — restes du domaine `document` de l'anonymizer_01 côté générateur (session Anonymizer Docs, 2026-11-10, `ROADMAP §16.4bis`) : (a) `function_specs_gen` ne rend pas `applies` (`function_specs_gen.py:15`), d'où les cinq process proposés à une image comme à un document, quand la source les réserve par `element_domain` (`anonymizer/function_specs.py:137-151`) — piste : le nœud du manifeste `pipeline` DÉCLARE son domaine ; (b) la page générée n'a pas d'onglets de domaine ; (c) la porte de dépôt générée lit `category_of_path` (`views_gen.py:387`), pas `surface_file_nature` (= ③) ; (d) les vues d'URL et de lot générées pourraient lire `app_modes.surface_source_nature` (née le 10/11). **Suspendus à une question de fond** (Fabien, 2026-11-10) : le domaine doit-il monter AU-DESSUS de la page (File d'attente, Console, À propos, Aide), la page d'un domaine devenant celle d'une app mono-domaine ? Si oui, (b) se règle dans le SOCLE et les jumelles en héritent — ne pas le recopier dans le gabarit généré avant la décision. Constat, état de l'art et options : `MODES_QUEUE_UX.md §2ter` ; l'interface spatiale : `WAMA_SCENES_3D.md §3.7` | F2/F3/F5/F8 | 🔄 ① ② ③ ④ faits | — ✅ **⑤ le 2026-11-12, la BASCULE** (décisions de Fabien : le synthesizer retient tout son volet, les lignes orphelines de `writer_01` / `translator_01` rendues au volet) : la brique `user_settings` dérive SEULE la clé `<domaine>.<nom>` (`param_schema.setting_key` : le domaine nommé, sinon le seul de l'app, sinon celui dont le schéma porte le réglage ; un nom que rien ne départage lève) ; un réglage hors schéma va au domaine du schéma principal (`app_modes.home_domain`) ; plus aucun `params.py` ne déclare `user_setting_key` ni `USER_SETTINGS_DEFAULTS`, le générateur ne les émet plus ; `user_settings.remembered_setting` lit un réglage par son nom (le curseur au lancement) ; les règles d'avant ne vivent plus que dans `align_setting_keys.LEGACY_RULES`. Plan appliqué en base : 132 lignes, preuve 69/69, 15 comptes (`logs/setting_keys/plan_20261112T122138.json`, réversible par `--revert`). Gardes : `tests_panel_user_settings` (clé par domaine sur chaque app, aucune règle propre, refus de deviner), `tests_setting_keys`, `tests_birth_settings` (un formulaire posté garde des valeurs, pas des listes). Restes : `transcriber_01` garde des vues COPIÉES d'avant la bascule (sa propre règle, par `key=`) jusqu'à sa recréation ; ⑥ et ⑦ inchangés. ✅ **Le domaine AU-DESSUS de la page, le 2026-11-12** (`MODES_QUEUE_UX §2ter`, décision de Fabien) : `navigation.page_domain` — l'adresse (`?domain=`), sinon le compte, sinon le premier domaine —, le titre du socle en sélecteur (`_page_domain.html`), plus d'onglets ; chaque domaine DÉCLARE ce qu'il fait (`description`) ; l'À propos, la Console (`console_utils.set_line_domain`, posé par le squelette de tâche) et le compte de la file sont ceux du domaine de la page ; le menu Applications offre les domaines en sous-menu (`navigation.domain_links`). 🔄 **⑥ le 2026-11-12, deux lectures sur trois** : l'app d'une surface se lit à la déclaration (`app_modes.surface_app` — la table `tool_api.TOOL_APP_ALIAS` est retirée) ; la grille lit les préfixes de routes déclarés (`app_modes.route_prefixes` — `audio_` était écrit dans quatre critères) ; l'assistant ouvre une app sur un domaine (`open_page(page, domain=…)`). RESTE de ⑥ : le nœud du Studio ne connaît que le schéma principal d'une app (`generic_runner.GENERIC_APPS`, `params_attr`) — **DÉCIDÉ par Fabien le 2026-11-14 : UN NŒUD PAR DOMAINE** (« sinon on complexifie ») — non construit. Ce que la décision entraîne, mesuré : `GENERIC_APPS` est indexé par APP et pointe UN schéma (`params_attr`), deux entrées disent en clair ce qu'elles taisent (`io_scope` : l'audio de l'enhancer, l'image de départ de l'imager) ; la facette `studio` du manifeste d'app, son écriture (`write_back`) et le contrôle d'aller-retour (`projection.studio_redundancy`) lisent cette entrée. Un nœud par domaine se DÉRIVE de `app_modes` (schéma, entrées acceptées, surface et donc outils de la triade : `domain_schema`, `accepts`, `domain_surface`) — à concevoir avec la facette `studio`, puis ⑦. — ✅ **⑦ (a), (c), (d) le 2026-11-14** : (a) un process DÉCLARE ses domaines (`ProcessSpec.domains`, une donnée comme `needs`) — jugé par `AppPipeline.applies` sur le domaine de l'élément (`element_domain_or_first`), refusé à la déclaration s'il nomme un domaine que l'app ne déclare pas, exporté au nœud du manifeste (`process.domains`), rendu par `function_specs_gen` ; l'anonymizer ne l'écrit plus en deux fonctions `applies` ; (c) la porte de la vue générée est celle de sa surface (`app_modes.surface_file_nature`) — le vocabulaire recopié `_TYPES_ENTREE` et `category_of_path`, qui range « document » toute extension inconnue, sont retirés (`REMOVAL_LEDGER R236`) ; (d) les sources (URL, ligne de lot) se lisent par `surface_source_nature`, CORRIGÉE au passage : la nature d'une plateforme n'était pas confrontée à la surface (une adresse de vidéo naissait « vidéo » dans une app qui n'en prend pas — mesuré sur les 22 apps du catalogue avant le branchement) ; une nature que seul le téléchargement dira n'est ni écrite ni signalée, le `derive` de l'ingest la pose. ⏳ **(b) reste, et il commence par une brique** : dans l'anonymizer réel, le partage des lots d'une page entre ses domaines est écrit dans la vue de l'app (`anonymizer/views.py`, `image_batches` / `document_batches`) — rien de commun à faire lire au gabarit. Ordre : la brique commune (les lots d'une page par domaine, depuis `element_domain_or_first`), son adoption par les apps à plusieurs domaines, puis le gabarit (`.tab-pane[data-domain]`, `[data-domain-settings]`, un hôte de réglages et un câblage d'import par domaine). Les jumelles ne portent ces changements qu'à leur régénération (fin de chantier). — ✅ **(b), marches 1 et 2 le 2026-11-15** : la brique `batch_common.batches_by_domain(app, lignes)` — une liste par domaine DÉCLARÉ, dans l'ordre de la déclaration, le premier élément du lot dit son domaine (`element_domain_or_first`), les deux formes de ligne lues (liaison `elem`, FK directe) ; adoptée par l'anonymizer et l'imager, qui l'écrivaient chacun dans leur vue (mesuré sans écart sur les lots réels : 27 et 19). L'enhancer n'a rien à ranger : un modèle d'élément par domaine, donc une liste par modèle. ✅ **Marche 3, côté LECTURE, le 2026-11-15** : `views_gen.page_domains(body)` dit les domaines qui PARTAGENT la page générée (plusieurs domaines sans préfixe de routes, que la spec de détail désigne par élément) — la vue et le gabarit lisent la même réponse. La vue : `domain_batches` (la brique), `domain_pages` (schéma et réglages retenus de chaque domaine, lus de la déclaration à l'exécution), chaque card décorée du schéma de SON domaine (`app_modes.element_schema`). Le gabarit : la forme des pages réelles — `_domain_tabs.html`, un volet `data-domain` par domaine (card d'entrée `card_domain`, barre, file), un hôte `data-domain-settings`, une barre de lot par domaine (`idBase`), le câblage de chaque domaine dans sa portée, ses ouvreurs de ⚙ déclarés pour lui (`queue-actions.js`, option `domain`). Les pièces s'écrivent une fois, avec des jetons que `_scoped` pose. Mesuré avant / après sur les douze manifestes d'app : dix pages à une file INCHANGÉES à l'octet, deux changées (anonymizer, imager). ✅ **Côté ÉCRITURE le 2026-11-15** : l'élément NAÎT avec le schéma et la mémoire de volet de son domaine (`_birth_domain` : la règle de la card sur un témoin non sauvé qui porte le champ que la spec regarde — la nature détectée, sinon ce que le dépôt poste ; `new_element_settings` / `save_panel_settings` avec `domain=`) ; la ⚙ d'un élément et celle d'un lot lisent le schéma de l'élément (`make_batch_views(schema=element_schema)`, le callable que la fabrique offre) parmi les noms de TOUS les schémas de l'app (`app_modes.app_schemas`). ⏳ **Reste, nommé** : (ii) ✅ **le 2026-11-17** : l'élément d'un domaine à routes propres est généré comme dans l'app réelle — le manifeste le porte (`processing.elements` : modèle, liaison de lot, spec de détail, aperçu, schéma ; chaque tâche dit son `model`), `views_gen.element_bodies` le rend comme une app : sa tâche sur SON modèle sous SA surface, ses registres sous sa surface, ses vues par les fabriques communes sous le préfixe de ses routes (`audio_*`), son volet sur la page de l'app (`element_pages.<préfixe>`, sa card). La règle de copie des jumelles renomme aussi les surfaces (`app_sandbox._surface_renames`) : `enhancer_01` s'inscrivait sous `audio_enhancer` et prenait, dans un même processus, la place du vrai domaine audio. Mesuré : 32 bouchons → 1 dans `enhancer_01`, onze apps rendues à l'octet ; (iii) ✅ **le 2026-11-16** : l'appariement entrée ↔ modèle se lit PAR DOMAINE (`input_match.card_match(app, ports, domain=)`, `select_match_meta(…, domain=)`, `auto_model.catalog_field(app, domain)` — le select et les modèles du schéma du domaine ; la page générée lit `domain_pages.<d>.input_match`). Mesuré : le volet vidéo de l'imager recevait les 10 entrées du domaine image pour 6 modèles vidéo ; (iv) ✅ **le soir du 2026-11-15** : `anonymizer_01` et `imager_01` régénérées (`views`, `templates`), leurs quatre pages par domaine servies sur un serveur jetable — le bon panneau, le bon volet, une file par domaine, aucune erreur de script ; ✅ **Gestes joués le 2026-11-16** (48 scénarios nocturnes des deux jumelles, comparés au relevé du 15/11 d'avant la régénération) : dépôt, ⚙, lot, volet, file — deux régressions ramenées (le volet de domaine généré n'était pas NOMMÉ : `id="<app>_<domaine>Tab"` ; l'instrument du volet droit lisait les champs du domaine masqué), six échecs d'avant inchangés (glu non générée). ⏳ leurs tests COPIÉS (114 rouges, mesure de convergence) n'ont pas de relevé d'avant la régénération. ✅ **2026-11-18 — les gestes nocturnes balaient CHAQUE domaine** (Fabien : « on balaye les apps, on balaye les domaines ») : une page par domaine ouverte par l'adresse (`ui_smoke.discoverable_pages`, `?domain=`), le lanceur lit le domaine d'un scénario (`nightly_tests.scenario_domain`), les instruments mesurent l'élément de ce domaine (`_element_model`) dans le volet montré (`_page_scope`, `PAGE_ROOT_JS`) avec un témoin de sa nature (`accepts`) ; détail `WAMA_VERIFICATION §3` et `PROJECT_STATUS §PALIER 2026-11-18` ; la glu commune « Sortie » rendue par le générateur quand ses arguments sont au manifeste (`tasks_gen._common_glue_call`). ✅ **2026-11-19→21, de bout en bout** : les gestes des seconds domaines joués sur un serveur jetable, les trois apps réelles à plusieurs domaines vertes. Leurs rouges venaient surtout des instruments (case de sélection cliquée, bouton de lot du domaine masqué, attente fixe) ; le reste était du générateur, ramené au commun : dépôt d'un fichier désigné, alias `create_generation`, ingest par élément, et un lot posté d'une card qui porte son volet et son domaine (`app_modes.domain_birth_field`). S'y ajoutent une course de la file (une réponse du suivi partie avant un retrait rechargeait la page) et la boucle de l'aperçu (`follower`). Détail et restes : `PROJECT_STATUS §PALIER 2026-11-21, « DOMAINES : DE BOUT EN BOUT »`. ✅ **⑥ l'assistant, le 2026-11-25** : UN créateur par app — `add_to_audio_enhancer` retiré (`REMOVAL_LEDGER R246`), `add_to_enhancer` reçoit dans le domaine que l'appel nomme, sinon dans celui de la nature du fichier (`arrival_domain`, la règle de l'import ③), rend la SURFACE de l'élément (que suivent lancement, suivi et regroupement à l'arrivée), annonce la réunion des schémas de ses domaines (`arrival_domains`, `param_schema.schema_union`) et applique celui du domaine qui reçoit (`tool_api._domain_settings`) ; `enhancer_01` reçoit les surfaces de domaine de sa source (`sandbox.surface_pairs`). Reste de ⑥ : le nœud du Studio par domaine (décidé le 2026-11-14, non construit). Détail : `WAMA_LLM` point 7, `PROJECT_STATUS §PALIER 2026-11-25`. |
| 43 | **Une app NÉE D'UN MANIFESTE n'avait ni outils d'assistant ni nœud du Studio — et ce qu'on lui ajoutait ne se régénérait pas** (mesuré le 2026-11-01, fil Discord n° 43 : « régénère une présentation avec le Writer » — « je ne dispose pas d'un outil Writer »). La dérivation du 2026-10-29 (#40) couvre les jumelles par leur SOURCE ; une app née de zéro n'en a pas (`inject_sandbox_registry` : « n'emprunte rien ici »), et `generic_runner._twin_can_create` nommait le manque : « celui du GÉNÉRATEUR ». Une tâche Claude Code lancée depuis Discord a alors écrit MAIN `add_to_writer_01` et `TRIAD_SPECS['writer_01']` dans `tool_api.py` — contre la décision du 29/10, et hors de toute régénération (`REMOVAL_LEDGER R197`). Second trou, sous le premier : les DÉCLARATIONS et la fiche de catalogue d'une app née d'un manifeste n'étaient écrites qu'à sa NAISSANCE (`app_sandbox create --from-manifest`) — une facette ajoutée au manifeste ne l'atteignait jamais sans la retirer, données comprises. ✅ **Le 2026-11-01 (décision de Fabien : « fais les deux, en entier »)**, sans mécanisme neuf : ① le registre retient de la naissance ses facettes `modes`, `prompts`, `tool_api`, `studio` (`app_sandbox.BORN_DECLARED_FACETS`, `born_registry_facts`), et un `substitute` réussi les RELIT avec la fiche de catalogue — régénérer, c'est relire le manifeste ; ② `sandbox.inject_sandbox_registry(born=…)` donne à une app née d'un manifeste l'entrée que SA déclaration porte, chemins écrits pour la clé du manifeste (`wama.writer.…`, comme sa facette `studio` depuis l'origine) et re-ciblés sur le label par `_retarget`, sous le juge `resolves` — la triade (`tool_api.triad_spec`, l'entrée que `write_back` projetterait à la promotion) et le nœud (`studio`, réduit aux `STUDIO_FIELDS`) ; ③ son créateur est DÉRIVÉ de la vue de dépôt de sa card (`tool_api._born_creator`) : un argument par port de l'accesseur commun (`studio_node_ports`, le contrat du Studio « un port arrive dans l'argument du même nom »), les réglages par `**params`, les fichiers désignés passés par les gardes (`designated_file`, puis `port_takes` — la liste que la card propose pour CE port, `port_accept` ; jusqu'au 2026-11-02 les extensions de l'APP, `accepts_file`, qui auraient refusé un port de référence d'une nature que l'app ne déclare pas) AVANT d'écrire, puis la vue `upload` générée POSTÉE (`_poster_vue`, la règle de `_preview_face` : réutiliser l'endpoint, jamais refaire sa logique) — seulement pour une app qui DÉCLARE sa triade (sans elle, une famille sans lancement ni suivi : `translator_01` n'en reçoit pas), par UNE règle (`_creator_origin`) que le Studio lit aussi (`creator_derivable`) : construire le créateur charge `generic_runner` pendant `tool_api`, et le Studio cherchait l'outil avant son enregistrement ; ④ l'intake (« que peut faire WAMA de ce fichier ? ») propose une app née d'un manifeste à qui peut l'ouvrir (`sandbox.born_apps`) — son exclusion visait les JUMELLES, qui doublent leur source ; c'est elle qui faisait prendre le Reader à l'assistant. ÉPROUVÉ PAR L'ASSISTANT (tour réel, `ilaas:qwen-3.6-35b`, « avec le Writer, rédige un CV moderne à partir de ce PDF ») : `add_to_writer_01` (type `cv`, PDF en référence) → `start_writer_01` → statut lu, document 399 en base. Le manifeste du Writer porte sa triade ; `writer_01` régénéré par sa route (`app_sandbox substitute writer_01 params+models` : « GÉNÉRÉ tient », aucune migration, registre relu). Gardes : `tests_born_app_tools` (injection, créateur — un fichier refusé fait refuser l'appel AVANT tout envoi —, faits relus, nœud du Studio, et sur le vrai Writer : trois outils, naissance par la card, type « CV »), `tests_intake.BornAppIntakeTest`, et la garde générique du Studio `studio.tests_node_settings` (chaque réglage affiché d'un nœud atteint l'élément créé) qui MESURE désormais une app née d'un manifeste — elle écartait tout le bac à sable comme des jumelles, et l'a trouvée fermée au compte de test : un compte qui peut l'ouvrir la crée ; contre-épreuves : chaque brique neutralisée → rouge. ✅ « Envoyer vers… » la propose aussi (2026-11-05, Writer et Translator) : son importeur se DÉRIVE de son outil de création — le fichier, pointé ou copié comme par tout importeur, est désigné au premier port de la card qui prend sa nature (`filemanager.views._born_importer`, `app_registry.file_ports_for`), et `receivable_apps` lit tout le bac à sable ; garde `filemanager.tests.BornAppImporterTests` (le port, un fichier qu'aucun port ne prend, un refus du dépôt, une app sans outil non offerte) | F6/F8 | ✅ dérivation | Writer : 3 outils + nœud |
| 44 | **L'API de l'assistant ne suivait pas les ajouts fonctionnels** (mesuré le 2026-11-02, décision de Fabien : « l'API doit être complétée systématiquement à chaque ajout fonctionnel. Il faut ajouter les gardes et skills permettant de maintenir l'API à jour »). Les gardes de la surface d'outils nommaient les dix apps À LA MAIN (`tests_tool_api_start.EveryTriadIsDeclaredTest`, `tests_tool_api_twins`) : le Translator, né d'un manifeste sans facette `tool_api`, n'avait AUCUN outil (#43 le notait sans qu'aucun test le dise), et les gestes ⏹ et ⚙ que la fabrique (`item_views.make_item_views`) donne à TOUTES les cards n'en avaient pas. ✅ Le jour même : ① garde DÉRIVÉE `tests_tool_api_coverage` — chaque app du catalogue (réelle, jumelle, née d'un manifeste) a sa triade ; chaque geste des fabriques de vues (`make_item_views`, `make_batch_views`, lus dans leur source par AST) a son outil, un geste neuf rougit tant qu'il n'est pas relié ; le budget des gestes sans outil est EXACT et ne peut que descendre ; ② `stop_item` et `update_item_settings`, verbes transverses qui postent la VUE de l'app sous `_refus_app`, par une porte commune `tool_api._card_gesture` qu'empruntent aussi `delete_item` et `duplicate_item` ; ③ le Translator déclare sa triade (`manifests/app_drafts/translator.json`, facette `tool_api` — la fabrique de vues donne tâche et remise à zéro), régénéré par sa route (`app_sandbox substitute translator_01 params` : « GÉNÉRÉ tient », registre relu) : trois outils et un créateur dérivé ; ④ skill `/api-outils` (quel ajout → quel outil), appelé par `/palier`, `/reverif`, `/port-app`, `/cloture`, et la règle portée au point 5 de la philosophie (`AGENTS.md`). Même jour, décisions de Fabien sur le BAC À SABLE : *« une seule règle partout, un dev ne voit que ses propres apps, admin toutes »*, *« un utilisateur simple ne doit même pas voir le bac à sable »* (il demande à devenir développeur), et *« créateur et admin accordent, aux devs seulement, pour le moment : utiliser/tester »* → la règle dans la décision unique (`_app_accessible`, faits d'`accounts/app_access.py`), lue telle quelle par les outils, l'intake et la palette du Studio ; la dérogation « créateur » du 2026-09-03 retirée (`REMOVAL_LEDGER R202`) ; l'ouverture à un développeur par la 1ʳᵉ ligne d'`AccessGrant` (S3) — demander (catalogue, `request_app_access`), accorder / répondre (page des demandes d'accès, `grant_app_access`, `answer_app_access`), retirer depuis « Partages » (`revoke_app_access`), lister (`list_app_access`) — ; un accès accordé ne donne que l'USAGE, développer l'app reste au créateur et aux administrateurs (`dev_tools.dev_sandbox`) (`PROFILES_PERMISSIONS §8.2`). Le soir même, les huit gestes de LOT ont leurs outils (« dans la foulée », Fabien) : `launch_batch`, `update_batch_settings` (régler, `promote_from`, `realign`), `duplicate_batch`, `delete_batch` (confirmé), `get_batch_state`, `get_batch_result` — la vue même du bouton, retenue par la fabrique avec la déclaration de l'élément (`element_declaration(...)['batch_views']`), un lot audio de l'enhancer compris ; budget des gestes sans outil 8 → 0. Et une app du bac à sable porte TOUS ses développeurs (*« si plusieurs utilisateurs participent à la génération d'une application, l'ensemble des utilisateurs doit apparaître »*) : `sandbox.record_contributor`, appelé quand un développeur régénère l'app, revient en arrière, en écrit la glu par l'assistant ou l'applique ; la règle d'accès et l'« À propos » (#46) les lisent ; les douze apps créées en ligne de commande sont attribuées à Fabien (sa décision). | F6/F7 | ✅ garde | budget : 0 |
| 45 | **Un critère qui cherche un MOT laisse passer la vue écrite autour de la brique** (mesuré le 2026-11-02 — Fabien : « Je ne comprends pas comment c'est possible qu'on ait des divergences de comportement sur un code qui a déjà été porté et qui est censé être commun », puis « Ok pour 1 et 2, on poursuit, on va jusqu'au bout » et « on s'assure que tout est parfaitement aligné »). « Porté » voulait dire « appelle la brique » : la brique faisait le geste, la VUE de chaque app décidait du reste. Des 34 critères de la grille qui ne cherchent qu'un mot, 21 désignent un gabarit, un mixin ou une déclaration commune inclus tels quels (le geste entier est commun) ; 13 nomment une brique appelée depuis une vue que l'app écrit. Mesurés app par app : la card rendue seule (onze vues `card_html`, `card_label` passé par le seul composer — la card rafraîchie du synthesizer perdait son nom de sortie), le gabarit de lot (sept écrits à la main, trois noms de fichier), le rangement des orphelins (deux boucles locales nommées comme la brique, avatarizer et converter), la file (construite à la main par le converter ; et la brique listait par `visible_to` les lots publics de tout le parc pour un compte de VISITEUR, là où `listable_by` est la règle), la garde de page contre un fichier lâché hors zone (la seule anonymizer) — portés sur `make_card_view`, `batch_template_response`, `auto_wrap_orphans` et `build_batches_list` à FK directe, `wama-app-base.js` (R207), le domaine d'une card lu par UNE règle (`app_modes.element_domain_or_first`, que l'imager écrivait aussi) — et le générateur émet les deux mêmes briques pour les jumelles (`views_gen` : `make_card_view`, `batch_template_response`) ; le résumé « à la demande » du transcriber, doublon du process `summarize`, retiré (R206). Les quatre critères mesurent l'APPEL (`_route_by_factory`) ; et deux critères qui cherchaient dans la vue ce que la fabrique fait désormais — `card_in_batch` (`is_batch_child`) et `scoped_reads` (`visible_or_404`) — la reconnaissent (`9023b8b11`, `37b54c8c2` : rouges jusque-là pour dix et six apps, relevé par l'instance du domaine document). Le 2026-11-03, `hf_cache_isolation` (partiel chez l'enhancer et le reader) suit à son tour la route d'installation : des poids installés par la route et lus par chemin (`declared_files_present`, `component_paths`, `installed_snapshot` — R208, R211) sont le routage le plus explicite ; la surface F4 d'une app se lit sans ses tests (`find_py` → `code_paths` : l'imager et le synthesizer y étaient verts par la docstring d'un test, trois jumelles perdent un vert qu'elles ne tenaient que par là) ; et le critère se rattache au mécanisme qu'il mesure, `hf_weights`, pas la bascule de dernier recours `hf_cache`. Examinés sans écart de comportement : réconciliation des orphelins en cours, traduction des prompts (la condition de l'anonymizer est sa logique de mode), filtrage par utilisateur (toute lecture par identifiant passe par `scoping`). ~~⏳ Deux questions à Fabien : le décorateur `app_access` (défense en profondeur, appliqué inégalement — 1 à 7 vues par app ; le middleware protège tout) ; les deux gardes de lancement de l'imager, plus strictes que celles du squelette~~ → ✅ **tranchées le 2026-11-05** (Fabien : « ce sont des correctifs à appliquer ») : le décorateur RETIRÉ, le middleware jugeant les 916 routes montées (`permissions.unguarded_routes`, critère `access_guard_routes`) ; les gardes de l'imager RETIRÉES, elles refusaient le nœud du Studio (`imager.tests_task`) — `REMOVAL_LEDGER R215` | F5/F7 | ✅ garde (`tests_queue_page_bricks`, `tests_access_points`) | ✅ R215 |
| 46 | **L'« À propos » et l'« Aide » des apps étaient écrits à la main — et périmés** (mesuré le 2026-11-02, demande de Fabien : « les "À propos" et "Aide" de toutes les applications sont à revérifier […] le corps "À propos" ne porte pas la mise à jour des modèles ; il pourrait se mettre à jour en fonction des déclarations des modèles utilisés »). Les dix apps et les deux du Lab réécrivaient ces onglets dans leur gabarit (≈ 2 300 lignes, R209) et y recopiaient leurs moteurs — l'imager présentait des modèles retirés —, la description longue du catalogue aussi. ✅ Le jour même : ① les déclarations `common/app_about.py::ABOUT` — résumé, fonctionnalités, aide PROPRE, pages propres —, relues contre le CODE à partir des onglets qu'elles remplacent (chaque point cite sa ligne, ce qui n'était plus vrai retiré), sans aucun nom de modèle ; ② le DÉRIVÉ : moteurs actuels (la lecture de « Modèles et publications », `model_publications.app_models`, en noms courts), entrées, sorties, capacités du catalogue, ORIGINE — WAMA, WAMA Lab, ou le bac à sable et tous ses développeurs (#44) ; ③ rendus par le gabarit commun, chargés à l'ouverture de l'onglet (`common.views.app_about` / `app_help`) — un gabarit est relu à chaud, une balise neuve ne l'est pas ; une jumelle lit la déclaration de sa source, une app du Lab se nomme par le bloc `about_app` ; ④ `description_long` dérivée du résumé déclaré, les descriptions courtes sans moteur. Gardes : `tests_app_about` (aucun gabarit d'app ne réécrit ces onglets ; aucune déclaration ni description du catalogue ne cite un modèle des manifestes ; fragments ; développeurs). ⏳ Reste, nommé : les jumelles (non versionnées) gardent leurs copies écrites à la main jusqu'à leur régénération (`substitute templates`) ; des libellés de réglages nomment encore des moteurs (post-traitement du converter, aides de schéma du transcriber) — ils vivent dans les schémas, hors de ces onglets | UI/F3 | ✅ déclaré + dérivé | 12 apps |
| 47 | **Une jumelle recréée garde COPIÉS les fichiers que la partition du Reader a ajoutés** (mesuré le 2026-11-10, `reader_01` recréée à la demande de Fabien : `tasks+function_specs` et `models` revenus au témoin, ils étaient générés le 06/11). Trois manques du générateur nommés par le juge : ① le manifeste EXTRAIT d'une app existante n'a pas de facette `surfaces` (seule une app de zéro la rédige), donc `surfaces.py` reste copié ; ② ce fichier copié importe une fonction PROPRE de `function_specs` (`holds_score`) que le gabarit n'émet pas — aucun trou de glu pour elle ; ③ `models` généré perd `.filename` (connu le 20/10) et la constante `SCORE_TITLE_MAX`. ✅ **Corrigés le soir même** (demande de Fabien : « corrige les trois manques, puis régénère reader_01 ») : ① la facette `surfaces` est EXTRAITE (`builtin/app._surfaces`), ses crochets `available`/`validate` par chemin pointé — trou de glu pour ceux de l'app, import pour ceux du commun, et `Surface.can_open` ferme la page sur un crochet illisible au lieu de casser la card ; ② un crochet déclaré dans `function_specs` ou `tasks` y reçoit son trou (`tasks_gen.declared_glue` lit les surfaces) ; ③ le chemin introspecté de `models_gen` émet `__str__`/`filename` comme le squelette (`_spine_name_lines`, sauf un CHAMP `filename`) et les constantes littérales du module (`_own_constants`). `reader_01` recréée : **9/9 cibles générées**, plus aucun fichier copié ; `converge` 43/83 rouges, tous sur la glu privée de l'original (32) ou les routes générées (11) — la marche B. ⏳ Refusés en le disant : crochets de PAGE (`value`, `saved`, `edit_state`) et fonctions anonymes (transcriber, anonymizer, face_analyzer) ; partition IMPORTÉE éditée (composer, `reference_score` n'est la sortie d'aucun process) ; les `applies`/`available` d'un process, que `function_specs_gen` ne rend pas et que l'export du pipeline n'écrit pas (crochets en code) — `reader_01` jouerait lecture et partition ensemble ; la même lecture par chemin (`_dotted_path`) les ferait passer | F2/F5 | ✅ (⏳ restes nommés) | reader (et toute app à surfaces) |

---

## 12. Renvois & archive

- **Remplace** (archivés `docs/construction/archive/`, consultables) : `UI_MECHANISMS_CONSOLIDATION.md` (mécanismes UI),
  `COMMON_REFACTORING.md` (briques communes), `GENERALIZATION_PLAN.md` (9 axes A→I), `BACKEND_CARTOGRAPHY.md`
  (contrat `BaseModelBackend`), `AUDIT_ROUTE_COMMUNE_2026-07-06.md` (audit prédécesseur route manifeste→app).
- **À réintégrer ici** (non re-tracé en profondeur par la cartographie du 2026-07-22) : le contrat
  `BaseModelBackend` (F4) et le détail des 9 axes de `GENERALIZATION_PLAN` (répartis dans F1–F8). Marqués
  `⚠ À RÉINTÉGRER` là où c'est le cas.
- **Chaînage manifeste** : chaque facette ci-dessus renvoie à `WAMA_MANIFEST_SPEC §Fx` (déclaration) et la
  carte `WAMA_MANIFEST_ARCHITECTURE §3` (facette→mécanisme). Toute évolution d'un mécanisme doit mettre à jour
  la facette correspondante ici ET son pendant manifeste.

---

## 13. PROPOSITION (non validée) — N archétypes déclarés, pas une UI générique

> Issue de la confrontation Twenty (`ROADMAP.md` §16.8), **posée pour discussion**, pas actée.

**Constat** : la génération actuelle ne sait produire que des apps partageant **le même gabarit d'UI**
(`GENERIC_APPS` + `build_generic_runner()`, 10/10). D'où la tentation de viser une « génération d'UI
quelconque ».

**Objection** : Twenty ne génère pas d'UI arbitraire non plus — il génère **dans une coquille**, à des
points d'extension déclarés, avec un contrat de composants. Et l'UI arbitraire est **contraire au
principe 2 de WAMA** (« l'utilisateur doit retrouver les mêmes gestes partout » — l'homogénéité est un
objectif de design). La bonne question n'est donc pas « gabarit ou pas », mais **un archétype contre
plusieurs archétypes déclarés + emplacements** (= principe 4, « spécificités déclarées »).

**Point encourageant : les archétypes existent DÉJÀ dans le code, non déclarés.**

| Archétype | Incarnation actuelle | État |
|---|---|---|
| File d'attente média | `GENERIC_APPS` + `build_generic_runner()` | déclaré, 10/10 |
| Canvas / overlays / mini-carte | `wama_lab/cam_analyzer` | **construit à la main** |
| Timeline / segments / heatmap | éditeur de correction Transcriber | **construit à la main** |

⇒ Le chantier n'est **pas** d'inventer une génération d'UI, mais d'**extraire et déclarer les
archétypes déjà présents**, comme cela a été fait pour F1–F8. À arbitrer avant tout engagement : c'est
un chantier de nature très différente de « générer des UI », et il ne doit pas être lancé par défaut.

> 🧭 **Orientation exprimée par Fabien le 2026-10-01** (pas encore l'arbitrage complet) : *« les pages
> d'édition (spécifiques) [doivent être] construites par briques UI réutilisables pour mutualiser
> entre les apps »* — c'est la direction de cette proposition. Le chantier qui la porte est le
> chantier SURFACES, élargissement du brief « preview globale + transport commun » (`§F3b`) : c'est
> en ouverture de cette session que se tranche ce qui reste ouvert ici (quels archétypes, déclarés
> comment).
