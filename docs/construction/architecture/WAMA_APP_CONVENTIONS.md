# WAMA — Conventions & Normes des Applications

> **Version :** 1.0 — 2026-03-19
> **Audience :** Développeurs humains, Claude Code, wama-dev-ai
> **Portée :** Toutes les applications Django de WAMA (`wama/<app>/`)
> **Relation :** Complète `AGENTS.md` — lire les deux avant tout développement

---

## Légende

| Symbole | Signification |
|---------|--------------|
| ✅ | Conforme dans toutes les apps concernées |
| ⚠️ | Partiellement conforme — voir détails |
| 🚧 | À uniformiser — des apps ne respectent pas encore cette convention |
| 📋 | Planifié — pas encore implémenté dans aucune app |
| ❌ | Non conforme identifié — correction prioritaire |

---

## 0. Checklist — Création d'une nouvelle application

Créer dans l'ordre. Ne pas sauter d'étape.

```
[ ] 0.  Choisir un nom court (snake_case) : reader, imager, composer…
[ ] 1.  Créer wama/<app>/ avec la structure fichiers standard (§1)
[ ] 2.  Déclarer dans settings.py : INSTALLED_APPS + MODEL_PATHS (si AI)
[ ] 3.  Ajouter include() dans wama/urls.py
[ ] 4.  Créer le modèle principal (§2) + migration
[ ] 5.  Créer les URL patterns standard (§3)
[ ] 6.  Créer les vues standard (§3)
[ ] 7.  Créer templates/ : base.html + index.html + _item_card.html
        (base.html DOIT override {% block footer_text %} — format `AppName - Description | WAMA`, §4.2)
[ ] 8.  Créer static/<app>/js/<app>.js (JS côté client)
[ ] 9.  Copier dans staticfiles/<app>/ après chaque modif JS/CSS
[ ] 10. ~~Ajouter le lien dans header.html~~ — rien à faire : le menu Applications est GÉNÉRÉ
        (`app_registry.get_app_groups`) dès que l'app est au catalogue (étape 17).
[ ] 11. ~~Ajouter la card dans home.html~~ — rien à faire : l'accueil lit la même liste
        (2026-10-02). Une surface HORS catalogue (Lab, transversale) se déclare depuis son
        `AppConfig.ready()` : `app_registry.register_surface(...)`.
[ ] 12. Enregistrer les modèles AI dans model_registry.py (si AI)
[ ] 13. Ajouter les outils API dans wama/tool_api.py + wama/urls.py (§17)
[ ] 14. Ajouter les icônes à `TOOL_ICONS` de `common/js/wama-assistant-chat.js` (icône par
        défaut 🔧 si absente) — corrigé le 2026-10-31, mesuré : `wama-assistant-chat.js:47`,
        plus aucun `TOOL_ICONS` dans `home.html`
[ ] 15. Vérifier l'app dans `/apps/` (conformité live via `app_registry.py::get_conformity_summary()`)
        — les tables figées du §15 ont été supprimées (2026-07-11), plus rien à éditer ici
[ ] 16. Filemanager — plus AUCUN ajout manuel (2026-10-02) : l'arbre, son détecteur de
        changements, l'auto-dépliement (§8.5) et l'autorisation d'accès (`is_path_allowed`)
        sont DÉRIVÉS des déclarations. Une app du catalogue y apparaît avec `Input` / `Output` ;
        si ses dossiers sont autres, les déclarer : clé `media_folders` de son entrée
        `APP_CATALOG` (cf. enhancer, imager — `app_registry.app_media_folders`).
        ~~Drop zone du volet droit~~ SUPPRIMÉE du cahier des charges (décision 2026-07-25) —
        remplacée par la preview à cycle avant/pendant/après (§19).
[ ] 17. Ajouter l'app dans app_registry.py (APP_CATALOG) en ordre ALPHABÉTIQUE (§16)
```

> **Erreur chronique évitée (2026-06)** : « Aperçu non disponible » / « Accès refusé »
> sur les fichiers d'une nouvelle app venait de `is_path_allowed` (liste de préfixes
> codée en dur). C'est désormais dérivé de `APP_CATALOG` (+ apps WAMA Lab) → ajouter
> l'app au catalogue (étape 17) suffit. Idem : tâches Celery auto-découvertes (voir
> plus bas), copie dans l'input via `copy_into_app_input` (§8.3).

> ~~**Pourquoi manuel et pas auto-généré depuis app_registry ?** Les layouts de
> dossiers sont **spécifiques par app** (Avatarizer a une *Galerie*, Imager
> *Prompts/References/Images/Vidéos*, Enhancer *média/audio* séparés, Synthesizer
> *Custom_voices*…) et ne sont pas encodés dans `app_registry`. De plus l'ordre et
> la catégorie *WAMA Lab* doivent être préservés. Une auto-génération écraserait
> ces structures soignées → on garde l'ajout manuel (une entrée déclarative,
> ~6 lignes). C'est un compromis assumé (cf. discussion 2026-06).~~
> **Périmé le 2026-10-02** (relevé le 2026-10-31) : l'arbre est DÉRIVÉ des déclarations
> (étape 16, §8.5) — les dossiers propres à une app se déclarent par la clé `media_folders`
> de son entrée `APP_CATALOG` (`app_registry.app_media_folders`, `app_registry.py:1228`),
> lue par `filemanager/views.py:36` (`_app_folders_config`).

### Tâches Celery — découverte AUTOMATIQUE (rien à faire)

Depuis 2026-06-02, `wama/celery.py` utilise `app.autodiscover_tasks()` +
`app.autodiscover_tasks(related_name='workers')`. **Toute** app de `INSTALLED_APPS`
dont les tâches vivent dans `tasks.py` **ou** `workers.py` est enregistrée
automatiquement. **Ne plus** maintenir de liste explicite dans `celery.py`.

> Règle : place tes `@shared_task` dans `wama/<app>/tasks.py` (ou `workers.py`).
> Aucune édition de `celery.py` requise. Après ajout : **redémarrer le worker**
> (la découverte se fait au démarrage).
>
> Symptôme si oublié dans une autre archi : `Received unregistered task of type …`
> dans `celery-default.log` → vérifier le nom du module (doit être `tasks` ou
> `workers`) et **redémarrer le worker**.

### La tâche d'item — trois obligations (2026-10-02 ; règles : `WAMA_APP_GENERATION_ROUTE §10.6`)

La tâche d'un élément passe par le squelette commun (`common/utils/task_skeleton.run_item_task`) ;
l'app n'écrit que sa glu. Trois points que le squelette ne peut pas deviner à sa place :

1. **Dire son besoin de carte graphique** : `vram_needed=` (le besoin du modèle de CE lancement,
   lu par `common/utils/auto_model.vram_needed_gb` — jamais un chiffre recopié). Sans lui, une
   tâche part sur une carte pleine et échoue faute de mémoire au lieu d'attendre sa place.
2. **Rendre son moteur** : un backend ouvert par la tâche est déchargé à la fin (`unload()` du
   contrat commun), succès comme échec — sauf s'il est tenu résident par un mécanisme qui le
   déclare au gouverneur. Vécu le 2026-10-02 sur le composer : parti sans rien déclarer, il a
   échoué, laissé son modèle dans le worker, et fait échouer la tâche SUIVANTE d'une autre app.
3. **Plusieurs process ?** Une card qui enchaîne des traitements distincts (écrire une partition
   puis la jouer) les DÉCLARE dans `wama/<app>/function_specs.py` (`register_app_pipeline`,
   chaque process un `FunctionSpec binding: app`) et passe `pipeline=` / `processes={clé: glu}`
   au squelette — jamais une chaîne de tâches posée à côté. Modèle : le composer. Une app à un
   seul traitement ne déclare rien : c'est le cas normal.

---

## 1. Structure des Fichiers

Chaque application suit cette arborescence **obligatoire** :

```
wama/<app>/
├── __init__.py
├── apps.py                          # AppConfig : name = 'wama.<app>'
├── models.py                        # Modèle principal (voir §2)
├── admin.py                         # ModelAdmin basique
├── urls.py                          # app_name = 'wama.<app>' (voir §3)
├── views.py                         # Vues standard (voir §3)
├── tasks.py                         # Tâches Celery (si traitement async)
│
├── backends/                        # Implémentations AI (si applicable)
│   ├── __init__.py
│   └── <nom>_backend.py
│
├── utils/                           # Utilitaires spécifiques à l'app
│   ├── __init__.py
│   └── model_config.py              # Chemins + catalogue modèles AI (si applicable)
│
├── templates/<app>/
│   ├── base.html                    # Étend common/app_modern_base.html
│   ├── index.html                   # Vue principale (surcharge base.html)
│   └── _item_card.html              # Partial server-side pour la card
│
├── static/<app>/
│   └── js/<app>.js                  # JS principal de l'app
│
└── migrations/
    └── 0001_initial.py
```

**Important :** Après toute modification JS/CSS, copier dans `staticfiles/<app>/`.

### 1.1 Où vivent les TESTS (règle posée le 2026-09-29, décision de Fabien)

- **Nom de fichier** : `tests_<sujet>.py` (ou `tests.py` pour une app qui n'en a qu'un). C'est le
  PRÉFIXE qui fait un test pour l'outillage — scanner des mécanismes (`HARNESS_PREFIXES`), grille de
  conformité, découverte nocturne (`nightly_scenarios`, `nightly_suite`) : **il ne change pas**.
- **Emplacement** : à la racine de l'app tant qu'elle en compte peu ; **au-delà d'une dizaine**, dans
  un paquet `tests/` (avec `__init__.py`) — les tests ne doivent pas noyer le code qu'ils gardent.
  On y garde les MÊMES noms de fichiers (`tests/tests_calendar.py`) : les ~490 mentions de noms nus
  dans les docs et les skills restent justes, seuls les chemins et les modules pointés changent.
- **`wama/common` : FAIT le 2026-09-29** (décision de Fabien, le jour même) — ses **144** fichiers de
  test sont dans `wama/common/tests/` ; modules `wama.common.tests.tests_<sujet>`. Un seul commit, par
  un index temporaire (le travail non commité d'une autre instance sur 3 de ces fichiers a suivi,
  intact, à son nouvel emplacement). Réécrits au passage : 39 imports relatifs (`from .` →
  `from ..`), 4 chemins calculés depuis `__file__` (un cran de plus), et les références par module
  ou par chemin dans 37 fichiers — code, gabarits, docs ; les archives gardent l'ancien chemin, par
  nature. ⚠ Pour un prochain déplacement du même genre : un `Path(__file__).parents[N]` ne casse pas
  à l'import, il casse à la LECTURE du fichier visé — seul un passage de la suite le révèle ; et un
  import de module voisin s'écrit aussi `from wama.<app> import tests_x`, forme qu'un motif sur
  `wama.<app>.tests_x` ne voit pas.
- **Tenu par un contrôle** : `wama/common/tests/tests_test_layout.py` — une app qui a un paquet
  `tests/` n'a plus de test à sa racine **ni dans ses sous-dossiers** (2026-10-21, décision de
  Fabien : le `tests.py` du sous-dossier `privacy/` de `wama/common` passait, le contrôle ne
  lisant que la racine — rangé depuis dans `wama/common/tests/`), et aucune
  app ne dépasse 10 fichiers de test à sa racine.
  **Rangés depuis** : `wama/model_manager` (19 fichiers) et `wama/media_library` (14), le soir du
  2026-09-29 (décision de Fabien, même geste), puis `wama_lab/cam_analyzer` (20) le même soir.
  Plus aucune app en attente : la liste `PENDING` du contrôle est vide.
  Puis `wama/transcriber` (11) le 2026-10-21 : le 11ᵉ fichier (`tests_editor_axis`, 20/10) avait
  fait rougir le contrôle, relevé à une revérification ; ni import relatif ni `__file__` à
  réécrire, une seule référence de doc par chemin (`check_docs`).

---

## 2. Modèle de Données Standard

Chaque application possède un **modèle principal** (`XxxItem` ou équivalent métier)
et optionnellement un **modèle batch** (`XxxBatch`).

### 2.1 Champs obligatoires du modèle item

```python
class MyItem(models.Model):

    # ── Identité ───────────────────────────────────────────────────────────────
    user        = models.ForeignKey(User, on_delete=models.CASCADE)
    # input_file OU input_url OU input_text selon le type d'app
    input_file  = models.FileField(upload_to=upload_to_user_input('<app>'))
    original_filename = models.CharField(max_length=255, blank=True, default='')

    # ── Paramètres (définis par l'app) ─────────────────────────────────────────
    # … model, language, backend, mode, format, etc.

    # ── État de traitement ─────────────────────────────────────────────────────
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'En attente'
        RUNNING = 'RUNNING', 'En cours'
        DONE    = 'DONE',    'Terminé'
        ERROR   = 'ERROR',   'Erreur'

    status      = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    task_id     = models.CharField(max_length=255, blank=True, default='')
    progress    = models.IntegerField(default=0)         # 0-100
    error_message = models.TextField(blank=True, default='')

    # ── Résultat ───────────────────────────────────────────────────────────────
    # output_file OU result_text selon le type d'app
    # used_model / used_backend : modèle effectivement utilisé (si sélection auto)

    # ── Méta ───────────────────────────────────────────────────────────────────
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
```

### 2.2 Modèle batch (recommandé pour toutes les apps — §9)

```python
class MyBatch(models.Model):
    user        = models.ForeignKey(User, on_delete=models.CASCADE)
    batch_file  = models.FileField(upload_to=upload_to_user_input('<app>'), blank=True)
    total       = models.IntegerField(default=1)
    created_at  = models.DateTimeField(auto_now_add=True)

class MyItem(models.Model):
    batch       = models.ForeignKey(MyBatch, null=True, blank=True, on_delete=models.SET_NULL)
    # … reste des champs standard
```

---

## 2bis. Métadonnée d'app — capacités & types d'entrée/sortie (CONTRAT)

> **Source unique** consommée par : l'UI (filtrage voix/langues), l'AI-Assistant (mode C),
> la méta-app « Pipeline » (compat I/O), l'orchestrateur de modèles, le scaffold d'app.
> Voir ROADMAP §14/§15/§16. **Migrer une app = solidifier cette métadonnée, pas que le HTML.**

### 2bis.1 Capacités MODÈLES — `AIModel.capabilities` (JSON)
Renseignées à la découverte (`model_registry`) depuis le `model_config` de l'app, persistées
dans `AIModel.capabilities`, exposées par `api/models/db/`. Schéma souple **par type** :
| Type | Clés conventionnelles |
|------|------------------------|
| speech / TTS | `supports_cloning: bool`, `languages: ["fr","en",…]` |
| vision / YOLO | `classes: ["face","plate",…]`, `task: "detect|segment|pose"` |
| vlm / llm | `languages: [...]`, `context_length: int` |
> Fait (2026-06-17) : capacités TTS peuplées (xtts/higgs = cloning ; kokoro/bark = non).

### 2bis.2 Types d'ENTRÉE/SORTIE des apps — contrat de chaînage
Vocabulaire **canonique** des flux entre apps (pour la compat I/O de la méta-app + le
chaînage de l'AI-Assistant). Deux axes :
- **Rôle** (sémantique de l'entrée) : `travail` (fichiers/prompts à traiter — batch 1/N),
  `contexte` (RAG), `référence` (voix/photo/style…).
- **Nature/MIME** (type de média) : `audio`, `image`, `video`, `text`, `prompt`, `pdf`,
  `document`, + sous-types de référence : `reference:voice`, `reference:portrait`, `reference:style`.

Chaque app déclare (à terme dans `common/app_registry`) :
```python
io = {
  'inputs':  [{'role': 'travail',   'types': ['text', 'prompt']},
              {'role': 'référence', 'types': ['reference:voice']}],   # ex. synthesizer
  'outputs': [{'types': ['audio'], 'formats': ['wav', 'mp3']}],
}
```
**Règle de compat** : une sortie de l'app A peut alimenter une entrée de l'app B ssi
`set(B.input.types) ∩ set(A.output.types) ≠ ∅` (vérif systématique côté méta-app).

### 2bis.3 Capacités d'APP — drapeaux (pilotent l'UI générique + l'agent)
`has_live_input` (capture en direct, Speak — `app_registry.py:597`), page d'édition = **surface
déclarée** (`<app>/surfaces.py`, `common/surfaces.py:764 register_surface` ; bouton ✏ déduit par
`wama_actions.surface_button`, `wama_actions.py:484`), `instant_preview`,
`batch`, `export_binding` (`'late'` = format choisi à l'export / `'early'` = format figé à la
génération, cf. §6.4) … → composent le template (cf. §4) et informent l'agent de ce que l'app sait faire.
*(Corrigé le 2026-10-31 : cette ligne citait `has_realtime` et `has_edit_page`, qui n'existent
nulle part dans le code — grep sur `wama*/` `.py/.js/.html`, 0 occurrence.)*

**`instant_preview` (DÉFINI le 2026-10-16, réservé depuis le 17/06)** : l'app montre, sous la
consigne de sa card d'entrée, ce qu'elle rendrait — PENDANT la frappe, sans rien mettre en file
(le Translator « à la DeepL »). Exige la route `instant` ; détail : `docs/construction/ui/
CARD_DESIGN.md §11.11 D bis`.

**`arranging` (2026-12-24)** : ce que la page de l'app laisse faire de ses briques d'interface —
`none` (une app finie, montrée à des utilisateurs finaux), `resize`, `move` ou `all` (sans rien
dire). Une page d'édition le dit à sa surface (`Surface.arranging`). Échelle et règle :
`docs/construction/ui/WAMA_VOLETS.md §3-ter`, « Les quatre niveaux de manipulation ».

**`has_result_import` / `has_reference_result` (2026-09-23)** : l'app accepte un résultat produit
ailleurs (il tient lieu de traitement) / un résultat attendu (la sortie lui est comparée). Ils
ouvrent les ports `work_result` / `reference_result`, dont la nature est celle de la SORTIE de
l'app — détail et règle de déclaration : `docs/construction/ui/INPUT_MODEL_MATCHING.md §6.7`.

**`supports_profiles` (spec migrée de `MODAL_ACTIONS_AUDIT.md §4`, 2026-07-25 — À IMPLÉMENTER en
capacité COMMUNE, pas par app)** : « sauver la configuration courante comme profil réutilisable ».
L'app qui la déclare gagne dans le pied de modale (§6.5) un bouton « Enregistrer comme profil » ;
relecture = liste des profils dans la modale/l'inspecteur. ~~stockage = `UserAsset` (médiathèque,
kind profil)~~ — **RETIRÉ le 2026-09-27 (Fabien)** : *« les profils de réglages se gèrent
directement dans l'application »*, pas dans la médiathèque. Le modèle est celui du converter
(`profile_list/save/delete`, `ConversionProfile` : valeurs du schéma `params.py` en JSON), à
PORTER au commun puis faire adopter — ne pas dupliquer son impl. Route : `ROADMAP §22.5`.

### 2bis.4 Prompt targets — déclaration des prompts (pilote la PromptPipeline §16.6)
Chaque app déclare ses champs-prompt dans `common/utils/app_metadata.py::PROMPT_TARGETS` (source
unique, découvrable par l'assistant/méta-app **sans lire le code**). Format par target :
`{field, kind, [model_field, source, default_model_type, when]}`. **KIND** : `generative` (génération,
SDXL/Flux/Qwen) / `concept` (concepts EN, SAM3) / `intent` (LLM assistant) / `text`.
- Dans la tâche, NE PAS coder `kind=` en dur : appeler `app_metadata.process_prompt_for(app, field,
  valeur, instance, user, console)` → détection langue + routing + traduction selon le KIND
  ([[prompt_pipeline]] / [[lang_routing]]). Fail-safe.
- Toute nouvelle app ayant un prompt → ajouter ses targets ici (pas de fonction de traduction dédiée).

---

## 3. URLs & Vues Standard

### 3.1 URL patterns obligatoires

```python
# wama/<app>/urls.py
app_name = 'wama.<app>'

urlpatterns = [
    # ── Pages ──────────────────────────────────────────────────────────────────
    path('',                        views.IndexView.as_view(), name='index'),

    # ── Import ─────────────────────────────────────────────────────────────────
    path('upload/',                 views.upload,              name='upload'),
    # + 'import-from-filemanager/' si intégration filemanager (§8)

    # ── Actions sur un item ────────────────────────────────────────────────────
    path('start/<int:pk>/',         views.start,               name='start'),
    path('progress/<int:pk>/',      views.progress,            name='progress'),
    path('download/<int:pk>/',      views.download,            name='download'),
    path('delete/<int:pk>/',        views.delete,              name='delete'),
    path('duplicate/<int:pk>/',     views.duplicate,           name='duplicate'),
    path('settings/<int:pk>/',      views.update_settings,     name='update_settings'),

    # ── Actions globales ───────────────────────────────────────────────────────
    path('start-all/',              views.start_all,           name='start_all'),
    path('clear-all/',              views.clear_all,           name='clear_all'),
    path('download-all/',           views.download_all,        name='download_all'),
    path('global-progress/',        views.global_progress,     name='global_progress'),

    # ── Batch ──────────────────────────────────────────────────────────────────
    path('batch/preview/',          views.batch_preview,       name='batch_preview'),
    path('batch/create/',           views.batch_create,        name='batch_create'),
    path('batch/<int:pk>/start/',   views.batch_start,         name='batch_start'),
    path('batch/<int:pk>/download/',views.batch_download,      name='batch_download'),
    path('batch/<int:pk>/delete/',  views.batch_delete,        name='batch_delete'),
    path('batch/<int:pk>/duplicate/',views.batch_duplicate,    name='batch_duplicate'),

    # ── Console ────────────────────────────────────────────────────────────────
    path('console/',                views.console_content,     name='console'),
]
```

> **Réglages d'un élément — état mesuré le 2026-09-24** (question de Fabien : « même geste,
> noms divergents à gérer ? »). La ligne `settings/<int:pk>/` → `update_settings` ci-dessus
> était suivie par le seul composer ; le même geste s'appelait `update`, `update_options`,
> `update_settings` ou `save_settings`, sur cinq chemins. Alignés ce jour : describer,
> avatarizer, synthesizer, converter, enhancer, reader ; l'imager gardait `settings/<int:pk>/save/`
> (sa LECTURE occupait `settings/<id>/`) — **aligné le 2026-09-29** : lecture et écriture sur la
> même route (`imager/urls.py:51`, `generation_settings` nommée `update_settings` ;
> `tests_endpoints.py:350-351`, `PATH_EXCEPTIONS = {}`). Le transcriber s'est aligné le
> 2026-09-25 (`7a9a4dbb`, remesuré le 26/09) ; **l'anonymizer, dernier, le 2026-10-31** :
> `save_media_settings/` (`media_id` posté) remplacé par `settings/<int:pk>/`
> (`anonymizer/urls.py`, `REMOVAL_LEDGER R192`) — l'ex-`update_settings` GLOBAL, qui occupait le
> nom, était devenu `user_settings/` le 2026-09-27. `NAME_PENDING = {}` : **10/10**. Son corps est
> celui du reader (`read_settings_payload` + LA fonction de réglage que la fabrique de lot reçoit,
> `apply_settings`), « Enregistrer & relancer » enchaîne le ▶ côté page. Tenu par le critère `settings_route` et par
> `tests_endpoints.ItemEditRouteConventionTest`, qui échoue aussi quand une exemption devient
> inutile. Les CORPS diffèrent encore (lecture JSON/FormData, refus RUNNING, relance, forme de
> réponse) : les ramener au corps généré (`read_settings_payload` + `apply_item_settings`) est un
> portage app par app, pas un renommage.

### 3.2 ▶ d'un élément, « tout lancer », « tout effacer » — fabrique commune (anti-race comprise)

> ⚠ **Ne plus écrire ces trois vues à la main** (2026-10-29, `ROUTE §11 #39`). Elles l'étaient
> dans les dix apps — trente copies du verrou `begin_processing` + tâche + `task_id` —, et l'outil
> `start_<app>` de l'assistant en portait une quatrième qui avait divergé du bouton. Elles viennent
> de `wama/common/utils/item_views.make_item_views` ; l'app ne DÉCLARE que sa tâche, sa remise à
> zéro et ce que lance « tout lancer » — déclaration que l'outil de l'assistant lit aussi. Tenu
> par le critère `item_views_common` et par `tests_item_views` (garde générique du catalogue).

```python
# wama/<app>/views.py
from wama.common.utils.item_views import make_item_views

_iv = make_item_views(work_model=MyItem, app_id='<app>', task_for=lambda item: _task_for(item),
                      reset_on_start=_reset_for_relaunch,        # appliquée SOUS le verrou
                      pending={}, pending_exclude={'status': 'SUCCESS'},   # clic principal
                      batch_model=MyBatch)
start = _iv['start']
start_all = _iv['start_all']
clear_all = _iv['clear_all']
```

**Un lancement efface le message d'erreur du passage précédent** (2026-12-16, `c8270a999`) :
`begin_processing` vide `error_message` sous le verrou, pour tout modèle qui porte ce champ
(`process_control.py:246-247`, garde `tests_relaunch_during_processing`) — une card relancée
n'affiche plus l'échec d'avant pendant qu'elle tourne. ⏳ Les remises à zéro écrites à la main
le doublent désormais : ~12 `error_message: ''` dans les `views.py` des apps (anonymizer,
converter, describer, reader, synthesizer, imager, enhancer, avatarizer, composer), deux dans le
générateur (`common/manifests/codegen/views_gen.py`) et l'exemple de la docstring
(`process_control.py:182`) — à retirer en une passe, générateur compris (jumelles régénérées).

Aucune vue ne juge l'accès à l'app : `AppAccessMiddleware` le fait pour toutes ses routes (critère
`access_guard_routes`, garde `tests_access_points`). Le décorateur `app_access`, qui redisait la
même décision sur une à sept vues selon l'app, est retiré le 2026-11-05 (`R215`).

La barre de file commune rend chaque action en bouton + menu ▾ (décision de Fabien, 2026-10-29) :
le clic principal suit la règle déclarée, le ▾ offre les PÉRIMÈTRES de la fabrique —
« tout lancer » : En attente · Échecs · Non réussis · Tout relancer ; « tout effacer » : Terminés ·
Échecs · En attente (`?scope=`, `START_SCOPES` / `CLEAR_SCOPES`). Chaque entrée est grisée quand
son périmètre est vide, avec son nombre, d'après les compteurs de la barre de progression. Ni l'un
ni l'autre ne touche un élément EN VOL (en cours, ou en attente de ses ressources).
Libellés « **Lancer la file** » / « **Effacer la file** » depuis le 2026-10-30 (Fabien : ce sont des
CHOIX, jamais systématiquement « tout ») ; l'infobulle dit ce que fait le clic principal, la
confirmation d'effacement dit « sauf les éléments en cours ». Le geste nocturne
`<app>.queue_scopes` ouvre les deux menus et exige chaque entrée grisée exactement quand elle est
vide, confrontée aux compteurs du serveur (le grisé est du JS : aucun test Python ne le voit).

**Les autres gestes d'une card — ⏹ ⬇ 🗑 ⧉ ⚙ — viennent de la même fabrique** (2026-11-01,
`ROUTE §11 #42` ④) : `_iv['stop']`, `_iv['delete']`, `_iv['duplicate']`, `_iv['download']`,
`_iv['update_settings']`. Rien à passer de plus : ils lisent ce que l'app déclare déjà à
`make_batch_views` pour le même modèle (`batch_views.element_declaration` — remise à zéro et sorties
de la copie, rattachement au lot, nettoyage, schéma et écrivain de réglages, nom du résultat). La
copie se range par `batch_common.place_copy` : sœur de l'original dans un vrai lot de celui qui
duplique, sinon son propre lot d'un (qui garde la nature du lot d'origine, `batch_extra`). ⏹ arrête
ce qui attend, tourne ou attend ses ressources, en échec « Interrompu par l'utilisateur »
(relançable), et oublie la progression du run. Les dix apps depuis le 2026-11-02 (`R200`, `R201`).
Tenu par le critère `element_views_common` et `tests_element_gestures` (`NOT_YET_PORTED`, vide).

