---
name: route-modele
description: Mener un modèle AI jusqu'à ce qu'il SERVE dans une app, par la route de WAMA et elle seule — poids, manifeste (anatomie et moteur), librairie du moteur, backend, essai, app — que la demande vienne du bouton « Installer » d'une card, de l'assistant ou d'une session de développement. Utiliser quand un modèle est « installé mais pas utilisable », quand l'utilisateur dit « installe ce modèle », « intègre ce modèle », « il n'apparaît pas dans l'app », « sans backend installé », « le rôle backend a échoué », ou avant d'écrire à la main quoi que ce soit qu'un rôle propose.
---

# /route-modele — un modèle, de la prospection à l'app

> ⚠ CANDIDAT (n=1, 2026-12-03) — distillé d'une résolution unique (Voice Isolator, tâche
> `audio-enhance`), non confronté à une 2ᵉ occurrence.

Référence du domaine : `wama/model_manager/PROSPECTION_PIPELINE.md` (sessions du 2026-12-02 et du
2026-12-03) ; doctrine : `AGENTS.md` § « Librairies et modèles s'installent par la route ».

## 0. La règle — on LIT la route, on ne la récite pas

`tool_api.plan_model_integration(user, clé)` rend la route ENTIÈRE du modèle : `route` (chaque
étape de `tool_api.MODEL_ROUTE` avec son état), `remaining` (ce qui reste dû), `next_step` et
`human_gesture` (LE geste à faire maintenant). On l'appelle AVANT de commencer, et après chaque
étape. « Installé » n'est pas « utilisable » : le téléchargement n'apporte que les poids.

```
wsl.exe -e bash -lc "cd /mnt/d/WAMA/web-app-for-media-automation && PYTHONPATH=. venv_linux/bin/python .claude/skills/route-modele/route_step.py plan <clé de catalogue>"
```