Une app ne déclare que ce qu'elle a de PROPRE, et jamais une vue de plus :

| crochet (`make_item_views`) | quand | exemple |
|---|---|---|
| `on_stop` | ce que l'app oublie d'un élément arrêté, hors de sa progression | anonymizer : ses verrous ; transcriber : son message d'état |
| `item_settings` | la ⚙ d'une card pose PLUS que celle du lot | transcriber : titre, date, intervenants |
| ~~`item_empty_is_value`~~ | ~~`''` est une valeur sur la card, pas au lot~~ — **retiré le 2026-11-25** (`R248`) : le vide qui est une valeur se lit du TYPE du réglage (`param_schema.emptied_values` : un texte vidé est vidé, un nombre sans défaut n'est plus réglé), et un choix qui ne change rien a sa vraie valeur (`none` / `original` / `auto`, `param_schema.neutral_choices` — le format « Automatique » du converter vaut `auto`). Mot-clé retiré de la signature le 2026-11-29, les dernières jumelles recréées (plus aucun appelant, témoins compris) | — |
| `settings_file` | un fichier arrive avec les réglages | synthesizer : la voix de référence (refusée : rien n'est écrit) |
| ~~à `make_batch_views` : `list_settings`~~ | ~~un réglage est une LISTE~~ — **retiré le 2026-12-03** (`R277`) : une liste se dit par le TYPE du réglage (`multiselect`), lu par la card, le lot, le volet et la naissance | — |

Une adresse propre à l'app (le `cancel` du converter, qui retire d'abord une conversion rapide)
DÉLÈGUE au geste (`return _iv['stop'](request, pk)`) — le critère la reconnaît comme telle.
« Enregistrer et relancer » d'une modale ⚙ enchaîne le ▶ côté page (`onSaved`), jamais dans la vue.

```python
stop = _iv['stop']
delete, duplicate = _iv['delete'], _iv['duplicate']
download, update_settings = _iv['download'], _iv['update_settings']
```

### 3.3 Vues de PROGRESSION — fabrique commune (`progress` + `global_progress`)

> ⚠ **Ne plus écrire ces deux vues à la main** (2026-10-03, `ROUTE §11 #37`). Elles l'étaient
> dans les dix apps — trois formules de barre de file, quatre vocabulaires de clés. Elles viennent
> de `wama/common/utils/progress_views.make_progress_views` ; l'app ne DÉCLARE que ce qui lui est
> propre. Tenu par le critère `progress_views_common` et par `tests_item_lifecycle_contract`.

```python
# wama/<app>/views.py
from wama.common.utils.progress_views import make_progress_views

def _eta_triplet(item):
    """Le triplet que la TÂCHE apprend — lu, jamais recalculé ici."""
    from .tasks import <app>_eta_key_size
    return (*<app>_eta_key_size(item), True)      # 4ᵉ valeur : modèle réputé chargé ?

def _progress_extra(item):
    return {'partial_text': …, 'result_url': …}  # les clés PROPRES que lit le JS de l'app

_pv = make_progress_views(work_model=MyItem, app_id='<app>',
                          eta_for=_eta_triplet, extra=_progress_extra)
progress, global_progress = _pv['progress'], _pv['global_progress']
```

- **Suivi d'une card** : `id`, `status`, `progress` (vivante : le cache `<app>_progress_<id>` que
  publie le squelette de tâche, sinon la base), `error` ET `error_message` (vides hors échec),
  `estimated_seconds` tant que la card est en attente ou en cours, `processes`/`shown_state` si
  l'app déclare un pipeline (crochet `pipeline_model`), puis les clés de `extra`.
- **Barre de file** : `total, pending, running, success, failure, done, failed,
  overall_progress` — réussi = 100, en cours = sa progression vivante, **échec et attente = 0 :
  un échec est échoué, pas terminé** (le contrat de `wama-global-progress.js`, §7).
- **Le triplet d'ETA est déclaré UNE fois**, dans le module de tâches :
  `<app>_eta_key_size(item, model=None)` → `(clé, taille, unité)`. La glu le rend à `record_run`
  avec le modèle TIRÉ ; la vue de progression le lit sans (« auto » y est sa propre famille).
  Écrit deux fois, il diverge (l'avatarizer estimait un avatar 3D sous une clé jamais apprise).
  Tenu par `tests_progress_views.OneEtaPlacePerAppTest`.
- **Une app à PIPELINE ne passe pas `eta_for`** (2026-10-05) : chaque process DÉCLARE son ETA
  (`ProcessSpec(..., eta='<app>.tasks:<process>_eta')`, la fonction que sa glu rend aussi à
  `record_run` ; forme `(clé, taille, unité[, modèle chargé[, a priori]])`) et la card est estimée
  à la SOMME de ce que joue son lancement (`process_runs.launch_eta`, `ROUTE §10.6` 4.5). Une clé
  de process (`<app>:<process>`) déclare l'a priori `0.0` : apprise seulement. Tenu par
  `tests_process_eta.EveryAppProcessNamesItsEtaTest`.
- Autres crochets : `eta_fallback` (a-priori d'une app à un seul process), `progress_of` (progression vivante
  ailleurs qu'au cache commun : reader, anonymizer), `queryset` (file restreinte : converter),
  `domains` (une barre par domaine : imager), `get_user` (défaut : connecté, sinon anonyme).

Une vue qui CRÉE ou MODIFIE une card peut rendre la card à jour (`_item_to_dict`, reader) : mêmes
clés que le suivi, construites des mêmes crochets — jamais une seconde liste.

---

## 4. Template — Layout & Onglets

### 4.1 Hiérarchie obligatoire

```
common/app_modern_base.html   ← base de toutes les apps
    └── <app>/base.html       ← définit footer, styles et scripts propres (le titre, l'icône et le sous-titre se lisent à la déclaration)
        └── <app>/index.html  ← queue content, settings panel, JS config
```

### 4.2 Blocs disponibles dans `app_modern_base.html`

| Bloc | Usage |
|------|-------|
| `extra_css` | CSS spécifiques à l'app |
| `app_styles` | Styles inline |
| `app_icon` / `app_title` | Icône et titre de la page — **par défaut ceux que l'app DÉCLARE** (`APP_CATALOG` : `icon`, `color`, `label`, lus par `current_app_spec`, 2026-11-14) : ne pas les surcharger. Dix pages les réécrivaient, plus longs que le libellé (« Media Anonymizer », « AI Image & Video Generation ») ; le générateur ne les écrit plus. Une app HORS du catalogue (monde Lab) garde les siens. Les domaines d'une app qui en a plusieurs s'affichent sous le titre, par le socle (`_page_domain.html`) |
| `app_description` | Sous-titre — **par défaut la description DÉCLARÉE de l'app** (`APP_CATALOG[...]['description']`, lue par `current_app_spec`, 2026-11-06) : ne pas le surcharger. Le composer citait à la main « MusicGen et AudioGen » quand YuE2, MiniMax et ACE-Step étaient au catalogue ; ✅ les neuf autres surcharges sont retirées le 2026-11-14 (le sous-titre de ces pages est désormais leur description déclarée) |
| `footer_text` | **Obligatoire** — pied de page. Format : `AppName - Description | WAMA` (ex. `Converter - Media Format Conversion | WAMA`). Sans override, l'app affiche le défaut générique « WAMA - Web App for Multimodal Automation ». |
| `queue_content` | Contenu de l'onglet File d'attente |
| `console_content_id` | ID du div console (défaut : `console-content`) |
| `console_app_name` | Nom de l'app pour les logs (défaut : `system`) |
| `about_app` / `help_app` | L'app que décrivent les onglets À propos et Aide — à surcharger par une app HORS du catalogue (monde Lab) seulement ; jamais `about_content` / `help_content` (§4.3) |
| `app_right_panel_settings` | Panneau droit — section paramètres |
| `app_right_panel_actions` | Panneau droit — boutons d'action globaux |
| `app_scripts` | JS inline (config window.*) |
| `javascript` | Scripts JS (inclure les fichiers .js ici) |
| `extra_modals` | Modales Bootstrap supplémentaires |

> **Les scripts COMMUNS d'une page d'app viennent du socle** (2026-10-03, `ROUTE §11 #25`) :
> `{% include 'common/_app_scripts.html' with with_input_match=True … %}`, posé APRÈS la config
> `window.*` et AVANT le JS de l'app. Il charge les formulaires du schéma (`wama-params`), l'ETA,
> le lot, la card d'entrée, la voie d'import et la barre de file ; les options déclarent le
> reste (`with_input_match`, `with_model_caps`, `with_modes`, `with_prompt_chips`). Ne jamais
> reposer une de ces balises à la main, ni un script que `base.html` charge déjà (double
> exécution = deux écouteurs). Tenu par le critère `app_scripts_common` et par
> `tests_item_lifecycle_contract` (socle présent, aucun script chargé deux fois).

### 4.3 Onglets obligatoires

La base fournit 4 onglets automatiquement. Une app ne remplit que la file ; l'À-propos et l'Aide
se DÉCLARENT (2026-11-02) :

| Onglet | Où | Contenu |
|--------|------|----------------|
| File d'attente | bloc `queue_content` | Zone de drop + liste des cards |
| Console | *(fourni par la base)* | Logs Celery filtrés par app |
| À propos | `common/app_about.py::ABOUT` + dérivés | Ce que fait l'app (résumé, fonctionnalités — SANS nom de modèle), puis le DÉRIVÉ : moteurs actuels, RAPPORTS publiés qui parlent de l'app (`common/reports.py`, clé `apps` ; date lue dans la page, 2026-11-03), entrées, sorties, capacités, ORIGINE (WAMA et son monde — lu par `app_identity`, nommé par `world_label` : aucun monde cité par le substrat, revérification du 2026-11-02 —, ou le bac à sable et TOUS ses développeurs), puis modèles et publications |
| Aide | `common/app_about.py::ABOUT` + gestes communs | L'aide PROPRE à l'app, puis les gestes communs et ceux que ses capacités ajoutent |

> **Pourquoi (2026-11-02, demande de Fabien : « le corps "À propos" ne porte pas la mise à jour des
> modèles »).** Les dix apps et les deux du Lab réécrivaient ces onglets en HTML (≈ 2 300 lignes)
> et y recopiaient leurs moteurs — l'imager présentait des modèles retirés. Les déclarations ont été
> RELUES contre le code (chaque point cite sa ligne, `# verified:`), le reste retiré
> (`REMOVAL_LEDGER R209`). Les deux onglets se chargent à leur ouverture (`common.views.app_about`,
> `app_help`, `/common/about|help/<app>/`) : un gabarit est relu à chaud, une balise neuve ne
> l'est pas. Une jumelle lit la déclaration de sa source, une app née d'un manifeste sa fiche.
> Gardes : `tests_app_about` (aucun gabarit d'app ne réécrit ces onglets ; aucune déclaration ni
> description du catalogue ne cite un modèle des manifestes ; fragments, origine, développeurs).

> **Modèles et publications — GÉNÉRÉS, jamais écrits par app (2026-10-10, demande de Fabien).**
> L'onglet charge à son ouverture le fragment `common/_about_models.html` (inclus depuis le
> 2026-11-02 par l'À-propos commun, `/common/about/<app>/` ; `/common/about/models/<app>/` reste servi,
> `services/model_publications.app_models`) : les modèles proposés par les selects de catalogue de
> l'app (même déclaration et même lecture que le select), chacun avec sa fiche et les publications
> que l'AUTEUR rattache à sa carte Hugging Face (étiquettes `arxiv:<id>`, posées par la provenance
> dans le manifeste `identity.publications` → `extra_info['publications']`). Une liste de moteurs
> écrite à la main dans un `about_content` vieillit (celle du describer cite des modèles retirés) :
> ne plus en écrire. Rattrapage des installés : `backfill_platform_refs --licenses --ecrire`.
> Une app SANS select de catalogue (monde Lab : Face Analyzer, servie sous `/lab/`, donc sans
> `current_app`) liste les modèles qu'elle DÉCLARE (`AIModel.source`) et se nomme en surchargeant
> le bloc `about_app` (le bloc `about_models` jusqu'au 2026-11-02). Une publication hors arXiv se déclare par son DOI (`10.…` →
> doi.org) — cas des poids DeepFace, dont l'auteur cite un article de revue.

---

## 5. File d'attente — Format des Cards

### 5.1 Structure d'une card (ordre obligatoire)

```
┌─────────────────────────────────────────────────────────────────┐
│  [icône]  NOM DU FICHIER / TITRE               [badges statut]  │
│           Paramètres clés : modèle, langue, format…             │
├─────────────────────────────────────────────────────────────────┤
│  ████████████░░░░░░  68%  •  En cours  •  ~12s restants         │
│  "Étape : extraction page 3/5…"                                  │
├─────────────────────────────────────────────────────────────────┤
│  Aperçu du résultat (tronqué, clic pour développer)             │
├─────────────────────────────────────────────────────────────────┤
│  [⚙] [▶] [⬇] [⧉] [🗑]    ← boutons d'action (§6)             │
└─────────────────────────────────────────────────────────────────┘
```

**Composants requis :**

| Zone | Contenu | Obligatoire |
|------|---------|-------------|
| En-tête | Nom fichier/titre cliquable (`source-preview-btn`), badge statut, badges paramètres clés | ✅ |
| Infos secondaires | Modèle/backend utilisé, options principales | ✅ |
| Barre de progression | % + statut + ETA (§7) — visible si RUNNING | ✅ |
| Message de progression | Étape courante ("page 2/5…") | ✅ |
| Aperçu résultat | Texte tronqué ou miniature — visible si DONE | ✅ |
| Message d'erreur | Alert Bootstrap danger — visible si ERROR | ✅ |
| Boutons d'action | Voir §6 | ✅ |

### 5.4 Nom de fichier — couleur et prévisualisation source au clic

**Couleur :** Le nom de fichier doit toujours être visible. Utiliser `text-light` (jamais omettre la classe couleur sur fond sombre).

**Preview source au clic :** L'icône + le nom de fichier doivent être cliquables pour afficher une prévisualisation du **fichier source** (image ou PDF) dans une modale Bootstrap.

```html
<!-- En-tête de card — icône + nom cliquables -->
<span role="button" class="source-preview-btn d-flex align-items-center gap-1"
      data-id="{{ item.id }}" data-filename="{{ item.filename }}"
      title="Aperçu du fichier source">
    <i class="fas fa-file-alt text-info me-1"></i>
    <span class="fw-semibold text-light text-truncate" style="max-width:240px;">{{ item.filename }}</span>
</span>
```

**Backend :** Vue `source_file(request, pk)` servant le fichier en `inline` (Content-Disposition: inline) pour affichage navigateur :
```python
response = FileResponse(item.input_file.open('rb'), content_type=mime)
response['Content-Disposition'] = f'inline; filename="{basename}"'
```

**JS :** Listener délégué sur `document` pour `.source-preview-btn` (couvre les cards statiques ET dynamiques) :
```javascript
document.addEventListener('click', e => {
    const btn = e.target.closest('.source-preview-btn');
    if (!btn) return;
    openSourcePreview(btn.dataset.id, btn.dataset.filename);
});
```

**Modal** (dans `{% block extra_modals %}`) : `modal-xl modal-dialog-centered` avec `<img>` pour images et `<embed type="application/pdf">` pour PDFs.

**Règles :**
- Images (`jpg/jpeg/png/webp/gif/bmp/tiff`) → `<img class="img-fluid">`
- PDF → `<embed type="application/pdf" style="height:78vh">`
- Autres formats → message + lien de téléchargement
- La modal vide immédiatement son contenu à l'ouverture (spinner) puis charge à la demande

**Conformité par app (MAJ 2026-07-25)** : la preview source est une **brique commune enregistrée
par app** (`common/utils/preview_utils.py::register_app_preview` / `PreviewRegistry`) — **9 apps /
10 la déclarent** dans leur `apps.py` (transcriber, describer, enhancer, anonymizer, converter,
reader, composer, avatarizer, synthesizer — ces deux derniers via la clé `source_text` pour les
entrées texte, donc PAS « N/A »). ~~Seule exception documentée : **imager** (`imager/apps.py` :
« PAS de register_app_preview », génération pure).~~ **Corrigé le 2026-10-31, mesuré : les 10 apps
enregistrent leur aperçu** — `register_app_preview` (`common/utils/preview_utils.py:936`), imager
compris (`imager/apps.py:58`), ou `PreviewRegistry.register` + adapter
(`common/utils/preview_registry.py:17` ; `transcriber/apps.py:51`, `anonymizer/apps.py:24`).
Ne plus maintenir de table figée ici.

### 5.2 ~~Implémentation double (server-side + client-side)~~ Une seule implémentation, serveur

> **Corrigé le 2026-10-31, mesuré** : plus aucune app n'écrit de `buildCard` (seule définition
> du dépôt : `media_library/js/media-library.js:438`). La card a **une seule implémentation**,
> serveur : le gabarit de card de l'app + la route `card_html` (déclarée dans les 10 `urls.py`),
> redemandée après dépôt / polling par `WamaApp.fetchCard` (`common/js/wama-app-base.js:1169`).
> Critère `card_refresh_common`. **Ne jamais écrire de `buildCard`.**
>
> **La vue `card_html` vient de la fabrique** (2026-11-02, R207) :
> `card_html = make_card_view(work_model=…, template='<app>/_<élément>_card.html', decorate=…)`
> (`common/utils/item_views.py`). Elle donne au gabarit les clés que la FILE lui donne
> (`elem`, `in_batch`, `card_label`, `domain`) : écrite à la main, la card rafraîchie du
> synthesizer perdait son nom de sortie. Même règle pour le gabarit de lot :
> `batch_template = batch_template_response('<app>', colonnes, exemple, label=…)`
> (`common/utils/batch_parsers.py` — `positional=False` pour un lecteur sans syntaxe
> positionnelle, `notes` pour ce que l'app a de propre ; les formats acceptés se lisent à sa
> déclaration). Critères `card_html_endpoint` et `batch_template`, qui mesurent l'APPEL.

~~Chaque card est rendue **deux fois** avec la même structure :~~
- ~~**Server-side** : `templates/<app>/_item_card.html` (rendu au chargement initial)~~
- ~~**Client-side** : fonction `buildCard(item)` dans `<app>.js` (rendu après upload/polling)~~

~~Les deux doivent rester **synchronisées**.~~

### 5.3 Classe CSS obligatoire

```html
<div class="<app>-card card bg-dark border-secondary mb-2"
     data-id="{{ item.id }}"
     data-status="{{ item.status }}">
  {% include '<app>/_item_card.html' with item=item %}
</div>
```

---

## 6. Boutons d'Action — Ordre & Contenu

### 6.1 Ordre obligatoire (de gauche à droite)

| Position | Bouton | Style | data-action | Règles |
|----------|--------|-------|-------------|--------|
| 1 | **Paramètres** | `btn-outline-secondary` | `settings` | Ouvre modale de config — **dans TOUS les états**, en cours compris (contrat de `queue-actions.js`, 2026-10-21) : ses `data-*` sont ce que le volet et la modale lisent des réglages. Depuis le 2026-10-22, toutes les vues ENREGISTRENT pendant le traitement (seules les colonnes changées, `batch_views.columns_changed`) et « Enregistrer et relancer » d'une card en cours se CONFIRME (`queue-actions.js`, `ROUTE §10.6` 4.6) |
| 2 | **Démarrer / Relancer** | `btn-outline-success` (start) / `btn-outline-secondary` (restart) / `btn-outline-warning disabled` (running) | `start` / `restart` | Adaptatif selon statut |
| 3 | **Télécharger** | `btn-outline-info` | — (lien `<a>`) | Disabled si pas de résultat |
| 4 | **Dupliquer** | `btn-warning` (jaune — tranché 2026-07-25, aligne `CARD_DESIGN §2` : zéro collision de teinte) | `duplicate` | Partage le fichier source (§12) |
| 5 | **Supprimer** | `btn-outline-danger` | `delete` | `release_card_files()` (§12) — retire la card, LIBÈRE ses fichiers (l'utilisateur est prévenu, il supprime) |

**Boutons supplémentaires** (spécifiques à l'app) : insérés **avant** le bouton Paramètres (position 0)
ou **entre** Télécharger et Dupliquer (position 3.5), selon leur nature.

Exemples : Aperçu (👁), Segmentation (SAM3), Export SRT, Lire l'audio…

### 6.2 Template snippet standard

```html
<div class="d-flex gap-1 flex-shrink-0">

  <!-- 1. Paramètres -->
  <button class="btn btn-sm btn-outline-secondary" data-action="settings" title="Paramètres">
    <i class="fas fa-cog"></i>
  </button>

  <!-- 2. Démarrer / Relancer -->
  {% if item.status == 'PENDING' or item.status == 'ERROR' %}
  <button class="btn btn-sm btn-outline-success" data-action="start" title="Lancer">
    <i class="fas fa-play"></i>
  </button>
  {% elif item.status == 'RUNNING' %}
  <button class="btn btn-sm btn-outline-warning" disabled title="En cours">
    <i class="fas fa-spinner fa-spin"></i>
  </button>
  {% else %}
  <button class="btn btn-sm btn-outline-secondary" data-action="restart" title="Relancer">
    <i class="fas fa-redo"></i>
  </button>
  {% endif %}

  <!-- 3. Télécharger -->
  {% if item.has_result %}
  <a href="{% url '<app>:download' item.id %}" class="btn btn-sm btn-outline-info" title="Télécharger">
    <i class="fas fa-download"></i>
  </a>
  {% else %}
  <button class="btn btn-sm btn-outline-info" disabled title="Pas encore de résultat">
    <i class="fas fa-download"></i>
  </button>
  {% endif %}

  <!-- 4. Dupliquer (jaune — CARD_DESIGN §2) -->
  <button class="btn btn-sm btn-warning" data-action="duplicate" title="Dupliquer">
    <i class="fas fa-copy"></i>
  </button>

  <!-- 5. Supprimer -->
  <button class="btn btn-sm btn-outline-danger" data-action="delete" title="Supprimer">
    <i class="fas fa-trash"></i>
  </button>

</div>
```

### 6.3 Téléchargement multi-format — Split Button Dropdown

Quand un item peut être exporté en **plusieurs formats** (TXT, SRT, PDF, DOCX…),
utiliser un **split button dropdown Bootstrap** — un bouton principal (format par défaut)
+ une flèche qui déroule les formats alternatifs.
**Ne pas ajouter un bouton séparé par format.**

> ✅ **2026-11-19 — les SORTIES DES ÉTAPES s'ajoutent au menu** (Fabien : « avec tous les médias que
> porte la card, comment gère-t-on le bouton de téléchargement ? » — il ne donnait que le rendu du
> cover). Le ⬇ d'une card lit son élément dans le contexte (`elem`) et ajoute, sous « Sorties des
> étapes », chaque fichier que les étapes de son pipeline ont écrit (`ProcessSpec.outputs`,
> `export_formats.step_outputs` ; un fichier de données JSON n'est pas offert — sauf celui qu'une
> surface de l'app montre comme TEXTE, `surfaces.text_fields`, 2026-12-02 : les paroles horodatées
> du composer étaient écartées avec les index, par la seule extension). La vue commune le
> sert par `?output=<champ>`, seulement un champ que le pipeline déclare comme sortie et que le disque
> porte (`item_views.make_item_views` → `download`). Aucune ligne de gabarit d'app : toute app à
> pipeline en profite. Une barre de file (`queue`, `split=False`) n'en reçoit pas. Garde :
> `tests_downloads.TheCardOffersTheOutputsOfItsStepsTest` (deux contre-épreuves rouges).

> ✅ **Une partition se télécharge sous une forme qu'on peut LIRE ou IMPORTER (2026-12-02)** — Fabien :
> *« ok avec ta proposition, mais il faut aussi pouvoir télécharger le pdf lisible »*. L'**ABC** est une
> notation musicale en texte : c'est le format de TRAVAIL de WAMA (la page d'édition, ses versions, la
> gravure à l'écran, YuE2, les repères de synchro), pas ce qu'on attend d'un téléchargement. Toute
> sortie qui est une partition (`score_export.is_score`, l'extension — aucun nom d'app) est donc offerte
> en **PDF** (à lire, à imprimer), **MusicXML** (éditeurs de partitions), **MIDI** (séquenceurs) et ABC :
> sortie d'étape (`?output=<champ>&format=<f>`, 422 si CETTE partition ne se rend pas ainsi), contenu
> choisi d'un lot (une archive par format), résultat d'une app qui déclare ces formats (le Reader), outil
> de l'assistant (`get_item_result` → `downloads`). Rien n'est stocké : la conversion se fait à la demande
> depuis l'ABC — donc depuis la version CORRIGÉE — et se garde en cache. Le PDF est la gravure de la page
> (`WamaScorePlayer.printable`, les mêmes options) imprimée par le navigateur serveur
> (`page_pdf.html_pdf`) : 2 à 3 s par partition ; au-delà de `LOT_PDF_LIMIT` partitions (30), le menu
> d'un lot ne l'offre plus. Deux partitions d'une même étape (le Reader) se distinguent par leur format.
> Reste : le MusicXML manque à l'export de la page d'édition, et « Tout » garde l'ABC brut. Brique :
> `common/utils/score_export.py` ; gardes `tests_downloads.AScoreIsTakenAwayInReadableFormatsTest`.

> ✅ **DEPUIS LE 2026-08-23 : NE PLUS RECOPIER LE MARKUP CI-DESSOUS.** Il est rendu par la brique
> commune `common/_download_button.html`, et la card n'écrit qu'une ligne :
>
> ```django
> {% templatetag openblock %} load wama_actions {% templatetag closeblock %}
> {% templatetag openblock %} url 'app:download' o.id as url_dl {% templatetag closeblock %}
> {% templatetag openblock %} download_button 'app' url_dl o.output_file {% templatetag closeblock %}
> ```
>
> *(Corrigé le 2026-10-31 : le tag s'appelle `download_button` depuis le 2026-08-30, ex-
> `bouton_telecharger` — `common/templatetags/wama_actions.py:18`, l.51 ; le 3ᵉ argument est une
> expression booléenne de l'élément, ex. réel `{% templatetag openblock %} download_button
> 'composer' url_dl elem.audio_output {% templatetag closeblock %}`.)*
>
> **La FORME n'est pas un choix de gabarit** : lien simple, split ▾ ou bouton désactivé se
> déduisent de `export_formats` (déclaré au catalogue) et de l'état de l'item. C'est ce qui a
> manqué pendant des mois — la règle était écrite ici, la déclaration `export_binding` était
> juste sur 10 apps sur 10, mais **rien ne les reliait** : trois apps recopiaient le dropdown,
> deux rendaient un `<button>`+JS, une postait un `<form>`. Le markup ci-dessous reste comme
> RÉFÉRENCE de ce que la brique produit, pas comme modèle à copier.
>
> Restriction au niveau de l'ITEM (un format que CET élément n'a pas) : 4ᵉ argument, par ex.
> `{% templatetag openblock %} download_button 'reader' url_dl True 'txt,md,pdf,docx' {% templatetag closeblock %}` — la déclaration dit
> ce que l'app sait exporter, l'item dit ce qu'il a.

```html
<!-- 3. Télécharger (multi-format) — remplace le lien <a> simple -->
{% if item.has_result %}
<div class="btn-group btn-group-sm">
  <!-- Bouton principal : format par défaut (ex: TXT) -->
  <a href="{% url '<app>:download' item.id %}" class="btn btn-outline-info" title="Télécharger">
    <i class="fas fa-download"></i>
  </a>
  <!-- Flèche dropdown -->
  <button type="button" class="btn btn-outline-info dropdown-toggle dropdown-toggle-split"
          data-bs-toggle="dropdown" aria-expanded="false">
    <span class="visually-hidden">Autres formats</span>
  </button>
  <ul class="dropdown-menu dropdown-menu-dark dropdown-menu-end">
    <li>
      <a class="dropdown-item" href="{% url '<app>:download' item.id %}?format=txt">
        <i class="fas fa-file-alt me-2"></i>TXT
      </a>
    </li>
    <li>
      <a class="dropdown-item" href="{% url '<app>:download' item.id %}?format=pdf">
        <i class="fas fa-file-pdf me-2 text-danger"></i>PDF
      </a>
    </li>
    <li>
      <a class="dropdown-item" href="{% url '<app>:download' item.id %}?format=docx">
        <i class="fas fa-file-word me-2 text-primary"></i>DOCX
      </a>
    </li>
  </ul>
</div>
{% else %}
<button class="btn btn-sm btn-outline-info" disabled title="Pas encore de résultat">
  <i class="fas fa-download"></i>
</button>
{% endif %}
```

**Vue backend** — la vue `download(request, pk)` lit le paramètre `?format=` :

```python
def download(request, pk):
    item = get_object_or_404(MyModel, pk=pk, user=get_user(request))
    fmt = request.GET.get('format', 'txt')   # défaut : format texte brut

    if fmt == 'pdf':
        # WeasyPrint : HTML → PDF via template Django
        from weasyprint import HTML
        from django.template.loader import render_to_string
        html = render_to_string('myapp/pdf/result.html', {'item': item})
        pdf_bytes = HTML(string=html, base_url=request.build_absolute_uri('/')).write_pdf()
        return HttpResponse(pdf_bytes, content_type='application/pdf',
                            headers={'Content-Disposition': f'attachment; filename="{item.pk}.pdf"'})

    elif fmt == 'docx':
        from docx import Document
        doc = Document()
        doc.add_heading(item.filename, 0)
        doc.add_paragraph(item.result_text)
        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        return FileResponse(buf, as_attachment=True, filename=f'{item.pk}.docx')

    else:  # txt (défaut)
        return HttpResponse(item.result_text, content_type='text/plain; charset=utf-8',
                            headers={'Content-Disposition': f'attachment; filename="{item.pk}.txt"'})
```

**Librairies** (ajouter dans `requirements.txt`) :
- `weasyprint` — HTML/CSS → PDF (qualité publication ; dépendances système : GTK/Pango sur Windows, libpango sur Linux)
- `fpdf2` — alternative légère 100% Python (layout programmatique, sans dépendances système)
- `python-docx` — génération DOCX

**Règle de sélection** :
- HTML (fichier ou template rendu) → PDF : passer par la **brique commune
  `common/utils/html_render.py`** (Chromium headless → repli WeasyPrint, 1329638) — ne PAS appeler
  WeasyPrint directement depuis une app
- Contenu narratif riche (compte-rendu, synthèse scientifique) → **WeasyPrint** (template HTML+CSS dédié par format)
- Export simple sans mise en page → **fpdf2**
- Format Word requis → **python-docx**

> ⚠️ **fpdf2 — police Latin-1.** Les polices *core* (Helvetica) ne gèrent QUE le Latin-1 → le
> texte FR (`œ`, `—`, guillemets courbes) plante (`FPDFUnicodeEncodingException` ou, dans le
> word-wrap, le message trompeur `"Not enough horizontal space to render a single character"`).
> WAMA embarque **DejaVuSans** (`wama/common/assets/fonts/`) enregistrée dans `_make_pdf`
> (`document_export.py`) → français préservé. Piège associé : `multi_cell` ramène le curseur là
> où il a commencé (`new_x` défaut `LEFT`), pas à la marge → passer `new_x="LMARGIN"` dans les
> motifs `cell()+multi_cell()`. Détails : mémoire `reference_pdf_export_gotchas`.

---

### 6.4 Archétype d'export — late-binding vs early-binding (décision 2026-06-19)

Le **moment** où le format de sortie est choisi distingue deux archétypes d'app. Terminologie
établie (prépresse / édition non-destructive) — **ne pas dire « déterministe/non-déterministe »**
(faux ami : « déterministe » = même entrée→même sortie, sans rapport avec *quand* on choisit le format).

| Archétype | Format choisi… | Vocabulaire | Apps |
|-----------|----------------|-------------|------|
| **Master-based** | **après** le traitement, à la demande | *late binding* / non-destructif | Transcriber (master = segments/mots/locuteurs), à terme Anonymizer |
| **Render-based** | **à la génération** | *early binding* / baked | Imager, génération vidéo, Enhancer |

**Critère** (PAS le temps de calcul, simple indice corrélé) : le traitement produit-il un **master
structuré agnostique au format** (→ late binding : le format n'est qu'un *rendu* du master) ou **le
média déjà rendu** (→ early binding : reformater = job du Converter) ?

**Règle UI qui en découle :**
- **App master-based** (`export_binding='late'`) → sélecteur de format à **CHAQUE** téléchargement,
  y compris **« Télécharger tout »** (dropdown multi-format, cf. §6.3). Le format n'est jamais figé en amont.
  *Réf. transcriber : `download_all?format=` ; ~~dropdown construit dans `index.js`~~ le ⬇ de file
  est rendu par la barre commune depuis `export_formats` (`transcriber/js/index.js:477-478`, « NO
  wiring here », 2026-08-30) et la vue vient de la fabrique `make_progress_views`
  (`common/utils/progress_views.py:245`, `transcriber/views.py:1103`) — corrigé le 2026-10-31 ;
  génération via le helper partagé `build_transcript_bytes(t, fmt)` (zéro duplication avec
  `batch_download`).*
- **App render-based** (`export_binding='early'`) → format choisi à la génération ; le téléchargement
  sert le fichier produit tel quel. Reformatage ultérieur = Converter.
- **Les réglages de SORTIE d'une app render-based s'appliquent en UN geste commun** (2026-09-30) :
  `output_formats.apply_output_settings(chemins, item, domain=…)` — agrandissement (image) PUIS
  conversion de format, APRÈS n'importe quel backend. Les params viennent de
  `output_format_params_for_app` (`include_upscale=True` pour offrir `output_upscale`, OPT-IN :
  un réglage offert doit être appliqué). ⚠ **L'agrandissement n'est PAS l'affaire du backend** :
  il était un champ du contrat de génération (`GenerationParams.upscale`), honoré par le seul
  `DiffusersBackend` (LANCZOS ×2) et ignoré en silence par les backends dédiés (Supra2-IMG,
  constat Fabien). L'upscaler est TIRÉ du catalogue (tâche `upscale`, capacité `scale` =
  facteur, curseur qualité de l'item) : un upscaler installé depuis le model manager y entre.
  Adopté par l'imager (image) ; le converter y délègue son option `upscale`.
  ~~⏳ Les autres apps render-based gardent leur boucle de conversion (composer, synthesizer,
  anonymizer, enhancer)~~ — **constat faux, corrigé le 2026-10-16 au code** : les SIX apps
  render-based passent par le process commun « Sortie » (`output_process.output_step`, qui
  appelle ce geste) — imager, composer (`tasks.py:526`), synthesizer (`workers.py:168`),
  anonymizer (`tasks.py:102`), enhancer (`tasks.py`, `_output`) et avatarizer (`workers.py:499`).
  Reste vrai : la vidéo (upscale image par image) attend l'extraction de la route vidéo de
  l'enhancer.
- **« Garder la résolution d'origine »** (2026-10-16, `output_keep_size`) : la sortie revient
  aux dimensions de l'ENTRÉE, image ou vidéo, par le converter (`resize_w`/`resize_h`, le même
  vocabulaire pour les deux natures), dans le même passage que le format. OPT-IN par
  `output_formats.keep_size_param()` ; l'app passe `input_size=callable(item)` à `output_step`
  — sans elle le réglage n'aurait pas d'objet. Il déclare lui-même le process qu'il périme
  (`stales=('output',)`) au lieu d'entrer dans `OUTPUT_PARAM_NAMES` : seul le pipeline d'une app
  qui l'offre le surveille. Une taille non atteinte arrête la Sortie en le disant. Adopté par
  l'enhancer (`wama/enhancer/README.md`).
- **UNE déclaration du format et de la qualité de sortie, pour toute app render-based**
  (2026-10-28, étape 1 du rangement des réglages, décisions de Fabien D1/D2) — `output_formats.
  output_format_params(domaine, …)`, rien d'autre :
  - **une liste de formats** : celle de la nature (table du converter, sans les formats audio
    pour une sortie image ou vidéo) ; pour une app dont l'élément est l'une OU l'autre nature
    (enhancer, anonymizer : image ou vidéo), un TUPLE de natures → des groupes par nature
    (`format_option_groups`), plus d'éventuels choix propres DÉCLARÉS de l'app (`extra_formats`
    — aucun aujourd'hui : le « Format du fichier source » de l'anonymizer est retiré, R186).
    « Original » est le format que la tâche a écrit ; une app qui RÉÉCRIT un fichier déposé
    l'écrit dans le format déposé (le rendu commun `video_render.render_video` : un encodage,
    chaque image à son horodatage d'origine, audio recopié, son en phase — le floutage par
    `detections.rewrite_media`, l'agrandissement vidéo de l'enhancer depuis le 2026-10-29) —
    « Original » y est donc le format d'origine. Un format d'une autre nature que
    l'élément est refusé EN LE DISANT au rendu (`apply_output_settings`), le fichier garde son
    format ;
  - **un vocabulaire de qualité** : celui de la table qui l'applique (`converter/utils/
    quality_presets`, « Rapide (web) / Équilibré / Qualité ») — la brique recopiait « Web (léger)
    / Équilibré / Maximum » ;
  - **une règle d'affichage** : la qualité ne se montre que si le fichier est RÉENCODÉ — un format
    choisi, ou « Garder la résolution d'origine » coché (`keep_size=True`, condition `any` de la
    grammaire `show_if`) ; la même règle sur un élément, `quality_applies(item)`, que lit
    l'inspecteur (`detail_registry.build_detail`).
  Écarts soldés ce jour : les unions recopiées de l'enhancer et de l'anonymizer (qualité toujours
  affichée), la section Sortie du volet de l'anonymizer écrite à la main (8 formats sur 13, valeur
  retenue jamais réaffichée — générée du schéma depuis). Le domaine AUDIO de l'enhancer suit le
  modèle commun depuis le soir même, porté d'un bloc (Fabien : « il faut aligner l'onglet audio ») :
  l'élément NAÎT avec le volet (dépôt de card, de lot, « Envoyer vers », outil de l'assistant — une
  seule naissance, `enhancer.views.new_audio_settings`), le volet est RETENU et réaffiché
  (`save_panel_settings`/`read_panel_settings`), ▶ lance avec les réglages STOCKÉS de l'élément, et
  sa section Sortie (format + qualité) est au volet. Le réglage `strength` a pris le nom de sa
  colonne (`denoising_strength`), ce qui retire le mapping de la card et l'exception de
  `GENERATE_WATCHED` ; la ⚙ de lot des deux domaines est remplie (aucun réglage ne déclarait le
  contexte `batch`) et le lot audio a ses routes de réglages. Garde :
  `enhancer.tests_panel_memory.AudioPanelMemoryTest`.
  L'avatarizer a reçu format et qualité (D5) : sa transformation propre (le visage) PUIS les
  réglages communs, au même process de sortie (`output_step(..., apply=, then_settings=True)`, un
  seul original gardé) — process « Visage et sortie », déclaré par la brique (`output_spec(
  key='enhance', gpu=True, eta=…)`), qui a lieu pour toute card (le format vaut
  aussi pour un avatar 3D, le visage seulement pour une photo, `workers.face_wanted`).
- **App late-binding : le téléchargement d'UN élément est son rendu ENREGISTRÉ**
  (`export_formats.download_response`, 2026-10-28) — le même que le ZIP de lot, la médiathèque
  et l'assistant. Les vues `download` du transcriber, du describer et du reader recodaient leurs
  formats (le SRT du transcriber s'écrivait de quatre façons). Un TXT est du texte BRUT : la mise
  en forme Markdown en est retirée (`document_export.strip_markdown`, qui ne touche plus aux `_`
  d'un mot) ; le MD la garde. Le reader n'a plus de « format de sortie » posé avant la lecture
  (`REMOVAL_LEDGER R185`).

- **Le geste « ranger en médiathèque » suit le même archétype** (2026-09-18, `CARD_DESIGN §2bis`) :
  early-binding → le fichier rendu est copié, le choix est le RÔLE d'asset (déclaré par l'app,
  `result_role`) ; late-binding → le format est choisi dans le sous-menu, rendu par **le même
  builder que le ⬇** (`register_export_builder` dans `apps.py`, chemin pointé vers
  `build_*_bytes`), l'asset est un `document`. Un builder qui n'est pas déclaré rend le geste
  muet pour l'app : la déclaration fait partie du contrat late-binding.

- **« Envoyer vers » aussi** (2026-11-03, demande de Fabien : envoyer une transcription à
  l'Anonymizer de documents — « tant que le choix n'est pas fait, le fichier n'existe pas »). Une
  card ou un lot late-binding n'a pas de sortie déclarée : le résolveur rend ses FORMATS, chacun
  avec les apps qui prennent son extension (`send_to.rendered_formats` / `format_destinations`) ;
  le menu offre, par app, chaque format puis tous ensemble. Au clic, `api_send_rendered` rend le
  format par le même builder, range le fichier dans les sorties de l'app de l'expéditeur, sous le
  nom du ⬇ (`export_formats.rendered_stem`), et l'import de toujours le POINTE. PDF/DOCX gardent
  la mise en forme, TXT le texte brut. Un rendu identique reprend son fichier ; un rendu qui a
  changé (texte corrigé) en prend un nouveau — jamais l'entrée d'une card déjà servie modifiée
  sous elle. Gardes : `tests_send_to.LateBindingSendToTest`.

**Anonymizer = cas hybride** (à faire) : la détection produit un master (boîtes/masques + source) et
le floutage est une 2ᵉ passe peu coûteuse → migrable vers late-binding (réviser/cliquer les détections
avant de « rendre » le format voulu). Chantier séparé (ROADMAP §15/§16).

### 6.5 Pied de modale réglages — convention commune (migré de `MODAL_ACTIONS_AUDIT.md §3`, 2026-07-25)

Ordre et couleurs canoniques du pied de TOUTE modale de réglages (item comme batch) :

`[actions spécifiques en outline-*, à gauche] … [Annuler btn-secondary] [Enregistrer btn-primary] [Enregistrer & démarrer btn-success]`

- **Annuler** = `btn-secondary` (JAMAIS « Fermer » en 1er — l'action de sortie sans sauvegarde se
  nomme Annuler et vient AVANT les actions d'enregistrement).
- **Enregistrer** = `btn-primary` ; **Enregistrer & démarrer** = `btn-success` (présent seulement si
  le démarrage manuel a du sens pour l'app).
- Actions spécifiques d'app (ex. « Enregistrer comme profil » si `supports_profiles`, cf. §2bis.3)
  = `btn-outline-*`, alignées à gauche, jamais entre Annuler et Enregistrer.
- Implémentation : partial commun `common/_settings_modal_footer.html` (existant — critère
  `settings_modal_footer` de `check_app_conformity`) ; ne pas écrire de pied à la main.
- ⚠ Converter : son volet droit est une **zone de composition**, pas un inspecteur — un « bug »
  récurrent signalé à tort (note conservée de l'audit d'origine).

### 6.6 Hauteur d'une modale — réglée au geste, jamais retenue (2026-12-08)

Fabien : *« que penses-tu de permettre le redimensionnement manuel des modales ? Peut-être que sur
la hauteur (en général sa largeur est correctement adaptée) »* — accord le soir même sur la forme
proposée. Toute modale ouverte reçoit une **poignée en bas** (`wama-app-base.js`,
`WamaApp.makeModalResizable`, posée à `shown.bs.modal` : aucune ligne dans une app) :
- glisser change la HAUTEUR seule, entre 160 px et le bord de la fenêtre ; une modale centrée suit le
  pointeur des deux côtés ; le geste passe par `WamaGestures.track` (souris, doigt, stylet) ;
- plus basse que son contenu, la modale **défile dans son corps** (en-tête et pied restent) — un
  défilement voulu : à l'ouverture, une modale tient à la hauteur de son contenu, et ne défile que
  si on l'a réduite ou qu'un geste en a déplié une partie ;
- **double-clic** sur la poignée, ou la **fermeture** : la hauteur du contenu revient. Rien n'est
  retenu d'une ouverture à l'autre — chaque contenu a sa hauteur juste ;
- `--wama-modal-grow` (sur `.modal-dialog`) dit l'écart à la hauteur d'origine : l'aperçu commun
  l'ajoute à sa scène (`--wv-stage`), son média suit la modale ;
- une modale plein écran n'a rien à régler ; `data-wama-no-resize` sur la modale l'exclut.
- ⏳ **Au clavier** : la poignée n'a pas encore de touches — elle se DÉCLARERA au clavier commun
  (« tout doit être déclaré », 2026-12-08), pas une touche écrite à part.

Gardes : `tests_gestures.ModalHeightTest` (V8 : la section servie sur la brique de gestes réelle —
poignée posée une fois, bornes, modale centrée, retour à la fermeture et au double-clic, plein écran
et exclusion ; contre-épreuve : sans la remise à la fermeture, rouge).

---

## 7. Barre de Progression & ETA

### 7.1 Ce qui doit être affiché

Chaque item RUNNING affiche **obligatoirement** :

```
[████████████░░░░░░░░░]  62%  •  En cours  •  ~8s restants
  Étape courante : "Extraction page 3 sur 5…"
```

| Élément | Source |
|---------|--------|
| Barre Bootstrap | `progress-bar bg-warning progress-bar-striped progress-bar-animated` |
| Pourcentage | `progress` (0-100) de la vue de progression — le cache `<app>_progress_<id>` publié par `ctx.progress` (§3.3) |
| Badge statut | `statusBadge(item.status)` |
| ETA individuel | `estimated_seconds` de la vue de progression (seed) — puis le débit observé par `WamaEta` (§7.2) |
| Message d'étape | une clé propre de l'app, par le crochet `extra` (`status_message`, `progress_msg`…) |

### 7.2 ETA — Moteur commun `WamaEta` (OBLIGATOIRE, ne pas réimplémenter)

L'ETA est centralisé dans **`common/static/common/js/wama-eta.js`** (`window.WamaEta`).
Un seul moteur pour les **3 niveaux** : carte individuelle, batch, barre globale.

**Principe :** ETA calculé par **débit observé** (`restant = écoulé / Δprogress × (100−p)`),
ce qui corrige automatiquement la lenteur initiale (chargement du modèle). Un **seed
statique optionnel** (estimation a priori de l'app) sert avant d'avoir des mesures.

**Trois niveaux de confiance** (atténuation + tilde, **jamais de feux tricolores** —
réservés au statut) :

| Confiance | Affichage | CSS |
|-----------|-----------|-----|
| `loading` | « Estimation… » (spinner, gris italique) — pas de nombre | `.wama-eta--loading` |
| `low`     | `≈ 2 min` (gris atténué, arrondi grossier) | `.wama-eta--low` |
| `high`    | `~1 min 45 s` (net, précis) | `.wama-eta--high` |

**Intégration côté app (un seul point par boucle de polling par-item) :**

```html
<!-- Carte : un span vide piloté par le moteur -->
<span class="wama-eta"></span>
<!-- Seed optionnel : data-estimated-seconds sur la carte (cf. composer) -->
```

```javascript
// Dans la fonction qui met à jour la carte (polling par-item) :
if (window.WamaEta) {
    const est = WamaEta.update(jobId, {
        progress: data.progress, status: data.status,
        seedSeconds: /* optionnel */ null, modelLoaded: /* optionnel */ false,
    });
    WamaEta.render(card.querySelector('.wama-eta'), est);
}
// À la suppression / clear :  WamaEta.reset(jobId);
```

- **Barre globale** : le partial `common/_global_progress.html` contient `#globalEta` ;
  `wama-global-progress.js` rend `WamaEta.aggregateAll()` automatiquement (rien à faire
  si l'app alimente déjà `WamaEta.update` dans son polling par-item).
- **Batch** : `WamaEta.render(headerEl, WamaEta.aggregate([id1, id2, …]))`.
- **Sans seed**, l'ETA fonctionne quand même (débit observé). Le seed n'améliore que la
  phase précoce. `modelLoaded:true` (singleton keep_loaded) saute la phase « chargement ».

> **État actuel :** ✅ **ETA carte + globale + batch dans TOUTES les apps.**
> - Carte + globale : converter, avatarizer, composer, describer, enhancer, transcriber,
>   imager, reader, synthesizer, anonymizer.
> - **Batch** : en-tête de groupe via `<span class="wama-eta" data-eta-ids="id1,id2,…">` ;
>   un ticker générique dans `wama-eta.js` agrège automatiquement ~~(apps avec groupes batch :
>   converter, reader, describer, enhancer, transcriber, synthesizer, composer)~~ — **corrigé le
>   2026-10-31** : le span est posé par la card mère COMMUNE depuis `batch_info.eta_ids` (CSV,
>   `common/_batch_card.html:134-135`), mesuré par le critère `eta_batch` ; rien à écrire par app.

---

## 8. Import de Fichiers

### 8.1 Modes d'import obligatoires

| Mode | Description | Status |
|------|-------------|--------|
| **Drag & drop** | Zone cliquable + glisser-déposer | ✅ Toutes les apps (audit 2026-07-11, cf. §15.2 — imager a bien sa drop-zone) |
| **Parcourir** | `<input type="file" multiple>` | ✅ Toutes les apps |
| **Dossier récursif** | `<input webkitdirectory>` | ✅ brique `WamaFolderImport` (`common/js/wama-folder-import.js`, posée par la card d'entrée commune avec `folder_input_id=`), critère `recursive_import`, geste `<app>.folder_import` ; non applicable aux cards en mode attache (imager, avatarizer, composer) — *corrigé le 2026-10-31, ex-« 📋 Non implémenté »* |
| **FileManager** | Import depuis `/filemanager/` — sélection multiple ou dossier entier | ✅ cf. §8.3 (importeurs déclarés `filemanager/views.py:1888 IMPORTERS` + `importer_for` l.1902) — *corrigé le 2026-10-31, ex-« 🚧 Partiel »* |
| **URL** | Mécanisme COMMUN déclaratif (2026-07-22) : `WAMA_INGEST` sur le modèle + `ensure_local_input()` en tête de tâche (`common/utils/source_ingest.py`) ; card d'import URL DÉRIVÉE de la déclaration (2026-11-23) : le port de travail principal de la card l'offre quand le modèle de SON domaine déclare `WAMA_INGEST` à la nature de ce port (`source_ingest.port_url_source`, lu par `input_slots`) | ✅ 10/10 apps déclarent `WAMA_INGEST` (`wama/<app>/models.py`, mesuré le 2026-10-31), critère `url_ingest`. ✅ **Décision de Fabien du 2026-11-23** (« compléter l'alignement ») : la card réelle et la jumelle suivent la MÊME lecture, plus de littéral `url_input_id` décisif dans une page. Une card qui CRÉE câble elle-même son bouton (`wama-input-slots.js` : l'URL = un lot d'une ligne à la barre de SA card, `data-url-lot`) — six copies d'app et le `url_js` du générateur retirés ; une card qui JOINT (imager, composer, avatarizer) lit le champ à l'ajout et le poste sous la source déclarée (`data-port-url-field`, `WamaApp.addToQueue`). Le reader et l'audio de l'enhancer, qui ne l'offraient pas, l'offrent ; le synthesizer ne l'offre pas, et `synthesizer_01` ne l'offre plus : son modèle télécharge une VOIX (`mode: 'audio'`, cible `voice_reference`), son port de travail prend un TEXTE. ⚠ Le constat du 2026-11-19 (« cinq cards réelles ne l'offrent pas ») était faux pour l'imager et le composer, qui l'offraient en mode joint, sans bouton. Garde : `tests_source_ingest.TheEntryCardFollowsTheIngestOfItsModelTest` |
| **Batch file** | Fichier CSV/TXT/PDF/DOCX glissé dans la zone drag & drop — **détection automatique, pas de bouton séparé** | ✅ Toutes les apps avec batch |

### 8.2 Zone de drop standard

```html
<div id="dropZone" class="<app>-drop-zone mb-3 border border-secondary rounded p-4 text-center"
     style="cursor:pointer; border-style:dashed!important; transition: border-color .2s, background .2s;">
  <i class="fas fa-file-arrow-up fa-2x text-secondary mb-2"></i>
  <p class="mb-1 text-secondary">Glissez vos fichiers ici ou cliquez pour importer</p>
  <small class="text-muted"><!-- types acceptés --></small>
  <input type="file" id="fileInput" multiple accept="…" style="display:none">
</div>
```

### 8.3 Import depuis FileManager

> **Pointer ou copier via le helper commun (obligatoire).** Chaque
> `import_to_<app>(source_path, user, app_label='<app>')` (dans `filemanager/views.py`) doit
> utiliser `reference_or_copy()` de `wama/common/utils/media_paths.py` : le fichier est POINTÉ
> s'il est dans l'arbre de l'utilisateur, COPIÉ sinon (montage, arbre d'autrui) — nom
> anti-collision + chemin relatif. Ne JAMAIS ré-implémenter la boucle de copie/collision.
> *(Corrigé le 2026-10-13 : ce paragraphe prescrivait `copy_into_app_input()` et « une app ne
> travaille QUE sur la copie » — vrai jusqu'au 2026-09-23, décision du pointage,
> `MEDIA_STORAGE_TIERING §Cible`. `copy_into_app_input()` ne reste qu'au cam_analyzer, qui lit
> ses entrées par dossier.)*
> ```python
> from wama.common.utils.media_paths import reference_or_copy
> dest_path, relative_path = reference_or_copy(
>     source_path, app_label, user.id, 'input', allowed_exts={'.pdf', '.png'})
> # puis la NAISSANCE de l'élément par le chemin de l'app (ci-dessous) — jamais à la main
> ```
> La suppression d'une card LIBÈRE ses fichiers, elle n'efface jamais l'original de
> l'utilisateur (`release_card_files`).
>
> **L'élément naît par le chemin de son app (2026-10-13).** Un importeur ne compose jamais
> les réglages de l'élément : il appelle la fonction de naissance que le DÉPÔT de la card
> appelle aussi — `new_<élément>_settings(user, model=…, app=…, post=None)` (transcriber,
> enhancer, describer, reader, anonymizer), `last_output_format` + `apply_birth_settings`
> (converter), le chemin unique `services.create_synthesis` (synthesizer) — et calcule les
> mêmes métadonnées (durée, propriétés, pages). Sans volet, il n'y a pas de POST : la cascade
> rend les défauts sous les préférences de l'auteur. `model`/`app` re-ciblent une jumelle.
> Jusqu'à cette date, six importeurs sur dix créaient avec les défauts du modèle (le
> synthesizer avec une langue et une voix en dur) : un fichier envoyé depuis l'arbre ignorait
> les préférences de son auteur. ⏳ Reste l'imager : une image envoyée crée une génération
> `describe2img`, mode dont le retrait est décidé (`INPUT_MODEL_MATCHING`, 10/09) — sa
> naissance se tranchera avec ce retrait. Face Analyzer n'a aucun réglage d'auteur et
> cam_analyzer ne crée aucun élément : rien à reprendre. Garde : `wama/filemanager/tests_send_to_settings.py` — un
> dépôt par la card, puis « Envoyer vers » par la route du gestionnaire, mêmes réglages ; la
> contre-épreuve d'un second auteur ; prouvée par mutation, importeur par importeur.

Le FileManager expose `/filemanager/api/import/` et `/filemanager/api/mkdir/`.
Fonctionnalités disponibles :
- **Fichier unique** : clic droit → "Envoyer vers…" → submenu par app compatible
- **Sélection multiple** : sélectionner plusieurs fichiers (click + Ctrl/Shift) → clic droit → "Envoyer vers…"
- **Dossier entier** : clic droit sur un dossier → "Envoyer vers…" → envoie tous les fichiers compatibles
- **Nouveau dossier** : clic droit → "Nouveau dossier" → crée un sous-dossier dans le dossier courant
- **Quick-action custom** : modal léger inline dans le FileManager (ex. "Conversion rapide" du Converter) — POST direct vers `/<app>/quick/` sans passer par la file standard

#### Règle obligatoire — événement `wama:fileimported`

Toute communication FileManager → app cible passe par un `CustomEvent('wama:fileimported')`
dispatché sur `document`. Les deux côtés sont **obligatoires** :

**1. Côté FileManager — DISPATCH après chaque création de job** (même les quick-actions custom) :

```javascript
// Dans filemanager.js, après succès de l'appel backend qui a créé un job :
document.dispatchEvent(new CustomEvent('wama:fileimported', {
    detail: { imported: true, app: 'myapp', path: filePath, job_id: data.job_id }
}));
```

> ⚠️ Ne pas oublier ce dispatch dans les flows custom (modal "Conversion rapide", actions
> avec paramètres supplémentaires, etc.). C'est la cause la plus fréquente de "le job est
> créé mais n'apparaît pas tant que je ne rafraîchis pas la page".

**2. Côté app cible — LISTEN et rafraîchir** :

```javascript
// Variante minimale (reload — pattern enhancer/converter) :
document.addEventListener('wama:fileimported', e => {
    if (e.detail && e.detail.app === 'myapp') {
        window.location.reload();
    }
});

// Variante DOM-injection (sans reload, à privilégier si l'app a un état UI à préserver) :
document.addEventListener('wama:fileimported', e => {
    const result = e.detail;
    if (result && result.app === 'myapp' && result.id) {
        fetch(urlFor('progress', result.id))
            .then(r => r.json())
            .then(item => upsertCard(item));
    }
});
```

#### Règle obligatoire — rafraîchir le FileManager (sens app → FileManager)

`wama:fileimported` va du FileManager vers l'app. **Dans l'autre sens** — quand l'app
crée/produit des fichiers (ajout d'un fichier de travail, sortie en fin de process) —
il faut prévenir le FileManager pour qu'il rafraîchisse son arborescence. On utilise
l'API commune **`WamaFM`** (`common/js/wama-fm-notify.js`, chargée globalement) :

```javascript
WamaFM.uploaded();   // fichier de travail ajouté (input)
WamaFM.processed();  // sortie créée (fin de traitement)
WamaFM.deleted();    // fichier supprimé
```

- **Filet de sécurité commun** : le FileManager poll les mtime (~5 s) **même pendant
  un traitement** → les fichiers de sortie finissent par apparaître sans appel explicite.
  Les appels `WamaFM` ne servent qu'au feedback **instantané**.
- Ne pas dispatcher les events `media:*` à la main : passer par `WamaFM` (noms centralisés).

**Table des triggers — TOUTE opération qui modifie des fichiers doit poser le sien.**
À auditer pour chaque app (c'est l'oubli le plus fréquent) :

| Opération (JS, au succès) | Trigger |
|---|---|
| Upload / import d'un fichier de travail (input) | `WamaFM.uploaded()` |
| Process terminé (sortie créée) — dans le polling, statut terminal | `WamaFM.processed()` |
| Suppression d'un item | `WamaFM.deleted()` |
| Suppression d'un batch | `WamaFM.deleted()` |
| « Effacer la file » (clear all ; ex-« Tout effacer », libellé changé le 2026-10-30) | `WamaFM.deleted()` |
| Consolidation / création batch (reload de toute façon) | — (le reload couvre) |
| Duplication | — (partage le fichier d'entrée, sortie vide tant que pas relancé) |

**État de l'audit : ✅ TOUTES les apps.**
Transcriber · Reader · Synthesizer · Describer · Enhancer · Composer · Converter ·
Imager · Avatarizer · Anonymizer.
Triggers `WamaFM` posés sur upload/complétion/delete item+batch ; les chemins qui font
déjà `location.reload()` (clear-all transcriber/reader, batch-delete synthesizer/composer,
complétion imager) sont couverts par le reload. Complétion converter/avatarizer couverte
aussi par le common `wama-global-progress.js`.
~~⚠️ **Anonymizer** utilise `refreshMediaTable()` (AJAX, PAS de reload) → triggers explicites
posés sur delete/clear/batch-delete (`WamaFM.deleted()`) + complétion par-média
(`WamaFM.processed()`). Filet commun : poll mtime ≤5 s.~~ *(Retiré, relevé le 2026-10-31 :
`refreshMediaTable` est supprimé — `anonymizer/js/update.js:15` — l'anonymizer est sur la file
commune.)*

#### Anti-pattern à éviter

❌ **Polling périodique** (`setInterval(checkForNewJobs, 5000)`) pour détecter
les nouveaux jobs créés ailleurs : génère du trafic inutile, latence jusqu'à N secondes,
et masque le vrai bug (un dispatch manquant côté FileManager).
Si l'app cible "ne voit pas" les nouveaux jobs, le réflexe est de vérifier le dispatch côté
FileManager — pas d'ajouter un polling.

> **État actuel :** ✅ Fichier unique, sélection multiple (`importMultipleToApp`,
> `filemanager.js:2230` — ex-`sendToMultiple`, absent du dépôt, corrigé le 2026-10-31), dossier entier
> (`api_import_to_app` récursif, fd4552e 2026-07-20) et quick-actions Converter.

### 8.4 Import dossier récursif

```html
<!-- Bouton additionnel dans la drop zone -->
<input type="file" id="folderInput" webkitdirectory style="display:none">
<button onclick="document.getElementById('folderInput').click()"
        class="btn btn-sm btn-outline-secondary mt-2">
  <i class="fas fa-folder-open me-1"></i> Importer un dossier
</button>
```

> **État actuel :** ~~📋 Non implémenté — à ajouter dans toutes les apps.~~ ✅ **brique commune
> `WamaFolderImport`** (`common/js/wama-folder-import.js`), posée par la card d'entrée commune
> (`folder_input_id=`) — ne plus recopier le markup ci-dessus ; critère `recursive_import`, geste
> `<app>.folder_import` ; non applicable aux cards en mode attache (imager, avatarizer, composer).
> *Corrigé le 2026-10-31.*

### 8.5 Auto-dépliement FileManager selon l'app active

Le FileManager se déplie automatiquement sur le dossier de l'app courante à l'ouverture de la sidebar.
La logique est dans `autoExpandCurrentAppFolder()` de `filemanager.js`.

**Rien à écrire pour une nouvelle app (2026-10-02).** Le serveur marque les nœuds d'app et de
monde (`app_node`, `world_node`, lus côté client dans `node.original`) et le nœud d'une app a pour
identifiant l'identifiant de l'app : la fonction ouvre le nœud de l'app courante, ses dossiers et
ses ancêtres, et referme les autres. Elle tenait auparavant une table `appFolderMap` à compléter
à la main pour chaque app — table qui avait divergé de l'arbre (dossiers de l'enhancer, galerie
de l'avatarizer). L'arbre lui-même est dérivé des déclarations
(`filemanager/views.py::_app_folders_config`, `app_registry.app_media_folders`).

> **État actuel :** ✅ dérivé pour toutes les apps du catalogue et les apps Lab ; mesuré au
> navigateur le 2026-10-02 (transcriber, enhancer, cam_analyzer).

### 8.6 Drag & drop FileManager / explorateur → zone d'import

Deux sources de drop coexistent (à conserver toutes les deux) :
- **Explorateur Windows → zone d'import** : drop HTML5 natif, géré par le handler
  `drop` propre à chaque app (lecture de `e.dataTransfer.files`).
- **Arbre FileManager → zone d'import** : DnD jstree (vakata), géré par
  `setupExternalDragDrop` dans `filemanager.js`.

**Pour que le drop depuis l'arbre fonctionne, la zone d'import DOIT :**
1. porter la classe **`drop-zone`** (sinon `findDropZoneAt` ne la détecte pas) ;
2. porter **`data-wama-app="<app>"`** (sinon `getAppFromDropZone` ne sait pas router).

```html
<div id="dropZoneXxx" class="… drop-zone" data-wama-app="monapp">…</div>
```

Le drop route alors automatiquement vers `importToApp('<app>')` (copie dans
l'input + création de la tâche). Les anciens `if (id === 'dropZoneXxx')` codés
en dur dans `getAppFromDropZone` sont **legacy** — `data-wama-app` est la voie
homogène (fallback déjà en place).

### 8.X Zone de staging (« À valider ») — ⛔ SUPPRIMÉE (2026-06-29)

> ⛔ **OBSOLÈTE — ignorer tout ce qui suit dans cette section §8.X.** La zone de staging a été
> **supprimée** : doublon avec l'inspecteur universel. Désormais un fichier ajouté devient
> **directement une card BROUILLON dans la file** (config via inspecteur, lancement via ▶ Lancer).
> Décision + détail : **`CARD_DESIGN.md §8.5`**. Conservé ci-dessous pour historique uniquement.

(Contenu historique retiré le 2026-07-25 — plan doc B4 : rien à migrer, la décision
et la liste des retraits vivent dans `CARD_DESIGN.md §8.5` et `PROJECT_STATUS §17`.)

## 9. Système de Batch

### 9.1 Principe

**Toutes les apps doivent utiliser le système batch.** Même un upload individuel
est un batch de 1 (pattern du Synthesizer). Cela garantit :
- Uniformité de l'interface
- Duplication de batch possible partout
- Suivi global de la progression

### 9.2 Modèle batch standard (dans `wama/common/`)

> **État actuel (corrigé le 2026-10-31, mesuré) :** 🔄 le modèle de lot reste DÉCLARÉ par app,
> mais sa sémantique est commune : `BatchMixin` et `QueueOrderMixin` (`common/models.py:256`,
> `:227`), adoptés par les 10 apps, converter (`converter/models.py:24`) et imager
> (`imager/models.py:346`, renvoi recalé le 2026-12-01) compris ; critères `batch_semantics` / `queue_order`. L'intention
> d'un `BaseBatch` abstrait (le modèle lui-même, pas seulement sa sémantique) reste ⏳.
> ~~🚧 Chaque app a son propre modèle batch. À terme, extraire un
> `BaseBatch` abstrait dans `wama/common/models.py`.~~

Pattern recommandé (voir Synthesizer comme référence) :
- `MyBatch(BatchMixin, QueueOrderMixin, …)` (total, batch_file, created_at)
- `MyItem.batch = FK(MyBatch, null=True)`
- ~~`_wrap_in_batch(item)`~~ → `batch_common.wrap_in_batch` (`common/utils/batch_common.py:139`)
  crée un batch-de-1 si item isolé — **ne pas réécrire de `_wrap_*`**
- ~~`_auto_wrap_orphans(user)`~~ → `batch_common.auto_wrap_orphans` (l.207), migration lazy des
  anciens items

### 9.2bis Regroupement batch PAR NATURE — règle GÉNÉRALE (commune)

**Règle unique pour toutes les apps** : à la consolidation d'un import multi-fichiers,
on crée **UN batch par nature de média** (image / vidéo / audio / document…).
- App **mono-nature** (transcriber, reader, synthesizer) → le classifier renvoie une
  constante → un seul batch (comportement inchangé, aucun cas particulier à coder).
- App **multi-natures** (converter, describer, enhancer, anonymizer) → un batch par
  nature → réglages cohérents par groupe + UI plus lisible.

**Une déclaration, aucun regroupement écrit par l'app** (2026-10-16, `REMOVAL_LEDGER R134`) :
l'app déclare sa file à la fabrique commune (`queue_manipulation.make_queue_manipulation_views`
ou sa variante `_direct`) — et c'est TOUT :

```python
_qm = make_queue_manipulation_views(
    work_model=MyItem, batch_model=MyBatch, item_model=MyLink, fk_name='<fk>',
    get_user=_user,
    group_key=_my_nature,            # la nature (classifier) ; absente = une seule nature
    batch_extra=..., item_extra=..., # champs propres du lot / de la liaison, s'il y en a
)
consolidate = _qm['consolidate']     # range PAR NATURE ; `merge` = fusion stricte (glisser-déposer)
```

La fabrique INSCRIT alors le regroupement à l'arrivée de ce modèle
(`queue_manipulation.consolidate_arrival`, bâti sur `group_into_batches_by_nature`), et TOUT chemin
d'arrivée l'appelle : la vue `consolidate` (dépôt de N fichiers), l'import du gestionnaire de
fichiers (« Envoyer vers », sélection, dossier, lot envoyé depuis une autre app — chaque importeur
rend `id` + `model`), un fichier de lot (`batch_create` de l'avatarizer, du converter, du code
généré). `_auto_wrap_orphans()` (le lot d'un au chargement de page) passe par
`batch_common.auto_wrap_orphans` — dans les dix apps depuis le 2026-11-02 seulement : l'avatarizer et
le converter gardaient une boucle à eux, que le critère, qui cherchait le NOM, notait vert (R207) ;
la forme à FK directe se déclare sans `item_model`, `scope` borne la file (le converter : pas les
jobs éphémères). La file elle-même est `build_batches_list` (le converter compris, `work_attr=None`).
Classifiers : `media_type` quand le modèle le porte (enhancer,
anonymizer, converter, avatarizer), le domaine pour l'imager (`_generation_domain`, jumeau de son
`batch_extra`, ajouté le 2026-10-16), sinon par extension (describer : `_describer_nature`).
Mono-nature (transcriber, reader, synthesizer) = pas de `group_key`, un seul lot.
⚠ Jusqu'au 2026-10-16, la `consolidate` de la fabrique ÉTAIT `merge` : cinq apps la redéfinissaient
et l'import tenait une liste de six helpers — imager et synthesizer recevaient N cards. Garde
`tests_arrival_consolidation`.

### 9.3 Utilitaires de duplication batch (dans `wama/common/`)

> ✅ **LIVRÉ AUTREMENT (2026-09-22/23)** : la duplication d'un lot est l'une des six vues de la
> fabrique commune `wama/common/utils/batch_views.py::make_batch_views` (`batch_duplicate` —
> entrées partagées, sorties vidées, lignes de liaison recopiées avec leurs champs par
> `item_extra`, champs du lot copié par `batch_extra`), adoptée par les 10 apps. Le gabarit
> `duplicate_batch(batch, item_class, …)` esquissé ici en juillet et son unique implémentation
> (`batch_utils.duplicate_synthesizer_batch`, spécifique synthesizer) sont RETIRÉS
> (`REMOVAL_LEDGER` R68). La brique : `ROUTE §11 #36`.

### 9.4 Convention des fichiers batch

**Règles universelles :**
```
# Séparateur : | (pipe)
# Commentaires : lignes commençant par #
# Lignes vides : ignorées
# Encodage : UTF-8
# Formats supportés : .txt .md .csv .pdf .docx
```

**Deux types de batch :**

**Type A — Media list** (apps traitant des fichiers/URLs existants) :
```
chemin/vers/fichier.mp4
https://example.com/video.mp4
/chemin/absolu/doc.pdf | backend=olmocr | language=fr
```

**Type B — Content generation** (apps créant de nouveaux fichiers) :
```
# nom_fichier | contenu_principal | param3 | param4 | …
bonjour_monde      | Bonjour le monde !
presentation.wav   | Bienvenue dans WAMA | voix_claire | 1.2 | fr
```

**Schémas par app :**

| App | Type | Col 1 (req) | Col 2 (req) | Col 3 | Col 4 | Col 5 |
|-----|------|------------|------------|-------|-------|-------|
| Synthesizer | B | `output_filename` | `text` | `voice` | `speed` (0.5–2.0) | `language` |
| Composer | B | `output_filename` | `prompt` | `model` | `duration` (1–30s) | — |
| Imager | B | `output_filename` | `prompt` | `model` | `resolution` | `steps` |
| Transcriber | A | `source` (path/url) | `backend` | `language` | `format` | — |
| Describer | A | `source` (path/url) | `model` | `language` | `format` | — |
| Enhancer | A | `source` (path/url) | `backend` | `mode` | — | — |
| Anonymizer | A | `source` (path/url) | `model` | `classes` | — | — |
| Reader | A | `source` (path/url) | `backend` | `mode` | `output_format` | `language` |

### 9.5 Parseur générique (`parse_pipe_batch`)

`wama/common/utils/batch_parsers.py` fournit désormais `parse_pipe_batch(file_path, schema)`.
Chaque app déclare son schéma de colonnes — plus besoin de dupliquer la logique de parsing.

```python
# Exemple : schéma Synthesizer
SYNTH_SCHEMA = [
    {'name': 'output_filename', 'required': True,  'type': 'str',   'add_ext': '.wav'},
    {'name': 'text',            'required': True,  'type': 'str'},
    {'name': 'voice',           'required': False, 'type': 'str',   'default': None},
    {'name': 'speed',           'required': False, 'type': 'float', 'default': 1.0, 'min': 0.5, 'max': 2.0},
    {'name': 'language',        'required': False, 'type': 'str',   'default': ''},
]

tasks, warnings = parse_pipe_batch(file_path, SYNTH_SCHEMA)
```

**Descripteur de colonne :**
```python
{
    'name':    str,          # Clé dans le dict résultat
    'required': bool,        # Ligne ignorée si vide
    'type':    'str'|'float'|'int',
    'default': any,          # Valeur si colonne absente ou vide
    'min':     num,          # Clamp min (types numériques)
    'max':     num,          # Clamp max (types numériques)
    'choices': list|None,    # Valeurs autorisées
    'add_ext': str|None,     # Extension auto si absente (ex: '.wav')
}
```

> **État actuel :** ✅ `parse_pipe_batch()` disponible dans `batch_parsers.py`.
> Migration progressive des parseurs app-spécifiques vers ce schéma.

### 9.6 Batch transparent — Détection automatique à l'import

**Règle :** Pas de bouton "Importer batch" séparé. Le fichier batch est glissé dans la zone
drag & drop normale (ou importé depuis le FileManager). La détection est automatique.

**Comportement :**
- Fichier média unique → batch-de-1, même comportement
- Fichier liste (`.txt`, `.csv`, `.pdf`, `.docx`) → parsing → N items → affichage de la barre de détection
- Sélection multiple depuis FileManager → N items → même barre de détection

**Barre de détection standard (`#batchDetectBar`)** :

> **Ne plus recopier ce markup** (relevé le 2026-10-31) : il vit dans le partial commun
> `common/batch_detect_bar.html`, inclus par la card d'entrée commune
> (`common/_new_item_card_v4.html:349`, `show_batch_bar` / `lot`) et câblé par
> `common/js/batch-import.js`. Le bloc ci-dessous reste comme RÉFÉRENCE de ce que le partial
> produit (il peut avoir divergé du partial, qui fait foi).

```html
<div id="batchDetectBar" style="display:none; background:#1a1520; border:1px solid #0dcaf0;
     border-radius:0.375rem; padding:0.5rem 0.75rem; margin-bottom:0.5rem;">
    <div class="d-flex align-items-center justify-content-between flex-wrap gap-2 mb-1">
        <span class="small text-light">
            <i class="fas fa-list text-info me-1"></i>
            <span id="batchDetectedCount">0</span> fichier(s) détecté(s)
        </span>
        <div class="d-flex gap-1">
            <button class="btn btn-sm btn-outline-info py-0 px-2" id="batchPreviewBtn">
                <i class="fas fa-eye"></i> Voir
            </button>
            <button class="btn btn-sm btn-outline-danger py-0 px-1" id="batchCancelBar" title="Annuler">
                <i class="fas fa-times"></i>
            </button>
        </div>
    </div>
    <!-- Prévisualisation optionnelle -->
    <div id="batchDetectPreview" style="display:none; max-height:120px; overflow-y:auto;">
        <table class="table table-sm table-dark mb-0" style="font-size:0.78rem;">
            <thead><tr><th>Source</th><th>Paramètres</th></tr></thead>
            <tbody id="batchDetectTable"></tbody>
        </table>
    </div>
    <div class="d-flex gap-2 mt-2">
        <button class="btn btn-success btn-sm flex-grow-1" id="batchCreateAndStartBtn">
            <i class="fas fa-play"></i> Démarrer (<span id="batchCreateCount">0</span>)
        </button>
        <button class="btn btn-outline-primary btn-sm" id="batchCreateOnlyBtn">
            <i class="fas fa-plus"></i> Ajouter
        </button>
    </div>
</div>
```

**Sémantique des boutons :**
- **"Ajouter"** (`btn-outline-primary`) — ajoute tous les items à la file en statut PENDING, sans démarrer le traitement
- **"Démarrer (N)"** (`btn-success`) — ajoute tous les items ET lance immédiatement la génération de chacun

**Comportement uniforme** : qu'il y ait 1 fichier ou 100, le même chemin de code est emprunté.
Un upload individuel crée un batch-de-1 (pattern du Synthesizer — `_wrap_in_batch()`).

### 9.7 Affichage de la file — ordre et état des batch groups

**Règle d'ordre :** ⚠ **CETTE RÈGLE A ÉTÉ ABANDONNÉE LE 2026-06-29** — le texte ci-dessous
la décrivait encore au 2026-08-24, deux mois après, et il a induit en erreur (voir plus bas).

L'ordre de la file n'est plus décidé par l'app : il vient de la **barre commune de tri/filtrage**
(`common/utils/queue_view.py::apply_queue_sort_filter`), persistée en session. **Défaut =
chronologique récent** (`recent`), et non plus « batchs d'abord ». Le regroupement par type reste
disponible, mais comme un CHOIX de l'utilisateur parmi d'autres — options `batches_first` et
`singles_first`.

```python
batches_list, q_sort, q_filter = apply_queue_sort_filter(request, batches_list, name_of=_name_of)
```

⚠ **Ne PAS trier en dur avant cet appel** : `apply_queue_sort_filter` trie toujours, donc un tri
préalable est écrasé. Trois de ces tris survivaient (enhancer ×2, synthesizer ×1), retirés le
2026-08-24 — inoffensifs à l'exécution, mais ils faisaient croire que « batchs d'abord » était
encore la règle.

> ⚠⚠ **Leçon de cette fiche, à retenir avant d'accuser du code** : une doc périmée ne se contente
> pas d'être inutile, elle **fait diagnostiquer à l'envers**. Le 2026-08-24, ces lignes m'ont servi
> à conclure qu'un motif répété dans 10 gabarits « appliquait la convention » — alors que la
> convention avait changé. **Vérifier la DATE d'une règle avant de s'en servir comme référence**,
> et confronter au code qui l'implémente (ici `queue_view.py:30` disait explicitement le
> contraire : « plus de batchs d'abord — décision 2026-06-29 »).

**La FILE ENTIÈRE est une pièce commune depuis le 2026-10-20 — `common/_queue.html`** (barre,
conteneur, entrées, état vide ; décision de Fabien du 19/10, `ROUTE §F3b`). Une page d'app ne
compose plus sa file, elle l'inclut — et le générateur écrit la même ligne :

```django
{% include 'common/_queue.html' with app='<app>' queue_id='<id lu par le JS>' batches=batches_list card_template='<app>/_<x>_card.html' empty_text='…' empty_hint='…' %}
```

Ce que la pièce DÉRIVE et qu'on ne passe plus : les URLs ▶ / 🗑 / ⬇ de la barre (orthographes
admises de `urls_gen.ROUTE_ALIASES`, résolues par `urls_gen.served_route`, préfixe du domaine,
`?domain=` quand deux domaines partagent leurs routes), l'URL du ZIP de chaque lot (dérivée par
la card mère avec ses autres URLs de lot), les ids des trois boutons (`<queue_id>-start-all`,
`-clear-all`, `-download-all`), l'opt-in aux actions communes de lot, l'icône de l'état vide
(celle du domaine, sinon celle de l'app). `domain` pour une file par domaine (imager, enhancer,
anonymizer) — quand deux domaines partagent un modèle d'élément, les `batches` de chaque file
viennent de `batch_common.batches_by_domain(app, lignes)` (2026-11-15 : une liste par domaine
déclaré, le premier élément du lot dit le sien ; la vue de page ne l'écrit plus) ;
le reste (`card_class`, `meta_template`, `collapse_prefix`, `batch_key`, `show_settings`,
`confirm_duplicate`, `clear_confirm`) traverse par le contexte. **L'état vide est TOUJOURS
rendu**, caché dès qu'une card est là, et basculé par `wama-queue.js` : aucun JS d'app ne
l'écrit plus. Critère de grille : `queue_piece`.

**L'ENTRÉE de file est COMMUNE depuis le 2026-08-25 — `common/_queue_entry.html`**, que la pièce
inclut. Elle n'est plus incluse directement par aucune page :

```django
{% include 'common/_queue_entry.html' with card_template='<app>/_<x>_card.html' <params _batch_card> %}
```

`card_template` est le seul paramètre requis. `collapse_prefix` et `batch_key` n'existent que
pour l'app à DEUX files sur une même page (enhancer audio) : sans eux, ses lots partageraient
id de repli et mémoire `localStorage` avec l'autre file. **Tout le reste traverse par le
CONTEXTE** — les paramètres de `_batch_card.html` sont fournis par l'app et passent au travers
sans que le partial les connaisse ; c'est ce qui garde sa signature à 3 au lieu de 15.

⚠ **Deux préalables, tous deux non négociables** — ils expliquent pourquoi cette centralisation
n'était pas possible avant : la décision se lit sur le modèle (`is_unitary`), et **toutes les
cards filles reçoivent leur élément sous le même nom** (`elem`, exposé par
`build_batches_list` ; avant : 8 graphies `media=`, `gen=`, `e=`, `ae=`, `t=`, `desc=`,
`synthesis=`, `item=`). Un partial ne peut pas appeler des cards qui ne répondent pas au même
appel.
~~⚠ **Une app qui construit sa file À LA MAIN ne peut pas l'adopter** — le partial lit
`batch_info.items[].elem`, alias posé par `build_batches_list`. C'est le cas du **converter**
(FK directe job→batch, groupement en mémoire) : son reste-à-faire est l'adoption de
`build_batches_list`, pas celle de ce partial. Le critère de grille `queue_entry` le gate donc
en N/A plutôt que de lui reprocher le mauvais défaut.~~ — **périmé depuis le 2026-09-09** (relevé
le 2026-10-20) : le converter a adopté l'entrée commune en posant lui-même `elem` sur le job
(`_decorate_job`), et la porte du critère est tombée le même jour (`conformity_checker._queue_entry`).

**Règle « card unique vs card mère » :**
Un lot d'UN seul membre s'affiche comme une card ordinaire, sans card mère. La décision se lit
sur le modèle, **jamais recalculée à la main** :

```django
{% if batch_info.obj.is_unitary %}   {# BatchMixin — et non `obj.total == 1` #}
```

`is_unitary` est adopté par les **10 gabarits** depuis le 2026-08-24 (REMOVAL_LEDGER R25) ;
`obj.total == 1` en gabarit est désormais une **régression** à corriger.

> ✅ **Soldé le 2026-08-25 — le bloc ci-dessous est l'HISTORIQUE** (relevé le 2026-10-31,
> mesuré : `is_unitary` n'apparaît plus dans aucun gabarit d'app, seul
> `common/_queue_entry.html` le porte — l'entrée de file est commune, contrat `elem`, cf. plus haut).

⚠ **POURQUOI CE TEST EST ENCORE DANS 10 GABARITS ET NON DANS `common/`** — question de Fabien,
2026-08-24. Ce n'est PAS une fatalité de structure : j'avais d'abord répondu « le test décide
s'il faut inclure `_batch_card.html`, donc il est en amont et non absorbable ». **C'est faux.**
Le bloc entier (`if unitaire → card fille seule ; else → .batch-group + card mère + .collapse`)
est **identique dans les 10 gabarits** et pourrait vivre dans un partial commun de plus haut
niveau, qui recevrait le template de card fille en paramètre.

**Ce qui l'empêche réellement, mesuré : le CONTRAT des cards filles diverge.** Sept graphies
pour la même chose — `media=`, `gen=`+`card_label=`, `synthesis=`+`card_label=`, `item=`, `e=`,
`ae=`, `gen=`+`domain=`, et transcriber qui ne passe RIEN (contexte implicite). Un partial
commun ne peut pas les appeler tant qu'ils ne répondent pas au même appel.

**→ Chantier tracé (REMOVAL_LEDGER R26)** : uniformiser le contrat des cards filles, PUIS
absorber le bloc dans un partial commun. Dans cet ordre — l'inverse est impossible. Et c'est
le motif connu du dépôt : *la divergence de nommage est la trace d'une brique absente*.

**Règle de repliage :**
- Les multi-batches sont **repliés par défaut** au premier affichage.
- L'état replié/déplié est **persisté par batch ID dans localStorage** (`wama_batch_{app}_{id}`).
- À chaque visite, l'utilisateur retrouve l'état qu'il a laissé.

**Template — attributs obligatoires sur le bloc collapsible :**

```html
<!-- Toggle : aria-expanded="false" par défaut (replié) -->
<div data-bs-toggle="collapse"
     data-bs-target="#batchItems{{ batch_info.obj.id }}"
     aria-expanded="false">
    ...
    <i class="fas fa-chevron-down text-muted"></i>  {# tourne via CSS #}
</div>

<!-- Contenu : "collapse" sans "show" + data-wama-batch-key -->
<div class="collapse"
     id="batchItems{{ batch_info.obj.id }}"
     data-wama-batch-key="{{ app_name }}_{{ batch_info.obj.id }}">
    ...
</div>
```

**JS — à appeler dans `init()` ou `DOMContentLoaded` de chaque app :**

```javascript
function initBatchCollapse() {
    document.querySelectorAll('.collapse[data-wama-batch-key]').forEach(function (collapseEl) {
        const key = 'wama_batch_' + collapseEl.dataset.wamaBatchKey;
        const stored = localStorage.getItem(key);

        if (stored === 'open') {
            collapseEl.classList.add('show');
            const toggleEl = document.querySelector('[data-bs-target="#' + collapseEl.id + '"]');
            if (toggleEl) toggleEl.setAttribute('aria-expanded', 'true');
        }

        collapseEl.addEventListener('show.bs.collapse', function () {
            localStorage.setItem(key, 'open');
        });
        collapseEl.addEventListener('hide.bs.collapse', function () {
            localStorage.setItem(key, 'closed');
        });
    });
}
```

**CSS — dans `app_modern.css` (déjà présent) :**

```css
.batch-group-header .fa-chevron-down { transition: transform 0.2s ease; }
.batch-group-header [aria-expanded="true"] .fa-chevron-down { transform: rotate(180deg); }
```

**Apps conformes (re-vérifié 2026-07-11) :** toutes les apps à groupes batch via la brique
commune `_batch_card.html`/`wama-queue.js` (transcriber/describer/composer/reader/converter)
ou leur collapse local (synthesizer, enhancer, avatarizer, anonymizer). La liste « à porter »
qui vivait ici était périmée (contredite par §9.9/§9.10).

### 9.8 Boutons d'action dans l'en-tête du groupe batch (card mère)

**Règle (renforcée 2026-06-29) :** la card mère du batch **doit** exposer les **mêmes boutons d'action
que les cards individuelles**, dans l'**ordre conventionnel §6.1** :
**⚙ Paramètres → ▶ Lancer/Relancer → ⬇ Télécharger → ⧉ Dupliquer → 🗑 Supprimer**.
En particulier le bouton **▶ Lancer/Relancer (pos. 2)** lance/relance **tous les éléments** du batch
**directement sur la card** (vue `batch_start`, URL `batch/<pk>/start/`) — **sans passer par la modale**.
(Avant cette date il manquait : on devait ouvrir la modale pour relancer.)

```html
<!-- ⚙ Paramètres — pos. 1 -->
<button class="btn btn-sm btn-outline-secondary batch-settings-btn py-0 px-2"
        data-batch-id="{{ batch_info.obj.id }}" title="Paramètres du batch (appliqués à tous les éléments)">
    <i class="fas fa-cog"></i>
</button>
<!-- ▶ Lancer/Relancer — pos. 2 ; lance/relance TOUS les éléments du batch (pas via la modale) -->
<button class="btn btn-sm btn-outline-success batch-start-btn py-0 px-2"
        data-batch-id="{{ batch_info.obj.id }}" title="Lancer / relancer tous les éléments du batch">
    <i class="fas {% if batch_info.has_success %}fa-rotate-right{% else %}fa-play{% endif %}"></i>
</button>
<!-- puis ⬇ (ZIP/dropdown) · ⧉ batch-duplicate-btn · 🗑 batch-delete-btn -->
```
> 🔴 **Corrigé le 2026-10-31 — N'ÉCRIRE AUCUN ÉCOUTEUR DE LOT DANS L'APP.** Cette ligne
> prescrivait « handler délégué `.batch-start-btn` → POST `config.batchStartUrlTemplate` →
> reload » : un tel handler ajouté par l'app fait partir chaque clic **deux fois** (double POST,
> vécu sur le reader, `WAMA_VERIFICATION` geste `reader.batch_actions`, R121 ; garde
> `tests_queue_delete_contract.BatchActionsOwnedByTheBrickTest`). Mesuré : la brique commune
> `common/js/queue-actions.js` tient les actions de la card mère — ▶ (`batchAction('batch-start-btn',
> 'data-batch-start-url')`, l.693), ⧉ (l.653), 🗑 (l.650), ↓ réaligner (l.658), ⚙ (l.715, ouvreur
> déclaré par `WamaQueueActions.onBatchSettings(fn)`, l.709) — et la card mère commune
> (`common/_batch_card.html:144-201`) rend les attributs `data-batch-*-url`. L'app ne déclare que
> ce qui lui est PROPRE : la suite après ▶ (`onBatchStarted`), un corps posté (`onBatchStartBody`),
> l'ouvreur de sa modale de lot. Le markup ci-dessus est la RÉFÉRENCE de ce que la card mère rend.

~~JS : handler **délégué** `.batch-start-btn` → POST `config.batchStartUrlTemplate` → reload (cf.
`transcriber/js/index.js`).~~ **Ne pas** mettre `event.stopPropagation()` sur les actions (casserait la
délégation) ; scoper le toggle collapse sur la zone info, actions HORS toggle.

**Modale** : `#batchSettingsModal`, dans le bloc `{% block extra_modals %}` du template.

**Footer de la modale — boutons obligatoires :**
```html
<button … id="saveBatchSettingsBtn">   <i class="fas fa-save"></i>  Sauvegarder            </button>
<button … id="saveBatchSettingsAndStartBtn"> <i class="fas fa-play"></i> Sauvegarder et relancer </button>
```

**Vue backend** : `batch_update(request, pk)` — met à jour les paramètres sur tous les items
non-RUNNING du batch. URL : `batch/<int:pk>/update/`, nom `batch_update` (10/10 depuis le
2026-10-02).

> 🔴 **La vue de lot ne s'écrit PAS : elle vient de la fabrique** (`make_batch_views`), et elle
> pose sur chaque fille **ce que la route d'élément poserait** — par construction, pas par
> recopie. Deux formes, et seulement deux :
> - réglages = colonnes du schéma, sans règle propre → `params_fields=` (la MÊME constante que
>   la route d'élément, jamais deux listes) ;
> - une règle propre (validation, champ dérivé, geste de qualité, valeur normalisée) → UNE
>   fonction `_apply_<x>_settings(élément, réglages)` dans l'app, appelée par `update_settings`
>   ET passée à la fabrique (`apply_settings=`). Elle ne sauve pas ; `ValueError` = refus
>   (400 ; au lot, aucune fille écrite) ; `None` = sauver l'élément entier.
>
> Mesuré le 2026-10-02 : six apps avaient une vue de lot qui réécrivait ces règles à côté, et
> une septième (reader) deux listes de champs divergentes. Tenu par
> `tests_item_settings_contract.BatchSettingsFollowTheItemRouteTest` (même posté aux deux
> routes, mêmes écritures) — une app neuve y entre sans y toucher.

**Contexte IndexView** : ajouter `first_<param>` dans chaque entrée de `batches_list` pour
pré-remplir la modale avec les valeurs du premier item du batch.

**Apps conformes :** ✅ **10/10** (fabrique `make_batch_views`, `apply_settings=` — mesuré le
2026-10-31 : les 10 `views.py` l'importent). ~~Synthesizer ✅ | Reader ✅ | Transcriber ✅ (modale
individuelle réutilisée en mode batch — `_settingsBatchId` + endpoint `batch_update`)~~
~~**Apps à porter :** Describer | Enhancer | Composer | Anonymizer~~

### 9.9 Cartes d'élément DANS un groupe batch — boutons + comportement

**Règle :** une carte d'élément à l'intérieur d'un groupe batch expose **les mêmes
boutons** qu'une carte autonome, dans l'ordre conventionnel
`[⚙ Paramètres] [▶ Start] [⬇ Download] [⧉ Dupliquer] [🗑 Supprimer]`.
Le bouton ⚙ **réutilise la modale de paramètres individuelle existante** (même classe
`.settings-btn` + mêmes `data-*` que la carte autonome) — **ne pas créer de modale dédiée**.
C'est le trou le plus fréquent : les items batch sont souvent rendus inline sans ces boutons.

> **Depuis le 2026-08-23, trois de ces cinq boutons ont un DOMICILE COMMUN** —
> `common/static/common/js/queue-actions.js`, chargé globalement par `base.html` :
>
> | bouton | contrat à rendre dans la card | côté JS de l'app |
> |---|---|---|
> | ⧉ Dupliquer | `class="… duplicate-btn" data-duplicate-url="…"` | rien |
> | 🗑 Supprimer | `class="… delete-btn" data-delete-url="…"` (+ `data-confirm` pour le libellé) | rien, ou `WamaQueueActions.onDeleted(fn)` pour le RÉSIDU (compteur, polling) |
> | ⚙ Paramètres | `class="… settings-btn" data-id="…"` | **une ligne** : `WamaQueueActions.onSettings((id, btn) => …)` |
> | ▶ ⧉ 🗑 ↓ **de LOT** (card mère) | `data-batch-start-url` / `-duplicate-url` / `-delete-url` / `-realign-url`, rendus par `common/_batch_card.html` | rien, ou `onBatchStarted` / `onBatchStartBody` pour la suite propre |
> | ⚙ **de LOT** | `class="… batch-settings-btn" data-batch-id="…"` (card mère commune) | **une ligne** : `WamaQueueActions.onBatchSettings((id, btn) => …)` |
>
> *(Deux lignes de LOT ajoutées le 2026-10-31, mesuré : `queue-actions.js:650-724`.)*
>
> **N'écrire AUCUN écouteur de clic pour ces boutons dans une app.** La délégation est
> unique et posée sur le document ; en ajouter une localement fait partir chaque clic DEUX fois.
> Corollaire de portage : changer la graphie et retirer le handler local sont **un seul geste** —
> l'un sans l'autre donne un bouton mort ou un double-fire.
>
> ▶ Le bouton de cycle a son propre domicile (`wama-cycle-button.js`) ; ⬇ Télécharger est un
> `<a href>` et n'a rien à déléguer.

**Modèle de paramètres — override + héritage (décision projet) :**
- Le **batch** porte les **valeurs par défaut** (cf. §9.8, application en masse).
- Un **élément** hérite de ces défauts et peut **surcharger** certains champs
  (ex. voix/vitesse/modèle). **La surcharge de l'élément l'emporte** ; sinon, défaut du batch.
- La modale batch « appliquer à tous » doit indiquer si elle **écrase les réglages perso**.
- **État réel (relevé le 2026-10-31, mesuré)** : la ⚙ de lot écrit ses valeurs sur **toutes** les
  filles non RUNNING (`common/utils/batch_views.py:677-687`, `batch_update`) et les retient comme
  référence du lot (`common/services/batch_settings.py`) ; ↑ promouvoir une fille (`batch_promote`,
  l.691) et ↓ réaligner le lot (`batch_realign`, l.716) — `MODES_QUEUE_UX §5ter`. La surcharge
  conservée (« inchangé » pour les réglages divergents) reste ⏳.

**Duplication d'un élément = DANS le batch (élément frère), jamais hors groupe.**
Ajouter l'item au **même** batch (`batch.items` + `total++`), pas un nouveau batch-of-1.
Erreur classique (corrigée synthesizer/transcriber) : `duplicate()` qui fait
`_wrap_*_in_batch(copy)` → la copie sort du groupe.

```python
orig_item = BatchXItem.objects.filter(<obj>=original).select_related('batch').first()
if orig_item:
    from django.db.models import Max
    batch = orig_item.batch
    idx = (batch.items.aggregate(m=Max('row_index'))['m'] or 0) + 1
    BatchXItem.objects.create(batch=batch, <obj>=copy, row_index=idx)
    batch.total = batch.items.count(); batch.save(update_fields=['total'])
else:
    _wrap_<obj>_in_batch(copy)   # élément autonome → batch-of-1
```

**Appartenance fluide (drag & drop in/out de batch)** : ~~prévu — voir ROADMAP §1.2 (phase 2).~~
✅ **livré** (relevé le 2026-10-31) — fabrique `queue_manipulation.make_queue_manipulation_views`
(`common/utils/queue_manipulation.py:218` ; vues `remove_from_batch` / `reorder` / `move_to_batch`
l.241-265, variante `_direct` l.365), routes dans les 10 `urls.py`, `common/js/wama-queue-dnd.js`,
critère `queue_manipulation`, geste `<app>.queue_dnd`.
Glisser une carte autonome **dans** un batch (rejoint), ou une carte **hors** d'un batch
(redevient batch-of-1).

**Apps conformes :** Synthesizer ✅ | Reader ✅ | Transcriber ✅ | **Describer ✅**
(⚙ batch réutilisant la modale individuelle + ⚙/⧉ par item + duplication in-batch + group-by-nature)
| Anonymizer ✅ (groupes batch + consolidation + ⚙/▶/⬇/⧉/🗑 par item + suppr. batch ;
~~pas de ⚙/▶ batch — traitement **global** par conception~~ — périmé, relevé le 2026-10-31 :
⚙/▶ de lot présents, `anonymizer/urls.py:85-86`, `batch_start` / `batch_update`)
**Composer ✅** (⚙ batch via modale partagée + ⚙/⧉ par item + duplication in-batch).
**Enhancer ✅** (média : ⚙ batch via réutilisation de la modale par-item du 1er élément
~~[`window._enhancerBatchId` → `batch_update`]~~ [ouvreur `onBatchSettings` de la brique ;
`_enhancerBatchId` absent du dépôt, relevé le 2026-10-31] + ⚙/⧉ par item + duplication in-batch).
**Avatarizer ✅** (lots créés par **import de fichier batch** au format à balises ;
groupes par nature = mode pipeline/standalone ; ⧉ par item + duplication in-batch ;
▶/⬇ ZIP/⧉/🗑 au niveau du lot ; partage `BatchAvatarJob`/`BatchAvatarJobItem`).

**→ Parité batch UI terminée sur toutes les apps à groupes batch.**

### 9.10 Bouton « Télécharger le batch (ZIP) » dans l'en-tête du groupe

**Règle :** chaque en-tête de groupe batch expose un bouton **⬇ ZIP** qui télécharge
**toutes les sorties produites** du batch en une archive.

- **Position : à GAUCHE du bouton Dupliquer** → ordre d'en-tête
  `[⬇ ZIP] [⧉ Dupliquer] [🗑 Supprimer]` (+ `[⚙ batch]` / `[▶ batch]` à gauche du ZIP
  pour les apps qui les exposent — ~~l'anonymizer n'en a pas, traitement global~~ les dix les
  exposent, anonymizer compris, `anonymizer/urls.py:85-86`, relevé le 2026-10-31).
- **Guard `{% if b.done_count %}`** : ne s'affiche que si ≥ 1 sortie est prête.
- **Vue `batch_download(request, pk)`** : vue de la fabrique `make_batch_views` — **rien à
  écrire** (corrigé le 2026-10-31 ; cf. plus bas). ~~construit le ZIP en mémoire
  (`io.BytesIO` + `zipfile`) des fichiers de sortie des items `DONE`, renvoyé en
  `FileResponse`/`HttpResponse` `application/zip`. Réutilise le chemin de sortie
  canonique de l'app (ex. anonymizer `get_blurred_media_path`, converter `job.output_file.path`).~~
  (`get_blurred_media_path` est retiré le 2026-09-27, `anonymizer/utils/media_utils.py:11`, R77.)
- **URL** : `batch/<int:pk>/download/` → `name='batch_download'`.

**Variante déroulante (apps multi-formats)** : si le format se choisit AU TÉLÉCHARGEMENT
(`export_binding='late'` — transcriber, describer, reader), le bouton devient un **menu** des
formats, chaque entrée appelant `batch_download?format=<ext>`. Pour les apps **mono-format
par item** (anonymizer, converter, enhancer, composer), c'est un **bouton simple** (le ZIP
contient les sorties telles quelles).

> ✅ **Rien à écrire par app (2026-10-02).** La forme du bouton et le contenu du ZIP se LISENT
> des deux déclarations du §6.3 : les formats (`export_formats` au catalogue) et le rendu de
> l'app (`export_formats.register_export_builder`, dans `apps.py`). L'app passe `download_url`
> à la card mère, qui rend le bouton par la brique du ⬇ commun ; sa vue `batch_download` est
> celle de la fabrique (`make_batch_views`), qui borne le format aux déclarés
> (`export_formats.requested_format`). Avant : un partial `_batch_download_menu.html` et une
> vue par app, formats recopiés en dur, query `?fmt=` (encore lue, pour un lien gardé).

**Apps conformes (ZIP batch) — toutes :**
- **Bouton simple** (mono-format par item) : Anonymizer ✅ | Converter ✅ |
  Enhancer ✅ (image/vidéo + audio) | Composer ✅ (WAV) | Synthesizer ✅ |
  Avatarizer ✅ (MP4)
- **Menu multi-formats** : Reader ✅ (`txt/md/pdf/docx/json`) | Transcriber ✅
  (`txt/srt/vtt/pdf/docx`) | Describer ✅ (`txt/pdf/docx`)
  — chaque app ENREGISTRE son rendu `build_<obj>_bytes(obj, fmt)` (`register_export_builder`) ;
  le ZIP de lot l'appelle par la fabrique, `batch_download?format=<ext>` (GET).

**Le fichier d'une ÉTAPE s'emporte aussi dans ses formats (`export_formats.file_formats`)** — une partition
en PDF, MusicXML, MIDI, ABC (2026-12-02, `score_export`) ; des mots horodatés
(`ProcessSpec.result_format='timed_words'`, les paroles du Composer) en SRT, VTT, puis JSON tel quel
(2026-12-04, `common/utils/subtitles.py`), avec les mots que l'utilisateur a relus. Une ligne du ⬇, ses formats
à côté ; la card, le lot, le dossier connecté et l'assistant lisent la même fonction : une nature de fichier
de plus s'ajoute là, jamais dans une app. Des sous-titres s'écrivent par `render_subtitles`, et par elle seule.

**Variante « contenu au choix » — ✅ 2026-11-27 (demandes de Fabien : « la card de lot qui porte
les pistes séparées ne propose pas le zip […] c'est indispensable », puis « laisser le choix à
l'utilisateur de ce qu'il veut dans le zip avec un menu déroulant comme pour les téléchargements
multiples »).** Le même ⬇ unique offre, sous « Choisir le contenu » (`export_formats.lot_content_entries`,
lu par `lot_menu`) : **Tout** — un dossier par card, à son nom de file (`batch_common.card_label_of` :
« Batterie », « Piano » pour des pistes ; sans l'extension d'un nom de fichier quand WAMA la connaît,
`app_registry.media_extensions`), son entrée, ses résultats et ses fichiers d'étapes, chacun
une fois (`batch_download?content=all`) ; **Les entrées** — ce que chaque card a REÇU, quel que
soit son état (`?content=inputs`) : depuis le 2026-12-02 (Fabien : « tout média qui accompagne le
process »), le fichier de CHACUN de ses ports (`port_fields.card_inputs` — paroles, partition,
voix de référence, contexte… ; le plan du 26/11 s'arrêtait à UN fichier, l'entrée déclarée) et sa
CONSIGNE rendue en `.txt` au nom de son port (`port_fields.instruction_fields` ; elle reste en
base) — à son propriétaire ; un compte qui reçoit la card en partage garde l'entrée déclarée seule.
L'entrée DÉCLARÉE (`source_file` de sa spec de détail, lu par `batch_identity.entry_file`) vient
d'abord, sous son VRAI nom — celui que la card et le titre du lot disent
(`batch_identity.element_entries`, la provenance ; la copie de travail peut porter un suffixe),
rendu sûr pour une archive (`output_naming.user_file_name` : un titre importé par URL garde sa
« / » en tiret et perd ce que Windows refuse), l'extension restant celle du fichier servi (sans
doubler une extension identique). 2026-12-01/02 : le ZIP les nommait par leur nom sur disque.
Une entrée rangée dans la table des entrées (`ElementInput`, l'avatar de l'avatarizer) porte dans
le ZIP le nom sous lequel elle a été reçue (`ElementInput.original_name`, 2026-12-02) ; ⚠ le titre
de son lot dit encore le nom sur disque (`element_entry` ne lit que la provenance). **Le ⬇ d'UNE
card offre les mêmes contenus** (`export_formats.card_content_entries` : « Tout », « Les
entrées », servis par `download?content=`) dès qu'elle a un résultat ou une sortie d'étape — sans
eux son ⬇ reste désactivé ; et **chaque sortie d'étape** que porte au moins une card — les fichiers que
le ⬇ d'une card offre déjà (`export_formats.step_outputs`, `?output=<champ>`). Servi par
`ResultArchive.add_contents`, nom d'archive suffixé du contenu. L'entrée « Archive ZIP des
résultats » n'est offerte que si une card réussie a un résultat déclaré (`result_file` ou
`result_files`, les deux formes que lit `send_to.sorties_de` — `export_formats.has_declared_result` ;
une archive vide ne se propose pas). Un lot de cards DÉRIVÉES (`holds_derived`, `data-batch-derived`) montre son ⬇ dès
leur naissance : ses cards portent leurs pistes. Mesuré sur la base réelle (lecture seule) : le lot
#1077 (6 pistes en attente) offre ses 6 pistes ; le lot #1078 (9 pistes, 6 transcrites) ses pistes
et leurs partitions, réduites et complètes. ⚠ Cause du manque : le composer comptait « a une
sortie » sur son seul audio rendu (`has_output`, retiré), et ses partitions ne sont pas des
résultats DÉCLARÉS — le ZIP des résultats d'un lot de pistes était vide. Reste ouvert : le même
`has_output` chez l'avatarizer (sortie vidéo), seconde règle « a une sortie » à côté de celle du
suivi (`status_counts`). Les partitions se téléchargent en PDF, MusicXML et MIDI depuis le 2026-12-02
(ci-dessous, « Une partition »).
⚠ **Régression rattrapée le 2026-11-29** : avec ses trois lignes de plus, le menu d'un lot (archive,
contenus, fichier unique : ~455 px) n'avait plus la place ni au-dessus ni en dessous d'une card en
milieu d'écran ; Popper le laissait vers le bas et ses dernières lignes sortaient de la zone qui
défile (`common.lot.output_menu` rouge depuis le 28/11). Tout menu déroulant ouvert se montre
désormais ENTIER — les conteneurs défilent juste assez (`wama-app-base.js`, `shown.bs.dropdown`
→ `scrollIntoView({block: 'nearest'})`, sans effet sur un menu déjà visible).