Aucune correction manuelle (décision de Fabien, 2026-12-02) : quand une étape échoue, on lit
POURQUOI, on corrige la ROUTE (la matière du rôle, le contrat, l'essai, le contrôle), on relance.
Jamais un backend écrit ou retouché à la main, jamais un `pip install`, jamais un téléchargement
hors de l'installeur.

**Mener la route entière plutôt que chaque étape** (2026-12-04) : l'outil `follow_model_route(clé)`, le
bouton « Mener jusqu'à l'usage » de la fiche du modèle, ou la case du dialogue « Installer ». WAMA joue
les étapes machine et attend les « Valider », qui font partir la suivante (`route_run.py` décide,
`dev_routes.py` exécute). Pendant qu'elle est menée (`followed` du plan), ne lancer aucun rôle à la main
sur ce modèle. Elle s'arrête en disant pourquoi : c'est là que commencent les §2 et §3 ci-dessous.
Pour TOUT ce qu'une app requiert (modèles et librairies), l'outil `install_app_requirements(app)` ou `manage.py
install_requires <app> --user <compte> --apply` installe ce que rien en place ne sert et mène la route de
chacun. Besoin par besoin (chaque sélecteur de modèle de l'app) : un modèle en place y répond → rien ; sinon UN
modèle ; les autres viennent à la demande (`needs` de `plan_app_integration(app)`, à lire d'abord).

## 1. Les étapes, et qui fait quoi

Le modèle n'est pas au catalogue : `search_models(nom)` (le champ « Rechercher un modèle ») lit Ollama et
Hugging Face et écrit la proposition ; `served` dit ce qui se prend par Ollama. Un modèle d'Ollama n'a
plus qu'une étape due, ses poids : moteur et backend servent déjà.

| étape (`MODEL_ROUTE`) | par quoi | qui décide |
|---|---|---|
| poids | `install_model` / bouton « Installer » → `model_installer.request_install` | l'utilisateur |
| manifeste | rôle `model` (`dev_run_role`, `args={catalog}`) → proposition | un ADMINISTRATEUR valide |
| librairie du moteur | rôle `librarian` si elle n'est pas semée, puis `install_library` — **`simulate` d'abord** | un administrateur |
| backend | rôle `backend` (`args={catalog}`, `compact` pour un fournisseur qui coupe les longues requêtes) | un administrateur valide |
| essai | joué par le rôle `backend` (`backend_proposals.SMOKES`, un essai par contrat de tâche) | — il se LIT |
| app | le select de l'app tire le modèle par son catalogue ; sinon rôle `integrator` | humain |

« Valider » est un geste humain d'administrateur : un agent ne valide jamais, et ne dit jamais
qu'une proposition est appliquée. Après un « Valider » de backend, le code neuf ne sert qu'après
la relance de WAMA (web et workers) — relance que l'agent ne fait pas lui-même.

### 1 bis. Où une librairie s'installe — l'environnement EXISTANT le plus proche d'abord

Fabien, 2026-12-29 : *« je ne veux pas multiplier les venv »*. L'ordre n'est jamais choisi à la main, la route
le mesure (`model_installer.settle_library_constraints` puis `environment_answer`) : (1) l'environnement
principal ; (2) un environnement à part déjà construit où rien ne bouge ; (3) l'environnement à part existant le
plus proche des exigences, sa pile ESSAYÉE dans un dossier jetable ; (4) un environnement neuf, seulement si
aucun ne passe, avec la raison de chacun (`discarded`). Avant de recommander un « Valider » :

- une proposition d'environnement NEUF se lit d'abord par `discarded` : une raison qui n'est pas une rupture
  mesurée ni un essai en échec est un défaut de la route, à corriger là ;
- un environnement existant MIS À JOUR (`update`) porte déjà des modèles : l'essai dit que tout s'importe, pas
  que leurs résultats sont les mêmes. Rejouer un vrai lancement de chacun (`models` du plan) après l'installation ;
- une fois la proposition refaite ailleurs, la file ne doit plus porter les restes de l'ancienne pile.

Détail : `docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md`, « L'ENVIRONNEMENT EXISTANT D'ABORD ».

## 2. Lire une proposition de backend avant de la recommander

Le rôle écrit sa proposition dans `wama-dev-ai/outputs/` (un fichier `backend_…json` par passage). Lire, dans cet ordre :

1. `checks` — erreurs et avertissements du contrôle de source (`backend_proposals.check_source`) ;
2. `resolution` — `resolved` doit être vrai (le backend proposé est celui que l'inventaire
   choisira pour ce modèle) ;
3. `smoke` — `ran` ET `ok`. Un essai non joué (`ran: false`) dit sa raison : contrat sans essai,
   corpus absent, paquets absents. Un essai en échec n'est pas « presque bon » ;
4. le `code` LUI-MÊME, en entier. L'essai ne joue que ce que son contrat lui fait jouer — vécu :
   une proposition passait l'essai et levait dès qu'une card était coupée, une autre n'aurait
   jamais été chargée en service. Vérifier au moins : `REQUIRED_PACKAGES` porte des noms d'IMPORT ;
   les poids viennent de `component_paths(<clé>)`, aucun identifiant de dépôt passé à la librairie
   (elle téléchargerait) ; la méthode de travail honore chaque argument du contrat.

Ce que la lecture trouve et que l'essai n'a pas vu se corrige dans l'ESSAI ou le CONTRAT, pour tous
les backends suivants — puis le rôle est relancé.

## 3. Quand le rôle échoue — lire la cause, corriger la route

| ce qu'on lit | où regarder |
|---|---|
| « aucun relais », fournisseur coupé | `wama-dev-ai/role_utils.py::_relay` ; relancer en `compact`, ou avec un autre modèle du niveau développement (`route_step.py … <fournisseur>:<modèle>`) |
| l'essai échoue | son `error` nomme la ligne du module proposé (`backend_proposals.failure_text`) ; le rôle se reprend de lui-même, chaque reprise depuis le dernier module et son erreur (`run_backend.TRIAL_REPRISES`) |
| le rôle appelle mal la librairie du moteur | ce qu'il en reçoit : `run_backend.pip_engine_material` (nom d'import mesuré, usage publié, API publique lue par AST, fonctions qui téléchargent) |
| le rôle se trompe sur le contrat | la docstring de la méthode de travail du contrat de la tâche (ex. `wama/common/backends/audio_enhancement_base.py`) est sa seule consigne : c'est elle qu'on précise |
| « sans backend installé » | `manager.backend_missing` distingue « aucun backend ne déclare ce moteur » de « un backend le déclare, ses paquets ne s'importent pas » |
| une installation de librairie refusée | `model_installer.moved_refusal` : elle déplacerait un paquet déjà installé ; le remède est nommé |
| « load() a rendu False » | la suite du verdict (« ; journalisé : … ») porte l'erreur que le backend a journalisée en chargeant (`backend_proposals._load_refusal`) ; un import de classe en échec désigne l'ENVIRONNEMENT : le champ `environment` du `smoke` dit où l'essai a tourné (`trial_environment`, dérivé de la classe proposée — VibeVoice-ASR-HF, 2026-12-09) |
| « aucun moteur ne l'exécute dans cet environnement » | `model_registry.installed_transformers_gap` : le transformers du venv ne porte pas la classe du modèle — une décision d'environnement (`INFRA_WSL_VS_WINDOWS §Plan multi-venv`), pas un rôle à relancer (PP-DocLayoutV3, 2026-12-06) |

## 4. Pièges vécus (2026-12-02 → 03)

- **pip sur `/mnt/d` sous des services qui tournent** : réécrire en place un `.so` que des
  processus ont projeté rend le fichier illisible aux processus NEUFS (`ImportError`). D'où la
  garde : simuler, et refuser ce qui déplace un paquet installé.
- **Une proposition redéposée remplace celle qui attendait** (`backend_proposals.pending` : une
  par module). Un backend que la route a écrit se remplace par « Valider » (`route_written`) ; un
  module écrit ou retouché à la main, jamais.
- **Le code en service** : un worker démarré avant un changement importe les fichiers modifiés à
  la demande. Garder un nom de transition jusqu'à la relance, puis le retirer — et compter les
  JUMELLES (`<app>_NN`, glu copiée à leur naissance) parmi les appelants avant de retirer.
- **Un modèle qu'aucun select ne tire n'est pas forcément orphelin** : une brique peut le charger
  (plongements du RAG, détection de langue…). L'étape « app » de la route reste alors à juger.

## 5. Consigner

Passe courte `/doc-sync §1` : la session dans `wama/model_manager/PROSPECTION_PIPELINE.md`, un
retrait dans `docs/construction/suivi/REMOVAL_LEDGER.md`. Tests : étendre la garde qui tient déjà
le contrat touché (`wama/common/tests/tests_backend_proposals.py`,
`wama/model_manager/tests/tests_model_loaded_by.py`), jamais un fichier par modèle.