**Variante « un seul fichier » — ✅ 2026-11-10 (décision de Fabien, après l'inventaire mesuré des
files et le concile du 2026-11-09).** Le lot garde sa règle : N éléments, le même traitement une
fois par élément (`CARD_DESIGN.md §Le LOT n'a PAS de port`). Ce qui manquait, mesuré dans les dix
apps : aucun lot ne faisait UN fichier de ses éléments. Une app qui sait COMBINER les résultats de
ses éléments le DÉCLARE — `export_formats.register_lot_builder(app, rendu, formats)`, rendu
`(éléments, fmt) -> (ext, octets)` dans l'ordre du lot, `formats(éléments)` ceux qu'il sait combiner
pour CE lot —, et le **⬇ unique** de la card mère (icône seule, comme sur une fille ; brique
`download_button`, tag `lot_combined`, entrées `export_formats.lot_menu`) offre, dans le même menu que
l'archive ZIP, une section **« Tout le lot en un seul fichier »** vers
`batch_download?combine=1&format=<ext>` : même route, même garde de lecture, rien à écrire par app.
(Le bouton « Fusionné » posé à côté du ZIP le 2026-11-10 faisait sortir la rangée de la card : retiré
le jour même, demande de Fabien — une card a UN bouton de sortie.) Cette section n'apparaît que quand
TOUS les éléments ont réussi (`queue-actions.js::updateBatchHeader` la montre alors) ; la vue refuse
sinon (409, éléments nommés).
Le fichier est nommé par l'identité du lot (`batch_identity`, `compose_output_name`). L'assistant le
reçoit avec le ZIP (`get_batch_result` → `combined`).
- **Toute app, rien à déclarer — le PDF des pages** : un lot dont les RÉSULTATS déclarés de chaque
  élément (`result_file` / `result_files` de la spec, lus par `send_to.sorties_de` comme le ZIP)
  sont tous des pages — images ou PDF (`app_registry.category_of_path`) — se combine en UN PDF
  (`pdf_pages.pages_to_pdf` : une image = une page à 150 ppp, la résolution du converter pour une
  image → PDF ; un PDF apporte toutes ses pages ; un JPEG posé tel quel). ⚠ Les formats d'une app
  EARLY-binding ne sont pas ses formats de TÉLÉCHARGEMENT (`export_formats`, vide chez elle) mais
  ceux réglés AVANT la génération (§6.4, `output_formats.output_format_params`, table du converter
  par nature) : le PDF est la sortie DÉCLARÉE de la nature image (`CONVERTER_OUTPUT_FORMATS`).
  Assembler les images d'un lot, c'est donc la conversion image → PDF du converter passée d'un
  fichier à N — converter, imager, enhancer (images), anonymizer. Le bouton ne se rend qu'une fois
  les résultats là (les pages se lisent sur les fichiers) ; il porte ses formats (`download_button
  … formats=`), puisque l'app n'en déclare pas au téléchargement.
- **Reader** (premier adopteur) : un lot de PARTITIONS donne la partition complète (ABC, MusicXML),
  pages assemblées dans l'ordre du lot (rangé par la page lue), la légende de batterie d'une page
  nommant les notes de toutes (`musicxml_score.merge_drum_pages`). ⚠ Une correction faite à la
  main sur l'ABC d'une page n'y entre pas (aller-retour ABC → MusicXML mesuré : notes gardées,
  légende perdue).
- **Toute app qui rend ses éléments, rien à déclarer de plus — les textes** (2026-11-10, Fabien :
  « aligner le fonctionnement ») : un lot du Reader, du Transcriber ou du Describer se réunit en un
  document (`export_formats._joined_texts`) aux formats de `TEXT_JOINS` que l'app déclare (`txt`, `md`,
  `pdf`, `docx` ; ni les sous-titres, dont les temps repartent de zéro, ni le brut d'un moteur).
  Chaque élément passe par le builder de son app (`register_export_builder`), dans l'ordre du lot :
  un PDF ou un DOCX garde la mise en forme d'un élément téléchargé seul, chacun à partir d'une
  nouvelle page (`pdf_pages.pages_to_pdf`, `document_export.join_docx`) ; un TXT ou un Markdown met
  chacun sous son nom. Un élément sans texte (page blanche) est sauté ; un texte qu'on ne sait pas
  rendre refuse le tout. Partitions et pages d'abord : ces formats ne servent que si les deux
  règles précédentes ne s'appliquent pas.
- **Au DÉPÔT, côté Reader** (même décision) : la case « Images déposées ensemble : un seul
  document (PDF) » de la brique d'import (`WamaImport`, option `joinPages` déclarée par l'app, case
  posée à côté de la zone, `join_pages=1` posté) réunit les images d'un même dépôt en UN PDF
  (`pdf_pages.pages_to_pdf`), lu par UNE card au lieu d'un lot. Un choix du DÉPÔT, pas un réglage
  d'élément : rangé d'abord au schéma (volet seul), il faisait rougir `tests_settings_surfaces`
  (« un réglage vit sur les deux surfaces ») — et n'avait pas de sens dans la ⚙ d'une card. Les
  pages de ce PDF sont redressées et mises d'aplomb comme une photo (`ocr_base.upright_document`,
  2026-11-10 — un PDF partait jusque-là tel quel).

---

## 10. Paramètres — Cohérence entre Volet, Item et Batch

### 10.1 Règle

Les paramètres de traitement doivent être configurables à **trois niveaux** :

| Niveau | Où | Persistance |
|--------|----|-------------|
| **Volet droit** (défauts) | `app_right_panel_settings` | ~~`localStorage`~~ base — brique `common/utils/user_settings.py` (`save_panel_settings` / `read_panel_settings`, l.115-125), durable depuis le 2026-09-15 |
| **Item individuel** (override) | Modale `data-action="settings"` | BDD (champs du modèle) |
| **Batch** (override global) | Modale avant création du batch | BDD (`MyBatch`) |

**Priorité :** Paramètres item > Paramètres batch > Valeurs du volet droit

### 10.1bis Mise en page des réglages — une section par ÉTAPE, ordre chronologique (2026-11-07)

Décision de Fabien sur la cartographie des dix apps : sur les trois surfaces (volet, modale
d'élément, modale de lot), les réglages se rangent **par étape du pipeline, dans l'ordre
chronologique** ; chaque étape a sa section repliable, **son interrupteur dans l'en-tête** (les
en-têtes repliés forment la rangée des interrupteurs), une étape coupée est estompée, une étape
que le modèle choisi ne sert pas est **grisée avec sa raison** (jamais cachée). Les réglages
communs à plusieurs étapes (consigne, modèle, curseur) restent en tête.
**Rien à écrire par app** : la page dérive tout de la déclaration — `ProcessSpec.toggle`, ce que
chaque process surveille (`Param.stales`, `ProcessSpec.watched`), `needs` / `required_by` /
`required_by_steps` (une étape qu'impose une autre étape activée, 2026-11-18). ⚠ L'interrupteur
d'une étape se DÉCLARE (`toggle`) — jamais lu dans son `applies`, qui juge l'élément : sinon il
tombe dans le corps de la section et l'étape coupée se dit « sans objet » (vécu : le nivellement du
transcriber, corrigé le 2026-11-18). Une app aligne sa page en déclarant juste ces faits ; ses groupes déclarés (`ParamGroup`) vivent dans
la section de leur étape. Mécanique et gardes : `WAMA_APP_GENERATION_ROUTE.md §10.6` 5.1.

### 10.2 ~~Persistance localStorage (volet droit)~~ Persistance des défauts du volet — en base

> **Corrigé le 2026-10-31, mesuré** : les défauts du volet sont des réglages UTILISATEUR en base
> (`common/utils/user_settings.py`, durable depuis le 2026-09-15, docstring l.8-11 :
> `save_panel_settings` / `read_panel_settings`), et un élément NAÎT de ces réglages par
> `new_element_settings` (l.229). Critères `user_settings` et `birth_settings_common`. **Ne plus
> écrire de persistance `localStorage` par app** — la recette ci-dessous ne subsiste que dans
> `reader/js/reader.js` et `describer/js/index.js` (reste de portage).

```javascript
// Dans init() du JS de l'app
['<app>BackendSelect', '<app>LanguageInput', '...'].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    const key = `<app>_setting_${id}`;
    const saved = localStorage.getItem(key);
    if (saved) el.value = saved;
    el.addEventListener('change', () => localStorage.setItem(key, el.value));
});
```

### 10.3 Langue préférée globale

La langue par défaut de l'utilisateur est disponible via le context processor :
```python
# Dans tous les templates
{{ preferred_language }}  # ex : 'fr', 'en', 'de'
```

Usage dans les templates :
```html
{% for val, label in language_choices %}
<option value="{{ val }}" {% if val == preferred_language %}selected{% endif %}>
    {{ label }}
</option>
{% endfor %}
```

---

## 11. Stockage des Médias

### 11.1 Chemins standard

Utiliser **toujours** les helpers de `wama/common/utils/media_paths.py` :

```python
from wama.common.utils.media_paths import (
    upload_to_user_input,
    upload_to_user_output,
    UploadToUserPath,
)

class MyItem(models.Model):
    input_file  = models.FileField(upload_to=upload_to_user_input('<app>'))
    output_file = models.FileField(upload_to=upload_to_user_output('<app>'))
    # Sous-dossier personnalisé :
    ref_file    = models.FileField(upload_to=UploadToUserPath('<app>', 'references'))
```

**Résultat :**
```
media/
└── <user_id>/
    └── <app>/
        ├── input/      ← fichiers sources uploadés
        ├── output/     ← résultats générés
        └── <custom>/   ← sous-dossiers spécifiques à l'app
```

### 11.2 Note sur la Médiathèque

> ⚠️ La mise en place de la Médiathèque (`wama/media_library/`) pourrait modifier
> la structure de stockage. **Ne pas rigidifier les chemins** dans la logique métier.
> Passer toujours par `upload_to_user_input()` etc. pour faciliter la migration future.

---

## 12. Utilitaires Communs (`wama/common/`)

### 12.1 Utilitaires de file d'attente — règles d'usage

```python
# TOUJOURS utiliser ces fonctions — ne pas dupliquer la logique
from wama.common.utils.queue_duplication import release_card_files, safe_delete_file, duplicate_instance

# Suppression d'un item — la card est retirée, ses fichiers sont LIBÉRÉS, jamais effacés
# (décision du 2026-09-30, MEDIA_STORAGE_TIERING D34) : s'ils lui appartenaient et que plus rien
# ne les porte, l'utilisateur est prévenu et c'est LUI qui les supprime.
# UN appel, à l'échelle de la card (D35, 2026-10-01) : la brique lit ce que la card PORTE — ses
# FileField et ses listes de chemins déclarées — au lieu d'une liste de champs écrite ici.
# (`release_card_file(item, 'champ')` reste le même geste pour UN champ.)
def delete(request, pk):
    item = get_object_or_404(MyItem, pk=pk, user=user)
    release_card_files(item)
    cache.delete(f'<app>_progress_{pk}')
    item.delete()

# Relance d'un item — l'ancien RÉSULTAT est remplacé par le nouveau : là, et là seulement,
# `safe_delete_file(item, 'output_file')` efface (mêmes règles de propriété et de partage).

# Duplication d'un item
def duplicate(request, pk):
    item = get_object_or_404(MyItem, pk=pk, user=user)
    new_item = duplicate_instance(
        item,
        reset_fields={'status': 'PENDING', 'progress': 0, 'task_id': ''},
        clear_fields=['output_file', 'result_text', 'error_message'],
    )
    return JsonResponse(_item_to_dict(new_item))
```

> Depuis le 2026-10-21, ce que les PROCESS d'une app à pipeline ont écrit est vidé par la brique
> (`AppPipeline.produced_fields`) : `clear_fields` — comme `make_batch_views(output_fields=…)` —
> ne nomme plus que ce qu'aucun process ne déclare (un texte, une réponse, la sortie d'une app
> sans pipeline). Une copie garde ce que l'utilisateur a DONNÉ, même quand ce champ est aussi la
> sortie d'un process qui n'a pas eu lieu (l'audio d'un avatarizer « standalone »). Garde :
> `tests_process_pipeline.ADuplicateStartsWithoutWhatItsProcessesWroteTest`.

### 12.2 Index des utilitaires disponibles

| Fichier | Fonctions clés | Usage |
|---------|---------------|-------|
| `queue_duplication.py` | `release_card_files()` (la card entière) / `release_card_file()` (un champ), `safe_delete_file()`, `duplicate_instance()` | Retirer une card (libère) / relancer (efface l'ancien résultat) / dupliquer |
| `batch_parsers.py` | `extract_batch_file_text()`, `parse_media_list_batch()` | Lecture fichiers batch |
| `batch_views.py` | `make_batch_views()` — les six vues de lot (▶, réglages, 🗑, ⧉, ZIP, état) | Actions de lot (10/10 depuis le 2026-09-23) |
| `media_paths.py` | `upload_to_user_input()`, `upload_to_user_output()`, `UploadToUserPath` | Chemins fichiers |
| `console_utils.py` | `push_console_line()`, `get_console_lines()` | Logs console UI |
| `llm_utils.py` | `get_describer_model()` | Sélection modèle LLM |
| `format_policy.py` | `preferred_format(composition)`, `engine_weight_format()`, `declared_weight_format()`, `conversion_suggestion()` | Format de poids recommandé, DÉRIVÉ du moteur déclaré — plus de politique par catégorie ni par type (2026-11-08, `REMOVAL_LEDGER R229`) |
| `video_utils.py` | Utilitaires vidéo | Traitement vidéo |
| `preview_utils.py` | Socle preview commune : faces Entrée/Comparer/Sortie dérivées des ports, phase « pendant », `register_app_preview()`, pics d'onde partiels | Prévisualisation |
| `source_ingest.py` | `ensure_local_input()` piloté par `WAMA_INGEST` (URL→fichier local) | Ingest média déclaratif |
| `url_ingest.py` | Lecture page web + ingestion URL | Ingest URL |
| `html_render.py` | HTML→PDF (Chromium headless → WeasyPrint) | Export PDF |
| `process_control.py` | `begin_processing()` anti-race + `reconcile_orphaned_running()` (preuve positive de mort) | Cycle de vie tâches |
| `param_schema.py` | `coerce_params()` + schéma de params | Params typés |
| `batch_common.py` | `wrap_in_batch`/`auto_wrap_orphans`/`build_batches_list`/`group_into_batches_by_nature` | Batchs |
| `waveform.py` | `compute_peaks()` (calcul unifié) | Audio |
| `detail_registry.py` / `preview_registry.py` | Adapters inspecteur par app | Volet droit |
| `model_capabilities.py` | Capacités modèle → UI | WamaModelCaps |
| `output_formats.py` | `output_format_params_for_app()` (délègue à converter) | Formats de sortie |
| `notifications.py` | Notifications email par app | Profils |
| `intervals.py` / `feature_flags.py` | Fenêtres temporelles / flags | Divers |

### 12.3 Règle : si c'est commun à ≥2 apps, ça va dans `common/`

Avant d'ajouter une fonction dans `<app>/utils/`, vérifier si elle peut être
utile à d'autres apps. Si oui → `wama/common/utils/<fichier>.py`.

### 12.4 Console Logging — Conventions obligatoires

La console (onglet "Console" de chaque app) est alimentée par **`push_console_line()`**
depuis `wama/common/utils/console_utils.py`. Le widget du base template appelle
**l'endpoint centralisé `common:console`** avec `?app=<nom>` — il ne passe **pas**
par l'endpoint `<app>:console` de l'app.

**Conséquence critique :** si `app=` est absent ou incorrect dans `push_console_line()`,
les messages n'apparaissent pas dans la console de l'app (filtre par app côté serveur).

#### Pattern standard dans `tasks.py` / `workers.py`

> **Dans une tâche d'ÉLÉMENT, ne rien recopier** (ajouté le 2026-10-31, mesuré) : les 10 apps
> passent par le squelette `run_item_task`, dont le contexte fournit **`ctx.console(message,
> level=None)`** — niveau déduit et `app=` posé par la brique (`common/utils/task_skeleton.py:309-320`,
> `app=self.app_id`). Le wrapper `_console` ci-dessous ne vaut plus que HORS squelette (tâche qui
> ne traite pas un élément de file).

```python
# ── Import : EN HAUT DU FICHIER (jamais lazy dans la fonction) ──────────────
from wama.common.utils.console_utils import push_console_line

# ── Wrapper _console : copier ce pattern EXACT ──────────────────────────────
def _console(user_id: int, message: str, level: str = None) -> None:
    try:
        if level is None:
            low = message.lower()
            if any(w in low for w in ('erreur', 'error', 'failed', 'échec')):
                level = 'error'
            elif any(w in low for w in ('warning', 'attention', 'warn')):
                level = 'warning'
            elif 'debug' in low:
                level = 'debug'
            else:
                level = 'info'
        push_console_line(user_id, message, level=level, app='<nom_app>')
    except Exception:
        pass
```

Remplacer `'<nom_app>'` par le nom exact de l'app : `'reader'`, `'transcriber'`,
`'synthesizer'`, `'imager'`, etc.

#### Appels directs (hors wrapper `_console`)

Si une fonction appelle `push_console_line()` directement (sans passer par `_console`),
**toujours** préciser `app=` et `level=` :

```python
# ✅ Correct
push_console_line(user_id, "Enrichissement terminé ✓", app='transcriber')
push_console_line(user_id, f"Erreur : {exc}", app='transcriber', level='error')

# ❌ Incorrect — tombe dans app='system', invisible dans la console de l'app
push_console_line(user_id, "Enrichissement terminé ✓")
```

#### Template — bloc `console_app_name`

Chaque app **doit** déclarer le bloc `console_app_name` dans son template
(généralement dans `<app>/base.html` ou `<app>/index.html`) :

```html
{% block console_app_name %}<nom_app>{% endblock %}
```

Ce bloc est lu par le JS du base template via `data-app-name`, puis transmis
comme `?app=<nom_app>` à l'endpoint `{% url 'common:console' %}`.

#### Niveaux disponibles

| Niveau | Usage |
|--------|-------|
| `'info'` | Messages normaux (démarrage, progression, succès) — visible par tous |
| `'warning'` | Avertissements non bloquants |
| `'error'` | Erreurs et échecs |
| `'debug'` | Détails techniques — visible uniquement par les rôles dev/admin |

#### Conformité par app

| App | Import top-level | `app=` passé | Level auto | Conforme |
|-----|-----------------|-------------|-----------|---------|
| Anonymizer | ✅ | ✅ | ✅ | ✅ |
| Avatarizer | ✅ | ✅ | ✅ | ✅ |
| Composer | ✅ | ✅ | ✅ | ✅ |
| Converter | — (`ctx.console`) | ✅ (par le squelette) | ✅ | ✅ — ligne ajoutée le 2026-10-31 (`converter/tasks.py:115`) |
| Describer | ✅ | ✅ | ✅ | ✅ |
| Enhancer | ✅ | ✅ | ✅ | ✅ |
| Imager | ✅ | ✅ | ✅ | ✅ |
| Reader | ✅ | ✅ | ✅ | ✅ |
| Synthesizer | ✅ | ✅ | ✅ | ✅ |
| Transcriber | ✅ | ✅ | ✅ | ✅ |

### 12.5 Caméra et micro — une seule brique (`WamaCapture`, 2026-10-26)

Toute page qui ouvre la caméra ou le micro passe par `common/js/wama-capture.js`, montée par
`base.html` avant ses consommateurs. Jusque-là quatre sites le faisaient chacun à sa façon et
aucun n'avait le tout : l'écoute de l'assistant (`wama-assistant-listen.js`), l'enregistrement
de la médiathèque (`library-add.js`), les mains (`wama-hands.js`) et le temps réel du Face
Analyzer. Ce que la brique porte, pour tous :
- le **contexte sécurisé** vérifié avant toute demande (https, ou `localhost` —
  `docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md` dit pourquoi le navigateur refuse
  sinon) ; le message cite l'adresse PUBLIQUE de l'instance quand elle est déclarée en https
  (`WAMA_PUBLIC_URL`, lue par `navigation.absolute_url`, donnée par `base.html` à la balise de la
  brique — elle était écrite en dur dans le JS jusqu'à la revérification du 2026-10-26) ;
- un **refus expliqué** par périphérique : autorisation refusée (et où la rendre), aucun
  périphérique (et quoi faire en bureau à distance), périphérique occupé, autre panne ;
- le **périphérique choisi** et son **repli** sur celui par défaut quand il ne répond plus
  (`fallback`), la page en étant prévenue pour oublier son choix ;
- la **liste des périphériques avec leurs noms**, la demande d'autorisation qu'elle exige étant
  REFERMÉE aussitôt (le Face Analyzer ouvrait la caméra deux fois) ;
- ce que la piste a **réellement accordé** (taille, annulation d'écho), le **nom du périphérique ouvert** (2026-10-27 :
  l'écoute de l'assistant le dit — ce n'est pas toujours le micro où l'on parle), le **zoom matériel** ;
- l'**enregistrement** (`MediaRecorder`) et la **permission** lue sans rien demander ;
- les pistes **rendues** à l'arrêt et en quittant la page (`pagehide`).

Ce qu'une page ne fait plus : appeler `getUserMedia`, `enumerateDevices`, `MediaRecorder` ou
`permissions.query` elle-même — `tests_capture.NoDeviceAccessOutsideTheBrickTest` le refuse dans
`wama/`, `wama_lab/` et `wama_data/`. Ce que la brique ne fait pas : traiter le flux (le découpage
de la parole reste à l'écoute, la reconnaissance des gestes aux mains).

Les consommateurs sont rejoués chaque nuit sur les périphériques simulés de Chromium :
`common.capture.ui` (dictée de l'assistant, Speak du transcriber, Face Analyzer — un seul flux
chacun, rendu à l'arrêt ; `wama/common/services/ui_smoke_capture.py`), `<app>.voice_library_pick`
(l'enregistrement de la médiathèque, jusqu'au WAV) et `common.scene.<clé>.ui` (les mains).

---

## 13. Intégration RAG ~~(Planifié)~~

> **État (corrigé le 2026-10-31, mesuré) :** 🔄 la brique existe — **`wama/common/memory/`**
> (`remember` / `recall` / `forget`…, `memory/__init__.py:16-22`, Postgres + pgvector), servie à
> l'assistant (domaines `rag=True`, `common/utils/assistant_skills.py:68-89`). Son branchement dans
> les prompts des APPS est écrit dans la pipeline commune — Hook B, `_rappel_rag` → `memory.recall`
> (`common/utils/prompt_pipeline.py:31-58`, appelé l.239-240) — mais **OPT-IN** (`rag=False` par
> défaut, l.97) et **aucune app ne l'active** (commentaire l.234-235 ; aucun appelant ne passe
> `rag=True` — grep `rag=True` / `rag_k` sur `wama/**/*.py`). Le geste d'une app sera donc de
> passer `rag=True` à la pipeline, **jamais** d'écrire un `rag_utils.py` (il n'existe pas).
> Domicile : `docs/construction/ia/WAMA_MEMORY.md`. L'interface ci-dessous est l'intention de
> 2026-03, remplacée par cette brique. ~~📋 Non implémenté — architecture à définir.~~

**Vision :** Chaque application pourra injecter le contexte du RAG utilisateur dans
ses prompts modèle, pour personnaliser les résultats (vocabulaire métier, préférences,
documents de référence).

**Interface prévue :**

```python
# wama/common/utils/rag_utils.py (à créer)
def get_user_context(user, topic: str = None, max_tokens: int = 500) -> str:
    """Retourne du contexte pertinent depuis le RAG de l'utilisateur."""
    ...
```

**Usage dans une tâche Celery :**

```python
from wama.common.utils.rag_utils import get_user_context

context = get_user_context(item.user, topic='transcription')
prompt = f"Context utilisateur : {context}\n\nDocument : {text}"
```

---

## 14. Sélection de Modèle AI — Règle de Réutilisation VRAM

> ⚠ **MAJ 2026-07-25 — route canonique** : ne PAS réimplémenter `_select_best_backend()` par app
> (pattern ci-dessous = **legacy, à migrer**). L'arbitrage central existe :
> `model_manager/services/model_selector.py::select_model()` (budget VRAM live + `prefer_loaded`
> qui couvre la règle 14.2 ; 2 adopteurs : composer `utils/auto_model.py`, transcriber
> `backends/manager.py`). Pour libérer de la VRAM avant un load :
> `memory_manager.ensure_free_vram()` + déclarer un `register_vram_unloader` dans `apps.py`
> (réf. transcriber). Le §14 reste utile pour comprendre le piège du faux fallback.

### 14.1 Problème : faux fallback lors de la sélection automatique en batch

Lorsqu'une fonction `_select_best_backend()` vérifie la VRAM disponible avant de choisir
un modèle, elle peut tomber dans un piège lors du traitement batch :

1. **Item 1** : modèle lourd (ex. olmOCR ~14 Go) chargé en VRAM → traitement OK
2. **Item 2** : `_select_best_backend()` est rappelé → le modèle occupe maintenant ~14 Go
   → VRAM "libre" = 24 − 14 = 10 Go → sous le seuil → fallback sur un modèle léger
3. Le modèle change entre deux fichiers du même batch → incohérence + rechargement inutile

### 14.2 Règle : si un singleton est déjà en VRAM, le réutiliser

```python
def _select_best_backend() -> str:
    # Règle 1 — singleton déjà chargé : réutiliser sans vérification VRAM.
    # Le modèle occupe déjà la VRAM ; la revérifier produirait un faux fallback.
    if _my_model_singleton is not None and getattr(_my_model_singleton, '_model', None) is not None:
        return 'my_heavy_model'

    # Règle 2 — sinon : vérifier la VRAM disponible normalement.
    # Utiliser nvidia-smi (subprocess) comme source primaire car torch.cuda
    # est souvent non-initialisé dans les workers Celery forkés.
    try:
        import subprocess
        result = subprocess.run(
            ['nvidia-smi', '--query-gpu=memory.free', '--format=csv,noheader,nounits'],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            values = [int(v.strip()) for v in result.stdout.strip().split('\n') if v.strip().isdigit()]
            if values and max(values) / 1024 >= VRAM_THRESHOLD_GB:
                return 'my_heavy_model'
    except Exception:
        pass
    return 'fallback_model'
```

### 14.3 Règle complémentaire : `keep_loaded=True` pour les batches

Quand une app traite plusieurs fichiers d'un même batch avec un modèle lourd,
appeler le backend avec `keep_loaded=True` pour ne pas décharger le modèle
entre deux fichiers :

```python
# Dans la tâche Celery, pour chaque item du batch :
raw_text = _get_singleton_backend().run(
    file_path, ...,
    keep_loaded=True,   # ← ne pas décharger entre les items
)
```

Le singleton est déchargé naturellement par le model_manager ou à la fin du worker.

**Apps conformes :** Reader (olmOCR) ✅

---

## 15. Modèles AI — Voir AGENTS.md

Les règles d'intégration des modèles HuggingFace sont documentées dans `AGENTS.md`
sous la section **"RÈGLE OBLIGATOIRE : AJOUT D'UN NOUVEAU MODÈLE AI"**.

**Rappel mnémotechnique** (celui d'`AGENTS.md`, qui fait foi) :
> **« Le modèle par `cache_dir=`, ses dépendances par le cache partagé — et rien dans l'env. »**
> `settings.py` (une fois, au démarrage) → `model_config.py` → `from_pretrained(cache_dir=…)`

> 🔴 **Corrigé le 2026-10-31** : ce rappel disait encore `settings.py → model_config.py →
> os.environ['HF_HUB_CACHE'] → from transformers import …` — la formule qu'`AGENTS.md` a
> ABANDONNÉE (muter `HF_HUB_CACHE` dans un backend est INTERDIT). Le code la refuse :
> `wama/common/tests/tests_hf_cache_routing.py:66`, `BUDGET_MUTATIONS = 0`.

---

## 15. État de Conformité par Application

> ⚠️ **SOURCE LIVE = `/apps/`** (`app_registry.py::get_conformity_summary()`). Les tables
> figées qui vivaient ici (snapshot 2026-05-16) DÉRIVAIENT massivement (ETA « ❌ toutes »
> alors que les 3 niveaux sont câblés dans les 10 apps ; batch/download_all/tool_api
> contredits par §7.2, §9.9, §9.10, §17.6). Elles ont été SUPPRIMÉES le 2026-07-11 lors de
> l'audit empirique 31 critères (PROJECT_STATUS §31) — la grille `_conv()` du registre a été
> étendue (new_item_card, queue_toolbar, queue_manipulation, anti_race, cycle_button,
> processing_time, status_vocab, toast) et chaque flag re-vérifié avec preuve file:line.
>
> Scores au 2026-07-11 : transcriber 93 · describer 93 · composer 92 · reader 90 ·
> converter 77 · enhancer 70 · synthesizer 70 · anonymizer 61 · imager 60 · avatarizer 55.
> Détail des écarts par app : PROJECT_STATUS §31.2 + commentaires dans `app_registry.py`.

#### Converter — note d'intention (conservée)

> ~~Le Converter est intentionnellement plus léger côté queue (pas de batch model, pas de
> ZIP) car son cas d'usage primaire est la conversion à la demande, souvent inline via
> Filemanager. Si l'usage évolue vers du traitement massif → réévaluer.~~
> **Périmée** (relevé le 2026-10-31) : le converter a un modèle de lot et un ZIP par la fabrique
> commune — `converter/models.py:24` (`ConversionBatch(BatchMixin, QueueOrderMixin, …)`),
> `converter/urls.py:43` (`batch_create`), `:49` (`batch_download`).


### 15.2 Priorités de mise en conformité

**Priorité 1 — Blocages fonctionnels (boutons manquants)** ✅ DONE (Vague 1)
- ~~Anonymizer : ajouter bouton Dupliquer~~ — handler JS ajouté dans `update.js`
- ~~Composer : ajouter bouton Dupliquer + Download All~~ — vues + URLs + templates + JS

**Priorité 2 — ~~UX manquante (drag & drop)~~ ✅ OBSOLÈTE (audit 2026-07-11)**
- Anonymizer/Imager/Composer ont tous une zone drag & drop vérifiée (audit §31).

**Priorité 3 — ~~Feature transversale (ETA)~~ ✅ OBSOLÈTE (audit 2026-07-11)**
- ETA 3 niveaux (card/batch/queue) câblé dans les 10 apps (`wama-eta.js` + `_global_progress.html`).

**Priorité 4 — ~~Uniformisation batch~~ ✅ OBSOLÈTE (audit 2026-07-11)**
- `BatchMixin` (`wama/common/models.py`) adopté par 8 apps ; batch UI conforme (§9.9).
  ~~Restent hors mixin : converter (`ConversionBatch` sans mixin, choix à confirmer) et
  imager (batch propriétaire `parent_generation`, « to be redesigned »).~~ **Soldé** (relevé le
  2026-10-31) : converter et imager sont sur `BatchMixin` (`converter/models.py:24`,
  `imager/models.py:398` ; `parent_generation` retiré le 2026-08-07, `imager/models.py:211`).

**Priorité 5 — Import avancé** ✅ (relevé le 2026-10-31, §8.1)
- ~~Toutes les apps : import dossier récursif~~ — brique `WamaFolderImport`, critère `recursive_import`
- ~~Toutes les apps : intégration FileManager complète~~ — §8.3, importeurs déclarés (`IMPORTERS`)

**Priorité 6 — RAG** ⏳ (relevé le 2026-10-31, §13)
- Après implémentation du RAG utilisateur : injection dans toutes les apps — la brique
  `common/memory` existe et le Hook B de la pipeline de prompts est écrit, mais aucune app ne
  l'active encore (`prompt_pipeline.py:234-235`, opt-in `rag=True`).

---

## 16. Menu d'applications — Header et Page d'Accueil

> **Corrigé le 2026-10-31, mesuré — RIEN À ÉCRIRE dans les gabarits.** Le menu et l'accueil sont
> GÉNÉRÉS : `wama/templates/includes/header.html:20-23` et `home.html:277-281` bouclent sur
> `nav_apps_grouped`, tiré de `app_registry.get_app_groups` (`app_registry.py:1255-1284`) — par
> MONDE (`WORLD_SECTIONS`), puis par CATÉGORIE (`APP_CATEGORIES`), et dans une catégorie dans
> l'ordre des entrées d'`APP_CATALOG` (d'où l'ordre alphabétique de l'étape 17, qui reste la seule
> liste à tenir). L'app paraît dès son entrée `APP_CATALOG` (`world`, `category`) ; une surface
> HORS catalogue (Lab, transversale) se déclare par `app_registry.register_surface(...)` (§0
> étapes 10-11). Les §16.1-16.4 ci-dessous décrivent l'état d'avant la génération (historique) ;
> les gabarits §16.2-16.3 ne sont plus à recopier.

### 16.1 Règle d'ordre

~~Toutes les applications génériques WAMA doivent apparaître :~~
1. Dans le menu déroulant **Applications** du header (`wama/templates/includes/header.html`)
2. Dans la section **WAMA App** de la page d'accueil (`wama/templates/home.html`)

**Ordre alphabétique strict** dans les deux emplacements — **et dans `app_registry.py` (APP_CATALOG)**.

Ordre actuel : Anonymizer → Avatarizer → Composer → **Converter** → Describer → Enhancer → Imager → Reader → Synthesizer → Transcriber

> ~~Règle de vérification : après ajout d'une app, vérifier que les trois listes sont
> cohérentes — `header.html`, `home.html`, et `app_registry.py` — dans le même ordre.~~ — une
> seule liste désormais : `APP_CATALOG` (relevé le 2026-10-31).

### 16.2 Structure d'un item header

```html
<li>
    <a class="dropdown-item d-flex align-items-center {% if '<app>' in request.path %}active{% endif %}"
       href="{% url '<app>:index' %}">
        <i class="fas fa-<icon> text-<color> me-2"></i> <NomApp>
    </a>
</li>
```

### 16.3 Structure d'une card home.html

```html
<!-- NomApp -->
<div class="col-md-6 col-lg-4">
  <div class="card h-100" style="background: #212529; border: 1px solid #495057;">
    <div class="card-body d-flex flex-column">
      <h5 class="card-title text-light">
        <i class="fas fa-<icon> text-<color>"></i> NomApp
      </h5>
      <p class="card-text text-light flex-grow-1">
        Description courte en anglais de ce que fait l'application.
      </p>
      <a href="{% url '<app>:index' %}" class="btn btn-<color> mt-auto">
        <i class="fas fa-arrow-right"></i> Open
      </a>
    </div>
  </div>
</div>
```

### 16.4 Applications WAMA Lab

Les applications expérimentales (`wama_lab/`) sont dans une section séparée **WAMA Lab**
dans home.html et dans un sous-groupe séparé dans le header (après un `<hr>`).
Elles suivent les mêmes règles d'ordre alphabétique dans leur groupe.

---

## 17. API Tool — Accessibilité depuis l'AI Assistant

### 17.1 Principe

Chaque application générique WAMA doit être **contrôlable depuis l'AI assistant** (wama-dev-ai ou Claude)
via des fonctions Python dans `wama/tool_api.py`, exposées en HTTP via `wama/urls.py`.

### 17.2 Fonctions minimum par application

| Fonction | Signature | Description |
|----------|-----------|-------------|
| `add_to_<app>` | `(user, <un argument par port>, [domain], **params) → dict` | Ajoute un élément comme un dépôt sur la card (DÉRIVÉ, voir ci-dessous) |
| `start_<app>` | `(user, item_id=None) → dict` | Lance la tâche Celery (1 item ou tous les PENDING) |
| `get_<app>_status` | `(user) → dict` | Retourne l'état des 10 derniers jobs |

> **Corrigé le 2026-10-31, mesuré** : `start_<app>` et `get_<app>_status` ne s'écrivent PLUS —
> ils sont construits pour chaque entrée DÉCLARÉE de `TRIAD_SPECS` (`wama/tool_api.py:4294`, 10
> apps + `audio_enhancer` ; enregistrés par `_register_triads`, l.4696-4704) ; le lancer est
> celui de la fabrique de l'app (`make_item_views`, §3.2). ~~Seul `add_to_<app>` reste une glu
> d'app (contrat de retour `item_id`).~~ Critères `triad_specs` et `tool_api_item_id`.
>
> ✅ **Plus aucune glu depuis le 2026-11-26 (décision de Fabien : « parfaitement aligné et
> schéma-driven, et s'appliquer automatiquement à toute nouvelle application, y compris
> l'assistant, le Studio »)** : `add_to_<app>` est DÉRIVÉ du dépôt de la card de l'app, pour toute
> app qui déclare sa triade — réelle, jumelle, née d'un manifeste (`tool_api._card_creator`,
> mécanisme `card_creator`). Un argument par PORT de la card (`studio_node_ports`, le contrat du
> Studio : « un port arrive dans l'argument du même nom »), `domain` quand l'app en déclare
> plusieurs, puis les réglages du schéma. L'outil POSTE la vue de dépôt du domaine
> (`served_route(app, 'upload', prefix=…)`) : ce que la card fait à la naissance (lot d'un élément,
> mesures, extraction de l'audio d'une vidéo, provenance), l'outil le fait, et rien d'autre — il ne
> lance rien (`start_<surface>`, le ▶). Ce que l'app doit tenir pour l'avoir :
> - sa vue de dépôt (`upload`, ou ses graphies admises `create` / `generate`, `urls_gen.ROUTE_ALIASES`)
>   lit chaque port sous son id — `media_paths.received_work` (le fichier de travail),
>   `received_port` (un port nommé), `posted_text` (un port texte), chacun avec repli sur des noms
>   HISTORIQUES (`file`, `voice_reference`…). ✅ Depuis le 2026-11-27, les pages postent elles aussi
>   chaque port sous son id — `WamaImport` lit l'id du port de la card (`fileField`), les pages qui
>   câblent leur ajout passent `ports: 'card'` (prouvé au navigateur : 13 gestes des dix apps). Les
>   replis ne restent que pour un script en cache (aucun cache-busting des statiques) et pour les
>   tests qui postent encore `file` : ils se retirent APRÈS une relance, liste qui ne fait que baisser ;
> - elle rend `id` à la racine de sa réponse ;
> - ce que la page décidait côté navigateur se décide dans la vue (le `generation_mode` de l'imager,
>   `_derived_mode` ; la page n'en garde plus de copie depuis le 2026-11-27 : elle poste son domaine,
>   `R252`).
> Mesuré à parité avant/après sur les dix apps (`PROJECT_STATUS §PALIER 2026-11-26`).
>
> **Un port TEXTE qui prend aussi un FICHIER** (son jeton déclare un `accept` : `work_text`, le
> contenu, saisi ou en document — `INPUT_MODEL_MATCHING §6.13`) : l'outil juge chaque valeur
> (`tool_api._text_as_file`, règle accordée avec la session de la table des entrées, 2026-11-26) —
> une adresse http(s) est téléchargée puis postée en fichier (`<port>__designated`) ; un chemin qui
> passe la désignation (`check_designation`) part en fichier ; un fichier EXISTANT que le compte ne
> peut pas recevoir fait REFUSER l'appel avec son motif (`_names_an_existing_file`) ; le reste est du
> texte. Jamais un asset par son NOM sur un port texte : une phrase saisie pourrait tomber sur le nom
> d'un document. La vue lit le fichier par `media_paths.received_content` et le texte par
> `posted_text`.

~~**Exceptions acceptées :**~~ **RETIRÉES le 2026-11-26** (`REMOVAL_LEDGER R250`) : `create_image`,
`compose_music`, `synthesize_text`, `convert_file` et leurs façades `add_to_<app>` n'existent plus ;
le composer et le converter ne lancent plus rien à l'ajout (aucune card ne lance au dépôt).

### 17.3 Contrat des retours

**`add_to_<app>`** → `{"item_id": int, "<id_kwarg de la surface>": int, "surface": str, "domain": str,
"status": str, …ce que la vue de dépôt rend}` ou `{"error": str}` (2026-11-26 : le créateur dérivé
de la card — `surface` est la famille que suivent `start_<surface>` / `get_<surface>_status`)

**`start_<app>`** → `{"task_id": str, "status": "started", "<app>_id": int}` (1 item)
                  ou `{"status": "started", "count": int, "ids": [int, ...]}` (tous)
                  ou `{"error": str}`

**`get_<app>_status`** → `{"jobs": [{"id", "filename", "status", "progress", "result_preview", ...}]}`
                        ou `{"error": str}`

### 17.4 Accès HTTP aux outils — rien à déclarer par app

Un outil du registre est servi par l'API REST v1 sans une ligne de plus : `GET /api/v1/tools/`
(la liste) et `POST /api/v1/tools/run/` (l'exécution, par jeton), comme par le serveur MCP et la
boucle de l'assistant — tous par `execute_tool`, la porte unique (droits, bornes, coercition).
*(2026-12-15, `REMOVAL_LEDGER R298` : ce paragraphe prescrivait trois routes `api/tools/<app>/…`
par app ; trois apps seulement les avaient, aucun code ne les appelait, et elles ne faisaient
qu'appeler `execute_tool` — retirées.)*

### 17.5 Enregistrement dans TOOL_REGISTRY et TOOL_DESCRIPTIONS

Toute nouvelle fonction doit être ajoutée dans `TOOL_REGISTRY` et `TOOL_DESCRIPTIONS`
dans `tool_api.py`, ainsi que dans `TOOL_ICONS` de `common/js/wama-assistant-chat.js` (icône par
défaut 🔧 si absente — corrigé le 2026-10-31 : `TOOL_ICONS` n'est plus dans `home.html`,
`wama-assistant-chat.js:47`). La triade `start_` / `get_…_status` y entre seule (`TRIAD_SPECS`).

### 17.6 État de conformité API

> ⚠ **Table historique (2026-07-25), périmée** (relevé le 2026-10-31) : les colonnes `start_*` et
> `get_*_status` sont désormais construites de `TRIAD_SPECS` pour les 10 apps (« ⚠️ (intégré) »
> du composer et du converter, et le renvoi `tool_api.py:2053-2055` de l'avatarizer, ne valent
> plus) ; la source vivante est le critère `triad_specs` sur `/apps/`. Les noms de la colonne
> `add_to_*` (`compose_music`, `convert_file`, `create_image`, `synthesize_text`) sont RETIRÉS
> depuis le 2026-11-26 (`REMOVAL_LEDGER R250`) : chaque `add_to_<app>` est dérivé de la card
> (constat ajouté le 2026-12-15).

| App | `add_to_*` | `start_*` | `get_*_status` | HTTP views | TOOL_REGISTRY |
|-----|-----------|----------|----------------|------------|---------------|
| Anonymizer | ✅ | ✅ | ✅ | ✅ | ✅ |
| Composer | ⚠️ compose_music | ⚠️ (intégré) | ✅ | — | ✅ |
| Converter | ✅ convert_file | ⚠️ (intégré) | ✅ | ✅ | ✅ (2026-06-02) |
| Describer | ✅ | ✅ | ✅ | — | ✅ |
| Enhancer | ✅ (img+audio) | ✅ | ✅ | — | ✅ |
| Imager | ✅ create_image | ✅ | ✅ | — | ✅ |
| Reader | ✅ | ✅ | ✅ | ✅ | ✅ |
| Synthesizer | ✅ synthesize_text | ✅ | ✅ | — | ✅ |
| Transcriber | ✅ | ✅ | ✅ | — | ✅ |
| **Avatarizer** | ✅ | ✅ | ✅ | — | ✅ (`tool_api.py:2053-2055`, vérifié 2026-07-25) |

---

## 18. Contraste et Lisibilité du Texte (Thème Sombre)

### 18.1 Problème

Bootstrap 5 en thème sombre produit plusieurs classes qui **rendent le texte illisible** :
- `.text-muted` → gris trop foncé sur fond `#212529`
- `.text-white-50` → 50% d'opacité, insuffisant
- `.small` → hérite de la couleur parent, souvent grisée
- Les `<form-label>` et `<small class="form-text">` ont des couleurs insuffisantes par défaut

### 18.2 Solution globale

Le fichier **`staticfiles/common/css/app_modern.css`** (section `=== TEXT VISIBILITY ON DARK BACKGROUND ===`) contient les corrections globales :

```css
/* Toujours lisible sur fond sombre */
.text-muted           { color: #9ca3af !important; }  /* gris moyen, visible */
.text-white-50        { color: rgba(255, 255, 255, 0.7) !important; }  /* 70% au lieu de 50% */
.small                { color: #d1d5db !important; }
.form-label           { color: #e5e7eb !important; }
small.form-text       { color: #9ca3af !important; }
```

Ces règles s'appliquent automatiquement à toutes les templates via `base.html`.

### 18.3 Règles à respecter dans les templates

| Contexte | ✅ Utiliser | ❌ Éviter |
|----------|-----------|---------|
| Texte principal | `text-light` ou `text-white` | `text-muted` seul (lisible grâce au CSS global, mais peu contrasté) |
| Labels de formulaires | `fw-bold text-light` | `text-secondary` |
| Texte secondaire (méta, hints) | `text-white-50` (→ 70% via CSS) ou `text-muted` (→ #9ca3af) | couleur inline `color:#6c757d` |
| Icônes colorées | Classes Bootstrap `text-success`, `text-info`… | `opacity-50` sur icônes d'info |
| Badges | `bg-secondary` avec texte blanc | badge sans texte explicite |
| Code inline | `<code>` dans `bg-dark` → visible par défaut | `<pre>` sans `bg-dark` |

### 18.4 Ne pas reproduire ces antipatterns

```html
<!-- ❌ text-muted dans un contexte sombre sans surcharge CSS -->
<small class="text-muted" style="color:#6c757d">Texte invisible</small>

<!-- ❌ opacité partielle sur texte informatif -->
<span style="opacity:0.4">Aide contextuelle</span>

<!-- ❌ text-secondary sur fond sombre (trop peu contrasté) -->
<p class="text-secondary">Description…</p>

<!-- ✅ Correct -->
<small class="text-muted">Texte (→ #9ca3af via app_modern.css)</small>
<span class="text-white-50">Métadonnée (→ 70% via app_modern.css)</span>
<p class="text-light">Contenu principal</p>
```

### 18.5 Chemin du fichier CSS à modifier

Si un composant spécifique a un problème de contraste non résolu par les règles globales,
ajouter une règle ciblée dans `staticfiles/common/css/app_modern.css` (et la source originale
dans `wama/common/static/common/css/app_modern.css` si elle existe).

---

## §19 — Volet droit : zone d'import + paramètres (Option 2)

> ⛔ **RÈGLES OBSOLÈTES — décision du 2026-07-25** (bandeau posé le 2026-10-31) : la drop zone du
> volet droit NE DOIT PLUS EXISTER (cf. « Conformité par app » plus bas) ; l'import passe par la
> card d'entrée commune de la file. Les règles « masquer `#preview-section` » et « zone de dépôt
> en tête » ci-dessous ne sont plus à appliquer (le dernier exemplaire, celui du Reader, est
> retiré le 2026-09-30). La section reste comme trace historique.

### Principe

Le volet droit du panneau `base.html` contient trois sections :
`Preview (aperçu)` | `Settings (paramètres)` | `Actions (boutons globaux)`

**Pour les apps avec file d'attente**, la section Aperçu est inutile (l'aperçu est intégré dans chaque card). Elle doit être **masquée** et remplacée par une **zone de dépôt** en tête de la section Paramètres.

Résultat : le volet droit devient **Import + Paramètres + Actions**, toujours visible, sans scroll de la file d'attente.

### Règles

| Règle | Détail |
|---|---|
| Masquer `#preview-section` | `#preview-section { display: none !important; }` dans le block `extra_css` de l'app |
| Zone de dépôt en tête | Premier élément dans `app_right_panel_settings`, avant les selects |
| Animation : `transform: scale()` | **Jamais** `border-width` ou `padding` — évite le reflow et le scrollbar horizontal |
| Class CSS `dragover` | Gérer via `classList.add/remove('dragover')` dans dragover/dragleave/drop |
| Contenu principal = file uniquement | Plus de drop zone dans le `queue_content` — juste `#queueContainer` |
| `overflow-x: hidden` | Sur le container principal pour prévenir tout débordement |

### HTML du drop zone (volet droit)

```html
{% block app_right_panel_settings %}
<!-- Zone d'import -->
<div id="dropZone" class="reader-drop-zone mb-3">
    <i class="fas fa-file-arrow-up fa-lg text-secondary mb-1"></i>
    <p class="mb-0 small text-secondary">Glissez ici ou cliquez</p>
    <small class="text-muted">PDF · JPG · PNG…</small>
    <input type="file" id="fileInput" multiple accept="..." style="display:none">
</div>
<hr class="border-secondary my-2">
<!-- Paramètres habituels -->
...
{% endblock %}
```

### CSS du drop zone

```css
.reader-drop-zone {                          /* ou <app>-drop-zone */
    border: 2px dashed #495057;
    border-radius: 8px;
    padding: 1rem;
    text-align: center;
    cursor: pointer;
    transition: border-color .2s, background .2s, transform .15s;
    background: rgba(255,255,255,.02);
}
.reader-drop-zone.dragover {
    border-color: #0dcaf0;
    background: rgba(13,202,240,.06);
    transform: scale(1.02);          /* ← transform, pas border/padding */
}
```

### Import depuis le filemanager (menu contextuel)

Le filemanager dispose d'un menu contextuel "Envoyer vers…". Depuis le 2026-09-14 c'est le menu
COMMUN de WAMA (`WamaCardMenu`, `wama-card-menu.js`) — plus le `vakata-context` de jsTree : l'arbre
n'a plus de plugin `contextmenu`, `filemanager.js:bindContextMenu` ouvre la brique au clic droit
(sur l'ancre ET sur la ligne `wholerow`), et le sous-menu s'ouvre en cascade, au survol.
Après import réussi, `filemanager.js` dispatche :

```javascript
document.dispatchEvent(new CustomEvent('wama:fileimported', { detail: result }));
// result : { imported, app, id, filename, path }
```

Chaque app **doit écouter** cet événement sur `document` pour mettre à jour sa file sans rechargement :

```javascript
document.addEventListener('wama:fileimported', e => {
    const result = e.detail;
    if (result && result.app === 'reader' && result.id) {
        fetch(urlFor('progress', result.id))
            .then(r => r.json())
            .then(item => upsertCard(item));
    }
});
```

### Extensions acceptées par app (pour le submenu "Envoyer vers…")

| App | Extensions |
|---|---|
| reader | pdf, jpg, jpeg, png, tiff, tif, webp, bmp |
| anonymizer | mp4, webm, mkv, avi, mov, jpg, jpeg, png, webp, gif, bmp |
| transcriber | mp3, wav, flac, ogg, m4a, aac, opus, wma, mp4, webm, mkv, avi, mov |
| describer | jpg, jpeg, png, webp, gif, bmp, mp4, webm, mov, avi, mkv |
| enhancer | images + vidéos + audio |
| synthesizer | txt, csv |

### Conformité par app

> ⚠ **DÉCISION 2026-07-25 (Fabien) : la drop zone du volet droit NE DOIT PLUS EXISTER.** Elle est
> remplacée par la **preview à cycle avant/pendant/après** (brique `preview_utils` — la face
> « Entrée » couvre le besoin). Les « ❌ à faire » historiques de cette colonne sont donc SANS
> OBJET ; ne pas ajouter de drop zone au volet dans les nouvelles apps, et retirer celle du Reader
> lors de son prochain passage.

| App | ~~Drop zone volet droit~~ (supprimée du cahier des charges) | Menu "Envoyer vers…" | Event `wama:fileimported` |
|---|---|---|---|
| Reader | ✅ retirée le 2026-09-30 (`reader/index.html:11`, relevé le 2026-10-31) | ✅ | ✅ |
| Anonymizer | sans objet | ✅ (existant) | ✅ (`right_panel.js`) |
| Transcriber | sans objet | ✅ (existant) | ✅ (`index.js`) |
| Describer | sans objet | ✅ (existant) | ✅ (`index.js`) |
| Enhancer | sans objet | ✅ (existant) | ✅ (`index.js`) |
| Synthesizer | sans objet | ✅ (existant) | ✅ (`index.js`) |

> MAJ 2026-07-25 : colonne Event vérifiée par grep `wama:fileimported` (listeners présents dans les
> 5 apps + converter/reader) — cohérent avec §8.3 « TOUTES les apps ».

---

## §20 — Modals Bootstrap : Placement DOM, Stacking Context et Z-Index

### 20.1 Problème — La modal grisée / inutilisable

Une modal Bootstrap apparaît **grisée, figée ou inatteignable** quand elle est rendue
à l'intérieur d'un élément qui crée un **stacking context** (contexte d'empilement CSS).
Dans ce cas, le backdrop `.modal-backdrop` (z-index 1040) et la boîte `.modal`
(z-index 1050) sont confinés dans ce contexte d'empilement et ne peuvent plus
se superposer au reste de la page.

### 20.2 Déclencheurs d'un stacking context

Un élément crée automatiquement un nouveau stacking context si l'une des propriétés
CSS suivantes lui est appliquée :

| Propriété CSS | Exemple |
|---------------|---------|
| `transform` ≠ `none` | `transform: scale(1.02)` sur hover d'une card |
| `filter` ≠ `none` | `filter: drop-shadow(…)` ou `filter: blur(…)` |
| `opacity` < `1` | `opacity: 0.95` |
| `will-change: transform\|opacity` | optimisation GPU mal placée |
| `isolation: isolate` | isolation explicite |
| `contain: paint\|layout\|strict\|content` | containment CSS |
| `position: fixed` ou `position: sticky` | (crée toujours un stacking context) |
| `mix-blend-mode` ≠ `normal` | |

**Symptôme diagnostique** :
```javascript
// Dans la console DevTools — renvoie body si OK, un div sinon ❌
document.querySelector('#monModal').offsetParent
// OU vérifier visuellement dans l'arbre DOM :
// la modal doit être enfant direct de <body>, pas imbriquée
```

### 20.3 Règle obligatoire — Placement dans le DOM

```
✅ OBLIGATOIRE : toutes les modals doivent être placées dans le bloc
   {% block extra_modals %} défini dans app_modern_base.html.
   Ce bloc est rendu juste avant </body>, garantissant qu'aucun ancêtre
   ne crée de stacking context parasite.
```

```html
{# Correctement placé — en dehors de tout contexte d'empilement #}
{% block extra_modals %}
<div class="modal fade" id="maModal" tabindex="-1" aria-hidden="true">
  …
</div>
{% endblock %}
```

```html
{# ❌ INTERDIT — modal imbriquée dans une card avec transform hover #}
<div class="card" style="transition: transform .2s">
  <div class="modal fade" id="maModal">…</div>   {# invisible derrière le backdrop #}
</div>
```

### 20.4 Z-Index de référence Bootstrap 5

| Composant | Z-Index | Fichier source |
|-----------|---------|----------------|
| `.modal-backdrop` | 1040 | Bootstrap vars |
| `.modal` | 1050 | Bootstrap vars |
| `.popover` | 1070 | Bootstrap vars |
| `.tooltip` | 1080 | Bootstrap vars |
| `.toast` (WAMA) | 9999 | `app_modern.css` |

Ne jamais attribuer `z-index` > 1040 à un élément de mise en page (header, sidebar,
volet droit) sauf cas justifié documenté, sous peine de masquer les modals.

### 20.5 Antipatterns courants et corrections

```css
/* ❌ Transform hover sur une card contenant une modal */
.synthesis-card:hover { transform: translateY(-2px); }  /* crée un stacking context */

/* ✅ Correction : déplacer la modal hors de la card + utiliser box-shadow à la place */
.synthesis-card:hover { box-shadow: 0 4px 12px rgba(0,0,0,.4); }
```

```html
<!-- ❌ Modal déclenchée depuis un bouton dans une card avec filter -->
<div style="filter: drop-shadow(0 2px 4px #000)">
  <button data-bs-toggle="modal" data-bs-target="#monModal">Ouvrir</button>
  <div class="modal" id="monModal">…</div>   {# piégée dans le stacking context du filter #}
</div>

<!-- ✅ Correction : modal déplacée dans {% block extra_modals %} -->
<div style="filter: drop-shadow(0 2px 4px #000)">
  <button data-bs-toggle="modal" data-bs-target="#monModal">Ouvrir</button>
  {# PAS de modal ici #}
</div>
{% block extra_modals %}
<div class="modal" id="monModal">…</div>   {# rendu avant </body>, stacking context racine #}
{% endblock %}
```

### 20.6 Vérification en revue de code (Annexe A §18)

Avant de fusionner une PR contenant une modal :
1. La modal est-elle dans `{% block extra_modals %}` ?
2. Aucun ancêtre dans le DOM n'a `transform`, `filter`, `opacity < 1`, `will-change`, `isolation` ?
3. Le `z-index` de l'élément déclencheur n'excède pas 1039 ?
4. Le test `document.querySelector('#monModal').offsetParent === document.body` passe ?

---

## §21 — Boutons d'action globaux : Standards de couleur et libellés

### 21.1 Boutons d'action globaux ~~(panneau droit — `app_right_panel_actions`)~~

> 🔴 **Corrigé le 2026-10-31, mesuré — RIEN À ÉCRIRE.** Aucun gabarit d'app n'a plus
> `id="startAllBtn"` / `downloadAllBtn` / `clearAllBtn` (grep `wama/`, 0 fichier). Les actions de
> FILE vivent dans la **barre de file commune** (§9.7) : `common/_queue.html:45` inclut
> `common/_queue_toolbar.html` avec les ids `<queue_id>-start-all` / `-clear-all` /
> `-download-all`, boutons rendus par `common/_queue_actions.html` — libellés **« Lancer la
> file »**, **« Effacer la file »** (depuis le 2026-10-30, ex-« Démarrer tout » / « Tout effacer »,
> l.21-22, 75-104) et « Télécharger tout » (l.93) ; critère `queue_actions_common`. Le bloc
> `app_right_panel_actions` porte désormais les actions de l'ÉLÉMENT sélectionné
> (`common/_inspector_actions.html`, ex. `transcriber/index.html:59-62`). Le tableau et le markup
> ci-dessous sont l'état d'avant la barre commune ; les **couleurs** (rationale) restent valables.

~~Ordre et style obligatoires :~~

| Position | Bouton | Style Bootstrap | id | Notes |
|----------|--------|-----------------|----|-------|
| 1 | **Démarrer** | `btn-success` | `startAllBtn` | Lance tous les items PENDING |
| 2 | **Télécharger tout** | `btn-info` | `downloadAllBtn` | Télécharge tous les résultats (ZIP) |
| 3 | **Tout effacer** | `btn-outline-danger` | `clearAllBtn` | Fond transparent, texte/bord rouge |

```html
{% block app_right_panel_actions %}
<div class="d-grid gap-2">
    <button class="btn btn-success btn-sm" id="startAllBtn">
        <i class="fas fa-play"></i> Démarrer
    </button>
    <button class="btn btn-info btn-sm" id="downloadAllBtn" disabled>
        <i class="fas fa-download"></i> Télécharger tout
    </button>
    <button class="btn btn-outline-danger btn-sm" id="clearAllBtn">
        <i class="fas fa-trash"></i> Tout effacer
    </button>
</div>
{% endblock %}
```

**Rationale des couleurs :**
- `btn-success` (vert plein) → action positive principale, visible, rassurant
- `btn-info` (cyan plein) → récupération passive d'un résultat, secondaire
- `btn-outline-danger` (rouge contour, fond transparent) → action destructive irréversible — le fond transparent signale visuellement que ce bouton est "plus dangereux" que les autres et mérite une attention particulière

### 21.2 Bouton Réinitialiser (bas de `app_right_panel_settings`)

Doit être le **dernier élément** dans `{% block app_right_panel_settings %}`, après un `<hr>` :

```html
<!-- Dernier élément dans app_right_panel_settings -->
<hr class="border-secondary my-2">
<button class="btn btn-outline-secondary btn-sm w-100" id="resetOptions">
    <i class="fas fa-undo"></i> Réinitialiser
</button>
```

**Style :** `btn-outline-secondary` (gris contour) — action non-destructive mais à utiliser avec intention. Le fond transparent ne charge pas visuellement le panneau.

**Comportement JS :** *(⚠ relevé le 2026-10-31 : l'étape 2 « effacer le localStorage » suit
l'ancienne persistance — les réglages du volet sont en base, brique `user_settings`, §10.2.)*
```javascript
document.getElementById('resetOptions')?.addEventListener('click', () => {
    // 1. Remettre chaque champ à sa valeur par défaut
    document.getElementById('myModelSelect').value = 'default_model';
    document.getElementById('myLanguageSelect').value = 'fr';
    // … autres champs …
    // 2. Effacer le localStorage pour ces clés
    ['myapp_setting_myModelSelect', 'myapp_setting_myLanguageSelect'].forEach(
        k => localStorage.removeItem(k)
    );
});
```

### 21.3 Boutons d'action individuels (card item — §6.1)

Pas de changement par rapport à §6.1. Les boutons globaux ne remplacent pas les boutons de card.

### 21.4 Table de conformité — Boutons globaux

> ⚠ **Table historique** (relevé le 2026-10-31) : les trois boutons globaux sont rendus par la
> barre de file commune dans les 10 apps (§21.1) ; la source vivante est le critère
> `queue_actions_common` sur `/apps/`.

| App | Démarrer | Télécharger tout | Tout effacer | Bouton Réinitialiser | Barre détection batch |
|-----|----------|-----------------|-------------|----------------------|-----------------------|
| Synthesizer | ✅ btn-success | ✅ btn-info | ✅ btn-outline-danger | ✅ | ✅ |
| Describer | ✅ | ✅ | ✅ | ✅ | ✅ |
| Transcriber | ✅ | ✅ | ✅ | ✅ | ✅ |
| Enhancer | ✅ | ✅ | ✅ | ✅ | ✅ |
| Reader | ✅ | ✅ | ✅ | ✅ | ✅ |
| Anonymizer | ✅ | ✅ | ✅ | ✅ | N/A |
| Imager | ✅ | ✅ | ✅ | ✅ | N/A (génération) |
| Composer | ✅ | ✅ | ✅ | ✅ | ✅ |

---

## 22. Volet droit — inspecteur auto-généré depuis les métadonnées

> **Principe directeur WAMA** : le volet droit `#wama-right-panel` (global, défini dans `base.html`,
> jamais ré-implémenté par app) **s'auto-complète à partir des descriptions/métadonnées de l'élément
> sélectionné** (app, modèle, item de file…). Le rendu est **générique et homogène** entre apps ;
> seule la *spécificité* (quels champs afficher, quelles actions) est déclarée — a minima — par l'app.

### 22.0 Modèle de sélection (commun à toutes les files)

Le contenu du volet droit suit la sélection dans la file (géré par `WamaInspector`) :

| Sélection | Volet affiche | Mécanisme |
|-----------|---------------|-----------|
| **Aucune** | Paramètres **généraux de la file** (défauts) | `deselect()` restaure les defaults |
| **Card d'un élément** | Infos/paramètres **de cet élément** | `selectItem(id)` |
| **En-tête d'un batch** | Infos/paramètres **du batch** | `selectBatch(id)` |

Rappel du modèle de file **universel** (cf. mémoire « Synthesizer — Unified batch model », à généraliser) :
1 fichier = **batch unitaire** (rendu comme un élément seul) ; multi-fichiers ou fichier-batch =
**batch multi-éléments**.

### 22.1 Deux usages du volet — ne pas confondre

- **Lecture seule (catalogues)** → `WamaDetails` (ci-dessous). Ex. **model_manager**, **`/apps/`**.
  Affiche des métadonnées descriptives ; pas de formulaire.
- **Éditable (files d'apps généralistes)** → formulaire de réglages à 3 niveaux (Volet=défauts /
  Item / Batch) via `panel.read`/`panel.apply` + `saveItem`/`saveBatch`/`saveGlobal` de `WamaInspector`
  (voir **§10**). C'est un **formulaire**, pas du rendu autofill.

> ⚠️ **Mécanismes concurrents à consolider — TÂCHE 1 (2026-07-01).** Deux voies de génération d'UI
> coexistent aujourd'hui : la **référence Transcriber** génère **volet ET modale** via
> `WamaParams.render` (context `panel`/`item`, source unique `params.py`) ; d'autres apps (synthesizer,
> avatarizer, composer, enhancer) utilisent `WamaInspector.initFromSchema` pour le volet + une modale
> **hand-built** (enhancer : modale portée sur `WamaParams` le 2026-07-01). Idem capacités→UI :
> `WamaModelCaps` (synthesizer) vs `show_if` **hardcodé** (anti-pattern). **Avant d'uniformiser d'autres
> apps**, consulter l'inventaire de convergence — PRODUIT puis consolidé dans
> `WAMA_APP_GENERATION_ROUTE.md` (source archivée `docs/construction/archive/UI_MECHANISMS_CONSOLIDATION.md` ;
> spec : `memory/project_ui_mechanisms_consolidation.md`, suivi `PROJECT_STATUS.md §20`). Le registre de modèles,
> lui, est **déjà unique** (`ModelRegistry`+`ModelInfo`+`capabilities`). Contraintes : route existante,
> **zéro réinvention, zéro hardcoding**.

Les deux **coexistent** : un inspecteur d'app peut afficher un en-tête descriptif (autofill) **au-dessus**
du formulaire de réglages. `WamaDetails` ne remplace jamais le formulaire éditable.

### ❌ Interdit

- Créer un drawer/aside « inspecteur » propre à une app. Le volet droit existe déjà (`base.html`,
  sections `right_panel_media`/`right_panel_settings`/`right_panel_actions`) — passer par
  **`WamaInspector`/`WamaDetails`**. (L'API héritée `WAMA_RIGHT_PANEL`, 0 appelant, est retirée
  depuis le 2026-10-20 — `REMOVAL_LEDGER R31`.)
- Écrire à la main le HTML détaillé de chaque champ (couplage, divergence entre apps).

### ✅ Pattern obligatoire

1. **Sélection** : `wama-inspector.js` (`WamaInspector.init`) gère clic carte → highlight + banner.
2. **Rendu** : `wama-inspector-autofill.js` (`WamaDetails`) génère le contenu depuis un **schéma
   déclaratif** + la source de données de l'élément (`to_dict()` du modèle, entrée `APP_CATALOG`, …).

```js
// Détail (section Paramètres) — schéma déclaratif
const DETAIL = [
  { badges: d => [...] },
  { description: d => d.description || d.description_short },
  { section: 'Ressources', rows: [ { k:'VRAM', field:'vram_gb', suffix:' Go' } ] },
  { section: 'Capacités', kv: 'capabilities' },        // dict -> lignes k/v
  { section: 'Chemin local', code: 'local_path' },
];
// Actions (section Actions) — liens/boutons, when/href/onClick/expand
const ACTIONS = [
  { label:'Voir sur la plateforme', icon:'fas fa-external-link-alt', when:d=>!!d.platform_url, href:d=>d.platform_url },
  { expand: d => (d.can_convert_to||[]).map(f => ({ label:f, onClick:dd=>convert(dd.id,f) })) },
];

WamaInspector.init({ cardSelector:'.model-item', highlightClass:'…',
  renderItemActions(host, card) {
    const data = lookup(card.dataset.id);
    host.innerHTML = WamaDetails.renderSections(data, DETAIL);
    const a = WamaDetails.renderActions(data, ACTIONS);
    actionsHost.innerHTML = a.html; a.wire(actionsHost);
  }});
```

Toute valeur vide masque sa ligne (et sa section si toutes vides). Charger les deux scripts + le CSS
`common/css/wama-inspector-autofill.css` AVANT le JS de l'app. Référence : **model_manager** (premier
consommateur). Détails brique : `WAMA_APP_GENERATION_ROUTE.md` (ex-`COMMON_REFACTORING.md`, archivé `docs/construction/archive/`).

### Conséquence pour la création d'app

La **richesse du volet droit dépend de la qualité des métadonnées** de l'élément (description longue,
`extra_info`, capacités). Soigner ces champs à la source (catalogue d'app, `model_config.py`,
`to_dict()`) est ce qui « remplit » l'inspecteur — pas du HTML par app. C'est l'application directe de
la philosophie *métadonnée-driven* (voir `AGENTS.md` § Philosophie générale).

---

## 23. Écrans tactiles — WAMA au doigt (2026-10-12 et 16, `ROADMAP §27` étapes 1 à 3)

> Toute page de tout monde passe par `base.html`, qui monte `common/css/wama-touch.css` **en
> dernier** : une app n'a rien à écrire pour être utilisable au doigt. Ce paragraphe dit ce
> qu'elle ne doit PAS défaire. Garde : `wama/common/tests/tests_touch.py`.

**Un seul critère tactile : `@media (pointer: coarse)`** — le pointeur PRINCIPAL est un doigt.
Le même pour le repli des volets, l'explorateur (variante `large` de jsTree) et toute brique qui
s'adapte. `(hover: none)`, `any-pointer`, `any-hover` sont refusés : sur un même appareil, une
partie de l'interface basculerait et pas l'autre. Un portable tactile piloté à la souris garde
l'interface dense.

**Deux tailles** (variables de `:root`) — et ce sont des PLANCHERS (`min-height`, `min-width`) :

| variable | valeur | pour | référence |
|---|---|---|---|
| `--wama-touch-target` | 44 px | boutons, onglets, menus, titres repliables (`summary`), `[role=button]`, listes déroulantes, champs | WCAG 2.5.5, iPadOS |
| `--wama-touch-min` | 24 px | cases, interrupteurs, curseurs, ports et croix des briques compactes | WCAG 2.5.8 (AA) |

Une brique compacte qui a besoin d'une forme propre au doigt l'écrit **chez elle**, sur le même
critère et avec ces variables (process des cards v3, lecteur audio, saisie de l'assistant, ports
du studio, croix des pastilles de fichiers) — jamais la règle commune ne nomme une classe d'app.

**Révélé au survol : la convention.** Un doigt ne survole pas : une action qui n'apparaît qu'au
survol de son hôte N'EXISTE PAS au doigt (relevé du 2026-10-10 : actions des cartes de la
médiathèque, import d'un résultat de recherche, plein écran de l'aperçu).

```html
<div class="ma-carte wama-reveal-host">            <!-- l'hôte -->
  <div class="mes-actions wama-reveal">…</div>     <!-- montré au survol, au clavier, toujours au doigt -->
</div>
```

- ❌ `.ma-carte:hover .mes-actions { opacity: 1; }` — refusé par la garde, qui balaie le dépôt.
- Un délai d'apparition se pose sur l'hôte : `--wama-reveal-delay: .12s` (frontière des volets).
- Ce qui **cède la place** à l'action révélée (un indicateur au même endroit) porte
  `wama-reveal-hide` : visible au repos, effacé au survol et au clavier, jamais montré au doigt
  (la pastille « non lue » sous les outils des notifications, 2026-10-16). Un second critère
  tactile — `(hover: none)`, que le panneau de la cloche avait posé le 13/10 — est refusé aussi.
- Un **décor** de l'élément survolé lui-même (`:hover::after`, une bordure, une ombre) n'est pas
  une action cachée et reste libre ; au doigt, s'il porte une information, le montrer
  (« 🃏 toucher pour désempiler », `wama-inspector.css`).

**La PLACE se décide à la largeur, pas au pointeur** (étape 2, 2026-10-12). Le pointeur dit la
taille des cibles ; la largeur dit combien de colonnes tiennent — une fenêtre étroite à la souris
a le même problème qu'une tablette en portrait. Sous le `lg` de Bootstrap, `WamaPanels` passe en
contexte étroit (classe `wama-narrow` sur `<body>`) : volets repliés d'office, un seul ouvert,
mémoire à part (`WAMA_VOLETS §9.5`). Ce qu'une page ne doit pas défaire :
- ne pas poser ses propres seuils pour les volets ni lire `localStorage` à leur place — l'état
  est `WamaPanels.isCollapsed(côté)` / `isNarrow()`, et l'événement `wama:panels` ;
- une barre fixe calée sur les volets lit `--wama-left-gutter` / `--wama-right-gutter`
  (`tests_panel_toggle` refuse la largeur brute) ;
- un libellé ajouté à la barre du haut porte `wama-header-label` : il s'effacera derrière son
  icône quand la barre manque de place, et l'élément garde un `title`.

**Ce que les étapes 1 et 2 ne couvrent pas** (`ROADMAP §27`) : les gestes de glisser, défiler,
pincer (étape 3), et les boutons-icônes qui ne s'expliquent que par leur infobulle (`title`),
invisible au doigt. *(Couverts par l'étape 3 ci-dessous.)*

**Les GESTES passent par une brique** (étape 3, 2026-10-16) : `common/js/wama-gestures.js`
(`WamaGestures`), montée par `base.html` avant les scripts des pages. Ce qu'une page fait, selon
ce qu'elle porte :
- **un glisser-déposer** (réordonner, déposer sur une cible) : le glisser HTML5 ordinaire —
  `draggable="true"`, `dragstart` / `dragover` (qui `preventDefault` pour accepter) / `drop` /
  `dragend`. **Rien d'autre** : au doigt, la brique traduit l'appui long puis le glisser en ces
  mêmes événements, avec un `dataTransfer` réel. La file, la palette du studio et l'ordre des
  segments du transcriber n'ont aucune ligne tactile ;
- **une surface qui dessine elle-même** (canvas, onde, carte) : `WamaGestures.track(el, {start,
  move, end, pinch})` — seuil entre clic et glisser, boutons de souris filtrés, pincement à deux
  doigts. La surface ne fait plus défiler la page sous le doigt (`touch-action: none`, ou
  `'pan-y'` pour la laisser défiler verticalement par-dessus). `WamaGestures.isTouch(ev)` pour
  agrandir une zone de saisie au doigt (bornes de l'onde : 16 px contre 6) ;
- **un menu au clic droit** : un `contextmenu` qui `preventDefault` — l'appui long l'émet au doigt,
  y compris sur l'iPad, qui n'en émet pas ;
- **une commande-icône** : un `title` explicite — l'appui long le montre, sans déclencher la
  commande. Un `title` qui redit le texte visible (les entrées de l'arbre, pour leurs noms
  tronqués) n'explique rien : l'appui long y ouvre le menu.
Ce qu'une page ne doit pas faire : écrire ses propres `touchstart`/`touchmove` pour un geste que
la brique porte (`tests_gestures` le refuse sur les sites adoptants), ou un
`mousedown`/`mousemove`/`mouseup` pour suivre un glisser — il ne marcherait pas au doigt. Une zone
qui doit garder l'appui long natif (rare : les champs de saisie le gardent déjà) pose
`data-wama-gestures="off"`.
Une page **autonome**, rendue sans `base.html`, monte elle-même `common/js/wama-gestures.js` (avant
son script) et `common/css/wama-touch.css` : c'est le cas de la présentation, dont la loupe de la
roadmap glisse et pince par `WamaGestures.track` (2026-11-03, rattrapé à la revérification — elle
avait d'abord ses propres Pointer Events ; garde `tests_gestures.PagesAdoptTheBrickTest`).

---

## Annexe A — Passage rapide en revue (wama-dev-ai)

Lors d'un audit d'une app, vérifier dans l'ordre (items 8, 9, 11, 12, 13, 15, 16, 20 mis à jour le
2026-10-31 sur le code — cf. les sections renvoyées) :

```
1. urls.py       → présence des 15+ URL patterns standard ?
2. models.py     → champs status/task_id/progress/error_message présents ?
3. views.py      → select_for_update() dans start() ?
4. views.py      → release_card_files() dans delete() / clear_all() ? (safe_delete_file : relance seule)
5. views.py      → duplicate_instance() dans duplicate() ?
6. templates/    → _item_card.html existe ?
7. templates/    → index.html inclut _item_card.html ?
8. JS            → aucun buildCard() : la card est redemandée au serveur (WamaApp.fetchCard, route card_html, §5.2) ?
9. JS            → aucune persistance localStorage des réglages : brique user_settings (§10.2) ?
10. JS           → polling stopPolling() après DONE/ERROR ?
11. ~~header.html  → app présente en ordre alphabétique ?~~ — menu GÉNÉRÉ (§16) : entrée APP_CATALOG en ordre alphabétique
12. ~~home.html    → card présente en ordre alphabétique ?~~ — accueil GÉNÉRÉ (§16)
13. tool_api.py  → add_to_* présent ; start_* / get_*_status = entrée TRIAD_SPECS (§17.2) ?
14. ~~urls.py      → routes api/tools/<app>/ enregistrées ?~~ — retiré (§17.4, R298) : l'API v1 sert tout outil du registre
15. wama-assistant-chat.js → TOOL_ICONS mis à jour (icône par défaut 🔧 sinon) ?
16. ~~right panel  → #preview-section masqué + drop zone en tête des paramètres ?~~ — obsolète (décision 2026-07-25, §19)
17. JS           → event wama:fileimported écouté sur document ?
18. modals       → dans {% block extra_modals %}, aucun ancêtre avec transform/filter/opacity<1 ?
19. download     → multi-format via split button dropdown si ≥ 2 formats (§6.3) ?
20. global btns  → barre de file commune (`_queue.html`) : Lancer la file (btn-success) | Télécharger tout (btn-info) | Effacer la file (btn-outline-danger) — rien d'écrit dans l'app (§21.1) ?
21. reset btn    → btn-outline-secondary, id="resetOptions", dernier élément de app_right_panel_settings ?
22. batch bar    → "Ajouter" (btn-outline-primary) | "Démarrer (N)" (btn-success) — pas de btn-primary ?
```

## Annexe B — Commandes utiles

```bash
# Créer une migration pour une nouvelle app
python manage.py makemigrations <app>
python manage.py migrate <app>

# Copier les static files après modif JS/CSS
cp -r wama/<app>/static/<app>/ staticfiles/<app>/

# Vérifier les URLs d'une app
python manage.py show_urls | grep <app>

# Lancer les tâches Celery pour une app
celery -A wama worker -Q wama.<app>.tasks.* --loglevel=info
```
