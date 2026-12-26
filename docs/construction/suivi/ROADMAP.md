# WAMA — Roadmap

> Dernière mise à jour : 2026-11-10 — passe longue, relevé au **§24.10** ; précédente **confrontation complète au code** le 2026-10-26 (Frise, Horizons, statuts
> de toutes les sections ; relevé et méthode au **§24.9** ; les traces datées ne sont pas réécrites,
> elles reçoivent un relevé daté). Précédente mise à jour d'en-tête : 2026-07-20 (Horizons + GNM ; **dédoublonnage exécuté** : sections actées → archive + renvois PROJECT_STATUS, bugs §0 → PROJECT_STATUS). Précédent : 2026-07-11 (audit conformité — PROJECT_STATUS §31 ; l'en-tête « 2026-05-16 » mentait, le contenu allait jusqu'à 2026-07-01)
> Légende : ✅ Fait · 🔄 En cours · ⏳ Planifié · 💡 Proposé · ❌ Abandonné · 🐛 Bug bloquant

---

## Frise — les grands jalons

> Vue d'ensemble pour un lecteur qui arrive (demande de Fabien, 2026-10-13) : un jalon par
> ligne, au mois près, **sans le détail des chantiers** — ce détail vit dans les sections
> ci-dessous et dans `PROJECT_STATUS`. Cette table est **LUE par la présentation**
> (`wama/common/roadmap_timeline.py` → diapositive « Roadmap ») : un jalon s'ajoute ou se
> corrige ICI, jamais dans le gabarit. Colonnes : Quand (texte court, affiché tel quel) ·
> État (✅ / 🔄 / ⏳ seulement) · Jalon (quelques mots) · Détail (une phrase, facultative).
> Dates relevées dans l'historique git le 2026-10-13 ; les jalons ⏳ ne portent pas de date
> tant qu'aucune décision n'en a fixé une.

| Quand | État | Jalon | Détail |
|---|---|---|---|
| 2023 | ✅ | Premiers pas | Un anonymiseur pour les vidéos du labo, développé à la main. |
| 2025-10 | ✅ | Socle de production | PostgreSQL, Celery et le Transcriber. |
| 2025-11 → 2026-04 | ✅ | Dix apps Médias | Voix, images, vidéo, musique, lecture, description, conversion. |
| 2026-01 → 02 | ✅ | Le monde Lab | Face Analyzer, puis Cam Analyzer pour la navette autonome. |
| 2026-06 | ✅ | Studio et tests de nuit | Les apps se chaînent ; chaque nuit, WAMA se remesure. |
| 2026-07 | ✅ | Quatre mondes, une conformité mesurée | Médias, Data, Lab, Transversal ; les règles se vérifient sur le code. |
| 2026-08 | ✅ | Bac à sable, monde Data, mémoire | Apps régénérées à part ; WAMA Data devient un monde ; RAG sur pgvector. |
| 2026-09 | ✅ | Un modèle de pipeline commun | Une card porte un pipeline ; le Studio l'édite en graphe. |
| 2026-10 | ✅ | Dix apps en pipeline, assistant vocal | Toutes les apps décrites dans le même modèle ; on parle à WAMA. |
| 2026-10 | ✅ | Thèmes, tablette, scènes 3D | Chacun choisit son thème ou le tire d'une charte ; les gestes valent au doigt et aux mains devant la webcam. |
| 2026-10 | ✅ | Chercher par le contenu | Un service de vecteurs commun : « voiture » retrouve l'image d'une voiture dans la file. |
| 2026-10 | ✅ | Pages d'édition en briques | Fond du Writer, partition du composer, correction du transcriber : une même mécanique ; le volet des pages se dispose de même. |
| 2026-10 | ✅ | Tout cerveau a les outils de WAMA | Local, cloud souverain ou commercial, abonnement Claude Code : les mêmes outils, sous la garde du profil. |
| 2026-10 | 🔄 | Writer, née d'une fiche | Une fiche écrite à la main, le reste généré dans le bac à sable ; puis le Translator et deux jumelles régénérées. |
| 2026-10 | 🔄 | Droits sur modèles et fonctions | Modèles, fonctions et skills sont privés à leur auteur ou « Système » ; une promotion se valide par un administrateur. |
| prochain | ⏳ | Writer sort du bac à sable | La première app générée passe en production. |
| prochain | ⏳ | Data Analyzer | L'app du monde Data. |
| ensuite | ⏳ | Serveur dédié | WAMA quitte le poste du labo pour un serveur Linux. |

---

## Horizons — boussole de priorités (2026-07-20)

> Hiérarchise TOUT le document par horizon pour ne pas s'éparpiller. Vision + statut vision ↔ code :
> `docs/construction/mondes/WAMA_VISION_COMPLET.md` (document unique depuis 2026-08-27 ; marquage ✅/🔄/⏳ par section,
> non-objectifs en Partie 13). En cas de conflit avec une priorité plus ancienne citée ailleurs dans ce
> fichier, CETTE section fait foi.
>
> **Rôles des documents de suivi (contrat 2026-07-20, amendé 2026-08-27)** — chaque info vit à UN
> seul niveau, les autres pointent : **Vision** (`docs/construction/mondes/WAMA_VISION_COMPLET.md`) = le cap, horizon
> années, avec un marquage d'état GROSSIER par section (l'ex-VISION_STATUS, fusionné) ; **ROADMAP**
> (ce fichier) = les chantiers macro et leur ordre, horizon trimestres ; **PROJECT_STATUS** = l'état
> d'avancement au jour le jour (fait/en cours/détails). Le dédoublonnage à venir = redescendre au
> bon niveau ce qui a dérivé (statuts et checklists détaillées présents ici → PROJECT_STATUS).

> 🔴 **CETTE BOUSSOLE A ÉTÉ RE-MESURÉE LE 2026-09-10 — deux de ses items disaient le CONTRAIRE
> du code.** Elle datait du 2026-07-20 et se déclare « fait foi » : un cap périmé qui se déclare
> prioritaire fait travailler à côté. Corrections portées ci-dessous, chacune avec sa mesure ;
> le détail et l'inventaire complet vivent au **§24**. *Règle appliquée : une doc qui contredit
> le code a tort par défaut — mesurer, corriger, dater.*

### H1 — Maintenant (finir avant d'ouvrir quoi que ce soit)
1. **Consolidation des mécanismes d'UI** 🔄 — intention GARDÉE : sa route est
   `WAMA_APP_GENERATION_ROUTE.md`, son reste mesuré au §24. *(Retirée de cette ligne le 2026-09-10
   avec le constat faux qui l'accompagnait, restaurée le 2026-09-14 — une intention ne se retire
   que par décision.)* Le constat, lui : ~~port schéma-driven des 5 apps restantes (enhancer,
   anonymizer, synthesizer, imager, avatarizer)~~ — ✅ **FAUX depuis des semaines, mesuré le 2026-09-10** : les cinq sont portées
   (`check_app_conformity` : enhancer 95 %, synthesizer 95 %, anonymizer 94 %, avatarizer 94 %,
   imager 92 % ; converter et describer à **100 %**). Ce n'est plus un goulot. **Ce qui RESTE
   de cette ligne** est nommé au §24 : trois critères rouges reviennent sur presque toutes les
   apps — `backend_routes`, `task_skeleton` (F5) et `detail_spec`/`triad_specs` (F3/F6).
   ✅ **Soldés le 2026-10-12** (`ac46fb72`, `b12d81cd`) ; relevé du 2026-10-26
   (`logs/conformity_report.json`) : 98 à 100 % sur les dix apps, seul rouge `output_naming`
   (composer, converter, enhancer, imager, synthesizer). ✅ *Même jour* : le critère (posé le
   2026-09-12) était en RETARD du mécanisme, pas les apps — elles placent leur sortie par le geste
   du squelette `ctx.output_place` depuis le 2026-10-22 (`98e26793`), qui appelle la brique ; il
   le reconnaît désormais (garde `tests_output_naming.OutputNamingCriterionTest`, contre-épreuve
   rouge) et les dix apps sont à **100 %**.
2. Transcriber gold standard — ⚠ **95 %, pas 100 %** (mesuré 2026-09-10). Restent 3 rouges dont
   un de fond : `model_options_catalog` — la liste de modèles est **écrite en dur**
   (`transcriber/params.py:39`), donc un modèle installé n'apparaîtra jamais.
   ✅ *Relevé du 2026-10-26* : transcriber à **100 %** ; `model_options_catalog` soldé le 2026-09-30
   (`195ca43c` : options tirées du catalogue par tâche, `params.py:69`).
   **Extraction des dernières briques communes** 🔄 — intention GARDÉE, non re-mesurée ici.
   *(Même retrait du 2026-09-10, même restauration du 2026-09-14.)*
3. Studio — suites V1 : sorties → filemanager studio, specs montage/mixage (runners : 10/10 apps
   génériques sur le runner générique depuis 2026-07-13, cf. PROJECT_STATUS §37.10 ; restent les
   apps wama_lab).
4. Cam Analyzer Phase 3 (calibration vitesses) — livrable labo concret. 🔄 *(2026-10-26 : étapes
   2a/2b, homographie et lissage livrés ; mesures automatiques — inclinaison, distorsion, biais de
   distance — écrites derrière des drapeaux OFF ; reste la validation terrain, `PROJECT_STATUS §5`.)*

### H2 — Ensuite (dès H1 stabilisé)
1. ~~Fondation RAG **mono-niveau** (`wama/rag/`, ChromaDB + bge-m3)~~ — 🔴 **DOUBLEMENT FAUX,
   mesuré le 2026-09-10** : `wama/rag/` **n'existe pas** et n'existera pas ; **ChromaDB est MORT**
   (le code le dit lui-même : `wama/common/utils/prompt_pipeline.py:176`, `:237` au 2026-10-26 — « annonçait ChromaDB :
   PÉRIMÉ »). Le substrat RÉEL est **`wama/common/memory/`** sur **Postgres + pgvector**, livré
   (recherche HYBRIDE vecteur + plein-texte FR fusionnée par RRF, `memory/store.py:188`), scope
   hérité de `ScopedVisibility`. Jalons 1-11 et 13-14 livrés (`WAMA_MEMORY.md`) — et le jalon 12
   aussi, le 2026-09-11 (relevé du 2026-10-26).
   🔴 **MÉMOIRE et RAG sont DEUX mécanismes distincts, et les DEUX sont IMPLÉMENTÉS**
   (rectification Fabien, 2026-09-10) : `MemoryItem` = les **souvenirs** (faits, événements,
   procédures) ; `RagChunk` = les **fragments de documents**. Ils partagent le magasin, les
   mixins et `recall()` — ils ne se confondent pas pour autant.
   **Ce qui reste vraiment** : ~~la bascule d'embedder vers `qwen3-embedding:4b` et le réindex~~
   ✅ **faites le 2026-10-19** (bge-m3 → qwen3-embedding:4b, 10 779 vecteurs refaits, seuil
   re-mesuré — `WAMA_MEMORY §7`) ; ~~jalon 12 (outillage assistant list/detail)~~ ✅ 2026-09-11
   (`tool_api.list_my_items` / `get_item_detail`).
   **Suite (2026-10-19, demande de Fabien) : un service de VECTORISATION commun, un espace par
   nature de média** (`WAMA_MEMORY §7sexies`) — ✅ espaces `text` (qwen3-embedding) et `media`
   (EmbeddingGemma-2, installé par la route, image éprouvée), moteur, service `:8002`, client, RAG
   rallié ; ✅ **recherche de la file par contenu** (`§7sexies.1` : table `MediaVector`, tâche
   `common.index_media` au palier bas lancée par le geste de chercher et la nuit, barre de file
   des douze apps ; 167 images réelles en 30 s) ; ⏳ précision par les descriptions du Describer,
   vidéo, audio, médiathèque distante, banc texte → image.
   **La hiérarchie université → labo → équipe**, qui devait « attendre la preuve d'usage »,
   n'est pas perdue : elle est HÉRITÉE d'`OrgUnit` + `ScopedVisibility` (`WAMA_MEMORY.md`, qui
   déplace la prudence sur l'USAGE — et y suit l'état de l'arbre `OrgUnit`). *(Phrase retirée
   le 2026-09-10 avec le constat voisin, restaurée le 2026-09-14.)*
2. Traduction de sortie (`translate_output` existe mais n'est appelé nulle part) + i18n statique. *(🔄 2026-12-23 : la sortie passe par le process commun « Traduction » ; `translate_output` retiré, R318 — l'i18n statique reste ⏳.)*
3. Manifeste formel 🔄 — socle LIVRÉ et en avance sur ce fichier : enveloppe + 6 kinds (**7** depuis
   `library`, 2026-08-02) + ingest
   idempotent + 1ʳᵉ projection write-back réelle (access → AppAccessPolicy, 2026-07-23) ; docs de
   référence `WAMA_MANIFEST_SPEC.md` + `WAMA_MANIFEST_ARCHITECTURE.md` + route
   `WAMA_APP_GENERATION_ROUTE.md` (F1–F8). Reste : ~~`check_app_conformity` exécutable~~ ✅
   2026-07-25 (`0d7aa2ab`) ; scaffold d'app = dernier maillon, gaté — 🔄 *2026-10-26* : générateur et
   bac à sable livrés (Writer, Translator, jumelles enhancer_01/avatarizer_01 entièrement générées,
   `24af7c85`) ; la sortie en production reste gatée.
4. Anonymisation multimodale (Presidio + GLiNER) = porte privacy avant tout routage cloud.
   ⏳ *2026-10-26* : non construite alors que le routage cloud est ouvert par le profil ; **reportée
   par Fabien** (« on fera plus tard ») — l'intention reste, ~~d'ici là la seule garde est le choix
   d'exposition du profil (`cloud_models.cloud_refusal`)~~.
   🔄 *2026-10-28* : **reprise** — un objectif, plus une intention (Fabien) ; décisions et ordre au
   `§16.4bis`. ✅ librairies, catalogue `nlp`/`pii-detection`, détecteurs, couche texte de document
   et **porte avant un modèle distant** livrées (`common/privacy/gate.py::privacy_gate`, appelée par
   `llm_utils.py:893` et `claude_code.py:322` ; geste choisi au profil, `UserProfile.cloud_privacy` ;
   `f8ff1641`) ; ✅ *2026-11-02* domaine `document` de l'Anonymizer (OCR des scans, détection et
   occultation dans le fichier même) ; ⏳ page de correction par passage, mesure WAMA — détail
   `§16.4bis` *(corrigé le 2026-10-31, mesuré sur le code)*.
5. Évaluation continue : jeux de test par capacité + QC câblé ; la veille ne propose un modèle
   qu'avec delta mesuré. Prospection suites (multi-agents, routing capacité→app Phase A).
6. Face Analyzer : intégration au catalogue (flag lab) + premier flux exploitable. 🔄 *2026-11-10 : poids et Face Landmarker au catalogue, par le contrat commun ; ⏳ une analyse de bout en bout depuis l'interface.*

### H2-parallèle — Couche Data (décision Fabien 2026-07-20 : fil indépendant, démarrage progressif)
> Reclassée depuis « lointain » : c'est le **prochain grand chantier** après H1/H2, à intégrer
> **progressivement, en parallèle du reste** — indépendant mais connecté au système.
1. 🔄 **Socle data** : gestion des données tabulaires/signaux comme citoyens de première classe
   (types, aperçus, profils) — s'appuie sur la partie média existante (médiathèque, files).
2. 🔄 **Centralisation des fonctions de calcul de wama_lab** (`wama_data/functions`, primitives du
   cam_analyzer portées le 2026-10-05, `5804aa5f`) (cam_analyzer, face_analyzer :
   trajectoires, TTC, fenêtres, métriques physio…) en briques communes réutilisables — même
   logique que `common/` côté apps : le labo capitalise ses calculs au lieu de les disperser.
3. La suite IA de la partie VII (Data Comprehender, boucle de découverte) reste en H3 — elle
   attend ce socle + le RAG + les garde-fous méthodologiques (vision v2 §28).

### H3 — Lointain (vision ; NE PAS ouvrir — cf. non-objectifs v2)
- Data Comprehender + boucle de découverte (partie VII aval) — après couche Data (H2-parallèle),
  RAG et garde-fous méthodologiques.
- **Modèles APPRIS (ML/DL sur les données elles-mêmes), couche statistique, boucle de simulation
  Unreal** → cadre écrit dans **`WAMA_APPRENTISSAGE.md`** (2026-08-25). ⚠ **Ne PAS ouvrir** — mais
  son **§3** (cinq déclarations : unité d'indépendance, réel/synthétique, `trained_from`, régime
  d'exécution, axe d'agrégation) est à traiter **avec le monde Data**, pas ici : gratuit maintenant,
  non rattrapable ensuite.
- Médiathèque universitaire, SI labo, assistant réunions (partie VIII) — conditionné au chapitre
  conformité (RGPD/consentement/SSO) et à l'adoption interne de la médiathèque.
- Story Director / storyboard / apps montage & mixage (partie V) — après Studio complet, avec cas
  d'usage labo nommé.
- ~~Connecteurs conversationnels (Mattermost/Matrix)~~ → **OUVERT le 2026-08-20, voir §19**
  (étape 0 livrée le jour même). Le modèle de menace reste une condition, traitée DANS le
  chantier (§19.4) au lieu de le précéder. Gouvernance des IA (partie XI) : toujours H3.
- Auto-instanciation d'apps 🔄 (bac à sable ouvert — Frise « Writer, née d'une fiche ») ; migration
  infra Nginx/Linux étapes 2-3 ⏳.

### Études / veille (aucun chantier ouvert)
- **GNM — modèle 3D paramétrique génératif de tête/visage** (évalué 2026-07-20, type FLAME/3DMM :
  253 params identité + 383 expression + pose, sampler sémantique, backends NumPy/JAX/PyTorch/TF,
  Apache 2.0 annoncé, **Python 3.13**, tête seule, projet très jeune). Verdict WAMA :
  - ✅ cas d'usage n°1 = **stimuli expérimentaux contrôlés** (identité×expression×pose à labels
    connus par construction — reproductibilité by design, aligné provenance v2) + données
    synthétiques d'entraînement/étalonnage pour face_analyzer ;
  - ⚠️ avatarizer : pas de branchement direct sur la chaîne actuelle (MuseTalk photo 2D + audio) —
    exigerait une chaîne rendu 3D complète (textures/rigging/éclairage) = chantier lourd, H3 ;
  - ⚠️ reconnaissance d'émotion par fitting 3DMM = analyse-par-synthèse = RECHERCHE, pas une
    intégration ; le face_analyzer garde une classif 2D dédiée ;
  - **Gate de test** (1 session WAMA Lab, avant toute intégration) : venv isolé py3.13 (stack WAMA
    = 3.12, jamais dans le venv principal), pin de commit, générer N maillages + rendu offscreen
    trimesh, mesurer VRAM/latence/qualité ; contre-vérifier licence et poids inclus. Si concluant :
    entrée « Proposés par IA » dans la prospection model_manager (confidence/complexity).
- **Avatars parlants interactifs type Praktika** (prospection agent 2026-08-17, licences vérifiées
  AU FICHIER LICENSE des repos — demande Fabien : consignes avec avatar « scientist » + mode avatar
  parlant de l'AI-Assistant ; PAS l'apprentissage de langues). **Rapport COMPLET (12+ candidats,
  URLs, VRAM, pièges) : [`docs/construction/archive/PROSPECTION_AVATARS_2026-08-17.md`](../archive/PROSPECTION_AVATARS_2026-08-17.md).**
  ⚠ **MISE À JOUR 2026-09-30 (demande Fabien, veille approfondie) : [`PROSPECTION_AVATARS_2026-09-30.md`](../archive/PROSPECTION_AVATARS_2026-09-30.md)
  REMPLACE le classement ci-dessous.** Qualité : **LongCat-Video-Avatar 1.5** (poids MIT, encodeur
  Whisper-large-v3) et **InfiniteTalk** (Apache-2.0, successeur de MultiTalk) — deux OMISSIONS du
  17/08, pas des nouveautés ; EchoMimicV3/StableAvatar reculent en repli. Léger : **TalkingHead
  rendu côté serveur** (Chromium headless, WebGL sur la 4090 via D3D12 : 60 i/s de rendu MESURÉS),
  MuseTalk v1.5 gardé, **SoulX-FlashHead 1.3B** (Apache-2.0) candidat photo→tête. Exclusions UE
  ajoutées : **MiniMax H3** (sorties comprises), **SkyReels V1** (base Hunyuan). Aucun modèle n'a de
  mesure publiée en FRANÇAIS : à mesurer chez nous avant tout choix définitif.
  ✅ **Moteur `talkinghead` LIVRÉ le 2026-09-30 (palier 1, backend + worker)** :
  `common/backends/talkinghead_backend.py` + `common/static/common/js/wama-avatar-render.js` (temps
  PILOTÉ image par image, son WAV multiplexé au décalage relevé sur `animClock`) ; le worker de
  l'avatarizer choisit le moteur d'après la NATURE de l'avatar (`.glb` → TalkingHead, photo →
  MuseTalk inchangé). Mesuré : 10,7 s de vidéo 1280×720 à 25 i/s en 15-21 s, pic VRAM ~0,2 Go.
  ✅ **Palier 2 LIVRÉ le 2026-09-30 (décisions de Fabien)** : jeton `work_object3d` (pas de port
  « avatar ») ; un avatar est un `object3d` dont le visage (`face_rig`/`visemes`) est MESURÉ dans
  le GLB ; le modèle `avatarizer:talkinghead` au catalogue exige ces attributs (`input_attributes`)
  ; la card dit « photo OU objet 3D » (exigences alternatives, `INPUT_MODEL_MATCHING §6.8`) ;
  source de la médiathèque **« Avatars 3D »** (`media_library/providers/avatars3d.py` : un dépôt =
  une ligne, licences relevées, fichier sans licence jamais proposé — TalkingHead : `mpfb` CC0,
  `brunette` CC BY-NC, 3 autres non commerciaux) ; l'audio SANS texte passe par la transcription
  (`whisper_utils`, mots datés → lèvres, langue entendue → visèmes), rendu réel 18 s pour 10,7 s.
  ✅ Soldés le même jour : verdict d'attributs DÈS L'AJOUT, tirage du modèle d'animation par
  `resolve_model_choice`, avatars 3D cités par NOM (lot, Studio — objets au visage ARKit seuls),
  retrait de `musetalk-v1.0` (R85). Route vendor (D-a) : cf. la décision D-a plus bas.
  ✅ **2026-11-02 — les lèvres d'un TEXTE suivent les mots DITS** (card #1532, relevé de Fabien :
  « l'avatar continue de bouger les lèvres à la fin de l'audio ») : en pipeline texte → voix, le
  texte était RÉPARTI sur la durée de l'audio (l'estimation de `wama-avatar.js`) et la bouche
  articulait pendant les silences. Désormais la voix synthétisée est transcrite (mêmes mots datés que
  l'audio seul) et le texte connu s'y ANCRE — l'étage A de l'alignement forcé, sans modèle de plus
  (`word_anchoring.anchor_turns`) ; une voix non transcrite garde l'estimation, jamais d'échec.
  Mesuré sur les fichiers de la #1532 : 24 mots sur 24 retrouvés ; mouvement du visage pendant le
  silence de 1,6 s ramené de 1,87 au niveau de repos (0,76), bouche fermée sur la planche. La fin
  muette ajoutée au rendu (`frame_count`, 500 ms) n'est PAS en cause : bouche fermée dans les deux
  versions — elle reste. Gardes `tests_talkinghead_engine` (texte ancré, voix non transcrite),
  contre-épreuves rouges.
  ✅ **2026-11-03 — l'ÉTAGE B pour l'avatar** (#1532 régénérée, vérifiée : fin muette et dernier
  silence immobiles, mais la bouche articulait encore pendant une pause de 0,6 s au milieu). Cause
  mesurée : Whisper datait « faisant » 3,78–4,78 s, à cheval sur la pause. Un mot dont l'intervalle
  contient un silence ≥ 0,2 s est mis en doute puis réécouté par l'aligneur du catalogue (wav2vec2,
  `common/services/acoustic_alignment.py`, chargement sorti du worker du transcriber pour les deux
  apps) : recalé à 4,60–4,88 s, bouche fermée jusqu'au mot sur la planche avant/après. Un aligneur
  absent du catalogue ou en échec garde l'étage A, jamais d'échec de la vidéo ; à installer, la
  tâche attend la route. Gardes `tests_acoustic_alignment`, `tests_talkinghead_engine`,
  contre-épreuves rouges. ⏳ Le CADRAGE de l'avatar : plan consigné le 2026-09-22
  (`PROJECT_STATUS`, « le cadrage de l'avatar, réglage utilisateur durable ») — décisions de Fabien
  attendues.
  ✅ **2026-10-21 — l'avatar de l'assistant en médiathèque** (Fabien : *« pas d'objet 3D disponible
  dans la médiathèque, ajouter au moins celui de base de l'assistant »*) : `manage.py
  ingest_vendored_avatars` verse les `.glb` de `vendors/avatars/` (posés par
  `tools/update_vendors.sh`) comme `SystemAsset(object3d)` — licence et auteur lus dans
  `AVATAR_REPOSITORIES`, visage mesuré par la sonde commune, fichier COPIÉ (l'assistant garde le
  sien). Fait sur l'instance : `brunette` (CC BY-NC 4.0, Ready Player Me ; arkit + oculus). Sur un
  clone neuf : `update_vendors.sh` puis la commande.
  Deux cas, deux podiums (état du 17/08) :
  - **(a) consignes OFFLINE** : ① **EchoMimicV3(-Flash)** (Ant, Apache-2.0, 01/2026, conçu 24 Go,
    12 Go quantifié, tête+corps, prompt-guidé — successeur naturel de MuseTalk) ; ② **StableAvatar**
    (MIT, Wan 1.3B, ~18 Go, vidéos LONGUES sans post-processing) ; ③ **MultiTalk** (Apache-2.0,
    multi-personnages/cartoon, 480p sur 4090, base 14B ≈ 30-60 Go disque). Repêchage : Sonic
    (CC BY-NC-SA — NC acceptable labo).
  - **(b) assistant TEMPS RÉEL** : ① **TalkingHead met4citizen** (MIT, three.js CÔTÉ NAVIGATEUR =
    zéro VRAM serveur, lip-sync à visèmes AVEC module FRANÇAIS, API streaming branchable sur le TTS
    WAMA — la voie « Praktika » sans conflit GPU/Celery ; GLB via **MPFB (CC0/CC-BY)** ou
    **RocketBox (MIT)** — ⛔ **PAS Ready Player Me, fermé le 31/01/2026**, cf. rapport) ; ② **LiveTalking** (Apache-2.0, réutilise MuseTalk,
    72 FPS annoncés/4090, WebRTC + interruption ; coût = GPU mobilisé par session → arbitrage
    resource_governor) ; ③ **OpenAvatarChat** (Alibaba, Apache-2.0, LLM OpenAI-compatible → Ollama
    local ; à piller en composants — LAM 3D rendu client — plutôt qu'adopter en bloc).
  - ⚠️ **Éliminatoire vérifié** : HunyuanVideo-Avatar — la licence Tencent Hunyuan **exclut
    explicitement l'UE** (« does not apply in the European Union ») → inutilisable au labo ;
    réflexe à garder sur TOUT modèle Hunyuan. ⚠️ Licences à DOUBLE ÉTAGE fréquentes (LivePortrait
    « MIT » + InsightFace NC ; Hallo2 « MIT » + S-Lab NC — même contrainte que CodeFormer déjà
    intégré) : toujours décoder LICENSE + README, consigner licence+auteur en base. ⚠️ Candidats
    anciens = venv CUDA séparés (Hallo2 figé CUDA 11.8 ; Ditto exige TensorRT).
  - **Lien N/A grille** : le gate `_has_engine_select` étant MESURÉ, l'ajout d'un sélecteur de
    modèles à l'avatarizer re-rendra automatiquement applicables model_help/input_match/model_caps.
  - **Arbitrage Fabien 17/08 (soir), précisé le 18/08** : pour le cas (b), **TalkingHead
    (met4citizen) = PREMIÈRE voie à attaquer** (le moins conséquent : rendu navigateur, zéro VRAM
    serveur, visèmes FR, streaming branchable sur le TTS WAMA) — **sans exclure les autres
    candidats** (LiveTalking photoréaliste, composants OpenAvatarChat/LAM) qui restent au banc.
    Pilote à ouvrir : vendoriser three.js + TalkingHead (règle assets LOCAUX, pas de CDN), avatar
    avatar de TEST du repo pour juger (le GLB « scientist » est un chantier SÉPARÉ — MPFB ou
    RocketBox ; ⛔ Ready Player Me FERMÉ le 31/01/2026, vérifié 20/08), pont TTS→audio+texte
    (speakAudio, alignement approché acceptable au pilote), toggle de mode dans l'UI assistant —
    ≈ une session dédiée. Cas (a) : gate de test EchoMimicV3 (rituel GNM : venv isolé, pin,
    mesures VRAM/latence/qualité) avant intégration avatarizer.
- **Bibliothèques UI externes pour la passe visuelle — 21st.dev et assimilés** (question Fabien
  2026-09-07, **décision : on ne fait rien pour le moment**, consigné pour ne pas reperdre la
  discussion). Socle MESURÉ dans `base.html` : **Bootstrap 5.3.0 vendorisé + JS sans framework**
  (ni React, ni Tailwind, ni htmx/Alpine) ; règles qui bornent tout choix : assets **LOCAUX**
  (`memory/reference_offline_assets_local`), UI **auto-générée depuis les métadonnées** (pas de
  HTML par app), **zéro duplication** dans `common/`, homogénéité = objectif de design.
  - ❌ **21st.dev** : composants React typés shadcn stylés Tailwind, « Magic MCP » qui génère du
    React → soit introduire React+Tailwind à côté de Bootstrap (contredit les 3 règles), soit
    retranscrire à la main en Bootstrap (= inspiration visuelle seulement). Son apport réel est
    l'esthétique, pas du code réutilisable ici. À garder comme **galerie de référence**, au même
    titre que Mobbin/Godly, pour la card v4 et les volets.
  - ✅ **Voies alignées, par rendement** : ① Bootstrap 5.3 mieux exploité (mode sombre natif
    `data-bs-theme`, offcanvas/toasts/accordéons, utilitaires) — zéro dépendance ; ② un **thème
    Bootstrap open source** déposé en local (Bootswatch ; **Tabler** = le plus proche de l'esprit
    « app dense à volets et cards » ; AdminLTE) ; ③ **web components sans framework** pour les
    briques que Bootstrap n'a pas (Shoelace / Web Awesome, Tom Select pour les sélecteurs riches)
    — vendorisables dans `staticfiles` ; ④ **htmx ou Alpine.js** = choix d'ARCHITECTURE à
    trancher par Fabien, pas un ajout de composant.
  - **Recommandation Claude** : ne rien importer avant d'avoir choisi UNE direction visuelle pour
    le système entier — thème Bootstrap cohérent + **tokens CSS dans `common/`** (c'est
    `CARD_DESIGN §9.3`, différé « fonctionnel d'abord ») appliqués aux cards et aux deux volets,
    puis quelques web components. Point de raccroche naturel : la card v4 (`CARD_DESIGN §11.11`),
    le skill `frontend-design` étant disponible pour cadrer la direction.
  - 🔄 **Tokens et thèmes : chantier OUVERT le 2026-10-17 → `§28`** (déclaration
    `common/themes.py`, valeurs `common/css/wama-theme.css`, card commune portée ; le mode natif
    `data-bs-theme` est son étape 2). *2026-10-26 : étapes 1 à 7 livrées du 17 au 20/10 — mode natif
    (`2da59a29`), clair, UGE et La Suite, choix au Profil, thème tiré d'une charte (`c2d4d812`).*

---

## 0. Dysfonctionnements connus — À corriger en priorité

> Niveau statut → suivi déplacé dans `PROJECT_STATUS.md` § « Bugs / dettes connus »
> (contrat des niveaux, 2026-07-20). Contenu d'origine archivé : `docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md`.

## 1. Conformité UI — WAMA App Conventions

> Référence : `WAMA_APP_CONVENTIONS.md` · Règle : ordre boutons `[⚙ Params] [▶ Start] [⬇ DL] [⧉ Dup] [🗑 Del]`

### 1.1 Bouton Dupliquer

✅ Toutes les apps (vérifié ; Composer confirmé 2026-07-03). Table figée archivée :
`docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md` — source vivante : `/apps/`.

### 1.2 Features transversales manquantes
| Feature | Statut | Apps concernées |
|---------|--------|-----------------|
| Import dossier récursif | 🔄 | ✅ Upload de dossier FileManager (webkitdirectory, filemanager.js:1665) + montages locaux/distants (fix CIFS 2026-07-20). **Architecture cible (Fabien 2026-07-20)** : monter un dossier (local ou serveur) puis « Envoyer vers » une app AVEC sous-dossiers depuis le filemanager — pas de zone de dépôt par app ; le studio doit pouvoir consommer ces dossiers. Reste : ~~« Envoyer vers » récursif (dossier entier)~~ ✅ 2026-08-13 (`d5fcd813`, `filemanager/views.py:1263`), ~~drag & drop de dossier~~ ✅ (`WamaFolderImport`, `1c6a515a`) — *relevé du 2026-10-26* |
| **Zone de staging (« À valider »)** | ⛔ **SUPPRIMÉE** | Décision 2026-06-29 (CARD_DESIGN §8.5) : PAS de staging — la card « nouveau » remplace ce besoin. Cette ligne annonçait à tort une généralisation à 9 apps (corrigé 2026-07-11). |
| **Transcriber — correction manuelle assistée IA** (éditeur onde + heatmap) | 🔄 Phases 1-2 LIVRÉES *(2026-10-26 ; la page est une SURFACE déclarée depuis le 2026-10-21, `e235ee0b`, routes de geste `urls.py:36-40` — `save_correction`/`save_meta`/`waveform_peaks` ci-contre n'existent plus ; Phase 2 complète, reste la Phase 3, `TRANSCRIBER_CORRECTION §8`)* | Référence : **`wama/transcriber/TRANSCRIBER_CORRECTION.md`** (inspiré Whispurge/Sonal). Livré : page `/transcriber/edit/<pk>/` + save_correction/save_meta/suggest_speakers/waveform_peaks (`urls.py:29-33`), champs `corrected_segments_json`+`correction_status` (migration 0010), cohérence par segment pour la heatmap. ~~Reste : Phase 2 heatmap (cf. doc de référence).~~ **Fait aussi** : défaut ASR VibeVoice→**Whisper large-v3** (artefact d'ordre, pas benchmark ; diarisation=pyannote ; 10<16 GB) + **word_timestamps** conservés en mémoire/segment (~~non persistés — pas de `words_json`~~ *persistés dans `segments_json` depuis, cf. §8 « mots CONSERVÉS » et `whisper_backend.py:295-300` — corrigé le 2026-10-31*, cf. §8 Phase 1). À évaluer : WhisperX/Canary-Qwen-2.5B/Granite 3.3 ; réparer Qwen3-ASR. Mener le transcriber au bout avant généralisation. |
| **Architecture UI « card-centric »** (card auto-suffisante + volet droit = inspecteur) | 🔶 Décidée | **Décision projet 2026-06** : voir **`CARD_DESIGN.md`** (§1quinquies preview 3 niveaux + §8.6 zones de dépôt — absorbe `CARD_CENTRIC_UI.md`, archivé `docs/construction/archive/` 2026-07-25). Livré depuis : preview 3 niveaux (1ᵉʳ consommateur transcriber), volet=inspecteur généralisé (5 apps portées, PROJECT_STATUS §21 ; **10/10** au relevé du 2026-10-26). **Reste** : preview complète dans le volet 🔄 (onglets visionneuse/volet, `78c4c084`), sélection en-têtes batch, ~~généralisation aux 5 apps non portées~~ ✅. |
| **Entrées d'une card EXISTANTE** (prompt, texte à traiter, fichiers : éditer et remplacer depuis la modale ⚙ et le volet) | 🔄 plan du 2026-11-25 confirmé ; un seul vocabulaire de ports livré le 2026-11-26 (`33fc383a4`) ; forme du texte DÉCIDÉE le 2026-11-26 (consigne en base, contenu saisi en fichier `.txt` sous `work_text`, contenu versé gardé tel quel ; option « résultat + entrées » au bouton ⬇) ; jeton `work_text` et lecteurs communs livrés, SYNTHESIZER basculé le 2026-11-26 (`7afac056d`, `6ea98ba0a`, `4d16597ef`, corpus `fc2fc5c76`), son pilote CLOS le 2026-11-28 (toute voix du catalogue et du corpus dit `work_text`, la tâche l'implique ; alias de transition retiré, `REMOVAL_LEDGER R256`) ; AVATARIZER le 2026-11-29 (son texte à dire devient un `.txt` de la table commune des entrées, la règle du contenu saisi passée au commun, le générateur suit ; son moteur 3D basculé le soir même, base synchronisée au démarrage complet, ancien nom `prompt` retiré — `REMOVAL_LEDGER R259`) ; un seul lecteur du texte d'un document le 2026-12-01 (`document_text.read_text`, `R262`) ; TRANSLATOR le 2026-12-01 (un port `work_text` saisi ou versé, rangé dans `source_document` par son brouillon, réglage « Texte à traduire » retiré, jumelle régénérée — `R263`) ; PyPDF2 désinstallé par la route (`R267`) ; PAROLES DU COMPOSER séparées de sa description le 2026-12-01 (un contenu `work_text` de la table commune, cache `lyrics` déclaré, saisi dans ⚙ ou versé, les modèles qui chantent le déclarent ; `composer/0037` à la relance — `R268`) ; ⏳ section Entrée, remplacement, paroles horodatées en entrée | Décidé depuis le 30/08 (`CARD_DESIGN §11.8` exigences 7-8, `§11.10` point 4), jamais construit pour les apps. Fondation livrée le 25/11 : lecteur des ports et table commune des entrées (`INPUT_MODEL_MATCHING §6.13`, l'avatarizer y est passé). Plan et avis du concile : même section — jeton `work_text`, section Entrée générée, remplacement avec péremption, description de l'anonymizer dans la card v4 |
| **Drag & drop appartenance batch** (entrer/sortir une carte d'un batch) | ✅ **2026-09-04** | Brique COMMUNE `wama-queue-dnd.js` (4 gestes + multi-sélection Ctrl/Maj), héritée par les 12 apps. ⚠ **« reste l'UI » était FAUX** : il manquait aussi l'ordre de niveau supérieur — colonne comprise (`QueueOrderMixin.queue_index`, 13 migrations, 6ᵉ tri « Manuel »), un 5ᵉ endpoint (`reorder_queue`), un 6ᵉ (`merge`, fusion STRICTE ≠ `consolidate` qui RANGE par nature), l'exposition des URLs au DOM, l'id de lot des cards unitaires, et l'adoption de la fabrique par l'anonymizer. *Un backend complet pour le geste A ne dit rien du geste B* — cf. `CARD_DESIGN §3bis`. SortableJS écarté (motifs consignés) |

> Lignes ✅ archivées : `docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md` — conformité vivante : `/apps/` (`get_conformity_summary`).

---

## 2. Refactoring — Unification `common/`

> Principe : tout code utilisé par >1 app va dans `wama/common/`. Zéro duplication.

| Élément | Statut | Fichier cible | Impact |
|---------|--------|--------------|--------|
| `keep_loaded` singleton pattern | ✅ *(2026-10-26)* | `common/backends/manager.py` — `BackendManager`, une instance par classe (2026-10-10, `b5d3a8d6`) ; ex-« Généraliser depuis Reader (olmOCR) » | Describer, Enhancer (Transcriber sorti de la liste : délégué à `select_model()` depuis 2026-07-24) |


> Briques ✅ archivées (`docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md`) — registre vivant :
> `WAMA_APP_GENERATION_ROUTE.md` (l'ancien `COMMON_REFACTORING.md` y est consolidé, archivé `docs/construction/archive/`).
### Templating générique — paramètres & composition (discuté 2026-06-16)

> Constat : l'affichage des paramètres est **hardcodé par app ET par template**
> (modale item/batch vs volet card/batch/file) → divergences inévitables (déjà constatées).

**A. Schéma de paramètres single-source ✅ (livré — cf. « État des mécanismes » ci-dessous, vérifié
2026-07-20 ; `init_from_schema` 10/10 au relevé du 2026-10-26)**
- Décrire les paramètres comme **donnée** (`wama/<app>/params.py` : champs name/type/label/
  help/choices/default/contexts), et **rendre toutes les surfaces depuis un seul moteur**
  commun (`WamaParams.render(container, schema, {context, values})` + inclusion Django +
  `WamaParams.read/apply`). Une édition du schéma → répercutée partout.
- Les divergences modale (`name=` pour POST) vs volet (`data-*` + état Django) deviennent des
  **affaires de contexte du moteur**, pas du markup dupliqué. **C'est l'évolution correcte de
  la décision « pas de partial commun »** (le problème était de copier du markup, pas la donnée).

**B. Génération automatique de templates (queues/console/about/help) — REJETÉ tel quel**
- ❌ Pas de **générateur** méta→template : piège « inner-platform » (la config devient un
  template, en pire). Les apps ont des spécificités réelles (édition Transcriber, micro temps
  réel, onglets diarisation, galeries…).
- ✅ **Composition pilotée par capacités** : les méta-infos d'`app_registry` (types d'entrée,
  formats de sortie via converter, modèles via model_manager, boutons d'action, `has_realtime`,
  `has_edit_page`, `instant_preview`…) **paramètrent/assemblent** les briques communes
  (`app_modern_base.html` + partials), elles ne les **génèrent** pas. Incrémental, app par app.

**Ordre** : A (schéma params, pilote Transcriber) → étendre `app_registry` (capacités) →
composition par capacités. Voir aussi §10.B (Translator) et §5b (sélection/descriptions).

**État 2026-07-01 + TÂCHE 1 (consolidation) :** A est **partiellement** déployé et les divergences
prévues sont **réelles** → il faut les inventorier avant d'en porter d'autres :
### État des mécanismes d'UI — voir PROJECT_STATUS §20 (source vivante)

Bloc d'état 2026-07-11 archivé (`docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md`). Corrections vérifiées 2026-07-20 :
- `UI_MECHANISMS_CONSOLIDATION.md` archivé (`docs/construction/archive/`, 2026-07-22) — consolidé dans
  `WAMA_APP_GENERATION_ROUTE.md` (facettes F1–F8). Reste = **dérouler** cette route (= H1.1 des Horizons).
- Plan « templating générique » (décision 2026-06-16 ci-dessus) : le volet **A est LIVRÉ**
  (`params.py` par app + `wama-params.js`/`WamaParams` + `initFromSchema` — vérifié 2026-07-20,
  briques présentes dans `common/static/common/js/`) ; ne restent que les convergences par app.
- Toujours ouvert : trancher le mécanisme de volet (initFromSchema vs render(panel)) pour
  synthesizer/avatarizer/composer ; `show_if` hardcodé enhancer à remplacer (WamaModelCaps
  niveau-champ) ; params.py anonymizer/imager consommés seulement par `apps.py` (détail
  inspecteur) — pas encore rendus par `WamaParams`.
  ✅ *Soldé — relevé du 2026-10-26* : `init_from_schema` 10/10 ; l'enhancer déclare `show_if` et
  `cap_from` au schéma (`enhancer/params.py:177`, `model_caps_ui` vrai).

---

## 3. Media Library

> ✅ Phases 1-4 + connecteurs providers **livrés** — état vivant : `PROJECT_STATUS.md §9`
> (NB divergence corrigée : Pexels/Openverse marqués ⏳ ici étaient livrés, vérifié 2026-07-09).
> Détail d'implémentation archivé : `docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md`. Reste ouvert (repris tel quel) :

### Phase 5 — Connecteurs avancés (restants) ⏳
- Unsplash · ccMixter (musique CC) · Mozilla Data Collective (voix, si API stable)
  — Pexels/Openverse retirés : livrés (PROJECT_STATUS §9)
  ✅ *2026-12-15, le commun d'abord (préalable d'Unsplash)* : chaque résultat porte la PAGE de
  l'œuvre (`SearchResult.source_url`, rangée dans `UserAsset.source_url` et validée http(s) —
  l'audit des licences l'affiche en lien) ; la banque est prévenue à l'import
  (`BaseProvider.notify_import`, vide par défaut — Unsplash l'exige par `download_location`) ;
  la description nomme la banque au lieu de « CC : <licence> » ; Pixabay sous sa « Pixabay
  Content License », plus « CC0 ». Gardes : `tests_providers.SourcePageTest`,
  `tests_download_guard.ImportProvenanceTest`.
  ✅ *2026-12-15, décision de Fabien sur la clé d'Unsplash* : « pour le moment une clé par
  utilisateur » — comme les quatre banques à clé (Pexels, Pixabay, Freesound, Jamendo :
  `UserProviderConfig`, chiffrée, saisie par chacun — `accounts.UserApiKey` depuis le 2026-12-24). ⏳ Une clé d'APPLICATION pour tout WAMA
  viendra si WAMA obtient sa propre adresse e-mail pour s'inscrire chez Unsplash ; aucune banque
  n'a aujourd'hui de clé d'instance (`MediaProvider` n'en porte pas). ⏳ Le connecteur lui-même.
  ✅ *Même jour, décision de Fabien* : l'import passe par LE geste d'ajout commun
  (`services.add_file_to_library` — formats de la nature, pivot, provenance validée, nom pris) au
  lieu d'un `UserAsset.objects.create` à côté ; la médiathèque admet `svg`, `tif`/`tiff` (image) et
  `ogv` (vidéo) — classés dans leur famille pour WAMA (`app_registry.VECTOR_IMAGE_EXTENSIONS`,
  `OGG_VIDEO_EXTENSIONS` : la nature, pas l'accueil des apps) ; la recherche ne propose plus ce que
  l'import refuserait (`natures.admitted_on_add`) ; l'aperçu commun montre l'icône au lieu d'une
  image cassée pour ce que le navigateur ne dessine pas (TIFF, HEIC — `isDrawableImage`).

### Phase 6 — Intégration cross-apps ⏳
- Imager : sélecteur image de style depuis médiathèque
- Avatarizer : sélecteur portrait de référence

## 4. Intégrations modèles AI — Ollama

> ✅ **Livré** (modèles installés, sélection par tier, wama-dev-ai opérationnel) — état vivant :
> `PROJECT_STATUS.md §2/§3`. Détail archivé : `docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md`.

## 5. Model Manager — Phase 2 : Veille automatique modèles 🔄

> Idée proposée le 2026-04-07. Complexité estimée : 2-3 semaines.
> *État au 2026-10-26* : la prospection À LA DEMANDE est livrée (« Prospecter », chaîne des rôles,
> candidats `is_proposed`, `2eacd031`) ; la tâche NOCTURNE de comparaison reste ⏳ (aucune entrée
> au `CELERY_BEAT_SCHEDULE`).
> *2026-10-29* : ✅ une mise à jour proposée puis INSTALLÉE succède à l'ancienne version partout où
> elle était choisie (`model_manager/services/succession.py`, `d84c401e`) ; l'installeur recommande
> la variante qui tourne et tient sur la carte, la désinstallation retire des choix des apps
> (`6d9b5cc1`). Le même jour, les TABLEAUX OFFICIELS (classement français de Linagora, tableaux
> d'auteurs figés à un commit) notent 30 modèles de plus (`233fd35a`) ; une description de
> remplissage n'écrase plus une vraie, et `describe_models` comble les autres depuis la fiche ou le
> web (`7f1165bf`). Détail : `PROSPECTION_PIPELINE.md §Session du 2026-10-29`.
> *2026-10-30→31* : ✅ l'indice d'AA est VERSIONNÉ (v5 ne se compare plus à v4, `a304adc1`) ; un
> étage « échelle commune » passe avant le rang centile (`0116608dc`) ; la variante qu'un fournisseur
> SERT se déclare (`SERVED_VARIANT`, ILaaS qwen3.8 en « xhigh », mesuré, `1521bdf34`). Le tirage de
> l'assistant reste gemma-4-31b, mesuré : `PROSPECTION_PIPELINE.md` point 7.
> *2026-11-02* : ✅ la marque de désinstallation tient à la synchro (`c2ac7a133`) ; une note
> qu'aucune source ne donne plus est gardée, marquée périmée (`3cf16f226`) ; `think=False` coupe la
> réflexion d'un modèle DISTANT par l'effort mesuré sur sa source, qui écrit aussi sa capacité
> `thinking` (`8c5c2019a`) ; la facette `models` d'une app unit ses lignes et ce qu'elle PROPOSE,
> et le corpus des apps suit chaque geste sur un modèle (`f125c0a0d`). Détail :
> `PROSPECTION_PIPELINE.md` points 2 (§Session du 2026-10-29) et 7.
> *2026-11-06* : ✅ les notes des modèles DISTANTS complétées par la route — les parenthèses d'un
> nom de banc qualifient la variante, pas le modèle (série Claude 5), aucun mot étranger dans les
> deux sens (« GLM 5.3 Prime » ne prend plus la note du GLM 5.3), deux `ALIAS` à taille unique
> (Mistral Small 3.2 et 4) : 213 → 224 lignes notées. ⏳ À décider : le tirage de l'assistant passe à
> `deepseek-v4-flash`, AA v5 notant gemma-4-31b au 2,2ᵉ centile — le rang centile compare deux
> populations. Détail : `PROSPECTION_PIPELINE.md §Session du 2026-11-06`.
> ✅ Tranché le soir même : le rang centile se lit dans la population la plus partagée du lot
> (tirage revenu à gemma-4-31b, `WAMA_QUALITE §0`) ; Claude 5 MESURÉ sur l'abonnement (modèle servi
> par alias, effort « high » des réglages du CLI) — les lignes `claude_code:*` sont notées, et
> l'abonnement ne sert que nommé, jamais au tirage (`WAMA_LLM §2ter`). ⏳ L'effort par défaut de
> l'API (`anthropic:*`) reste à mesurer.

### Concept
Tâche Celery nocturne qui compare les modèles installés dans WAMA avec les dernières
versions disponibles sur HuggingFace Hub et Ollama, et génère un rapport de recommandations.

### Architecture envisagée
```
Celery beat : 0 2 * * *
  → model_watcher_task()
      ├── Lire model_registry.py (source de vérité WAMA)
      ├── Interroger HF API (httpx) : /api/models?author=<org>&sort=lastModified
      ├── Interroger Ollama API : GET /api/tags (local) + ollama.com/library (scraping)
      ├── Comparer versions : installé vs. disponible
      ├── Classifier complexité d'intégration :
      │     drop-in      → même famille, même architecture (ex: gemma3 → gemma4)
      │     new-backend  → nouveau format mais compatible pipeline (ex: qwen3-vl)
      │     arch-change  → rupture d'architecture (ex: diffusers → gguf)
      └── Générer rapport JSON + notification admin Django
```

### Champs du rapport
```json
{
  "date": "2026-04-08",
  "updates": [
    {
      "current_model": "deepseek-coder-v2:16b",
      "proposed_model": "qwen3-coder:30b",
      "reason": "Meilleure qualité code + contexte 256K vs 48K",
      "integration_complexity": "drop-in",
      "disk_delta_gb": +9,
      "vram_delta_gb": -5,
      "wama_files_to_modify": ["wama-dev-ai/config.py", "wama/views.py"],
      "validation_required": true
    }
  ]
}
```

### Prérequis
- `httpx` (déjà en dépendances)
- Section "Veille modèles" dans l'interface `model_manager/`
- Système de notification admin Django (email ou dashboard)

---

## 5b. Model Manager — Fiabilité du catalogue + sélection centralisée

> Décidé 2026-06-16. **Le catalogue est la source de vérité ; s'il ment, il trompe
> l'utilisateur (page de gestion).** model_manager = cerveau/données ; common = glu.

> **Restes repêchés du handoff `REPRISE_2026-08-04`** (archivé 2026-08-18, `docs/construction/archive/`) —
> jamais repris ailleurs : ① `_PLAFOND_TIER` (plafonds VRAM des tiers LLM) reste EN DUR dans
> `common/utils/llm_utils.py`, calibré pour CE PC — à sortir en constantes/configuration ;
> ② `vram_gb` des modèles Ollama devrait se lire depuis `ollama list` plutôt que `/api/show`
> (budget faux) ; ③ motif **`select_progressif`** (répondre tout de suite avec un modèle léger
> pendant que le meilleur se charge en parallèle — exige un microservice) : idée consignée dans
> le seul handoff, jamais tracée comme chantier.
> ✅ *Relevé du 2026-11-10* : la découverte principale pose la taille d'`ollama list` en `vram_gb` (`vram_provenance='heuristic'`, `wama/model_manager/services/model_registry.py`).

### Fiabilité de la découverte — « constater, ne jamais deviner » (FAIT)
- **Bug whisper corrigé** : la détection devinait `faster-whisper-{model_id}` (=`...-large`)
  au lieu du réel `faster-whisper-large-v3` → faux négatif. Désormais via
  `_check_hf_model_downloaded("Systran/faster-whisper-<variante dérivée du hf_id>")`. ✅
- **Bug description Ollama corrigé** : `ollama list` a les colonnes `NAME ID SIZE`, le code
  prenait `parts[1]` (=ID) comme taille → `Ollama LLM (<hash>)` + `ram_gb=0`. Parsing
  robuste par regex (`\d+ (GB|MB|TB)`) + `disk_gb`/`ollama_id` dans extra_info. ✅
- **Principe à appliquer partout** : détecter par contenu (helper/`glob`/cache HF), jamais
  par reconstruction de nom. Audit fait : les autres apps utilisent déjà le helper/`glob`.

### Réconciliation automatique (FAIT)
- **Périodique (Celery Beat)** : `sync_models` toutes les `MODEL_SYNC_INTERVAL_SECONDS`
  (défaut 2 h, paramétrable/env), queue `default`. ✅
- **Au démarrage** : `model_manager.apps.ready()` dispatche une réconciliation non bloquante,
  dédupliquée multi-process (verrou cache Redis), prod-compatible (≠ `RUN_MAIN`). ✅
- **Watcher** : dev/`runserver` uniquement (prod couverte par démarrage + Beat). ✅
- **Commande `verify_models`** : rapport dry-run des écarts catalogue↔disque. ✅
- ~~**Cache `transcriber_backends_info`** vidé au `ready()` du transcriber (descriptions
  fraîches après redémarrage, sans vidage manuel). ✅~~ *Retiré (`REMOVAL_LEDGER R86`) : la liste
  des moteurs vient du catalogue (`transcriber/params.py:69`, `options_source="catalog"`) — corrigé
  le 2026-10-31.*

### À NE JAMAIS faire / à robustifier (⏳)
- **Ne jamais auto-supprimer les orphelins d'une source RÉSEAU sur « non découvert »** :
  Ollama tourne **côté Windows, hors WAMA** ; s'il est injoignable un instant → 0 découvert
  → un `clean=True` aveugle **viderait le catalogue**. → `clean=False` conservé.
- **(b) Clean gardé** : ne supprimer les orphelins d'une source que si **sa** découverte a
  réussi (liste non vide). ✅ 2026-08-23 (`7ff355fc`, `model_sync.py:112`) — plus strict que prévu :
  toute découverte incomplète suspend la réconciliation.
- **(c) Normaliser les tags `:latest`** dans la découverte Ollama (canon = sans `:latest`)
  pour éliminer les doublons (`mxbai-embed-large` + `mxbai-embed-large:latest`). ⏳
  (entremêlé avec la gestion des orphelins → à faire ensemble)
- **Modèles RECOMMANDÉS / non téléchargés à conserver** : la veille wama-dev-ai (§5/§6)
  produira des cartes de modèles **recommandés** (non présents sur disque, à télécharger à
  la demande admin). Le catalogue doit les **conserver** malgré la réconciliation → prévoir
  un statut/flag (`recommended`/`keep`, distinct de `is_downloaded`) que `clean` ne touche
  jamais. **À concevoir avec le système de veille.** ✅ *fait le 2026-06-24* (`2eacd031`) :
  `AIModel.is_proposed` (onglet « Proposés par IA »), exclu de la réconciliation (`model_sync.py:161`).

### Emplacements & catégories des modèles (chantier — récurrent depuis le début)
**Cause racine des mauvais emplacements / doublons** (constaté : `speech/kokoro`=4.9 Go,
`vision/sam`=3.6 Go gonflés de modèles étrangers — Qwen3-ASR, olmOCR, musicgen, pyannote, t5) :
`os.environ['HF_HUB_CACHE']` est **global au process** mais muté par-modèle et **lu en
concurrence par plusieurs threads** (le thread de préchargement Kokoro le pose à `kokoro_dir`
pendant qu'un autre thread charge pyannote/qwen/olmOCR → tout atterrit dans kokoro). Le
`try/finally` de restauration **n'est pas thread-safe**. + dépendances partagées (t5, bert)
dupliquées par app.
**Déclencheur principal supprimé (FAIT)** : le thread de préchargement Kokoro (mutateur
concurrent de l'env) a été retiré (vocalisation → microservice TTS). Sans concurrence, les
mutations d'env restantes sont séquentielles → risque de re-dump déjà fortement réduit.

**Dédup/migration FAIT** : commande `dedup_models` (dry-run par défaut ; `--apply` supprime
les doublons en gardant ≥1 copie ; `--move-misplaced` déplace, jamais supprime). Exécutée :
~9,56 Go récupérés (musicgen/t5/kokoro doublons) + 4 pyannote déplacés `speech/kokoro`→
`speech/diarization` (là où le diariseur les attend). ✅

**Fix durable systémique (⏳ — à faire délibérément, design validé 2026-06-17)** — distinguer :
- **Modèles principaux (catalogue)** → restent **catégorisés** `models/{category}/{family}/`
  via `cache_dir=` explicite (thread-safe). La catégorisation est PRÉSERVÉE.
- **Sous-dépendances transitoires** (t5, bert, tokenizers tirées en interne par un pipeline,
  PAS dans le catalogue, partagées entre modèles) → un **cache partagé unique**. La lib ne
  les route que par la var d'env HF → poser **`HF_HOME` UNE SEULE FOIS au démarrage** sur
  `AI-models/cache/huggingface/` (jamais re-muté par-modèle) → fin de la course env.
- Résultat : modèles bien rangés par catégorie + sous-deps regroupées (pas éparpillées).
  NB : `cache_dir=` est déjà passé dans la plupart des backends ; reste à retirer la mutation
  per-modèle de `HF_HUB_CACHE` et poser `HF_HOME` au démarrage.

> **🔄 ÉTAT MESURÉ le 2026-09-03 — le socle EXISTE, la dette est ailleurs.**
> `HF_HOME`/`HF_HUB_CACHE`/`HUGGINGFACE_HUB_CACHE` sont **déjà posés une fois au démarrage**
> (`wama/settings.py:165-167`, en `setdefault` vers `AI-models/cache/huggingface`) et **rien
> ne les neutralise** — aucun export HF dans `.env` ni dans `start_wama_prod.sh` (vérifié).
> Le reste du chantier est donc uniquement le RETRAIT des mutations per-modèle :
> **38 lignes mesurées** (inventaire par AST, bacs à sable exclus), **37 après le 1ᵉʳ pas**.
>
> **⚠⚠ Le partage principal/sous-dépendance est PROUVÉ, pas supposé** (sonde non destructive
> sur `table-transformer`, process jetable) : le modèle PRINCIPAL se résout par `cache_dir=`
> (il est absent du cache partagé et le chargement passe), le **backbone timm** se résout par
> `HF_HUB_CACHE` (chargement en `LocalEntryNotFoundError` quand on pointe la variable sur un
> dossier vide, `cache_dir=` inchangé). *La var d'env emporte les sous-dépendances dans le
> dossier du modèle principal — c'est le mécanisme exact du défaut.*
>
> **1ᵉʳ pas livré** : `common/backends/table_transformer_backend.py` — mutation retirée,
> test sur poids réels **6/6 `OK` avant ET après**. Résidu créé par l'ancien routage :
> `REMOVAL_LEDGER R47`.
>
> **Garde livré** : `wama/common/tests/tests_hf_cache_routing.py` — compte les mutations **par AST**
> (un grep compterait les mentions en commentaire), budget **37**, **ne peut que descendre**,
> et vérifie que le socle pose bien les 3 variables. ⚠ Il TRIE, il ne conclut pas : « pas de
> `cache_dir=` dans la fonction » ≠ « non retirable » — chaque site se lit (triage : 12 lignes
> avec `cache_dir=` dans la même fonction, 25 sans).
>
> *Trois traces antérieures du même défaut, à citer si quelqu'un doute de l'enjeu* :
> `wama/views.py:223` (dump de modèles dans speech/kokoro), `start_wama_prod.sh:271`
> (`--workers 1` du service TTS déclaré STRUCTURANT à cause de cette course), et la commande
> `dedup_models` née comme « séquelle de la course `os.environ['HF_HUB_CACHE']` ».
>
> **🔴 CAUSE RACINE RETIRÉE le 2026-09-03 (soir) — elle était DOCUMENTAIRE.** `AGENTS.md`
> **prescrivait** la mutation comme « pattern obligatoire » tout en se déclarant transitoire :
> tout nouveau modèle réintroduisait donc le défaut **en étant conforme**. Le pattern est
> désormais `cache_dir=` seul, muter l'environnement est explicitement INTERDIT, et la ligne
> « laisser un modèle se télécharger dans le cache partagé = interdit » a été retirée — elle
> était FAUSSE pour les sous-dépendances, et c'est cette confusion qui justifiait la mutation.
>
> **DÉTECTEUR livré** : `manage.py check_model_layout` — « aucun snapshot ÉTRANGER dans un
> dossier de famille ». Il regarde le DISQUE, donc **sans GPU ni test par backend** : décisif,
> puisque **aucun des 18 backends porteurs d'une mutation n'a de test de chargement sur poids
> réels** (mesuré). C'est lui qui rend le portage prouvable — retirer, lancer l'app, rebalayer.
> Mesure à la livraison : **8 étrangers → 5** (restent `t5-base`/`t5-large` dans
> musicgen/audiogen, `Qwen2.5-1.5B` dans vibevoice, `resnet18` dans table-transformer) ; les
> composants légitimes sont ~~DÉCLARÉS dans `common/utils/model_locations.COMPOSANTS_DECLARES`~~
> DÉRIVÉS du catalogue (`model_locations.composants_declares()`, `model_locations.py:84`, lu dans
> `AIModel.composition['components']` — corrigé le 2026-10-31).
> Il révèle aussi **22 verrous `.locks` orphelins** — dont **11 dans `speech/kokoro`** — qui
> datent les contaminations passées : *on a nettoyé, la cause est restée, ça a repollué.*
>
> **Reste, dans l'ordre** : ① la brique commune côté CHARGEMENT (11 résolveurs maison
> coexistent, `model_dir()` ne sert que l'installeur) ; ② les 37 mutations ; ③ le ménage des
> 5 étrangers, APRÈS le portage de leur backend.
>
> ✅ **MESURÉ le 2026-09-14 — ② et ③ sont SOLDÉS** (le bloc ci-dessus est l'état du 03/09) :
> budget de mutations **0** (`tests_hf_cache_routing`, par AST, jeton compris) ; importer
> `wan_video_backend`/`hunyuan_video_backend` ne touche plus l'environnement (même test) ;
> `check_model_layout` : **aucun snapshot étranger**. **① reste** : les résolveurs maison côté
> chargement — les six `setup_hf_cache_for_*` de l'imager (ils ne rendaient plus qu'un chemin,
> AUCUN appelant dans le code versionné ; la jumelle `imager_01`, non versionnée, garde sa copie)
> sont retirés ce jour (`REMOVAL_LEDGER R61`).
> ⚠ **Relevé, NON corrigé** : `model_manager/services/bench.py:84-89` charge un candidat du banc
> par `hf_id` SANS `cache_dir=` — un modèle PRINCIPAL qui atterrirait dans le cache partagé
> (levier A non tenu) ✅ *corrigé le 2026-09-14* (`56d7b8b3`, `bench.py:103-116`) ;
> `model_manager/services/benchmark_sync.py` y tire des JEUX DE DONNÉES
> de classement (pas des modèles : hors du périmètre de la règle, à confirmer).
> ⚠ Soldé ≠ mort : les FAMILLES Wan (FastWan 2.2, 23 Go au catalogue) et Hunyuan
> (HunyuanImage 2.1, 50 Go) sont vivantes ; seules les classes VIDÉO sont `DEPRECATED`.
>
> 🔄 **Remesuré le 2026-11-03** (audit du cache demandé par Fabien) : mutations toujours **0**,
> aucun verrou orphelin postérieur au 21/07, `$HOME` sans poids. Mais trois trous, soldés le jour
> même : ⓐ une lib qui tire un fichier par son NOM échappe aux deux gardes — les voix de Kokoro
> partaient au cache partagé (`R213`, levier B par fichier : `kokoro_backend.local_voice`) ;
> ⓑ la synchro REMPLAÇAIT la composition au lieu de la fusionner, et 10 lignes avaient perdu leurs
> composants depuis le 31/10 (`model_sync.merged_composition`, lignes réparées par
> `write_back_model` depuis les manifestes de HEAD) ; ⓒ le détecteur jugeait sur le NOM du dossier
> et ne voyait pas les `datasets--` (`model_locations.expected_snapshots`). Restes retirés : 3,8 Go
> (`R214`). `check_model_layout` : 4 → **0**.

**Chemins dérivés de la CATÉGORIE** (🔄 — helper `model_dir()` livré le 2026-06-17, `f63984af` ; reste
son adoption au CHARGEMENT, ① ci-dessus) : `models/{category}/{family}/` où `category` =
`ModelType` (source unique, model_manager). Helper unique `model_dir(category, family)` →
`MODEL_PATHS` + `model_config` + découverte + `cache_dir=` en sortent.
- **Enums `ModelType` unifiés** : `services/model_registry.py` avait déjà `MUSIC`/`OCR` ;
  ajoutés à l'enum DB `models.py` (migration 0004). ✅
- **Renommer pour coller à la catégorie** : `vision-language`→`vlm`, `reader`(=nom d'app)→`ocr`.
  `music` est déjà correct. YOLO garde sa nomenclature interne dans `vision/yolo/`. ✅
  (`model_locations` : alias `vision-language`→`vlm`, `reader`→`ocr` ; sur disque `vlm/` et `ocr/`).
- Speech reste une catégorie large (familles whisper/kokoro/diarization/qwen_asr) — **pas** de
  sous-catégorie TTS/ASR (peu de modèles, couche d'orga inutile à cette échelle).

### 🎛 Gouvernance des ressources (GPU/CPU/RAM) — `common/services/resource_governor.py`

> ✅ **2026-11-03** : décharger UN modèle atteint enfin le process qui le tient (`unload_resident`, demande ciblée du canal des tenants) ; le service privacy est tenant. ⏳ Libre vu du worker GPU à mesurer (`PROJECT_STATUS §PALIER 2026-11-03 (nuit, suite)`).

> **DOMICILE UNIQUE de toute logique d'allocation.** Créé 2026-07-29 pour arrêter la dispersion
> (plafond CUDA posé sur UN chemin de chargement, registre d'unloaders local à un process,
> sérialisation GPU cachée dans un flag CLI de `start_wama`). Si tu cherches « où
> limiter/réserver/prioriser » : ce fichier, et nulle part ailleurs.

**Décision d'architecture — PAS d'outil externe (analysé 29/07/2026).** Ray / Slurm / Triton /
Kubernetes+Kueue ont été confrontés au besoin réel. La sérialisation GPU **existe déjà** (worker
`gpu` en `--pool=solo --prefetch-multiplier=1` : une tâche à la fois, 11 apps et tous utilisateurs
confondus). Le manque n'est pas un ordonnanceur mais le fait que ce verrou est **invisible, non
priorisable et percé**. Empiler un second runtime pour de la sémantique que Celery+Redis expriment
déjà coûterait plus qu'il ne rapporte. **Ray redevient le bon choix au passage multi-GPU /
multi-nœuds (R760xa)** — d'où l'intérêt de tout centraliser ici : la bascule se ferait dans ce
fichier, pas dans les 11 apps.

**✅ Livré 2026-07-29**
- `configure_cuda_process()` — plafond allocateur CUDA (95 % du physique) **par PROCESS**, câblé
  aux 3 familles : signal Celery `worker_process_init` (`wama/celery.py` — couvre le pool `solo`
  ET chaque enfant `prefork`), `common/apps.py::ready()` (workers gunicorn), `startup` du service
  TTS. Corrige le défaut de la v1, posée dans `MemoryManager.apply_memory_strategy` : elle ne
  couvrait que la voie diffusers de l'imager, alors que transcriber/vibevoice, reader/olmocr,
  describer, avatarizer et imager ltx/cogvideox font `.to('cuda')` en direct.
- **Registre VRAM PARTAGÉ (Redis)** — `reserve_vram` / `release_vram` / `reserved_gb` /
  `effective_free_gb`, visible de **tous** les process. Comble l'angle mort identifié : le service
  TTS (uvicorn:8001) détient de la VRAM hors du verrou Celery et échappait au reclaim. TTL
  d'expiration + purge des lignes d'un process mort sans libérer (kernel panic, kill -9).
- `ensure_free_vram()` consulte désormais ce registre (`MemoryManager._free_vram_gb`) : le pilote
  seul ne voit que le présent et ignore qu'un autre process s'apprête à prendre 18 Go.

**✅ Complété 2026-08-12 — le registre dit désormais QUOI, pas seulement COMBIEN**
- La clé d'owner porte le **modèle** (`<backend>:<pid>#<model_key>`) : le registre ne savait dire
  que « tel backend détient 8 Go dans tel process ». La clé catalogue se reconstitue sans table de
  correspondance (`AIModel.model_key` = `<source>:<model_id>`, `_app_of()` + `_current_model`).
  Séparateur `#` car les clés catalogue contiennent des `:` (`anonymizer:yolo:yolo11n.pt`).
  🔴 **CONSTAT PÉRIMÉ depuis le 2026-09-08 — MESURÉ le 2026-09-14.** `_app_of()` déduit la source
  du CHEMIN du module (`common/backends/base.py`) ; depuis `397cbe25` (« 11/11 au substrat ») tous
  les backends vivent sous `wama/common/backends/`. Mesure en lecture seule sur la base : **les
  101 modèles qui résolvent un backend publient `common:<id>`, 0 rejoint sa clé catalogue** ; le
  registre vivant portait `…KokoroOnnxBackend:9777#common:kokoro-onnx` quand le catalogue connaît
  `synthesizer:kokoro` et `huggingface:onnx-community/Kokoro-82M-v1.0-ONNX` (source ET identifiant
  divergent). Effets : `prefer_loaded`, le `is_loaded` rabattu du model_manager et
  `_overlay_residency` ne voient plus aucun backend du contrat ; l'unloader s'enregistre sous
  `common`, donc « décharger un modèle inactif » décharge TOUS les backends du process.
  ⚠ Le lien modèle → backend est sain (`backend_for_model` : moteur déclaré + `SUPPORTED_MODELS`) ;
  c'est le chemin INVERSE — la publication au registre — qui n'a pas suivi le déménagement.
  ✅ **Corrigé le 2026-09-14 (soir, GO Fabien).** Le backend publie ce qu'il sait — sa classe (déjà
  dans l'owner) et `@<nom local>` — et la clé se résout à la LECTURE
  (`backends.manager.catalog_keys_for_owner`) : le service TTS publie mais n'a pas d'ORM, tous les
  lecteurs de résidence en ont un. Règle = la moitié inverse du lien de `backend_for_model` : parmi
  les modèles que la classe exécute, celui que le nom désigne (identifiant, dernier segment,
  `hf_id`, fin de `hf_id`) ; une classe à un seul modèle le désigne d'office (23 classes sur 34).
  Le reclaim passe au grain du MODÈLE (`unload_live_backends`) : `release_vram(exclude=…)` épargne
  de nouveau le propriétaire. Détail : `PROJECT_STATUS §PALIER 2026-09-14 (soir) « CLÉ »`.
- `resident_models()` → `model_key` → Go, et `idle_models(seuil)` via `mark_used()` émis par
  `_wrap_process` (hash Redis **séparé** `wama:vram:last_used` : un 3ᵉ champ dans la ligne de
  réservation aurait été lu comme illisible → périmé → **purgé**, effaçant une réservation vivante).
- **Lecteurs branchés** : `select_model(prefer_loaded=True)` — inerte jusque-là, car
  `AIModel.is_loaded` n'est écrit par personne et un singleton Python ne traverse pas les process —
  et `api_models_db` / `api_idle_models`. Rabattu à la **LECTURE**, jamais écrit en base : un
  booléen en base resterait bloqué à `True` si un worker mourait en tenant un modèle.
- **Le service TTS déclare enfin** (il ne posait que `configure_cuda_process`, qui borne son process
  sans informer les autres) : empreinte mesurée + battement 10 min, faute de quoi un modèle résident
  sans limite de durée — Kokoro depuis le 12/08 — verrait sa ligne expirer au bout d'une heure.
- ⚠ **Reste** : le DÉCLENCHEMENT du déchargement demeure intra-process (`release_vram()` itère les
  unloaders du process courant), donc « Clean Idle » depuis le web ne peut pas décharger un modèle
  tenu par un worker Celery. Canal de requête inter-process : conçu, non implémenté.
  ✅ *Livré le 2026-09-20* (`5833f07d`, `resource_governor.request_release` /
  `serve_release_requests`) — cf. B1 ci-dessous.
- **Priorités CÂBLÉES** (2026-07-29) — `APP_TIERS` (paliers nommés `lab` / `haute` / `normale` /
  `basse`) + `celery_priority_for()`, injectées dans `CELERY_TASK_ROUTES` et activées par
  `CELERY_BROKER_TRANSPORT_OPTIONS = {queue_order_strategy: 'priority', priority_steps: …}`.
  **WAMA-Lab prioritaire** : cam_analyzer/face_analyzer passent devant tout, imager en dernier.
  ⚠ **PIÈGE MAJEUR — dans le transport Redis la priorité est INVERSÉE : `0` = LE PLUS
  PRIORITAIRE** (Kombu crée une liste par palier et consomme la première non vide), à l'inverse
  d'AMQP où 9 est le plus prioritaire. Une première version de la table écrivait `cam_analyzer: 9`
  en croyant le prioriser — c'était exactement l'inverse. D'où les **paliers NOMMÉS** : plus aucun
  nombre n'est écrit à la main, `celery_priority_for()` est le seul endroit qui connaît
  l'inversion. `priority_steps` et `sep` doivent rester identiques producteur/consommateur (tout
  vient de `settings.py`, donc garanti).
  ⚠ **La priorité RÉORDONNE la file, elle ne PRÉEMPTE PAS** : le worker `gpu` étant en
  `--pool=solo`, une tâche imager déjà EN COURS n'est pas interrompue par l'arrivée d'une tâche
  lab — celle-ci passe devant les tâches en ATTENTE.
- **Déclaration AUTOMATIQUE des empreintes** (`common/backends/base.py`) : `__init_subclass__`
  enveloppe les `load()` / `unload()` de **toute** sous-classe de `BaseModelBackend`, présente et
  à venir — un backend futur hérite du mécanisme sans que personne n'y pense. L'empreinte
  déclarée est **MESURÉE** (delta `torch.cuda.memory_allocated()`), avec repli sur
  `recommended_vram_gb` si la mesure n'est pas concluante (< 0,1 Go = chargement paresseux) ; la
  mesure prime volontairement sur le déclaratif, puisque c'est l'écart preset 16 Go / réel 38,1 Go
  qui a fait paniquer le noyau le 29/07. N'enveloppe que les méthodes définies par la classe
  elle-même (sinon un héritage à 2 niveaux — imager : Base → ImagerBase → concret — compterait
  l'empreinte deux fois). Aucune erreur du gouverneur ne peut faire échouer un chargement.
- 22 assertions (registre multi-process, non-double-comptage au rafraîchissement, purge des
  périmées, tolérance aux lignes corrompues, idempotence, enveloppe des backends, héritage à
  2 niveaux, chargement en échec).
  🔴 **INTROUVABLES le 2026-09-14** : aucun `tests*.py` versionné n'appelle `reserve_vram`, ne lit
  `wama:vram:*` ni n'enveloppe un backend pour observer le registre. Même constat pour les
  « 14 assertions » du routage ci-dessous. Première garde versionnée du registre :
  `wama/common/tests/tests_vram_ledger.py` (2026-09-14).

**✅ Revérifié et réparé 2026-09-14 — la COMPTABILITÉ** (cartographie approfondie demandée par
Fabien avant d'activer `vram_needed` ; détail et mesures : `PROJECT_STATUS §PALIER 2026-09-14
« GOUVERNEUR »`)
- **Double comptage soldé.** Le registre ne distinguait pas une ANNONCE (posée avant d'allouer :
  sous-processus, juge de prospection, embedder) d'une empreinte MESURÉE après chargement
  (`_wrap_load`). `effective_free_gb`, `MemoryManager._free_vram_gb` et `get_free_vram_gb`
  retranchaient tout, résidents compris, alors que leurs sondes les voyaient déjà. Désormais le
  hash séparé `wama:vram:allocated` (owner → pid) marque les empreintes mesurées par l'allocateur
  torch, et `unseen_reserved_gb(probe)` ne rend à chaque sonde que ce qu'elle ne voit pas :
  `'driver'` → les annonces ; `'process'` → tout sauf les empreintes de ce process. Ollama hôte,
  sous-processus et valeurs déclarées restent des annonces (prudence : sous WSL2, ce que
  `mem_get_info` voit des allocations de l'hôte n'est pas mesuré — ⚠ mesuré le 2026-10-20 : RIEN,
  0 Mio au pilote pour 1 906 pris à la carte ; la ligne de l'Ollama hôte est donc la seule trace
  de ses modèles, une par modèle, `WAMA_MEMORY §7sexies.1`). L'exclusion
  `celery-gpu:<pid>` (clé jamais publiée) et `MemoryManager.vram_owner()` sont retirées. La piste
  `min(libre pilote, total − réservé)` notée le matin même a été ÉCARTÉE : elle surestimait le
  libre dès qu'une annonce coexistait avec une occupation hors registre.
  ⚠ **Le libre se lit à la CARTE depuis le 2026-11-04** (bloc « 2026-11-04 — le libre d'une
  décision » plus bas) : `'driver'` est devenue `'card'`.
- **TTL : un détenteur vivant ne perd plus sa ligne.** Battement commun
  `base.start_reservation_heartbeat` — service TTS ET `worker_process_init` des workers Celery,
  qui n'en avaient pas ; `vram_reservation` rafraîchit sa ligne tant que le bloc dure (audio.cpp
  dépassait le TTL) ; la réservation du rappel mémoire expire avec la résidence Ollama
  (`expires_in_s`, 5 min) au lieu de survivre une heure ; `MemoryManager.unload_model('ollama:…')`
  et olmOCR retirent la ligne du modèle qu'ils déchargent (convention unique `ollama_host_owner`) ;
  la résidence Ollama est rafraîchie toutes les 10 min (tâche `model_manager.refresh_ollama_residency`,
  beat) — la synchro du catalogue seule tournait toutes les 2 h, au-delà du TTL.
- **Inactivité.** Libérer ou purger une ligne emporte usage, marqueur et chargement : un modèle
  rechargé n'hérite plus de l'inactivité de sa vie antérieure ; un modèle jamais utilisé compte son
  inactivité depuis son CHARGEMENT (`wama:vram:loaded_at`), plus depuis l'horodatage que le
  battement réécrit.
- **`_wrap_load`.** Un rechargement idempotent garde la valeur mesurée (la déclarée l'écrasait) ;
  rien n'est réservé dans un process sans CUDA ni pour un backend qui se déclare sur CPU ; un
  `load()` refusé ne rend plus le backend résident. Un `unload()` qui lève GARDE sa ligne — voulu :
  rien ne prouve la VRAM rendue.
- **Gardes** : `wama/common/tests/tests_vram_ledger.py` (22 tests, sans GPU). Non-vacuité prouvée par
  3 mutants réinjectant chaque défaut (double comptage 7 rouges, libération sans annexes 4,
  ancienne logique `_wrap_load` 4) — la contre-épreuve a d'ailleurs révélé deux tests qui
  bouclaient sur la constante du code testé, corrigés.
- 🔴 **NOMMÉ, NON CORRIGÉ** :
  ① ~~**clé de modèle publiée** `common:<id>` pour les 101 modèles résolus (constat ci-dessus) —
    correctif GLOBAL : la clé doit venir du catalogue, pas du chemin du module~~ ✅ **corrigé le
    même soir** (résolution à la lecture, reclaim au grain du modèle — constat ci-dessus) ;
  ⓟ **provenance de la VRAM — ✅ le même soir (GO Fabien)** : la mesure au chargement est rendue
    au catalogue dans un champ SÉPARÉ, `extra_info['vram_measured']` (dernière, maximum, nombre
    de relevés, date ; clé collante de la synchro). `vram_gb` reste la valeur déclarée/estimée
    que la découverte réécrit et que le tirage lit. Chaîne : `_wrap_load` (mesure FRAÎCHE
    seulement) → `resource_governor.record_measured_vram` (survit au déchargement) → tâche
    `model_manager.persist_measured_vram` (10 min) → `ModelSyncService.persist_measured_vram`.
    ⚠ Second mesureur depuis le 2026-10-20 : `ModelRegistry.measure_ollama_load` (l'écart de la
    CARTE autour d'un chargement de l'Ollama hôte, que l'allocateur torch ne voit pas), branché sur
    les espaces de vecteurs, puis le soir même sur les conversations (`llm_utils.ollama_chat`, le
    tour de l'assistant, le client de vision `vision_probe` que le Describer emprunte, la chauffe
    du banc) par `ollama_host.measured_load` —
    `WAMA_MEMORY §7sexies.1`.
    Lecteurs : `check_model_completeness` (sort de `vram_never_measured`, axe `vram_under_declared`
    — les axes portaient des noms français jusqu'au 2026-09-20, traduits en BLOC sur décision de
    Fabien : « on n'introduit pas de français, on traduit l'ensemble »),
    inspecteur du model_manager. Brancher la mesure sur le TIRAGE reste une décision à part ;
  ② ~~le squelette ne pose jamais RUNNING (le commentaire « `progress(0)` bascule l'item en
    RUNNING » de `task_skeleton.py` est faux : `TaskContext.progress` n'écrit que cache et
    `progress`) — un item différé resterait affiché `AWAITING_RESOURCES` pendant son exécution~~
    ✅ **corrigé le même soir** : un item RE-LIVRÉ après un report bascule en RUNNING avant le
    traitement ; un report ANNULÉ entre-temps (plus en `AWAITING_RESOURCES`) n'est pas traité ;
    commentaire rectifié. ⚠ RUNNING reste posé par les VUES au premier lancement — c'est ce qui
    rendait ce défaut invisible sur les cards (`vram_needed` n'étant adopté par personne) ;
  ③ `vram_needed` : 0 appelant — suit le PORTAGE des 7 apps au squelette ; ✅ *2026-10-14*
    (`5cc7ab57`) : le besoin se DÉRIVE du modèle de la card (`task_skeleton._vram_need`) ;
  ④ « libérer avant de différer » et décharger le service TTS avant une tâche « toute la VRAM » :
    DÉCISIONS, pas réparations. Sur le poste de dev, le revert `1b1546d9` (24/07) a établi que
    décharger JUSTE avant une grosse allocation CUDA (churn sous WDDM) gelait l'hôte ; le service
    TTS n'a aucun endpoint de déchargement et garde Kokoro résident par déclaration
    (`keep_resident`). En Linux natif (la cible), la contrainte WDDM disparaît et la question se
    repose.
    ✅ **TRANCHÉ par Fabien le 16/09** (détail `PROJECT_STATUS §PALIER 2026-09-19 « GOUVERNEUR »`) :
    le déchargement COMPLET (TTS, assistant, résidents des workers) est PERMIS, mais **seulement si
    la VRAM est saturée** — jamais systématique ; sur un serveur de prod suffisamment doté, rien
    n'est déchargé. Séquence : attente `AWAITING_RESOURCES` tant qu'une tâche tourne ou qu'un
    service sert → tout décharger → attendre que le pilote rende la mémoire → exécuter → recharger.
    **Le gouverneur décide, tous les chemins passent par lui** ; les services se DÉCLARENT (occupé ?
    décharger ? recharger ?) — rien n'est câblé en dur, un service futur s'inscrit sans le toucher.
    Deux délais : attente avant démarrage ILLIMITÉE ; contrôle de durée d'un traitement, 30 min par
    défaut, réglable par utilisateur (et par type de tâche). Curseur rapide/qualité généralisé à
    toutes les apps média, « vision » (anonymizer) remonté au commun.
    ⭐ **B RESTRUCTURÉ EN TROIS ÉTAGES (Fabien, 2026-09-20) — et le « tout décharger » REFORMULÉ.**
    Cartographie préalable confrontée aux lignes : le registre partagé sait QUI tient QUOI
    (`resident_models` :358, `idle_models` :577) ; le déchargement existe mais reste LOCAL au process
    (`base.unload_live_backends` :93, `release_vram`/`ensure_free_vram`, `aggressive_cleanup`) — le
    canal inter-process est le trou central ; le service TTS n'a aucun endpoint de déchargement et
    garde ses `keep_resident` ; `_differer_faute_de_vram` ne libère rien, `vram_needed` a 0 appelant ;
    aucune limite de durée nulle part (`time_limit` : 0 occurrence) ; `fits_full_gpu` (R46, 0
    consommateur) porte le test « tiendrait seul ». **Angles morts mesurés** : le repli Kokoro de
    gunicorn charge `KModel` hors contrat (`wama/views.py:254`, aucune ligne au registre) ; les modèles
    hors contrat de `_VRAM_UNLOADERS` ; les DEUX Redis du PC de dev (D) ; et le registre connaît les
    MODÈLES résidents, pas les TÂCHES en cours (lues dans les statuts `RUNNING` des tables d'app).
    **③ reformulé par Fabien** — trois cas, pas deux : (a) le pic ne tient pas même SEUL (> VRAM
    totale) → **non sélectionnable** par l'auto-sélection (filtre sur le pic vs total) et **lancement
    refusé en le disant**, avant tout report ; (b) tient seul, pas maintenant → attente
    `AWAITING_RESOURCES` **automatique et illimitée**, résidences libérées d'elles-mêmes, la card dit
    POURQUOI (qui tient combien) ; (c) libérer TOUTE la carte → **sur demande et acceptation
    EXPLICITES de l'utilisateur** depuis la card en attente (« Libérer la carte et lancer »), jamais
    d'office — la saturation PROPOSE, elle n'autorise plus ; en prod un réglage d'instance restreint
    qui a ce bouton. *Le geste qui pouvait couper la voix de l'assistant à un collègue disparaît.*
    - **B1 — le socle (✅ LIVRÉ le 20/09 pour le commun — détail `PROJECT_STATUS §PALIER 2026-09-20
      « GOUVERNEUR B1 »` ; reste l'ADOPTION : ~~`vram_needed` imager vidéo/composer~~ ✅ dérivé
      (`5cc7ab57`), `app`/`pk` à l'include de card, ~~champ « durée max » du PROFIL (la durée par
      MODÈLE existe au model manager)~~ *sans objet depuis le 2026-12-23 : la durée max d'un
      traitement est CALCULÉE et se règle sur la page « Seuils et limites », la durée par modèle
      est retirée (`REMOVAL_LEDGER R315`)* ; angles morts Kokoro-gunicorn et
      `_VRAM_UNLOADERS`)** : registre COMPLET (angles morts + ligne « tâche en cours »
      posée par le squelette) ; canal de requête inter-process sur Redis, lu dans le battement déjà
      commun (`start_reservation_heartbeat`, TTS + workers) — un tenant se DÉCLARE en montant le
      battement (nom, occupé ?, résidents à recharger), aucun service en dur ; « occupé » = usage
      < N s (`last_used`) ou verrou déclaré (`_engine_lock` du TTS) ; attente illimitée ; libération
      explicite puis RESTAURATION (le TTS recharge ses `keep_resident`, Ollama/workers au prochain
      usage) ; assistant MUET par drapeau du gouverneur lu par `ai_chat`/`kokoro_tts` (message
      d'attente automatique) ; durée max d'UN traitement (table par type de tâche dans le gouverneur,
      à côté d'`APP_TIERS`, surcharge `UserAppSetting('common', 'max_task_minutes')`, 30 min —
      *remplacée le 2026-12-23 par une durée CALCULÉE sur le travail prévu de chaque étape, réglée sur
      la page « Seuils et limites » : `PROFILES_PERMISSIONS §3`, `REMOVAL_LEDGER R315`*) —
      `soft_time_limit` à MESURER avec `--pool=solo` avant de choisir, sinon garde-temps du
      squelette ; information systématique sur la card. Adoptants imager vidéo + composer :
      `vram_needed` dépend du pic (sœur) et du portage de ces apps (autres sessions).
      *Relevé du 2026-11-10* : l'angle mort `_VRAM_UNLOADERS` est fermé depuis le 2026-09-20 (`resource_governor.contract_tenant`) ; reste Kokoro-gunicorn.
      *2026-12-22 (Fabien : « l'utilisateur accepte d'attendre la fin des tâches précédentes pour un
      déchargement complet »)* — trois écarts au cas (c), mesurés et corrigés : ① un tenant qui
      répondait « occupé » ne reprenait JAMAIS la demande (`serve_release_requests` sautait tout
      acquittement) : il se décharge désormais à la fin de sa tâche, tant que la demande vit ;
      ② l'accord d'une card était retiré après une libération qui n'avait pas suffi, la card retombait
      dans l'attente simple : il vaut jusqu'au départ de l'item ; ③ les tâches de DÉVELOPPEMENT
      portent l'accord (`role_utils.DEVELOPMENT_RELEASE`, R314) — l'assistant, jamais. Gardes :
      `tests_vram_governance`, `tests_vram_wait.ThreeCasesTest`, `tests_dev_ai_bridge.RoleGpuGuardTest`.
      *Relu à contexte neuf le même jour* — quatre reprises : une demande COMPLÈTE ne lisait que ce
      que le tenant déclare (`is_busy`), jamais faux pour un worker : il se serait déchargé sous sa
      propre tâche ; les deux chemins lisent désormais la même chose (`_at_work` : déclaré, dernier
      usage, tâche posée par le squelette). L'accord n'envoie plus de demande à chaque tentative (le
      service de voix se déchargeait et se rechargeait toutes les 45 s, le worker dormait 120 s,
      l'assistant restait muet) : la card et la tâche de développement ATTENDENT sans rien demander
      que les tâches des autres process finissent (`gpu_is_busy`), puis UNE demande, close dès que
      chaque process qui tient une ligne et ÉCOUTE a répondu (`obtain_vram(stop_once_answered)`) —
      une ligne d'un process qui n'écoute pas ne fait plus attendre. Le mode dépannage d'un rôle
      attend au plus ce que la carte vidée offre (`card_ceiling_gb`), une fois `--wait-max`, pas
      deux. Un refus « ne tiendra jamais » retire l'accord.
      ~~⏳ À trancher : une card ANNULÉE pendant qu'elle attend avec un accord le garde (24 h).~~
      ✅ **Tranché par Fabien le soir même** (« une card annulée est annulée, il n'y a rien à
      garder ») : arrêtée, en échec ou retirée, la card perd son accord
      (`process_control.withdraw_release_grant`, appelé par `end_passes` et par `discard_element`).
      Garde : `tests_vram_wait.ThreeCasesTest` (arrêt, échec, retrait ; contre-épreuves rouges).
      ✅ **Les écarts Ollama, corrigés le même soir** (Fabien : « tu es sûr pour les modèles qu'Ollama
      charge ? Pourquoi ce fonctionnement divergeant ? ») — la ligne d'un modèle de l'Ollama hôte
      pèse sa part SUR LA CARTE (`size_vram` quand Ollama en a versé en RAM) et expire avec la
      résidence qu'Ollama annonce (`expires_at`) — `ModelRegistry.resident_row` ; elle est ANNONCÉE
      avant l'appel et RÉCONCILIÉE après, même en échec (`ollama_host.measured_load` →
      `announce_ollama_load` / `publish_ollama_load(announced=…)`), comme le contrat d'un backend
      annonce avant de charger ; « déjà chargé » est la seule décision du squelette pour la garde
      des rôles aussi (`local_llm_guard`) ; le relais d'un rôle garde l'attente du rôle
      (`ROLE_WAIT_MAX`). Mesuré dans les journaux d'Ollama : 0 chargement partiel sur 429 depuis le
      17/12. Gardes : `tests_ollama_vram_measure.OllamaResidencyLineTest`,
      `tests_out_of_process_holders.OllamaHostTest`, `tests_dev_ai_bridge.RoleGpuGuardTest`.
      ✅ **L'attente d'une tâche de développement suit la page « Seuils et limites »**
      (`accounts.limits.DEVELOPMENT_CARD_WAIT`, réglage d'instance, 5 min par défaut —
      `WAMA_DEVELOPMENT_CARD_WAIT_MINUTES`) : `--wait-max` n'est plus qu'une surcharge ponctuelle,
      et ni la garde (300 s), ni le banc du code (1 800 s) n'écrivent plus leur délai. Une card
      attend toujours sans plafond.
      ✅ **Ce que « Libérer la carte » ne rendait pas** (mesuré le même jour,
      compteurs « GPU Process Memory » de Windows) : sur 2,95 Go tenus sans ligne au registre, le
      bureau Windows en tenait ~0,65 ; le reste est à WAMA — le CONTEXTE CUDA de chaque processus qui
      posait le plafond au démarrage (`configure_cuda_process`, `set_per_process_memory_fraction`),
      386 Mio même sans modèle (mesuré sur un processus neuf ; quatre workers ici), et la part hors
      poids des services qui tiennent un modèle. **Décision de Fabien, le soir même : le plafond se
      pose à la PREMIÈRE ALLOCATION** — par la file d'initialisation de torch (`_lazy_call`), donc
      dans l'initialisation CUDA que déclenche le premier usage du GPU, avant la première
      allocation : la garde est la même, un processus qui ne touche jamais la carte n'y prend plus
      rien (mesuré : +0 Mio à la pose, contexte fermé ; plafond 0,95 au premier tenseur). Ce que
      la relance rendra se mesurera aux mêmes compteurs.
      ✅ **Le plafond, aligné dans tout WAMA** (même passe, question de Fabien « nécessaire, au bon
      niveau, parfaitement aligné ? ») — `resource_governor.restore_cuda_cap` : un backend dont le
      moteur vendorisé baisse le plafond le REND à celui du gouverneur ; ACE-Step le rendait à 1.0
      (garde retirée du worker GPU pour tous les modèles suivants), YuE2 recopiait la valeur, et le
      contrôle des backends proposés (`backend_proposals.check_source`, consigne du rôle `backend`)
      EXIGEAIT 1.0. `process_cap_bytes` : la même fraction de la carte pour onnxruntime (`gpu_mem_limit`,
      `onnx_utils.onnx_providers`) et TensorFlow (périphérique logique, `tensorflow_service.runtime`),
      que celui de PyTorch ne bornait pas — mesuré : chacun refuse au-delà
      (`ResourceExhaustedError` pour TensorFlow, croissance progressive comprise). Gardes :
      `tests_vram_governance.CudaCapTest`, `tests_boot_cost.CudaCapFollowsTorchTest` (le vrai
      torch), `OnnxProvidersTest`, `tests_tensorflow_service.RuntimeTest`. Nécessaire, mesuré :
      parmi les OOM des journaux, ceux qui citent la limite (« allowed ») sont tous des refus du
      plafond, dont deux sur une carte à 0 octet libre — sans lui, l'allocation partait au
      débordement. ⚠ Sa portée reste le PROCESSUS : la somme des processus est gardée par
      l'admission (`card_free_gb` moins les annonces), pas par lui.
      ⚠ **Relu à neuf le même soir** : la même FRACTION n'a pas la même portée partout — pour
      onnxruntime, c'est l'arène d'UNE session (Supra2 en ouvre trois), hors espace de travail
      cuDNN/cuBLAS, et chaque allocateur d'un processus a la sienne ; la garde reste celle du 29/07
      (une allocation seule ne passe jamais la carte en débordant). Non couverts, faute de levier :
      CTranslate2 (faster-whisper), la session qu'ultralytics ouvre lui-même pour un YOLO `.onnx`,
      un binaire natif — leur empreinte est gardée par l'admission (en-tête du gouverneur, « ce qu'il
      ne couvre pas »). `restore_cuda_cap` n'ouvre jamais un contexte fermé ; un relevé `/api/ps`
      ILLISIBLE ne retire plus aucune ligne (il vidait le registre au moment même où un chargement
      long rend Ollama lent) ; `check_source` refuse tout backend qui règle la fraction lui-même,
      garde AST étendue à `wama_lab` et `wama_data`. ⏳ Remarques gardées : 0,95 × le total laisse
      ~0,1 Gio de marge sous le contexte et le bureau Windows (le plafond MESURÉ de la carte,
      `card_ceiling_gb`, est de 20,6 Go) — la valeur reste un garde-fou matériel, sans réglage
      d'administration (lu sans base, dans la file d'initialisation de torch et les processus
      enfants) ; deux écrivains posent l'annonce d'un modèle de l'Ollama hôte sous le même détenteur
      (`vectors.service_client.reserve`, résidence demandée ; `announce_ollama_load`, appel), compatibles ;
      l'unité « reprenable » du banc du code prend la médiane des lots tant qu'aucun passage n'a fini.
    - **B2 — admission et ordonnancement (À CONCEVOIR ICI avec Fabien avant une ligne)** : le worker
      GPU est `--pool=solo` = UNE tâche à la fois, tous utilisateurs, FIFO (les paliers réordonnent,
      n'empilent pas). « Empiler des process en VRAM et jusqu'où », la file de files inter-utilisateurs
      (équité, reste n° 2), le budget PAR MACHINE, la co-résidence de modèles : plusieurs workers GPU
      ou pool concurrent, le gouverneur en guichet d'admission.
    - **B3 — local / cloud** : la brique existe (`select_model(cloud_keys=…)`, distant sans VRAM) ;
      « local saturé → proposer le distant à qui l'autorise » est une POLITIQUE à décider.
    Règle des trois étages : *sans registre complet, canal et information, ni B2 ni B3 ne peuvent
    être justes* — B1 d'abord, jusqu'au bout.

**🔴 Constat du 19/09 — le FILTRE du tirage écarte un modèle qui TIENT sur la carte.** Le filtre
(`model_selector._best_by_vram:241`, `vram_gb ≤ libre`) et le coût (`:248`) lisent le même
`vram_gb`, qui pour CogVideoX (21), Mochi (22), FastWan (23) est une SOMME DE COMPOSANTS. Dès qu'un
résident occupe la carte, ces modèles sont écartés — alors qu'un modèle de 21 Go tient sur une 4090
chargé seul, et tourne en déchargement CPU avec ~11 Go de jeu de travail. La table
`MODEL_SIZE_PRESETS` (qui SAIT que c'est une somme) ne sert qu'aux backends au chargement, jamais au
tirage. **Chantier A (décidé)** : deux chiffres par modèle — poids par composant lus dans les
fichiers sans charger, et pic selon la stratégie — c'est le pic que le filtre compare ; cascade de
provenance mesurée → source → estimée, jamais sous la source ; provenance marquée à la découverte.
Fait au passage : une seule règle de lecture de la table d'empreintes (`get_strategy_for_model` →
`preset_vram_gb`, hunk dans `14983834`, gardes `295c1ceb`).
✅ **Le PREMIER chiffre est au catalogue (19/09 soir, `e071966d` — détail `PROJECT_STATUS §PALIER
2026-09-19 (soir) « CHANTIER A »`)** : `extra_info['weights']` {components, total_gb, largest_gb,
source, variants/unresolved, signature, at} — clé collante, `vram_gb` intact —, écrit par
`ModelSyncService.persist_weights` après chaque `full_sync` et par la tâche beat
`model_manager.persist_weights` (1 h). Chaîne : `model_locations.installed_snapshots()` (hf_id →
snapshot) → `prospector.local_inventory` (blobs, une fois chacun — `7a50d8b6`) →
`model_installer.components_for_spec` (UN lecteur des poids, celui de l'installation ; la composition
DÉCLARÉE tranche, sinon `source='repo'` = borne). Provenance de `vram_gb` marquée à la découverte
(`2264a51c`). Mesuré sur le parc : Hunyuan 49,5/32,5 pour 16 déclarés ; LTX 44,4/24,3 pour 14 ;
Qwen 53,7/38,1 ; CogVideoX 20,2/10,5 ; FastWan 22,5/10,6 ; FLUX 31,4/22,2. ⏳ **Reste** : le SECOND
chiffre (pic par stratégie et dtype, marge 4 Go, `memory_manager`), la migration des mesures de
`MODEL_SIZE_PRESETS`, et le filtre du tirage sur le pic (`peak_offload` = admissibilité ;
`avoid_offload` = vitesse par `peak_full`). ⚠ Ouverts : LoRA sans dorsale déclarée (0,04 Go) ;
dépôts frères pesés par le réseau seul (`unresolved` bien qu'installés) ; les VARIANTES de précision
(cartographie vérifiée au même palier : seul LTX est représenté, FLUX seul se réduit automatiquement,
Kokoro ONNX porte 8 précisions dont 7 inatteignables) — plan validé, à construire sur `_best_by_vram`.
*Relevé du 2026-11-10* : ✅ le second chiffre est calculé (`peaks_for_precision`, `reduced_peak_gb`, `model_footprint_gb`) et lu par la garde ; ⏳ restent la migration des presets et le filtre du tirage.

**⏳ Reste — à ajouter ICI, jamais dans les apps**
1. ~~Câbler les priorités dans le routage Celery~~ ✅ 2026-07-29 (ci-dessus, 14 assertions).
   **Reste à valider en charge réelle** : les tests vérifient la résolution du routage, pas le
   comportement du worker face à plusieurs paliers non vides simultanément.
2. **Équité inter-utilisateurs** : FIFO global aujourd'hui → un batch de 50 items d'un utilisateur
   affame tous les autres, y compris le lab. Viser un round-robin sur les items en attente.
3. **Admission CPU/RAM** sur la file `default` (`--autoscale=4,1` sans aucune conscience
   mémoire). D'autant plus nécessaire que WSL2 peut désormais prendre 48 Go et étrangler l'hôte.
   WAMA-Data sera surtout CPU → c'est là que ça se jouera.
   *Constat du 2026-12-14 (question de Fabien : « gère-t-on bien ça dans le gouverneur ? ») :
   toujours rien — le gouverneur ne lit que la VRAM (`resource_governor.py:38-41`). Inventaire,
   relu à la ligne lors de la revérification du même jour :
   - **la machine** : le plafond de la VM WSL2 (`.wslconfig`, 48 Go + 8 Go d'échange,
     `INFRA_WSL_VS_WINDOWS §RAM hôte`) — seule borne réelle aujourd'hui ;
   - **des modèles EN mémoire vive** : le déchargement (`MemoryManager.get_memory_strategy`,
     `memory_manager.py:906-965`) laisse en RAM les composants qui attendent leur tour (FLUX :
     T5 9,5 Go + CLIP, `diffusers_backend.py:353-354`) et le choisit sur la seule VRAM, sans lire
     la RAM libre ; de même `CPU_ONLY` sans carte, et Ollama quand il verse des couches en RAM
     (`model_registry.py:3311`). Le champ `ram_gb` du catalogue (`model_manager/models.py:853`)
     est affiché, jamais lu par une décision ;
   - **l'outil de nettoyage** `memory_cleaner` (`model_manager/services/memory_cleaner.py`) :
     décharger les modèles inactifs, vider le cache de la carte, ramasser la mémoire Python, à la
     demande. Il porte aussi une boucle périodique optionnelle (seuils 80/90 %, l.85-86 et
     l.162-179) qui ne démarre que par le bouton d'administration ou l'outil
     `control_memory_cleaner` (`model_manager/views.py:837`, `tool_api.py:3144`) ; elle tourne alors
     dans le serveur web, où elle ne décharge que ses propres modèles (`memory_cleaner.py:342-355`),
     pas ceux des workers. Ce n'est pas une surveillance ;
   - **le monitoring des ressources** (`common/services/system_monitor.py`) : il AFFICHE — pied de
     page (`get_footer_stats`, l.512) et model manager (`get_model_manager_stats`, l.556) —, aucune
     décision ne le lit. Sous WSL il montre la RAM de l'HÔTE Windows (l.331-335), pas celle de la
     VM qui borne les processus ; `WAMAMemoryMonitor.get_ram_usage` et `MemoryManager.get_ram_info`
     lisent la VM : trois lecteurs de la même mesure ;
   - ✅ **l'amélioration audio rendait un fichier MONO — corrigé le 2026-12-14** (Fabien : « on ne
     transforme pas un fichier stéréo en fichier mono »). La coupe n'y était pour rien. Resemble
     Enhance et l'isolateur de voix mélangeaient toujours les canaux, DeepFilterNet au-delà de
     10 min (son garde-fou mémoire, qui lit par morceaux en mono) ; l'Enhancer et le Converter
     rendaient ce fichier. La porte de la tâche donne désormais au moteur UN canal à la fois et
     recompose ceux de la source (`audio_enhancement_base.restore_audio`,
     `audio_decode.split_channels` / `merge_channels`) — origine, mesure et garde :
     `enhancer/README.md §Audio`. Le mono du Transcriber (son fichier de travail) reste un geste
     de la porte. ⏳ fréquence et format de la source, décision de Fabien (même endroit) ;
   - **la coupe** (`media_cut.cut_graph`) : sa mémoire ne suit plus la durée mais le nombre de
     plages (`ROUTE §10.7.14 ⑳`) ;
   - **le worker `default`** : jusqu'à quatre tâches à la fois sans regarder la RAM
     (`scripts/wama_services.sh:106`).
   Le cas qui l'a révélé — la coupe ffmpeg, dont la mémoire grandissait avec la durée de la vidéo —
   est corrigé à la source (`ROUTE §10.7.14 ⑳`).
   **Décision de Fabien (2026-12-14)** : en production (beaucoup d'utilisateurs sur un serveur), la
   mémoire vive DOIT être surveillée et entrer dans l'admission des tâches, à côté de la VRAM ; pas
   urgent sur le poste actuel. ⏳ à construire.*
   ✅ **PLACES CPU, 2026-12-20** (Fabien : « oui pour le gouverneur avec places CPU ») : un calcul qui
   déclare `cost={'cpu_bound': True}` prend une place partagée avant de tourner, et attend sans
   place libre (`resource_governor.cpu_place`, par `function_process.compute_place` — la porte
   `run_pure_function` et, depuis le 2026-12-24, `view.apply` de l'Explorer, qu'aucune page n'appelle encore : elle
   servira la page du Data Analyzer ; la fenêtre du graphe, bornée, n'en prend pas) ; places =
   `WAMA_CPU_PLACES`, sinon les cœurs moins 2. ✅ L'attente se dit sur la ligne de l'étape et au
   canvas depuis le 2026-12-25 (`WAMA_DATA_WORLD §11.8bis` point 8). ⏳ Au Studio, un run ARRÊTÉ
   pendant cette attente ne le voit qu'une fois sa place obtenue (`studio/tasks.py`).
   ✅ **LA MÉMOIRE VIVE, 2026-12-25** : au-dessus de `WAMA_RAM_MAX_PERCENT` (sinon le seuil haut que
   WAMA affiche déjà, 80 %, `memory_monitor.RAM_HIGH_PERCENT` — nettoyeur compris, qui recopiait 80 et
   90), un calcul n'est plus admis à CÔTÉ d'un autre : il attend et le dit. Seul, il part toujours — la
   mémoire peut être tenue par autre chose que des calculs. Garde `tests_vram_ledger.CpuPlacesTest`.
   Limites : deux calculs admis coup sur coup lisent la même mémoire libre (la réserve de 20 % l'absorbe) ;
   les tâches de `default` qui ne sont pas des fonctions du catalogue (conversions ffmpeg) ne la
   regardent pas — **décision de Fabien, 2026-12-25 : elles gardent ce fonctionnement** (un grand modèle
   déchargé en mémoire vive pendant des heures arrêterait toutes les conversions), à revoir si une
   saturation vient d'elles. ⏳ La place selon l'empreinte MESURÉE d'un calcul ;
   relever la concurrence de la file `default` (`--autoscale=4,1`).
4. ~~Appeler `reserve_vram()` aux points de chargement~~ ✅ 2026-07-29 via `BaseModelBackend`
   (ci-dessus). **Restriction connue** : ne couvre que les backends qui héritent de
   `BaseModelBackend` — **9 sous-classes directes** au 29/07 (imager `ImageGenerationBackend`,
   transcriber `SpeechToTextBackend` + `PyannoteDiarizerBackend`, anonymizer `DetectionBackend`,
   enhancer ×2, reader ×2, composer), soit **21 backends concrets**. Les 7 ajouts du 29/07 sont
   venus de **3 classes intermédiaires**, pas de 7 rattachements : `__init_subclass__` enveloppe
   les `load`/`unload` à n'importe quelle profondeur d'héritage — c'est le point de levier.
   **L'héritage ne couvre pas tout** : un modèle chargé dans un **sous-processus** ou un
   **service séparé** n'est résident dans aucun objet Python du worker. Pour ceux-là, la brique
   est `vram_reservation(owner, gb)` (contextmanager, réserve/libère autour du bloc) — adoptée
   par **avatarizer** (MuseTalk, CodeFormer) ✅ 29/07. ~~Reste le **service TTS**, dont la
   déclaration doit venir de l'intérieur du service~~ ✅ **fait le 12/08** (contrat de backend
   DANS le service + battement, cf. ci-dessus — la phrase n'avait pas suivi, relevé le
   2026-09-14). Cf. `PROJECT_STATUS.md` §0 (3bis → 3quinquies).

5. **ADMISSION D'UN MODÈLE ET CHOIX DE LA RÉDUCTION — le gouverneur décide, personne d'autre**
   (schéma demandé par Fabien le 2026-09-20 : « le gouverneur doit déterminer automatiquement
   quelle quantification appliquer », « il faut porter l'information à l'utilisateur pour qu'il ne
   renonce pas à installer un modèle »). Décision A du 16/09 (`PROJECT_STATUS §④A`) pour les deux
   chiffres, prolongée ici par la réduction et l'affichage.

   **a. Trois étages, un seul décideur.** Les FAITS du modèle ne décident de rien ; les CAPACITÉS
   de la machine non plus ; c'est leur rencontre qui décide, et elle a un seul domicile.

   | étage | qui le produit | état au 2026-09-20 |
   |---|---|---|
   | poids par composant, deux pics (somme / plus gros) | `model_installer.components_for_spec` → `extra_info['weights']` | ✅ 34 lignes mesurées |
   | précision par composant (params × octets du dtype) | `prospector.precision_of_files` (en-têtes safetensors) | ✅ livré 20/09 |
   | empreinte MESURÉE au chargement | `base.py:_wrap_load` → registre + `extra_info['vram_measured']` ; l'Ollama hôte par `ModelRegistry.measure_ollama_load` (2026-10-20 : espaces de vecteurs, conversations, vision du describer) | ✅ mais c'est une RÉSIDENCE (cf. c) |
   | capacité de la machine, VRAM libre réelle | `resource_governor` (`total_vram_gb`, `effective_free_gb`, registre partagé ; ce que la carte peut LIBÉRER, `card_ceiling_gb`, 2026-11-05) | ✅ depuis le 29/07 |
   | réductions que le MOTEUR sait appliquer | à DÉCLARER au contrat de backend (cf. d) | 🔄 résidence : `BaseModelBackend.OFFLOADS` (2026-11-01) ; précision : `load_precisions` → `LoadPrecision` (2026-11-05), déclarée par FLUX ; LTX garde une ligne de catalogue par précision |
   | la décision | `resource_governor` | 🔄 la précision : `chosen_precision` (2026-11-05, cf. i) ; le déchargement reste à `get_memory_strategy` |

   **b. Ce que le gouverneur doit rendre**, en une réponse et non en un booléen :
   `{admissible, strategy, precision, reason, alternatives}`.
   * **admissible** = le pic de la meilleure combinaison (stratégie × précision) que le moteur
     sait appliquer tient sur la carte ENTIÈRE. Pas « tel quel en fp32 ».
   * **tient maintenant** = ce pic tient dans la VRAM effectivement LIBRE ; sinon la tâche
     ATTEND (décision B du 16/09), elle n'est jamais écartée.
   * **une seule marge.** Il en existe quatre aujourd'hui — `full_gpu_budget_gb(4.0)`,
     `fits_full_gpu(4.0)`, `get_memory_strategy(2.0)`, `FULL_GPU_MIN_FREE_GB = 1.5` — et une
     cinquième a failli naître dans le calcul du pic (`ACTIVATION_MARGIN_GB`, retirée le 20/09).
     🔴 **Une marge est une politique de la MACHINE, pas une propriété du modèle** : elle
     s'applique UNE fois, chez le gouverneur, jamais dans un chiffre de modèle.
     ⚠ Et elle ne se justifie PAS par les crashs hôte : le dépôt porte deux hypothèses
     contradictoires (28/08 « la puissance n'est pas le facteur, la montée VRAM l'est » ; rails
     instrumentés qui n'innocentent pas le bloc, onduleur pseudo-sinusoïde, alimentation 1000 W
     commandée). Le seul fait qui parle d'activations est un OOM torch (13/03, 570 Mio manquants
     après 20,34 Go alloués) — et il dit qu'il faut garder de la place, pas combien.

   **c. Le pic d'EXÉCUTION n'est pas instrumenté** — et c'est le trou qui reste sous la décision
   « mesure du pic » déjà actée. `base.py` relève `memory_allocated()` avant/après chargement :
   une RÉSIDENCE. `torch.cuda.max_memory_allocated()` / `reset_peak_memory_stats()` — les deux
   fonctions qui donnent le PIC réel, activations comprises — **n'apparaissent nulle part dans le
   dépôt**. La décision existe, l'instrument manque : l'ajouter autour du GESTE (pas du
   chargement) est le geste minimal, et c'est lui qui rendra la marge mesurable au lieu d'être
   choisie.
   *Relevé du 2026-11-10* : `max_memory_allocated` n'existe que dans un script de preuve (`scripts/poc_locate_anything.py`), rien dans `wama/`.
   *Relevé du 2026-12-16* (toujours vrai dans `wama/` hors commentaires et hors `vendor/`) : un cas
   de plus — MossFormer2_SE_48K, `vram_gb` 0,3 (les poids), **6,1 Go** mesurés hors service par
   fenêtre de 20 s ; la card de 90 s décodée d'un bloc avait saturé les 24 Go
   (`PROSPECTION_PIPELINE.md`, « Restes du chantier » de l'amélioration audio, point 1).

   **d. Les réductions — trois familles à ne pas confondre**, parce qu'elles n'agissent pas sur la
   même grandeur (pic = résidence + activations) :
   * **réduire les POIDS** — quantification appliquée LOCALEMENT au chargement (fp8 torchao,
     int8/int4 bitsandbytes) : aucun téléchargement. Ou poids ALTERNATIFS à installer (AWQ/GPTQ,
     GGUF, versions distillées, adaptateurs LoRA « lightning » posés sur la dorsale) : un
     téléchargement, et pour un adaptateur la dorsale reste requise ;
   * **réduire la RÉSIDENCE** — `MODEL_OFFLOAD`, `SEQUENTIAL_OFFLOAD`, group offload : les poids
     ne changent pas, ils ne sont pas tous présents en même temps ;
   * **réduire les ACTIVATIONS** — attention slicing, VAE slicing/tiling, résolution et durée du
     rendu : ni les poids ni la résidence ne changent.
   Le gouverneur choisit la combinaison la plus FIDÈLE qui tient (pas de réduction > bf16 > fp8 >
   int8 > int4 ; plein GPU > déchargement > séquentiel), en ne retenant que ce que le moteur
   DÉCLARE savoir faire — au contrat de backend, comme `recommended_vram_gb`, jamais deviné.

   **e. L'INFORMATION À L'UTILISATEUR** (le point neuf) : un modèle dont les poids pleins ne
   tiennent pas mais dont une variante tient ne doit pas s'afficher comme impossible — sans quoi
   l'utilisateur renonce à l'installer sans savoir. Trois états, DÉRIVÉS (rien à stocker) :
   ✅ tient tel quel (dire par quelle stratégie) · ⚙ tient EN RÉDUISANT (dire laquelle, son coût
   en téléchargement, et la perte attendue) · ⛔ ne tient pas même réduit. S'accroche au verdict
   d'exécutabilité existant (grisage + raison), qui a déjà la règle « sans moteur déclaré = NON
   condamné ».

   **f. Ordre imposé par la mesure — ne PAS brancher le filtre du tirage avant (c) et (d).**
   Relevé du 20/09, budget 20 Go : basculer le filtre sur le pic réadmettrait justement FastWan
   (29 → 14,6), CogVideoX (21 → 14,5) et higgs-audio (24 → 14,8), mais écarterait **à tort**
   LTX-distilled et sa variante fp8 (28,3 — ~~leur transformer pèse 24,3 Go *en fp32 sur le
   disque*, la moitié une fois chargé en bf16~~ : faux, réfuté le jour même, ses 13 Md de
   paramètres sont déjà en BF16, `memory_manager.peaks_for_precision`), et admettrait
   `flux-lora-logo-design` à **4,04 Go** alors que cette LoRA exige les 26 Go de sa dorsale. Deux
   défauts neufs contre un défaut connu : la précision (d) et l'héritage d'empreinte d'un adaptateur
   sont des PRÉALABLES, pas des raffinements.
   *(État mesuré le 2026-11-05 : les deux préalables de CALCUL existent — `peaks_for_precision`
   rend 12,15 Go pour LTX fp8, `backbone_row` 22,21 Go pour la LoRA. Le filtre du tirage reste sur
   `vram_gb` (`model_selector.py:443`) ; la garde du squelette, elle, compare le pic depuis le
   2026-11-01. `get_memory_strategy(offload_peak_gb=)` n'a toujours aucun appelant hors des tests.)*

   **Décisions de Fabien** : ~~(1) le schéma `composition` n'a aucun moyen de dire « hérite de sa
   dorsale » — champ à ajouter, ou règle dérivée de `base_model` ?~~ ✅ tranchée le 2026-09-21 :
   règle dérivée de `base_model`, nominale au catalogue, marginale à l'exécution
   (`memory_manager.model_footprint_gb`). ✅ (2) *(tranchée le 2026-11-05, `cff828598` : recalculée à chaque lancement, jamais mémorisée)* une réduction choisie automatiquement doit-elle être
   MÉMORISÉE par modèle (préférence utilisateur) ou recalculée à chaque tirage selon l'état de la
   carte ?

   **g. QUI DÉCIDE QUOI AUJOURD'HUI, lu au code le 2026-11-05** (la phrase « le gouverneur décide »
   est l'intention de ce point 5, pas l'état) :

   | question | qui | sur quoi |
   |---|---|---|
   | quel modèle en « auto » | `model_selector.select_model` | le libre de la CARTE (`get_free_vram_gb`, moins les annonces) comparé à `vram_gb` ; au curseur ≥ 80 le budget ne borne plus (`_best_by_vram:439-443`) ; un choix explicite de l'utilisateur n'est pas filtré |
   | ce modèle peut-il partir | `task_skeleton._vram_need` + `resource_governor` | la carte moins les annonces, face au pic du catalogue (plus gros composant si `OFFLOADS`), sans connaître la précision que chargera le moteur |
   | libérer la carte | `resource_governor.obtain_vram` + tenants | sur accord de l'utilisateur |
   | comment charger | `MemoryManager.get_memory_strategy` | la vue de SON process (total − alloué ici), pas la carte |
   | FLUX, en quelle précision | ~~`DiffusersBackend._get_flux_strategy`~~ → `resource_governor.chosen_precision` depuis le soir même (cf. i) | ~~la RAM libre d'abord (≥ 27 Go → poids pleins), puis le TOTAL de la carte (≥ 22 Go → 8 bits). Seule décision de ressource de WAMA prise sur la RAM~~ ce que la carte peut libérer |

   **h. FLUX.1-dev MESURÉ sur le GPU le 2026-11-05** (par `_load_flux_pipeline`, précision imposée,
   1024², 10 pas, allocateur plafonné au libre réel pour qu'un manque soit une OOM et jamais un
   débordement). La carte tient 3,3 Go sans ligne au registre et son `memory.reserved` 0,41 : elle
   offre au mieux 20,3 Go, contexte CUDA du process (0,44) à retrancher.

   | précision | alloué au pic | résultat |
   |---|---|---|
   | 4 bits | 9,09 Go (T5 + CLIP, le transformeur est descendu au processeur) | ✅ ~10 Go de plus à la carte ; chargement 330-390 s, rendu 102 s dont 0,63 s/pas. La LoRA logo s'y pose (768², 0,43 s/pas) |
   | 8 bits | 18,49 Go au plafond de 18,57 | ❌ OOM à l'encodage : le transformeur (11,13) RESTE sur la carte quand T5 + CLIP (9,1) montent, soit 20,2 Go alloués, plus le contexte. Il manquerait ~0,3 Go même carte vidée ; le plafond de 22,79 Go d'un worker ne l'arrêterait pas avant la carte pleine |
   | poids pleins | non joué : 22,17 Go pour 20,3 | le chiffre suffit |

   Le calcul « 14,64 Go en 4 bits » de la veille supposait le transformeur resté sur la carte : le
   moteur le décharge. **Une addition n'est pas un pic.** Conséquence : sur 24 Go, le code choisit
   les poids pleins ou le 8 bits, qui ne tiennent ni l'un ni l'autre, et jamais le 4 bits, seul à
   tenir. L'attente de la garde (22,17 Go, jamais libres) les en empêche ; la qualité du 4 bits
   face aux poids pleins n'est pas mesurée.

   **i. ✅ Livré le 2026-11-05 — la garde et la précision (accord de Fabien : « ok pour le
   gouverneur, corrige la garde »).** Quatre défauts, dont trois régressions de `c20b7126e` :
   * **ce que la carte peut libérer** (`card_ceiling_gb`) : son libre, plus ce que les lignes du
     registre y tiennent — la carte moins ce qu'aucune ligne ne nomme. `fits_alone` le compare au
     besoin, plus au total : FLUX en poids pleins est REFUSÉ en le disant au lieu d'attendre sans
     fin. Le libre est celui du pilote (`memory.free`, `SystemMonitor.get_gpu_info`), plus
     total − used qui comptait `memory.reserved` comme libre ;
   * **une annonce réalisée se compte une fois** : l'occupation de la carte se relève à l'annonce
     (`_CARD_USED_KEY`) ; ce qu'elle a pris depuis, moins les empreintes publiées depuis et les
     annonces plus récentes, sort de l'annonce (`_announcements_unseen`). Un sous-processus annoncé à
     14 Go qui en tient 6,89 ne laisse plus voir 0 Go libre ;
   * **un modèle résident là où il est SERVI** ne se redemande pas : le moteur déclare son service
     (`BaseModelBackend.SERVED_BY`, une clé `kind='service'` du registre des sources — voix,
     confidentialité, Ollama), le service se déclare tenant sous ce nom (`_TENANTS_KEY`), la garde
     retranche ses lignes (`served_resident_gb`, `backends.manager.served_by_for_key`). Whisper tenu
     par le service de voix n'épargne toujours rien au transcriber ;
   * **la précision se choisit au gouverneur** : le moteur DÉCLARE ce qu'il sait charger
     (`load_precisions` → `LoadPrecision(label, quantized, resident, library, weights, weights_dir)`,
     les deux derniers pour des poids publiés à part, cf. le GGUF plus bas) ; le pic de chaque
     précision se calcule des en-têtes (`memory_manager.reduced_peak_gb` : les composants qui
     restent sur la carte s'additionnent au plus gros des autres) ; `chosen_precision` retient la
     plus fidèle dont le pic, plus `FULL_GPU_MIN_FREE_GB`, tient dans ce que la carte peut
     libérer — recalculée à chaque lancement (décision (2) ci-dessus, recommandation retenue) ; la
     garde demande ce pic et le dit à la card ; le moteur l'applique (`fits_now` : jamais plus
     fidèle que le libre de l'instant). Une LoRA est réduite sur sa dorsale. Sur cette carte,
     FLUX.1-dev part en NF4 (8,87 Go demandés), et en BF16 sur une carte qui le tient.
   Gardes : `tests_vram_ledger` (`AnnouncementRealisedOnceTest`, `CardCeilingTest`,
   `ServedResidentTest`, `CardFreeIsTheDriverFreeTest`), `tests_vram_wait`
   (`PrecisionChosenByTheGovernorTest`, `ServedModelNeedTest`, `ServedByTwinTest`,
   `FluxPrecisionTwinTest`, refus dit), `tests_vram_peaks.ReducedPeakTest`.
   ⏳ Restent : la STRATÉGIE de déchargement sur la vue du process (`get_memory_strategy`, le
   défaut CogVideoX de `h`) ; ~~une précision du T5 de FLUX (8 bits sur T5 aussi : ~15,8 Go
   calculés, le 8 bits du transformeur deviendrait admissible)~~ MESURÉE le 2026-11-06 (carte
   vide, 1024², 10 pas) : 18,5 Go alloués après chargement, **21,05 au pic** — le calcul se
   trompait de 5,3 Go, transformers gardant les couches `wo` de T5 en FP32 (`modeling_t5.py`
   `_keep_in_fp32_modules = ["wo"]`, 1,0 Md de paramètres : 3,75 Go au lieu de 0,94). Pic + marge
   (22,55) au-dessus de ce que la carte libère (20,3 à 22,4 selon l'occupation hors de WAMA) :
   **NON déclarée** — et `reduced_peak_gb` ne sait pas peser un composant réduit EN PARTIE, il
   l'aurait admise. Le tout-8 bits rend en 16,7 s (1,12 s/pas, encodeurs résidents) contre 102 s en
   NF4 (0,63 s/pas, mais T5 en bf16 remonté à chaque rendu) ; chargement 140 s contre 330-390 s ;
   le FP8 de torchao, une `LoadPrecision` de plus et son chargement, à MESURER avant de déclarer ; LTX, qui porte deux
   lignes de catalogue au lieu d'une déclaration ; la qualité d'une réduction face aux poids
   pleins, non mesurée ; la recommandation d'installation (`prospector.recommended_option`) juge
   « tient » par `fits_alone`, SANS la marge que `chosen_precision` ajoute — deux admissibilités
   pour une même question (point b, « une seule marge »), à unifier par une décision (l'ESTIMATION
   des poids pleins, elle, est alignée le 2026-11-11 : la cascade `model_footprint_gb` sur le poids
   par composant, `PROSPECTION_PIPELINE §« Session du 2026-11-11 »`) ; la lecture
   du moteur déclaré d'une LIGNE reste écrite en place (celle d'une CLÉ est commune :
   `backends.manager.engine_of`, revérification du soir — `detection_ensemble` l'emprunte,
   `served_by_for_key` aussi). *Remesuré le 2026-11-07* (motif
   `get('runtime') or {}).get('engine')`, code hors tests) : **onze** sites, pas trois ; `tool_api`
   ne l'écrit plus sous cette forme. *Remesuré le 2026-11-10* (même motif, `engine_of` lui-même
   exclu) : **quatorze** — la dette GRANDIT pendant que la brique attend : `format_converter.py:344,401`
   et `model_installer.py:793` sont nés depuis le 07/11 —, soit `tts/ui_meta.py:92`,
   `avatarizer/workers.py:340`, `model_installer.py:738,793`, `provenance.py:328,504`,
   `model_registry.py:70,696,811,2145`, `check_model_completeness.py:140,204`,
   `format_converter.py:344,401`. Et une lecture de `composition` existe déjà, sous une autre
   forme et privée à son usage : `format_policy.preferred_format(composition)` (2026-11-08, R229).
   La brique (une lecture de `composition`, que `engine_of` et `preferred_format` emprunteraient)
   attend que les fichiers d'installation et les backends, en cours de remaniement par d'autres
   sessions, se posent.
   ✅ **Poids GGUF — le moteur diffusers les lit** (2026-11-06, décision de Fabien : option B, « fais-le
   toi ») : FLUX.1-dev déclare la précision `Q8_0` (`diffusers_backend.FLUX_PRECISIONS`, entre BF16
   et INT8), dont les poids sont PUBLIÉS à part — le transformeur GGUF de city96, UN fichier figé à
   son commit, taille et empreinte LFS épinglées (`FLUX_GGUF_FILES`), installé, vérifié et retiré
   par le pilote `files` (ligne `huggingface:city96/FLUX.1-dev-gguf`, relation `quantized` de
   FLUX.1-dev, aucune tâche ne la tire ; manifeste au corpus, ligne DÉRIVÉE de la précision et de la
   ligne `flux-1-dev`). La précision porte ses fichiers déclarés (`LoadPrecision.weights`,
   `weights_dir`), n'existe qu'une fois ils sont en place (`declared_files_present`, comme tout moteur
   qui lit les siens) et se pèse à leur taille déclarée (11,84 Go, échelles comprises :
   `weights_gb` → `reduced_peak_gb(reduced_gb=…)`) ; chargement
   `FluxTransformer2DModel.from_single_file` + `GGUFQuantizationConfig`, configuration lue dans le
   FLUX.1-dev installé. **MESURÉ sur la carte** (6,8 Go tenus hors de la tâche, 19,65 libérables) :
   le gouverneur retient Q8_0 (11,84 calculés), **12,52 Go au pic** à 1024², 10 pas, 138 s de rendu
   (encodeurs et transformeur remontés à chaque rendu), chargement 281 s ; la LoRA logo s'y pose
   (768², 12,42 Go, rendu au style du logo, même graine). **Validé EN SERVICE le 2026-11-07**
   (WAMA relancé, compte de test, `create_image` → `start_imager`, génération 1412) : la card dit
   « se chargera en Q8_0 (11.8 Go) : dans sa précision la plus fidèle il demanderait 22.2 Go, et la
   carte peut en libérer au mieux 20.1 », le worker GPU charge le GGUF installé, SUCCESS en 400 s
   (chargement 160 s, rendu 122 s). Gardes : `tests_vram_wait.GgufPrecisionTest`,
   `tests_vram_peaks.ReducedPeakTest.test_published_weights_count_at_their_declared_size`.
   ⏳ Restent : **FLUX 3 Klein** — son GGUF installé (`unsloth/flux-3-image-klein-GGUF`, un seul
   fichier, en BF16 : 273 tenseurs BF16, 86 F32 — aucune réduction) est une architecture
   (`f3-image-small`) que diffusers 0.37 ne connaît pas ; `Flux3Transformer2DModel` arrive en
   0.42.1, qui exige `huggingface-hub >= 1.32` (transformers 4.57 et `sam3` l'exigent `< 1.0`) et
   `safetensors >= 0.8` : une migration du venv entier, décision de Fabien. *Mesuré le 2026-11-11*
   (`pip install --dry-run`, puis un venv jetable SUPERPOSÉ à `venv_linux` dans `/tmp`, imports
   comparés avant/après, `venv_linux` jamais écrit) : la résolution tire huggingface-hub **2.4.0**,
   transformers **5.22.2**, tokenizers 0.23.3, safetensors 0.8.0 — et peft **0.21.2** est requis,
   sans quoi TOUS les pipelines diffusers tombent à l'import (`HybridCache` retiré de transformers ;
   peft monté avec ses dépendances déplace aussi `nvidia-nccl-cu12`, une dépendance de torch). Ce
   qui s'importe encore : tous les pipelines du parc (FLUX.1/2, SDXL, Qwen-Image, Hunyuan, CogVideoX,
   Mochi, LTX, Wan), le GGUF, `Flux3Transformer2DModel`, sam3, doctr, Higgs, NeMo, pyannote,
   faster-whisper, audiocraft, Kokoro, YOLO. Ce qui CASSE à l'import : **qwen_asr** et **qwen_tts**
   (`check_model_inputs`), **vibevoice** (classe de configuration déjà enregistrée), **TTS** de
   Coqui (`isin_mps_friendly` retiré) — les quatre épinglent transformers 4.57 chez leurs auteurs.
   Un import réussi ne prouve pas qu'un modèle tourne. ⇒ pas de migration du venv partagé sans
   décision ; l'autre voie est un PROCESSUS à part avec son propre environnement (`ISOLATION`, au
   contrat, que rien n'exécute encore). ✅ **Décidé le 2026-11-11 (Fabien)** : la voie multi-venv —
   un service par environnement (le worker `gpu` seul ordonnanceur), un venv complet par
   environnement (gel du principal + surcharges, fichiers communs par liens durs), le tout
   fonctionnant comme en mono-venv ; avis du concile et socle en cours :
   `INFRA_WSL_VS_WINDOWS §Plan multi-venv du 2026-11-11`. FLUX 3 en sera le premier occupant.
   🔄 *2026-12-06* : la route des librairies par environnement et la CONSTRUCTION du venv d'un
   environnement sont livrées (`INFRA_WSL_VS_WINDOWS §Route des librairies par environnement` et
   `§Construction du venv`), puis le contrat long d'un service (`§Contrat long d'un service`,
   `common/services/service_jobs.py`) ; *2026-12-07* l'exécuteur d'`ISOLATION` (`§Exécuteur
   d'ISOLATION` : la glu part dans le service de l'environnement, le squelette garde l'ordonnancement)
   et le point de ce que bloque `transformers` (même section : 5.22.2 débloque FLUX 3, PP-DocLayoutV3,
   openai/privacy-filter, les positions de PaddleOCR-VL) ; ⏳ restent le second venv RÉEL et les
   tests du contrat dedans, les deux conditions d'une app (passer `model_key` — six apps ne le font
   pas, dont le reader — et ne rien garder du lancement en mémoire de processus), puis FLUX 3 et
   PP-DocLayoutV3 par la route — aucun venv secondaire n'existe encore.
   ✅ *2026-12-07, le soir* : le second venv `transformers` est construit par la route
   (`775f2ba5c`), sa pile est automatisée (`c2db9fd7f`), et l'environnement d'un modèle se
   DÉRIVE de ce qu'il exige et de ce que chaque environnement porte, mesuré — `ISOLATION` est
   retirée (`INFRA_WSL_VS_WINDOWS §Exécuteur d'ISOLATION`, encadré ; `REMOVAL_LEDGER R291`) ;
   PP-DocLayoutV3 s'y dérive (pas encore de backend).
   Le GGUF partiel `unsloth/flux-3-image-klein-GGUF` (transformeur BF16 seul) est **désinstallé
   par la route le 2026-11-12** (accord de Fabien ; 10,3 Go libérés, retiré des choix, manifeste
   retiré du corpus). *Et le 2026-11-11, la route propose enfin l'OFFICIEL*
   (`black-forest-labs/flux-3-image-klein`, 18,9 Go de composants, recommandé « tient »), que le
   GGUF partiel masquait — `PROSPECTION_PIPELINE §« Session du 2026-11-11 »` ; sa licence est à
   accepter sur le Hub. La vitesse (Q8_0
   plus lent que NF4 à 10 pas : 138 s contre 102) n'entre pas dans le choix du gouverneur, qui
   retient la plus FIDÈLE qui tient (décision (2)).

6. **HORS DE L'HÔTE WAMA — constat du 2026-11-06, lu au code** (question de Fabien sur l'export
   d'une app à modèles IA, §18.3 ; rien de corrigé, aucune décision prise). Le gouverneur est écrit
   pour l'hôte WAMA — une carte NVIDIA, WSL, Redis — et y est au point ; sur un poste quelconque :
   * **le registre, c'est Redis à l'adresse du broker** (`resource_governor._redis`,
     `resource_governor.py:295-305`). Avec la file `memory://` (processus Windows, tests, un export
     autonome), plus de registre : réservations, annonces et tenants se taisent, et aucun registre
     propre à un seul processus n'existe ;
   * **la carte se lit par nvidia-smi** (`card_free_gb` → `SystemMonitor.get_gpu_info`) : une carte
     AMD ou Apple n'est pas vue ;
   * **sans carte, le tirage ne contraint plus rien** : `get_free_vram_gb` rend `None`
     (`model_selector.py:46-48`) et `_best_by_vram` garde tout le lot (`model_selector.py:440-441`)
     — en « auto », le modèle le plus lourd peut être tiré sur un poste sans GPU ;
   * **le contrat de backend ne déclare aucun périphérique** (`base.py:528-670` : `REQUIRED_PACKAGES`,
     `ENGINE`, `OFFLOADS`, `SERVED_BY`… — `ISOLATION` retirée le 2026-12-07, `R291` ; rien ne dit « sait tourner sur processeur »),
     et le processeur n'est pas une ressource gouvernée (`prospect_agents.py:427`) ;
   * **l'admission CPU/RAM** (point 3) est précisément ce qui compte sur un poste sans carte.
   ⏳ Restes, dans l'ordre proposé : un périphérique DÉCLARÉ au contrat de backend (lu par le
   verdict d'exécutabilité et par le tirage) ; l'admission CPU/RAM ; un registre en mémoire du
   processus quand Redis manque ; une sonde de carte non NVIDIA. Ils servent aussi WAMA (monde
   Data surtout CPU, passage multi-GPU).

**2026-11-02 — LES DÉTENTEURS HORS DU WORKER, en venv unique (bilan demandé par Fabien avant de
reparler du multi-venv).** Mesuré au code : le registre partagé ne garantissait la même gestion
que pour ce qui passe par le contrat de backend DANS un worker Celery ou le service TTS. Quatre
défauts soldés le jour même : ① le battement des lignes part avec le PREMIER résident de tout
process (`base._track_live` → `start_reservation_heartbeat`) — le service privacy et gunicorn
publiaient sans battre, leur ligne expirait au bout d'1 h, modèle toujours chargé ; ② les
sous-processus Python (MuseTalk, CodeFormer) reçoivent le plafond CUDA du parent par une amorce
(`resource_governor.capped_child_env` → `common/services/child_boot/sitecustomize.py`, qui charge
le gouverneur PAR SON CHEMIN, sans le paquet `wama`) ; ③ l'Ollama HÔTE : sa ligne est posée dès
qu'un appel le garde chargé (`ModelRegistry.publish_ollama_load`, depuis `ollama_host.measured_load`)
au lieu d'attendre le relevé de 10 min, et une libération ACCORDÉE le décharge
(`release_ollama_host`, appelée par `obtain_vram`) ; ④ les détenteurs sans modèle du catalogue
sont NOMMÉS (`other_holders`) dans la card en attente (`holders_summary`) et comptés au total du
panneau du model manager (`api_tracked_models`). Gardes : `common/tests/tests_out_of_process_holders.py`
(l'enfant est un vrai processus, avec un faux torch). ⏳ Restent, nommés : le service privacy et
gunicorn ne sont pas TENANTS (« Libérer la carte » ne les décharge pas) ; un enfant en cours ne se
libère ni ne s'annule (⏹ n'atteint pas le sous-processus) ; les trois services uvicorn démarrent
AVANT `wama_worker_env` (`start_wama_prod.sh`). Le multi-venv lui-même :
`INFRA_WSL_VS_WINDOWS.md §Venvs isolés`, bloc du même jour.
Soldés le soir, après relance : ⑤ un accord « Libérer la carte » que le lancement n'a pas utilisé
ne lui survit plus (`_differer_faute_de_vram` le retire quand l'item part — il valait 24 h et aurait
vidé la carte sans nouvel accord à une relance) — *précisé le 2026-12-22 : il ne survit pas au
DÉPART de l'item, mais vaut à travers ses tentatives tant qu'une libération n'a pas suffi (§B1,
note du même jour)* ; ⑥ les enfants du worker `default` (prefork) ne
naissent plus EMPOISONNÉS pour CUDA : `torch.cuda.is_available()` initialisait le pilote dans le
PARENT, d'où « Cannot re-initialize CUDA in forked subprocess » et le plafond non posé à chaque
enfant depuis au moins le 31/10 — `PYTORCH_NVML_BASED_CUDA_CHECK=1` posé une fois dans `settings.py`,
mesuré sur un worker prefork jetable (avec : l'enfant pose le plafond ; sans : l'avertissement).
Gardes : `tests_vram_wait.ThreeCasesTest`, `tests_out_of_process_holders.ForkSafeCudaCheckTest`.
Soldés le 2026-11-04, ce qui restait des ⏳ ci-dessus : ⑦ ⏹ atteint un sous-processus de calcul
et ses propres enfants (`process_control.run_child` : groupe de processus, battement par la
progression de la glu — le canal par lequel la tâche voit déjà un arrêt —, groupe entier arrêté sur
⏹, délai ou limite de durée ; MuseTalk et CodeFormer l'emploient, et le binaire audio.cpp de
MiniMax-Music3 depuis le 2026-11-05, trouvé à la vérification des installations —
`tests_audiocpp_backend.StopReachesTheEngineTest`) ; ⑧ les trois services uvicorn
démarrent DANS l'environnement des workers (`wama_worker_env` avant eux, dans les deux scripts) —
mesuré dans `/proc` sur les services en service : sans `USE_TF=0`, alors que TensorFlow est installé
(DeepFace) et que transformers le voit ; ⑨ le service privacy est tenant depuis le 2026-11-03
(`b54785643`, autre instance). Gunicorn : mesuré, il ne tient aucun modèle du contrat — seulement
le repli sur place des clients privacy/vecteurs quand leur service est éteint —, et le temps réel du
face_analyzer (DeepFace) y tourne sur processeur (TensorFlow ne voit pas la carte) : pas de tenant à
poser tant que cela tient. *(Depuis le 2026-11-09, DeepFace et FER passent par le service TensorFlow,
tenant à part entière (`WAMA_MANIFEST_SPEC §7.1`) ; chez l'appelant ne reste que son repli, sur le
processeur, qui ne tient rien sur la carte.)* Gardes : `tests_out_of_process_holders.ChildStopsWithItsTaskTest`,
`tests_musetalk_backend`, `tests_worker_watchdog`.

**✅ 2026-11-04 — le libre d'une décision se lit à la CARTE** (défaut vécu par Fabien : un lot de
covers en `AWAITING_RESOURCES`, le worker se voyant 1,2 Go libres quand `nvidia-smi` en donnait ~8).
- **Mesuré, carte libre, trois sondes face à trois charges** (`torch.cuda.mem_get_info`,
  `memory_allocated`, `nvidia-smi`) : 4 Go tenus par un AUTRE process torch prennent 0 Mo à
  `mem_get_info` et 4,44 Go à la carte ; Whisper large-v3 chargé ICI (CTranslate2) lui prend 3,66 Go,
  0 à `memory_allocated`, et 0 vu d'un process voisin. Sous WSL2 `mem_get_info` ne voit donc que SON
  process. Le constat « `driver` — toute la machine » du 14/09 était faux, et il produisait deux
  erreurs de sens contraire : le worker comptait deux fois son propre Whisper (vu par la sonde,
  retranché en annonce, pour 10 Go déclarés), et les empreintes torch des autres n'étaient comptées
  nulle part (marquées allouées, donc non retranchées, et invisibles de la sonde).
- **Correctif, sans brique neuve à côté** : `resource_governor.card_free_gb` lit `SystemMonitor.
  get_gpu_info`, la lecture de `measure_ollama_load` et de `total_vram_gb` ; `effective_free_gb` et
  `model_selector.get_free_vram_gb` en partent, moins les annonces (`unseen_reserved_gb('card')`, ex-
  `'driver'`). Elle voit aussi ce qu'aucun registre ne connaît (bureau Windows, navigateur) et n'ouvre
  plus de contexte CUDA dans le process web. Sans nvidia-smi, `effective_free_gb` retombe sur
  `mem_get_info` moins la sonde `process` ; le budget du tirage rend `None`, « ne contraint pas ».
  ✅ **Deux trous de la même règle fermés le 2026-12-19** (relevés sur le service de traduction,
  qui ouvrait un contexte CUDA sans tenir aucun modèle torch) : `total_vram_gb` IMPORTAIT torch pour
  savoir si un contexte était déjà ouvert — or le premier import pose le plafond CUDA
  (`configure_cuda_process_when_torch_loads`), qui l'ouvre ; il ne lit plus que `sys.modules`. Et
  l'empreinte matérielle de l'ETA (`eta_estimator.hardware_fingerprint`, appelée à chaque
  chargement d'un modèle Ollama appris) lisait la carte par torch : elle passe par `total_vram_gb`
  et `card_name` (même chaîne, « NVIDIA GeForce RTX 4090|26GB » mesurée par les deux voies, 131
  lignes apprises conservées). Garde : `tests_eta_compute_place.HardwareFingerprintReadsTheCardOnceTest`.
- **La ligne dit le vrai poids** : un moteur hors de torch se mesure à ce que le contexte CUDA du process
  a perdu pendant `load()` (`base._measured_outside_torch_gb`), marqué `OUTSIDE_TORCH` : la carte le
  voit, la sonde `process` non. Sa mesure rejoint le catalogue comme les autres. Un chargement qui
  n'a rien pris reste une annonce de sa valeur déclarée. L'Ollama hôte relu à `/api/ps` est marqué de
  même.
- **Joué sur le vrai `WhisperBackend`** : ligne de 3,656 Go (10 avant), marqueur hors de torch ; un
  autre process qui tient 4 Go sans ligne fait tomber l'effectif de 15,34 à 10,90, et le budget du
  tirage restait à 20,84 avant ce correctif.
- ⚠ **Restent sur `total − alloué de ce process`** : `MemoryManager._free_vram_gb` (reclaim d'un chargement
  en cours : le cache de l'allocateur y compte comme libre, à raison) et `get_memory_strategy`
  (`memory_manager.py:812`, `qwen_image_backend.py:219`), qui choisissent FULL_GPU sans voir les
  autres process. Ce second cas n'est pas corrigé, et ~~la garde du squelette passe avant lui~~ ne
  le couvre pas (corrigé le 2026-11-05) : joué sur le vrai code, carte simulée à 11 Go libres, la
  garde valide le pic de CogVideoX (10,5) puis la stratégie rend FULL_GPU pour sa somme (20,2). Le
  panneau mémoire du model manager (`memory_monitor`) affiche aussi la vue de gunicorn. Écart connu :
  ~~le budget WDDM d'un process est d'environ 0,5 Go sous ce que la carte dit libre~~ cause jamais
  mesurée : `SystemMonitor.get_gpu_info` rend total − used et ignore `memory.reserved`, soit 422 Mio
  au-dessus de `memory.free` (17,76 Go pour 17,35).
- Gardes : `tests_vram_ledger.CardProbeTest` et `EnveloppeTest` (moteur hors de torch),
  `tests_budget_vram`, `tests_ollama_vram_measure`. Dix neutralisations, toutes rouges.

### Warm-loading VRAM — modèles temps réel chauds (chantier prod)
> But : sur serveur de prod (grosse VRAM), garder chargés les modèles **temps réel**
> (AI-Assistant LLM+vocalisation+traduction, preview synthesizer, speak Transcriber).

**Principe (comme vLLM/TGI/Triton/TorchServe/Ray Serve/Ollama)** : un modèle chaud vit dans
un **service d'inférence dédié persistant**, JAMAIS dans un thread du process Django/Celery
(fork, CUDA par process, course env = nos bugs). WAMA est **déjà à mi-chemin** :
- **Ollama** (LLM) tient déjà les LLM chauds (régler `keep_alive`).
- **Microservice TTS** (`wama/common/tts/service.py` — ex-`tts_service.py` à la racine jusqu'au 2026-10-28 —, port 8001) tient déjà Kokoro/XTTS/Bark préchargés.

**Fix Kokoro (⏳, avec soin — ne pas casser AI-assistant/synthesizer)** : le thread Kokoro de
`wama/views.py` est un **bug d'archi** (la vocalisation AI-assistant recharge Kokoro dans
Django au lieu d'appeler le microservice TTS déjà chaud). → **router la vocalisation vers le
microservice TTS + retirer le thread/`_get_kokoro`**. Élimine la course env ET garde l'instantané.

> ⚠⚠ **CORRECTION 2026-08-31 — ce fix était à MOITIÉ fait, et c'est la moitié manquante qui a
> masqué la panne pendant des mois.** Étape 1 (router vers le service) : ✅ faite le 28/08
> (client commun `common/tts/service_client.py`). Étape 2 (**retirer `_get_kokoro`**) :
> ❌ **jamais faite** — le repli en-process est resté. Or `.env` pose `HTTP_PROXY` sans
> `NO_PROXY` et `settings.load_dotenv()` l'injecte : `requests` proxifiait donc l'appel à
> `localhost:8001`, le proxy UGE répondait sa **page d'erreur HTML**, et CHAQUE vocalisation
> repartait en silence dans le chemin que cette ligne voulait supprimer — ~90 s d'attente et
> une charge GPU dans un worker gunicorn. Constat de Fabien : « je n'ai jamais eu de lecture
> instantanée ». **Prouvé** : même appel, `HTTP 503` + page proxy sans neutralisation,
> `HTTP 200` + JSON du service avec `http_proxy.local_proxies()` (brique généralisée depuis
> `ollama_proxies`, qui portait seule ce geste).
> **Leçon** : *un repli qui remplace silencieusement le chemin réparé cache l'échec de la
> réparation* — le ticket paraissait clos, il ne l'a jamais été en pratique. Le retrait de
> `_get_kokoro` reste à faire, APRÈS validation écran que le chemin normal tient (on ne retire
> pas un filet avant d'avoir vérifié le sol).
> ⚠ La ligne ci-dessus « le microservice tient déjà Kokoro/**XTTS**/Bark préchargés » explique
> le souvenir d'un « XTTS qui prend la relève » : le préchargement réel est `TTS_PRELOAD`
> (kokoro seul → **kokoro-onnx** depuis le 31/08, chargement mesuré **3,3 s** contre **87,9 s**
> pour le `.pt` — et le démarrage ATTEND ce préchargement). L'autre cause possible était un
> `engine_for_model()` qui renvoyait `'coqui'` pour TOUT nom inconnu : **corrigé**, il lève.

**Orchestration (`model_manager`)** : registre des modèles **épinglés/keep-warm** + budget
VRAM + **éviction LRU** des modèles à la demande (s'appuie sur memory_manager/cleaner existants).
**Reclaim VRAM inter-app** : ✅ brique livrée 2026-07-24 (`memory_manager.ensure_free_vram(needed_gb)`
+ registre `register_vram_unloader`, transcriber inscrit via `apps.py`) / ⏳ adoption = 0 appelant
applicatif (le call-site diariseur a été annulé par le revert `6cc37ec`). 🔄 *2026-10-26* : un
appelant, la stratégie FULL_GPU de `memory_manager` (`c10c597b`, `memory_manager.py:951`) ;
aucun appel direct d'app.
Set temps réel : LLM→Ollama, vocalisation/preview→microservice TTS, speak→service vocal (`/stt`, livré les 10 et 12/10, relevé du 2026-11-10), à l'origine futur service Whisper
chaud, traduction→Ollama.

### Backup réseau (vrlescot) — ✅ FAIT, 4 domaines + tirage (2026-08-10)
- **Montage WSL en place et éprouvé** : `\\vrlescot\SAVES` → `/mnt/shares/SAVES`. Le point
  « à finir » de cette ligne est clos depuis le 27/07.
- **Moteur unique** `common/services/mirror_sync.py` (`mirror_tree`, `copy_file`,
  `remote_is_available`, `resolve_remote_root`, `purge_keep_latest`, `run_mirror_job`). Aucune
  autre implémentation de copie/miroir dans le projet — ne pas en réintroduire.
- **4 domaines** sous `DEEP_LEARNING/` : `MODELS`, `DB`, `MEDIAS`, `INSTALL` (secrets).
  Planification beat : modèles 01:30 (depuis le 2026-09-30), config 02:20, médias 02:30, base 03:30, **avant** la purge de rétention
  de 04:00. Boutons « Backup DB / Models / Médias » dans les outils système du model_manager.
- **Tirage** : `manage.py restore_backup --domain models|media|config` (= `mirror_tree` dans
  l'autre sens) et `manage.py restore_db` (destructif, CLI uniquement).
- Garde-fous conservés : chemin UNC hors Windows non monté → sauvegarde **désactivée** sans créer
  de dossier-poubelle (constater, pas créer) ; jamais de suppression distante (archive cumulative).
- **Liens symboliques internes — reproduits comme liens, plus recopiés (2026-09-28)**.
  `is_file()` suivant les liens, un dépôt HF sauvegardé pour la PREMIÈRE fois par `mirror_tree`
  voyait chaque poids recopié une seconde fois via son lien `snapshots/` : **58,3 Go mesurés au
  distant, sur 4 dépôts** (FastWan 24,2, MiniMax-Music3 20,6, ACE-Step 10,1, Minimax-h3 3,3). Les
  dépôts plus anciens y portaient déjà de VRAIS liens (créés hors WSL), que le test « même
  taille » sautait. Un lien vers un fichier DE la source est désormais **reproduit comme lien**
  là où la destination l'accepte (disque local), **décrit dans `.wama_links.json`** là où elle le
  refuse — ⚠ c'est le cas du partage distant : il EXPOSE les liens anciens mais refuse d'en créer
  depuis WSL (`EPERM`, mesuré) ; pour la sauvegarde, le manifeste EST le mécanisme. Le tirage
  recrée les liens des deux formes et ne rapatrie PAS les copies pleines d'anciennes passes. Un
  lien vers l'EXTÉRIEUR reste copié (seule copie de sa cible). Tenu par `tests_mirror_sync` (7).
  Nettoyage des doubles déjà partis : `manage.py dedup_remote_links` (simulation par défaut ; un
  double n'est retiré que PROUVÉ — manifeste, ou blob unique de même taille ET mêmes octets de
  tête/queue — après inscription au manifeste ; **aucun blob n'est jamais retiré** : les modèles
  désinstallés restent entiers dans l'archive, décision de Fabien ; `tests_dedup_remote_links`,
  6). ✅ **`--apply` du 28/09 : 77 doubles retirés, 58,3 Go rendus, 0 erreur** ; 2 gardés (Kokoro :
  seule copie ; un GGUF MiniMax : blob désigné d'une autre taille). Revérifié après : les 73 liens
  locaux des 4 dépôts ont une entrée de manifeste vers un blob présent de même taille ; qwen-image,
  hunyuan, bark, chatterbox intacts au distant (54 / 50 / 13 / 13 Go).
  ⚠ **Rectification du même jour** : ce paragraphe annonçait d'abord « 480 liens = 333 Go
  recopiés pour rien, qwen-image 115 Go distants pour 54 » — FAUX : mon relevé faisait un `stat()`
  qui suivait les liens DISTANTS et comptait deux fois chaque poids. La première version du
  correctif, bâtie sur ce chiffre, décrivait tous les liens au lieu de les reproduire : appliquée
  au tirage, elle aurait rendu des snapshots VIDES pour tous les dépôts anciens.
- ⚠ Le dossier `llm/ollama` (lien vers `D:\.ollama`) n'est pas parcouru : `rglob` ne suit pas un
  dossier-lien. Voulu (Fabien, 2026-09-28) : les modèles Ollama se retirent de leur registre.
- Détail et procédure de réinstallation : **`PROJECT_STATUS.md` §42**.

### Sélection centralisée — `services/model_selector.py` (FAIT, étape 3 ✅ — relevé du 2026-10-26 ; titre corrigé le 2026-10-31)
- `select_model(source, *, model_type, requires, classes, prefer_loaded, downloaded_only,
  vram_budget_gb, candidates, name_contains, priority, availability_probe)`.
- 3 concerns distincts : **téléchargé** (catalogue) ≠ **`availability_probe`** (dispo runtime,
  ex. import Python OK) ≠ **VRAM** (`get_free_vram_gb`). + règle **keep_loaded**.
- `priority` (préférence ordonnée, domine la VRAM) pour les apps « par moteur » (Transcriber
  whisper-first) ; logique VRAM-greedy (le plus gros qui tient) pour les apps « par variante ».
  *Relevé du 2026-11-10* : `select_model` reçoit aussi `benchmark_family`, `specialization`, `quality_intent`, `cloud_keys`, `user` ; le tirage pondère qualité et légèreté au curseur, le budget VRAM est un filtre, levé à curseur haut (`_best_by_vram`).
  🔄 *2026-11-12, Q10* : un modèle sans note n'est plus écarté d'office — ✅ le tirage borne
  l'inconnu (trois verdicts, `model_selector.unrated_verdicts`) ; ✅ la prévision dit sur quoi le
  choix repose et ce qu'elle n'a pas comparé (13/11) ; ⏳ l'aide `WamaModelHelp` montrera les notes
  calculées → **§30.1** (méthode : `WAMA_QUALITE §0`).
- **Descriptions à deux tiers** : `AIModel.description` (long) + `description_short` (court),
  dérivation auto, migration 0003. `WamaModelHelp` : court sous le sélecteur + long en ⓘ.
- **Étape 3 (✅ — relevé du 2026-10-26 : 9/9 apps à modèle, par `resolve_model_choice` ou la
  couverture commune ; l'ancien sélecteur de l'anonymizer retiré le 2026-10-12, R117)** : 2 adopteurs — **composer** (2026-07-21, auto-model VRAM-greedy,
  `utils/auto_model.py`) + **transcriber** (2026-07-24, `backends/manager.py` via `priority`
  whisper-first — contrairement au plan initial qui l'excluait). ~~Reste : app par-variante
  (describer/imager) + faire de l'anonymizer `ModelSelector` un fin adaptateur.~~ *(soldé : aucune
  `class ModelSelector` dans `wama/` au 2026-10-31, R117)*

### Capacités des modèles → filtrage UI + sélection + cross-app (🔄 — `WamaModelCaps` livré le 2026-06-17, `9464ff25` ; `model_caps_ui` 8 apps au 2026-10-26 ; unifié avec ci-dessus)
> Décidé 2026-06-17. **Pas un quick-win** : nécessite un schéma de **capacités par modèle**.
Définir, dans le catalogue (`AIModel.extra_info` ou champs dédiés), les **capacités** de chaque
modèle : `supports_cloning` (voix custom), `languages` supportées, modalités, taille/qualité,
aptitude par tâche… **Source UNIQUE** consommée par :
- **Filtrage UI dynamique** : n'afficher que les voix/langues **compatibles** avec le modèle
  choisi (ex. masquer « Mes voix » si le modèle ne clone pas ; restreindre les langues).
  Concerne **synthesizer** (voix/langues), **avatarizer** (voix TTS), **ai-assistant**
  (voix de vocalisation + capacités LLM), potentiellement **imager** (capacités modèle).
- **Sélection intelligente par tâche** (`select_model` + `requires`/capacités).
- **Description dynamique** (`WamaModelHelp`) déjà branchée.
→ À faire **en même temps que le model_manager intelligent** (mêmes métadonnées). Exposer via
l'endpoint catalogue + un helper commun `WamaModelCaps` (front) qui filtre les `<select>`
dépendants au `change` du modèle. Lié à [[project-assistant-vision]] (TTS auto-select).

---

## 6. wama-dev-ai — Phases

> Principe : Claude réfléchit · wama-dev-ai exécute · L'humain valide

### Phase 1 — Audit read-only 🔄
- [x] Prompt audit + format rapport JSON
- [x] `run_audit.py` avec AuditToolRegistry restreint
- [x] AGENTS.md enrichi (règles UI + section wama-dev-ai)
- [x] Fix VRAM (décharge Ollama + WAMA avant audit) — ⚠ RETIRÉ le 2026-10-14 (`735933dd`,
  `REMOVAL_LEDGER R128`) : il contredisait le gouverneur ; remplacé par `role_utils.local_llm_guard`
- [x] Fix format DeepSeek Coder V2 (Format 6 + strip hallucinations)
- [x] Migrer vers `qwen3-coder:30b` (remplace deepseek-coder-v2:16b — config.py + views.py mis à jour)
  — **révisé (2026-07-20, nuance Fabien)** : `qwen3-coder:30b` PAS exclu — simplement trop lourd
  pour l'agentique quand l'hôte 24 Go est partagé. Défaut fiabilisé = **`gemma4:e4b`** ; la
  sélection doit à terme être **pilotée par le model_manager** (VRAM dispo → choisir
  qwen3-coder:30b ou mieux selon la prospection), cf. `config.py::select_model_for_role()`
- [x] Mémoire persistante `memory.json` — bugs connus, règles, notes — + outil `write_memory` + injection prompt
- [x] Premier audit complet avec `write_report` appelé — **FAIT 2026-07-17** : campagne « état des
  lieux vision », 6 audits ciblés avec rapports écrits + contre-vérification Claude (fiabilité
  mesurée : positifs cités ~100 % exacts, affirmations d'absence fausses 4/6 → protocole consigné
  dans `docs/construction/archive/VISION_STATUS.md` annexe + mémoire projet)
- [ ] Cron nightly : `0 2 * * *`

### Phase 1b — Schémas d'architecture WAMA (read-only, tâche de fond) ⏳
> WAMA grossit vite et on perd la vue d'ensemble de ce qui est déjà en place. wama-dev-ai
> (accès lecture codebase, RAG) maintient en continu :
- **Schéma fonctionnel** : flux apps ↔ services (Ollama, microservice TTS, Celery/Redis) ↔
  modèles ↔ converter ↔ media_library ; queues GPU/default ; temps réel vs batch.
- **Schéma descriptif** : composants, dépendances, points d'injection communs (common/),
  inventaire des services persistants et des modèles chauds.
- Régénéré périodiquement (diff vs version précédente) → évite l'oubli de l'existant.
- **Gros chantier wama-dev-ai à prévoir** (au-delà de l'audit) : à cadrer.

### Phase 2 — Tests API nocturnes 🔄 *(relevé du 2026-10-26)*
> Le besoin (smoke par app, la nuit) est servi par la campagne COMMUNE (`common/services/nightly_tests.py`,
> tâche planifiée `common.run_nightly_tests`), pas par wama-dev-ai ; ⏳ restent l'outil, le compte
> DRF dédié et le rapport ci-dessous.
- Outil `wama_api_call(endpoint, method, params)` dans AuditToolRegistry
- Auth wama-dev-ai via token DRF (compte dédié `wama-dev-ai`)
- Smoke tests par app : add → start → poll → verify result
- Rapport `api_health_YYYY-MM-DD.json`

### Phase 3 — Veille modèles (intégrée dans Model Manager §5) 🔄 *(relevé du 2026-10-26)*
> ✅ rôle `scout` (`wama-dev-ai/run_scout.py`, HF + GitHub), recherche nommée et outil
> `search_models` (Ollama ET Hugging Face depuis le 2026-12-04) ; ⏳ la veille PLANIFIÉE — `model_watcher_task` n'existe pas.
- Outil `hf_search(query, task)` dans wama-dev-ai
- Intégration avec `model_watcher_task` du model_manager

### Phase 4 — MCP 🔄 *(relevé du 2026-10-26)*
> ✅ MCP livré le 2026-09-15 (`a6c25930`, surface `wama-dev` `130b6b18`) ; « exposer
> `select_model_for_role()` via MCP » ÉCARTÉ le même jour (MCP = des outils, §8d) ; sélection
> unifiée 🔄 : les rôles passent par `development_models`, `cli.py` et l'audit lisent encore `config.py`.
- Exposer `select_model_for_role()` via MCP
- Sélection de modèles unifiée WAMA ↔ wama-dev-ai

---

## 7. Converter — Conversion universelle de fichiers multimédias

> Équivalent FileConverter mais avec meilleure qualité de conversion.
> App WAMA standalone + menu contextuel Filemanager + chaîne cross-apps.
> Conventions WAMA complètes obligatoires : queue, duplicate, profils, batch.

### Principes d'intégration architecturale

**Le Converter est une librairie de backends autant qu'une app.**
Deux modes d'utilisation :

1. **Standalone / file d'attente** — app Converter classique (upload → paramètres → process)
2. **Inline depuis une autre app** — appel direct des backends Converter en fin de tâche,
   sans passer par la file du Converter

**Pattern inline (Imager, Enhancer, Synthesizer…) :**
```python
# En fin de tasks.py de chaque app, si output_format demandé :
if item.output_format and item.output_format != 'original':
    from wama.converter.backends.image_backend import convert_image
    result_path = convert_image(result_path, item.output_format, options)
```
L'utilisateur choisit le format de sortie directement dans le modal de paramètres de l'app,
sans avoir à placer le fichier dans la file du Converter.

**Registre des formats disponibles — extension de `app_registry.py` :**
```python
CONVERTER_OUTPUT_FORMATS = {
    'image': ['jpg', 'png', 'webp', 'tiff', 'avif', 'bmp'],
    'video': ['mp4', 'webm', 'mov', 'mkv', 'gif'],
    'audio': ['mp3', 'wav', 'ogg', 'flac', 'aac', 'm4a'],
    'txt':   ['pdf', 'docx', 'md', 'html'],
}
```
Chaque app lit `CONVERTER_OUTPUT_FORMATS[output_type]` pour peupler son dropdown de sortie.

**Deux modes depuis le Filemanager :**
- **"Ajouter au Converter"** → file d'attente Converter, contrôle complet des paramètres
- **"Conversion rapide"** → modal léger inline dans le Filemanager, `POST /converter/quick/`,
  conversion synchrone, lien de téléchargement direct — sans file d'attente

**Chaîne de process cross-apps dans un job Converter :**
- Image : format + upscaling Real-ESRGAN (Enhancer) + débruitage (Enhancer)
- Vidéo : format + enhancement audio DeepFilterNet (Enhancer)
- Outpainting (élargissement cadre) : redirect vers Imager (tâche générative)

### Architecture ✅ (2026-04-14)
```
wama/converter/
├── models.py              # ConversionJob + ConversionProfile (profils sauvegardables)
├── views.py               # index, upload, start, status, download, delete, duplicate, clear_all
├── tasks.py               # route type média → backend + chaîne options cross-apps
├── urls.py
├── backends/
│   ├── image_backend.py   # Pillow + Wand (ImageMagick)
│   ├── video_backend.py   # FFmpeg (ffmpeg-python)
│   ├── audio_backend.py   # FFmpeg + pydub
│   └── document_backend.py # HTML→PDF via brique commune common/utils/html_render.py ; fallback pandoc
└── utils/
    └── format_router.py   # détection type entrant → formats sortie + options cross-apps disponibles
```

### Features

| Feature | Statut | Notes |
|---------|--------|-------|
| Conversion image (format, qualité, resize) | ✅ | Pillow — `backends/image_backend.py`. **2026-12-15** (décision de Fabien : « métadonnées gardées ») : le profil de couleur est TOUJOURS gardé (il se perdait à chaque conversion), EXIF et XMP gardés sauf « Retirer les métadonnées » (`strip_metadata`, ils étaient retirés sans réglage pour les garder), WebP « Sans perte », couleurs du JPEG (4:4:4 / 4:2:2 / 4:2:0, Auto = celles de la source JPEG), compression PNG et résolution du PDF au schéma (lues par le moteur, jamais réglables) — `_carried_info` |
| Conversion vidéo (format, fps, résolution, CRF, extraction audio, GIF) | ✅ | FFmpeg — `backends/video_backend.py`. **2026-12-15** : codec (H.264 / H.265 / AV1 / VP9, refusé en le disant dans un conteneur qui ne l'accepte pas), débit cible et débit maximal (x264/x265 plafonnés à la cible : mesuré, ils débordaient de 84 % sur 3 s), profondeur 8 / 10 bits (`video_codec_args`) ; le SON d'une vidéo reçoit les réglages audio et il est RECOPIÉ quand rien ne le transforme (il était réencodé à chaque conversion) ; l'extraction du son passe par le moteur audio (le MP3 ignorait le débit choisi, le WAV était toujours en 16 bits) |
| Conversion audio (format, bitrate, canaux, normalisation EBU R128) | ✅ | FFmpeg — `backends/audio_backend.py`. **2026-12-15** : « Inchangée » partout (`audio_encoding`, `media_probe.probe_audio_encoding`) — fréquence et profondeur de la SOURCE quand rien n'est demandé (un WAV 24 bits sortait en 16, la normalisation rendait du 192 kHz) ; fréquences 16 à 96 kHz, une fréquence que le format n'enregistre pas refusée (MP3 ≤ 48 kHz, Opus 8/12/16/24/48) ; quantification 16 / 24 / 32 bits entiers ou flottants, tramée, soxr en précision 24 (28 tombait à 0,003× le temps réel derrière `loudnorm`) ; débit par `-b:a` pour tout format avec perte (`a3b037dee`) |
| App standalone queue (upload, start, status, download, duplicate, clear_all) | ✅ | `views.py` + `tasks.py` + template + JS |
| Menu contextuel Filemanager — "Envoyer vers Converter" | ✅ (2026-06-01) | Mode file d'attente ~~: `POST /converter/quick/` avec `queue_only=1`~~ *(2026-10-26 : import
STANDARD comme toutes les apps, `filemanager` → `import_to_converter` ; `queue_only` retiré par
`6c7dbf0c`)* → job PENDING, params réglés ensuite sur la page Converter (modal item Phase 0). Aussi en multi-sélection. |
| Menu contextuel Filemanager — "Conversion rapide" | ✅ (2026-06-01) | Entrée top-level dédiée → modal `#converterQuickModal`. **Vraie conversion à la volée** (modèle FileConverter) : job **éphémère** (jamais dans la file, `ephemeral=True`), sortie écrite **à côté de la source** (`dest_dir`, anti-collision de nom), barre de progression inline, refresh auto de l'arbre, puis `dismiss` (ligne DB supprimée, fichier conservé). ~~Presets qualité Web/Équilibré/Max~~ → **curseur commun** `quality_intent` depuis le 2026-11-19 (rendu du schéma par `WamaParams`, effet réel servi par `converter:api_presets`, geste de la ⚙) ; la barre et la fin de conversion, cassées depuis le 22/08 (`job_id`) et le 18/09 (`DONE`/`ERROR`), réparées le même jour (`WAMA_LLM` point 7). Visible pour tout type convertible. |
| Presets de qualité (Web/Équilibré/Maximum) | ✅ (2026-06-01) | `utils/quality_presets.py` — image (quality 80/90/98), vidéo (CRF 23/20/16 + preset x264), audio (160/224/320k). Appliqués en mode rapide ; l'explicite l'emporte. video_backend honore l'option `preset`. |
| Conversion rapide — annulation + robustesse | ✅ (2026-06-02) | Endpoint `cancel` (revoke Celery + suppression job éphémère) ; annulation à toute fermeture de modale (Annuler/X/Esc/backdrop via `hide.bs.modal`) ; **sortie atomique** (temp → move) → annuler/échouer ne laisse jamais de fichier corrompu près de la source ; **garde-fou** : worker muet >20 s → message "le worker ne répond pas" + revoke du job zombie. Tâches Celery désormais auto-découvertes (`autodiscover_tasks()`). |
| Modal Paramètres item (édition output_format + options sur job existant) | ✅ (2026-05-16) | Endpoint `POST /settings/<pk>/` *(corrigé le 2026-11-10)* + form dynamique selon media_type ; bouton "Appliquer" et "Appliquer & (Re)lancer" |
| Profils de conversion sauvegardables | ✅ (2026-05-16) | Endpoints `profile_list/save/delete` ; dropdown filtré par media_type dans panneau settings ; bouton "Sauver comme profil…" dans modal item |
| Option upscaling ×2/×4 (Real-ESRGAN via Enhancer) | ✅ IMAGE (2026-08-18) / ⏳ vidéo | Wiring complet : schéma dérivé de `CROSS_APP_OPTIONS` (params.py), split `options`↔`cross_app_options` (views.update_settings), application inline `utils/cross_app.py` (`common/backends/ai_upscaler.upscale_image_file` ; upscaler tiré du catalogue depuis le 2026-09-30, `59ad80cb`, denoise IRCNN — *corrigé le 2026-11-10*). **Upscale VIDÉO différé** : ~~mécanisme à extraire de `enhancer/tasks.py::_enhance_video` (2ᵉ consommateur) APRÈS validation GPU du during enhancer~~ mécanisme extrait depuis le 21/09 (`enhancer/backends/media_backend.py:67` `enhance_video`, rendu commun `video_render`) ; ⏳ le brancher au converter reste à décider (cf. Phase 2 ci-dessous) *(corrigé le 2026-10-31)* |
| Format de sortie inline dans chaque app (Imager, Enhancer…) | ✅ *(relevé du 2026-10-26)* brique commune `common/utils/output_formats.py`, adoptée par imager, enhancer, synthesizer, composer et anonymizer (process « Sortie » commun, `anonymizer/tasks.py:100` `output_step`, `params.py:30` — ajouté le 2026-10-31) | `CONVERTER_OUTPUT_FORMATS` disponible depuis app_registry, UI livrée par le schéma commun ; avatarizer aussi (`wama/avatarizer/workers.py:562`) *(2026-11-10)* |
| Batch avec aperçu avant/après sur échantillon | ⏳ Phase 5 | Essentiel sur gros volumes |
| Conversion document (PDF ↔ DOCX ↔ MD ↔ HTML ↔ TXT) | ✅ Phase 4 (2026-06-01, chaîne PDF refondue 2026-07) | Pandoc + pypandoc 1.13 ; PDF input via PyMuPDF ; **HTML→PDF = brique commune `common/utils/html_render.py`** (Chromium headless → WeasyPrint → fallback pandoc/xelatex — commits 34e84af/8013f22/1329638) |
| Option enhancement audio lors conversion vidéo (Enhancer) | ✅ (2026-08-18) | DeepFilterNet via `cross_app_options` : audio direct (ré-encodage au format cible) + vidéo (demux → enhance → remux, flux vidéo copié) — `utils/cross_app.py` ; ⚠ validation GPU navigateur = Fabien |
| **Rotation** (90°/180°/270° + flip H/V) | ✅ Phase 6 (2026-05-16) | PIL `Image.Transpose` / ffmpeg `transpose,hflip,vflip` |
| **Crop de zone** (image + vidéo, UI canvas) | ⏳ Phase 7 | Vision initiale — canvas JS overlay + ffmpeg crop |
| Extraction de frames vidéo | 🔄 Phase 8 | Intervalle fixe ou détection de scène ~~(PySceneDetect)~~ — ✅ 2026-11-25 la DÉTECTION des plans, par ffmpeg (filtre `scdet`, aucune librairie de plus) : fonction `converter.shots`, piste « Plans » rangée une fois par fichier (`ROUTE §10.7.14 ⑲`) · ⏳ l'extraction d'images (une par plan, ou à intervalle fixe) |
| Concaténation (N fichiers → 1) | 🔄 Phase 9 | ✅ 2026-11-10 images / PDF → UN PDF (`common/utils/pdf_pages.pages_to_pdf`) : le fichier unique de tout lot dont les résultats sont des pages, et les textes d'un lot en un document (`WAMA_APP_CONVENTIONS §9.10`) et le dépôt « un seul document » du Reader · ⏳ vidéo / audio (FFmpeg concat demuxer) |
| Time-lapse / slow-motion (interpolation RIFE/DAIN) | ⏳ Phase 10 | Modèle ~500 MB, deps lourdes |
| **Watermarking invisible** (stéganographie) | ⏳ Phase 11 | Vision initiale (Claude) — lib `stegano` ou DWT |
| **Shell integration OS** (Win .reg / macOS Service / Linux .desktop) | ⏳ Phase 12 | Vision initiale — accès depuis explorateur natif |
| Option outpainting → redirect Imager | 💡 P3 | Tâche générative, Imager en est la maison (§7b) |

### Plan d'implémentation par phases (2026-05-16)

> Vision initiale → ce plan déroule les features manquantes par ordre de priorité et de risque.

| Phase | Sujet | Statut | Effort | Risque |
|---|---|---|---|---|
| **0** | Modal Paramètres item (édition output_format + options par job) | ✅ 2026-05-16 | ~110 l | Faible |
| **1** | Profils sauvegardables (ConversionProfile + UI) | ✅ 2026-05-16 | ~170 l | Faible |
| **2** | Options cross-app (upscale + audio enhance) | ✅ 2026-08-18 (sauf upscale vidéo, différé — son préalable, « extraire le mécanisme en brique », est rempli : la route `enhancer/backends/media_backend.enhance_video` est sans Django depuis le 21/09 et passe par le rendu commun `video_render`, son gardé, depuis le 2026-10-29 ; ⏳ la brancher au converter reste à décider) | ~230 l | Moyen (perf vidéo) |
| **3** | `output_format` inline dans Imager / Enhancer / Synthesizer | ✅ 2026-06-02 | ~150 l + 3 mig | Moyen |
| **4** | Document backend (Pandoc) | ✅ 2026-06-01 | ~150 l + pypandoc + pandoc binaire | Moyen (binaire système) |
| **5** | Batch avec aperçu avant/après sur échantillon | ⏳ | ~200 l | Moyen |
| **6** | **Rotation** 90°/180°/270° + flip H/V (image + vidéo) | ✅ 2026-05-16 | ~120 l | Faible |
| **7** | **Crop de zone** (UI canvas overlay + ffmpeg crop) | ⏳ | ~250 l | Moyen |
| **8** | **Extraction de frames** (intervalle + détection de scène) | 🔄 détection des plans ✅ 2026-11-25 (`converter.shots`, ffmpeg) ; ⏳ l'extraction | ~150 l ~~+ scenedetect~~ | Faible |
| **9** | **Concaténation** N fichiers → 1 (FFmpeg concat) | 🔄 images/PDF → un PDF ✅ 2026-11-10 (§9.10 des conventions) ; ⏳ vidéo/audio | ~120 l | Faible |
| **10** | **Time-lapse / slow-motion** (RIFE/DAIN interpolation) | ⏳ | ~200 l + modèle 500 MB | Élevé |
| **11** | **Watermarking invisible** (stéganographie) | ⏳ | ~100 l + lib stegano | Faible |
| **12** | **Shell integration OS** (Win .reg / macOS Service / .desktop) | 💡 | ~200 l/OS | Moyen |
| **13** | **Batch** : modèle `ConversionBatch`, multi-fichiers groupés par nature, fichier d'URLs (preview/Individuel), groupes UI + actions (start/réglages/delete) | ✅ 2026-06-03 | ~350 l + mig 0003 + `common/utils/batch_common.py` | Moyen |

### Intégration cross-apps (pattern tasks.py) ✅ *(relevé du 2026-10-26)*
> `converter/utils/cross_app.apply_cross_app_options` (appelé par `converter/tasks.py`) ;
> l'agrandisseur est TIRÉ du catalogue depuis le 2026-09-30 (`59ad80cb`) et vit dans
> `common/backends/ai_upscaler.py` (le chemin `enhancer/utils/` ci-dessous n'existe pas) ;
> ⏳ agrandissement vidéo différé. Exemple d'origine :
```python
# Exemple : conversion image + upscaling
result = image_backend.convert(input_path, output_format, options)
if options.get('upscale'):
    from wama.enhancer.utils.ai_upscaler import upscale_image
    result = upscale_image(result, model=options['upscale_model'])
```

### Dépendances — voir `requirements*.txt` + `start_wama_*.sh` (source vivante ; WeasyPrint +
### provisioning Chromium ajoutés 2026-07, ce bloc figé était périmé)
```
pip install ffmpeg-python pydub pypandoc Wand
# Wand nécessite ImageMagick installé système
# Pandoc nécessite pandoc binaire installé système
# Optionnel : py7zr (archives .7z), rarfile + unrar (lecture .rar),
#             Calibre 'ebook-convert' (mobi/azw3)
```

### Archives & Ebook (2026-06-01) ✅

| Capacité | Statut | Notes |
|---|---|---|
| Archives (zip ↔ tar ↔ tar.gz/bz2/xz ↔ 7z) | ✅ | `backends/archive_backend.py` — extract + repack. stdlib pour zip/tar ; `.7z` via py7zr (optionnel), `.rar` lecture via rarfile (optionnel) |
| Ebook epub/fb2 | ✅ | Via Pandoc (`document_backend`) |
| Ebook mobi/azw3/azw | ✅ (si Calibre) | Route Calibre `ebook-convert` ; erreur claire si binaire absent |

Parité FileConverter atteinte : image, vidéo, audio, document, ebook, archive.
Gaps restants mineurs : ~~présets non exposés sur la page Converter (réservés au mode rapide)~~ ✅
2026-09-21 (le curseur commun porte les positions nommées, `013c8d59`), archives chiffrées non gérées.

### Articulation avec `wama/common/utils/video_compat.py` (décision 2026-05-12)

Le helper inline `ensure_h264()` (sync, blocking, sans UI) vit dans
`wama/common/utils/video_compat.py` — utilisé directement par les
pipelines en cours d'exécution (cam_analyzer.upload_camera, fallback
legacy quad-crop, anonymizer/enhancer si besoin futur de sources HEVC
iPhone, etc.).

Converter est la couche utilisateur **au-dessus** : async via Celery,
progress UI, choix de format/codec, batch. Quand l'utilisateur demande
explicitement une conversion .mov → .webm avec progression, c'est
Converter. Quand un pipeline interne a besoin d'un .mp4 H.264 playable
*maintenant*, c'est `common.video_compat.ensure_h264()`.

Converter consomme `common.video_compat` **en interne** pour son cas
trivial H.264 (pas de duplication de logique ffmpeg). À implémenter
quand l'app Converter sera reprise.
⏳ *Relevé du 2026-11-10* : aucun appel dans `wama/converter/`.

---

## 7b. Imager — Outpainting (élargissement de cadre) ⏳

> Tâche générative (diffusion) — appartient dans Imager, pas dans Enhancer ni Converter.
> Accessible depuis un bouton "Outpainting" dans Enhancer et depuis Converter (P3).

- Modèle : Stable Diffusion Inpaint via Diffusers, ou FLUX Inpaint
- LaMa (Large Mask) : alternative légère pour fonds simples sans contenu complexe
- ProPainter : référence open source pour l'outpainting vidéo
- Paramètres : direction d'extension (gauche/droite/haut/bas), ratio, prompt optionnel

⏳ **Autres capacités d'image encore absentes de WAMA** (retouche d'une zone, ControlNet, colorisation,
panoramas) : la liste vit au §34.2, avec le dossier de l'app Editor.

---

## 8. Transcriber — Correction assistée

> Contexte : synchronisation audio/texte précise avec surlignage du mot courant,
> interface d'édition manuelle + suggestion IA. Inspiré de Whispurge / Sonal.
> WaveSurfer.js déjà présent dans WAMA (Composer). `coherence_suggestion` déjà en DB.

### État actuel
- ~~`word_timestamps=True` passé à faster-whisper → `seg.words` disponible **pendant** la transcription mais **non sauvegardé**~~
  ✅ *2026-10-26* : les mots sont CONSERVÉS dans `segments_json` (`{word, start, end, probability}`,
  `whisper_backend.py:299`) et l'éditeur s'en sert (bornes entre mots, réancrage)
- `TranscriptSegment` : granularité segment (phrases 5-15s), pas mot
- `Transcript.coherence_suggestion` : texte corrigé par LLM déjà en base
- SRT généré depuis les segments (suffisant pour sous-titrage, insuffisant pour clic-sur-mot)

### Phase 1 — Sauvegarde word timestamps ✅ (autrement que planifié — relevé du 2026-10-26)
> Pas de champ `words_json` : les mots vivent dans `segments_json`. Qwen3-ASR est en service
> depuis le 2026-09-28 (`801ba9a5`), l'heure au mot donnée par l'aligneur. Plan d'origine :

| Tâche | Fichier | Notes |
|-------|---------|-------|
| Extraire `seg.words` dans la boucle de collecte | `whisper_backend.py` | `[{word, start, end, probability}]` par segment |
| Nouveau champ `words_json = JSONField` | `models.py` + migration | Backup complet des timestamps mot |
| Adapter `qwen_asr_backend.py` | `qwen_asr_backend.py` | Quand dépendances résolues (cf. §0) |

### Phase 2 — Vue correction interactive ✅ LIVRÉE (autrement que planifié)

> Référence du domaine : `wama/transcriber/TRANSCRIBER_CORRECTION.md` (ne pas maintenir le
> détail ici). ⚠ *2026-10-26* : la page est une SURFACE déclarée depuis le 2026-10-21 (`e235ee0b`,
> `transcriber/surfaces.py`, l'ancienne adresse redirige) ; `save_correction`/`save_meta`/
> `waveform_peaks` sont retirés (R165, R166), restent les routes de geste `retime`/`write-cursor`/
> `write-results`/`suggest-speakers`. Réel livré à l'époque : URL `GET /transcriber/edit/<pk>/` (+ `save_correction`/`save_meta`/
> `suggest_speakers`/`waveform_peaks`), champs `corrected_segments_json` (JSONField) +
> `correction_status` (`none/draft/done`), migration 0010. Le plan ci-dessous est HISTORIQUE.

**URL (plan initial) :** `GET /transcriber/<pk>/correct/`

| Fonctionnalité | Détail |
|----------------|--------|
| Waveform + playback | WaveSurfer.js (déjà dans Composer) |
| Surlignage mot courant | Basé sur `words_json` + `currentTime` player |
| Défilement auto | Fenêtre de ~5 lignes centrée sur le mot courant |
| Clic sur mot → seek | Click handler sur chaque `<span data-start>` |
| Édition inline | `contenteditable` par segment avec sauvegarde AJAX |
| Suggestion IA | Panneau `coherence_suggestion` — "Appliquer" par segment ou global |
| Export | Re-génération SRT/TXT corrigé + nouveau champ `corrected_text` |

**Nouveaux champs DB (plan initial — réel : `corrected_segments_json` + `correction_status` `none/draft/done`) :**
- `Transcript.corrected_text = TextField` (texte final validé)
- `Transcript.correction_status = CharField` (PENDING / IN_PROGRESS / DONE)

### Phase 3 — Enrichissements 🔄 *(relevé du 2026-10-26)*
> ✅ bande de qualité par SEGMENT (confiance ASR) ; ✅ navigation clavier et marquage « revu »
> (`TRANSCRIBER_CORRECTION §2a`) ; ⏳ le surlignage par MOT et les homophones.
- Highlight automatique des mots à faible confiance (probability < seuil → fond orange)
- Suggestions d'homophones pour les erreurs détectées (LLM local)
- ✅ Export WebVTT (sous-titres web) *(2026-12-04, `common/utils/subtitles.py` : offert au ⬇ à côté du SRT)*
- Mode "révision rapide" : navigation clavier entre segments à corriger

### Phase 4 — Vidéo sous-titrée et transcription traduite ⏳ *(décisions de Fabien du 2026-11-25)*
> Des COMBINAISONS d'apps, offertes depuis la page d'arrivée (`CARD_DESIGN §11.8` exigence 6) et
> faites par le PIPELINE commun (`ROUTE §10.6`), jamais dans la page. Rien de codé.
- **Garder la vidéo, sur demande** — mesuré le 2026-11-25 : l'import par URL ne prend que l'audio
  (`Transcript.WAMA_INGEST`, mode `audio`, `transcriber/models.py:20-23`) et un fichier vidéo
  déposé est réduit à son audio, la vidéo jetée (`transcriber/views.py:311-331`). La vidéo se
  garde quand l'utilisateur veut une vidéo sous-titrée (place disque), l'audio en étant toujours
  extrait pour la transcription.
- **Deux sorties vidéo au choix** — WAMA n'en produit aucune (aucun multiplexage ni incrustation
  de sous-titres, mesuré par motif `subtitles=|mov_text|-c:s|incrust` dans `wama/`) :
  (1) MKV à PISTES de sous-titres, une par langue, interchangeables au lecteur — le défaut à
  plusieurs langues (le MP4 accepte des pistes `mov_text`, moins bien lues et sans style) ;
  (2) MP4 aux sous-titres INCRUSTÉS dans la langue choisie (réencodage). Rangées parmi les
  formats DÉCLARÉS du ⬇ de la card (aujourd'hui TXT · SRT…), comme le ZIP de lot les lit
  (`WAMA_APP_CONVENTIONS §9.10`).
- **La transcription traduite** — le transcriber n'a pas d'étape de traduction (ses process :
  nivellement, débruitage, transcription, import, alignement, locuteurs, résumé, cohérence —
  `transcriber/function_specs.py`) : une étape qui emprunte la brique de traduction
  (`common/utils/translator.translate_text`) et le choix de langues de l'utilisateur. Préalable :
  la langue d'une lecture (`WAMA_QUALITE §2` M4, ordre texte → profil → autre).
- **Les PAROLES d'une chanson en sous-titres** ✅ *(question de Fabien, 2026-12-04 : « exporter les
  paroles en srt pour sous-titrer un clip musical […] ou pour permettre de les afficher sur un
  prompteur […] Ou bien vaut-il mieux laisser ça au Transcriber » — tranché et livré le même jour, plus bas)*.
  Elles sortaient du ⬇ en JSON brut.
  **Avis du concile du 2026-12-04** (six chapeaux, Albert + ILaaS, dossier neutre ; les cinq ont
  répondu, le vert — `llama-3.1-8b` — sans idée neuve ; arbitre `mistral-small-4-119b`). *Unanimes* :
  oui, depuis le Composer — il a déjà les mots, une seconde écoute par le Transcriber n'y ajoute rien
  et son filtre de parole écarte le chant ; SRT d'abord, VTT ensuite ; UN rendu commun de lignes
  datées, que le Transcriber emploierait aussi (il écrit son SRT lui-même,
  `transcriber/views.py::build_transcript_bytes`) ; une seule entrée de menu à plusieurs formats,
  comme une partition. *Partagés* : le LRC (paroles des lecteurs de musique ; l'arbitre le reporte au
  jour où un prompteur précis le demande) ; les paroles corrigées (le jaune et le vert les veulent
  dans le fichier, le noir et l'arbitre non : « un algorithme d'alignement à part entière »). Pas de
  prompteur dans WAMA : un fichier pour un logiciel tiers.
  **Confronté au code et aux données** (lecture seule, 2026-12-04) :
  (1) ⚠ *l'arbitre se trompe sur les paroles corrigées* : la brique existe, c'est l'étage A du
  Transcriber (`common/services/word_anchoring.anchor_turns`, `TRANSCRIBER_CORRECTION §10.5`). Essayée
  sur les six cards qui portent des paroles horodatées, le champ « Paroles » ligne par ligne : 100 %
  des mots retrouvés sur quatre, 81 % sur une, 8 % sur la dernière (son champ dit autre chose) — le
  taux dit donc quand retomber sur les paroles entendues ; et les lignes sont alors celles de
  l'utilisateur, pas un découpage à 14 mots.
  (2) 🔴 *le préalable : les heures* — celles de ces six fichiers sont toutes ESTIMÉES (1 437 mots,
  tous `interpolated`) : un SRT fait de ces fichiers serait lisible, pas calé. ⚠ **Corrigé le même
  jour** : j'avais écrit « ces chansons sont en anglais et en chinois, il faut d'abord un aligneur
  anglais ». Faux, conclu de l'ÉTIQUETTE de langue et non des mots : trois sont en FRANÇAIS
  (« Plus d'eau », dite « en »), trois en anglais (dites « zh »). L'aligneur français, installé, n'était
  donc jamais appelé sur une chanson française.
  (3) `words_segments` (le découpage de l'aperçu) rend des lignes jusqu'à 57 s à l'écran, par ces
  heures estimées ; aucune ne dépasse deux lignes de 42 caractères.

  **Ce que WAMA a DÉJÀ pour caler un texte sur un audio** (demande de Fabien, 2026-12-04 : *« regardes
  déjà tout ce qu'on a déjà dans wama […] Les paroles ne seront pas forcément en anglais »*) :
  | brique | ce qu'elle fait | langues |
  |---|---|---|
  | `word_anchoring.anchor_turns` (étage A) | prend l'heure des mots d'une AUTRE écoute, sans modèle | toutes |
  | `acoustic_alignment.refine` (étage B) | l'aligneur du catalogue réécoute les mots incertains | français seul |
  | écoutes qui datent chaque mot | Whisper ; Parakeet, Canary, Fluid Speech ; Kyutai | ~100 ; 25 européennes ; fr, en |
  | repères de mesure d'une partition (`score_timing.sync_of`) | l'heure de chaque mesure | sans objet |
  | ACE-Step, code déjà embarqué (`lyric_timestamp.py`) | l'heure des paroles QU'IL CHANTE, rendue en LRC ; notre backend ne l'appelle pas | toutes les siennes |

  **Mesuré sur trois chansons réelles** (2026-12-04, lecture seule ; mots du texte de Qwen3-ASR à moins
  de 0,5 s d'une écoute datée INDÉPENDANTE — un accord entre deux moteurs, pas une vérité relue) :
  | chanson | heures estimées | avec l'existant |
  |---|---|---|
  | n°1859, français | 20 % (écart médian 1,3 s) | **94 %** (0,08 s) : aligneur français, contre Parakeet |
  | n°1625, anglais | 21 % (1,2 à 1,4 s) | **74 à 81 %** (0,3 s) : texte ancré sur l'écoute de Whisper, contre Parakeet |
  | n°2192 « A Forest », anglais | aucune référence | aucune : Whisper y invente (4 mots distincts sur 36), Parakeet n'entend que 28 mots |

  La voix ISOLÉE n'aide pas l'écoute, au contraire (n°1859 : Whisper passe de 141 mots distincts à 4,
  Parakeet de 134 à 3) et ne change rien pour l'aligneur (91 % contre 94 %) : on écoute le morceau entier.
  ✅ **Corrigé** : l'aligneur se choisit sur la langue du TEXTE, sinon sur celle que l'écoute a dite
  (`acoustic_alignment.language_to_align`, pour les trois appelants) — Qwen3-ASR disait « en » à chacune
  des huit tranches d'une chanson française ; et la langue d'une écoute découpée est la plus PARLÉE, plus
  celle du premier passage (`_transcribe_passes`, la règle qu'avait déjà le Transcriber). Un fichier de
  paroles déjà écrit garde ses heures : il se refait en relançant son étape.

  **Ordre proposé** : ① ancrer le texte entendu sur une écoute datée quand la langue n'a pas d'aligneur
  (rien à installer ; le taux d'ancrage dit quand s'y fier — 0,76 sur le n°1625) → ② le rendu commun de
  lignes datées (SRT, VTT), le Transcriber porté dessus : il écrit du SRT à quatre endroits et déclare un
  VTT que rien ne rend → ③ l'entrée de menu du ⬇ (la forme `variants` d'une partition), depuis le champ
  « Paroles » quand il s'ancre, sinon l'entendu, en le disant → ④ seulement si « A Forest » n'est pas un
  cas rare : UN aligneur multilingue par la route, Qwen3-ForcedAligner-0.6B (11 langues dont français,
  anglais, chinois ; Apache-2.0 ; sa librairie est installée depuis le 2026-09-28, pas ses poids) plutôt
  qu'un aligneur par langue.
  ✅ **① ② ③ décidés par Fabien (« Ok pour toutes tes propositions ») et livrés le 2026-12-04** :
  ① dans une langue sans aligneur, les mots entendus prennent les heures d'une SECONDE écoute par Whisper,
  le modèle de transcription par défaut (`acoustic_alignment._anchored_on_listening`) ; le texte reste celui
  de la première. Rejoué sur les écoutes réelles des trois chansons : 20 → 78 % et 21 → 74 % des mots à
  moins de 0,5 s de Parakeet, aucun mot perdu ; sur « A Forest », l'écoute en boucle n'est PAS crue
  (4 % de mots communs, seuil `SAME_TEXT` 0,5) et les heures restent estimées, ce que la card dit.
  ② `common/utils/subtitles.py` : UNE écriture SRT et VTT, que le Transcriber prend partout (⬇, fichier rangé,
  références des corpus) — 482 transcriptions réelles, SRT identique à l'octet près — et son ⬇ offre enfin le
  VTT. ③ les paroles horodatées s'offrent en SRT · VTT · JSON sur une ligne du ⬇, comme une partition : la
  card, le lot, le dossier connecté et l'assistant les lisent à la même déclaration
  (`ProcessSpec.result_format='timed_words'` → `export_formats.file_formats`, aucun nom d'app).
  Les mots sont ceux du champ « Paroles », ligne par ligne, là où c'est ce qu'on entend
  (`subtitles.lyric_cues`) ; le reste garde les mots de l'écoute, et un refrain écrit une fois est sous-titré
  chaque fois qu'il est chanté. Un fichier déjà écrit garde ses heures estimées : relancer son étape.
  **Joué sur la carte graphique le 2026-12-04, deux chansons en anglais** : n°1625 (« Let's Go To Work »), par
  son ▶ d'étape en service — 458 mots aux heures toutes réparties avant, 349 exactes et 94 estimées après
  (76 % retrouvés), 200 s ; n°2193 (« A Forest »), essai sans rien écrire — la seconde écoute n'a pas reconnu les
  paroles, refusée et dite, les heures restent estimées. L'essai a montré que de meilleures heures sur les MÊMES
  mots périmaient le rendu, qui ne lit pourtant que les mots : l'étape déclare désormais l'empreinte de ses mots
  (`output_fingerprint`, `composer/tasks._heard_lyrics` ; garde `tests_lyrics`, contre-épreuve rouge).
  ⏳ ④ l'aligneur multilingue, seulement si les cas comme « A Forest » sont fréquents.
  **Prompteur et karaoké** 💡 → **§32.7** (intention de Fabien, même jour) : l'avis du concile ci-dessus
  (« pas de prompteur dans WAMA ») ne vaut pas décision.

---

## 8b. Describer — Mode scientifique

> Contexte : WAMA développé au Lescot (laboratoire SHS, Ergonomie, Sciences Cognitives pour les Transports).
> Mode principalement orienté SHS / Sciences Cognitives / Ergonomie, mais architecture généraliste.
> `output_format = 'scientific'` existe déjà dans le modèle — résumé global uniquement. *(Le champ
> s'appelle `output_style` depuis le 2026-08-02, `20851ba1`.)*

### Phase 1 — Détection sections + résumés structurés ⏳

**Pipeline :**
```
PDF
  → PyMuPDF get_text("dict") → fontsize + bold flags → détection headings
  → Segmentation : Abstract / Introduction / Méthodes / Résultats /
                   Discussion / Conclusion / Références
      (tolérance regex pour structures non-IMRaD — fréquentes en SHS)
  → LLM Ollama (Qwen3.5) par section — prompt rôle-spécifique
  → Fiche structurée : titre, auteurs, année, mots-clés, résumé global + par section
```

**Points de vigilance :**
- PDFs multi-colonnes → ordre PyMuPDF incorrect → fallback GLM-OCR
- Articles SHS souvent sans structure IMRaD standard → regex flexible + fallback bloc
- Longueur > contexte LLM → chunking par section avec chevauchement 128 tokens

**Interface interactive :**

| Composant | Détail |
|-----------|--------|
| URL | `GET /describer/<pk>/scientific/` |
| Panneau gauche | PDF natif browser (iframe + PDF.js) |
| Panneau droit | Fiche par section en accordion Bootstrap |
| Navigation sync | Clic section → scroll PDF (via anchor page) |
| Chaque section | Résumé LLM + texte original expandable + bouton "Copier" |

### Phase 2 — Enrichissement externe ⏳
- **Semantic Scholar API** (gratuite) : papiers liés, nb citations, abstract, DOI
- **Isidore API** (SHS francophones) : source complémentaire pour corpus Lescot
- Affichage "Références" avec liens DOI cliquables

### Phase 3 — Intégration RAG 🔄 *(relevé du 2026-10-26)*
> ✅ un résultat describer entre au RAG par le GESTE de l'inspecteur (`ea854ce4`) et se rappelle par
> `memory_recall` ; ⏳ citations de passages par section (attend la Phase 1).
> **Tranché par Fabien le 2026-10-26** : *« pas d'indexation automatique. C'est un geste
> utilisateur. »* — la ligne ci-dessous, contraire à la décision du 2026-08-21 (l'entrée au RAG est
> un GESTE, `d0841e97`), est retirée par décision. ⚠ Ne vise que le RAG : l'index de recherche
> par le contenu des files (service de vectorisation, espace `media`) est un autre mécanisme.
- ~~Indexation automatique du papier dans le RAG utilisateur après analyse~~ — retirée le
  2026-10-26 (décision) : le papier entre au RAG par le geste « Ajouter au RAG » de l'inspecteur
- Q&A sur le papier depuis l'AI assistant WAMA avec citations de passages

---

## 8c. RAG WAMA + WAMA Notebook

> Stack retenu : **ChromaDB** (déjà utilisé dans un projet parallèle) + **nomic-embed-text** (Ollama).
> ⚠ *Stack RÉEL (relevé du 2026-10-26)* : **Postgres + pgvector** (ChromaDB abandonné le 2026-08-20,
> `WAMA_MEMORY §7`) + **qwen3-embedding:4b** par le service de vectorisation commun (bge-m3 du 20/08
> au 19/10).
> Fondation de l'AI assistant WAMA contextuel et du WAMA Notebook.

### Phase 1 — Fondation RAG ✅ (2026-08-20/22, autrement que planifié — relevé du 2026-10-26)
> Brique `wama/common/memory/` (pas `wama/rag/`), entrée par GESTE `add_to_rag` (pas de tâche
> d'indexation), page `/common/rag/`, bouton dans l'inspecteur (pas d'indicateur sur les cards),
> rappel hybride RRF. Référence : `WAMA_MEMORY.md`. Le plan ci-dessous est HISTORIQUE.

**Architecture :**
```
wama/rag/
├── store.py       # ChromaDB client + gestion collections par user
├── embedder.py    # nomic-embed-text via Ollama /api/embeddings
├── indexer.py     # chunking + indexation (Celery task)
└── retriever.py   # hybrid search : vectoriel + keyword fallback
```

**Stratégie de chunking :**
| Type de document | Stratégie |
|-----------------|-----------|
| Articles scientifiques | Chunk = section (via Describer §8b) |
| Documents généraux | 512 tokens, chevauchement 64 tokens |
| Transcriptions | Chunk = segment (start/end conservés pour référencement temporel) |
| PDFs scannés | Chunk post-OCR (GLM-OCR ou docTR) |

**Intégration Médiathèque :**
- Case "Ajouter au RAG" sur chaque asset (PDFs, transcriptions, notes)
- Tâche Celery `index_asset_task(asset_id)` → extract → chunk → embed → ChromaDB
- Vue `GET /rag/status/` : nb documents indexés, taille collection, dernière MàJ
- Indicateur visuel "indexé RAG" sur les cards de la Médiathèque

### Phase 2 — Modèles scientifiques ⏳

Benchmark après Phase 1 validée sur corpus Lescot réel :

| Modèle | Rôle | Taille | Source |
|--------|------|--------|--------|
| `OpenScholar_Retriever` | Embedding spécialisé scientifique | n.c. | HuggingFace/OpenSciLM |
| `OpenScholar_Reranker` | Reranking résultats RAG | 0.6B | HuggingFace/OpenSciLM |

Décision d'intégration basée sur mesure qualité retrieval vs `nomic-embed-text`.

### Phase 3 — WAMA Notebook ⏳

**Concept :** Vue "Notebook" dans la Médiathèque — sélection d'un corpus de sources →
session de travail Q&A + génération de contenu depuis ces sources.

| Fonctionnalité | Détail |
|----------------|--------|
| Sélection multi-sources | PDFs, transcriptions, notes, URLs |
| Q&A avec citations | Réponse + passage source + nom document + page |
| Résumé de collection | N documents → 1 synthèse (Describer) |

**Génération podcast depuis documents :**

| Étape | Outil WAMA |
|-------|-----------|
| Script LLM (1 narrateur) | Ollama (Qwen3.5) |
| TTS | Synthesizer WAMA (backend disponible — Higgs non fonctionnel pour l'instant, cf. `PROJECT_STATUS` « Higgs Audio V2 », *renvoi corrigé le 2026-11-10*) |
| Musique de fond + ambiance | Piste secondaire dans Composer — mix avec le speech |
| Export | MP3 + transcript du podcast |

> Evolution future : 2 voix (débat/analyse) une fois le TTS multi-voix stabilisé.

---

## 8d. LiteLLM — Couche LLM unifiée + Mode hybride WAMA

> Principe dual-mode : **Mode local** (défaut, 100% Ollama, pas de surprise) +
> **Mode hybride** (clés API utilisateur, cloud optionnel, jamais activé sans action explicite).
> LiteLLM sert de couche d'abstraction — même API, provider interchangeable.

### Phase 1 — Couche d'abstraction locale ✅ (2026-04-14)

✅ Livrée : `llm_chat()` (`wama/common/utils/llm_utils.py`), `LITELLM_PROVIDER='ollama'`
par défaut, zéro breaking change. Détail archivé : `docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md`.

### Phase 2 — Mode hybride utilisateur 🔄 *(relevé du 2026-10-26)*
> Clés personnelles chiffrées, niveau cloud, plafond d'hébergement livrés (15/09 → 03/10) ;
> restent les étapes 4-7 ci-dessous, 4c et B3.

**Concept :** Chaque utilisateur peut configurer ses propres clés API cloud depuis son profil.
WAMA utilise alors le provider cloud à la place d'Ollama pour les tâches sélectionnées.

| Provider | Modèle conseillé | Cas d'usage |
|----------|-----------------|-------------|
| Grok (xAI) | `grok-3` | Généraliste, contexte long, coût modéré |
| OpenAI | `gpt-4o` | Vision, code, qualité référence |
| Anthropic | `claude-sonnet-4-6` | Raisonnement, SHS, longues analyses |
| Mistral AI | `mistral-large-latest` | Francophone, SHS, souveraineté EU |

**Architecture :**
- ⚠ **CORRECTION (vérifié 2026-08-01)** : « clés stockées via `UserProviderConfig` (déjà en place) »
  était **inexact**. `UserProviderConfig` (`media_library/models.py:196`) porte les clés des
  **banques de médias** (`MediaProvider` = Wikimedia / Pixabay / Freesound), pas des LLM. Il n'existe
  **aucun stockage de clé LLM par utilisateur** — c'est le PATRON à reproduire (`requires_api_key`,
  `api_key_label`, `api_key_help_url`, section dédiée du profil), pas une brique à réutiliser telle
  quelle. Le commentaire de `settings.py:587` induit la même erreur et reste à corriger.
  ✅ *Résolu le 2026-09-15* (`de1180d6`) : `accounts.UserApiKey` (chiffrée) ; `UserProviderConfig`
  chiffré lui aussi ; commentaire de `settings.py` corrigé. *Une seule table depuis le 2026-12-24*
  (`UserApiKey`, page « Mes connexions » : `PROFILES_PERMISSIONS §1.13`).
- **Ce qui marche DÉJÀ** : LiteLLM lit les clés **nativement depuis l'environnement**
  (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `XAI_API_KEY`…). Passer `api_key=` n'est pas requis, et
  aucun appelant ne le fait. Preuve outillée : `python manage.py llm_gateway_check`
  (`--provider xai --model grok-3` = appel cloud réel). `ANTHROPIC_API_KEY` est renseignée dans
  `.env`. Le chemin cloud est donc fonctionnel **au niveau instance** ; ce qui manque est le
  **par-utilisateur** (multi-tenant) — optionnel pour un labo mono-instance.
- **Le vrai verrou pour « lever le goulot local »** : le choix du provider est **global**
  (`LITELLM_PROVIDER`, tout ou rien). Pour qu'un modèle cloud alimente une app, il doit se déclarer
  **par tâche**, dans la chaîne descriptive (registres) comme le reste — pas par un réglage global
  ni par un `if` dans chaque app. Sans ça : on connecte, mais on ne peut pas utiliser.
  ✅ *Levé (15/09 → 30/09)* : le fournisseur se DÉRIVE du modèle choisi ou tiré
  (`assistant_engine.resolve_turn_model` ; apps : `options_cloud`) ; `LITELLM_PROVIDER` n'est plus
  que le défaut d'instance.
- **SECOND VERROU, mesuré le 2026-08-20 — le catalogue ne sait pas DÉCRIRE un modèle cloud.**
  `AIModel` n'a ni `execution` (local/cloud), ni provider cloud dans `ModelSource` (qui n'énumère
  que des apps WAMA + `ollama`/`huggingface`/`custom`), ni coût. Pire : `select_model()` filtre
  `is_downloaded=True` **par défaut** → tout modèle cloud serait mécaniquement exclu de la
  sélection automatique. C'est ce verrou-ci, plus que LiteLLM (déjà câblé), qui empêche
  d'étendre la sélection automatique au cloud. Chantier :
  ✅ *① et ② livrés le 2026-09-15* (`cf1610cd`, 4b ci-dessous).
  ① champs `execution` + valeurs cloud de `ModelSource` + `cost_tier` (`free`/`metered`/
  `subscription`) ; un modèle cloud a `vram_gb=0` et sa disponibilité = clé API présente ;
  ② `select_model()` : VRAM et `is_downloaded` ne s'appliquent qu'aux locaux (le tri par
  `benchmark_index`/`quality_index` fonctionne déjà tel quel, le banc tiers note du cloud) ;
  ③ **politique de routage déclarative, par tâche** — *confidentialité d'abord* (un flag de
  sensibilité force le local, non négociable : c'est ce qui rend le cloud acceptable pour un
  labo SHS) — ✅ **TRANCHÉ par Fabien le 2026-10-02 : pas de verrou supplémentaire.** Le cloud est
  un CHOIX DE L'UTILISATEUR, déjà porté par son profil (`cloud_policy` : « 100 % local » / « cloud
  si saturé » / « cloud autorisé », garde `cloud_models.cloud_access`), et Albert est l'API de la
  DINUM, hébergement souverain français (SecNumCloud) : l'audio qui part chez Albert ne quitte pas
  la sphère publique française. Le « flag de sensibilité » par tâche n'est donc PAS à construire —,
  puis *gratuit d'abord* (`local → cloud free → cloud payant`, arbitrage Fabien),
  puis *capacité* (contexte/VRAM saturés → escalade cloud, dont `_route_model_by_context` est
  déjà l'embryon local) ; ④ override utilisateur `auto` par défaut (patron `resolve_auto_model`
  de l'imager). ⚠ Le choix manuel est un **override**, jamais le mécanisme principal.
- ⭐ **PLAN « SÉLECTION AUTOMATIQUE UNIVERSELLE » (2026-10-12, demande de Fabien)** — *« quelque
  chose de fiable, robuste, universel, applicable partout (toutes les apps, tous les mondes), qui
  tient compte de ce qui est en place en local et distant et qui, selon le geste utilisateur,
  privilégie ce qui ne sature ni WAMA en local ni les quotas »*. Reprend la conception de la
  session « bascule entre clouds » (close le même jour, question transférée ici).
  **État mesuré le 12/10** (lignes lues) :
  - « cloud si saturé » ne fait RIEN au tirage : `allowed_cloud_keys` rend l'ensemble vide hors
    « cloud autorisé » (`cloud_models.py`, `if policy == 'local_only' or (automatic and policy
    != 'cloud_allowed')`) ; aucun signal de saturation n'existe (`gpu_is_busy` et
    `global_queue.free_at` existent, personne ne les lit pour ça) ;
  - aucune bascule sur panne : un 429 attend `Retry-After` ou le délai de la source, retente UNE
    fois le MÊME fournisseur (`llm_utils._completion`, `RATE_LIMIT_RETRIES = 1`), puis le tour
    échoue. Mesuré : un modèle `:free` d'OpenRouter en 429 → **83,8 s** d'attente, puis l'erreur ;
  - aucun compte de quota par fournisseur (ni base, ni cache) ;
  - quatre règles d'admission parallèles : `allowed_cloud_keys`, `dev_cloud_keys`
    (`development_models.py`), `remote_stt_key` (`speech_input.py` — le PREMIER modèle distant
    par ordre alphabétique) et `role_utils.resolve_model` de wama-dev-ai (défaut fixe en cloud) ;
  - une app ne reçoit du cloud que si son schéma déclare `options_cloud`
    (`auto_model.declared_cloud_keys`) — c'est juste : un distant doit savoir faire la tâche.
  **Cible** : UN chemin — admission (profil : QUAND, JUSQU'OÙ, À QUEL COÛT) → candidats locaux et
  distants → ordre de PRÉFÉRENCE dérivé du profil → santé des fournisseurs → appel avec bascule
  par nouveau tirage. Aucune chaîne écrite à la main ; LiteLLM Router écarté (une seconde logique
  de choix à côté du catalogue).
  **Étapes, du plus sûr au plus structurant :**
  1. ✅ **Coût lu PAR MODÈLE à l'admission** (12/10) : les modèles gratuits d'un fournisseur
     facturé (19 chez OpenRouter) entrent au tirage sans le consentement « payant » ; ceux d'une
     source qui les sert à condition d'entraîner (`free_models_need_data_reuse`, mesuré : 404
     « Free model training » sous `deny`) n'y entrent qu'au dernier cran du plafond. Gardes :
     `tests_cloud_models.FreeModelsOfAMeteredSourceTest`.
  2. ✅ **Bascule sur panne** (13/10) : 429, 5xx, délai dépassé, connexion refusée → le
     fournisseur est noté SATURÉ (durée = `Retry-After`, sinon celle de la source ; 3 min pour une
     panne) et le tirage AUTOMATIQUE l'écarte le temps de la note — pour tout appelant, puisque
     tous lisent `allowed_cloud_keys`. ⚠ Sauf le tirage de DÉVELOPPEMENT jusqu'au 2026-10-20 : il
     reprenait ses souverains du choix MANUEL, sans l'exclusion — désormais commune aux deux
     (`cloud_models.drop_unavailable`, `WAMA_LLM` §« 2026-10-20 »). Domicile : `cloud_models` (l'admission), pas
     `resource_governor`, qui gouverne les ressources LOCALES ; la note vit dans le cache partagé.
     L'assistant en est le premier utilisateur : modèle tiré → relais immédiat, sans l'attente de
     60 s, une source jamais reprise dans le même tour, bascule DITE ; modèle choisi → relais
     PROPOSÉ, joué en un clic sur le web. Détail et gardes : `WAMA_LLM.md` (§ limite de débit
     d'Albert). **Restes** : ① le relais EN COURS D'APPEL pour une app (une tâche qui a tiré son
     modèle puis échoue) attend l'étape 5 — un chemin d'appel commun « tirer puis appeler » ;
     d'ici là, une app profite de la note à son lancement SUIVANT ; ② la transcription d'Albert
     (`albert_asr_backend`, sa propre attente sur 429) ne pose pas encore la note (✅ 14/10,
     `b4c259af` : il passe par `source_quota`) ; ③ le relais
     peut être le modèle LOCAL, chargé à froid (jusqu'à ~2 min mesurées) — l'étape 4 dira quand
     le local est admis (GPU occupé, file longue).
     **Complété le 13/10 (relecture du harnais à la bascule)** : le relais garde les messages du
     tour — prompt, skill de rôle, contexte du labo, historique, outils joués —, donc le même
     harnais. Deux trous fermés : un relais vers le LOCAL est préparé comme un départ local
     (fenêtre ET traduction de la demande, `assistant_engine._prepare_local_model`) ; le DERNIER
     appel, après la limite d'outils, bascule aussi. La note et l'écart se lisent dans les
     journaux (`[cloud] … noté saturé`, `[cloud] écartées du tirage`) : sans eux, « quota ou
     défaut ? » ne se tranchait pas.
     🔄 **Bascule d'un modèle à l'autre chez un même fournisseur (2026-12-19, décision de Fabien :
     « il faut essayer jusqu'à retrouver un modèle qui tourne »)** — la règle « une source jamais
     reprise dans le même tour » ci-dessus est REMPLACÉE : chez ILaaS, un modèle arrêté faisait
     écarter les quatre qui tournaient. Une note vise désormais le MODÈLE quand le fournisseur a
     RÉPONDU par une panne (5xx, délai dépassé), le fournisseur entier seulement quand il ne répond
     pas (connexion refusée) — `llm_utils.provider_saturation`, `source_quota.note_saturation(model=)`,
     `saturated_models` ; la note dure le temps d'une panne (`OUTAGE_NOTE_S`, 3 min : ces services
     reviennent souvent quelques minutes plus tard). Le relais de l'assistant retient les MODÈLES
     essayés (`_failover_target`), celui des rôles accepte un autre modèle du même fournisseur
     (`role_utils._relay`) ; le tirage des apps (`play_drawn_model`) en profite par l'admission
     commune. Gardes : `tests_cloud_failover`, `tests_llm_providers`, `tests_cloud_models`
     (`SaturatedSourceOutOfTheDrawTest`), `tests_dev_ai_app_role` ; contre-épreuve faite.
     ⏳ **Pas de sonde de disponibilité** (question de Fabien : « les API permettent-elles de
     consulter la disponibilité sans consommer ? ») : la liste des modèles d'une clé
     (`cloud_models.list_remote_models`, relue par `refresh_key`) ne consomme aucun jeton mais dit
     ce qui est OFFERT, pas ce qui TOURNE. Une route d'état par modèle, sans jeton consommé, reste
     à MESURER source par source (non vérifiée ici) ; d'ici là, la note passive sur un vrai échec
     suffit et ne coûte rien.
  3. ✅ **Quotas comptés** (2026-10-14, `b4c259af` — `common/services/source_quota.py`) : requêtes par (CLÉ, source, modèle) et par fenêtre — *corrigé le 2026-11-10, mesuré : la ligne disait « par (utilisateur, source) » ; la portée est la clé (`user:<pk>` ou une seule `instance` pour tous ceux qui n'ont pas la leur, `source_quota.py:25-27`, `saturation_scope` l.67-75)* —, contre les quotas
     DÉCLARÉS sur la source (OpenRouter sans crédit : 20/min et 50/jour ; Albert) → la source est
     tenue pour saturée AVANT le 429.
     ➕ **Mesuré le 14/10** (une vraie réponse par fournisseur, compte `fabien.moreau`) :
     - **Albert** dit ses limites PAR MODÈLE sur `GET /v1/me/info` (`limits[]` : `router_id`,
       `type` ∈ rpm/rpd/tpm/tpd, `value`) — 11 groupes pour 11 modèles, de 10/min · 1000/jour à
       500/min · 50 000/jour ; et ce qui a été consommé sur `GET /v1/me/usage` (par tranche,
       filtrable par modèle, `requests` compris). ⚠ `/v1/models` ne porte pas le `router_id` :
       QUELLE limite vaut pour QUEL modèle ne se lit pas encore. ~~Aucun en-tête de limite sur la
       réponse de chat~~ — *périmé, remesuré le 2026-12-25 : chaque réponse, servie ou refusée,
       annonce ses limites (`x-ratelimit-*`) PAR MODÈLE, en requêtes et en jetons ; lues par
       `source_quota.announced_limits`* ;
     - **ILaaS** (`llm.ilaas.fr`) : aucun en-tête de limite, pas de `/me/info` (404) — rien
       d'annoncé ; **ILaaS RAG** (même passerelle qu'Albert) : `gpt-oss-120b` sans aucune limite
       (rpm/rpd/tpm/tpd vides) ;
     - **OpenRouter** : pas mesuré (aucune clé sur ce compte) ; sa doc annonce `GET /api/v1/key`.
     **Tranché par Fabien le 14/10** : un quota peut dépendre du MODÈLE (Claude, Albert) ou être
     PARTAGÉ par un groupe de modèles (les gratuits d'OpenRouter) — la SOURCE le déclare par
     défaut, le modèle distant le surcharge (patron du coût, étape 1). Domicile : le registre des
     sources (`external_sources`) + UNE brique commune de comptage et de saturation, pour TOUT
     service externe — pas `llm_chat` seul : cinq endroits gèrent aujourd'hui un 429 chacun à sa
     façon (`llm_utils`, `albert_asr_backend`, `search_engines/base`, `prospector` pour le Hub et
     Artificial Analysis, GitHub). La note de saturation de l'étape 2 y déménage. Un service sans
     quota annoncé n'est jamais bloqué par le compte ; le 1ᵉʳ 429 réel apprend le plafond.
  4. ⏳ **Ordre de préférence décidé par le profil** (demande de Fabien) : au dernier cran
     (« commercial, même s'il garde mes données »), les modèles GRATUITS commerciaux passent
     d'abord, pour épargner le GPU local et les quotas souverains ; puis le souverain ; puis le
     local ; le payant seulement sur consentement. En dessous, l'ordre ③ (`local → cloud gratuit
     → payant`). « Cloud si saturé » devient effectif : GPU occupé / file trop longue / VRAM
     insuffisante → le distant est admis. Forme : un RANG de préférence par candidat, appliqué
     avant la qualité (patron de `priority` dans `select_model`), le plancher de capacité de
     l'appelant restant prioritaire (`agent_candidates` de l'assistant outillé).
     ➕ **Le curseur est INERTE entre distants** (mesuré le 13/10 sur un compte « cloud
     autorisé », 20 distants admis : la prévision rend `ilaas:qwen-3.8-27b` aux curseurs 0, 50
     et 100). Cause : un distant coûte **0** au score (`model_selector._best_by_vram`, `costs =
     {… 0.0 if is_cloud(m) …}`) ; entre distants seule la qualité départage, donc le meilleur
     gagne à tous les crans ; face à un local, le terme « légèreté » lui est toujours acquis.
     Le coût 0 est voulu (« il ne prend rien sur CETTE carte ») ; ce qui manque est un coût
     propre au distant — sa vitesse apprise (`eta_estimator.comparable_speeds`, lue seulement si
     TOUT le lot en a une) ou sa latence. À trancher avec le rang de préférence : décision de
     Fabien.
     ✅ **Tranché par Fabien le 14/10** :
     - l'ordre du dernier cran est CONFIRMÉ ; c'est le réglage « QUAND » qui décide de l'ordre
       (« en dessous » disparaît) : « cloud si saturé » → le local d'abord, le distant quand le
       local est saturé ; « cloud autorisé » → le distant gratuit d'abord (commercial puis
       souverain au dernier cran), puis le local, le payant sur consentement ;
     - SATURÉ = la demande ne tient pas tout de suite en VRAM (`resource_governor.
       effective_free_gb`) ET ne se traitera pas avant un délai réglable par l'utilisateur
       (`global_queue.free_at`) — **défaut 0** : qui a choisi « cloud si saturé » a accepté que
       ses données sortent, on ne le fait pas attendre ;
     - l'ASSISTANT n'est pas une tâche : il doit être toujours disponible — un distant admis
       passe avant tout chargement local, le local ne sert que si aucun distant n'est admis ;
     - le coût d'un distant au curseur : la VITESSE MESURÉE pour une tâche d'app, le TEMPS DE
       RÉPONSE (délai avant le 1ᵉʳ mot, chargement compris) pour l'assistant — ce dernier n'est
       pas encore chronométré ;
     - un modèle tiré en DISTANT ne prend ni la file GPU, ni de place au planning, ni de VRAM.
       ⚠ Mesuré : la file et la déclaration au gouverneur suivent aujourd'hui le PROCESS
       (`task_skeleton.queue_of`, `spec.gpu`, l. 726-743), pas le modèle tiré, et
       `auto_model.vram_needed_gb` ne regarde pas l'exécution : le gouverneur doit savoir si le
       modèle est local ou distant. ✅ **Livré le 14/10** (passation de la session du gouverneur
       au grain du process) : `ProcessSpec.card_model` + `task_skeleton._holds_the_card` — un
       process qui emploie le modèle de la card, tiré distant, ne tient pas la carte ; détail et
       restes à `ROUTE §10.6` 4.5 (bloc du 14/10).
     ✅ **« Cloud si WAMA est saturé » BRANCHÉ (2026-12-14, demande de Fabien : « branche le cloud
     saturé »)**, selon la définition ci-dessus et au point UNIQUE du tirage, sans second sélecteur :
     `auto_model.resolve_model_choice` tire d'abord sans distant ; si le modèle LOCAL retenu est
     saturé (`cloud_models.local_is_saturated` — le besoin que le squelette retiendra,
     `task_skeleton.model_vram_need`, dépasse `effective_free_gb` ET `global_queue.free_at` passe
     le délai du compte), le MÊME tirage se rejoue parmi les seuls distants que ce niveau ouvre
     alors (`cloud_models.saturation_cloud_keys` = `allowed_cloud_keys(when_saturated=True)` :
     plafond, coût, abonnement et sources notées saturées compris) — `relieved_by_cloud`, qui le
     DIT (journal, console de la card). Le délai est RÉGLABLE au profil
     (`UserProfile.cloud_saturation_wait_min`, migration `accounts` 0044, défaut 0, borné à un
     jour ; carte « Modèles cloud », montré pour ce niveau seul). Vaut pour tout select qui déclare
     `options_cloud` — le modèle de langage d'une card compris : `llm_utils.drawn_llm` ne recopie
     plus l'ouverture du select, que le tirage lit lui-même —, pour le second lecteur du reader
     (`_draw_second_reader`, ses distants passés en `saturation_keys`) et pour le tour de
     l'assistant (même argument ; ses distants de saturation entrent au lot du plancher outillé).
     Gardes `tests_auto_model.CloudWhenSaturatedTest`, `tests_cloud_models` (`when_saturated`),
     `tests_api_keys` (délai borné), `tests_llm_adoption`, `reader.tests_pipeline`.
     ✅ 2026-12-15 : les COULOIRS des sous-agents la suivent aussi — chaque tirage de couloir
     (`assistant_engine._draw_key`) passe les distants de ce niveau à la même bascule, et ils
     entrent au lot de la vague, comme pour le tour ; un couloir local saturé cède donc la place à un
     distant admis (garde `tests_delegation.test_a_saturated_local_lane_may_give_way_to_a_remote_
     one`). Le CONCILE garde sa règle — il ouvre les souverains dès ce niveau
     (`development_models.dev_cloud_keys`) et refuse de se réunir sur un seul modèle
     (`_COUNCIL_NEEDS_MODELS`, Fabien 2026-12-07) — et ses tirages (avis, arbitre) passent par le
     même `_draw_key`, donc par la même bascule. ⚠ Mesuré le même jour : un compte au niveau par
     DÉFAUT (« 100 % local », `accounts/models.py:129`) n'a qu'un couloir local — ses sous-agents se
     suivent sur lui, et son concile ne se réunit pas ; rien d'autre ne le réserve (ni rôle ni niveau
     de compte : `/concile` est ouvert à tous, `assistant_commands.py:280`). La question de fond
     (un concile pour tout compte ? un défaut « cloud si saturé » quand l'établissement partage une
     clé souveraine, ILaaS ?) attend la décision de Fabien.
     ✅ Revérification du 2026-12-15 (relecteur à contexte neuf, confronté au code) : la REPRISE
     d'un tour inventé (`development_models.escalation_model`) et le RELAIS de fenêtre
     (`assistant_engine._wider_model`) tiraient sans les distants de ce niveau, que le tour et ses
     couloirs recevaient — la règle « lot + distants si saturé » était recopiée deux fois et manquait
     à ces deux appelants. Une seule lecture désormais, `development_models.agent_draw` (lot, distants
     admis, distants « si saturé »), pour les quatre ; la reprise passe par la même bascule
     (`relieved_by_cloud`). Deux défauts de la bascule elle-même : (1) la tâche qui TIRE comptait
     dans la file qu'elle attendait (le worker GPU tient son message, `global_queue.snapshot`) — sous
     l'attente par défaut de 0, une carte pleine que rien d'autre n'occupait faisait partir les
     données au distant ; elle en est écartée (`local_is_saturated(own=)`) ; (2) une bascule tirée au
     LANCEMENT (`launch_key`, l'ordonnanceur de lot), sans contexte de tâche, n'était dite qu'au
     journal ; elle l'est à la console du compte de la card. Gardes : `CloudWhenSaturatedTest`
     (file, console), `tests_delegation.test_a_saturated_local_lane_may_give_way_to_a_remote_one`
     (tour, relais, reprise) — contre-épreuves en processus, rouges.
     ✅ **L'assistant répond sans attendre (2026-12-21, accord de Fabien : « on doit lui préférer un
     modèle distant rapide ou un modèle local pré-chargé »)**. Mesuré : l'assistant de Fabien ne
     répondait plus — au curseur 100 le budget de VRAM ne borne plus le tirage
     (`QUALITY_OFFLOAD_THRESHOLD`), l'indice unifié retenait `ollama:qwen4:latest` (36 Go sur une
     carte de 24), et deux tours sont morts sur 180 s de silence d'Ollama sans relais : le relais
     sur panne (`_failover_target`) ne partait jamais d'un tour LOCAL. Deux correctifs, au point
     unique : (a) un silence d'Ollama note le MODÈLE en panne, une connexion refusée note Ollama
     entier (`assistant_engine._note_local_outage` → `source_quota.note_saturation`, la même note que
     pour un distant), et le relais part d'un tour local comme d'un distant ; (b) `agent_draw` borne
     son lot par `development_models.responsive_lot`, pour ses quatre appelants (tour, couloirs,
     relais de fenêtre, reprise) — c'est la décision du 14/10 ci-dessus, enfin tenue au tirage :
     un local noté en panne sort ; s'il existe un distant admis ou un local RÉSIDENT
     (`resource_governor.resident_models`, Ollama compris), le lot se réduit à eux (plus les
     distants « si saturé ») ; sinon les locaux qui TIENNENT SEULS sur la carte vidée de WAMA
     (`resource_governor.fits_alone` du besoin `task_skeleton.model_vram_need` — 20,3 Go au mieux
     sur 24 mesurés le 2026-11-05 ; un besoin inconnu ne tient pas), et le lot reçu si aucun ne
     tient ou si tous ses locaux sont en panne (un lot vide ferait un tirage non borné). Relecture
     à contexte neuf du même jour : la première version comparait au TOTAL de la carte (Muse
     Glimmer 1.5, 23 Go, « tenait »), recopiait la règle « déjà chargé » du sélecteur (une seule
     désormais, `model_selector.is_loaded`) et la note de panne de `llm_utils` (une seule,
     `llm_utils.note_provider_failure`, que `ollama_chat` appelle aussi), et rendait un lot VIDE
     quand tous ses locaux étaient en panne. La photo rejouée après ces correctifs a montré 18
     tirages de plus (gemma4:12b sorti du lot de fmoreau) : le `None` de `model_vram_need` dit aussi
     « rien à attendre » (son serveur le tient déjà), lu comme un besoin inconnu ; les deux se
     distinguent par la cascade commune (`auto_model.vram_needed_gb`), et la photo revient aux 24
     changements voulus. Ce qui en découle aussi : un couloir de sous-agent et
     la reprise d'un tour inventé ne tirent plus un local à charger quand un distant est admis.
     Photo des tirages
     (`draw_snapshot`, 132 tirages, avant `assistant_responsive_before_1221`) : 24 changent, tous
     `qwen4` → `ilaas/qwen-3.8-27b` (comptes à distant admis) ou `ollama/qwen3.8:latest` (fmoreau,
     100 % local), aux curseurs 85/100. `qwen4` reste le modèle du niveau DÉVELOPPEMENT (rôles en
     tâche de fond), où l'attente se tolère — *et depuis le 2026-12-22 une tâche de développement
     LIBÈRE la carte pour lui (`role_utils.DEVELOPMENT_RELEASE`, `REMOVAL_LEDGER R314`, §B1 note du
     même jour) ; l'assistant ne décharge jamais rien pour un tour.* Gardes : `tests_development_models.
     AssistantRespondsWithoutWaitingTest`, `tests_cloud_failover` (relais local, notes du silence et
     du refus), `tests_tool_result_budget.RemoteWindowRelayTest` mis à jour (un local à charger
     n'entre plus au relais quand un distant est admis) — contre-épreuves en processus, rouges.
     ✅ **Le modèle TIRÉ du tour est GARDÉ (2026-12-24, accord de Fabien : « c'est surtout là que les
     modèles doivent rester les mêmes »)** : `assistant_engine.kept_turn_model`, tant qu'il reste au
     lot de `responsive_lot`, au plus 24 h, par compte, famille et curseur — l'assistant de fmoreau
     alternait gemma4:e4b et qwen3.8 selon ce que la carte libérait (2 Go de marge). Détail et
     mesure : `WAMA_QUALITE §0`, « Le bruit de l'assistant n'en est pas un ».
     ⏳ **Restes** : le classement des distants admis par leur TEMPS DE RÉPONSE appris
     (`expected_wait`, `TURN_ETA_PREFIX`) n'est pas appliqué — entre distants, la qualité départage
     encore ; ~~le relais de CONTEXTE local (`_route_model_by_context`) choisit encore le modèle
     Ollama le plus capable sans borne de carte~~ *(soldé le 2026-12-24, `REMOVAL_LEDGER R321` : la
     bascule de fenêtre est UNE pour tout tour, `_window_relay` → `_wider_model`, et ne bouge qu'un
     modèle TIRÉ ; un modèle choisi reste le même — garde `tests_tool_result_budget.WindowRelayTest`)*.
     ⏳ ne le suivent pas : le tirage SANS select de `drawn_llm` (aucun modèle local
     nommé à juger : le repli d'Ollama décide) ; l'écoute distante (`speech_input.remote_stt_key`,
     qui ne tire aucun modèle local) ; la prévision sous un select (`predict_model_choice`, sans
     `field` : elle dit le tirage, pas la bascule).
     ⏳ **Ouvert** : séparer au profil l'assistant des traitements d'app (assistant en cloud,
     données traitées en local) — et ce qu'un assistant distant LIT d'un résultat traité en
     local. Mesuré le 14/10 : le FICHIER ne transite pas (l'assistant ne reçoit que
     `{id, name, path, size}`, `filemanager.services.enregistrer_fichier_utilisateur`, et l'app
     le lit sur le disque) ; le CONTENU du résultat, si : aperçus de 300 caractères dans les
     statuts et texte lu par l'outil de lecture de résultat (`tool_api.py:3290`, `get_item_result`).
  5. 🔄 **Un seul chemin partout** (✅ rôles de dev, 13 et 20/10, `7a86d155`, et `dev_cloud_keys` sur
     `allowed_cloud_keys` ; ⏳ `remote_stt_key`, l'enrichissement de prompts, mondes Data/Lab) : `remote_stt_key`, `dev_cloud_keys` et `role_utils.resolve_model`
     passent par le même tirage ; les mondes Data et Lab l'héritent par `resolve_model_choice`.
     ➕ **L'enrichissement des prompts de génération** (relevé le 13/10 en relisant le harnais) :
     `prompt_enrichment.enrich_generative` appelle Ollama avec un modèle d'instance
     (`WAMA_PROMPT_ENRICH_MODEL`), hors du tirage — local seul, quel que soit le profil. Le
     rallier change ce que reçoivent les apps (un prompt enrichi par un distant) : décision de
     Fabien avant le geste.
  6. ⏳ **Médias générés par un distant** (images) : OpenRouter sert 12 modèles qui rendent des
     images, **aucun gratuit** (mesuré sur sa liste le 12/10) ; aucune vidéo. À ouvrir après
     2-5, comme une capacité de la source, et sur consentement « payant ».
  7. ⏳ **Embeddings distants** (2026-10-13, demande de Fabien : à reprendre ICI). **État mesuré :**
     - ⚠ *État au 2026-10-20* : deux espaces déclarés (`common/vectors/spaces.py` — `text` =
       qwen3-embedding:4b, `media` = embeddinggemma-2), servis par le service de vectorisation
       commun (`5b7243fb`). Relevé du 13/10 :
     - un seul embedder, LOCAL et FIXE : `bge-m3` par Ollama (`memory/embed.py:32`, `/api/embed`),
       appelé en direct, hors du tirage. Aucun appel du code ne demande `requires=['embedding']`,
       alors que `albert:bge-m3` porte le drapeau au catalogue (`cloud_models.abilities_for`) :
       listé, jamais utilisé ;
     - ILaaS sert ses embeddings sur un service À PART (`rag-api.ilaas.fr`, jeton à part), déclaré
       le 13/10 comme source `ilaas_rag`, famille `rag` et non `llm` (décision de Fabien) : sa clé
       se pose sur la page Sources, RIEN ne la lit, aucun modèle ne s'ouvre (garde
       `tests_api_keys.InstanceKeyTest.test_the_ilaas_rag_key_is_stored_but_opens_nothing_yet`,
       contre-épreuve faite). Lu SANS clé sur son `/openapi.json` public : c'est **OpenGateLLM**, la
       passerelle d'Albert — `/v1/embeddings`, `/v1/rerank`, `/v1/ocr`, `/v1/audio/transcriptions`,
       `/v1/chat/completions`, collections et `/v1/search`. **Clé posée par Fabien le 13/10, mesuré
       avec elle** : `/v1/models` rend **3 modèles**, tous à coût nul — `bge-m3`
       (`text-embeddings-inference`, contexte 8192), `bge-reranker-v2-m3` (`text-classification`) et
       `gpt-oss-120b` (`text-generation`, un modèle de chat que `llm.ilaas.fr` ne liste pas).
       `/v1/embeddings` sur `bge-m3` : **1024 dimensions**, et sur deux phrases le **cosinus avec
       notre `bge-m3` local vaut 0,99999** — c'est le MÊME espace de vecteurs : un index construit
       en local se lit avec le distant, et inversement ;
     - contraintes déjà dans le code : vecteurs de **1024** dimensions (`EXPECTED_DIMS`, sinon
       refusés) ; nom du modèle STOCKÉ par ligne (`Embedded.embedding_model`), donc changer
       d'embedder = réindex complet — même un `bge-m3` servi ailleurs porte un autre nom ;
       dégradation, jamais échec (en-tête d'`embed.py`) ; le réindex est le même geste que la
       bascule prévue vers `qwen3-embedding:4b` (§ en tête de ce fichier).
     **Ce qui diffère du chat** : l'embedder est aujourd'hui une constante d'INSTANCE — un même index
     ne mélange pas deux espaces de vecteurs —, donc le tirage par profil de 1-5 ne s'y applique
     pas tel quel. Et la mémoire porte les notes PRIVÉES des comptes : un embedder distant serait la
     première sortie de son contenu hors de la machine (plafond d'hébergement du profil, §8d ③).
     ⇒ la contrainte du réindex ne tient plus qu'au NOM stocké : un `bge-m3` distant sous le nom
     `bge-m3` rendrait le relais local ↔ distant possible sans réindex (à décider, pas à supposer :
     la mesure porte sur deux phrases).
     ⚠ **2026-10-19 — l'embedder LOCAL a changé** (bascule vers `qwen3-embedding:4b`, `WAMA_MEMORY §7`) :
     le `bge-m3` d'ILaaS partageait l'espace de l'ANCIEN local, plus celui de l'index. Un relais
     distant sans réindex exigerait désormais un Qwen3-Embedding servi ailleurs, aux mêmes
     1024 dimensions tronquées.
     **Suite** : ~~clé posée, `/v1/models` mesuré~~ (13/10) → décider si
     `ilaas_rag` devient un fournisseur `llm` comme Albert (ses modèles de chat entreraient alors au
     tirage, avec ceux de `llm.ilaas.fr`) → brancher ou non `embed.py` sur un modèle distant.
     ⚑ **Ces choix reviennent à la session de routage cloud** (signalé le 13/10 par la session
     d'intégration d'ILaaS) : l'usage d'ILaaS RAG — embeddings, classement (`bge-reranker-v2-m3`)
     et son modèle de chat `gpt-oss-120b` — se décide ici, avec l'ordre de préférence de l'étape 4.
     ⚠ *Mesuré le 2026-10-26* (Fabien : « Oui, branche le service RAG d'ILaaS ») : avec la clé
     d'instance, `bge-m3` répond (`/v1/embeddings`, **1024** dimensions, 8 phrases en 0,5 s) ;
     `gpt-oss-120b`, pourtant listé, rend **404 « Unknown model »** à tout appel de chat
     (`gpt-oss-120b` comme `openai/gpt-oss-120b`) ; `/v1/rerank` (`bge-reranker-v2-m3`) rend
     **500** (« Unsupported provider », côté passerelle). Le déclarer fournisseur `llm` ferait
     entrer au tirage un modèle de chat qui échoue, et aucun mécanisme n'écarte un modèle listé
     mais injoignable : déclaration préparée puis RETIRÉE, rien n'est branché — choix soumis à
     Fabien (embeddings : l'espace `text` est `qwen3-embedding:4b` depuis le 19/10, `bge-m3`
     n'y entre pas sans réindex ; reclassement : aucune étape n'existe dans `store.recall`).
     ✅ *Décidé le 2026-10-27* (Fabien : « qwen3-embedding:4b est meilleur. On ne change rien de ce
     côté. ») : l'espace `text` de la mémoire reste `qwen3-embedding:4b`, ILaaS RAG n'est pas branché ;
     le reclassement (500 ce jour-là) n'a pas été tranché.
  **Tranché par Fabien le 13/10** : ① un modèle CHOISI à la main qui sature ne bascule pas seul —
  on le dit et on propose le relais en un clic (le choix manuel est un consentement explicite) ;
  ② la bascule vit d'emblée dans la brique commune, l'assistant en premier utilisateur.
- **Duplicata à résorber** : `wama-dev-ai/config.py::select_model_for_role` réimplémente une
  sélection RAM-aware avec chaînes de fallback, et appelle Ollama en direct (pas LiteLLM). Une
  fois la politique ci-dessus en place, c'est à **lui d'adopter la brique** (il gagne le cloud
  au passage) — plus simple que le plan initial « exposer `config.py` via MCP ».
  🔄 **Pour les rôles, c'est fait** : tirage commun pour le compte (13/10), appel local par
  `llm_chat` et relais sur la note de saturation (20/10, `WAMA_LLM` §« 2026-10-20 »). Restent
  `cli.py` et l'audit, qui lisent encore `config.py`.
- `llm_chat(provider=user_provider, api_key=user_key)` → LiteLLM route vers le bon provider
- UI : section "Providers IA" dans le profil utilisateur + indicateur "mode hybride actif"
- ⚠️ À préciser dans l'UI : **abonnement ChatGPT Plus / Claude.ai ≠ accès API**
  (API = facturation séparée à la requête, nécessite une clé API distincte)
  — ⚠ **NUANCE VÉRIFIÉE 2026-08-20** : vrai pour l'API *au sens LiteLLM* (une clé reste
  requise pour router un provider ici). Mais il existe désormais un chemin **par
  l'abonnement**, hors LiteLLM : depuis juin 2026 le titulaire peut piloter Claude Code
  programmatiquement (token OAuth `claude setup-token` + `claude -p` headless ou Agent SDK),
  avec un crédit mensuel dédié. Ce n'est PAS un provider LiteLLM et ça ne remplace pas une
  clé API — c'est la brique du canal développeur (§19.3). Ne pas confondre les deux dans l'UI.

### Phase 3 — MCP Server WAMA 🔄 (ouvert le 2026-09-15 — « faire le MCP maintenant », Fabien)

**Concept :** Exposer les outils WAMA comme serveur MCP pour clients compatibles
(Claude Code, Claude Desktop, IDEs). Distincts de LiteLLM — MCP = protocole d'outils,
pas un routeur LLM.

**Pourquoi maintenant** : interagir avec WAMA de la MÊME manière quel que soit le cerveau —
Ollama local, Claude Code sur abonnement, Albert (DINUM) ou tout cloud ajouté. L'assistant avait
UN moteur et UN registre d'outils, mais chaque cerveau y accédait à sa façon (boucle JSON en
prompt pour Ollama/LiteLLM ; aucun outil WAMA pour `claude-abo`). MCP en fait un contrat unique.

**Décisions du 2026-09-15** (Fabien, sur questions posées) :
- **MCP = OUTILS** (`tool_api`, cadre §16) ; la SÉLECTION de modèle n'y passe pas —
  `select_model_for_role` adopte la brique commune (cf. ci-dessus). ⚠ Pas de contradiction avec
  `AGENTS.md` : wama-dev-ai est en phase 4, seul MCP restait à faire (précision Fabien).
- ~~Fournisseurs LLM déclarés dans un REGISTRE DÉDIÉ~~ — **REVU LE MÊME JOUR par Fabien : pas de
  nouveau registre, on LÈVE LE VERROU du catalogue (§8d ①②).** Ma question n'offrait que « registre
  dédié » ou « tout dans `external_sources` » et OMETTAIT l'option conforme à la doctrine des
  backends (« le MODÈLE porte son moteur, le backend s'en DÉRIVE ») : un modèle cloud entre dans
  `AIModel` par DÉCOUVERTE (`GET /v1/models`, comme `/api/tags` pour Ollama), porte son moteur
  (`composition.runtime.engine`) ; le moteur s'inscrit à l'inventaire des moteurs (exécutable =
  clé posée + service joignable, patron `ollama_host._MoteurOllama`) ; la façon d'appeler est un
  backend ; adresse et clé restent dans `external_sources`. Le « fournisseur » se DÉRIVE.
  Champs §8d ① : `execution` (local/cloud), valeurs cloud de `ModelSource`, `cost_tier`
  (free/metered/subscription) — + proposé : où partent les données (local / cloud souverain /
  cloud tiers). **Albert = DISTANT SOUVERAIN** (Fabien : une clé d'API suffit à le rendre distant).
- **Politique d'usage du cloud** (Fabien, 15/09 — conforme à §16 « plein local par défaut, mixte
  cloud opt-in » et à la vision « choix explicite ») : **100 % local par défaut** ; choix GLOBAL
  sur la page profil (patron `UserProfile.prompt_enrich`, `accounts/models.py:74-81`) + choix
  PONCTUEL dans l'app par le sélecteur de modèle EXISTANT (modèles cloud grisés avec la raison) ;
  tâches sensibles déclarées « local uniquement » dans les métadonnées d'app — pas un champ par
  app. ⚠ **Garde de non-régression** : un modèle cloud n'entre dans le tirage automatique
  (`select_model`) que si l'utilisateur l'autorise ET que la tâche le permet ; sans autorisation,
  le tirage est IDENTIQUE à aujourd'hui. Sans cette garde, les scores de banc des grands modèles
  cloud gagneraient tout le tirage en silence.
- **Le curseur rapide/qualité s'y aligne** (remarque de Fabien) : il informe déjà de la saturation
  VRAM ; il proposera « baisser la qualité » OU « passer en cloud » — l'escalade par capacité de
  §8d ③, trou ouvert depuis longtemps.
- **Clés d'API PAR UTILISATEUR, en base, CHIFFRÉES au repos** (Fabien) : sort les clés du `.env`,
  et RÉPARTIT les quotas — une clé Albert partagée (10 req/min sur certains modèles) serait
  épuisée par quelques utilisateurs d'un même labo. Tranche la question laissée ouverte par
  `PROJECT_STATUS` (« chiffre-t-on les jetons au repos ? » → oui). ⚠ Le patron médiathèque
  (`UserProviderConfig`) stocke en CLAIR (`media_library/models.py:248`) et WAMA n'a aucune brique
  de chiffrement *(résolu le même jour, 4a : `secret_crypto.EncryptedTextField`, `api_key` chiffrée
  `media_library/models.py:254`, migration `media_library 0016` — marqué le 2026-10-31)* : reprendre sa FORME (`requires_api_key`, `api_key_label`, `api_key_help_url`),
  pas son stockage. UI : dans le VOLET DROIT de la page profil, pour ne pas l'allonger.
  **Clé de chiffrement = DÉRIVÉE de `SECRET_KEY`** (Fabien, 15/09 — pas de clé de plus dans
  `.env`), avec une étiquette d'usage propre ; déchiffrement par la clé courante PUIS les
  `SECRET_KEY_FALLBACKS` ; ⚠ `rotate_secrets` ne garde que 3 fallbacks (`rotate_secrets.py:199`) :
  il doit RECHIFFRER les clés stockées à chaque rotation, sinon une clé sortie des fallbacks rend
  les données illisibles en silence. Refus d'enregistrer une clé si `SECRET_KEY` est le
  placeholder de dev. (Précision : la rotation est À LA DEMANDE, aucun planificateur ne la lance
  — `INFRA_WSL_VS_WINDOWS.md:128`.) Réglage de profil à **3 niveaux** : « 100 % local » (défaut),
  « cloud si WAMA est saturé », « cloud autorisé ».
- ✅ **SECOND AXE du cloud — décision de Fabien, 2026-10-03** : le niveau dit QUAND WAMA peut
  sortir du local, deux réglages de profil disent JUSQU'OÙ et À QUEL PRIX.
  **Mesure qui l'a déclenché** : profil « cloud autorisé » + une clé d'API Anthropic → le tirage
  automatique de l'assistant rendait `anthropic:claude-opus-4-6` (facturé au jeton) aux curseurs
  0, 50 ET 100 — un distant « coûte » 0 sur la carte, donc le bout « rapide » le choisit aussi.
  1. **Plafond d'hébergement** (`UserProfile.cloud_hosting_max`) sur une échelle ORDONNÉE, celle
     des anneaux de la présentation : `private` (infrastructure de l'établissement) <
     `sovereign` (État : Albert) < `third_party` (commercial) — `external_sources.HOSTING_SCALE`,
     `hosting_within`. « Local » n'est pas sur l'échelle : c'est l'exécution sur site, réglée par
     le niveau. Défaut **souverain** (« clouds commerciaux : seulement si on les choisit »).
     Vaut pour le tirage ET pour le choix manuel (`allowed_cloud_keys`, `cloud_refusal(user,
     source)`). ⏳ Aucune source ne se déclare `private` aujourd'hui (*2026-10-26 : aucune source
     LLM ; le stockage Nextcloud l'est depuis le 10/10*) : la valeur est posée pour
     que le profil et la présentation disent la même chose le jour où un serveur de
     l'université arrive.
  2. **Modèles facturés à l'usage au tirage automatique** (`cloud_metered_auto`, défaut NON) : un
     `cost_tier == 'metered'` n'entre au tirage que sur consentement ; le choix MANUEL reste
     ouvert (nommer un modèle payant est un consentement). C'est le consommateur que `cost_tier`
     n'avait pas — à l'ADMISSION, comme le voulait `model_selector` (« le sélecteur n'arbitre
     pas local/distant »).
  Migration `accounts 0024` : un profil qui avait quitté le « 100 % local » ET posé la clé d'un
  hébergeur tiers garde son accès (plafond relevé à commercial) ; le consentement au payant reste
  à donner. Après : tirage de Fabien = `albert:deepseek-v4-flash` (0, 50), `ollama:qwen3.8`
  (100). Gardes : `tests_cloud_models.HostingCeilingTest`, `tests_api_keys.NiveauCloudTest`.
- **Découverte des modèles cloud PAR LES CLÉS DES UTILISATEURS** (Fabien, 15/09) : à
  l'enregistrement d'une clé, puis périodiquement, WAMA lit les modèles ouverts à CE compte
  (`GET /v1/models`) et les garde avec la clé ; le catalogue porte l'union, chaque utilisateur ne
  choisit que ce que sa clé ouvre (mesuré : `mistral-medium` fermé au compte de Fabien). La
  synchro du disque ne supprime JAMAIS une ligne cloud : seule la découverte cloud réconcilie les
  siennes (sinon `delete_missing` les effacerait, ou un échec réseau suspendrait la réconciliation
  de TOUT le catalogue, `model_sync.py:112-128`).
  ✅ **Le « puis périodiquement » est câblé depuis le 2026-10-04** — il ne l'était pas : la liste
  n'était relue qu'au geste « Enregistrer » du profil. Mesuré ce jour : toutes les clés dataient
  leur découverte du 18/09, et Claude Opus 5.5 / Sonnet 5.5 n'existaient pas pour WAMA. Sonde
  NOCTURNE `model_manager.refresh_cloud_keys` (beat, 01:10 → `cloud_models.refresh_all_keys`) :
  un appel par clé, erreur gardée sur la ligne sans rien fermer, fournisseurs sans liste sautés.
  Première exécution réelle : `anthropic` +2 (`claude-opus-5-5`, `claude-sonnet-5-5`).
  ✅ **L'origine se DIT sous le sélecteur** (même jour) : `AIModel.origin_label`, dérivé de
  l'exécution, de la source, de son hébergement et du coût (« Cloud souverain · Albert API
  (DINUM) · gratuit », « Local · Ollama »), servi par l'API du catalogue et affiché par
  `WamaModelHelp` — pour un distant toujours, pour un local quand la liste mêle les deux.
  L'assistant déclare désormais `help_source` : son sélecteur n'avait AUCUNE aide contextuelle.
  ✅ **L'origine se lit DANS la liste (2026-10-05).** Sous le sélecteur elle n'apparaissait qu'une
  fois le modèle choisi ; remarque de Fabien : « on ne sait pas si on choisit un modèle local ou
  distant… c'est le cas partout ». La route commune des options (`api_model_options`) range
  désormais chaque liste sous l'origine de ses modèles — « WAMA local », « Albert API (DINUM) »,
  « API Anthropic (Claude) », « Claude Code (abonnement) » — local d'abord, puis l'échelle des
  hébergements (`external_sources.model_origin`, `_groups_by_origin`). ⚠ Intitulés du 05/10 :
  depuis le 2026-10-10 ils disent hébergement · fournisseur · coût (`remote_origin_label` —
  « Cloud commercial · Claude Code · abonnement »), et le filtre « Source » du model manager les
  emploie à son tour depuis le 2026-10-22 (`WAMA_APP_GENERATION_ROUTE §10.6 P1`). Un groupe déjà nommé
  (tâche, catégorie) garde son nom suivi de l'origine ; « auto » reste en tête, hors groupe.
  Une règle, donc l'assistant et les dix sélecteurs de modèle des apps (tous sur la source
  `catalog`). ⏳ Seule liste encore écrite en dur : `diarization_model` du transcriber.
  ⚠ Non vu au navigateur : vérifié par la route réelle (4 groupes pour l'assistant) et par V8.
  ✅ **Abonnement Claude Code : le modèle se CHOISIT et se DIT** (2026-10-03, décision de Fabien).
  Le protocole `claude_cli` n'a toujours pas de liste : c'est la ligne DÉCLARÉE qui s'étend, pas
  un mécanisme neuf. La source déclare ses modèles (`ExternalSource.declared_models`) — `default`
  plus les alias que le CLI documente (`--model` : « alias for the latest model », relevé sur
  `claude --help` 2.1.286) : `fable`, `opus`, `sonnet`. `cloud_models.declared_listing` en fait
  des lignes de catalogue (`claude_code:opus`…), `claude_code.demander(model=…)` refuse un
  identifiant non déclaré et passe `--model` (rien pour `default`), et lit dans `modelUsage` le
  modèle qui a RÉELLEMENT servi. Le tour le dit : `claude-abo (opus → claude-opus-5-5)`.
  La sonde nocturne redéclare une source sans liste quand sa déclaration a changé — un alias
  ajouté au registre entre donc au catalogue sans geste. Mesuré sur le compte réel : 3 lignes
  ajoutées, appel `sonnet` → `claude-sonnet-5-5`. ⚠ « Auto » ne tire PAS l'abonnement tant que
  le plafond du profil est « souverain » (Albert l'emporte) : c'est le second axe, voulu.
  ⚠ Un alias suit le « plus récent » du fournisseur : la ligne ne porte donc aucune capacité
  mesurée propre, et `haiku` n'est pas déclaré faute d'être documenté par le CLI.
- **Clé d'instance (`.env`) : PAS de repli pour les utilisateurs** (Fabien, 15/09) — quotas
  répartis. Elle ne sert qu'aux usages SANS utilisateur (rôles wama-dev-ai en ligne de commande,
  tâches planifiées) ; lancé par le serveur MCP dev, un rôle utilise la clé du développeur qui le
  lance.
- 🔄 *(2026-10-26 : B1 livré le 20/09, `1a8c4451` — attente sans plafond, accord explicite depuis la
  card — et C le 20-21/09 ; ⏳ B3, l'option cloud, et le message d'attente relié au gouverneur)*
  **Curseur « informe de la saturation » = INTENTION ACTÉE, pas encore construite** (corrigé le
  15/09 : je l'avais d'abord écrit « croyance corrigée », à tort). Le cahier des charges de Fabien
  du 14/09 soir (`PROJECT_STATUS` §PALIER « GOUVERNEUR : la CLÉ publiée rejoint le catalogue ») :
  une tâche qui exige toute la VRAM attend en `AWAITING_RESOURCES` qu'aucune tâche ne tourne ni que
  le service TTS ne serve, puis on décharge tout, on exécute, on relance le TTS ; le gouverneur
  décide ; **l'utilisateur est informé par le curseur** (le baisser pour lancer tout de suite) ; à
  mener avec l'achèvement du curseur et de la sélection bidirectionnelle. ÉTAT MESURÉ du code au
  15/09 : la prévision ne rend que le modèle prévu (`model_manager/views.py:1229-1252`),
  `_best_by_vram` rend le plus léger en silence (`model_selector.py:242-243`), aucune app ne passe
  `vram_needed` (portages en retard). Décisions en attente de Fabien (§PALIER « SQUELETTE ») :
  B. conception de l'attente « toute la VRAM », C. généralisation du curseur. **L'option cloud du
  curseur rejoint CE chantier**, elle ne s'écrit pas à part. ~~Les modèles cloud branchés au 15/09
  (Albert) ne servent que le TEXTE~~ — FAUX, mesuré le même jour (`GET /v1/models`, 11 modèles) :
  Albert sert aussi la vision (`image-text-to-text` : gemma-4-31b, mistral-small-3.2, ministral-3,
  lightonocr), la transcription (`whisper-large-v3`), les embeddings (bge-m3, qwen3-vl-embedding)
  et le reranking. OpenRouter reste l'option pour la GÉNÉRATION multimodale (image, voix, vidéo).
  **Comportement, dans les mots de Fabien (15/09 — ma formulation « libérer avant de différer »
  était FAUSSE)** : quand la tâche ne tient pas dans la VRAM, soit l'utilisateur BAISSE LA QUALITÉ
  pour tenir dans la VRAM disponible, soit il ATTEND que les process en cours se terminent pour
  que sa tâche se lance — et, si nécessaire, le service TTS est déchargé LE TEMPS DE LA TÂCHE, sinon
  elle ne passerait jamais (et désormais : soit il passe en CLOUD). ⚠ Comportement DÉGRADÉ du PC de
  dev (VRAM très limitée) : **en prod, le service TTS et l'assistant restent TOUJOURS actifs.**
  **C — TRANCHÉE (Fabien, 15/09)** : le curseur se GÉNÉRALISE (déjà décidé) ; le curseur de précision
  de l'anonymizer garde son fonctionnement mais REMONTE AU COMMUN avec sa spécificité VISION,
  réutilisable par d'autres apps (future app Detector…).
  ✅ **C LIVRÉ pour le commun le 20/09** (détail `PROJECT_STATUS §PALIER 2026-09-20 « CURSEUR C »`) :
  type `intent` borné par `coerce_params` ; `auto_model.quality_intent_of` (champ de l'item → réglage
  d'app durable → 50) lu d'office par `resolve_model_choice(item=)` ; `model_coverage.size_for_intent`
  / `segmentation_for_intent` (les seuils de l'anonymizer, inchangés au cran près — garde
  `tests_intent_vision`) et `couvrir_classes(quality_intent=)` ; grisage des classes sur « auto »
  (union des modèles de détection installés) ; reader rallié (curseur = réglage d'app) ; critère de
  grille `quality_intent` (97 critères, 846/913). ✅ **21/09 : converter (`013c8d59`), imager,
  composer puis enhancer ralliés** (enhancer = portage en deux commits, `bb301886` + suivant :
  ROUTES, squelette, modales au cycle commun, « auto » + curseur + facteur — détail
  `PROJECT_STATUS §PALIER « CURSEUR C » ⑧`) — mesuré par le critère : **8 apps VRAI**, describer n/a,
  **transcriber FAUX** (*VRAI depuis le 2026-09-30, `195ca43c` : le curseur arbitre dans le palier
  whisper-first — la question ci-contre est tranchée ainsi*) — question ouverte : `priority` whisper-first reste l'ordre, le curseur
  arbitre dedans. ⚠ Le tirage « auto » de l'enhancer image/vidéo attend de la DÉCOUVERTE (session
  sœur) la projection de `vram_usage` et d'un `quality_index` a priori : sans eux le score des 7
  upscalers est plat. L'option cloud du curseur = B3.
  **B — réponses (Fabien, 15/09)** : ① ce n'est pas qu'une question de voix — quand la tâche libère
  TOUS les modèles de la VRAM, l'assistant MET L'UTILISATEUR EN ATTENTE avec un message d'attente.
  ÉTAT MESURÉ : un mot d'attente GÉNÉRIQUE existe, affiché après un délai sur l'accueil seulement
  (`assistant_skills.py:220-237` → `home.html`) ; Discord n'a que l'indicateur « écrit… »
  (`discord_bot.py:132`). Rien ne relie ce message au déchargement décidé par le gouverneur ⏳.
  ② toutes les apps passent au squelette de tâche commun, de toute façon : l'attente s'active avec
  ce portage. ③ une tâche NON DÉMARRÉE ne consomme aucun délai : le délai ne court qu'une fois le job
  démarré, et ne sert qu'à vérifier qu'il n'a pas échoué (pour ne pas rester bloqué). ⚠ Écart avec
  le code : `DIFFEREMENTS_MAX = 40` × `DIFFEREMENT_DELAI_S = 45` (`task_skeleton.py:118-123`) passe
  en FAILURE, au bout de ~30 min, une tâche qui n'a JAMAIS démarré ⏳ à corriger dans ce chantier.
  ✅ *Corrigé* (`1a8c4451` 20/09, `ec4a900d` 03/10) : l'attente est SANS plafond
  (`task_skeleton.WAIT_RETRIES_UNLIMITED`).
  Reste ouvert : en prod (service TTS jamais déchargé), que devient une tâche qui ne tiendra jamais ?
  **4a — consigne (Fabien, 15/09)** : TOUT ce qui touche aux clés (fournisseurs LLM ET connecteurs
  de la médiathèque) va dans le VOLET DROIT de la page profil, par le mécanisme commun du volet
  (`common/utils/volet.py`, blocs `right_panel_*` de `base.html`) — on ne réinvente rien.
- **Curseur rapide/qualité → cloud MÊME SANS saturation** (Fabien, 15/09 : « sinon je ne peux pas
  l'utiliser pour éviter les crashs PC ») : le choix cloud est proposé dès que le profil n'est pas
  « 100 % local » et qu'une clé utilisable existe ; la saturation le MET EN AVANT. Les 3 niveaux
  gouvernent le tirage AUTOMATIQUE (jamais / sur saturation / normalement) ; le choix manuel reste
  ouvert dès le 2ᵉ niveau.
- **Claude Code = un FOURNISSEUR comme les autres** : il consomme les outils WAMA par MCP
  (`--mcp-config`). `ask_claude_code` reste l'outil de délégation d'une tâche au dépôt.
  ✅ **Câblé le 2026-10-23** (détail : étape 5 ci-dessous).
- **Le moteur de l'assistant devient CLIENT MCP pour tous les cerveaux** (outils prod ET dev).
- **Outils de dev ouverts à l'assistant** : rôles wama-dev-ai (propositions en attente de
  validation) ET bac à sable (`app_sandbox`, `app_regen_check`), dans le serveur SÉPARÉ.

**Étapes :**
1. ✅ **Installation propre du SDK** (15/09) — `mcp==1.30.0` par la route `library`
   (`manifests/libraries/mcp.json`). La route n'acceptait qu'UN spécificateur : `mcp` y aurait
   monté `starlette` 0.46.2 → 1.6.0 (via `sse-starlette`) et cassé `fastapi` 0.115 (`<0.47`, qui
   porte gradio/vibevoice/inference/imaginAIry). D'où `constraints.pip` du manifeste — champ
   projeté au registre depuis toujours et lu par PERSONNE — passé à pip par `-c`, en simulation
   comme à l'installation (`model_installer.pip_constraint_errors`,
   `tests_library_install.ContraintesPipTest`). Mesuré : 3 paquets ajoutés, 0 version déplacée.
   ⚠ `apply_manifests --kind library --apply` aurait EFFACÉ 4 licences enrichies à la main au
   registre (kokoro-onnx, pyannote-audio, torchaudio, vibevoice — le corpus les porte vides) :
   la projection a été faite pour `mcp` SEUL. Écart signalé, non traité.
   *Relevé du 2026-11-10* : torchaudio porte sa licence ; kokoro-onnx, pyannote-audio et vibevoice restent à `null`.
2. ✅ **Serveur « wama »** (15/09) — `common/services/mcp_server.py` + `manage.py run_mcp_server`
   (HTTP streamable à l'adresse `external_sources['wama_mcp']`, ou stdio avec `WAMA_MCP_TOKEN`).
   `tools/list` = `TOOL_REGISTRY` filtré par `tool_accessible` ; `tools/call` = `execute_tool`
   (validation d'entrée du SDK COUPÉE : la porte fait foi) ; identité = jeton d'API DRF ;
   arguments = `tool_api.tool_input_schema` (JSON Schema dérivé du schéma d'app et de la
   signature, pendant typé de `tool_descriptions`). ⚠ La protection DNS rebinding est DÉSACTIVÉE
   par défaut dans le SDK : activée ici. Gardes : `tests_mcp_server` (protocole réel en mémoire).
   Smoke RÉEL (vrai process, vrai client, vrai jeton) : 69 outils, appel OK, outil inconnu →
   `isError`, sans jeton → 401.
3. ✅ **Serveur « wama-dev »** (15/09), process SÉPARÉ (§16) — `common/services/dev_tools.py`,
   servi par `run_mcp_server --surface dev` (adresse `external_sources['wama_mcp_dev']`). 7 outils :
   `dev_run_role` (librarian/model/scout/integrator/codegen — arguments ADMIS déclarés par rôle,
   valeur commençant par `-` ou multiligne refusée), `dev_sandbox` (create/substitute/revert/drop/
   list, le demandeur est le créateur de la jumelle), `dev_regen_check` (JAMAIS `--force` : sa
   garde dev/main reste entière), `dev_reload_web` (HUP gunicorn), `dev_job_status`,
   `dev_list_jobs`, `dev_read_output` (lecture confinée à `wama-dev-ai/outputs/`). Chaque
   lancement est une TÂCHE détachée (`logs/dev_jobs/`), qui survit au redémarrage du serveur.
   Droits vérifiés à CHAQUE appel : `accounts.permissions.is_developer`, domicile UNIQUE extrait
   de `claude_code.subscription_allowed` — ⚠ l'extraction a corrigé une branche MORTE : le tier
   était lu dans `profile.tier`, attribut inexistant (le champ est `account_tier`), donc un compte
   développeur par son seul tier était refusé en silence ; aucun test ne couvrait le tier.
   `mcp_server` n'importe `dev_tools` que pour la surface dev — prouvé dans un process NEUF.
   Gardes : `tests_mcp_dev_tools`. Smoke RÉEL : 7 outils, `dev_sandbox list` lancé et suivi
   jusqu'à `done rc=0`, `--force` injecté refusé.
   **→ Étape 5, MOITIÉ DEV, ✅ le 22/09 (demande de Fabien : « améliorer WAMA depuis l'assistant
   sans forcément passer par Claude, uniquement admins et devs »)** : le moteur de l'assistant est
   CLIENT MCP de cette surface (`common/services/mcp_client.py`). Pour un développeur, les 7 outils
   `dev_*` sont annoncés dans son prompt (même forme que `build_tools_list`, précédés des règles :
   proposition jamais appliquée, jumelles seulement, tâches de fond) et un appel `dev_*` est RELAYÉ
   par le protocole au serveur dev, avec le jeton d'API du compte — `execute_tool` ne les voit
   jamais, `dev_tools` n'est toujours pas importé (process neuf gardé par `tests_mcp_client`).
   Non-développeur : rien d'annoncé, aucune connexion ; serveur dev absent : rien d'annoncé,
   l'assistant répond. ⚠ Le serveur dev se LANCE à part (`run_mcp_server --surface dev`, port
   8771) — `start_wama_prod.sh` ne le démarre pas : sans lui l'assistant n'a que ses outils prod.
   ✅ *Supervisé au démarrage depuis le 2026-09-26* (`bbab3b78`, `supervise_mcp`), arrêté avec WAMA
   depuis le 2026-10-23.
   Le skill `assistant-dev` dit désormais au modèle comment s'en servir. ⏳ Reste de l'étape 5 :
   ~~la moitié PROD (le moteur client de la surface `wama` au lieu de `execute_tool` en direct)~~
   *sans objet pour Ollama, Albert et l'API Anthropic — même porte `execute_tool` que le serveur MCP
   (`assistant_engine.py:2580`, `mcp_server.py:155` ; mesure du 30/09, étape 5 ci-dessous) ;
   l'abonnement Claude Code est client de la surface `wama` depuis le 2026-10-23
   (`claude_code.py:273`, `--mcp-config`) — corrigé le 2026-10-31* ; reste
   le rôle « améliorer » avec sa page de bac à sable (décisions à prendre, `WAMA_LLM §1ter`).
   ✅ *Outils d'INSPECTION pour les administrateurs* (écrits le 2026-10-22 par l'assistant, rôle
   `task`, revérifiés et commités le 2026-10-28) : `common/services/dev_inspect.py` ajoute à la
   surface `dev_db_query`/`dev_db_schema` (tables `wama*` par l'ORM, ni SQL libre ni jointure,
   comptes et clés refusés, colonnes `password|token|secret|key|hash` jamais rendues ni filtrables),
   `dev_read_log` (`logs/`, jetons masqués), `dev_read_code`/`dev_list_code` (dépôt hors `.env`,
   venvs, modèles, médias, logs). Garde `is_admin_tier` DOUBLE : `dev_tools.ADMIN_ONLY` à
   l'annonce et à l'appel, `@admin_only` dans le corps. Gardes : `tests_dev_inspect`,
   `tests_mcp_dev_tools`.
4a. ✅ **Clés d'API personnelles + niveau cloud** (15/09) — `secret_crypto.EncryptedTextField`
   (chiffré au repos, clé dérivée de `SECRET_KEY`) ; `accounts.UserApiKey` (fournisseurs LLM =
   sources `external_sources` de type `llm`) et `accounts/api_keys.key_for` (un utilisateur n'a
   QUE sa clé ; la clé d'instance sert aux usages sans utilisateur) ; clés des connecteurs de la
   médiathèque CHIFFRÉES (elles étaient en clair — migration `media_library 0016` en SQL brut) ;
   `rotate_secrets` rechiffre toutes les clés stockées dans la même transaction que l'écriture du
   `.env` (`reencrypt_stored_secrets`, SQL brut) ; `UserProfile.cloud_policy` à 3 niveaux, défaut
   « 100 % local » — STOCKÉ, pas encore lu par la sélection (4b) — *lu depuis 4b
   (`allowed_cloud_keys`)*. Profil : jeton d'API, clés LLM et
   connecteurs dans la section Paramètres du volet droit (`volet(medias=False, actions=False)`),
   un seul rendu JS pour les deux listes. Gardes : `accounts/tests/tests_api_keys` (chiffrement en base,
   pas de repli, 503 sur clé serveur non sûre, rechiffrement à la rotation, rendu dans le volet).
   ✅ **Jeton HuggingFace, même règle (27/09, décisions de Fabien)** : un jeton ne sert qu'à
   TÉLÉCHARGER — un modèle installé se charge par chemin local (SAM3 : `load_from_HF=False`) —, donc
   le téléchargement qu'une personne lance se fait avec SON jeton (`api_keys.download_token` :
   le sien, ou `False` = « aucun » s'il n'en a pas, pour que la lib ne retombe pas sur `HF_TOKEN`) ;
   sans utilisateur (sync, tâche planifiée, commande), celui de l'instance. Source `huggingface`
   `user_key=True` → saisi au profil ; `request_install(…, user=)` → tâches `install_*`
   (`user_id`, la clé relue dans la tâche, jamais passée au courtier) → `pull_hf_model(token=)` ;
   un dépôt « gated » refusé renvoie au profil (`GATED_REFUSAL`). Retirés : la page de jeton de
   l'anonymizer (qui l'écrivait dans le dossier personnel) et son « Config HF requise » ; la
   pastille SAM3 dit « prêt » si les poids sont installés, sinon renvoie au profil. Au passage :
   la découverte de modèles distants ne tourne plus que pour les sources `llm` (HF répondait une
   page HTML → 500 à l'enregistrement de la clé). Gardes : `DownloadTokenTest`,
   `HuggingFaceKeyTest` (contre-épreuve faite).
   ⏳ **Idée de Fabien, non tranchée — des QUOTAS sur les jetons système** : au lieu du refus
   actuel, laisser un utilisateur sans jeton télécharger avec celui de l'instance dans une limite
   (« x essais / heure »), en lui disant qu'il lève la limite en posant le sien.
   🎯 **Devenue INTENTION le 2026-11-07, élargie à toute clé d'instance** (Fabien : *« Si c'est une
   clé d'instance, c'est une clé système, donc utilisable aussi par les utilisateurs. C'est prévu
   comme ça. Ce qu'il manque encore, c'est la mise en place de quotas utilisateurs automatiques
   pour toutes clé API d'instance (système) pour permettre aux utilisateurs de faire quelques
   requêtes pour tester sans forcément avoir à ajouter sa propre clé. Si le quota est atteint,
   l'utilisateur reçoit un message l'informant que pour continuer, il doit ajouter sa propre clé
   API avec redirection vers le champ à remplir dans son profil. »*).
   **Ce que fait le code aujourd'hui** (lu le 2026-11-07) : un compte n'utilise que SA clé
   (`accounts/api_keys.key_for`, l.79-87 — règle du 15/09 ci-dessus), sauf une clé d'instance
   PARTAGÉE d'une source `shareable` (`shared_instance_row`, l.90-99 — exception du 07/10, ILaaS
   seule, `external_sources.py:543`) ; sans clé, `cloud_models.cloud_access` refuse (« Aucune clé
   d'API … ajoutez-la » — à la page « Mes connexions » depuis le 2026-12-24 —, sans lien) ; aucun compte
   par utilisateur sur une clé d'instance (`source_quota`, portée = la clé).
   **Les briques que la construction prolongerait** (aucune neuve) : une portée par utilisateur
   SUR la clé d'instance dans `source_quota` (à côté de `instance`) ; un quota d'essai DÉCLARÉ
   (registre des sources, comme `ExternalSource.quotas`, ou valeur commune) ; le refus par
   `cloud_access`, point d'entrée de tout appel distant d'un compte, avec un lien vers le champ du
   profil (`#key-<source>`, posé par `WamaKeyField`) ; l'admission au tirage par
   `allowed_cloud_keys`.
   ⏳ **Chantier à part, Fabien y réfléchit (2026-12-04)** — à décider avant d'écrire une ligne : ① la règle du 15/09 (« pas de repli ») est-
   elle remplacée par l'essai ? ② la case « partager » du 07/10 reste-t-elle (clé ouverte SANS
   limite à tout le labo, ILaaS) ou disparaît-elle ? ③ les exceptions — l'abonnement Claude Code
   (jeton personnel : `claude_code.py:60-64` refuse qu'un compte prenne celui de la machine), le
   jeton Hugging Face (il porte les acceptations de licences de son titulaire, décision du 27/09),
   Albert et OpenRouter (déclarés non partageables : quotas et crédits par compte) ; ④ la taille
   et la fenêtre du quota (commune, ou par source) ; ⑤ le message « essai épuisé » et son lien.
4b. 🔄 **Verrou du catalogue levé — premier palier** (15/09) : `ModelSource.ALBERT`, champs
   `AIModel.execution` (local/cloud) et `cost_tier` ; hébergement et coût déclarés sur la source
   (`external_sources`, Albert = `sovereign`/`free`). DÉCOUVERTE par la clé de l'utilisateur
   (`model_manager/services/cloud_models.py`, appelée à l'enregistrement de la clé) : une ligne
   `albert:<id>` par modèle rangeable, moteur = la source (inventaire
   `external_sources.llm_engine_inventory`), liste gardée avec la clé (`UserApiKey.open_models`) ;
   les types sans catégorie (reranking) n'entrent pas. `select_model`/`get_registry_models` :
   paramètre `cloud_keys` — SANS lui, aucun distant n'entre (tirage et listes identiques) ;
   `allowed_cloud_keys(user, automatic)` le calcule d'après les 3 niveaux. La synchro du disque ne
   supprime ni ne désactive jamais un distant ; la désinstallation le refuse. Assistant : Albert
   avec la clé de l'UTILISATEUR (refus lisible sans elle), clé d'instance seulement sans
   utilisateur. Gardes : `model_manager/tests_cloud_models` (dont la contre-épreuve de
   non-régression). ✅ *Relevé du 2026-10-26* : l'assistant (15/09) et les apps (`options_cloud`,
   30/09) passent `cloud_keys` ; redécouverte nocturne `model_manager.refresh_cloud_keys`
   (`16843d06`) ; coût distant : question tranchée le 26/09 (`model_selector.py:484`) ; OpenRouter
   déclaré ; ⏳ reste le signal de saturation. Texte du 15/09 : ⏳ Reste : les apps et l'assistant ne PASSENT pas encore `cloud_keys` (le
   sélecteur de l'assistant liste toujours ses fournisseurs à la main) ; redécouverte périodique ;
   coût distant dans `_best_by_vram` (VRAM 0 = pire coût aujourd'hui) ; le signal de saturation du
   niveau « cloud si WAMA est saturé » ; OpenRouter (types absents du `/models` OpenAI standard).
   **Étendu à Claude le même jour (demande de Fabien)** : sources `anthropic` (API facturée,
   fournisseur « claude » de l'assistant) et `claude_code` (abonnement, réservée aux développeurs,
   « clé » = jeton `claude setup-token`), protocole de liste de modèles DÉCLARÉ sur la source
   (`protocol`, `default_remote_type` — la liste d'Anthropic ne porte pas de tâche). L'abonnement
   suit la règle des clés : `claude_code.demander(user=…)` exige le jeton PERSONNEL et refuse avant
   de lancer le CLI, qui sinon retomberait sur les identifiants de la machine — l'abonnement d'une
   autre personne. Identifiants machine et jeton du `.env` : appels SANS utilisateur seulement.
   MESURÉ avec les clés de Fabien : API Anthropic → 11 modèles découverts ; le jeton d'abonnement
   est REFUSÉ par `GET /v1/models` (401) mais fait tourner le CLI (appel réel « OK », 0,50 $
   d'équivalent API à froid) — l'abonnement n'a donc pas de liste (`UNLISTABLE_PROTOCOLS`).
   ⚠ *Relevé du 2026-10-26* : cet « OK » venait des identifiants de la MACHINE — le jeton
   n'atteignait pas le CLI (`WSLENV`, corrigé le 23/10) et il était TRONQUÉ ; le 401 de
   `/v1/models` ne prouve donc rien sur l'abonnement (détail : §8d 5 ①).
   **Sélecteur de l'assistant BRANCHÉ (15/09)** : les fournisseurs distants ne sont plus écrits
   dans `home.html` ; `assistant_engine.chat_provider_choices(user)` les lit du profil (niveau
   cloud, clés, prédicat développeur pour l'abonnement) et du catalogue (modèles ouverts à la clé,
   capables de conversation, plus « par défaut »). *(`chat_provider_choices` retirée le 16/09 au
   profit du sélecteur commun `wama/assistant/params.py` + `assistant_engine.resolve_turn_model`,
   cf. ci-dessous « FAIT le 16/09 » ; plus aucune définition dans `wama/` au 2026-10-31.)* Garde serveur (web, API v1, Discord) :
   `cloud_models.cloud_refusal` — « 100 % local » refuse tout distant, `ask_claude_code` et `!code`
   compris — et un modèle nommé doit être ouvert par la clé. Reste la seule table à la main :
   `PROVIDER_SOURCES` (noms historiques de la surface → source). ~~⏳ Discord part toujours sur le
   fournisseur local (`gateway/core.py:208`)~~ ✅ 16/09 (`32282005`) : Discord suit le réglage durable
   puis « auto » (`resolve_turn_model`) ; les apps ne passent pas encore `cloud_keys`.
   🔄 **Premier moteur d'APP distant (2026-09-30, demande de Fabien) — la transcription par
   Albert** (`albert:whisper-large-v3`, découvert au catalogue depuis le 15/09 sans qu'aucune app
   ne l'exécute) : `common/backends/albert_asr_backend.py` (`ENGINE='albert'`, protocole OpenAI
   `POST /audio/transcriptions`, `verbose_json`), résolu par le lien COMMUN modèle ↔ moteur ;
   garde d'appel extraite de l'assistant en brique (`cloud_models.cloud_access`, l'assistant
   l'adopte) ; `resolve_entry` gagne un filtre réservé aux moteurs DISTANTS (un fournisseur sert
   toutes ses tâches sous un même moteur — généralisé, il déplaçait 8 routages mesurés, dont
   `imager:qwen-image-edit`). Le transcriber résout une clé distante AVANT toute traduction par
   nom (`albert:whisper-large-v3` contient « whisper ») et refuse au lieu de se replier en local.
   But premier : **ÉVALUER** un modèle distant par la chaîne existante
   (`asr_eval_corpus --engines whisper albert:whisper-large-v3`). Gardes :
   `transcriber/tests_remote_transcription` (12, contre-épreuve 3 mutations / 3 rouges).
   Restes, même soir : ✅ **diarisation** — la liste pyannote du worker, écrite par NOM
   (`whisper`, `qwen_asr`), devient la CAPACITÉ déclarée (`supports_diarization`) : le distant
   est diarisé, et NeMo (Canary, Parakeet), qui ne l'était JAMAIS malgré sa déclaration, aussi
   (`ceb247e7`) ; ✅ **« auto » et les distants, AU COMMUN** (décision de Fabien) : toute app qui
   déclare `options_cloud` voit son tirage recevoir les distants que le profil ouvre à
   l'automatique, et la prévision dit ce tirage-là (`ROUTE §F4b`, brique d'auto-sélection) —
   effectif pour le transcriber dès que son select déclarera `options_cloud` ; ✅ au passage, les
   modèles installés « poids seulement » (FrWhisper, LinTO) ne sont plus confiés à Qwen3-ASR et
   sont GRISÉS (`ROUTE §F4b` ④). ✅ **Le SÉLECTEUR du transcriber au catalogue** : TRANCHÉ par
   Fabien (grain modèle, clés entières, domaine `transcription`, `options_cloud`), livré le 30/09
   après le commit du chantier diarisation qui occupait les mêmes fichiers (`ROUTE §F4b` étape
   ⑦) — Albert est au menu pour qui a une clé, et « auto » le tire pour un profil « cloud autorisé ».
   ✅ **Filtre de parole par CAPACITÉ** (2026-10-01) : `supports_vad_filter` au contrat commun
   (Whisper, Albert) — le worker ne le passait qu'au moteur nommé `whisper`. Mesuré : il aide Albert
   sur l'audio multilingue (44,5 → 39,8 %) mais ne comble pas l'écart en réunion, qui est dans son
   décodage (`WAMA_QUALITE §9bis`). Reprise sur la limite de débit (429). ✅ Le compte
   d'évaluation (`wama_evaluation`) a été ouvert au cloud par Fabien le 2026-10-02 (clé Albert).
   ✅ **Le texte qu'un moteur OMET se voit sur la card** (2026-10-22, garde (b), décision de
   Fabien) : la part de la parole que couvre une transcription, pour TOUT moteur, dans la bande
   des process et la face « Évaluation », avec « Relancer avec » le modèle local quand la sortie
   venait d'un distant (`WAMA_QUALITE` M4 et bloc « pourquoi Albert ne rend pas tout le texte »).
   ✅ **Albert `whisper-large-v3` GRISÉ** (2026-10-28, décision de Fabien) : listé avec sa raison,
   hors du tirage automatique. ✅ **Version SYSTÈME le soir même, pour TOUT modèle et toute app** :
   une mesure sans référence qui prend un modèle en défaut (même entrée, mêmes réglages qu'un
   autre modèle qui la couvre) le PROPOSE ; un administrateur valide ; le défaut vit sur la ligne
   du catalogue (manifeste `model`, `quality.defect`) — `ROUTE §F4b`, `WAMA_QUALITE` bloc
   « pourquoi Albert ne rend pas tout le texte ». ⚠ Aucune mesure n'est encore comparable d'un
   modèle à l'autre (mesuré sur 462 transcriptions : six propositions fausses, défaites) — elle
   attend la catégorisation de l'entrée. ⏳ (c) signaler le défaut à la DINUM (message prêt,
   gardé par Fabien).
   ⏳ **CHANTIER À PART — la catégorie de l'entrée fait la population** (Fabien, 2026-10-28) : un
   même modèle ne rend pas la même qualité sur un livre audio, une réunion, une conférence, un
   entretien. Registre déclaré (lié aux profils, §22.5) + condition acoustique mesurée ; corpus
   d'évaluation, tirage et défauts par catégorie ; commun à toutes les tâches. Domicile :
   `WAMA_QUALITE §4.4`.
   🔄 **DIRE quand une donnée part dans le cloud** (idée de Fabien, 2026-10-02 — ✅ (a) la prévision
   dit l'origine, 13/10, `786ce901` ; ⏳ (b) la console de la card et la raison d'une bascule) : le cloud reste un choix de l'utilisateur, WAMA le rend VISIBLE. (a) La prévision
   « Automatique → … » sous le select signale un modèle distant (« ☁ Albert (DINUM) — l'audio
   sera envoyé ») ; (b) au lancement, la console de la card dit « exécuté chez Albert », et la
   RAISON quand le tirage a basculé (« GPU saturé → Albert »). Le cas « cloud si saturé »
   attend le signal de saturation, qui n'existe pas encore.
4. 🔄 **Lever le verrou du catalogue** (✅ découverte, inventaire, `select_model(cloud_keys)`, profil,
   clés chiffrées — 4a/4b, 15/09 ; tables à la main retirées, R113 ; ⏳ curseur → cloud, B3)
   (§8d ①②, ordre fixé par Fabien le 15/09) — modèles cloud
   au catalogue par découverte, moteurs cloud à l'inventaire, `select_model` (VRAM/`is_downloaded`
   pour les locaux seulement, cloud seulement autorisé), réglage de profil, clés chiffrées par
   utilisateur (volet droit), curseur rapide/qualité → cloud. Reprend les tables Albert écrites à
   la main le 15/09 (`llm_utils.CLOUD_DEFAULT_MODELS`/`OPENAI_COMPATIBLE_PROVIDERS`, option de
   `home.html`).
4c. 🔄 **L'assistant devient une APP TRANSVERSALE du catalogue** (✅ sélecteur commun et réglage
   durable 16/09, `32282005` ; 🔄 entrée au catalogue d'apps — *2026-10-13 : déclaré outil
   transversal SANS PAGE, monde `transverse`, gardé par la politique d'accès
   (`common/apps.py:161` `register_pageless_tool`, `app_registry.py:1051` ; `assistant_engine.py:2094`
   `accessible(user, 'app', 'assistant')`) ; ⏳ une carte `APP_CATALOG`, si elle reste voulue —
   relevé le 2026-10-31*) (décision de Fabien, 15/09) —
   déclenché par un constat : Discord partait toujours en local faute de choix de fournisseur, et
   un correctif par surface a été refusé (« il ne faut pas faire de cas par cas : centraliser,
   universaliser, uniformiser »). L'assistant n'est déclaré nulle part comme app, d'où ses
   mécanismes à part *(constat du 15/09 ; depuis le 2026-10-13 il est déclaré outil sans page,
   cf. ci-dessus)*. Cible : entrée au catalogue d'apps (TRANSVERSALE — « on veut pouvoir
   l'utiliser n'importe où et n'importe quand dans WAMA »), sélecteur de modèle COMMUN (auto en
   tête + curseur + choix manuel, qui coexistent — rien à remplacer ; les rôles de dev restent
   atteignables depuis l'accueil), modèle choisi = user setting persistant (brique `user_settings`
   rendue durable, §23.3bis) lu par TOUTES les surfaces, réglages dans le composant assistant là
   où il s'affiche. Préalable demandé : cartographie exhaustive assistant + wama-dev-ai, pour ne
   rien perdre des mécanismes en place — ✅ FAITE (`WAMA_LLM.md §Cartographie de l'assistant`), et
   brique `user_settings` rendue durable (commit `7a18d5dd`).
   **Réponses de Fabien sur la cartographie (15/09)** :
   ① déclaration : UNIFORMISER la déclaration des apps au catalogue et les CLASSER PAR MONDE —
   ⚠ chantier mené dans une AUTRE session : ne pas recouvrir ; les frictions mesurées (§D de la
   cartographie : régime transversal hors `APP_CATALOG`, catalogue JS vidé par une entrée
   incomplète, aide écrite pour une file, garde par app aveugle aux surfaces de l'assistant) lui
   sont transmises. ② RÔLES : le geste utilisateur reste « auto » ou un modèle ; le rôle est
   aujourd'hui affiché entre parenthèses derrière le modèle. Piste de Fabien : les rôles PORTÉS PAR
   LES MODÈLES (un modèle peut en porter plusieurs), avec un lien entre le registre des skills /
   prompts et les modèles ; les skills se chargent automatiquement par analyse de la requête (comme
   Claude — `charger_competence` en est déjà l'embryon). Les WORKFLOWS (rôles wama-dev-ai : librarian,
   scout, integrator, codegen, audit) restent en DEV ; à terme un kind de manifeste `workflow`
   (séquence d'actions LLM) ou leur entrée dans le kind `pipeline` s'il est compatible — ⚠ chantier
   mené dans une AUTRE session : ne pas recouvrir. ③ historique : un seul, en base, pour toutes les
   surfaces — Fabien pensait l'assistant web déjà branché ; MESURÉ : non, le web garde l'historique
   dans le `localStorage` du navigateur (`home.html:98-121`) et le renvoie à chaque tour
   (`views.ai_chat` → `run_assistant_turn`, sans store) ; seul Discord passe par `conversation_turn`.
   ④ TESTS des GESTES de l'assistant (aucun test de `ai_chat`, `AssistantChatView`, `kokoro_tts`) : à
   écrire dans le même temps.
   **Fait le 15/09 (après accord de Fabien, « schéma-driven, sans chemin parallèle »)** : historique en
   base pour le web (fil `web`, relu à l'accueil, « Effacer » = `conversation_store.clear`) et l'API
   (surface `api` ; `history` fourni = chemin sans état conservé) ; garde des fournisseurs non
   déclarés ; tests dans un cache séparé ; `tests_assistant_surfaces`. ⏳ Reste, dans cet ordre : le
   modèle choisi en réglage durable lu par toutes les surfaces + sélecteur COMMUN (schéma, source
   `catalog`, « auto » + curseur + manuel) — ✅ FAIT le 16/09 : `wama/assistant/params.py` (domaine
   `llm`), réglage durable
   `user_settings` app `assistant`, `resolve_turn_model` (surface > réglage > tirage « auto »), le
   FOURNISSEUR se dérive du modèle (`SOURCE_PROVIDERS`), `_ROLE_TIER` retiré (un ancien rôle vaut
   « auto »), accueil rendu par `WamaParams`, endpoint commun étendu (`cloud=1` comme `auto=1`,
   `model_type` multiple), abonnement Claude Code = ligne DÉCLARÉE du catalogue. ⚠ Garde corrigée au
   passage : `allowed_cloud_keys` ne retenait pas les sources OUVERTES à l'utilisateur — un compte
   ordinaire voyait le modèle d'abonnement.
   ⭐ **CORRECTION DE FOND au passage (Fabien, 16/09 : « pas un pansement — le problème est
   l'imprécision des catégories et des tâches »)**. Le smoke a montré le tirage « auto » retenant
   `ollama:glm-ocr:latest` (OCR) pour une conversation. Cause MESURÉE : la découverte Ollama
   écrivait `task='text-generation'` pour TOUT ce qui n'est pas un embedding et en déduisait
   `model_type='llm'` — un OCR déclarait donc la même chose qu'un modèle de chat, alors que WAMA le
   décrit précisément ailleurs (`reader:glm-ocr`, tâche `ocr`). Corrigé À LA SOURCE : table déclarée
   par famille `FAMILLES_OLLAMA` (tâche + spécialité), et **la CATÉGORIE se DÉRIVE de la TÂCHE**
   (`model_type_for_task`) dans les DEUX chemins de découverte, au lieu d'être posée à la main.
   Typage des modèles distants aligné sur la convention locale : un modèle de chat qui voit est
   `llm` + `vision` (comme `ollama:gemma4:12b`), plus `vlm`/`captioning`. Impact mesuré : 1 ligne
   sur 139 change (`ollama:glm-ocr:latest` → `ocr`) ; consommateurs de `model_type='llm'` : 4,
   tous voulus. ⚠ Défaut trouvé par le smoke et corrigé : `model_type_for_task` rend une CHAÎNE là
   où `ModelInfo` attend un membre `ModelType` — 2 modèles échouaient au sync en silence
   (`_type_ollama`, gardes `tests_taxonomie_ollama`). ✅ **Rôles PORTÉS PAR LES MODÈLES (17/09)** : le libellé d'une option porte les
   capacités DÉCLARÉES du modèle — « qwen3.8 (Vision, Outils, Raisonnement) » — et sa spécialité si
   elle est déclarée. Drapeau de schéma `options_abilities` (`param_schema.py:130`), comme `options_auto` et
   `options_cloud` ; dérivation dans `model_selector.abilities_of` (`model_selector.py:346` ;
   ex-`aptitudes_of`, renommé le 19/09 — corrigé ici le 2026-10-31), donc un modèle qui gagne une
   capacité l'affiche au sync suivant. Les bancs restent HORS du libellé : ils pèsent déjà dans le
   tirage « auto », les afficher ferait un second vocabulaire. ⏳ Restent : gestes nocturnes de l'assistant
   déclarés au harnais `ui_smoke` (envoyer = charge Ollama → `vram_gb` déclaré, écarté du passage
   sans GPU).
   **Question de Fabien (15/09) : le choix automatique du modèle change-t-il la chaîne LLM ?**
   MESURÉ — non, sauf UN point. Enrichissement : sans objet pour l'assistant (il ne s'applique qu'au
   kind `generative`, `prompt_pipeline.py:175`, et la cible de l'assistant est `intent`,
   `app_metadata.py:93`). Hook B RAG de la chaîne : opt-in `rag=True` que `process_prompt_for` ne
   passe jamais (`app_metadata.py:189-195`) — aucune app ne l'active. Skills et rappel du labo :
   indépendants du modèle (domaine → skill ; `laboratory_context` sur la question). **Le seul
   couplage** : le ROUTAGE DE LANGUE lit les langues déclarées par le modèle RÉSOLU
   (`process_prompt_for(..., model_id=llm_model)`, `assistant_engine.py:949`) et ne tourne que
   sur le chemin LOCAL — changer le modèle peut donc changer la décision de traduire. À conserver
   quand la sélection passera au commun.
   **Chargement automatique des skills : CÂBLÉ, mais son déclenchement n'est pas mesuré.**
   L'annonce des compétences est injectée au prompt système (`assistant_engine.py:2350`, garde
   `tests_assistant_skills.py:174`) ; l'outil `charger_competence` existe (`tool_api.py:2838`,
   registre `:4122`) et
   rend consigne de rôle + contexte du labo calculé sur la QUESTION (`tool_api.py:2838`,
   `tests_intake.py:165`). MAIS c'est le MODÈLE qui décide d'appeler l'outil, et aucun test ne
   montre qu'un modèle le fait réellement ; le domaine par défaut est `general`, déclaré `rag=False`
   (`assistant_skills.py:66`), donc sans appel de l'outil il n'y a AUCUN rappel du labo sur le
   web ni sur Discord. ✅ *(2026-11-10 : fait, `tests_assistant_surfaces.py`, `168ff685d` ; ⏳ reste à mesurer qu'un modèle réel appelle l'outil)* À ajouter avec les tests des gestes : un tour de bout en bout où un faux
   LLM émet l'appel d'outil, pour prouver que la boucle charge bien le skill.
5. 🔄 **Moteur de l'assistant client MCP** — même chemin pour Ollama, Albert et Claude Code
   (`--mcp-config`) *(✅ Ollama/Albert/API Anthropic par la porte commune `execute_tool` ; ✅
   abonnement Claude Code par `--mcp-config`, 2026-10-23, `claude_code.py:215` `wama_mcp_config`,
   `:273` ; ✅ serveurs MCP externes, 2026-12-24, ci-dessous ; ⏳ mesures ILaaS/Anthropic, décision d'hébergement de
   l'abonnement — statut corrigé le 2026-10-31)* ; sélecteurs UI, API et Discord lus du catalogue
   (~~Discord est aujourd'hui figé sur `wama-dev-ai`, `gateway/core.py:208`~~ *✅ 16/09 : Discord
   suit le réglage durable puis « auto » — `gateway/core.py:245` appelle `conversation_turn` sans
   fournisseur, résolu par `resolve_turn_model`, `assistant_engine.py:323`*). Ouvre aussi l'autre sens : WAMA CLIENT de serveurs
   MCP externes (mail, messagerie, dépôts…), chacun étant une question de confiance à trancher.
   - ✅ **WAMA client de serveurs EXTERNES (2026-12-24, demande de Fabien : piloter Blender)** —
     `common/services/mcp_external.py`. En brancher un = UNE entrée au registre des sources externes
     (famille `mcp`) et sa commande (ou son adresse) dans le `.env` ; sans elle, rien n'est lancé ni
     annoncé. Règles : administrateurs seulement (le programme agit sur la machine) ; un outil ne part
     seul que s'il se dit en lecture (`readOnlyHint`) ET que la déclaration ne le contredit pas
     (`mcp_ask_first` : `render_viewport_to_path` de Blender s'annonce en lecture et écrit un
     fichier) ; tout autre attend l'accord par la porte commune (`pending_actions`, relais
     « external »), l'appel montré EN ENTIER, refusé s'il est trop long pour être relu ; aucune
     variable de WAMA ne part chez le tiers ; un sous-agent n'y a pas accès.
     **Blender** : le serveur OFFICIEL (projects.blender.org/lab/blender_mcp, GPL-3.0-or-later) ; ⚠ le
     paquet `blender-mcp` de PyPI est un autre projet. Liaison par COMMANDE : WAMA (WSL) lance
     l'exécutable Windows, qui joint Blender sur `localhost:9876` — aucun port ouvert, or ce pont
     n'a aucune authentification. Mesuré avec le vrai serveur : 26 outils lus en 4 s environ (liste
     gardée une heure), 5 600 caractères de prompt ; Blender fermé, l'erreur le dit.
     ✅ Essayé avec Blender 5.3 OUVERT (2026-12-24, client de WAMA, serveur officiel 1.0.2) : résumé de
     la scène lu, 2,6 s au premier appel d'un tour puis 0,2 s. ⚠ L'extension se télécharge mal par le
     proxy de l'université, qui coupe environ une connexion sur deux vers blender.org : réessayer.
     ✅ **Client générique, page et ajout par l'écran (2026-12-24, décision de Fabien : « ajout réservé
     aux administrateurs »)** — la clé d'instance du serveur part en en-tête `Authorization`, sa liste
     d'outils est lue page après page, et une session vit le temps d'un TOUR (`one_session_per_turn`) :
     un accord donné au tour suivant ouvre une session neuve. « Serveurs MCP » (`/common/sources/mcp/`)
     est la page des sources filtrée : liaison, état, outils et ceux qui demandent l'accord ; le registre
     « Outils de l'assistant » les compte sous l'origine « programmes externes ». Un administrateur y
     AJOUTE un serveur par son ADRESSE (https hors du réseau local) : `accounts.McpServer` porte le nom
     et les lectures validées, `InstanceApiKey` l'adresse et la clé, et `external_sources.all_sources()`
     en fait une source comme les autres. Tous ses outils demandent l'accord tant qu'il n'a pas validé
     ceux qui ne font que lire ; la validation porte l'EMPREINTE de l'outil et de l'adresse, elle tombe si
     le serveur les change. Une COMMANDE reste au `.env`. Aucun outil de l'assistant ne fait ces gestes :
     il lèverait la limite qui le tient.
     ✅ Serveur Blender officiel installé (2026-12-24, accord de Fabien) dans un environnement Python À LUI,
     hors des venvs de WAMA, sa commande au `.env` (`WAMA_BLENDER_MCP_COMMAND`) : 26 outils lus par le
     client de WAMA, dont 8 qui demandent l'accord.
     ✅ **Éprouvé par l'assistant (2026-12-24, demande de Fabien)**, modèle tiré `ilaas:qwen-3.8-27b`, dans le
     Blender ouvert : une tour de trois cubes, puis un père Noël de 30 objets en couleur, chaque script relu
     avant l'accord ; 100 à 260 s par tour, dont moins de 15 s dans Blender. L'essai a donné trois
     corrections : l'échec dit dans les mots du serveur (`status: error`, sans l'erreur du protocole) est un
     échec (`mcp_external._own_error`) — il s'annonçait « Avec votre accord » —, et les deux de
     `WAMA_HARNESS` (avis recopié, appel mal formé). ⚠ Constaté : dans un Blender en français
     les nœuds ont un nom TRADUIT ; un script qui cherche « Principled BSDF » échoue ou saute la couleur
     (chercher par `node.type`). Le modèle, qui ne voit pas la scène, se trompe souvent de géométrie.
     ✅ **Le modèle VOIT ce qu'il a fait, et sait ce que les outils ne disent pas (2026-12-24, accord de
     Fabien)** — deux champs de la source : `mcp_view`, la vue que WAMA prend d'elle-même après chaque
     action ACCORDÉE (`mcp_external.look_after`), et `mcp_note`, dite au prompt avec les outils (les nœuds
     traduits). Une image rendue par un outil externe est JOINTE au message si le modèle du tour voit et
     si l'utilisateur envoie tout tel quel à ce fournisseur (`assistant_engine._takes_pictures` : la porte
     de confidentialité ne lit pas les images) ; sinon le modèle de vision LOCAL la décrit, par la passe de
     `look_at_image`. Le base64 n'entre jamais au fil. Le modèle tiré, `ilaas:qwen-3.8-27b`,
     reçoit l'image depuis sa déclaration (ci-dessous) ; décrite en local, la vue prenait 17 à 22 s. ⚠ La description locale (`qwen3.5:4b`) donne l'ensemble,
     pas le détail : les panneaux disjoints d'un traîneau lui échappent, et elle prend une poignée de
     déplacement pour un objet. Le résultat le dit au modèle : mesurer avant de corriger.
     ✅ QUATRE modèles d'ILaaS VOIENT, déclarés le 2026-12-24 (demande de Fabien) : `gemma-4-31b`,
     `qwen-3.8-27b`, `mistral-medium-latest`, `mistral-small-4-119b` (essais du 2026-12-24 sur images fabriquées ; jetons
     d'entrée comptés : 21 sans image, environ 300 avec). ⚠ Qwen avait d'abord été dit aveugle ici : la
     question d'essai proposait « AUCUNE IMAGE » comme réponse, il l'a prise 4 fois sur 8, et 0 sur 8 avec
     une question neutre — un essai de vision ne souffle pas la réponse. Sur 28 images à réponse connue :
     Gemma 26, Qwen 23 (pièce détachée d'un ensemble : 7/8 contre 4/8, 0,6 s contre 12 s). Déclarés à
     `cloud_models.FAMILLES_DISTANTES` (`vision`), rien d'ajouté au sélecteur ni aux bancs : la vue ouvre
     `captioning` et `ocr`, ces tâches amènent la note de leur banc (Gemma : Arena vision 1279, documents
     1435 ; Qwen : vision 1276 ; les deux Mistral : aucune, donc au choix manuel seulement).
     **Photo des tirages** (`ilaas_vision_avant` / `ilaas_vision_apres_{app,task,rest}`, 225 vides des deux
     côtés) : 7 005 tirages, **156 changent, tous au Reader** — sans lecteur distant MESURÉ ouvert au compte
     (le système, un compte à ILaaS seul), `gemma-4-31b` remplace le lecteur local (chandra-ocr-2,
     PaddleOCR-VL) : la règle « un distant admis gagne » (`WAMA_QUALITE`, 2026-12-24) ; un compte qui ouvre
     Albert garde LightOnOCR-3, premier à la mesure WAMA ; la seconde lecture passe de Gemma d'Albert à Qwen
     d'ILaaS. Essai réel par `IlaasOcrBackend` : page fabriquée lue sans faute par les deux.
     Chez Albert (mêmes images) : `ministral-3-8b` voit (déjà déclaré), `deepseek-v4-flash` et `gpt-oss-120b`
     non ; `gemma-4-31b-it`, déclaré depuis le 2026-11-08, n'a pas pu être rejoué (quota du jour, 429).
     ⏳ Gemma d'ILaaS sur l'OCR n'a pas de mesure WAMA : l'évaluer sur les références du Reader. ✅ Le Describer
     VOIT avec les distants (2026-12-24, décision de Fabien) — la marche 2 du chantier « voir »
     (`PROSPECTION_PIPELINE`, « Précisé par Fabien le 2026-12-19 ») pour cette app : son select de vision les
     propose (`options_cloud="captioning"`, sans l'abonnement Claude Code, qui ne reçoit pas d'image), et
     « auto » est le tirage commun de ce select pour une image comme pour les images-clés. Une image ne part
     que si le profil envoie « tel quel » à cet hébergement (`privacy.gate.picture_refusal`) : sinon ces
     modèles sortent du tirage, et un modèle choisi échoue en disant pourquoi. Un modèle tiré qui échoue
     passe au suivant, BLIP (local) en dernier. Photo (`describer_vision_ferme` / `_ouvert`, 980 tirages au
     repos, 20 vides des deux côtés) : 45 changent, tous sur ce select ; un compte 100 % local tire
     comme avant, les autres passent à `ilaas:qwen-3.8-27b`. ⚠ Une IMAGE sous « auto » suit désormais ce tirage,
     compte local compris : BLIP aux curseurs 0 et 15, `qwen3.8` à 50, `qwen4` à 85 et 100 — le gabarit d'avant
     prenait `qwen3.5:4b` partout. Essai réel (2026-12-25) : image et vidéo fabriquées bien décrites par Qwen
     (48 s pour la première image, 2,5 s pour les deux images-clés) et par Gemma ; `mistral-medium-latest` n'a
     pas répondu (fournisseur indisponible), et l'erreur l'a dit.
     ✅ **Un distant tiré sous « auto » n'attend plus dans la file GPU (2026-12-25, demande de Fabien)** :
     l'étape dit quels modèles elle va jouer AVANT le choix de sa file, et un lancement qui pourrait être
     distant part hors de la file GPU (`ROUTE §10.6`, reste (a) de la gouvernance des process) — le Reader en
     « auto » compris, le même jour : une lecture distante a ses pages triées par un modèle de vision distant
     du compte ; une lecture locale garde le tri local (mesures : `WAMA_QUALITE §0`).
     ✅ **Les selects de LANGAGE ne proposent plus l'abonnement Claude Code (même jour)**, que
     `llm_utils.chat_with_catalog_model` refuse : seul l'assistant l'ouvre (`auto_model.ASSISTANT_OPENING`).
     Photo de tous les selects ouverts aux distants : 7 écarts, un seul compte, chacun −4 modèles ; « auto » et
     l'assistant inchangés. ✅ `look_at_image` ne reste plus local (2026-12-25, demande de Fabien : donner une
     IMAGE DE RÉFÉRENCE pour la scène de Blender) : au point commun `tool_api._vision_of`, l'image est jointe au
     message quand le modèle du tour voit et que le profil envoie tout tel quel à son fournisseur — la règle des
     vues de Blender (`_takes_pictures`) —, réduite à `REMOTE_MAX_SIDE` ; sinon la description locale, comme
     avant. Les faces d'aperçu regardées suivent, pour tout tour et toute surface. Les compétences Blender
     demandent de la regarder à nouveau à côté de la vue : une image vue à un tour passé n'est plus devant le
     modèle. Mesuré sur images fabriquées (chapeau, jambes, soleil) : Qwen et Gemma d'ILaaS disent les trois
     différences sur trois, avec 2, 6 et 14 images dans la conversation. ⏳ Vues multiples neutres, contrôles
     par script.
     ✅ **Compétences BLENDER de l'assistant (2026-12-25, accord de Fabien)** : le socle (`blender`), la
     modélisation, le contrôle — `prompt_skills/assistant-blender*.md`, rattachées à la source MCP par
     `AssistantDomain.program`. Annoncées avec les outils du programme, donc à qui peut le piloter et quand il
     répond ; la boucle charge le socle au premier appel d'un de ses outils, et le fil s'en souvient. Un autre
     programme en reçoit de la même façon, sans code. Sources lues et reformulées (MIT) : EL4CTEO/blender-skills,
     Randroids-Dojo/skills, vladmdgolam/agent-skills ; Hermes n'a pas de skill Blender. Recettes éprouvées dans un
     Blender 5.3.1 séparé. 🔄 Essai avec Fabien (2026-12-25, fil 79) : les rennes créés ; puis une action
     ANNONCÉE sans appel d'outil — le moteur la redemande une fois (`_PROGRAM_IDLE_PROMPT`) ; puis ce rappel
     refusé par Albert (429) et la réponse gardée sans rien dire — la bascule du tour joue désormais pour le
     rappel, et sans relais l'utilisateur lit que rien n'a été fait. ⏳ Lutins et décor à refaire.
     ⏳ **Suite acceptée par Fabien (2026-12-25), après cet essai** : une SAUVEGARDE en copie avant chaque
     demande (✅ le jour même, `mcp_backup`, `WAMA_HARNESS §9` chantier 2) ; plusieurs VUES par une caméra à part (trois neutres, une en couleur, en une image) ; des CONTRÔLES
     par script lancés par WAMA et non réécrits par le modèle (objet qui flotte ou s'enfonce, proportions, échelle
     non appliquée, normales) — vues et contrôles partent d'eux-mêmes après l'action, un tour étant borné à huit
     appels d'outils. Écrits en briques communes, pour l'app 3D du §17ter.
     ✅ **Vues et contrôles, le même jour** : un script de WAMA (`common/program_scripts/blender_inspect.py`),
     déclaré à la source (`mcp_inspect`), qui ne change rien à la scène. Une image de quatre vues (face, côté
     droit, trois-quarts gris, la même en couleur), la taille et la place de chaque sujet, et les défauts
     MESURÉS : pièce décollée, en l'air, enfoncée, faces retournées, échelle négative ou étirée, sans matière,
     deux objets à la même place. Pris après chaque action (l'ancienne capture d'écran en secours) et offert en
     lecture : `mcp_blender_inspect(names)`. L'état d'avant la demande est relevé avant sa première écriture :
     le regard montre ce que la demande a changé. Éprouvé sur la scène de Fabien (plus de 300 objets,
     2,4 s) : les sapins et les collines flottaient, ce que la vue unique cachait. ⏳ Une référence comparée
     par mesure (silhouettes) ; le même contrat pour un autre programme 3D (`§17ter`).
     ⏳ OAuth pour un serveur MCP (la clé fixe seule est lue ; la mécanique commune existe,
     `common/utils/oauth_client.py`) ; ouvrir aux développeurs ; l'abonnement Claude Code lancé par
     l'assistant ne reçoit que les outils de WAMA.
   **Précisé le 2026-09-30 (mesure du code, question de Fabien « on utilise déjà Albert, Ollama
   et Claude par le même chemin, non ? »)** — oui pour TROIS fournisseurs sur quatre, et ce reste
   est donc plus petit que la phrase ci-dessus :
   - ✅ **Ollama, Albert et l'API Anthropic partagent déjà UN chemin** : une seule boucle
     (`run_assistant_turn`, passage obligé des trois surfaces), le fournisseur ne changeant que le
     TRANSPORT (`assistant_engine._llm_call`), et chaque appel d'outil passe par la porte
     `execute_tool` (`assistant_engine.py:2580`) — **la même** que celle du serveur MCP
     (`mcp_server.py:155`). Les faire transiter par le protocole MCP ne changerait rien pour eux.
   - ✅ **L'ABONNEMENT Claude Code voit les outils de WAMA (2026-10-23)** — il tournait sa PROPRE
     boucle sans eux. Pour un compte, `claude_code.prepare` lui passe la surface `wama` du serveur
     (`--mcp-config`, seule config MCP lue : `--strict-mcp-config`), à l'adresse du registre
     (`mcp_client.surface_url`), authentifiée par le jeton d'API du compte (`mcp_client.api_key`,
     transmis par l'environnement, `${WAMA_MCP_TOKEN}` dans l'en-tête — jamais sur la ligne de
     commande), outils autorisés (`mcp__wama`). Même porte que tous : `execute_tool`, droits du
     compte. Le profil est jugé AVANT (`cloud_refusal` : « 100 % local », plafond d'hébergement) —
     sans accès, pas de surface. La surface `wama-dev` n'est pas passée (elle porte
     `dev_claude_code` lui-même). MESURÉ en réel : 102 puis 90 outils vus, `list_ai_models` appelé
     par la porte de WAMA.
     Deux défauts trouvés en chemin : ① le CLI est le binaire WINDOWS, et l'interop ne passe que
     les variables de `WSLENV` — le jeton d'abonnement PERSONNEL n'atteignait donc jamais le CLI,
     qui retombait sur les identifiants de la machine (corrigé ; `INFRA_WSL_VS_WINDOWS`) ; ② les
     deux serveurs MCP survivaient à toutes les relances (démarrés le 16/10, outils de jumelles
     retirées encore servis) — `start_wama_prod.sh` les arrête désormais avec les autres.
     ⚠ *Relevé du 2026-10-26* : depuis ①, le jeton du profil de Fabien est REFUSÉ (401). Cause
     mesurée (forme seule) : 92 caractères sans `sk-ant-oat01-`, une copie TRONQUÉE du 15/09. Contre-
     épreuve, même CLI, même question : identifiants de la machine → « OK », jeton du profil → 401.
     Tout ce qui « marchait » avant le 23/10 passait donc par la connexion de la machine (l'« appel
     réel OK » du 15/09, §8d 4a, compris). ✅ La forme se contrôle désormais au dépôt et avant
     l'appel : `ExternalSource.api_key_prefix` (mesuré : `sk-ant-oat` abonnement, `sk-ant-api` API),
     `api_keys.key_shape_error`, garde `tests_claude_subscription.TokenShapeTests`.
   - ✅ **La MESURE de l'accès aux outils a son outil** (2026-10-23, demande de Fabien) :
     `llm_gateway_check --provider claude_code --user <compte> [--live]` (surface MCP de
     l'abonnement : commande préparée, serveur, outils annoncés ; `--live` compare la réponse au
     résultat de l'outil) et `llm_gateway_check --provider <source> --model <id> --tools --user
     <compte> --repeat 3` (appel d'outil DÉCLARÉ NATIVEMENT, la liste même de l'assistant,
     `native_tool_list`) — trois issues, seules les mesurées concluent. Elle a rejoué le 11/10 :
     gpt-oss (Albert) nommé 2/2, deepseek-v4-flash muet 2/2.
   - ⏳ **ILaaS** (le principal cloud souverain) : `mistral-small-4-119b` et `qwen-3.8-27b` nommés
     5/5 chacun le 2026-10-23, mais la plateforme est en MAINTENANCE — rien n'est déclaré
     `native_tools`. À sa sortie : rejouer la série sur ses SIX modèles (`gemma-4-31b`,
     `llama-3.1-8b`, `mistral-medium-latest`, `mistral-small-4-119b`, `qwen-3.6-35b-instruct`,
     `qwen-3.8-27b`), puis déclarer ceux qui passent.
     🔄 *Mesuré le 2026-10-26* (sortie de maintenance, `llm_gateway_check --tools --repeat 3`,
     compte `fabien.moreau`, 90 outils déclarés nativement) : **3/3 nommés** pour `gemma-4-31b`,
     `llama-3.1-8b`, `mistral-small-4-119b`, `qwen-3.6-35b-instruct`, `qwen-3.8-27b` ;
     `mistral-medium-latest` **non mesurable** (503 « busy » sur 6 essais sur 7, le seul répondu
     a nommé l'outil) — à rejouer. ⚠ `gemma-4-31b` passe chez ILaaS alors qu'il rendait vide chez
     Albert le 11/10 : la déclaration est bien PAR source ET par modèle. Rien déclaré encore
     (geste humain). ✅ *Même jour, décision de Fabien* : les cinq sont déclarés
     (`external_sources` ILaaS `native_tools`, garde `tests_tool_access`) ; reste à rejouer
     `mistral-medium-latest`. Le service RAG d'ILaaS (`ilaas_rag`, autre clé) publie trois autres
     modèles — `bge-m3`, `bge-reranker-v2-m3`, `gpt-oss-120b` — que WAMA ne lit pas encore.
   - ⏳ **API Anthropic** : mesure impossible le 2026-10-23 (crédit de la clé épuisé) ; sans
     déclaration native, ses modèles lisent la liste du prompt, comme avant. **OpenRouter** : la clé
     n'ouvre aucun modèle de conversation pour le compte mesuré — rien à mesurer.
   - ⏳ **DÉCISION** : l'abonnement Claude est déclaré hébergé `third_party` (« sans conservation »).
     Ce sont les conditions d'un abonnement GRAND PUBLIC : à vérifier s'il garde ou entraîne sur
     les échanges — auquel cas il relève du dernier cran du plafond (`third_party_all`), et la
     surface MCP lui donne désormais accès aux données de l'utilisateur.
   - ✅ **WAMA client de serveurs MCP EXTERNES** : livré le 2026-12-24, `mcp_external`, ci-dessus
     *(cette ligne disait « rien encore »)* — `mcp_client`, lui, ne parle qu'aux DEUX
     surfaces de WAMA (`wama-dev` pour l'assistant : `dev_tools_for`, `call_dev_tool` ; `wama` pour
     l'abonnement Claude Code et la mesure `llm_gateway_check` : `surface_url`, `api_key`,
     `surface_tool_names`, `mcp_client.py:52-192`) *(parenthèse corrigée le 2026-10-31)*.
   - ⚠ **Ne pas confondre avec les modèles cloud DANS LES APPS** : ce n'est pas du MCP (protocole
     d'OUTILS, pas routeur de modèles) mais le catalogue + `external_sources` + la garde
     `cloud_models.cloud_access` (4b). Premier moteur d'app distant : la transcription par Albert
     (`common/backends/albert_asr_backend.py`, 2026-09-30).
- Restent aussi : ~~supervision dans `start_wama_prod.sh`~~ ✅ 26/09 (`supervise_mcp`,
  `start_wama_prod.sh:532`, `:565`, `:567`) ; ⏳ config Claude Code du projet (aucun `.mcp.json` à la
  racine au 2026-10-31) ; ~~déclaration au registre des mécanismes — REPORTÉE, `mecanismes.py` étant
  en cours de modification par une autre instance le 15/09~~ ✅ (`mecanismes.py:1077`,
  `Mechanism('mcp_server', …)`) *(relevé le 2026-10-31)*.

> ⚠ **Ce que MCP ne résout PAS** (question tranchée le 2026-08-20) : « lancer une requête à
> Claude Code depuis l'AI-Assistant » ne passe **pas** par MCP. `claude mcp serve` n'expose que
> les *outils* de Claude Code (Bash/Read/Edit…), **pas sa boucle d'agent** — l'orchestration
> resterait à notre charge. Le chemin est `claude -p` headless / Agent SDK avec le token
> d'abonnement (§19.3). MCP côté WAMA garde sa valeur propre : faire de **WAMA un serveur**
> d'outils pour des clients tiers — l'inverse du besoin ci-dessus, et complémentaire de
> `/api/v1/tools/` qui expose déjà les mêmes 48 outils en HTTP+token. *(48 au 20/08 ; 86 au
> registre au 2026-10-26, fait `WAMA:FAITS(outils)`.)*

~~Exemples d'outils exposables : `wama_transcribe`, `wama_describe`, `wama_search_media`,
`wama_rag_query`.~~ **Dépassé par la décision du 15/09** : ce n'est pas une liste choisie qui est
exposée, c'est TOUT `TOOL_REGISTRY` — sinon MCP deviendrait une seconde surface qui dérive.

Stack : `mcp` Python SDK **1.30.0** (officiel Anthropic) + `uvicorn`, transport **HTTP
streamable** (port déclaré dans `external_sources`) ou **stdio**.

---

## 9. cam_analyzer (wama_lab)

### 9.0 Restes repêchés du handoff `REPRISE_2026-07-29` (archivé 2026-08-18, `docs/construction/archive/`)

> Pendings du handoff ortho/recalage qui n'étaient repris NULLE PART ailleurs (audit d'archivage
> 18/08) — consignés ici avant archivage du fichier. Détail complet dans l'archive.

- **2 contrôles UI de rayon** (rayon d'analyse / rayon d'intérêt) jamais créés.
- **Indicateurs de passage d'intersection À CONFIRMER** : fenêtres 26-245 s vs 12,5-71,9 s
  observées — croiser vitesse GPS, décider si `_det` se recalcule.
- **Branche perpendiculaire IGN** : tâche par fenêtre + rendu + filtre `nature` + mappage
  `nom=None` (`road_branches_at`).
- **Calibrer `FULL_TRUST_MASK_DEG`** (12° provisoire jamais confronté au réel).
- **Porter `ortho_correction` en `Binding.PURE`** ; **catégorie `SOURCE`** absente de
  `FunctionCategory`.
- **Rapport de sortie à revoir** ; **renommer** le profil `Intersections_yolo26s-segment` →
  `Complet_…` ; **validation navigateur** du rendu correction + z-order `bringToBack`.
  🔄 *(2026-10-29 : le rapport de sortie a ses tableaux PAR VÉHICULE — insertions aux intersections et
  dépassements, exports CSV et listes au rapport, passe `vehicle_tables`, `3eb967a` + `326878ff` ;
  colonnes et règles : `CAM_ANALYZER_CHAINE_TRAITEMENT` « Tableaux PAR VÉHICULE ». Reste à juger sur
  données par Fabien ; le renommage du profil et la validation navigateur du rendu restent ouverts.)*

✅ Livré — état vivant : `PROJECT_STATUS.md §5` (Cam Analyzer). Détail archivé :
`docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md`.

### 9.2 Pipeline conflit / voie navette / vitesse-distance

**Décision archi (2026-05-07)** : YOLOPv2 pour drivable+lanes denses, YOLO+BoTSORT pour
détection+tracking, SAM3 pour marquages sparses dans les fenêtres d'intersection,
GPS+géométrie pour les estimations. SysCV/bdd100k-models et JiayuanWang-JW
**non retenus** (coût d'intégration MMCV vs gain marginal — voir analyse en
historique). Détection objets reste sur YOLOv11 (COCO/BDD), YOLOPv2 ne sert
que pour drivable+lanes.

| Phase | Description | Statut |
|-------|-------------|--------|
| **7** | Trottoirs (optionnel) : SAM3 prompt "sidewalk" en parallèle des marquages ; si insuffisant → mmseg + bdd100k-sem-seg en backend isolé | 💡 |


> Phases ✅ archivées : `docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md` — état vivant : `PROJECT_STATUS.md §5`.

### 9.2.ter Modularité incrémentale (Propositions A→F, 2026-05-14)

| Code | Sujet | Statut |
|---|---|---|
| **F** | Batching ffmpeg mini-clips → `model.track(stream=True)` natif par segment (5-10× speedup sur la part YOLO) | ✅ |
| **B** | Skip-if-done par caméra dans `process_session_task` ; `force_rerun` accepte un override | ✅ |
| **C** | Statut `PAUSED` (cancel = données partielles conservées au lieu de FAILED) ; idempotency guard COMPLETED inchangé | ✅ |
| **D** | Computers découplés en tâches Celery : `compute_lane_events_task`, `compute_temporal_segments_task`, `compute_conflict_events_task`. Orchestrateur `run_passes` dispatche selon les types demandés | ✅ |
| **A** | `AnalysisPass` accepte `camera` (per-camera granularity pour YOLO/YOLOPv2/SAM3) ; UI affiche `[front]` / `[rear]` séparés | ✅ |
| **E** | Bouton "Afficher détections actuelles" dans le pipeline panel — charge les DetectionFrames même en PROCESSING/PAUSED | ✅ |

Pattern de dépendances pour les computers découplés :
- `lane_events` : front YOLO requis
- `temporal_segments` : ≥1 caméra YOLO
- `conflicts` : LaneEvent requis (lane_events doit avoir tourné)

`_check_data_available(session, required_camera_positions)` vérifie la disponibilité des données avant de lancer un computer ; échoue proprement sinon avec un message clair.

### Phase 3 Converter (output_format inline) — état détaillé (2026-06-02)

Helper partagé `wama/converter/utils/inline_convert.py` : `apply_inline_conversion(src, fmt, preset)`
→ réutilise les backends + `quality_presets` du Converter. Appelé en fin de tâche de chaque app.
⚠ *(relevé du 2026-10-26)* : les fonctions de câblage par app du tableau ci-dessous (`_apply_output_format`,
`_apply_enhancer_output_format`, `_apply_anonymizer_output_format`) n'existent plus — les cinq apps *(six avec l'avatarizer, 2026-11-10)*
passent par le process « Sortie » COMMUN (`common/utils/output_formats.apply_output_settings`,
2026-10-03/04, `7bb27699`, `2fa28825`, `299fd30b`). Tableau du 2026-06-02 :

| App | Modèle (`output_format` + `output_quality`) | Câblage tâche | UI dropdowns |
|---|---|---|---|
| Synthesizer | ✅ migration 0012 | ✅ `_apply_output_format` (workers.py) | ✅ panneau (mp3/ogg/flac/m4a/aac/opus) |
| Enhancer | ✅ migration 0009 (image/vidéo + audio) | ✅ `_apply_enhancer_output_format` (tasks.py) | ✅ panneau (optgroups image/vidéo) |
| Imager | ✅ migration 0009 | ✅ conversion des images dans generate_image_task | ✅ panneau (jpg/webp/tiff/avif) |
| **Composer** | ✅ migration 0003 | ✅ dans compose_task | ✅ panneau (mp3/ogg/flac/m4a) |
| **Anonymizer** | ✅ migration 0020 | ✅ `_apply_anonymizer_output_format` (glob sortie floutée) | ✅ panneau + option **« Identique à l'entrée »** |

Backend testé et migré ; défaut `output_format='original'` = aucun changement (no-op), zéro régression.

**Anonymizer — option spéciale `'input'`** : reconvertit la sortie vers le format du fichier
SOURCE (utile si le pipeline a changé le format, ex. .mov → .mp4 imposé par le floutage → reconverti en .mov).
*Relevé du 2026-11-10* : valeur `input` retirée le 2026-10-28 ; « Original » vaut le format déposé (`detections.rewrite_media`).

**Limites connues :** Imager = images uniquement (vidéo générative au format natif) ; câblage fait sur les
chemins de création (panneau) — modales settings par-item + globals `start_all` non couverts (suffit pour le cas d'usage principal).
*Relevé du 2026-11-10* : ces deux limites sont levées par le process « Sortie » commun (schéma `panel`/`item`, vidéo comprise, `wama/imager/params.py:266`).

### 9.2.bis Pass tracking — infrastructure incrémentale ✅ (livrée ; depuis le 2026-10-04 l'état d'une passe est la ligne commune `ProcessRun`, `d71e24e6`)

Décision (2026-05-07) : tracer chaque traitement comme un `AnalysisPass`
distinct pour permettre l'analyse incrémentale, l'invalidation en cascade
(STALE) et un panneau pipeline UI clair.

> *Précisé le 2026-09-15* : ce modèle est **généralisé au commun** (ligne d'exécution par process,
> état `STALE` commun, cascade) — `WAMA_APP_GENERATION_ROUTE.md §10.6`. Granularité réelle du code :
> session × passe × **caméra** (colonne `camera`), et non « 1 row par session × pass_type » ci-dessous.

- **Storage YOLO toutes classes** : inférence à `confidence=0.10` au lieu du
  user setting, filtrage côté lecture par `target_classes` + `confidence`.
  Ajouter une classe = 0 re-inférence ; descendre conf < 0.10 = re-run.
- *(historique — `AnalysisPass` retiré le 2026-10-04 au profit de `common.ProcessRun`,
  `cam_analyzer/models.py:447`)* **Modèle `AnalysisPass`** : `(session, pass_type, status, parameters,
  output_summary, started_at, completed_at, duration_s, error_message)`.
  Granularité : 1 row par session × pass_type. Détails caméras/classes/
  paramètres dans `output_summary` JSON, exposés via tooltip + section
  repliable.
- **Détection STALE** : à chaque `save_profile` + `load_session`. Compare
  snapshot vs paramètres-watch listés dans 9.2 (model_path, road_model_path,
  prompts SAM3, low-conf 0.10). Cascade : si amont STALE, aval STALE.
- **API** : `GET /api/sessions/<id>/passes/`, `POST /api/sessions/<id>/passes/run/`
  `{types:[…], force:bool}` — orchestrateur Celery respectant les dépendances.
- **UI** : panneau "Pipeline" dans le volet droit, états ✅ ⚠ ❌ ⏵ 🛑, deux
  CTA principaux ("Compléter manquant + stale" / "Tout relancer"), section
  repliable avec un bouton ▶ par passe pour debug.

### 9.4 Production — Ingestion automatisée 💡

- Watch d'un dossier source contenant les données projet (~600 h × 1400
  parcours navette × 1 site = ~1 dataset complet par projet)
- Profil d'analyse appliqué automatiquement par session, sans intervention
  manuelle (config.profil par défaut + auto-création session)
- Throughput cible : à dimensionner ; queue Celery dédiée probablement
- Détails à préciser quand Phase 1-7 du pipeline sera stable

### 9.5 Production — Réinjection résultats dans BDD externe 💡

- Pousser les résultats d'analyse vers une autre BDD sur un autre serveur
  (probablement le data warehouse projet)
- Format de sortie à définir (JSON dump per-session ? Postgres logical
  replication ? Stream Kafka ? — décision dépendante du serveur cible)
- Schéma stable à définir : `LaneEvent`, `ConflictEvent`,
  `IntersectionWindow`, métadonnées session, GPS aggrégé
- Détails à préciser quand l'étape précédente (9.4) sera amorcée

### 9.3 Backlog & dette
- Sur-fragmentation segments temporels (`Arrêt intersection` × 200+ par session) — observée 2026-05-07. À résoudre par Phase 5 (consolidation par track_id + voie navette + intersection_window) plutôt que merge purement temporel.
- Statut session pendant `analyze_sam3_only_task` : géré (PROCESSING → COMPLETED) ✅
- `RoadSegmenter` ultralytics conservé pour fallback (modèles seg classiques) ✅
- Dispatcher tasks.py : `'yolopv2' in basename → YOLOPv2RoadSegmenter`, sinon `RoadSegmenter` ✅

---

## 10. Internationalisation (i18n) — Traduction multi-langues

> Base existante : `UserProfile.preferred_language` déjà en place dans `accounts/models.py`

> **Deux couches distinctes, à ne pas confondre :**
> - **10.A — i18n UI statique** : chaînes d'interface (`.po`/`.mo`), traduites *une fois* en batch, lookup microseconde au runtime, **zéro inférence**.
> - **10.B — Translator runtime (app)** : traduction + enrichissement *à la requête* des consignes utilisateur (AI-Assistant, prompts SAM3 / image / vidéo / musique) et des sorties textuelles trans-app, via LLM, **avec cache**.
> Un seul « cerveau » de traduction (même modèle/service) alimente les deux couches.

### 10.A — Approche retenue : Django i18n + translategemma en batch ⏳

**Principe :** translategemma:12b traduit les fichiers `.po` une seule fois en batch.
À runtime, Django sert depuis des fichiers `.mo` compilés — aucune inférence LLM.

```
Développeur ajoute une string → makemessages → .po source
translategemma traduit le .po → .po par langue (fr, en, de, es...)
compilemessages → .mo (lookup microseconde au runtime)
Middleware active la langue selon UserProfile.preferred_language
```

### État MESURÉ au 2026-08-29 — lire CECI avant la table d'étapes (qui a dérivé)

> Relevé à l'outil natif, sur demande de Fabien (« le mélange anglais/français du front-end,
> c'est consigné quelque part »). **C'est ici, §10.A.** Le chantier reste NON prioritaire : le
> portage des apps passe avant. Ce bloc existe pour qu'on le rouvre sur du mesuré, pas sur la
> table de 2026-06 dont la 1ʳᵉ ligne est déjà fausse.

| pièce | mesure |
|---|---|
| `USE_I18N` | `True` (`wama/settings.py:478`) — ⚠ **ce n'est PAS une réalisation** : c'est la valeur **par défaut de Django**, l'interrupteur qui *autorise* la machinerie gettext. Avec 0 `.po` et 2 gabarits taggés derrière, il ne traduit **rien**. Il ne rend périmée que la 1ʳᵉ ligne de la table d'étapes, pas le chantier (remarque de Fabien, 2026-08-30 : « j'ai vu passer un `True` en face de i18n, mais il n'est pas réalisé ») |
| `LANGUAGE_CODE` | `'en-us'` — alors que l'UI rendue est très majoritairement française |
| `LOCALE_PATHS` + dossier `locale/` de projet | **absents** (les milliers de `.po` du dépôt sont ceux de Django, dans le venv) |
| `LocaleMiddleware` / `UserLanguageMiddleware` | **aucun des deux installé** → le champ de profil ne pilote PAS la langue de l'**interface Django**. ⚠ Il pilote bien la langue du **contenu** : voir la ligne suivante |
| `UserProfile.preferred_language` | **LU, et par beaucoup de monde** (mesuré à l'outil natif le 2026-08-29) : `synthesizer/views.py` (langue par défaut d'une synthèse), `wama/views.py:89` + `home.html` (voix TTS, `VOICE_LANG`, `recognition.lang`), `common/services/assistant_engine.py`, `common/utils/prompt_pipeline.py:28`, `common/utils/app_metadata.py:276`, `common/views.py:63`, et il est exposé au contexte **global** par `accounts/context_processors.py:224`. C'est la source de langue du CONTENU dans toute la chaîne LLM |
| `{% trans %}` dans les gabarits | **16 occurrences, dans 2 fichiers sur 128** : `reader/_item_card.html` (15) et `common/_download_button.html` (1) |
| `gettext` en Python | 3 fichiers (`anonymizer/models.py`, `common/utils/export_formats.py`, `accounts/custom_validators.py`) |
| **gabarit GÉNÉRÉ** | `common/manifests/codegen/templates_gen.py` émet **8 libellés français EN DUR** et **zéro `{% trans %}`** — chaque app (re)générée en ajoute autant |

### ✅ CE QUI EXISTE DÉJÀ EN CODE — à lire avant le tableau ⏳, sinon il se lit « rien n'est fait »

> Précision demandée par Fabien (2026-08-30) : *« la traduction de l'UI est à 0, mais il me semble
> que le code, lui, est opérationnel ; ce qui manque c'est le corpus anglais avec les balises et le
> corpus traduit »*. **C'est exact pour l'essentiel**, et les ⏳ ci-dessus ne doivent pas laisser
> croire qu'il faudrait écrire un moteur. Ce qui manque se répartit en trois masses très inégales :

| pièce | état | à écrire |
|---|---|---|
| **Moteur de rendu** (lookup `.mo`, `{% trans %}`, `gettext`, `makemessages`/`compilemessages`) | ✅ **fourni par Django** | **rien** — il n'y a jamais eu de code à produire ici |
| **Cerveau de traduction** (ce qui remplira les `.po`) | ✅ **ÉCRIT** — `common/utils/translator.py` : `TranslatorService` (translategemma:12b via `llm_chat` au relevé ; depuis le 2026-12-20, modèle TIRÉ par la tâche `translation` pour le compte, translategemma en repli — `WAMA_LLM §2bis`), cache Django 30 j clé sha256, découpage ~4000 c, **glossaire « ne pas traduire »**, passthrough si source == cible. Plus `common/utils/lang_routing.py` (décideur) | **rien** — il est déjà utilisé en runtime par la traduction IN |
| **Plomberie de locale** | ⏳ **absente, mais MINUSCULE** : `LOCALE_PATHS` + dossier `locale/`, un middleware qui pose la langue depuis `preferred_language`, et un pilote `translate_po` (aucune commande de ce nom dans `common/management/commands/`) | ~1 j au total (cf. table d'étapes) |
| **LE CORPUS** — les `{% trans %}` à poser, puis les traductions à produire | ⏳ **c'est 95 % du chantier** : **2 gabarits sur 128** taggés, 3 fichiers Python, et le générateur d'apps qui en fabrique de nouveaux non taggés à chaque régénération | **3-6 semaines** |

⇒ **Le chantier n'est pas « écrire l'i18n », c'est « produire et maintenir le corpus »** — et c'est
précisément pour ça que la décision bloquante ci-dessous (la langue des `msgid`) coûte cher : elle
décide si ce corpus se **tague** (FR) ou se **tague ET se traduit deux fois** (EN source).
*Note de méthode : ne jamais réduire cet état à « rien n'existe » — c'était le glissement de la
formulation précédente, cf. [[feedback_un_releve_par_motif_ne_conclut_pas]] §corollaire 30/08.*

### ⚠ TROIS choses distinctes derrière « la langue » — ne pas les confondre (rectifié 2026-08-30)

> Rectification demandée par Fabien : une version antérieure de ce bloc écrivait que « rien ne lit
> `preferred_language` », phrase qui se lit comme « le champ ne sert à rien ». **C'est faux** — et la
> mesure ci-dessus le montre. Le champ est la **source de langue du contenu** ; ce qu'il ne pilote
> pas, c'est la locale Django de l'interface. Trois chantiers, trois états :

| # | ce que c'est | état RÉEL |
|---|---|---|
| 1 | **Langue de l'INTERFACE** (libellés de gabarits, boutons, en-têtes) | ⏳ **rien** — c'est le §10.A, le « mélange » visible à l'écran. Ni `.po`, ni middleware de locale |
| 2 | **Traduction IN** (consigne utilisateur → langue du modèle) | ✅ **EN PLACE** — `prompt_pipeline.py:159` appelle `TranslatorService.translate_input()` sur la décision de `lang_routing` ; la langue source vient de `preferred_language` |
| 3 | **Traduction OUT** (sortie du modèle → langue de l'utilisateur, avec surcharge possible) | ⏳ **MANQUANT** — `TranslatorService.translate_output()` **existe** (`common/utils/translator.py:103`) mais **aucun appelant** (vérifié : 0 consommateur hors du fichier lui-même). Voir §10.B → 🔄 *2026-12-23 : le process commun « Traduction » traduit la sortie (Describer, premier adopteur le 2026-12-21) ; `translate_output()` est retiré (R318)* |

**Placement décidé par Fabien (2026-08-30) : la traduction OUT part avec le chantier de génération
de l'app Translator (§10.B), qui vient APRÈS la fin du portage par auto-génération.** Elle applique
la langue du profil par défaut, **tout en laissant l'utilisateur choisir une autre langue de sortie**
— dans les apps qui le permettent et **où cela n'altère pas le résultat** (une transcription
verbatim, par exemple, n'est pas une sortie qu'on retraduit sans le dire).

### 🧭 Doctrine de langue (posée par Fabien, 2026-08-30)

> **L'anglais est la langue de référence dans tout WAMA, a minima pour tout le CODE.**
> **Les docs en français ne posent pas de problème tant qu'elles servent le suivi du développement.**

C'est le cadre au-dessus des deux frontières : `AGENTS.md` § « la LANGUE des identifiants » en est
l'application au code (et son critère « qui doit le lire ? » en découle), et la question des `msgid`
ci-dessous s'y rattache — un `msgid` est écrit **dans le code source**, ce qui penche pour l'anglais.

✅ **ARBITRAGE TRANCHÉ (Fabien, 2026-08-30)** : *« J'avais déjà décidé ça. L'anglais est la langue
de WAMA, même si la doc est en français par commodité. On doit se baser sur la langue
internationale. Donc `msgid` en anglais. Le français n'en est qu'une traduction. »* Les 16 tags
existants à `msgid` français (reader, `_download_button`) sont donc À RETOURNER quand le chantier
s'ouvrira — 16 occurrences, pas une dette. **ET le séquencement est décidé du même geste : la
traduction ATTEND LA FIN DU PORTAGE** — « on ne peut pas bloquer le portage pour la traduction ;
terminer le portage est la priorité : ça débloque ensuite le studio et le monde Data (en
parallèle) + le cam analyzer laissé en suspens ». Ce paragraphe lève le 🔴 ci-dessous en tant que
DÉCISION ; le chantier lui-même reste fermé jusqu'à la fin du portage.

### 🔴 CE QUI BLOQUE 10.A n'est pas l'effort, c'est une DÉCISION : la langue des `msgid`

*(relevé du 2026-12-26 : décision rendue le 30/08 (`msgid` en anglais) ; ce qui retient 10.A est la fin
du portage des apps.)*

Les 16 tags déjà posés portent des `msgid` **français** (`{% trans "Entrée" %}`). Le reste du
dépôt déclare l'inverse : `WAMA_MANIFEST_SPEC` « Langue du manifeste = ANGLAIS canonique […] en
anglais SOURCE », `WAMA_MANIFEST_ARCHITECTURE` « manifeste en EN canonique → registre i18n
central », et `LANGUAGE_CODE = 'en-us'`. Le désaccord ne se voit pas aujourd'hui : **sans `.mo`,
un `msgid` est rendu TEL QUEL** — le français passe donc *par accident*, et passera jusqu'au jour
où on compilera des traductions.

| option | coût | ce que ça heurte |
|---|---|---|
| **`msgid` = français** (entériner l'existant) | tagger les gabarits ; aucune traduction à écrire pour le FR | contredit le pivot EN déclaré côté manifestes ; `msgid` accentués, plus fragiles en outillage |
| **`msgid` = anglais** (doctrine déclarée) | tagger les gabarits **ET** traduire toute l'UI FR→EN pour *fabriquer la source*, avant de la retraduire en FR | rien de déclaré, mais l'effort de la table ci-dessous est ~doublé |

⚠ **Ce n'est PAS la frontière tranchée par `AGENTS.md` § « la LANGUE des identifiants »** (« qui
doit le lire ? »). Celle-là concerne les IDENTIFIANTS (modules, fonctions, fichiers `.js`, globals)
→ anglais. Ici il s'agit des **CHAÎNES AFFICHÉES**, l'autre versant : un identifiant anglais
affiche très bien un libellé français, et c'est même la cible. Les confondre ferait renommer du
code au motif d'une question de traduction, ou l'inverse.

**Assurance la moins chère tant que 10.A n'est pas ouvert** (et elle ne l'ouvre pas) : tagger
`codegen/templates_gen.py` — **un seul fichier, 8 libellés** — pour que les apps générées naissent
taggées. Sinon le portage en cours fabrique, gabarit après gabarit, la couche qu'il faudra reprendre.

### Étapes ⏳

| Étape | Effort | Fichier / Commande |
|-------|--------|-------------------|
| ~~`USE_I18N = True`~~ (**défaut Django, rien à faire — ne pas lire comme une étape franchie**) + `LOCALE_PATHS` + dossier `locale/` | 5 min | `wama/settings.py` |
| Middleware `UserLanguageMiddleware` | 30 min | `wama/common/middleware.py` |
| **Tagging strings templates** (`{% trans %}`) | **3-5 semaines** | ~60-80 fichiers HTML |
| Tagging strings Python (`_()`, `gettext_lazy`) | 1 semaine | models.py, forms.py, views.py |
| Script batch `translate_po.py` via translategemma | 1-2 jours | `wama-dev-ai/` ou `manage.py` cmd |
| Compilation + tests par langue | 1 jour | `compilemessages` |

### Langues cibles (à confirmer selon perf translategemma:12b)
FR · EN · ES · DE · IT · PT · NL · JA · ZH

### Notes techniques
- Le middleware doit s'exécuter **après** `AuthenticationMiddleware`
- Les strings JS nécessitent `{% trans %}` dans les templates ou `JavaScriptCatalog` view
- wama-dev-ai (Phase 2+) pourrait automatiser le tagging des templates via `search_content` + `edit_file`
- Régénération des `.po` à chaque ajout de string : intégrable dans le workflow CI ou wama-dev-ai nightly

---

### 10.B — Translator runtime : enrichissement + traduction des consignes & sorties 🔄 *(2026-11-10)*

> **Vision.** L'utilisateur s'exprime et visualise WAMA **dans sa propre langue**. L'anglais (ou la langue
> optimale du modèle) n'est qu'un **pivot interne**. Toute consigne libre (AI-Assistant, prompt SAM3,
> prompts image/vidéo/musique/bruitages) passe par un workflow d'**enrichissement (prompt + RAG)**
> et de **traduction** afin d'optimiser la requête quels que soient la langue et le niveau de détail.

#### Principe directeur : l'anglais comme pivot interne
- L'utilisateur écrit et lit **toujours** dans sa langue.
- **Entrée** (consigne → modèle) : on optimise *vers* la langue cible du modèle.
- **Sortie** (modèle → utilisateur) : on retraduit *vers* la langue de l'utilisateur — sauf réglage
  « langue d'origine » ou demande explicite d'une cible de traduction en sortie.

#### Sens du workflow d'entrée — décision actée
Ne **pas** enchaîner deux traductions automatiques naïves. Préférence, dans l'ordre :

| Schéma | Verdict |
|--------|---------|
| Traduire d'abord, enrichir ensuite | ❌ perte d'intention sur prompt court, erreurs propagées |
| Enrichir en langue native, **traduire en dernier** | 🟡 fallback acceptable si réutilisation d'un service MT générique |
| **Passe LLM unique : comprendre → enrichir (RAG) → émettre directement dans la langue cible** | ✅ **retenu** — pas de double-traduction, prompt cible idiomatique |

→ **Retenu : passe LLM jointe** (détecter langue source → comprendre l'intention → récupérer RAG →
produire le prompt optimisé directement dans la langue/format du modèle cible). Équivaut au
« prompt upsampling » des générateurs modernes.

#### Garde-fous transversaux
- **Glossaire « ne pas traduire »** : noms propres, **termes métier Lescot (SHS / ergonomie / transports)**,
  hotwords, noms de fichiers, code, entités nommées → masquage par placeholders avant MT, restauration après.
- **Carte langue-cible par modèle** : SDXL / Flux / SAM3 / MusicGen / AudioGen → **EN** ;
  SAM3 = **nom de concept court EN** (pas une phrase d'instruction — cf. bug « Floutes les visages » → 0 masque) ;
  Qwen / describer multilingues → langue native possible.
- **Passthrough + cache** : si langue source == cible → skip ; cache `(texte, langue_cible, modèle) → résultat`
  pour éviter de ré-inférer (UI répétée, prompts identiques).
- **Détection de langue** rapide en amont (gate cheap : lingua / fasttext) avant tout appel LLM.
- **Tiering modèle** : détection + MT simple = modèle léger ; enrichissement = LLM fort (describer / Qwen).

#### Usages (une seule app `wama/translator/`, plusieurs points d'entrée)
1. **Traduction UI** — alimente la génération batch des `.po` (§10.A) avec le même cerveau.
2. **Optimisation de prompt** — pré-traitement des consignes de génération (image/vidéo/musique/SAM3).
3. **Traduction des consignes AI-Assistant** — comprendre l'intention quelle que soit la langue.
4. **Traduction trans-app des sorties textuelles** — transcriptions, descriptions, résumés, OCR…
   affichés/exportés dans la langue de l'utilisateur.

#### État MESURÉ au 2026-08-30 — la moitié IN est faite, la moitié OUT ne l'est pas

| pièce | état |
|---|---|
| `TranslatorService` (`common/utils/translator.py`) | ✅ existe — `translate()`, `translate_input()`, `translate_output()` (retiré le 2026-12-23, R318), cache Redis 30 j, chunking, glossaire |
| **IN** — `translate_input()` | ✅ **branché** : `common/utils/prompt_pipeline.py:159`, sur décision de `lang_routing`. C'est l'auto-traduction des consignes, en place |
| **OUT** — `translate_output()` | ⏳ **écrit mais JAMAIS appelé** — `grep` natif : 0 consommateur hors du fichier. C'est LE trou de §10.B → ✅ *la sortie passe par le process commun « Traduction » depuis le 2026-12-21 (`translation_process`, langue MESURÉE du texte) ; `translate_output()` retiré le 2026-12-23 (`REMOVAL_LEDGER R318`)* |
| Exposition assistant | ✅ `tool_api.py:1844 translate_text(...)` (appel manuel, pas la chaîne automatique) |

> **Ordre décidé (Fabien, 2026-08-30)** : la traduction OUT se fait **avec la génération de l'app
> Translator**, qui vient **après la fin du portage par auto-génération**. Ne pas la brancher au
> coup par coup app après app entre-temps : ce serait exactement le câblage dispersé que le portage
> est en train de supprimer.
>
> **Contrat de la sortie** : langue du profil par **défaut**, surcharge explicite possible par
> l'utilisateur, **uniquement dans les apps où retraduire n'altère pas le résultat** (⚠ contre-exemple :
> une transcription verbatim — cf. `project_transcription_fidelity_profiles`, « la cohérence détruit
> le verbatim »).

#### Étapes ⏳ — 🔄 *(relevé du 2026-10-26)*
> ✅ service `TranslatorService` (`common/utils/translator.py`), glossaire, cache (clé versionnée),
> carte langue par modèle + hook pré-génération (`prompt_pipeline`, `PROMPT_TARGETS`), outil
> `translate_text` ; 🔄 l'app est née au bac à sable (`translator_01`, `d82cd006`), promotion ⏳ ;
> ⏳ `enrich_prompt` en outil, brancher `translate_output()`, réglage de langue de sortie. *(2026-12-23 : la sortie passe par le process « Traduction », `translate_output()` est retiré — R318.)*
> ✅ *(2026-12-20)* le MODÈLE du traducteur n'est plus figé : la traduction est une tâche mesurée
> (chrF sur FLORES+, `bench --task translation`), et le traducteur commun la TIRE pour le compte
> (`drawn_translator`) — `WAMA_LLM §2bis`, `WAMA_QUALITE §10.13`. ~~⏳ paires au-delà de fr↔en.~~
> ✅ *(2026-12-25)* 28 paires FLORES+ mesurées (translategemma local ; distants ILaaS et Albert en
> cours), le traducteur se TIRE par paire de langues (`select_model(item_group=)`) et, sur une card,
> à l'étape qui lit la langue du texte (select `silent`). ⏳ la même chose pour une card qui PORTE
> ses deux langues (l'app Translator née au bac à sable) : une clé de classement à décider
> (`WAMA_QUALITE §10.13`, limite (a)).

| Étape | Effort | Fichier / Note |
|-------|--------|----------------|
| App `wama/translator/` + service `TranslatorService` (detect/translate/enrich) | 2-3 j | centralisé dans `common/` pour appel inter-app |
| API outil AI-Assistant (`translate`, `enrich_prompt`) | 0.5 j | `tool_api.py` |
| Glossaire « do-not-translate » + masquage placeholders | 1 j | terminologie Lescot configurable |
| Carte langue-cible par modèle + hook pré-génération (imager/composer/anonymizer SAM3…) | 1-2 j | point d'injection unique par app |
| Cache traductions/enrichissements (Redis) | 0.5 j | clé `(hash, lang, model)` |
| **Brancher `translate_output()` aux sorties textuelles** (le trou mesuré ci-dessus) — *🔄 fait autrement : process commun « Traduction » (2026-12-21), `translate_output()` retiré (R318, 2026-12-23) ; reste l'adoption par les autres apps* | 1-2 j | point d'injection unique, comme `prompt_pipeline` l'est pour l'entrée |
| Réglage utilisateur « langue de sortie / langue d'origine » | 0.5 j | `UserProfile` (étend `preferred_language`) — défaut = profil, surcharge par run |

#### Décisions actées
- **Pivot interne = anglais** ; l'utilisateur ne le voit jamais sauf réglage explicite.
- **Workflow d'entrée = passe LLM jointe** (comprendre→enrichir→émettre en langue cible), pas de MT en chaîne.
- **i18n statique (10.A) et Translator runtime (10.B) restent deux couches** mais partagent le modèle de traduction.

#### Raffinements (décidés 2026-06-21)
- **La « carte langue-cible par modèle » = `AIModel.capabilities['languages']`** (la métadonnée déjà construite), PAS une carte codée en dur. L'orchestrateur lit les capacités du modèle choisi → décide direct/traduction. Unifie la traduction avec `model_selector` + la chaîne de gestion intelligente des modèles.
- **PAS de pivot EN forcé en runtime** : pivot **seulement si le modèle l'exige** (générateurs EN-only : SDXL/Flux/SAM3). Un modèle **multilingue** → rentrer **directement** dans la langue (> 2 traductions). (Le pivot EN reste pour 10.A / l'enrichissement de prompt des générateurs.)
- **🔑 Transparence pré-lancement (NOUVEAU)** : avant que l'utilisateur lance, afficher la décision résolue — « ⓘ média en *X*, le modèle *Y* ne gère pas *X* → traduction auto en amont/aval (qualité possiblement réduite) ». Consentement éclairé, jamais de dégradation silencieuse.
- **Médias non-textuels** : « traduire l'entrée » ne vaut que pour les entrées **textuelles** (docs/transcripts) ; pour image/audio/vidéo, seuls le **prompt** et la **sortie** ont une langue.
- **Caveat « universel » = best-effort** (FR/EN excellent, ZH/RU/ES correct, langues rares variables) → d'où la couche de transparence.

#### Graine posée (2026-06-21) — Describer
Branche « direct » de §10.B appliquée au Describer : `image_describer._vision_prompt(output_format, output_language, model)` prompte le modèle vision **dans `output_language`** si le modèle est multilingue (gemma4/qwen), sinon EN (reformaté en aval). Évite la chaîne « caption EN → reformatage FR ». Limite graine : FR/EN seulement (les autres langues → EN ; §10.B complet généralisera via translategemma). Lié au câblage gemma4:12b comme describer ([[project-intelligent-architecture]]). *(Relevé du 2026-11-10 : `wama/describer/backends/image_backend.py:137`, paramètre `output_style`.)*

#### Compréhension de documents ≠ traduction (décidé 2026-06-21)
**Distinction clé** : « comprendre un document scientifique (figures, schémas, layout) » n'est PAS un problème de traduction. Traduire le **texte** d'un PDF structuré **détruit** figures/mise en page/explications visuelles. Deux couches :
1. **Ingestion** : doc → contenu structuré (texte + **figures extraites comme images** + tableaux + ordre de lecture) → **Docling** (IBM). À brancher dans l'app **Reader** (déjà OCR olmOCR/doctr).
2. **Compréhension multimodale** : un modèle qui VOIT texte + figures et restitue **directement dans la langue cible** → gemma4:12b (multilingue + vision). Avec un bon modèle multilingue → sortie native, **AUCUNE traduction** (`lang_routing` renvoie `direct`).
- **🔴 Garde-fou** : NE JAMAIS « traduire le texte d'entrée » d'un document structuré (préprocessing). `input_translate` = prompts COURTS + sorties texte finales, PAS l'ingestion de documents.
- **Placement (corrigé)** : la description/synthèse de documents scientifiques est **GÉNÉRIQUE** → sous-page/mode « document » du **Describer** (tout chercheur peut l'utiliser). **OpenScholar** (synthèse de littérature RAG multi-papiers + citations) = sous-page du Describer. **WAMA Lab** est réservé au **spécifique métier** (données expérimentales labo, oculométrie, trajectoires Lescot), PAS la description scientifique générique.
- Architecture cible : **Reader/Docling** (parse) → **modèle multimodal multilingue** (gemma4:12b) → **synthèse FR directe**. `synthese-doc` à évaluer.

#### L'app Translator — décisions de Fabien du 2026-10-16

> Après un premier essai parti de LibreTranslate (un serveur Flask : 8 dépendances épinglées, un
> conflit `numpy<2`, 11 manquantes) : *« On a déjà des outils de traduction intégrés dans WAMA,
> dans le commun. Ne peut-on pas réutiliser ça ? »*

- **Nom : Translator**, clé `translator` — comme les autres apps (Transcriber, Describer…), jamais
  `translate`. La jumelle `translate_01` est retirée (16/10).
- **Moteur : la brique commune**, mécanisme `translator` (`common/utils/translator.py`, déclaré le
  16/10) — modèle désigné par une CLÉ DE CATALOGUE (défaut `ollama:translategemma:12b`), cache,
  glossaire, découpage, `on_chunk`. LibreTranslate n'est plus le moteur : au mieux un second backend
  plus tard (`library:libretranslate`, validée et vendorisée le 16/10, reste au registre). Ce qui
  avait été décidé le 12/08 (« LibreTranslate = backend dédié ») est donc remplacé, pas oublié.
- **Deux modes, une app** :
  1. **fichier** (file d'attente) : un document déposé, traduit en tâche ; l'aperçu « pendant » montre
     le texte qui se traduit (`preview_utils.publish_partial_text`, appelé par `on_chunk`) — la face
     qu'ont déjà le Transcriber et le Describer ;
  2. **saisie « à la DeepL »** : la traduction s'affiche PENDANT la frappe, sans passer par la file —
     le côté instantané. ✅ **Bâtie COMMUNE et DÉCLARÉE le 16/10** (`45e2cac6`) : capacité d'app
     `instant_preview` + route `instant` du manifeste, d'où dérivent la vue générée, sa route et
     le trou de glu `instant_result(item)` ; brique `wama-instant.js` (délai de saisie, seule la
     dernière réponse s'affiche) — `CARD_DESIGN §11.11 D bis`, mécanisme `instant_result`. Toute
     app texte → texte rapide peut la déclarer.
- **⚠ Le garde-fou du 21/06 ci-dessus reste vrai et ne s'oppose pas à ceci** : il interdit de
  traduire un document structuré EN PRÉTRAITEMENT d'une compréhension. Ici la traduction est le
  LIVRABLE, et elle doit justement préserver la structure.

##### Documents (PDF, DOCX…) : garder la forme d'origine — chantier progressif 🔄 *(2026-11-10)*

Intention de Fabien : *« trouver petit à petit le moyen de conserver la mise en forme du document
d'origine tout en appliquant les traductions au texte, et aux contenus médias (graphes, images…).
Il y a tout ce qu'il faut ou presque dans WAMA. »* Conforme au 12/08 : un **pipeline** (extraction
des blocs → traduction segmentée → remise en forme → rendu), pas une app monolithique.

Ce qui EXISTE, vérifié dans le code le 16/10 :

| maillon | brique | état |
|---|---|---|
| découper un texte en sections, réécrire UNE section | `common/utils/document_sections.py` (`split_sections`, `patch_section`) | ✅ |
| DOCX / ODT / HTML / MD ↔ autres formats | `converter/backends/document_backend.py` (pandoc) | ✅ |
| HTML → PDF fidèle | `common/utils/html_render.py` (Chromium) | ✅ |
| séparer le FOND de la FORME, et appliquer une forme à un fond | Writer : process `write` / `layout`, port « Modèle de mise en page » (`reference_layout`, lu pour sa FORME) | ✅ |
| structure des tableaux d'un document | `common/backends/table_transformer_backend.py` (`extract_tables` : image + mots positionnés) | 🔄 brique et tests ; **aucun appelant** hors `reader/tests_table_transformer.py` (relu le 29/10 — la ligne disait ✅ « Reader ») : elle attend les mots POSITIONNÉS d'un OCR |
| texte d'une image (OCR), puis image rééditée | Reader (OCR) ; Imager (édition d'image, qwen-image-edit) | ✅ les deux apps, ✅ *2026-10-30* texte d'une figure traduit par OCR, effacement et texte posé (`72a4a9098`) ; ⏳ réédition par modèle d'image : voie non retenue à ce jour |
| parse structuré des PDF (blocs, figures, ordre de lecture) | Docling, prévu le 21/06 | ⏳ **absent du code** (aucun import) |

Deux voies, complémentaires :
1. **Traduire, puis ENVOYER VERS le Writer** — EXISTE (« Envoyer vers », `common/services/
   send_to.py` → import du Writer) : le texte traduit arrive en ENTRÉE PRINCIPALE du Writer
   (`reference_document`, le FOND) ; le document d'origine se pose comme « Modèle de mise en page »
   (`reference_layout`) dans la card du Writer, à la main — le geste envoie vers l'entrée
   principale, sans choix de port. ⏳ Seule extension possible, non décidée : choisir le port
   d'arrivée à l'envoi. Rien d'autre à construire ; reste à le vérifier sur un vrai document.
2. **Traduction en place** : traduire chaque section/bloc et le réécrire dans le document
   (`patch_section` pour le texte ; DOCX par pandoc ; PDF par HTML + Chromium) ; les figures par
   OCR → traduction → réédition d'image. Plus fidèle, plus long : à construire maillon par maillon,
   chaque maillon jugé sur un document réel.
   ✅ **Texte des documents, 2026-10-28** — sur la couche texte COMMUNE avec l'Anonymizer
   (`document_text`, `ROADMAP §16.4bis`), pas par pandoc ni Chromium : `translator.translate_document`
   traduit bloc par bloc et réécrit chaque bloc À SA PLACE, même format — DOCX par paragraphe (la
   mise en forme du premier morceau gardée, tableaux, en-têtes, notes), PDF à texte natif par bloc
   (`unit='block'` : texte retiré du cadre sans toucher au fond, aux images ni aux tracés, traduction
   posée dans le même cadre, taille d'origine réduite pour tenir), TXT/MD (UTF-8 si l'encodage
   d'origine ne porte pas la langue cible). ~~⏳ le juger sur de VRAIS documents (débord d'un texte
   plus long, gras d'un mot perdu)~~ → ✅ 29/10, plus bas (« La forme du PDF et du DOCX »).
   **Par la chaîne de génération, jamais dans la jumelle** (consigne de Fabien, 28/10 : *« on
   améliore la chaîne de génération d'applications, on ne corrige jamais une jumelle dans le
   code »*) : le manifeste du Translator déclare la spécialité au tirage
   (`options_resolution.specialization`) et sa sortie (document traduit, forme d'origine) ; le
   rôle `codegen` voit alors la brique de traduction (déclencheur `specialization`) et sait remplir
   aussi le trou `instant_result` (`--function`) ; `translator_01` régénérée (`substitute
   params+tasks`) : la glu du superviseur du 16/10, écrite à la main et non versionnée (elle
   relisait le document en texte brut et rendait un `.md`), est retirée. ✅ `instant_result` :
   glu du rôle (ILaaS, mistral-small-4-119b), juge vert, INJECTÉE (`app_sandbox glue`).
   🔴 **Le corps de la tâche n'a PAS convergé** : trois propositions du rôle refusées à la
   lecture. La 1ʳᵉ passait le juge avec 1 avertissement sur 5 défauts — d'où quatre contrôles
   ajoutés au juge (`run_codegen.controles`) : clés de `fields` construites dans une VARIABLE,
   attributs d'élément inventés (`item.options`), appels au contexte de tâche jugés sur
   `TaskContext` (`output_place` déballé en trois), NOMS importés absents d'un module réel
   (`ensure_text_file`). Les deux suivantes rendaient, en mode texte, `'output_file': None` (la
   traduction écrite nulle part) et `'source_document': None` (l'entrée remise à vide).
   ⚠ *Corrigé le 29/10 à la revérification* : ces défauts « de sens » se lisent dans le
   MANIFESTE — la sortie déclarée (`processing.backend_result.field`) et le champ d'entrée
   (`model_spec.item.input_field`). Le contrôle « sortie déclarée non écrite » existait, mais
   pour les seules glues de PROCESS (`process_checks`) ; `result_checks` en est le pendant pour une
   tâche à process unique (chaque retour écrit la sortie, aucun n'écrit l'entrée), rejoué rouge
   sur les deux sorties refusées, marquées `REJECTED`. Et l'option « saveur brique déclarée de
   `tasks_gen` » proposée la veille contredisait l'arbitrage du 18/08 (`ROUTE §S`, ③) : la glu
   d'une app se remplit par le rôle `codegen`, une glu ne se promeut en gabarit qu'en
   réapparaissant dans 2+ apps — le domaine document de l'Anonymizer (lire, passer par une
   brique, réécrire au même format) en sera peut-être la 2ᵉ occurrence. Les apps de zéro (Editor,
   Writer) ont convergé ainsi, par la matière et le juge (v1→v3, `ROUTE §10.5`) ; les jumelles des
   apps existantes portent un corps COMPOSÉ là où le manifeste route (saveurs fichier, texte,
   modèle) et un TROU ailleurs (de 1 à 11 par jumelle, mesuré le 29/10 ; seul `writer_01` n'en a
   plus) ; une glu validée (`APPLIED`) se ré-applique à la jumelle régénérée (`app_sandbox glue`).
   ✅ **Convergé le 29/10 par la chaîne, à la 6ᵉ proposition** (`…_2026-10-29_00-55.json`,
   APPLIED, injectée ; `translator_01` n'a plus de trou). Ce qui a fait converger, tout dans la
   chaîne : (1) le juge — `result_checks` (chaque retour écrit la sortie déclarée, aucun n'écrit
   l'entrée, le chemin absolu d'`output_place` n'est pas jeté), `draw_domain_checks` (le domaine
   de tirage est un `options_query` déclaré) ; (2) la matière — le CODE des propriétés de
   l'élément (`property_bodies` : `filename` rend `''`, pas `None`) ; (3) **la lecture des
   réglages et le tirage du modèle alignés sur les autres apps** (demande de Fabien, 29/10) : UNE
   source, `tasks_gen.settings_and_draw_lines`, que la saveur MODÈLE compose (rendu des 10 apps
   identique à HEAD) et que le rôle reçoit tel quel (`declared_settings_and_draw`), le juge
   exigeant de le retrouver instruction par instruction (`preamble_checks` — tâche à process
   unique : un process de pipeline ne lit que ce qu'il surveille). Et un défaut de traçabilité
   de tous les rôles : un RELAIS (ILaaS en panne → qwen3.8 local) écrivait sa sortie au nom du
   fournisseur demandé — `role_utils.write_output` porte désormais qui a répondu, la demande sous
   `requested`. ✅ Workers relancés, un document réel jugé par Fabien (29/10, PDF de 25 pages) :
   *« plutôt bien »*, mais polices, gras, tailles et tableaux différents.
   ✅ **La forme du PDF et du DOCX, 29/10 (même jour)**, trois paliers dans `document_text`, mesurés
   sur ce même article. **Avant** : 348 blocs réécrits en sans-serif (source en Times), **0** gras
   sur 124, 162 blocs sur 392 réduits sous 80 %, chaque tableau versé comme un paragraphe.
   (1) Chaque bloc garde le style qui y DOMINE (famille générique nommée par les polices de base
   de MuPDF, gras, italique, taille, couleur, interlignage, alignement lu sur ses lignes, sens
   d'écriture) ; le texte trop long s'agrandit dans la place LIBRE (dessous ; sur le côté que
   laisse l'alignement pour une seule rangée) avant de se réduire ; formules et blocs inchangés
   intouchés. (2) Un tableau (au moins deux rangées de lignes côte à côte — `find_tables`
   découpe mal un tableau d'article, trop peu de filets) se traduit cellule par cellule, dans sa
   colonne, alignement lu sur la colonne ; les chiffres ne sont jamais réécrits. (3) Balises
   `<tN>` (`markup=True`) : un passage en gras, en italique, en exposant garde SA mise en forme
   dans la traduction — DOCX compris, qui donnait au paragraphe entier celle de son premier
   morceau ; le traducteur n'en reçoit la consigne que si le texte en porte (cache d'un texte nu
   inchangé). **Après** (traduction factice 20 % plus longue, toutes pages) : Times gardé, 65
   blocs en gras, 23 blocs sous 80 %, taille médiane 1,00 ; une page réelle traduite par
   `translategemma:12b` garde ses balises 6 fois sur 6.
   ✅ **Les figures vectorielles, 29/10 (même jour)** — leurs étiquettes sont du vrai texte et se
   traduisaient, mais leur mise en forme sautait (Fabien). Mesuré sur la figure 1 : police sans
   empattement rendue en Times (les drapeaux du PDF déclaraient Roboto/Verdana « à empattement »),
   étiquettes de deux lignes traduites mot à mot (« Convolutionnelle. / Couches »), point final
   ajouté par le modèle, lettre d'axe avalée par un titre, et « R » seul rendu en paragraphe.
   `pymupdf-layout` installée par la route (`no_deps` : elle déclare `onnxruntime`, qui masquerait
   `onnxruntime-gpu` ; ses sessions tournent sur le processeur, mesuré, ~0,3 s par page) : ses
   zones `picture` disent qu'un bloc est une FIGURE, où ses lignes se lisent en ÉTIQUETTES (deux
   lignes empilées en vis-à-vis = une étiquette). Famille lue sur le NOM de la police avant ses
   drapeaux ; une étiquette de plusieurs rangées garde sa largeur (elle se replie comme
   l'original), une rangée seule essaie aussi les deux côtés, un texte vertical s'allonge dans son
   sens d'écriture ; le traducteur retire un point final que la source n'avait pas, n'envoie pas
   un passage de moins de deux lettres, et garde l'original d'un passage court rendu en pavé.
   ✅ *(relevé du 2026-12-26 : livré les 29 et 30/10 (`72a4a9098`) ; reste à juger sur un vrai scan.)*
   Restent : les figures EN IMAGE et le PDF scanné — étape PRÉALABLE d'OCR du Translator
   (décision de Fabien, 29/10 : le chaînage Reader → Translator reste, l'étape préalable évite à
   l'utilisateur de chaîner), par le pipeline commun (`ROUTE §10.6`, `ProcessSpec` avec `applies`
   = « pas de couche texte », sur le patron d'`output_process`), un contrat OCR « avec positions »
   (docTR d'abord), et la même couche dans `document_text` — qui donnerait aussi au Reader la
   forme d'un PDF scanné. *Relu dans le code le 29/10* : le contrat OCR ne rend que du texte
   (`ocr_base.OCRBackend.run -> str`) et docTR jette sa géométrie à l'assemblage
   (`doctr_backend._extract_text`) ; le patron à suivre existe — un drapeau du moteur dans le
   vocabulaire commun plus une méthode réservée à qui le déclare, comme `supports_score_planning`
   / `plan_score` (le process `plan` du composer, `composer/function_specs.py`) ou
   `supports_timestamps` côté transcription ; la forme rendue est celle que `document_text` lit
   déjà (lignes et boîtes en points de page), dont se tirent les mots qu'attend `extract_tables` ;
   le test « couche texte ? » existe au Reader seul (`reader/tasks._try_direct_extraction`, par
   document) et passe au commun, par page, à son 2ᵉ usage ; l'effacement sous une ligne scannée
   est `apply_redactions(images=PDF_REDACT_IMAGE_PIXELS)`.
   ✅ **Contrat livré le 29/10** : `supports_text_positions` (contrat commun + vocabulaire) et
   `OCRBackend.read_lines` — pages → LIGNES et mots avec leur boîte, en points pour un PDF, en
   pixels pour une image ; méthode concrète (le contrat garde une seule méthode de travail). docTR
   le porte (sa géométrie n'est plus jetée ; `DOCTR_CACHE_DIR` n'est plus reposé par le backend).
   Mesuré sur un scan à 150 dpi de deux pages de l'article de Fabien, lignes natives pour vérité :
   44/46 et 54/57 lignes retrouvées (boîtes à IoU ≥ 0,5, médiane 0,72-0,75), texte identique en
   médiane, 54 s pour les deux pages, chargement du modèle compris. Des lignes et non des blocs : le
   regroupement de docTR (`resolve_blocks`) mêlait deux paragraphes dans 3 blocs sur 9 et 4 sur 8
   — réunir les lignes en paragraphes revient à `document_text`, mesuré contre les blocs natifs.
   ✅ **La page scannée, 29/10 (même jour)** — `document_text` : `pages_without_text` (le test
   COMMUN, par page : moins de 20 caractères et une image, ou des tracés sans aucun caractère — le
   Reader l'appelle désormais, un PDF natif portant une annexe scannée part à l'OCR au lieu de la
   perdre), `read_pages_without_text(path, read_lines)` (seules ces pages, par la méthode d'un
   moteur passée en argument), et `ocr=` à `read_segments` / `write_replacements` : les lignes de
   l'OCR deviennent des passages comme les autres (même style, même pose, même alignement),
   réunies en paragraphes par le geste des étiquettes de figure, généralisé (`_stack`, seuils
   mesurés contre les blocs natifs : 47 passages purs sur 57, 45 paragraphes sur 51 d'un tenant),
   UN style par paragraphe (taille = 0,725 × la hauteur de boîte, médiane de 204 lignes ; encre
   prélevée au scan), pixels du scan EFFACÉS sous le texte réécrit (`PDF_REDACT_IMAGE_PIXELS` — un
   cadre blanc posé dessus laisserait l'ancien texte dans l'image : une fuite pour l'Anonymizer).
   Jugé à l'écran sur le scan de quatre pages de l'article. Limites : la police est celle par
   défaut (un scan ne la dit pas) ; le texte ne s'étend pas dans la place voisine (rien ne la dit
   libre : l'analyse de mise en page ne voit aucune figure sur un scan, mesuré) ; un intertitre
   collé à son paragraphe lui reste réuni.
   ✅ **L'étape préalable du Translator, 30/10** (décisions de Fabien du 29/10 : *« un pré-process
   optionnel passe par un geste utilisateur, un switch »* ; *« le switch s'adapte à l'entrée,
   comme les filtrages bidirectionnels, avec un message sous le switch »*). Deux mécanismes
   ÉTENDUS, aucun nouveau : la sonde commune (`media_probe`) mesure les pages sans couche texte
   d'un PDF (attributs de la nature `document`) ; `Param.default_from` (né le 04/10 pour la durée
   du composer) gagne un vocabulaire de propriétés (`media_probe.INPUT_PROPERTIES` : `duration`,
   `needs_ocr`), une case cochée ou décochée et une NOTE sous le réglage — lu par la card (sonde
   `api_media_probe`, fichier désigné OU téléversé) et à la NAISSANCE d'un élément
   (`new_element_settings(inputs=…)` : défauts ← préférences ← proposition de l'entrée ←
   posté). Translator, par la chaîne : manifestes (interrupteur `ocr_scanned_pages`, pipeline
   `ocr` optionnel → `translate`, patron du prétraitement du transcriber), brique
   `common/services/ocr_process` (patron d'`output_process`), jumelle régénérée (`models`,
   `params`, `function_specs`, `tasks`, `views`, gabarits ; 1 élément et 1 lot gardés, écart
   additif). La glu de l'OCR est RENDUE par le générateur : trois propositions du rôle `codegen`
   recopiaient ou inventaient la brique — d'où la déclaration des PROCESS COMMUNS
   (`pipeline_decl.COMMON_PROCESSES`, la « Sortie » et l'OCR, à leur 2ᵉ occurrence, `ROUTE §S`
   ③), lue par les deux générateurs à la place d'une exception par clé. La glu de traduction
   vient du rôle (Albert `gpt-oss-120b`, 0 avertissement, relue) ; la chaîne y a gagné deux
   déclencheurs (`needs_ocr` → `read_ocr_file`, `during_preview` → `publish_partial_text`) et
   un juge moins aveugle (un champ lu par `brique(item, 'champ')` est lu).
   ✅ *(relevé du 2026-12-26 : porté aux dix apps le 30/10 (`5a8c17835`).)* Reste, chez Portage Apps
   (accord du 30/10) : porter `inputs=` aux naissances des dix apps
   d'origine et à leurs appelants (outils `add_to_*`) — aujourd'hui seuls le composer (durée, lue
   côté client) et le Translator déclarent `default_from`. Et à juger sur un VRAI scan, workers
   relancés.
   ✅ *Relevé du 2026-11-10* : porté le 30/10 (`5a8c17835`) ; `default_from` déclaré aussi par l'anonymizer (`needs_ocr`) et le reader (`has_staves`). ⏳ À juger sur un vrai scan.
   ✅ **Les deux restes du 29/10, soldés le 30/10.** (1) **Deux passages balisés PERMUTÉS** par la
   traduction (DOCX ; le PDF donnait déjà à chaque passage le style de SA balise, quelle que soit
   sa place) : le second rejoignait le morceau d'avant et perdait sa mise en forme — il reçoit
   désormais un CLONE du morceau d'origine de sa mise en forme (`_cloned_after` : propriétés et un
   nœud de texte, ni tabulation ni saut de ligne recopiés). (2) **Le texte des images BITMAP d'une
   page native** (une figure exportée en PNG) : la même voie que la page scannée, bornée à
   l'image — `read_figure_text` lit les pixels de l'IMAGE (jamais la page rendue, qui porterait le
   texte natif posé dessus ; une ligne qui recouvre du texte natif est écartée), en un seul appel
   au moteur ; ses lignes passent en `ocr=` (`figure_lines`), effacées dans l'image et réécrites à
   leur place. Mesuré sur la figure 1 de l'article de Fabien rendue en bitmap : l'OCR lit aussi le
   DESSIN (pointillés en « I », courbes en « O 00 C », « LL », « % ») avec une confiance aussi haute
   que le texte — les étiquettes se reconstruisent donc par les MOTS (`_figure_labels` : un
   caractère isolé écarté, coupure aux grands écarts, un mot de trois lettres exigé — ou de deux
   lu à 0,9) et ne s'empilent que CENTRÉES (« Convolutional / Layers ») ; 16 étiquettes réelles
   gardées, plus aucun bruit réécrit. La sonde compte les images (attribut `raster_figures`) :
   l'interrupteur reste décoché pour un PDF natif (une photo n'a pas de texte) et sa note le dit ;
   libellé « OCR des scans et des images ». La réédition par un modèle d'image
   (`qwen-image-edit`, tableau ci-dessus) reste une voie possible, non retenue ici : l'effacement
   + texte posé ne redessine pas la figure.

##### Naissance du Translator au bac à sable — 2026-10-16 (soir) 🔄

- **Brouillon** rédigé par le rôle `app` de wama-dev-ai (local, qwen3.8 ; `--like synthesizer
  --requires model:ollama:translategemma:12b`), trois essais. Deux défauts du RÔLE réparés en route :
  la génération à blanc ne jouait qu'en l'absence de faute de forme (un brouillon sans `processing`
  ne rapportait qu'une faute) ; et le modèle refermait `body` après `params`, posant `processing`,
  `models`, `inspector`, `access`, `studio` À LA RACINE — l'enveloppe les remet dans le corps et le
  dit (`run_app_manifest.enforce_envelope`, vocabulaire fermé `APP_FACETS`).
- **Corrections du superviseur**, chacune pour une raison vérifiée — le brouillon validé est
  `manifests/app_drafts/translator.json` : monde `media` (comme synthesizer/reader/writer) ; route
  `instant` en DOUBLE dans `extra_routes` retirée ; `prompts.targets` retiré (le pipeline de prompts
  traduirait ou enrichirait le texte AVANT de le traduire) ; la saisie déclarée en RÉGLAGE `prompt`,
  comme la consigne du Writer — c'est ce qui lui donne sa colonne, le port seul n'en crée aucune
  (mesuré : anonymizer, avatarizer et synthesizer ont un port `prompt` SANS colonne, donc pas de
  règle de gabarit « un port de consigne = une colonne ») ; sélecteur `options_query: {model_type:
  llm}` — translategemma est rangé `text-generation` + `specialisation: translation`, la requête
  `task: translation` ne trouvait rien et le repli servait… les modèles de l'imager.
  → *2026-12-20 : la traduction EST une tâche (`ModelTask.TRANSLATION`, principale de translategemma,
  secondaire de tout modèle de conversation) ; le select du Translator se déclare
  `options_query: {task: translation}` et trouve translategemma par elle (`WAMA_QUALITE §10.13`).*
- **Né** : `translator_01` (`app_sandbox create --from-manifest`, smoke de file habitée vert). Glu
  écrite par le superviseur sur les briques : `TranslatorService` (modèle tiré par
  `resolve_model_choice(..., specialisation='translation')` → translategemma), lecture du document
  par `reference_comprehension.read_document_text`, aperçu par `publish_partial_text`. Essayé pour
  de vrai : saisie (1,7 s, 0,05 s en cache) ; `.md` traduit en gardant titres et paragraphes, le
  terme du glossaire préservé. ⚠ La glu vit dans le bac à sable (non versionné) : la promotion reste
  un geste humain.
- **Brique `translator` corrigée** : « de « auto » vers « en » » rendait le texte INCHANGÉ. Les
  langues se nomment par code ISO 639-1 et une source inconnue se fait détecter — mesuré 9/9 puis
  16/16 (la forme « vers « en » » seule : 4 ratés sur 9) ; `PROMPT_VERSION` entre dans la clé de
  cache, pour qu'une consigne corrigée ne resserve pas 30 jours les traductions fausses.
- **Revérification du même jour** : la capacité, écrite `has_instant_result`, prend le nom que la
  spec réservait (`instant_preview`) ; les langues du brouillon, recopiées par le rôle en 13
  entrées, sont projetées du vocabulaire commun `common/tts/constants.LANGUAGE_CHOICES` (15).
  ⏳ Manque de mécanisme : un schéma d'app NÉE D'UN MANIFESTE ne porte que des choix LITTÉRAUX
  (une app réelle les dérive de son modèle, `derive_from_model`) — rien ne lui fait lire un
  vocabulaire déclaré ; la liste se re-projette donc à la main si le vocabulaire bouge.
- 🔴 **BLOQUANT, mesuré au smoke du 2026-10-17 après relance** : la route `instant` traduit, mais
  la page `/translator_01/` n'a NI saisie NI zone instantanée. `views_gen.prompt_entry` ne connaît
  que deux formes d'entrée (attache = consigne sans port de travail ; sinon dépôt), et la forme
  MIXTE (l'un OU l'autre crée un élément, celle du synthesizer) n'est déclarée nulle part — les dix
  pages réelles l'écrivent à la main. Même trou que `tests_codegen_templates`
  (`test_a_prompt_first_app_with_optional_cover_ports_stays_in_attach_mode`, en `expectedFailure`
  depuis le 03/10). Un critère par `modes.domains` a été essayé puis RETIRÉ : les domaines parlent
  le vocabulaire des slots, pas celui des ports (pansement). **Transmis le 2026-10-17 à la session
  « Portage apps media »** (décision de Fabien : c'est du portage) — la déclaration (par port « suffit
  à créer », `required`, ou capacité d'app) reste à soumettre à Fabien.
  ✅ **Tranché le 2026-10-18 (« par port »), câblé le 2026-10-19** : l'obligation déjà déclarée par
  port (`required`, `one_of`) voyage dans la facette `ports`, et la forme se déduit
  (`app_registry.entry_form`, domicile `CARD_DESIGN §11.11`). Le brouillon du Translator déclare la
  capacité du synthesizer, `has_text_file_input` (le texte saisi OU un fichier texte — projetée au
  manifeste le même jour) : sa card est MIXTE.
  ↳ *(relevé du 2026-12-26 : plus bloquant, forme « par port » tranchée le 18/10 et câblée le 19/10.)*
- ⏳ Reste : juger l'app à l'usage ; vérifier « Envoyer vers » le Writer sur un vrai document
  (voie 1 ci-dessus).

---

## 11. Déploiement — Migration vers serveur Linux dédié

> Détail DÉPLACÉ (2026-07-25, plan doc B9-§11) : la référence unique est
> **`INFRA_WSL_VS_WINDOWS.md` § « Implications pour le passage en prod full-Linux »** (systemd,
> chemins `/mnt/d` en dur, `OLLAMA_HOST`, secrets ✅ 2026-07-23). Plan serveur : `memory/
> project_deployment_roadmap.md`. Jalon macro : Apache Windows → Nginx Linux, LiteLLM orchestrateur.

## 12. Décisions actées

| Décision | Date | Raison |
|----------|------|--------|
| wama-analysis abandonné | 2026-04-07 | Code analysis + wama-dev-ai plus efficaces pour inventaire features et tests |
| gemini-3-flash-preview non intégré | 2026-04-07 | Modèle cloud (`:cloud` tag Ollama) — incompatible principe local-first |
| llava:34b supprimé d'Ollama | 2026-04-07 | Aucun usage production WAMA (dépendait de wama-analysis) |
| llama3.2-vision:11b supprimé d'Ollama | 2026-04-07 | Aucun usage production WAMA |
| gemma3:4b supprimé d'Ollama | 2026-04-07 | Remplacé par gemma4:e4b |
| LTX-Video (ancien) supprimé — 26.5GB | 2026-04-07 | Remplacé par LTX-Video-0.9.8-13B-distilled |
| amazing-logos-v2 supprimé — 3.6GB | 2026-04-07 | Obsolète SD1.5 2023, remplacé par FLUX LoRA Logo |
| LogoRedmond supprimé — 0.16GB | 2026-04-07 | Obsolète SDXL 2023, remplacé par FLUX LoRA Logo |

---

## 13. Backlog non priorisé

- **Anonymizer** : import dossier récursif avec détection récursive ✅ *(relevé le 2026-10-31 : la
  card d'entrée commune v4 porte le champ de dossier, `anonymizer/templates/anonymizer/index.html:380`
  `folder_input_id='anonFolderInput'` → `common/_new_item_card_v4.html:207` `webkitdirectory` ; critère
  mesuré `recursive_import`)*
- **Synthesizer** : ETA par item + ETA global batch ✅ (ETA commune par card et par lot, `d385442b`, 16/10)
- **Reader** : export batch PDF résultats OCR ✅ *relevé du 2026-11-10 : export au format demandé par la fabrique commune, PDF compris.*
- **Imager** : galerie des générations passées par utilisateur
- **Model Manager** : UI affichage VRAM temps réel multi-GPU
- **AI assistant WAMA** : historique conversations par utilisateur (dépend RAG §8c) — 🔄 store
  persisté par utilisateur (`Conversation`, `a48ead95`, 21/08) ; la liste des fils dans l'UI reste ✅
  *(relevé du 2026-12-26 : livrée le 04/12 (liste, reprise, renommage), même fil sur Discord le 06/12
  (`21b2e2bd0`), page « Mes discussions » le 23/12 (`18d639f44`), voir §19.5.)*
- **Accounts** : 2FA optionnel
- **wama-dev-ai** : ajout outil `web_fetch(url)` pour veille modèles sans cron séparé
- **Describer** : intégration `Llama-3.1_OpenScholar-8B` — à benchmarker vs Qwen3.5:9b sur corpus Lescot avant décision
- **RAG** : connecteur Isidore API (SHS francophones) comme source d'enrichissement secondaire (§8c Phase 2+)
- **Composer / lecture MIDI d'une partition** : comparer à l'oreille GeneralUser GS et MuseScore General
  sur de vraies partitions, n'en retirer une que si l'autre l'emporte nettement ; à part, **de meilleures
  librairies et instruments virtuels**, rien d'ouvert (Fabien, 2026-11-09 — `PROSPECTION_PIPELINE.md
  §Session du 2026-11-08`) ; l'outil d'assistant de l'export WAV attend ce verdict
  (`midi_render.abc_to_midi` est prêt, 2026-11-10)

---

## 14. Couche MÉTADONNÉES d'app — la fondation transverse (PRIORITÉ stratégique)

> Insight clé (2026-06-17) : **5 chantiers majeurs consomment la MÊME métadonnée d'app.**
> La formaliser est le levier à plus fort impact ; tout le reste en découle.

Chaque app WAMA expose, en source unique :
- **Tool API** (`tool_api`, FAIT — 36 outils ; 86 au 2026-10-26, 127 au 2026-11-10, fait `WAMA:FAITS(outils)`) ;
- **Capacités modèles** (cloning, langues, modalités, aptitude par tâche, VRAM) — cf. §5b ;
- **Schéma de paramètres** (`params.py` / `WamaParams`, amorcé Transcriber ; ✅ les 10 apps et
  l'assistant au 2026-10-26) ;
- **Capacités d'app** (`has_realtime`, `has_edit_page`, **types d'ENTRÉE/SORTIE + formats**) ;

Consommée par : **(1) UI** (modale/volet + filtrage voix/langues), **(2) Agent IA** (mode C
hybride : pilotage + choix outil/modèle par tâche), **(3) Méta-app pipeline** (§15), **(4)
orchestrateur de modèles** (§5b/§8d), **(5) génération/scaffold d'apps**.
→ **Règle de migration** : migrer une app = solidifier sa métadonnée (params + capacités +
I/O typés + tool API), pas seulement déplacer du HTML. À faire AVANT de migrer en masse.
Mode visé = **C (hybride chat ↔ UI synchronisés)**.

## 15. Méta-app « Pipeline » → livrée = **Studio**

> ✅ **LIVRÉE sous le nom STUDIO** (`wama/studio`, app dédiée) — la réalisation dépasse la
> spec d'origine (2026-06-17) : canvas nœuds-app métadonnée-driven, ports typés, persistance
> (`StudioPipeline`), **exécution réelle V1** (moteur Celery topologique via `tool_api`),
> cards d'entrée/sortie ↔ médiathèque, animation de flux. État vivant : `PROJECT_STATUS §15/§37`.
>
> Divergence assumée vs spec : le canvas est finalement **vanilla JS + SVG** (vérifié
> 2026-07-20 : aucune lib React Flow/Rete/LiteGraph), pas de réutilisation de lib node-graph.
> Restes ouverts (renvoi corrigé le 2026-11-10 : `docs/construction/mondes/STUDIO_VISION.md`, « Prochaines marches techniques ») : runners restants, sorties → dossier studio,
> appliquer une chaîne à une file (batch), entrée « contexte » (gatée RAG §8c).
> *Précisé le 2026-09-15 → `WAMA_APP_GENERATION_ROUTE.md §10.6`* : les nœuds ne sont plus seulement
> des « nœuds-app » (fonctions et source `dataset_input` depuis le 09-09, type `pipeline` prévu) ;
> « appliquer une chaîne à une file » devient **charger un pipeline dans une card de file** (card =
> instance de pipeline) ; restes ajoutés : catalogue renommé « Catalogue » en sections repliables,
> pipelines sauvegardés visibles au catalogue, glisser-déposer (§10.6 point 5.4) — ✅ livrés le
> 2026-10-03 (`ccf93023`), ajout au seul glisser-déposer le 07/10 (`a8c54b6a`).
> Spec d'origine archivée : `docs/construction/archive/ROADMAP_ARCHIVE_2026-07-20.md`.
> *Relevé du 2026-11-10* : ✅ runners (10 apps, `GENERIC_APPS`) ; ✅ lot côté Studio (`2e73ca7d0`).

## 16. Grappe IA de DEV + orchestrateur cloud/local (chantier infra — à cadrer)

> Vision : multi-agents dev (Claude Code + Codex UGE + Headroom) côté DEV ; orchestrateur de
> modèles cloud/local côté PROD pour l'AI-Assistant. Analyse externe reçue 2026-06-17.

**Décisions actées :**
- **Réutiliser, ne pas réécrire** : LiteLLM (routeur modèles, déjà §8d), MCP (exposer
  `tool_api` existant — PAS un protocole maison), Headroom (compression tokens, dev), cron/
  tâche planifiée (pas de scheduler maison). N'introduire LangGraph/CrewAI que si réel besoin.
- **3 couches, dépendance unidirectionnelle** : Dev Cluster (PC dev, moi seul) → lit/teste →
  Core AI prod (routeur+RAG+MCP+prefs) → apps. La prod ne connaît jamais le dev.
- **Plein local par défaut**, mixte cloud opt-in (consentement 1ère connexion, modifiable).
  L'orchestrateur = **extension de `model_selector`** (ajouter pool cloud + politique
  local/mixte + état VRAM live), pas un nouveau module.

**Corrections vs l'analyse externe (critique) :**
- **Sécurité MCP** : outils dev/admin (`run_tests`, `open_branch`…) dans un serveur MCP
  **séparé/process distinct**, JAMAIS chargés dans le process prod (défense en profondeur >
  simple scope de jeton).
- **Headroom ≠ filtre de confidentialité** : compression LOSSY (OK pour logs/dev). La privacy
  avant cloud = **Anonymizer** (déterministe), pas Headroom. Ne pas confondre les deux.
- **Sous-exploite l'existant WAMA** : `tool_api`=MCP-ready, `AIModel`=registre (105 entrées au 17/06 ; 354 manifestes `model` exportés au 2026-10-26, borne basse),
  `model_selector`=couche policy, RAG §8c, LiteLLM §8d déjà planifiés → **bridger**, pas rebâtir.
- **« 100+ modèles »** trompeur : ~10-15 modèles CORE réellement actifs (le reste = variantes
  YOLO/Ollama). Veille ciblée sur les core, pas sur 100+.
- **Concurrence (3 modèles + juge)** : gaspille les quotas → préférer **spécialisation** par
  type de tâche (Codex = implémentation bornée, Claude = archi/intégration).
- **Conventions** : `WAMA_APP_CONVENTIONS.md` existe déjà → l'étendre (PAS de nouveau fichier).

### 16.1 Auto-maintenance Ollama — détection vs prospection (décidé 2026-06-18)

> Ollama = bon pilote (pull sans risque de deps, déjà dans le catalogue `AIModel`).
> **« Automatisée » = détection + rapport ; JAMAIS l'action (pull/replace).**

| Couche | Quoi | LLM ? | Action |
|--------|------|-------|--------|
| **Détection** (faire en 1er) | tâche Beat : `ollama list` + registre Ollama → flag « MAJ dispo » sur les AIModel ollama (digest/tag plus récent) | ❌ déterministe | rapport, jamais auto-pull |
| **Prospection** (plus tard, wama-dev-ai fiabilisé) | recherche de modèles notables (coder, embedding FR, traduction) → **rapport CITÉ** + entrées catalogue `recommended` (non téléchargées) | ✅ guardé (cite ses sources) | admin relit + `ollama pull` |

- Réutilise l'existant : `AIModel` (registre), Celery Beat (planif), flag `recommended` (§5b).
- **Hallucinations** : la prospection LLM ne s'auto-applique JAMAIS (cf. deepseek-coder qui hallucinait). Propose-cite-tu-valides.
- **Quick-win qualité indépendant** : tester un embedding **multilingue** (`bge-m3` / `qwen3-embedding`) pour le RAG FR (Lescot) — `nomic`/`mxbai` sont anglo-centrés. Garder les anciens en comparaison.
- Les comparatifs coder (qwen3.x, gemma4…) reçus = **invérifiables/datés → tester soi-même**, ne rien basculer à l'aveugle.

### 16.2 Outils tiers évalués (scope WAMA, 2026-06-18)

> Principe : WAMA est un PRODUIT (apps + assistant + catalogue + Anonymizer). Ne prendre que
> ce qui comble un VRAI trou ; rejeter ce qui duplique/fragmente le cœur de WAMA.

- ✅ **Adoptés/alignés** : LiteLLM (§8d, routeur LLM), pgvector (RAG dans Postgres existant), Headroom (dev), **Presidio** (✅ adopté le 2026-10-28 : `manifests/libraries/presidio-analyzer.json` / `presidio-anonymizer.json`, brique `wama/common/privacy/`, porte avant un modèle distant — `§16.4bis` ; déplacé ici le 2026-10-31).
- 🟡 **À évaluer (gaps réels)** : ~~Presidio (PII **texte** avant cloud — complète l'Anonymizer média)~~ *(adopté, ci-dessus)* ; Docling (parsing PDF layout pour ingestion RAG) ; Langfuse (observabilité LLM, quand l'orchestrateur grossit) ; Kilo Code / Claude Code Router (économie de quota dev : router le routinier vers Codex-UGE/Ollama ; Kilo = plugin JetBrains/PyCharm).
- ❌ **Rejetés (dupliquent/fragmentent ou sur-ingénierie)** : Bifrost (LiteLLM couvre) ; LocalAI/BentoML/Triton (les apps WAMA + microservice TTS + Celery SONT la couche de service) ; Open WebUI/LibreChat (WAMA a déjà son assistant tool_api — adoption = perte d'intégration) ; MLflow — ⚠ **PRÉCISÉ le 2026-08-25 (Fabien), voir `WAMA_APPRENTISSAGE.md §4`. Le rejet TIENT et n'est pas amendé** : c'est un rejet **d'intégration / de réutilisation dans WAMA** (`AIModel` reste le registre unique de ce que WAMA sait exécuter ; **MLflow Projects** duplique les manifestes `pipeline` + le chaînage studio). Ce qu'il ne disait pas, faute d'objet à l'époque, c'est la **complémentarité** : le monde Data introduit des modèles **appris**, donc des runs d'entraînement à tracer — hors WAMA. D'où un **connecteur unidirectionnel en un seul point** (run MLflow terminé → manifeste `model` avec `trained_from` + `mlflow_run_uri` → `ingest()`). Complémentarité ≠ adoption ; LM Studio (Ollama couvre) ; MemPalace (Headroom fait la mémoire agents) ; Label Studio (pas d'annotation) ; OpenClaw/ollama-mcp (niche).
- **3 vrais gains** : pgvector (RAG), Presidio (privacy texte), CCR/Kilo (quota dev).

#### Précisions vérifiées (2026-06-18)
- **Cadre conceptuel** : les 100+ modèles WAMA (Detector/Anonymizer/…) ne sont **PAS** des fournisseurs interchangeables pour une même tâche (logique LiteLLM) — c'est **ton pipeline métier**. Le besoin n'est donc pas « LiteLLM pour le non-LLM » (routage entre concurrents) mais soit (a) **exposition standardisée** de tes propres modèles, soit (b) **routage local/cloud par tâche** pour les modèles non-LLM. → à trancher (§16.3).
- **LocalAI** (candidat sérieux) : ajouts 2026 = **reconnaissance faciale + liveness/antispoofing** (avr. 2026) et **détection objets vocabulaire ouvert** (`locate-anything.cpp`, juin 2026) → touche **directement Anonymizer/Detector**, pas que Whisper/SD/Llava. Premier pas peu coûteux : LocalAI en Docker derrière **Transcriber seul** (Whisper mature) et comparer maintenance+qualité vs l'intégration actuelle. Les modèles propres au Lescot (trajectoires, oculométrie, comportements) resteront du **code maison** quel que soit l'outil.
- **Bifrost** : dépôt exact = **maximhq/bifrost** (Go, ~11 µs overhead @5000 req/s). Son « multimodal » = transmet payloads image/audio aux **endpoints LLM** des fournisseurs — **ne fait pas tourner** Whisper/SD lui-même. = alternative à LiteLLM (même problème), pas une réponse au besoin non-LLM.
- **BentoML ⊃ Triton** : BentoML sait utiliser Triton comme moteur (`bentoml.triton.Runner`) → l'adopter ne ferme pas la porte à Triton. Triton seulement quand contention GPU multi-utilisateurs **prouvée** (config.pbtxt/ONNX/TensorRT = complexité d'exploitation).
- **Open WebUI vs LibreChat** : Open WebUI a changé de licence en 2025 (branding imposé >50 users/30 j) → **friction** avec « WAMA open source/gratuite ». **LibreChat = MIT pur**. Donc : WAMA garde son assistant (tool_api) ; SI un jour une UI chat prête-à-l'emploi est voulue → **LibreChat**, pas Open WebUI.
- **AnythingLLM** (Mintplex Labs, MIT, Node.js/React, v1.11.2 — relevé le 2026-09-30 sur sa doc publique, **code non lu**) : ❌ **rejeté comme composant ET comme UI**, même motif que LibreChat — chat + RAG + agents qui doublent l'assistant commun, `wama/common/memory/` (pgvector) et reader/transcriber ; ses espaces de travail + rôles admin/manager/user seraient un **second modèle de portée** à côté d'`OrgUnit`/`Project` (`WAMA_MEMORY §2`) ; télémétrie PostHog **active par défaut**. ✅ **Compatible comme CLIENT de WAMA, sans rien écrire** : son client MCP ne charge que les *outils* (ni resources, ni prompts, ni sampling) — exactement ce qu'expose `common/services/mcp_server.py:213,221` (transport accepté non vérifié). Idée retenue : la présélection des outils par requête → `WAMA_HARNESS` écart 3. ⚠ Écartée après examen avec Fabien : son « espace de travail » (sac de documents) **n'ajoute rien** — la sélection par niveau (`recall(rag_niveaux=…)`) couvre le choix du périmètre, et lire UN document entier passe déjà par `get_item_detail` (`wama/tool_api.py:3055`) ; ce n'est pas du RAG.
- **CCR / Kilo — alerte facturation** : « BYOK / zero markup » = paiement **au token** (pas l'abo Pro fixe). Vérifier l'auth Anthropic (clé API facturée vs passthrough abonnement) **avant** de migrer. Sinon : Claude Code pour Claude, CCR/Kilo réservés à Codex-UGE / locaux gratuits. Kilo = plugin **JetBrains** ; OpenClaw (agent planifié Slack/…) + revue PR = les briques « à construire » existent en produit → tester sur une tâche de veille secondaire avant d'arbitrer maison vs produit.
- **ollama-mcp** : préférer le fork **hyzhak/ollama-mcp-server** (NightTrek peu actif). N'a de sens que pour laisser Claude déléguer une sous-tâche à un modèle local **en pleine session** ; sinon un seul chemin vers Ollama.
- **LM Studio** : redondant avec Ollama pour le service ; à garder comme **bac à sable** d'exploration manuelle, pas comme composant servi.
- **MemPalace** : promesses contestées publiquement (« +34 % recall » = filtrage métadonnées classique ; « 30x sans perte » = ~12 % de perte de récupération mesurée). = **confort** (mémoire inter-sessions), pas brique critique ; Headroom couvre déjà ce besoin.

#### llmfit — confrontation au banc de modèles (2026-09-14, demande de Fabien)
> `github.com/AlexsJones/llmfit`, Rust MIT, binaire seul (le paquet PyPI n'embarque que le
> binaire). Adéquation matériel↔LLM : fit mémoire par taux de remplissage (60/85/98 %),
> estimation tok/s par bande passante (`bandwidth / taille × 0,55`), banc réel Ollama (3 passes,
> `num_predict` 300, temps natifs `eval_duration`), **provenance de chaque chiffre**
> (`measured_local > measured_community > calibrated > estimated`), rubrique qualité par rôle
> (YAML de regex, score 0-10) et partage communautaire par PR GitHub.
- ❌ **Non intégré** — redondant ou incompatible : fit mémoire (le curseur continu de
  `model_selector` + le gouverneur font mieux qu'un verdict à 4 crans) ; qualité par famille
  curée (WAMA a un banc tiers MESURÉ, `benchmark_sync`) ; catalogue scrappé HF (`AIModel` +
  prospection) ; **composite qualité×vitesse `(q×2 + tps/3)/3`** — contraire à « jamais deux
  échelles mélangées » et à « le rang, pas le score » ; partage par PR (dépôt public, labo).
- ✅ **Trou 1 comblé le jour même** : WAMA ne mesurait AUCUN débit LLM — `ModelRuntimeStat`
  portait une unité `token` a priori (0,03 s/jeton) et zéro enregistrement, aucune app LLM
  n'appelant `record_run`. → protocole `text-generation` dans `bench.py` (`_bench_generation`,
  repris du geste llmfit : chauffe + N passes, temps natifs Ollama, saturation au plafond),
  qui **persiste des durées** dans la boucle d'ETA existante, jamais une qualité ; respecte
  `WAMA_GPU_SAFE_MODE` (jumeau du triage VLM et du describer). Commande :
  `manage.py bench --task text-generation --media prompt.txt --models <un seul>`.
  ⚠ **Aucune mesure réelle prise par Claude** : le protocole charge un LLM sur l'Ollama hôte,
  la rampe qui tue l'hôte (règle du 31/08). Première passe = Fabien, un modèle à la fois.
  Au passage : `_bench_description` (légendage) lisait un dict comme une chaîne → chaque
  modèle sortait « en erreur » depuis sa création ; corrigé, testé.
- ✅ **Trou 2 — FAIT le 14/09 au soir par l'instance gouverneur** (`PROJECT_STATUS §PALIER
  2026-09-14 « GOUVERNEUR : la VRAM MESURÉE rendue au catalogue »`, GO Fabien, champ MESURÉ
  SÉPARÉ) : `_wrap_load` consigne une mesure fraîche au gouverneur (`record_measured_vram`), une
  tâche beat (600 s) l'écrit dans `extra_info['vram_measured']` = {last_gb, max_gb, n, at} ;
  `vram_gb` INTACT (la synchro le réécrit), clé collante ; lecteurs = `check_model_completeness`
  (axe `vram_under_declared`, ex-`vram_sous_declaree` — les huit axes ont été traduits en bloc le
  2026-09-20) et l'inspecteur du model_manager. **Ce qui reste, et n'est pas
  un manque** : le tirage lit toujours `vram_gb` (brancher la mesure sur le budget = décision à
  part) ; pas de vocabulaire de PROVENANCE sur `vram_gb` lui-même (déclaré / heuristique / estimé)
  ni de base exposée pour `eta_estimator.estimate()` — l'enum `estimate_confidence` de llmfit
  reste la référence si ces deux points s'ouvrent. ⚠ Cette ligne disait « non fait » jusqu'au
  19/09 : écrite le 16 sans relire le §PALIER du 14 au soir.
#### YuE2 / ACE-Step 1.5 — musique à RÉFÉRENCE et à PLAN ÉDITABLE (2026-09-19, question de Fabien)
> *« Il me semblait qu'on avait ajouté un modèle dans Composer pour générer de la musique à partir
> d'une référence »*, puis `github.com/multimodal-art-projection/YuE`.
> **Aucune décision prise, rien d'installé, aucun modèle chargé.**
> ✅ **MàJ 2026-10-01 — YuE2 INTÉGRÉ par les rôles** (décision de Fabien : « déjà YuE alors »,
> par les mécanismes de WAMA) : code vendorisé (`library:yue`), poids `huggingface:m-a-p/YuE2-3B`
> + VAE au catalogue (moteur `yue`), backend `yue2_3b_backend` sous le contrat neuf
> `MusicGenerationBackend` (tâche `text-to-music`). Chaîne et trous comblés :
> `PROSPECTION_PIPELINE §Session du 2026-10-01`. ✅ *Faits depuis (relevé du 2026-10-26)* : 1ʳᵉ
> génération GPU réelle le 2026-10-02 (`333fe2ba`) ; emploi par le composer via le sélecteur F4b
> (`f7e5e9da`, 01/10) ; plan éditable dans la surface « Éditer la partition » (`edfb261b`, 15/10).
> Texte du 01/10 : ⏳ Restent : la génération GPU (reportée — campagne
> d'évaluation en cours sur la carte), l'emploi par le composer (sélecteur F4b), et le PLAN
> éditable (D-b ci-dessous) — l'artefact ABC existe côté moteur (`SymbolicPlan`), rien ne le montre.

**Ce que le catalogue a déjà** (mesuré ce jour) : `composer:musicgen-melody`, conditionné par une
mélodie de référence mais **non téléchargé** — la génération par référence ne marche donc nulle
part aujourd'hui (⚠ *périmé depuis le 2026-10-03 : la reprise PAR RÉFÉRENCE marche via YuE2 —
audio → partition `extract_score` → rendu, `d057b5d9`, 1ʳᵉ reprise réelle `32bd173e`*) ;
`composer:minimax-music3` (chansons avec paroles, GGUF audio.cpp) ;
musicgen-small/medium ; audiogen-medium ; et **`huggingface:ACE-Step/Ace-Step1.5`**, installé le
**02/09** par le mécanisme (132 s, 9,4 Go, MIT), `backend_ref` vide, **aucun backend ne le sert**,
retaggé `text-to-music` le 19/09 (il était catalogué en ambiance). C'est lui, le modèle « à
référence » de la question : style guidé par un audio, reprise, repeindre une portion.

**Ce que YuE2 apporte et que RIEN dans WAMA ne fait** : un **artefact intermédiaire éditable et
SYMBOLIQUE** entre la consigne et le son. Trois modes : créer (paroles + style → plan mélodie et
accords en notation ABC → chanson), reprendre (enregistrement → partition → autre interprétation),
éditer en conversation (retour musical → révision du plan, du style ou des paroles → nouvel
enregistrement). Le plan se lit, se corrige et se resoumet. ACE-Step, lui, édite dans le domaine
AUDIO : ce n'est pas la même chose qu'un plan qu'un humain relit AVANT que le son existe.

⚠⚠ **Trois affirmations FAUSSES de ma première réponse, corrigées par Fabien le jour même** —
écrites ici parce que chacune est un piège de méthode :
1. « YuE2 n'a plus de mode référence » : **le mode reprise existe**. J'avais lu le mécanisme
   correctement et l'ai présenté comme une perte.
2. J'ai classé ACE-Step devant **sur un tableau de COÛTS** (VRAM, vitesse, licence) présenté comme
   un verdict de choix, **sans aucune mesure de qualité** — Fabien place YuE2 parmi les meilleurs,
   devant Suno et ACE-Step. *C'est exactement le défaut que `WAMA_QUALITE.md` décrit : un composite
   de coût lu comme une note.*
3. « Licence non commerciale = bloquant » : **hors sujet** pour l'usage visé — outil de
   communication INTERNE, tests, supports d'induction d'émotions. `docs/construction/exploitation/LICENSING.md`
   ne s'applique pas ici.

| | YuE v1 (branche) | YuE2 (actuel) | ACE-Step 1.5 |
|---|---|---|---|
| référence audio | apprentissage en contexte, 1 ou 2 pistes | reprise par partition | style, reprise, repeindre |
| **plan éditable** | non | **oui (ABC)** | non (édition audio) |
| poids | Apache-2.0 | CC BY-NC-4.0 | MIT |
| VRAM | 24 Go = 2 sections ; 80 Go = morceau entier | 24 Go | < 4 Go possible |
| vitesse | 360 s pour 30 s sur RTX 4090 | non publiée | < 10 s par morceau sur RTX 3090 |
| installation | clone git | clone git + `pip install .` | clone git + `uv sync` |

**✅ *(relevé du 2026-12-26 : tranchées, D-a le 30/09 et D-b de fait le 15/10.)* DEUX DÉCISIONS,
DIFFÉRÉES** (Fabien : *« ça demande une décision que je ne veux pas prendre
tout de suite »*) :

- **D-a — comment un moteur avec son PROPRE runtime entre dans WAMA.** PARTAGÉE : ni YuE ni
  ACE-Step n'a de paquet PyPI (`yue2-infer` et `acestep` : 404 tous les deux), et la route
  `library` refuse **avant pip** tout ce qui n'est pas « nom==version »
  (`model_installer._PIP_SPEC_RE`, verrous §16.7) — **frontière voulue, pas trou d'outillage.**
  Trois voies existent dans le dépôt : **vendoriser** (patron `wama/common/backends/vendor/` :
  musetalk, codeformer), **venv isolé** (doctrine des venvs, seule voie propre retenue pour
  chatterbox), ou **attendre un paquet**. Tranchée une fois, elle sert les deux modèles — et c'est
  elle qui débloque ACE-Step, installé et inerte depuis 17 jours.
  **Piste examinée le 2026-09-30 (question de Fabien : « s'inspirer de la route de génération
  d'app qui tire modèles et librairies des dépôts GitHub »)** — non tranchée. La brique existe à
  moitié : le rôle `librarian --repo` lit déjà un dépôt GitHub (`sources_repo` : README,
  pyproject/setup, requirements, LICENSE) et produit un manifeste `library`. Il manque le CANAL
  d'installation : un manifeste `library` dont `install` porterait `vendor: {repo, commit}` au
  lieu de `pip`, installé par CLONE au commit exact sous `BACKEND_VENDOR_DIR/<moteur>` (le patron
  des 3 moteurs vendorisés, dont le README tient déjà dépôt + commit). Ce n'est PAS lever le
  verrou `git+` : pip n'installe rien depuis Git, le code n'est jamais importé par WAMA (sous-
  processus), et les verrous se TRANSPOSENT — dépôt `owner/nom` seul, SHA complet obligatoire
  (le pin exact d'un dépôt), allowlist `Library.is_allowed` et kill switch inchangés. Les
  `requirements.txt` d'amont ne s'installent JAMAIS tels quels (`setup_avatarizer.sh`
  rétrogradait le venv) : chaque dépendance manquante passe par la route `library` existante
  (`nom==version`, contraintes `-c`, simulation). Correctifs locaux déclarés (`patches/`).
  Premiers clients : musetalk, codeformer, triposr (leurs scripts de setup deviendraient des
  manifestes), puis YuE/ACE-Step et les avatars (LongCat, InfiniteTalk, SoulX-FlashHead).
  ✅ **TRANCHÉE puis LIVRÉE le 2026-09-30** (Fabien : *« la norme c'est pip […] uniquement pour
  les librairies qui ne s'installent pas directement avec pip […] à uniformiser, universaliser au
  passage »* ; un PROJET D'APPLICATION ne s'installe pas, il se GÉNÈRE en app WAMA). Forme :
  `install.vendor = {repo, commit, engine, patch?, ignore?}`, exclusif de `install.pip`
  (`library.vendor_spec_error`, même verrou à la validation et à l'installation) ; champ
  `Library.vendor` projeté ; exécuteur `model_manager/services/vendor_installer.py`, appelé par
  `install_library` — plan sans effet, allowlist, kill switch commun, clone au SHA dans un dossier
  temporaire renommé au succès, correctif appliqué, état CONSTATÉ (`vendor_state` : fins de ligne
  ignorées, chemins `ignore` déclarés), journal `install_history`, et **refus d'écraser toute
  modification locale non déclarée**. Les trois moteurs sont au corpus
  (`manifests/libraries/{musetalk,codeformer,triposr}.json`, manifestes AUTORÉS relus par
  `manifest_export`) ; MuseTalk et CodeFormer mesurés CONFORMES à leur déclaration sur ce poste,
  TripoSR cloné + corrigé de bout en bout par la route dans un dossier jetable (réseau réel). Le
  correctif TripoSR est sorti du script en `patches/triposr_pymcubes_lazy_rembg.diff` ;
  `setup_avatarizer.sh` et `tools/setup_triposr.sh` appellent la route. Uniformisé au passage :
  `BaseModelBackend.VENDORED` — un clone absent entre dans `missing_packages()` pour tout moteur
  vendorisé (seul TripoSR le disait). Tests : `model_manager/tests/tests_vendor_install.py` (faux
  dépôt git local, contre-épreuves CRLF / `ignore` / backend non vendorisé).
  ✅ Le même soir, le rôle `librarian --repo` pose le canal par les FAITS du dépôt, pas par le
  LLM (`role_utils.enforce_install_channel`) : sans `pyproject.toml`/`setup.py`/`setup.cfg` à la
  racine, `install.vendor` au commit MESURÉ par l'API GitHub (`github_head_sha`) ; un paquet
  reste sur pip. Joué sur TripoSR (Albert) : commit `107cefdc244c` mesuré — celui du corpus —,
  manifeste valide du premier coup.
  ✅ Les cinq clients pressentis (YuE, ACE-Step 1.5, LongCat-Video, InfiniteTalk, SoulX-FlashHead)
  passés au rôle : manifestes vendor valides, commit mesuré, et VERDICT DE DÉPENDANCES contre le
  venv de référence (`role_utils.requirements_verdict`) — tableau dans `PROSPECTION_PIPELINE`
  §Session du 2026-09-30. YuE seul n'exige aucune décision de venv ; `accelerate` 1.6.0 en
  bloque trois.
  🔄 *(relevé du 2026-12-26 : montée d'`accelerate`, YuE et ACE-Step faits ; restent LongCat-Video,
  InfiniteTalk et SoulX-FlashHead.)* Restent (décisions) : entrer ces manifestes au corpus (validation
  humaine), la montée
  d'`accelerate`, puis un backend par moteur — sans lequel un moteur installé reste inerte.
  🔄 *(relevé du 2026-10-26)* : YuE ✅ (`manifests/libraries/yue.json`, `accelerate==1.12.0`, backend
  `yue2_3b_backend`, `2455615c`/`f7e5e9da`) ; ⏳ ACE-Step 1.5, LongCat-Video, InfiniteTalk,
  SoulX-FlashHead.
  ✅ *(relevé du 2026-12-26 : backend validé le 10/11 (`bdb487518`) ; restent LongCat-Video, InfiniteTalk
  et SoulX-FlashHead.)* *Relevé du 2026-11-10* : ACE-Step 1.5 a sa librairie installée par la route et
  son manifeste validé (`f0f48c4c5`) ; ⏳ son backend.
  🔄 *Le soir même* : le rôle `backend` a produit un module qui GÉNÈRE (essai réel sur CPU, 10 s à 48 kHz) une fois la route comblée de cinq manques (chargeurs nommés à la place de l'entrée qui télécharge, essai musical, reprise sur l'essai, chemins des composants, paramètres que le contrat interdit d'ignorer — `PROSPECTION_PIPELINE`, entrée ACE-Step) ; ⏳ un dernier passage du rôle, les fournisseurs souverains étant tombés, puis la validation de Fabien.
  ✅ *Nuit du 10 au 11/11* : backend validé par Fabien (`bdb487518`), puis corrigé PAR LA ROUTE (rôle `task`, local, appliqué par `run_task --apply`) : trois variantes (turbo, SFT, XL-SFT) avec leurs réglages, les deux SFT reliées à la ligne principale par leur DORSALE (`878451d5f`), la précision de chargement déclarée (`1dcb2e582`). Exemples générés par le Composer depuis le compte de Fabien : turbo et SFT ✅ (cards 1446, 1447) ; ⏳ XL-SFT et la preuve réelle « turbo désinstallée → dorsale reprise sans revenir dans les choix » attendent la relance des workers (`PROSPECTION_PIPELINE`, suite de la session du 2026-11-10).
  ✅ *2026-11-13 (SAM Audio, question de Fabien : « la route accepte un dépôt git ? »)* : un moteur
  vendorisé qui importe le code d'AUTRES dépôts git les REQUIERT — chacun sa librairie vendorisée,
  liée par le `requires` d'enveloppe, installée d'abord, mise sur le chemin d'import à son
  `import_root` (`library.required_vendor_roots`, `vendor_installer.install_required_libraries`,
  `BaseModelBackend.import_vendored`/`missing_packages`) ; le verdict des dépendances du rôle
  `librarian` nomme une dépendance `git+` au lieu de la sauter (`role_utils.git_requirement`).
  Garde : `tests_vendor_install.VendorRequiresTest`, `tests_dev_ai_bridge`.
- **D-b — un artefact intermédiaire ÉDITABLE dans une app de génération.** Propre à YuE2, et
  INDÉPENDANTE de D-a. Aucune app ne l'a : partout c'est consigne → sortie, en un coup. La forme
  existe pourtant ailleurs (transcriber : un master puis une correction humaine qui fait autorité).
  Ce qu'elle touche : la card et son cycle, l'inspecteur, et la question « ce plan est-il une
  sortie, une entrée, ou les deux ». Domicile de la question le jour où elle se tranche :
  `WAMA_APP_GENERATION_ROUTE.md §10.6` (une card = une instance de pipeline) — **pas avant.**
  ✅ *Tranchée de fait par le chantier SURFACES* : la partition (`planned_score` / `extract_score`)
  est une SORTIE de la card qui sert d'ENTRÉE au rendu — page « Éditer la partition »
  (`composer/surfaces.py`, `edfb261b`, 2026-10-15).

- ❌ **« Idée 3 » RETIRÉE le 2026-09-16** (une rubrique regex par rôle pour les seuls LLM) :
  trop étroite et à côté de la route actée (`ROUTE §F4b` : qualification comparative de TOUTES
  les tâches, sorties confrontées, réingestion en indice) — et « à réécrire en français » était
  faux (l'anglais est le pivot des consignes, §10.B). La démarche complète vit désormais dans
  **`docs/construction/ia/WAMA_QUALITE.md`** (méthodes M1-M10, matrice tâche × méthode, chaîne
  en 12 chaînons, décisions Q1-Q9) ; la rubrique y survit comme UNE métrique objective (M3).

#### LiveEdit — retouche VIDÉO par instruction dans l'Imager (2026-10-05, question de Fabien — consigné le 06/10)
> *« Peut-on intégrer live editor dans l'Imager de wama via les mécanismes de wama en utilisant
> albert ou qwen3.8 depuis l'assistant ? »* (`github.com/cp-cp/LiveEdit`, `live-edit.github.io`).
> Puis : *« je préfère qu'on consigne bien tout ça et on s'en occupe plus tard »*.
> **Aucune décision prise, rien d'installé, aucun code écrit.** Lu : README, `requirements.txt` et
> `inference-mm.py` du dépôt, arXiv 2606.26740 (résumé + HTML v2). Le site du projet et la fiche
> HF n'ont pas répondu (ECONNRESET, proxy probable) — **non lus**.

**Ce qu'est LiveEdit (lu, pas mesuré chez nous)** : éditeur vidéo CAUSAL (morceau par morceau)
distillé en 3 étapes depuis **Wan2.1-T2V-1.3B** ; 4 pas DMD (`[0, 250, 500, 750]`), morceaux de
3 images latentes ; vidéo source concaténée par CANAL au latent bruité (préservation du fond) ;
« Mask Cache » qui saute les zones inchangées. **12,66 i/s annoncés, GPU non précisé.** ECCV 2026,
code et poids Apache-2.0 (`cp-cp/LiveEdit`, `ar-forcing_002000.pt`).
- **Bornes** : 480×832 à 16 i/s, 81 images (~5 s) par défaut (`num_output_frames*4-3`) ; script
  « long » à fenêtre glissante (3 puits + 9 récentes). Entraîné sur **20 000 paires filtrées de
  Ditto-1M** : attributs, textures, remplacements d'objet ; consignes **en anglais**, forme
  impérative (« Change the red currants to deep purple grapes… »).
- ⚠ **« Temps réel » = un DÉBIT, pas un service** : le dépôt n'a que de l'inférence hors ligne
  (`inference-mm.py` : un seul `pipeline.inference(...)` puis `write_video`), aucun serveur de flux
  documenté (flask-socketio figure aux dépendances, `demo_utils/` non lu).
- ⚠ **Licence de Ditto-1M NON vérifiée** — celle des poids peut en hériter (règle de la
  prospection, licence HÉRITÉE).
- **VRAM** : le pic sera l'encodeur umT5 de Wan (5,68 Md, ~11,4 Go bf16 — déjà mesuré pour FastWan,
  `PROJECT_STATUS` §FastWan « Le modèle est-il le bon choix ? »), pas le DiT 1,3B. La consigne est
  fixe sur toute la vidéo : encoder une fois, puis décharger.

**Avis donné (à reprendre, pas tranché)** : pour une card de file qui attend son résultat, un
éditeur NON causal (ex. Wan2.1-VACE) ferait probablement mieux à qualité égale ; l'atout PROPRE de
LiveEdit est de produire **au fil de l'eau** — ce dont la face « pendant » et une future page
d'édition ont besoin. D'où : lancer `scout` sur « édition vidéo guidée par texte » et confronter
les candidats sur nos propres clips (`WAMA_QUALITE`) avant de choisir.

**Route d'intégration repérée — dans l'ordre, chaque point cité au code le 2026-10-05 :**
1. **Contrat de tâche AVANT le backend** (leçon YuE2) : `TASK_CONTRACTS`
   (`wama/common/services/backend_inventory.py:671`, `TASK_CONTRACTS`) n'a pas de `video-to-video`, et
   `GenerationParams` (`wama/common/backends/image_generation_base.py:57`) n'a aucun port vidéo
   d'entrée — seulement `reference_image` (l. 73). → **D-c** ci-dessous.
2. **Installation par les rôles, voie VENDOR** : `requirements.txt` épingle `torch==2.7.1` (nous :
   2.9.1), `diffusers==0.31.0`, `numpy==1.24.4`, `pydantic==2.10.6`, tire
   `git+https://github.com/openai/CLIP.git`, `pycuda`, `flash-attn` → route `library` refusée
   (verrou voulu, §16.7) ; `librarian --repo cp-cp/LiveEdit` → `install.vendor` au SHA. LiveEdit
   porte sa propre copie de Wan (`wan/`) : l'épingle diffusers ne le concerne probablement pas —
   **à établir par import réel + `pip install --dry-run`**, jamais en appliquant les épingles
   d'amont (leçon `setup_avatarizer.sh`, 07/09). Chemin de poids en dur
   (`wan_models/Wan2.1-T2V-1.3B/`) → correctif vendor vers `MODEL_PATHS` + `cache_dir=`. Puis rôle
   `model` (Wan2.1-1.3B + `cp-cp/LiveEdit`), rôle `backend`, **essai GPU réel avant « Valider »**
   (leçon des trois ASR, 01-02/10).
3. **Imager** : un 8ᵉ mode `vid2vid` (`GENERATION_MODE_CHOICES`, `wama/imager/models.py:123-131` —
   7 modes aujourd'hui, aucun vidéo→vidéo) ; port de travail = la vidéo, prompt = la consigne ;
   capacités DÉCLARÉES (480×832, 16 i/s, durée max) pour `INPUT_MODEL_MATCHING` ; `select_model`
   avec l'intention rapide/qualité.
4. **La consigne passe par la chaîne de prompts commune**, pas par l'app : `PROMPT_TARGETS['imager']`
   aiguille déjà par domaine (`wama/common/utils/app_metadata.py:38-50`, `domain_field:
   'output_type'` → skills `imager-image`/`imager-video`) → un skill **`imager-video-edit`**
   (traduire en anglais, forme impérative, nommer l'objet visé).
   **Le LLM** : **qwen3.8 local par défaut** — vision + outils déclarés
   (`model_manager/tests/tests_taxonomie_ollama.py:26`), il peut regarder une image de la vidéo
   par `look_at_image` (`wama/tool_api.py:1544`) pour ancrer la consigne ; **Albert en second
   axe**, réécriture TEXTE seule (montrer une image de la vidéo d'un utilisateur à un service
   distant relève du « verrou sensibilité », encore ouvert). Désigné par clé de catalogue, jamais
   en dur.
5. **L'assistant déclenche** : étendre `create_image` / `add_to_imager` (`wama/tool_api.py:338`,
   `:1889`) au mode `vid2vid` avec une vidéo d'entrée.
6. **Face « pendant »** : ~~l'Imager n'émet rien aujourd'hui (`ROUTE §F3b`, « Aucune émission :
   imager, avatarizer »)~~ *l'Imager publie depuis le 2026-10-06 une image approchée des LATENTS
   (`812a3be0`, vidéo `87fb2045` ; avatarizer `4a9f96e1`)* ; un éditeur causal publie naturellement chaque morceau décodé
   (`publish_partial`), déjà lu par l'inspecteur (`_startDuring`).
7. **Page d'édition vidéo de l'Imager** : **PAS avant le chantier SURFACES** (`ROUTE §F3b`,
   élargissement du 2026-10-01) — candidate **second consommateur pilote** à côté de YuE2. Vues
   qu'elle ajouterait : image courante abonnée à l'axe (pas image fps-aware, déjà au cam_analyzer),
   avant/après, plus tard un masque de zone. Intention, rien d'établi : la causalité permettrait un
   geste « ré-éditer depuis *t* » qui ne périme que la fin de la sortie.

**🔚 TROIS DÉCISIONS, DIFFÉRÉES** (Fabien, 06/10 : *« on s'en occupe plus tard »*) :
- **D-c — contrat `video-to-video`** : étendre `ImageGenerationBackend` d'un port vidéo d'entrée,
  ou base dédiée.
- **D-d — choix du moteur** : LiveEdit directement (pour son flux), ou confrontation préalable à un
  éditeur non causal sur nos clips.
- ~~**D-e — archétype de surface** pour la page vidéo : relève de `ROUTE §13`, à trancher en
  ouverture du chantier SURFACES.~~ ✅ *Soldée le 2026-11-10 (décision de Fabien) : `ROUTE §13` a été
  tranché le 2026-10-10, pas d'archétype figé, une page d'édition se compose de briques déclarées.*

### 16.3 Questions ouvertes — à trancher prochainement

*(relevé du 2026-12-26 : question 2 tranchée et livrée le 28/10 ; la question 1 (routage local ou
distant hors LLM) reste ouverte.)*
1. **Routeur local/cloud pour modèles NON-LLM** (le vrai besoin reformulé par Fabien) : LiteLLM reste le routeur du cerveau LLM ; pour les modèles non-LLM, choisir entre (a) exposition standardisée OpenAI-compatible via **LocalAI** (couvre Whisper/SD/Flux/Llava + désormais visages/détection), (b) garder les apps WAMA comme couche de service et n'ajouter qu'un routeur local/cloud par-dessus. → décider après le test LocalAI/Transcriber.
2. **Privacy texte avant cloud** : **Presidio** (MS, NER + règles, masquage configurable) vs **openai/privacy-filter** (HF) — à comparer (couverture FR, perf, licence, intégration) comme pièce texte de la règle « anonymiser avant cloud », en complément de l'Anonymizer média. ✅ **Tranchée** (§16.4 « DÉCISION : Presidio = colonne vertébrale », puis §16.4bis D1 : Presidio orchestre l'union des détecteurs ; `privacy-filter` en second temps) — livrée le 2026-10-28 (`wama/common/privacy/`) *(marqué le 2026-10-31)*.

### 16.4 Anonymisation multimodale — décision 2026-06-18 (recherche web)

> Objectif Fabien : généraliser l'Anonymizer (média) à **toutes les modalités** (documents + audio en plus des images/vidéos). Résout Q1 de §16.3.

- **`openai/privacy-filter`** CONFIRMÉ réel (22 avr. 2026, Apache 2.0, MoE 1.5B/50M actifs, classif. tokens, ~8 catégories, F1 96 % PII-Masking-300k) MAIS **anglo-centré** + ⚠️ **typosquat `Open-OSS/privacy-filter`** (vérifier l'org). Pattern industrie = « Presidio + Privacy Filter ensemble ».
- **DÉCISION : Presidio = colonne vertébrale** (framework multimodal MIT, cœur Analyzer/Anonymizer unique) ; les détecteurs neuronaux sont des *recognizers* branchés dedans.
  - **FR (Lescot)** : **GLiNER** multilingue (`GLiNER2-PII` / `knowledgator/gliner-pii-edge`, 40-60+ types) ou NER FR spaCy/transformers comme recognizer Presidio. `privacy-filter` = booster de rappel **anglais seulement**.
  - **Garanties** : regex+checksum (structuré = déterministe) + NER/modèle (rappel noms). Presidio prévient lui-même « no guarantee all PII found » → revue humaine pour high-stakes, **jamais un seul modèle pour une porte dure**.
- **Anonymizer = dispatcher par modalité** (pattern onglets type enhancer image/audio). WAMA déjà bien placé car il POSSÈDE les couches d'extraction dont Presidio a besoin (Transcriber, Reader/OCR) :
  - Image/vidéo visages/plaques : YOLO/SAM3 existant (inchangé).
  - Image/vidéo texte PII incrusté : `presidio-image-redactor` (OCR Tesseract) — NOUVEAU.
  - Document (PDF/scan/Office) : scanné→image-redactor ; natif→extraction (Reader/Docling)→Presidio texte — NOUVEAU.
  - **Audio — DEUX axes distincts (ne pas confondre)** : (a) **PII de contenu** (noms/numéros prononcés) = Transcriber existant → Presidio texte → bip/mute par timestamps (grosse synergie) ; (b) **identité vocale** (voix = biométrie) = anonymisation de locuteur **VoicePAT / VoicePrivacy** (DigitalPhonetics), conversion de voix — NOUVEL axe.
  - Texte (chat, docs RAG) : Presidio + GLiNER FR — mask/replace/cipher réversible.
- **CONVERGENCE Q1↔Q2** : le **mode « texte » de l'Anonymizer** ET la **porte privacy avant-cloud** (§16.3 / §16.2 routage cloud) = **LE MÊME composant** → construire une fois (Presidio + GLiNER FR), utiliser aux deux endroits.

#### 16.4bis Reprise — un OBJECTIF, plus une intention (décisions de Fabien, 2026-10-17 et 2026-10-28) 🔄

> Le report du 2026-10-26 (§1 point 4, vision §12.1) est levé le 2026-10-28 : *« ce n'est pas juste
> une intention, c'est un objectif »*. Les décisions D1–D5 ont été prises le 2026-10-17 dans le fil
> de l'assistant (conversation n° 46, deux revues d'opus en lecture seule) et n'avaient été
> consignées NULLE PART — elles le sont ici, avec celles du 28/10 qui les précisent.

| | décision | précisée le 28/10 |
|---|---|---|
| D1 | Presidio = colonne vertébrale | **Presidio ORCHESTRE l'union** des détecteurs : chaque détecteur est un BACKEND du contrat `pii-detection` (catalogue, `select_model`, gouverneur), branché dans l'analyseur par un fin ADAPTATEUR de recognizer (réconciliation proposée par opus le 17/10) — on en ajoute sans toucher au reste |
| D2 | le GLiNER le plus large | `fastino/gliner2-privacy-filter-PII-multi` (librairie `gliner2`) ; recherche complète du 28/10 ci-dessous |
| D3 | sortie = texte portable, rendu par le Writer | **corrigée** : anonymiser CONSERVE EXACTEMENT la forme d'origine — on ne fait que détecter et occulter, dans le fichier même. Le Writer ne vient qu'en DERNIER, par chaînage (Studio, « Envoyer vers »), si l'utilisateur veut REVOIR la mise en forme. Un export du TEXTE anonymisé s'ajoute en late binding multi-format (`document_export`) |
| D4 | `Media` + `media_type='document'` | domaine et intégration à l'Anonymizer confiés à l'instance Portage Apps — ✅ *2026-11-02* : tels quels, rendus à la session privacy par Portage Apps une fois les domaines alignés (`ROUTE §11 #42`) |
| D5 | v1 sans modèle (motifs), modèles ensuite | les motifs (Presidio + détecteurs FRANÇAIS à écrire : NIR, SIREN/SIRET, téléphone) restent le plancher déterministe ; les modèles s'y ajoutent dans la même union |

Décidé le 28/10, en plus :
- **Multilingue** dès le départ (anglais ET français au minimum) : chaque détecteur DÉCLARE ses
  langues au catalogue, l'union retient ceux qui couvrent la langue du texte.
- **Occultation = pseudonymisation par libellé entre crochets** (`[PERSONNE]`, `[EMAIL]`…), le texte
  d'origine SUPPRIMÉ du fichier (un PDF caviardé par simple rectangle garde son texte extractible :
  une fuite). La pseudonymisation cohérente (`[PERSONNE_1]`) viendra en réglage.
- **L'humain dans la boucle** : détection → page de correction (`detection_corrections`, comme pour
  l'image) → occultation ; corriger ne redétecte rien.
- **Couche texte d'un document COMMUNE à l'Anonymizer et au Translator** (vision §5.4) : extraire
  les passages avec leur emplacement, les réécrire SUR PLACE. v1 : PDF natif, DOCX, TXT ; le scan
  passera par l'Anonymizer image (OCR, boîtes). ✅ *(relevé du 2026-12-26 : livré le 02/11, document
  scanné compris (`fef25cdb0`, `97afa1b64`).)* *29/10* : dans le domaine document de
  l'Anonymizer, forme gardée (en pause le temps du chantier de Portage Apps) ; l'OCR qu'il lui
  faut rend des POSITIONS — c'est le maillon commun du §10.B, qui sert aussi l'étape préalable
  du Translator et la forme d'un scan au Reader. ✅ Même jour : le contrat (`read_lines`, docTR)
  et la page scannée de `document_text` (`ocr=`, pixels effacés sous le texte réécrit) — le
  domaine document y trouvera de quoi occulter un scan.
  ✅ *2026-11-02* : livré, le scan compris, dans le domaine `document` (`fef25cdb0`, `97afa1b64`).
- **Catégorie de modèle** : `ModelType` gagne `nlp` (la catégorie « Natural Language Processing » de
  Hugging Face — aucun type existant ne convenait : `embedding` aurait fait entrer les détecteurs
  dans le relevé des vectoriseurs) ; tâche `pii-detection` ↔ tag HF `token-classification`.
- **Brique et service** : `wama/common/privacy/` (le dossier écrit le 17/10 est REMANIÉ, pas gardé :
  moteur anglais seul par défaut, modèle spaCy tiré au premier usage, détecteurs neuronaux vides) ;
  service uvicorn DANS le paquet (`privacy/service.py`), sur le patron des services TTS et de
  vectorisation, déplacés dans leur paquet le même jour (`cdba81d2`) ; client et repli en processus.
- **Licences** : une colonne factuelle, jamais un critère d'exclusion — leur acceptation revient à
  Fabien.

Recherche complète du 28/10 (Hub, PyPI, GitHub ; chiffres d'éditeurs, une mesure WAMA fera foi) :
- Presidio 2.2.363 (MIT) — dernière version dont l'anonymiseur garde `cryptography` en 46.x (les
  suivantes exigent 48 puis 50) ; aucun détecteur français fourni ; extra `gliner` à proscrire
  (il tire `onnxruntime` processeur à côté d'`onnxruntime-gpu`, patch n°10).
- v1 : `bardsai/eu-pii-anonimization-multilang-v3` (24 langues UE, ONNX ; créé le 2026-10-27) ;
  `fastino/gliner2-privacy-filter-PII-multi` (types ouverts). À mesurer ensuite :
  `urchade/gliner_multi_pii-v1` (référence), `knowledgator/gliner-pii-*` (anglais seul),
  `iiiorg/piiranha-v1-detect-personal-information`, `Jean-Baptiste/camembert-ner`, `AP-HP/eds-pseudo-public`
  (médical FR). `openai/privacy-filter` et ses ré-affinages OpenMed exigent transformers 5.6 :
  second temps (voie ONNX ou patch à étudier).
- Aucun corpus public de VRAIS textes français annotés en données personnelles : un petit jeu WAMA
  relu à la main fera foi (`WAMA_QUALITE`).
- PyMuPDF 1.27.2.2 est dans le venv HORS route ; sa 2.0 dépend d'`onnxruntime` — à figer en 1.27.x
  par un manifeste `library`.
  ✅ *Relevé du 2026-11-10* : figée et installée par la route (`4828335d7`).

Ordre : librairies par la route → catalogue (`nlp`, `pii-detection`, lignes) → contrat
`pii_detection_base` (+ `TASK_CONTRACTS`, `SMOKES`) AVANT les backends → détecteurs → brique
`privacy` (orchestration, document de détections en forme texte, occultation, service) → couche
texte de document (occultation en place, contre-épreuve par ré-extraction) → porte de l'assistant
avant les appels distants (quand l'activer : décision à part) ; domaine `document` → Portage Apps.

**État au 2026-10-28 (soir)** — ✅ librairies (`4828335d`) · ✅ catalogue `nlp` / `pii-detection` et
contrat (`437f6b78`) · ✅ détecteurs bardsai v3 (ONNX) et GLiNER2-PII installés par la route, union
orchestrée par Presidio, document de détections en forme texte, service :8003 (`87911aa4`) ·
✅ couche texte de document, occultation de fichiers et contre-épreuve par relecture (`bbb0a162`) ·
✅ domaine `document` de l'Anonymizer (2026-11-02, ci-dessous) · ✅ porte avant un modèle distant — décidée et livrée, ci-dessous · ✅ Translator sur
`document_text` (traduire en gardant la forme, `§10.B` « Traduction en place ») · ⏳ mesure WAMA (petit jeu relu à la main, `WAMA_QUALITE`) : seuils
par type, détecteurs suivants (urchade en référence, knowledgator EN, piiranha, camembert-ner,
eds-pseudo, privacy-filter dès transformers ≥ 5.6 ou par l'ONNX).
- **Domaine `document` de l'Anonymizer (2026-11-02, passé par Portage Apps une fois les domaines
  alignés, `ROUTE §11 #42`)** — rien d'inventé : une DÉCLARATION (`app_modes`, domaine `document`,
  son schéma `DOCUMENT_PARAMS_JSON` ; l'image / vidéo nomme désormais le sien, `PARAMS_JSON`), le
  même élément (`Media`, `media_type='document'` : D4 ; la spec de détail range un média dans le
  domaine de sa nature — `element_domain`, `domain_filter`), la porte COMMUNE de sa surface
  (`_check_media_type` → `app_modes.surface_file_nature` : la liste MIME écrite à la main refusait
  tout document, et `.webp`, `.webm`, `.tif` que la zone de dépôt offrait), et trois process DANS
  le pipeline unique de l'app, chacun réservé à son domaine (`ProcessSpec.applies`, comme
  détection / floutage / sortie le sont à l'image et à la vidéo) : `ocr` (le process COMMUN
  `ocr_process`, optionnel, son interrupteur PROPOSÉ par le fichier — `needs_ocr`), `detect_text`
  (`common/privacy`, lignes de l'OCR comprises), `occult_text` (`occult_file`, le même OCR ; un
  passage encore lisible est DIT). Le passage lu sur un SCAN s'occulte dans ses boîtes de mots,
  pixels effacés, le reste du scan intact (`document_text` : l'unité page reçoit `ocr=`,
  `97afa1b64`). Formats : PDF et DOCX — `.txt` et `.md` sont ici des descripteurs de lot. Page :
  onglets, card d'entrée, barre et file par domaine (pièces communes), volet du document GÉNÉRÉ de
  son schéma, un inspecteur par domaine, modale ⚙ et modale de lot au schéma du domaine.
  Gardes : `anonymizer/tests_document_domain.py` (déclaration, porte, process par domaine,
  naissance avec l'OCR proposé, détection puis occultation de bout en bout) — quatre
  contre-épreuves rouges. ✅ **Vérifié sur WAMA EN SERVICE le 2026-11-02 au soir** (après la
  relance de Fabien, compte de test nocturne, outils de l'assistant, workers réels) : un PDF natif
  naît `document` sans OCR, un PDF scanné avec l'OCR coché ; détection 3 passages, occultation
  `[PERSON]` / `[EMAIL]` / `[PHONE]` à leur place, le nom et l'adresse absents du fichier produit,
  l'image du scan gardée — cards et fichiers retirés ensuite. Gestes nocturnes de l'anonymizer :
  21 scénarios verts, après qu'`anonymizer.tree_drop` eut trouvé la tuile « Lot » de la card
  document sans barre à elle (elle versait dans celle de l'autre onglet) — sa barre de lot
  (`anonDocBatch`) posée à la revérification, comme la card audio de l'enhancer. ✅ *Même soir,
  premier document de Fabien (#2297)* : « service de confidentialité : délai dépassé (180 s) » — le
  service, relancé avec WAMA, chargeait ses détecteurs à la PREMIÈRE requête, 3 min mesurées
  (import de Presidio 125 s à froid, dont ~45 s de TensorFlow inutile, puis bardsai et GLiNER2,
  chacun chargé TROIS fois par trois requêtes simultanées). Le service se PRÉCHAUFFE désormais à son
  démarrage (patron du service de voix : « loading » puis prêt, 503 sur `/detect` d'ici là), la tâche
  ATTEND (`ServiceNotReady`, 60 × 10 s) au lieu d'échouer, un détecteur se charge une fois
  (`PIIDetectionBackend.ensure_loaded`), `USE_TF=0` à l'amorce du service. ✅ *2026-11-03, sortie
  de #2297* : chaque libellé était posé sur un APLAT BLANC, en Helvetica noir de 11 pt (le nom blanc
  du bandeau sombre ressortait noir sur blanc). Il prend désormais la forme du passage remplacé —
  famille générique, gras, italique, taille, couleur (`_span_style`) ; sur un scan, taille de la
  boîte, encre et papier lus sur l'image —, sans fond peint, posé comme un passage du Translator
  (`_place`) : sa taille gardée s'il a la place DEVANT lui sur sa ligne, réduite sinon, jamais
  reculé hors de sa colonne ; un passage recouvert par un plus long ne porte pas de second libellé
  (`PdfLabelFormTest`, cinq contre-épreuves rouges). ⏳ Restent : la page de CORRECTION par passage (`surfaces.py` la dit
  à venir ; la couche `detection_corrections` accepte déjà les `span`, relue à l'occultation) ;
  le contrôle `remaining` ne relit pas un scan (second OCR) ; la mesure WAMA
  — le CV de #2297 la réclame : dates et intitulés de poste pris pour des données (`[DATE]`,
  `[ORGANISATION]`), une année lue comme `[TÉLÉPHONE]`. ✅ *2026-11-10* : une PLAGE d'années
  (`2018 - 2021`, `2015-2017`, `2019/2020`) n'est plus un téléphone (`engine._is_calendar_date`,
  qui écartait depuis le 08/11 une date complète valide) — mesurée avant `PHONE_NUMBER` à 0,4 ;
  garde `CalendarDateIsNoPhoneTest.test_a_range_of_years_is_not_a_phone`, contre-épreuve rouge.
  ✅ *2026-11-10* : un document reçu par URL NAÎT document — sa nature lue à l'adresse quand elle
  nomme son fichier (brique commune `app_modes.surface_source_nature`, que l'enhancer écrivait en
  ligne), et à l'arrivée du fichier il finit de naître comme un document déposé : réglages de son
  domaine, OCR proposé par un scan (`tasks._ingested_metadata`) ; garde
  `ADocumentFromAUrlIsBornADocumentTest`, deux contre-épreuves rouges. *Corrigé le même jour* :
  « les jumelles n'ont pas le domaine » était FAUX depuis leur recréation du 2026-11-06 —
  `anonymizer_01` a le domaine au modèle (`media_type`, champs à 500), au schéma
  (`DOCUMENT_PARAMS_JSON`, `apps.py`), à la naissance et aux trois process ; lui manquent ce que le
  générateur ne REND pas encore, transmis à la session du générateur (`ROUTE §11 #42` ⑦) : la
  réservation des process à leur domaine (`ProcessSpec.applies` — une image jouerait aussi les
  trois process du document), la page à onglets de domaine (une file, une barre, une zone de
  dépôt pour les deux), la porte de dépôt par `surface_file_nature` au lieu de `category_of_path`,
  et la glu des deux process du texte (marche B, comme celle de toute la jumelle).
- **Vidéo : l'image ET le son (décision de Fabien, 2026-10-28)** — une option « piste audio » du
  domaine vidéo de l'Anonymizer, qui appelle la brique du futur domaine audio (voix du locuteur,
  données dites — transcription mot à mot → union de détecteurs → bip sur leurs instants), plutôt
  qu'un chaînage image → audio (deux cards, deux ré-encodages). Précédent : `converter`
  `audio_enhance` (extraire la piste, la traiter par la brique commune, la remettre). À construire
  avec le domaine audio.
- Mesuré à l'essai réel (fr + en) : personne, date de naissance, adresse, téléphone, email, NIR,
  organisation, SIREN, IBAN occultés ; 1ᵉʳ appel ~30 s (chargement des deux modèles), suivants
  ~0,2 s. ⚠ Non vu : une donnée de santé (« diabète ») — à mesurer, pas à corriger au jugé.
- Trouvé en route : le dépôt bardsai déclare `TokenizersBackend` (classe de transformers 5) —
  découpeur construit sur `tokenizer.json` ; un détecteur qui ne se charge pas était écarté EN
  SILENCE (l'union retombait sur les motifs) — désormais nommé (`unavailable`) ; `pip check`
  signale `inference` (tldextract~=5.1.2) : conflit déclaratif seul, vérifié à l'exécution.

**✅ La porte avant un modèle distant — décidée par Fabien le 2026-10-28 (soir), livrée.** *« Les
choix doivent rester un geste utilisateur […] Les seuls choix qui me reviennent sont les choix par
défaut. »* Donc : un TROISIÈME axe dans la carte « Modèles cloud » du profil, à côté du niveau
(QUAND) et du plafond (JUSQU'OÙ) — ce qui arrive aux données personnelles, PAR NIVEAU
D'HÉBERGEMENT (cloud privé, souverain, commercial ; le cran « commercial qui garde » suit la ligne
commerciale) : envoyer tel quel / pseudonymiser (réversible) / occulter (`UserProfile.cloud_privacy`,
`accounts/0032`, locale). DÉFAUTS : pseudonymiser chez un cloud commercial, rien chez le privé et
les souverains (`privacy/gate.DEFAULT_GESTURES`). Une ligne que le niveau ou le plafond exclut est
GRISÉE, son choix gardé (réponse à la question de Fabien : on ajuste dynamiquement, on ne retire
rien). Pseudonymiser : `[PERSONNE_1]`, `[EMAIL_2]`… partent, les vraies valeurs reviennent dans la
réponse — au fil du flux (un pseudonyme coupé entre deux fragments est retenu), et dans un appel
d'outil rendu en JSON. Détection IMPOSSIBLE (délai dépassé, détecteur installé qui ne se charge
pas) ⇒ RIEN NE PART, refus dit (`CloudAccessRefused` 503) — ce n'est pas un réglage : envoyer
quand même trahirait celui de l'utilisateur.
- Où : `chat_with_source` (assistant, apps par clé de catalogue, Translator, rôles), et
  l'abonnement Claude Code (`claude_code.demander`, `dev_tools.dev_claude_code`). Une valeur vue
  une fois est remplacée PARTOUT dans l'échange ; détection par paragraphe, en cache (l'invite
  système revient à chaque tour). Gardes : `tests_privacy_gate` (19).
- ⚠ Limites consignées : les IMAGES jointes partent telles quelles (aucune détection visuelle à
  cette porte) ; ce que le CLI Claude Code lit lui-même (dépôt, résultats d'outils par le serveur
  MCP) ne repasse pas par la porte ; une tâche Claude Code de FOND rend sa réponse au journal sans
  la repasser (les pseudonymes y restent) ; un moteur d'app qui envoie de l'AUDIO à un fournisseur
  (`backends/manager.py`, `authorize(cloud_access…)`) n'est pas couvert — ni texte, ni porte.

### Transcriber — exports + archétype d'export (2026-06-19)
- **Bugs export corrigés** : DOCX (`HttpResponse` non importé dans `views.py`), PDF (curseur `multi_cell` qui dérive → `new_x="LMARGIN"` ; texte FR), diarisation rendue conditionnellement (labels si `speaker_id`, sinon timecode seul).
- **PDF = police Unicode DejaVuSans** bundlée (`wama/common/assets/fonts/`) enregistrée dans `_make_pdf` → français préservé (fini le `_sanitize_for_latin1` lossy, désormais passthrough quand DejaVu actif). Fallback Helvetica+sanitize si police absente.
- **« Télécharger tout » multi-format** : `download_all?format=` (txt/srt/pdf/docx) via le helper partagé `build_transcript_bytes` ; bouton transformé en dropdown.
- **Archétype d'export formalisé** : late-binding (master-based : Transcriber) vs early-binding (render-based : Imager/vidéo/Enhancer). Drapeau `export_binding`. Doc complète : `WAMA_APP_CONVENTIONS.md §6.4` (+ §2bis.3). Anonymizer = cas hybride migrable (lié §15/§16).
- Reste (data, serveur) : item 142 sans locuteurs = diarisation m4a échouée en amont (cf. décodage m4a), à re-tester côté serveur.

### 16.5 Runtime AI + couche QC + Gemma 4 (évalué 2026-06-20, avec accès repo)

**Principe directeur : NE PAS reconstruire le « runtime » — WAMA l'a déjà à ~70 %.** Une étude externe proposait de bâtir orchestrateur/scheduler/MCP/router/mémoire from scratch en 5 phases. Mapping réel de l'existant :
- Model Router → `model_selector.select_model()` (VRAM-aware, keep_loaded, capacités).
- `ModelCapability` → `AIModel.capabilities` (peuplé).
- MCP layer → `tool_api.py` (TOOL_REGISTRY, 36 outils ; 86 au 2026-10-26, 127 au 2026-11-10).
- Scheduler → Celery Beat. Dev Cluster → `wama-dev-ai`. Exec cloud/local → LiteLLM (`llm_gateway_check`).
- Research agent (cœur) → détecteur `check_model_updates`. Memory → ChromaDB + MEMORY.md (*au relevé du 20/06 ; réel : `wama/common/memory/`, pgvector +
plein texte*).
→ La vision 3-couches (Platform / Runtime AI / Dev Cluster) est un **cap**, pas un plan de construction. **Mapper, pas recréer.** Avancer en briques incrémentales sur l'existant.

**Couche QC / validation transversale (stratégique) — 3 garde-fous non négociables :**
1. **Validateur INDÉPENDANT du générateur** (sinon validation circulaire : un modèle corrige sa propre copie). Autre famille de modèle, ou contrôles déterministes.
2. **Score RELATIF** (régression N vs N+1, flag outliers → revue humaine), **PAS** un gate `accepted` automatique.
3. **JAMAIS le seul filet RGPD** (Anonymizer) : déterministe + échantillonnage d'audit humain = filet PRINCIPAL ; le LLM = alerte secondaire qui escalade vers l'humain. Faux négatif VLM = fuite de données personnelles (sujets humains Lescot).
→ Bonus USP : score qualité **versionné par run** = audit niveau recherche. Sert aussi à **évaluer les MAJ de modèles** (lien détecteur #3). Réutilise `capabilities`.

**Gemma 4 (vérifié sur ollama.com/library/gemma4) :**
- `e2b`/`e4b` : 128K, **texte+image+AUDIO** (e4b déjà installé). `12b`/`26b`/`31b` : 256K, **texte+image SANS audio**.
- Corrections vs étude externe : (1) le **12b n'a PAS l'audio** → pour l'audio = `gemma4:e4b` ; (2) licence = **Gemma Terms of Use**, PAS Apache 2.0 (restrictions d'usage, non-OSI) → vigilance « open/gratuit » + redistribution.
- `gemma4:12b` (7,6 Go, 256K, texte+image) = bon candidat **résident Describer/assistant**, tient large sur 4090. **À benchmarker sur inputs FR avant tout swap** (ne rien figer sur la hype).

**Autres :**
- **Concurrence « locale » = séquentielle** sur 1 GPU 24 Go (ne tient pas 3 modèles capables en VRAM). Vraie concurrence seulement sur le futur serveur 96 Go.
- **Reproductibilité** : enregistrer hash/version du modèle **par run** (renforce la traçabilité scientifique).
- Séquencement : prospection au-dessus du détecteur (#3) → QC v0 sur 1 app → bench Gemma. Tout incrémental.

### 16.6 Pipeline de prompt commune (métadonnée-driven) + hiérarchie des visions méta (décidé 2026-06-22)

**Constat (remarque Fabien)** : les traductions par app (imager prompt, SAM3 concept) sont de la GLU par app — v0 OK pour valider la chaîne, mais PAS la cible. **CIBLE = une `PromptPipeline` COMMUNE déclenchée par les métadonnées de l'app.**

**Principe** : chaque app DÉCLARE dans sa description ses « prompt targets » + leur **KIND** :
- imager → prompt `generative` (SDXL/Flux/…) ; anonymizer → `sam3_prompt` `concept` (SAM3, concepts EN) ; assistant → `intent`.
- Dès qu'un prompt arrive : TRIGGER → `PromptPipeline.process(prompt, kind, app_meta, target_model)` → *détection langue → traduction si besoin (lang_routing+translator) → enrichissement selon le KIND → RAG user/labo → compréhension fichiers de référence*. **AUCUNE fonction par app.** Le **KIND est essentiel** (enrichir un prompt génératif ≠ extraire un concept EN ≠ comprendre une intention).
- **Prochain consolidant** : refactorer la glu imager/SAM3 dans cette pipeline. ✅ *Fait* *(relevé du 2026-10-26)* :
  `PROMPT_TARGETS` (`common/utils/app_metadata.py:37`) + `prompt_pipeline` (hook « concept » pour SAM3). Lié au layer métadonnée §2bis (capacités + types I/O + **KIND prompt**) et à `model_selector` (task→modèle).

**Hiérarchie des visions « méta »** (4 faces d'UN moteur : capacités + model_selector + PromptPipeline + contrats I/O) :
1. **Méta-app graphique à cards (§15)** — LA PLUS concrète (compose l'existant, zéro magie). Priorité interface.
2. **Assistant orchestrateur** (tool_api) — façade NL, existe déjà.
3. **Génération d'app = SCAFFOLD humain-in-loop** (méta-description + plan + boilerplate aux conventions), PAS usine autonome.
4. **Méta-app spec-driven unique** = PoC recherche, plus tard.

**Règles** :
- **« Capacité-first »** : si la capacité existe (modèle + pipeline + contrat I/O), l'assistant l'orchestre SANS app dédiée ; scaffolder une app seulement quand le besoin est **récurrent**.
- **« Généraliste > spécifique »** fait converger vers PEU d'apps généralistes + composition (évite la prolifération d'apps). WAMA Lab = spécifique métier uniquement.
- **Outils d'éval** (Promptfoo/DeepEval/Langfuse/lm-eval = réels ; Modelator/Evvl/Benchscope/etc. = invérifiables) : **sur-dimensionnés**. WAMA a déjà l'équivalent (registry=`AIModel.capabilities`, judge=QC, adaptateurs=LiteLLM/backends). NE PAS bâtir de plateforme d'éval ; Promptfoo/DeepEval éventuellement pour la régression plus tard.
  - *2026-10-29, regardé à la demande de Fabien, jugé **non utile*** : **Prime Intellect** (`verifiers`,
    MIT, et son Environments Hub) — des environnements d'entraînement par renforcement et d'évaluation
    pour LLM, tournés vers leur propre service (les tests d'intégration exigent une clé Prime). WAMA
    évalue surtout des modèles de MÉDIA (OCR, ASR, voix, détection) sur SES données (`WAMA_QUALITE`),
    et ses rôles LLM ont déjà leurs juges ; un score de banc tiers ne remplace pas la mesure WAMA.

**Séquencement** : fondation (métadonnée + `PromptPipeline` commune) AVANT les interfaces méta.

**Les STYLES d'une consigne (ouvert le 2026-12-25, demande de Fabien)** — une époque, un courant, une
technique, choisis sur la card ; un style est un skill de prompt (mécanisme : `WAMA_LLM.md § Les styles`).
1. ✅ Le mécanisme commun, la famille « Style » au registre des skills, les outils de l'assistant, et
   l'Imager en premier adoptant (image et vidéo). Geste navigateur `imager.style_menu`, 8/8.
2. ⏳ Le Composer (la fiche dira aussi le son), puis le Writer et le Describer (le ton d'un texte).
   La jumelle de l'Imager prend le réglage à sa prochaine régénération.
3. ⏳ Des images de référence attachées à un style, pour les modèles qui en acceptent.
4. ⏳ Le style comme part de la « bible » du Studio (`STUDIO_VISION`, couche de constance) : un seul
   style tenu sur tous les plans d'un film.
5. ⏳ **L'interface accordée au style** : `§28`.

### 16.7 Hermes Agent (Nous Research) — évaluation + décision (2026-07-29)

> **DÉPLACÉ le 2026-09-19** vers **`docs/construction/ia/WAMA_HARNESS.md §7.1`** — le corps de
> cette évaluation (existence vérifiée, verdict runtime/mémoire procédurale, réserves LiteLLM,
> découverte de plugins, confrontation Hermes ↔ WAMA) y a été transporté **mot pour mot**, sans
> une reformulation. Motif : une évaluation de harnais n'est pas un jalon de roadmap, et la
> matière était éclatée sur quatre domiciles dont un hors du dépôt (`WAMA_HARNESS §1`).
> Le titre reste ici pour que les citations « §16.7 » aboutissent.
>
> ⚠ **Reste à re-domicilier** : ~60 lignes du bloc déplacé ne parlent pas d'Hermes mais de
> l'état des registres et de la couche capacités des librairies de WAMA — elles appartiennent
> à cette roadmap. Elles ont voyagé telles quelles plutôt que d'être découpées à la main : un
> déplacement qui trie n'est plus un déplacement. Décision D6 du nouveau document.

### 16.8 Twenty (CRM open source) — confrontation (2026-07-30)

Point de comparaison **plus pertinent qu'Hermes** : Twenty est métadonnée-driven de bout en bout et a
résolu en production ce qui nous bloque. **Il valide notre formalisme plutôt qu'il ne le conteste.**

**Convergence indépendante** : l'unité centrale de Twenty est un **manifeste** (`src/manifest.ts`,
typé `TwentyAppManifest` : `name`, `label`, `version`, `objects`, `functions`, `permissions`,
`settings`), avec des définitions **par unité** (`defineObject`, `defineField`, `defineLogicFunction`)
et des registres derrière. Un manifeste = une unité. Deux projets sans lien ont convergé vers la même
forme — c'est un argument fort pour ne PAS dévier du formalisme WAMA.

**NE PAS remplacer notre génération d'apps** : (a) l'unité d'extension de Twenty est un **objet de
données** (deal, person) + champs — la nôtre est une **capacité de traitement média** (empreinte GPU,
ports, file, ETA) : le modèle objet ne transfère pas ; (b) substrat TS/NestJS vs Python/Django/Celery
— la valeur de Twenty est dans son runtime, non transportable ; (c) `GENERIC_APPS` est à **10/10**,
remplacer jetterait un acquis mesuré. À écarter aussi : le DSL TypeScript et les conteneurs par app.

**À EXTRAIRE — 3 éléments, par valeur décroissante :**

**1. Le pipeline d'apply UNIFIÉ — la leçon de fond.** Twenty a *« a unified manifest apply pipeline
shared between application install and dev sync »* : **un seul chemin d'application, deux points
d'entrée** (installation d'app / synchro de développement). ⇒ **Diagnostic de notre blocage** : notre
projection est conçue comme une opération **rare et dangereuse**, donc jamais exercée, donc jamais
fiable, donc laissée en dry-run (1 kind/6 au 30/07 ; 4 kinds sur 7 projettent au 2026-10-26 — app,
library, function `user`, model ; cf. §16.7 et `WAMA_MANIFEST_ARCHITECTURE.md` §7). Twenty la
rend **fréquente** : le dev-sync la déclenche en continu et toute non-idempotence saute aux yeux
immédiatement. **Inversion à adopter** : ne pas construire « la projection » comme un chantier à part,
mais **UN apply** branché d'abord sur le cas le moins risqué. Le live-sync n'est alors pas une
fonctionnalité de plus — c'est le **banc d'essai qui rend la projection sûre**.

**2. Permissions déclarées et granulaires — PRÉREQUIS, pas confort.** Twenty déclare dans le manifeste
ce que l'app demande : `permissions: [{ object: 'person', actions: ['read','write','delete'] }]`,
au-dessus d'un système multi-couches **objet / champ / ligne**. ⚠ Ne PAS dire que WAMA n'a rien :
`ScopedVisibility` (`common/models.py:575`) offre déjà 4 niveaux — `private` / `project` / `unit` /
`public` — avec hiérarchie `OrgUnit` (labo→équipes) et un scope **projet qui traverse les orgs**
(partenaires externes), filtré par `scoped_visible_q()`. C'est un modèle **ligne**, solide sur l'axe
**organisationnel**. Ce qui manque est ailleurs : **l'axe ACTION** (read / write / delete) et **l'axe
CHAMP**. Or c'est exactement l'axe action qu'un manifeste généré par LLM doit déclarer — « qui peut
voir » ne borne pas « ce que la capacité peut faire ». ⚠ **C'est un prérequis de la vision « l'assistant explore, un LLM
local écrit le manifeste, le reste est automatique »** : un manifeste écrit par un LLM **sans surface
de permission déclarée est une capacité non bornée**. Faisabilité favorable : la seule facette que
WAMA projette déjà est justement `access` → `AppAccessPolicy` ⇒ passer du binaire à des permissions
granulaires **réutilise le seul chemin d'apply qui fonctionne**. Extraction la moins risquée du lot.

**3. `settings` typés avec type `secret`** (`required`, `defaultValue`) — **même réponse que le
`requires_env` d'Hermes, atteinte indépendamment** : deux systèmes sans lien déclarent les secrets
**dans le manifeste**. Vu l'externalisation des secrets en `.env`, déclarer par manifeste ce qu'une
capacité exige ferme la boucle, à faible coût.

⚠ Non vérifié : mécanisme d'isolation exact de Twenty (les notes évoquent un *local function runner*
à IPC, donc plutôt processus séparé que V8 isolate). De toute façon besoin différent — Twenty est un
SaaS multi-tenant ; chez nous l'isolation est déjà au bon endroit (`UserFunction` + sandbox
`Manifest` + `ScopedVisibility`, F7).

**Décision** :
1. **PAS d'adoption comme couche d'orchestration de prod.** Un agent qui écrit et exécute son propre
   code, sur serveur UGE, sur données de recherche ⇒ revue RSSI, pas décision d'intégration.
2. **Pilote borné sur `wama-dev-ai` uniquement** — hôte de dev, read-only, aucune donnée sensible,
   doctrine « propose / l'humain valide » déjà écrite. Seul moyen de juger le framework empiriquement.
   **En mode CLI/TUI d'abord** (le bug gateway ci-dessus n'affecte apparemment pas ce chemin) ;
   n'ouvrir le mode gateway/messagerie qu'après reproduction et vérification sur `main`.
3. ✅ *Préalable livré le 2026-08-13* (`94c2a68f`, `common/models.py:1262`, journal append-only ; ⏳ ce
   qui s'en nourrit — *relevé du 2026-10-31 : 🔄 déjà lu par le journal utilisateur, les heures
   creuses (`scheduled_actions.py:210`) et la mémoire projet ; ⏳ les boucles d'auto-amélioration ;
   `ResultFeedback` n'a jamais été créé (0 occurrence dans le code)*). **Préalable indépendant d'Hermes** : brique `RunOutcome`/`ResultFeedback` dans `common/` — capture
   du signal (accepté / corrigé / rejeté / relancé). **Toutes** les boucles d'auto-amélioration
   visées (résultat, enrichissement de prompt, prospection de modèles) sont bloquées sur son absence,
   et aucun framework ne récupérera ce signal rétroactivement.
   ⚠ **Capture IMPLICITE obligatoire, jamais un formulaire de notation.** Leçon transposée d'un SI de
   labo réel : les chaînes qui vivent sont celles où le contributeur obtient quelque chose *au moment
   où il saisit* ; celles qui reposent sur la bonne volonté (« notez ce résultat pour améliorer le
   système ») meurent, même bien conçues. ⇒ `RunOutcome` se nourrit de ce que l'utilisateur fait
   **déjà** — téléchargé / relancé / supprimé / corrigé — et **jamais** d'un geste ajouté pour le
   bénéfice du système.
4. Garde-fous §16.5 applicables tels quels ; métrique d'abord, boucle ensuite, autonomie en dernier
   (un agent qui réécrit ses prompts sans métrique mesurée **dérive** au lieu de s'améliorer).

**Labels humains déjà jetés** (gisement, à capter par le point 3) : corrections manuelles Transcriber
(paires ASR→vérité), entités démasquées/ajoutées Anonymizer (FP/FN Presidio+GLiNER), générations
imager gardées vs supprimées (préférence), prompts enrichis acceptés vs réécrits.

---

### 16.9 Auto-maintenance de la BASE DE CONNAISSANCE — 2 outils (cadré 2026-08-02)

> **Cadrage Fabien** : l'auto-amélioration continue passe par **deux outils distincts** —
> ① un **générateur de documentation** complète de WAMA (qui nécessite un formalisme), et
> ② un **vérificateur de consistance** de l'arborescence et du code, par entité, capable de
> détecter erreurs et **redondances**.

**Le formalisme est déjà là : c'est le MANIFESTE.** Ne pas en définir un troisième. Les 6 kinds
(`app`, `model`, `dataset`, `function`, `pipeline`, `project` — plus `library`, créé depuis ce cadrage, *relevé du 2026-11-10*) décrivent
déjà formellement chaque entité. Les deux outils sont donc des **CONSOMMATEURS** de la chaîne
existante `manifeste → ingest → registres → mécanismes`, pas de nouvelles sources. C'est ce qui
les empêche de devenir eux-mêmes des mécanismes concurrents.

#### ① Générateur de documentation — ✅ LIVRÉ le 2026-08-03 (`manage.py doc_facts`)

Frontière **impérative** (sans elle, l'outil détruit la valeur des docs) :

| Généré (jamais saisi à la main) | Écrit à la main (jamais généré) |
|---|---|
| chiffres et tableaux d'adoption : « 43 outils », « 75/75 params », « 91 références », « 1/11 facettes projetables » | l'intention, les décisions et leur **pourquoi** |
| inventaires : facettes par app, briques et leurs consommateurs, cibles de code-gen | les pièges, les leçons, les non-choix assumés |
| statuts ✅/🔄/⏳ dérivés d'une mesure | la route, les priorités, les arbitrages |

Mécanisme : **blocs délimités** dans les `.md` existants (surtout pas de nouveaux fichiers,
cf. règle « un domaine = un fichier »), régénérés par commande, avec `--check` refusant un bloc
périmé — même contrat que `manifest_export --check`.
**Motivation directe** : les chiffres recopiés à la main périment ET sont inventables. Constaté
le 2026-08-02 — « 42 » puis « 31/42 » annoncés par déduction ; le vrai chiffre était **91/91**.

**Livré (2026-08-03)** : `wama/common/management/commands/doc_facts.py` — 3 faits v1, chacun
dans SON doc de référence : `outils` → `WAMA_APP_GENERATION_ROUTE.md` (registre, décrits, args
documentés) ; `modeles` → `WAMA_MANIFEST_SPEC.md` (corpus, références résolues contre
`AIModel.model_key`) ; `roundtrip` → `WAMA_MANIFEST_ARCHITECTURE.md` (tableau des 10 apps via
`manifest_roundtrip._roundtrip`, consommé, pas recalculé). Marqueurs
`<!-- WAMA:FAITS(id) -->…<!-- /WAMA:FAITS(id) -->`, `--check` = sortie 1 si périmé, `--only <id>`.
Preuve immédiate de l'utilité : la première génération a mesuré **165 arguments documentés** là
où la prose du 02/08 en recopiait 157 (les 4 params converter avaient déjà déplacé le réel).
Ajouter un fait = une fonction + une entrée dans `FAITS` + poser les marqueurs dans le doc.

#### ② Vérificateur de consistance — ✅ LIVRÉ le 2026-08-03 (`manage.py check_redundancy`)

`check_app_conformity` (74 critères au 03/08 ; **112** au 2026-10-26, fait `WAMA:FAITS(conformite)`, F1–F8) couvre l'**ADOPTION** : cette app utilise-t-elle la
brique commune ? Il ne couvre PAS la **REDONDANCE** : une copie locale subsiste-t-elle À CÔTÉ de
la brique ? C'est précisément la classe d'erreurs de la session du 2026-08-02, toutes de la même
forme — *une implémentation locale vivant à côté d'un domicile unique déclaré* :

| Copie locale | Doublait | Conséquence réelle |
|---|---|---|
| `TOOL_DESCRIPTIONS` | `PARAMS_JSON` | 21 params décrits sur 71 ; composer non démarrable par l'assistant |
| `generic_runner._coerce` | `coerce_params` | le studio échappait aux **bornes** du schéma |
| `generic_runner._params_json` | `schema_for_app` | résolution recopiée |
| 14 clés d'options dans `converter/views.py` | schéma converter | `channels=1` → `ffmpeg -ac True` |
| clamp `1–30 s` dans `batch_parsers` | bornes du schéma (`10–600`) | import batch à 120 s ramené à 30 |
| liste de 4 styles dans `add_to_describer` | `choices` du schéma (5) | `meeting` proposé par l'UI, refusé par l'outil |

**Corpus d'acceptation** : ces 6 cas sont le jeu de test du détecteur. Il doit tous les retrouver
sur le code d'avant leurs correctifs. **Ne pas écrire le détecteur sans cette validation** — un
contrôle qui rate sa propre classe d'erreurs installe une fausse confiance, ce qui est pire.

**Livré (2026-08-03)** : `wama/common/management/commands/check_redundancy.py` — 3 classes :
A vocabulaire recopié (collections littérales ∩ noms de params / choices / TOOL_REGISTRY),
B bornes divergentes (clamp `max(a, min(b, x))` vs min/max du schéma), C brique doublée
(def privé en relation de préfixe avec une brique publique de `common/utils|services`, hors
modules qui la référencent déjà = adoptants ; + rechargement local du schéma via
`import_module`). Consommateur des registres LIVE (`APP_CATALOG`, `schema_for_app`,
`TOOL_REGISTRY`) — aucun vocabulaire recopié dans l'outil. **Acceptation : 6/6 retrouvés**
sur l'arbre pré-correctif reconstruit par `git show <commit>^:<fichier>` (+ 10 bonus réels,
dont les blocs par-app de `TOOL_DESCRIPTIONS` et `_ENHANCER_VALID_MODELS`).
Photo de l'arbre courant au 2026-08-03 : 73 trouvailles brutes (58 A / 0 B / 15 C), puis
**TRIAGE COMPLET le jour même → 5 restantes**, toutes = dette du port anonymizer (forms/views
pré-schéma), laissées VISIBLES exprès. Le triage a produit :
- **1 vrai bug trouvé et corrigé** : `document_export.py` lisait `description.output_format`
  (champ renommé `output_style` par la migration 0008) → `AttributeError` sur tout export
  PDF/DOCX de description — 4ᵉ consommateur raté par le correctif du 02/08 (validé : PDF réel) ;
- **résorptions** : `_ENHANCER_VALID_MODELS` → brique `schema_choice_values()` (aussi adoptée
  par la validation describer) ; `_probe_duration` du video_backend → `probe_duration_seconds`
  (passe par ffmpeg_utils, validé par un gif réel) ; 3 classifications d'extensions divergentes
  du describer → domicile unique `content_analyzer.DESCRIBER_*_EXTS` ; quadruplet voix recopié
  ×5 → `app_registry.VOICE_SAMPLE_EXTENSIONS` (+ migration avatarizer 0008) ;
- **précision du détecteur** : C(i) restreint au niveau module + couverture de tokens ≥ ½ +
  garde adoptant (brique OU son module référencés) ; kwargs Django mécaniques ignorés
  (`update_fields`, `list_display`…) ; domiciles reclassés sources (`app_registry`,
  `app_modes`, `model_registry`, `quality_presets`, `admin.py`) ; **pragma
  `# wama:redondance-ok — <raison>`** pour assumer explicitement un câblage déclaratif
  (mappings langue→voix, contrats de réglages utilisateur…) — jamais sans raison.
Lancer depuis Windows (`./venv_win/Scripts/python.exe`), comme `check_docs`.
**03/08, palier 1 du port anonymizer : les 5 dernières sont résorbées → « Aucune recopie
détectée », seuil nocturne `REDONDANCES_ASSUMEES = 0`** (toute trouvaille = nouvelle recopie).
**13/08 : 8 trouvailles apparues depuis (le vocabulaire de référence `imager.output_format`
s'est élargi, le détecteur n'a pas changé) → triage complet le jour même, retour à 0** :
1 résorption réelle (`_params` de la couche manifeste → domicile
`param_schema.declared_param_schemas()`, la déclaration COMPLÈTE tous-`*PARAMS_JSON` ;
validée par roundtrip 10 apps + corpus WSL2 à jour) ; anonymizer branché sur
`normalize_types` (app_registry) pour sa classification vidéo (2 sites — au passage la
recopie ratait flv/mpg/wmv…) ; `codeformer` exclu du scan (vendored, comme musetalk) ;
3 pragmas raisonnés (presets ffmpeg = info NOUVELLE par format ; capacités de sortie
converter et politique d'acceptation médiathèque = mêmes raisons que les lignes voisines
déjà triées).

**Déjà en place à réutiliser** : `check_app_conformity` (adoption), `check_docs` (intégrité
doc→code, 217 références), `manifest_roundtrip` (fidélité + round-trip ports), `manifest_export
--check` (corpus), `projection.studio_redundancy` (redondance APP_CATALOG⟷GENERIC_APPS).

### 16.10 Contrôles de SÉCURITÉ dans la nocturne — évaluation Aikido (2026-08-13)

**Contexte.** Fabien a soumis Aikido Security (plateforme SaaS belge : SCA/CVE, licences, secrets,
SAST, firewall runtime « Zen », gratuite pour l'open source — le repo est public donc éligible).
**Décision : équivalents LOCAUX d'abord**, dans le mécanisme de contrôle existant (scénarios
`consistency` de la nocturne), parce que (a) l'audit licences est déjà couvert EN MIEUX par
`license_audit` (Aikido ne voit pas les licences de poids de modèles), (b) les secrets sont déjà
purgés (historique réécrit 2026-07-23) — le besoin est la garde anti-récidive, pas le scan,
(c) un dashboard SaaS non relié à la nocturne serait un tableau de plus qui cesse d'être lu,
(d) « suggérer l'upgrade » est inapplicable sur la pile ML épinglée+patchée (`patches/`).

**✅ LIVRÉ (2026-08-13)** — deux commandes + leurs scénarios nocturnes, style cliquet :
- `manage.py check_dep_vulns` (`common.consistency.dep_vulns`) : CVE des paquets INSTALLÉS du
  venv courant via l'API OSV.dev (même base que pip-audit/Dependabot/Aikido), zéro dépendance
  nouvelle. Contrat = baseline versionnée `tools/security/osv_baseline.json` (une section par
  venv ; triage initial : 344 ids/venv_win, 354/venv_linux — surtout la pile ML) ; toute
  vulnérabilité nouvelle = rouge ; régénération = acte conscient (relire le diff git).
- `manage.py check_secret_leaks` (`common.consistency.secrets`) : gitleaks 8.30.1 (binaire
  provisionné par `scripts/fetch_security_tools.py`, git-ignoré) sur l'historique COMPLET
  (1034 commits ≈ 3 s, 0 fuite — réécriture du 23/07 confirmée empiriquement) + vérifie que le
  hook `scripts/git-hooks/pre-commit` (gitleaks sur le stagé) est installé et non dérivé :
  hook mort = ROUGE. Codes 3 = outillage/réseau absent → SKIP nocturne, pas un faux rouge.
  ⚠ **Trou relevé le 2026-10-12** : le hook ne voyait AUCUN de nos commits — la discipline
  multi-instances (`AGENTS.md`) commite par `git commit-tree`, qui n'exécute aucun hook ; seule
  la nocturne les balayait, après publication. ✅ Comblé le jour même, par des hooks GIT (donc
  valables pour tout agent et tout humain, pas pour un seul outil) : **`pre-push`** contrôle
  chaque commit qui part, quelle que soit sa fabrication (gitleaks + attribution), et
  **`commit-msg`** refuse une ligne d'attribution (`Co-Authored-By:`, « Generated with … ») dès
  `git commit`. Motifs : `scripts/git-hooks/attribution.pattern`, lus par les deux hooks ET par
  `check_secret_leaks`, qui vérifie désormais TOUS les hooks du dossier et l'absence
  d'attribution sur les branches (contrat 0 depuis la réécriture d'historique du 12/10).
  Configuration gitleaks versionnée : `.gitleaks.toml` (règles par défaut + une exception par
  ligne de faux positif lue).
- `manage.py check_tls_certificate` (`common.consistency.tls_certificate`, ajouté le 2026-11-10
  avec la redirection https) : jours restants au certificat que SERT le frontal, lu par une vraie
  poignée de main. Rouge à moins de 30 jours ; code 3 = frontal injoignable → SKIP.

**Dette actionnable relevée au triage initial (hors pile ML, upgrades patch-level possibles)** :
Django 5.2.6/5.2.8 (52-60 avis — patch release à passer au prochain palier de maintenance),
pillow 11.3.0 (36), aiohttp (48), cryptography, pyjwt, python-multipart, urllib3 1.26.20
(venv_win). À traiter par un palier d'upgrade AVEC smoke, jamais au fil de l'eau.

**⏳ Consigné, non ouvert (dans l'ordre de valeur)** :
1. **SAST local** (Opengrep, le fork open source de Semgrep qu'Aikido co-maintient — règles
   `p/django`) en 3ᵉ scénario `consistency`. À n'ouvrir QU'AVEC son triage initial (des dizaines
   de findings attendus sur 10 apps) — un scénario rouge en permanence devient aveugle.
2. **Aikido en second regard** : compte gratuit en lecture sur le repo public, si l'on veut le
   dashboard/auto-triage en plus de la nocturne. Compatible avec 1, pas un remplacement.
3. **Zen (firewall runtime Django)** : UNIQUEMENT au palier de déploiement exposé (§11), avec
   smoke gunicorn+Celery et question gouvernance RGPD (télémétrie vers le cloud Aikido) posée
   au labo. ~~Prématuré tant que WAMA n'est pas servi hors du poste.~~ *Condition réécrite le
   2026-11-10 (décision de Fabien), WAMA étant déjà servi sur le réseau interne : à ouvrir lors
   d'une ouverture hors du réseau de l'université, après accord RGPD du labo.* ⏳ Rien d'installé d'ici là.
4. **Réputation de paquet à l'ingest `library`** (esprit Safe Chain) : interroger OSV.dev au
   moment d'ingérer un manifeste `library` (LibreTranslate…) — s'ajoutera au pipeline
   d'ingest des manifestes, pas comme wrapper de pip.

### 16.11 ComfyUI — cartographie de ses backends de modèles (ouverte le 2026-10-06)

> Demande de Fabien (2026-10-06), à l'occasion de l'aperçu des latents de l'imager, dont les
> coefficients viennent de ComfyUI (`common/utils/latent_rgb_factors.py`) : *« ComfyUI est
> opensource et a des backends pour plein de modèles image/vidéo. Pour l'intégration/génération
> de modèles présents dans ComfyUI, ne pourrait-on pas inspecter les backends ComfyUI, s'en
> inspirer ou les intégrer selon ce qui est possible ? »* — méthode `/cartographie` : la
> connaissance AVANT toute implémentation. **Rien n'est décidé ici ; rien n'est implémenté.**

**Les trois voies à départager (hypothèses, pas des décisions)** :

| voie | ce qu'elle apporterait | ce qu'elle coûterait |
|---|---|---|
| **S'inspirer** — lire ses implémentations quand on écrit un backend WAMA | précision (formats de latents, déjà adopté), astuces mémoire, « voisins » pour le rôle LLM `backend` (marche B2, vivier) | lecture ; aucune dépendance |
| **Moteur externe** — serveur ComfyUI sans interface, piloté par son API, vu comme un moteur (patron Ollama / audio.cpp) | accès à beaucoup de modèles et de workflows | deux processus sur le GPU (gouverneur) ; autre rangement des poids (doublons) ; nœuds tiers = risque (« allowlist d'abord », §10.3 de la ROUTE) |
| **Vendoriser** des morceaux | indépendance vis-à-vis de diffusers pour une famille | lourd ; code GPL-3.0 à entretenir (compatible AGPL) |

**Tableau des passes** (ordre `/cartographie` §2) :

| passe | objet | qui | état |
|---|---|---|---|
| 0 | inventaire structurel, périmètre retenu/écarté | moi | ✅ 2026-10-06 |
| 1 | noyau des modèles : détection (`model_detection`, `supported_models`), base (`model_base`), chargement single-file / quantifié, gestion VRAM (`model_management`, `model_patcher`) | moi (lecture déléguée, 5 points revérifiés à la ligne) | ✅ 2026-10-06 |
| 2 | noyau d'extension : contrat des nœuds (`comfy_api` v3), nœuds tiers, exécution (`comfy_execution`) — sécurité comprise | moi | 🔄 volet « gestionnaire des nœuds tiers » (ComfyUI-Manager) fait le 2026-10-19, ci-dessous ; contrat des nœuds et exécution ⏳ |
| 3 | implémentations par famille (`comfy/ldm/<famille>`) recoupant le catalogue WAMA | wama-dev-ai (volume, lecture seule) | ⏳ — exige de la VRAM libre (WAMA arrêté : moment à choisir par Fabien) |
| 4 | variantes / portages (nœuds `comfy_extras` par famille) | wama-dev-ai | ⏳ |
| 5 | confrontation à WAMA (contrat de backend, routes d'intégration, gouverneur, marche B2) + plan ordonné, décisions Dn | moi | ⏳ |

**Passe 0 — faits (2026-10-06)** :
- Corpus `comfyui` déclaré à `wama-dev-ai/corpus.py` : clone en lecture seule HORS du dépôt,
  `D:\tmp\corpora\ComfyUI`, commit `7d9e5a045c13c563a5dcd18c617a985efa6332da` (2026-10-06) ;
  `corpus.py` → **580 fichiers retenus**.
- Volumes : 962 fichiers Python ; `comfy/` ≈ 125 000 lignes, `comfy_extras/` ≈ 63 000.
- Retenu : `comfy` (modèles, détection, chargement, VRAM, latents), `comfy_extras` (nœuds par
  famille), `comfy_api` (contrat des nœuds), `comfy_execution` (graphe, cache, progression).
  Écarté : serveur web et frontal (`app`, `api_server`, `middleware`, `blueprints`), nœuds des
  services d'API payants (`comfy_api_nodes`), base (`alembic_db`), tests, exemples.
- **48 familles** sous `comfy/ldm`, dont beaucoup recoupent le catalogue WAMA : `flux`,
  `qwen_image`/`qwen_image21`, `wan`, `lightricks` (LTX), `hunyuan_video`, `genmo` (Mochi),
  `cogvideo`, `cosmos`, `hidream` ; `sam3` (anonymizer), `yue2` et `ace` (composer), `seedvr`
  (agrandissement), `trellis2` / `hunyuan3d` / `triposplat` (studio 3D), `mmaudio`.
- À lire en passe 1 : le dépôt porte son propre aperçu des latents (`latent_preview.py`, racine,
  hors périmètre du corpus — le relire à part) et un `AGENTS.md` (veille des harnais :
  `WAMA_HARNESS.md`), ainsi qu'un `comfyui:QUANTIZATION.md`.

**Passe 1 — faits (2026-10-06)** — références `comfyui:<chemin>:<ligne>` au commit `7d9e5a04` ;
lecture faite par un agent, **cinq points revérifiés à la ligne** (marqués ✓) :
- **Détection par les POIDS, jamais par une config** : `model_detection.detect_unet_config`
  (`comfyui:comfy/model_detection.py:44`) lit des clés « signature » et des formes de tenseurs
  (Wan : `head.modulation`, `:735-789` ; Flux : `double_blocks…key_norm`, `:263`), puis
  `model_config_from_unet_config` prend la première classe de `supported_models.models` qui
  correspond — l'ORDRE de la liste départage (`comfyui:supported_models.py:2604-2631`). Une déclaration
  de modèle (`supported_models_base.BASE`, `:31-124`) porte : clés de correspondance, réglages
  d'échantillonnage, format de latents, dtypes, facteur mémoire, encodeurs de texte, préfixes
  du VAE et des encodeurs dans le checkpoint unique.
- ✓ **Les dossiers diffusers ne sont lus que partiellement, par un chargeur DÉPRÉCIÉ** :
  `comfyui:comfy/diffusers_load.py:12-19` ne connaît que `unet/`, `vae/`, `text_encoder/`,
  `text_encoder_2/` — ni `transformer/`, ni fichiers fragmentés ; nœud `DiffusersLoader`
  marqué `DEPRECATED` (`comfyui:nodes.py:661`). Le format natif est le **checkpoint en un fichier**
  (safetensors, `comfyui:comfy/sd.py:2159-2326`).
- **Quantification** native fp8 / nvfp4 / mxfp8 / int8 par le paquet externe `comfy-kitchen`
  (`comfyui:comfy/quant_ops.py:7-46, 201-265` ; `comfyui:QUANTIZATION.md`) — ✓ **aucun chargeur GGUF dans le
  cœur** (motif `gguf`, insensible à la casse, sur tout le dépôt : seulement `main.py`,
  `comfyui:utils/mime_types.py` et des tests ; GGUF = nœud tiers).
- ✓ **VRAM mesurée sur tout le GPU**, autres processus compris (`comfyui:model_management.py:1848`,
  `mem_get_info`), ✓ réserve fixe de 400 à 700 Mo pour « les autres applications »
  (`:877-885`, `--reserve-vram`), pression NVML par défaut, déchargement partiel puis complet
  (`free_memory`, `:893-937`). Il ne suppose donc pas posséder le GPU — mais **aucun protocole
  de coordination** au-delà de ces réserves.
- ✓ **Aperçu des latents** : sur la PRÉDICTION de l'image propre (`denoised`, `comfyui:samplers.py:1003`)
  et la PREMIÈRE image d'une vidéo (`comfyui:latent_preview.py:77-80`) ; TAESD si un petit décodeur est
  installé, sinon la projection linéaire. WAMA projette les latents BRUITÉS (seuls exposés par
  diffusers) — consigné comme reste en `ROUTE §F3b`.
- **Sans interface** : `POST /prompt` (graphe au format « API »), suivi par `/ws`, résultats par
  `/history/{id}` et `/view`, `POST /free` pour décharger, `POST /interrupt`
  (`comfyui:server.py:1138-1265`) ; écoute sur `127.0.0.1` par défaut (`comfyui:cli_args.py:63`).

**Ce que la passe 1 CORRIGE de nos hypothèses** :
- « **Moteur externe = accès immédiat** à beaucoup de modèles » : faux pour NOS poids. WAMA range
  ses modèles en dossiers HuggingFace au format diffusers (`AI-models/`), que ComfyUI ne lit que
  pour les UNet de la famille SD, par un chargeur déprécié. Pour Flux, Wan, LTX, Qwen-Image…, il
  faudrait des checkpoints en un fichier : **une seconde copie des poids** (plusieurs centaines
  de Go au parc actuel), ou une conversion.
- « Deux processus sur le GPU = conflit » : à nuancer. ComfyUI mesure la mémoire de tout le GPU
  et garde une réserve ; la cohabitation est possible, mais elle échappe au gouverneur de WAMA
  tant qu'elle n'y est pas déclarée (patron des réservations de MuseTalk/TalkingHead).
- « S'inspirer » se confirme comme la voie sans coût : la détection par les poids et les
  déclarations de `supported_models` sont exactement ce qu'un rôle `backend` (marche B2)
  gagnerait à lire comme voisins.

**Passe 2, volet gestionnaire — ComfyUI-Manager confronté à WAMA (2026-10-19)** — question de
Fabien : *« le model manager de ComfyUI a-t-il des choses intéressantes à s'inspirer par rapport à
WAMA ? »*. ⚠ Source : le README officiel du gestionnaire (`github.com/comfy-org/ComfyUI-Manager`),
sa page de configuration (`docs.comfy.org/manager/configuration`) et le wiki d'installation des
nœuds — **pas son code** (dépôt distinct du cœur, hors du corpus `comfyui` de la passe 0). Les
lignes WAMA sont, elles, lues dans le code. **Rien n'est décidé ; rien n'est implémenté.**

*Ce que WAMA fait déjà, souvent plus strictement* :

| gestionnaire ComfyUI | WAMA |
|---|---|
| installe depuis une adresse Git ou par pip libre, permis sur un accès local selon le niveau de sécurité | refusé par principe : PyPI par nom, version exacte, ni `git+`, ni adresse, ni option (`model_installer.py:2143`, `pip_spec_error` ; verrous `§16.7`) |
| liste noire des rétrogradations, versions épinglées remises au démarrage (`pip_auto_fix`) | simulation `pip install --dry-run` AVANT, avec les mêmes contraintes, qui liste et refuse les rétrogradations (`model_installer.py:2332`) |
| statut « Try Install » (installation non garantie) | `AIModel.is_installable` (`model_manager/models.py:1066`) |
| « Fetch Updates » sans appliquer | prospection : « MAJ proposée », jugée puis validée par un humain |
| ligne de commande `cm-cli` | `pull_model`, `install_library`, outils de l'assistant |
| « installer les nœuds manquants » d'un workflow | au LANCEMENT, la route installe le modèle absent, prévient, la tâche attend (`studio/gpu_tasks.py:34-41` ; un nœud d'app passe par l'outil de l'app, `generic_runner.py:358`, `:376`, donc par son squelette — règle `AGENTS.md` « par la route ») |
| un nœud recréé garde les liens dont le nom correspond | un graphe ancien relie par identifiant de port, puis par rôle, puis au premier port (`wama-studio.js:726-732`) |

*Pistes à garder (hypothèses, chacune avec la ligne WAMA qui montre l'écart)* :
1. **Niveau de risque par GESTE.** Le gestionnaire classe ses actions (élevé : un poids qui n'est
   pas en `.safetensors` et hors de sa liste). WAMA décide par rôle du compte, et garde un `.pt`
   sans jumeau `.safetensors` (`model_installer.py:180-199`) ; or un `.pt`/`.bin` est du pickle,
   donc du code exécuté au chargement (`weights_metadata.py:110-120` ne le lit que sous
   `AI_MODELS_DIR`). Piste : « format pickle hors catalogue = geste à risque », dit à l'installation.
2. **Relevé de l'état pip avant chaque installation réelle**, pour annuler en un geste (le
   gestionnaire photographie avant « Update All » et restaure au redémarrage). WAMA date ses
   installations (`InstallEvent`, `model_manager/models.py:1339`) mais ne sait revenir en arrière
   que pour un modèle Ollama remplacé (`model_installer.py:1496-1526`).
3. **Vulnérabilités vérifiées AVANT d'installer**, pas seulement la nuit. `check_dep_vulns`
   interroge OSV.dev sur les paquets DÉJÀ installés (`mecanismes.py:996-1001`), lancé par la
   nocturne (`nightly_scenarios.py:192`) ; la simulation de la piste ci-dessus connaît les versions
   à venir et pourrait poser la même question.
4. **Dire ce qui manque à l'OUVERTURE d'un pipeline** (le gestionnaire liste les nœuds absents à
   l'import d'un workflow). Vérifié au studio le 2026-10-19 :
   - il n'existe **aucun import de pipeline venu d'ailleurs** : pas de route d'import
     (`studio/urls.py`), `manifests/pipelines/` = corpus EXPORTÉ du code, systèmes seuls
     (`manifest_export.py:42-47`, `:65-67`). ⚠ Mais le PARTAGE arrive : depuis l'étape 4 de
     `§29` (même jour, `f2060880`), `StudioPipeline` hérite de `ScopedVisibility`
     (`studio/models.py:29`) — le geste « Partager » d'un pipeline reste à poser
     (`WAMA_COLLABORATION.md`, marche 4) ;
   - ⚠ **et un nœud que la palette ne connaissait pas disparaissait EN SILENCE à l'ouverture**
     (constat du matin) : `addNode` rendait `null`, `loadGraph` sautait le nœud et ses liens. La
     palette filtre par accès à l'app et exécutabilité, une fonction suivant l'app qui la porte :
     ouvrir le sien après une perte d'accès — ou, demain, un pipeline partagé — l'amputait sans le
     dire, et l'enregistrer sous le même nom (`views.py:96`, mise à jour par nom) effaçait le nœud
     en base. (Un pipeline DÉCLARÉ dont un nœud est fermé au compte n'est, lui, plus proposé du
     tout depuis l'étape 4 : `_declared_pipelines`.)
     ✅ **Corrigé le 2026-10-19 (GO Fabien, après le commit de l'étape 4)** :
     - le canvas GARDE le nœud, marqué « indisponible pour ce compte », réglages et liens intacts
       — sa description se lit du graphe seul, ses liens disent ses ports
       (`wama-studio.js:844`, `describeUnavailable` ; `addNode`, `:308`) — et l'ouverture le dit
       (`warnUnavailable`, `:917` : pipeline ouvert ET brouillon restauré) ;
     - le lancement le refuse d'avance, relié ou non, par la MÊME règle que la palette : la
       construction de la palette est sortie d'`api_nodes` (`studio/services/palette.py:24`,
       `palette_nodes`) et `launch_graph` la lit (`launch.py:179`) — non accessible à ce compte,
       app non exécutable, ou inconnu de WAMA. Avant : une app fermée n'était refusée qu'au milieu
       du run (`execute_tool`), une fonction inconnue non reliée faisait échouer la tâche ;
     - garde : `studio/tests/tests_unavailable_nodes.py` (6 tests, dont la description exécutée sous
       V8) ; cinq contre-épreuves, rouges.
     ✅ **La raison s'affiche SUR le nœud (décision de Fabien, 2026-10-19)** — elle n'était connue
     qu'au lancement. Une seule règle, lue des deux côtés : `palette.unavailable_reason`
     (`studio/services/palette.py:126`) rend `{code, label, message}` — le `message` est la phrase
     du refus au lancement, qui la lit désormais (`launch.py:179`) ; le canvas la demande à
     l'ouverture (`api/nodes/unavailable/`, `views.py:57`) et la pose sous l'en-tête du nœud, dans
     l'infobulle de son badge et dans l'inspecteur (`explainUnavailable`, `wama-studio.js:898`).
     Elle se garde pour la page : annuler / rétablir reconstruit le nœud sans la redemander.
     Garde : 3 tests de plus (9) ; quatre contre-épreuves, rouges (raison aveuglée, ligne non
     posée, raison oubliée à la reconstruction, `addNode` sans ligne).
5. **Mode réseau déclaré** (public / privé / hors-ligne) et relais pour Hugging Face et GitHub
   (`HF_ENDPOINT`, `GITHUB_ENDPOINT`) — utile derrière un proxy ou sans Internet ; aucune
   occurrence dans `wama/settings.py`. Secondaire.

*À ne PAS reprendre* : l'exécution automatique de l'`install.py` d'une extension (code arbitraire,
sans relecture) ; l'installation par adresse Git, le pip libre, un registre communautaire ouvert
(morts aux verrous `§16.7`) ; le niveau `weak`, que les guides font activer pour « débloquer » une
installation et qui retire toutes les protections d'un coup.

---

## 17. Capacité détection open-vocabulary — brique commune + LocateAnything (ouvert 2026-07-27)

> Décision (évaluation session 2026-07-27) : intégrer **NVIDIA LocateAnything-3B** comme
> **complément** de YOLO/SAM3 (pas remplaçant), en **capability-first** (règle §16.6 : pas d'app
> dédiée tant que le besoin récurrent n'est pas démontré).

**Le modèle** : VLM détecteur (MoonViT-SO-400M MIT + pont MLP + Qwen2.5-3B-Instruct) qui GÉNÈRE les
boîtes en tokens (`<box><x1><y1><x2><y2></box>`, coordonnées 0–1000). Tâches : detect (catégories
libres), ground_single/multi (referring expressions), point, detect_text, ground_gui. ~8 Go BF16
(4B params réels). Backend officiel = transformers 4.57.1 + `trust_remote_code` (venv_linux à
4.57.6 — écart mineur, tester AVANT de créer un venv isolé) ; TensorRT-LLM/Triton non supportés ;
Linux only (WSL2 OK). `generation_mode="hybrid"` + `max_new_tokens=8192` recommandés.

> ✅ **2026-09-08 — LA QUESTION DU VENV ISOLÉ EST TRANCHÉE : il n'en faut pas.** Ce paragraphe
> demandait de « tester AVANT de créer un venv isolé » ; le test est fait, sans charger un seul
> poids : `AutoConfig.from_pretrained(<snapshot local>, trust_remote_code=True)` rend
> `LocateAnythingConfig` avec le venv_linux actuel (transformers 4.57.6). L'écart à la pin
> officielle 4.57.1 n'a aucune conséquence.
> **Le backend est écrit** — `wama/common/backends/locate_anything_backend.py`, au contrat commun,
> qui ADAPTE la classe officielle NVIDIA gardée verbatim dans `scripts/locate_anything_worker.py`
> (« ne pas modifier ») et rend déjà la forme NORMALISÉE de l'étape 2 : `{boxes, answer, task}`
> en pixels. Le dossier des poids est désormais DÉCLARÉ (`MODEL_PATHS['vision']['locate_anything']`)
> au lieu d'être reconstruit ; il existait sans déclaration depuis le PoC du 27/07.
> ⚠ **NON ÉPROUVÉ DE BOUT EN BOUT** : ~9 Go de VRAM, et aucune charge GPU n'est lancée depuis le
> poste de dev (crashs hôte, cf. l'étape 1 ci-dessous, toujours SUSPENDUE). Sont vérifiés : la
> résolution modèle→backend, la disponibilité, la présence des poids, la résolution de la config,
> les refus d'entrée. Ne le sont pas : `load()` et `process()` en conditions réelles.
> ⚠ **C'est le SEUL des 6 modèles prospectés sans backend qui soit chargeable ici** — les autres
> (canary, parakeet, PP-DocLayout, FastWan, ACE-Step) exigent `transformers 5.x` ou un toolkit
> absent, et l'installation est refusée par le verrou : c'est une DÉCISION de venv, pas du code.
> ⚠ *Périmé* *(relevé du 2026-10-26)* : Canary et Parakeet sont servis par `nemo_asr_backend` depuis le 2026-09-28
> (`801ba9a5`), FastWan sélectionnable depuis le 16/09 (`14983834`) ; restent sans backend
> PP-DocLayout et ACE-Step.
> ↳ *(relevé du 2026-12-26 : éprouvé en conditions réelles le 24/11 (§17quater).)*

**⚠ Licence NVIDIA NON-COMMERCIALE** (+ Qwen Research License sur le LLM) : OK recherche Lescot,
**EXCLU pour livrables partenaires ou valorisation**. → Conséquence architecturale : déclarer
`license` en **métadonnée** (`AIModel`/`capabilities`) pour que `select_model()`/Studio filtrent ou
avertissent — métadonnée-driven, pas mémoire humaine.

**⚠ Latence VLM** (~1,5–7 s/image sur 3090 selon mode) : JAMAIS per-frame vidéo. Usages viables :
image unique, keyframes fenêtrés (patron `sam3_fps`), **auto-labeling/distillation** de classes
rares vers des YOLO spécialisés (le goulot actuel des modèles faces/plates).

**Séquencement** :
1. **PoC standalone** — `scripts/poc_locate_anything.py` + `scripts/locate_anything_worker.py`
   (poids dans `AI-models/models/vision/locate-anything/`, HF_HUB_CACHE posé avant import).
   ⚠ **2026-07-27 : partie GPU SUSPENDUE sur le poste dev** — 3 crashs hôte (hang GPU-PV WSL2,
   bug ouvert MS WSL #40732 : pression d'allocation CUDA → kernel panic Hyper-V). Déjà validés :
   compat transformers 4.57.6, chargement CPU (11 s), chargement CUDA (≈60 s, 7,3 Go VRAM).
   Valider l'inférence (qualité + latence sur cas anonymizer écrans/badges/documents + échantillon
   cam_analyzer) sur **Linux natif (serveur R760xa) ou venv Windows natif** — pas via WSL2 ici.
   ↳ *(relevé du 2026-12-26 : suspension levée de fait, l'essai GPU a eu lieu le 24/11 (§17quater).)*
2. 🔄 *(2026-10-26 : contrat `DetectionBackend`/`FrameDetectionBackend` + document `detections`
   communs, `82a82606`, `561c5719` — SAM3, EgoBlur, RT-DETR y sont ; 🔄 *(relevé du 2026-12-26 :
   LocateAnything est sous le contrat depuis le 19/11 ; `sam3_road_analyzer` appelle la brique commune
   mais n'est pas encore sous le contrat.)* `sam3_road_analyzer` du
   cam_analyzer et LocateAnything.)* **Brique commune détection** dans `wama/common/` — contrat `BaseModelBackend`, sortie normalisée
   `{bbox, label, confidence, mask?, track_id?}`, en y absorbant D'ABORD les 2 wrappers SAM3
   dupliqués (`common/backends/sam3_processor.py` — au substrat depuis le 2026-09-07 — +
   `cam_analyzer/utils/sam3_road_analyzer.py`, dont l'import cross-app est soldé par ce
   déplacement). LocateAnything = backend supplémentaire.
3. 🔄 *(graine : `anonymizer.detect`, sortie `detections`, liée à l'app ; ⏳ la fonction pure image +
   prompt)* **Manifeste `function`** « détection open-vocabulary » — port de sortie `DataType.DETECTIONS`,
   entrée `image + prompt` (champ déclaré dans `PROMPT_TARGETS`) = 1er nœud Studio natif.
4. **App detector** = UI prompt-first + file PAR-DESSUS la fonction — APRÈS anonymizer/imager, et
   seulement si l'usage via assistant/Studio le justifie (§16.6).

### 17bis. Detector — périmètre précisé par Fabien (2026-08-13)

**Ce que l'app doit permettre** : détecter/segmenter/localiser, puis **retirer, remplacer ou
déplacer un objet** — changer la couleur d'un feu tricolore, substituer un panneau — et
**fabriquer des séquences vidéo modifiées à partir de séquences réelles**, pilotées par une
**description en langage naturel**. Finalité : produire de façon automatisée des **supports
présentés à des participants** (recherche SHS). Inclut in-painting / out-painting / retouche.

⚠ **App SÉPARÉE de l'anonymizer, et pas pour des raisons d'organisation.** L'anonymizer
**détruit** de l'information de façon irréversible ; sa garantie est « rien d'identifiable ne
subsiste ». Le Detector **fabrique** du contenu ; sa garantie est inverse — « la modification est
délibérée et **traçable comme synthétique** ». Pour un support montré à des participants, cette
traçabilité est une exigence méthodologique, pas un confort. Deux promesses contradictoires ne
tiennent pas dans une même app.

**Ce qui est DÉJÀ commun** (acquis du 2026-08-12/13, rien à faire) : la couverture multi-modèles
(`common/services/model_coverage.py`) et le vocabulaire de classes avec ses alias
(`formes_equivalentes`).

**LA COUTURE À EXTRAIRE, le jour où le Detector existe** — et pas avant :
`common/backends/anonymize.py` (au substrat depuis le 2026-09-07) porte désormais un moteur *un décodage, N modèles, union des zones
frame par frame*, plus le **suivi de piste et l'interpolation**. C'est exactement ce qu'exige un
objet **déplacé** ou un feu **changé** de façon cohérente d'une frame à l'autre. La couture est
nette : **une fonction qui rend, par frame, l'image et les zones — l'appelant décide quoi en
faire.** L'anonymizer floute ; le Detector remplace.
✅ *Couture posée le 2026-10-04* (`82a82606`), sans attendre le Detector : la détection rend un
document `detections` commun (`common/utils/detections.py`) que le floutage relit.

✅ *(relevé du 2026-12-26 : livré du 05 au 07/12 (zone, rang de place, rectangle sur le lecteur, boîte
3D, `848ba4688`) ; restent l'estompage par profondeur sur le lecteur, une piste d'images clés pour les
plages de la zone et un rang de place sans zone.)* **DIRE OÙ SONT LES OBJETS — idée de Fabien
(2026-12-04), rien de construit** : « on a fait la profondeur ; on pourrait
ajouter un curseur pour la largeur et un pour la hauteur de l'image, à double poignée aussi, et pouvoir préciser en
langage naturel : floute la 2ᵉ personne la plus à droite. Un outil commun, peut-être dans le monde Data ? »
· *Ce qui existe* (lu au code) : la profondeur (curseur `blur_depth_span`, type commun `interval` à deux poignées,
  bouts ouverts, « hors de la plage ») ; quatre RANGS (`detection_attributes.RANKS` : le plus proche, le plus lointain,
  le plus grand, le plus petit), le PREMIER seulement ; l'appartenance (« le visage de la personne en rouge »). Ni
  gauche, droite, haut, bas, ni « deuxième » : ces mots ne sont connus que pour ne pas être pris pour un nom propre.
· *La doctrine est déjà écrite* : le spatial n'est pas un mode, c'est une COLONNE DÉRIVÉE suivie des conditions
  existantes ; une zone rectangulaire est un ET de bornes (`WAMA_DATA_WORLD §9septies.3` et `.6`).
· *Proposition* : deux mesures de plus par objet, la place de son centre en largeur et en hauteur (0–100 % de l'image),
  toujours disponibles (aucun modèle, aucune qualification). Elles servent trois fois : deux curseurs `interval` ;
  quatre rangs de plus (le plus à gauche, à droite, en haut, en bas) ; et un NUMÉRO de rang, valable pour tous les
  rangs (« la 2ᵉ plus à droite », « les deux plus proches »). Le calcul au monde Data (`functions/geometry/shapes.py`, où
  vivent `box_iou` et `box_centre_inside`), les mots et la sélection au commun, l'anonymizer en lecteur — le
  Detector prévu et le cam_analyzer en héritent. Sur la page d'édition, les deux curseurs sont UN rectangle qu'on
  pourrait tracer sur l'image.
· *Décidé par Fabien (2026-12-05)* : en VIDÉO, « la 2ᵉ plus à droite » se choisit sur l'image MONTRÉE, puis cette
  personne est suivie ; un objet à cheval sur le bord de la zone se juge à son CENTRE ; tout est relatif à l'IMAGE
  (comparer les objets entre eux, « à droite de la voiture » : plus tard, si utile). Sous « Inverser », un rang se
  prouve aussi parmi les objets proches du seuil — un « 2ᵉ » dépend donc de ce que le détecteur a manqué.
· *Le centre d'un objet SEGMENTÉ* (sa question) : le centre de gravité de sa surface (tous ses morceaux, chacun pesé
  par son aire) ; celui de la boîte quand la détection n'a pas de contour. Un bras tendu ou une miette de masque
  déplacent la boîte, presque pas la surface. Aucune brique ne le calcule (`detections._center` : la boîte) : elle
  naît dans `geometry/shapes.py`.
· *Les trois curseurs en UNE présentation* (son idée, proposé) : une boîte en perspective dont la face avant est
  l'image — largeur en bas, hauteur sur le côté, profondeur sur l'arête qui fuit —, le volume choisi teinté dedans et
  les objets du document en points à leur place. Ce n'est qu'un RENDU : les réglages restent trois `interval`
  (assistant, lots, manifeste, versions inchangés), l'app déclare au groupe quels réglages sont les trois axes. Sans
  profondeur mesurée, la boîte est un rectangle ; les curseurs restent dessous, pour le clavier et la valeur exacte.
  Sur le lecteur, la largeur et la hauteur se montrent en rectangle (traçable sur la page d'édition) et ce qui est
  hors de la plage de profondeur s'estompe.
· *Décidé par Fabien (2026-12-05, suite, puis PRÉCISÉ le même jour)* : en VIDÉO, l'objet se juge sur l'image où
  l'utilisateur DÉFINIT la zone ; il est alors flouté sur toute la vidéo, tant qu'il est présent. Un objet absent de
  cette image, ou qui n'entre dans la zone que sur une autre image, n'est PAS pris en compte — « sinon tous les
  objets qui se déplacent de gauche à droite seraient floutés s'ils entrent tous à un moment donné dans la zone ».
  Les images clés (`ROUTE §10.7.15`) affineront : une zone ajustée au fil du temps, chaque image clé jugée sur la
  sienne.
· ✅ **Livré le 2026-12-05** (première marche de la position) :
  - le centre d'une forme : `wama_data/functions/geometry/shapes.py::shape_centre` (la surface, chaque morceau
    pesé par son aire ; la boîte sans contour) ;
  - la place d'un objet, en % de l'image : `detections.position_of` ; l'image de référence
    (`reference_frame`, `reference_positions`) ;
  - la ZONE : `detections.within_zone`, deux plages en ET, l'objet choisi sur l'image de référence puis suivi
    (`object_keys`), une zone posée à la main toujours gardée ;
  - quatre rangs de place (`leftmost`, `rightmost`, `topmost`, `bottommost`, `detection_attributes.RANKS`), choisis
    UNE fois sur l'image de référence puis suivis (`_chosen_by_place` — deux détecteurs sur la même personne n'en
    font qu'une, SUR UNE MÊME IMAGE — deux personnes vues au même endroit à deux moments restent deux), y compris
    sous « Inverser » et dans une exception ; des places égales partagent leur rang (le doute garde, comme les
    autres rangs) ; un NUMÉRO (`nth`) et un NOMBRE (`count`) pour TOUS les rangs, lus dans la consigne (« second
    rightmost person », « 2nd person from the right », « two nearest cars », `read_request` — derrière une
    relation, « face of the second person from the right », le rang reste à la personne) ;
  - le type commun `interval` garde l'image où il a été réglé : `Param.on_image`, la valeur porte `time`
    (secondes — la marque d'un ÉVÉNEMENT de l'axe, `catalog/marks.py`, la même forme dans les trois mondes) ;
    ✅ la page qui MONTRE l'image l'écrit (le temps du média de l'axe partagé, `brick-item-settings.js`,
    `opts.imageTime` de `WamaParams`), et les plages `on_image` d'un même formulaire partagent ce temps : la
    largeur et la hauteur sont jugées sur l'image où la zone a été réglée en dernier ; ailleurs (la ⚙ d'une
    card) bouger une poignée garde le temps qu'elle avait ; le curseur dit sur quelle image il se juge ;
    l'assistant reçoit la forme (`"time"`, `tool_api`) ;
  - l'Anonymizer : « Largeur floutée » et « Hauteur floutée » (`blur_x_span`, `blur_y_span`, migration 0053),
    appliquées par `blur_selection` ; la console dit la zone et l'image sur laquelle elle est jugée.
  Gardes : `tests_detections.PlaceInTheImageTest` (9), `tests_item_settings_contract.IntervalCoercionTest`
  (`on_image`), `tests_wama_params_fields` (le temps écrit, partagé), `tests_mcp_server` (la forme dite à
  l'assistant) ; contre-épreuves rouges (zone jugée à chaque image, rang classé image par image, jumelles non
  réunies ou réunies d'une image à l'autre, égalités départagées, centre = boîte, temps perdu, non partagé,
  infini, vidéo sans cadence, rang remonté à travers une relation, assistant non prévenu). Relu par un relecteur
  neuf le soir même : ces correctifs viennent de lui.
  ✅ **Le rectangle sur le lecteur, livré le 2026-12-06** :
  - la zone se DÉCLARE : `Param.image_axis` (`"x"` largeur, `"y"` hauteur, `param_schema.IMAGE_AXES`), sur
    une plage `interval` jugée sur une image ; lue par `process_pipeline.declared_zone` (le floutage de
    l'Anonymizer n'écrit plus le nom de ses deux réglages) et `item_zone` (la zone d'un élément, servie
    avec la surcouche de l'aperçu, à côté des seuils) ;
  - UN dessin : `WamaPreviewOverlay.drawZone` (ce qui est hors de la zone estompé, son bord en
    pointillé ; une plage inversée donne deux bandes sur son axe), sur l'aperçu de la card et sur la page
    d'édition (`brick-image-boxes.js`), qui la suit EN DIRECT pendant qu'on bouge les poignées (bus
    `zone`, demandé par `zone-request`) ;
  - la tracer : l'outil « Tracer la zone » de la page d'édition (visible quand la brique des réglages
    rend les deux plages modifiables) pose la largeur et la hauteur d'un rectangle, sur l'image ARRÊTÉE
    (`zone-set`, `WamaParams.placeInterval` : le chemin d'une poignée bougée — image montrée retenue,
    « Inverser » décoché, enregistrement commun).
  Gardes : `tests_cap_from_js.PreviewOverlayTest` (navigateur et serveur jugent la même zone ; le
  dessin), `tests_item_settings_contract` (`item_zone` ; toute déclaration d'axe est une plage jugée sur
  une image, une par axe), `tests_wama_params_fields` (`placeInterval`), `anonymizer.tests_task` (le
  floutage lit la zone déclarée).
  ✅ **La boîte 3D, livrée le 2026-12-07** (son idée du 2026-12-04, telle que proposée ci-dessus) :
  - la profondeur est le TROISIÈME axe déclaré : `Param.image_axis="z"` (`param_schema.IMAGE_AXES`, les axes
    du plan de l'image étant `PLANE_AXES`) ; elle se juge par objet, sans image (`on_image` réservé à la
    largeur et à la hauteur, garde du contrat). `declared_zone` rend les trois axes ; le floutage et la
    traduction de la plage à la qualification lisent la profondeur par sa déclaration, plus par son nom ;
    `item_zone` (le rectangle du lecteur) garde le plan seul ;
  - les OBJETS : une propriété de la sortie, `detections.object_places` (`[[x, y, z]]`, un point par objet à
    sa première image, sa profondeur telle que le curseur la lit, au plus `PLACES_SHOWN`), servie au schéma
    d'UN élément par `Param.places_from` (`item_schema_choices`, comme `options_from`) ;
  - le RENDU : `WamaParams.placeBoxSvg`, posé au-dessus du premier curseur d'axe partout où les réglages se
    rendent (la ⚙ d'une card, la page d'édition) et redessiné à chaque mouvement d'une poignée (une zone
    tracée sur l'image comprise) — la face avant est l'image, le volume gardé teinté (un pavé par partie
    gardée : « Inverser » en donne deux), les objets en points, pleins quand ils sont dans la sélection, la
    profondeur lue sur la piste du curseur (logarithmique en mètres). Sans profondeur mesurée, un
    rectangle ; sans objets, pas de boîte. Les curseurs restent la valeur.
  Gardes : `tests_wama_params_fields` (le dessin, sa place, il suit les poignées), `tests_detections`
  (`object_places`), `tests_process_pipeline` (`places` servis), `tests_item_settings_contract` (trois axes,
  le plan seul au lecteur ; la profondeur ne se juge pas sur une image), `anonymizer.tests_task` (le
  floutage et la qualification lisent la profondeur déclarée) ; douze contre-épreuves rouges.
  ⏳ Restes : sur le LECTEUR, estomper les objets hors de la plage de profondeur — le navigateur doit
  connaître la profondeur de chaque OBJET telle que le floutage la juge (la médiane sur sa piste,
  `_object_measures`), donc la recevoir du serveur, et la lire sur la piste de chaque détection montrée ;
  aucune qualification avec profondeur n'existe encore sur la base réelle pour en mesurer le coût. Puis les
  images clés — ✅ 2026-12-06, marche 1 (`ROUTE §10.7.15` ①) : l'INTENSITÉ du flou varie déjà dans le temps
  (`blur_ratio`, honorée image par image) ; les plages de la zone n'ont pas encore de piste. La boîte est un RENDU : la tracer à la souris (tirer une face) n'est pas fait. L'affichage
  de la zone n'a pas encore de bascule : il entrera dans le profil de surcouches.
  ⏳ Un rang de place SANS zone n'a pas d'image à lui : il emprunte le temps de la zone (`reference_time`), sinon
  chaque objet à sa première image — la consigne est un texte, aucune page ne lui pose d'image.
  ⚠ Un objet choisi l'est par sa CLÉ de suivi (`object_keys`) : une piste rompue (occultation plus longue que
  l'interpolation) donne une clé neuve, que la zone ne reprend pas — le même cas que la plage de profondeur.
  ⚠ Conséquence assumée de la décision : une personne qui apparaît APRÈS l'image de référence n'est pas floutée
  par la zone (elle l'est sous « Inverser », où la zone dit ce qui reste net).
· L'affichage de la zone et des autres couches sur les lecteurs : `WAMA_VOLETS §3-ter`, « CE QU'UN LECTEUR MONTRE ».
↳ *(relevé du 2026-12-26 : bascule livrée le 19/12 (`4a191c099`, `OverlayLayer('zone')`), une couche
commune au choix du compte.)*

⏳ **FILTRE PAR FORME — idée de Fabien (2026-12-04), rien de construit, « on verra plus tard »** : choisir des objets par leur forme
(rond, triangle, octogone…) dans une GRILLE de formes, surtout pour les panneaux. Vérifié le même jour : la
qualification mesure couleur, taille, plan et profondeur (`common/utils/detection_attributes.py`, `COLORS`,
`SIZES`, `PLANES`), jamais une forme. Pistes, à décider avec lui :
- un vocabulaire de plus à côté des trois autres (`SHAPES`), mesuré à la même étape et rangé dans `attrs` : la
  sélection, « sauf… », « Compris : » et les conditions le liraient comme les autres ; la grille n'est que la
  façon de le choisir ;
- mesurable sur un CONTOUR seulement (SAM3, segmentation) : une boîte est toujours un rectangle. Un panneau vu
  de biais est déformé (un rond devient une ellipse), un panneau lointain ou à demi caché ne dit rien : la forme
  se tait dans ce cas, comme une couleur trop petite ;
- pour un panneau routier, la forme donne la FAMILLE (triangle : danger ; rond : interdiction ou obligation, la
  couleur les sépare ; octogone : stop), pas le panneau : lequel exactement relève d'un modèle entraîné
  dessus. À mesurer sur de vraies images de panneaux avant tout écran.

⚠ **NE PAS extraire par anticipation.** C'est précisément ce qui a produit `couvrir_classes` :
brique excellente, écrite pour un besoin réel, restée **sans consommateur pendant 8 jours** parce
qu'on ne savait pas encore ce que l'appelant demanderait à une frame (masque ? boîte ? piste ?
profondeur ?). Extraire au **second consommateur** : la couture étant identifiée, ce sera une
heure, pas une redécouverte.

**Le floutage dans les fonctions du monde Data** (cf. `WAMA_DATA_FUNCTION_CARDS.md`) : oui, mais
**la primitive seulement** — `blur_detection` / `blur_segmentation` (*`blur_detections` /
`blur_shapes` depuis le 2026-10-05, `b760859b`*), déjà isolées dans
`wama/common/utils/blur_utils.py` (remonté au commun le 07/09), à E/S typées. L'*anonymisation* n'est pas une fonction : c'est
une chaîne détecter → suivre → interpoler → flouter → ré-encoder.

**Points d'appui existants** : **SAM3** est déjà dans l'anonymizer et **pilotable par prompt
texte** (c'est l'entrée « langage naturel ») ; **LocateAnything** est cadré ci-dessus pour le
vocabulaire ouvert (poids non téléchargés, GPU suspendu sur ce poste — *poids présents,
`MODEL_PATHS['vision']['locate_anything']`, backend écrit le 2026-09-08*).

**Bénéficiaires** : anonymizer (le sélecteur maison de 1 140 l. a déjà fondu — voir
`PROJECT_STATUS §REPRISE 2026-08-13` : `parallel_detection.py` ne garde plus que la DÉCISION, un
open-vocab supprimerait le reste du problème de couverture de classes), cam_analyzer
(auto-labeling, requêtes fenêtrées), **detector** (ci-dessus).

**Alternatives libres** si la licence bloque : YOLO-World, MM-Grounding-DINO (Apache-2.0), OWLv2 —
la brique (2) est agnostique au backend, l'investissement reste bon dans tous les cas.

**🔄 *(relevé du 2026-12-26 : dépassé, A.5, B et C sont livrés en novembre ; restent la suppression ou le
remplacement d'un objet (décision 3) et les ⏳ nommés plus bas.)* État au 2026-09-27 — désignation par
classes / par description (chantier anonymizer, décisions
de Fabien)** :
- L'anonymizer DÉSIGNE ce qu'il floute par un MODE déclaré (`app_modes`, `mode_param =
  target_mode`) : **Classes** (modèles à classes) ou **Description** (modèles qui consomment un
  prompt) — ex-« YOLO/SAM3 », qui confondait la désignation et le résultat. Le résultat (boîte /
  contour) reste au curseur rapide ↔ qualité en « auto » (segmentation à partir de 50), au choix
  du modèle sinon ; le menu est tiré du catalogue, `detect` + `segment`, groupé par tâche.
- **LocateAnything** : capacités complétées au catalogue (`inputs_required` + prompt,
  `text_promptable`) — mais **PAS proposé dans l'anonymizer** tant que trois conditions ne sont pas
  levées : branché au moteur de floutage (qui ne consomme que YOLO et SAM3 — *et depuis le
  2026-10-10 EgoBlur et RT-DETR via `FrameDetectionBackend`, `561c5719` ; LocateAnything n'en
  hérite pas encore*), éprouvé de bout en
  bout sur GPU (jamais tourné sur ce poste), et grisé pour la VIDÉO par sa latence (1,5–7 s/image).
  🔄 *2026-11-19 (décision de Fabien)* : condition 1 levée — `FrameDetectionBackend`, proposé en
  mode Description (tâche `zero-shot-object-detection` ouverte au menu), servi par l'ensemble
  commun ; la vidéo n'est plus grisée mais DÉCIMÉE (une image par seconde par défaut, réglage de
  card). ✅ *(relevé du 2026-12-26 : levée le 24/11, LocateAnything a tourné sur GPU (150 images, 9,4 Go,
  29,6 s par image).)* condition 2 : jamais tourné sur GPU (crashs hôte de juillet — essai sur feu
  vert). §17quater.
  ✅ *2026-11-24 (feu vert de Fabien, alimentation changée)* : condition 2 levée — 150 images du banc
  de visages tournées sans plantage, 9,4 Go de mémoire vidéo ; mais **29,6 s par image** mesurées sur
  des foules (la génération s'allonge avec le nombre d'objets), loin des 1,5–7 s annoncés. §17quater.
- **pose / classify / obb** : hors du menu de l'anonymizer (filtre par tâche, rien de supprimé) ;
  ils restent au catalogue pour le Detector — qui devra les chercher PAR TÂCHE, pas par app (leur
  `source` est encore `anonymizer`, héritage du rangement des poids).
- **Piste (non ouverte) — flouter des PARTIES DU CORPS par la pose** : un modèle de pose ne
  découpe pas la silhouette, il place 17 points (nez, yeux, oreilles, épaules, poignets…) et une
  boîte par personne. On pourrait en DÉDUIRE des zones — la tête depuis les cinq points du visage
  quand un détecteur de visages échoue (profil, distance), une main… : une 3ᵉ désignation
  (« parties du corps »), avec un travail moteur (points → zones). Pour une silhouette entière, la
  segmentation de la classe « personne » fait déjà mieux.

### 17quater. Anonymizer — DÉCRIRE ce qu'on anonymise, les classes en avancé (2026-11-19) 🔄

> Fabien, 2026-11-19 : *« laisser la sélection des classes telle qu'elle est faite actuellement en
> avancé et universaliser/uniformiser le fonctionnement par description […] l'utilisateur n'a qu'à
> écrire sa description et en fonction de sa description et de son geste sur le curseur
> rapide/qualité, on aurait un petit détecteur du ou des modèles les plus appropriés »* ; plus tard,
> la PROFONDEUR (premier / arrière-plan, « à environ 10 m », « la plus proche »), la COULEUR
> majoritaire (« le visage de la personne au pull rouge »), et des MODES (floutage, suppression,
> remplacement, inversion de la sélection). Contraintes : aucune régression, l'existant reste
> fonctionnel ; la modale et le volet peuvent être réorganisés. *« On termine déjà le travail en
> cours avant de se lancer sur les nouveaux sujets. Le seul point à tenir compte pour le moment
> c'est la généralisation du prompting. »*

**Livré le 2026-11-19 (ce qui prépare la voie, sans rien en changer pour l'utilisateur d'avant)** :
ce que la détection a TROUVÉ, par libellé, sur la bande de la card (`process_runs.found_by_label`,
lu du type de sortie déclaré) ; « Ce qu'on floute » choisi parmi les libellés trouvés, sans
redétecter (`Param.options_from` + type `multiselect`, `stores_unchecked` : un objet trouvé en plus
est flouté) ; la classe d'une zone de la page d'édition proposée ou écrite
(`WamaDetections.classPicker`) ; LocateAnything détecteur de l'anonymizer en mode Description ; la
DÉCIMATION d'une vidéo (`DetectionBackend.decimation_for`, la forme de
`wama_data.core.export.Declaration.decimation`, cadence déclarée par modèle, images sautées
déduites d'office par `detections.by_frame`).

**Proposition (soumise au concile le 2026-11-19, fil n° 66 de l'assistant)** :
1. **Une demande STRUCTURÉE** tirée de la description par la pipeline de prompts commune (skill
   `anonymizer-detection` étendu) : une liste de cibles `{concept, of: {concept, attributes},
   plane, distance_m, rank}` — « la plaque de la voiture rouge la plus proche » →
   `{concept: license plate, of: {concept: car, attributes: {color: red}}, rank: nearest}`. Les
   classes cochées en avancé deviennent des cibles sans attribut.
2. **Un routeur PAR CONCEPT**, sur le catalogue : une classe d'un détecteur dédié installé → la
   couverture mesurée (`model_coverage`) ; sinon un modèle à vocabulaire ouvert (SAM3 : contours ;
   LocateAnything : expressions, texte de scène) ; le curseur arbitre. Tous dans l'ensemble commun
   (`DetectorSet`) → UN document : l'exclusivité Classes / Description tombe.
3. **Une étape « Qualification »** (process optionnel entre Détection et Floutage) : attributs
   DÉTERMINISTES rangés dans le document (`attrs`) — couleur dominante (k-moyennes HSV dans le
   contour), profondeur (Depth Pro, mètres ; plan premier / arrière), relation « appartient à »
   (le visage dans la boîte d'une personne), rang (le plus proche). « Ce qu'on floute » s'étend des
   libellés aux attributs ; changer la règle ne refait que le floutage.
4. **Des modes de rendu** du floutage : flou, pixellisation, masque plein, INVERSION (tout sauf la
   sélection ; l'arrière-plan par la seule profondeur).
5. **Vidéo** : PROPAGER les boîtes des images-clés d'un détecteur lent par le suiveur de SAM3 (celui
   du clic « désigner un objet ») plutôt qu'interpoler sur une seconde.
Ordre : (a) description d'abord + routeur + cible affichée ; (b) qualification et sélection sur
attributs ; (c) modes simples ; (d) propagation ; (e) suppression / remplacement après décision.

**Avis du concile (2026-11-19)** : routeur par concept VALIDÉ (le grounding VLM est un « luxe
analytique », trop lent pour une vidéo longue) ; qualification déterministe VALIDÉE
(explicable, sobre) ; propagation par SAM3 VALIDÉE ; ordre VALIDÉ ; la cible structurée doit rester
invisible ou très simplifiée pour l'utilisateur, l'échec d'une cible se dire de façon suggestive
(approcher → expliquer → proposer une autre voie), pas bloquante ; frontière Anonymizer / Detector
(§17bis) soutenue FERMEMENT — l'un détruit, l'autre fabrique. **Faille majeure relevée** : logos,
textes incrustés (écrans, badges, panneaux), tatouages ne sont pas des classes par défaut —
s'appuyer sur la seule description fait dépendre la garantie de la vigilance de l'opérateur ; le
système doit les proposer de lui-même. Et la validation humaine reste indispensable (occlusions,
données biométriques non faciales).

**Décisions de Fabien attendues** : (1) la description devient-elle LA saisie par défaut, les
classes en « Avancé » — et la cible structurée montrée sous le champ (lisible, corrigeable) ou
cachée ? (2) des cibles par défaut proposées d'office (visages, plaques, texte de scène, logos,
écrans) que l'utilisateur décoche, pour lever la faille du concile ? (3) suppression et
remplacement : dans l'anonymizer quand la garantie reste « rien d'identifiable » (visage
synthétique), ou au Detector seul (§17bis) ? (4) la qualification — couleur et profondeur d'abord,
relation et rang ensuite ? (5) LocateAnything sur GPU : feu vert pour un essai réel (risque de
crash hôte mesuré en juillet sous WSL2) ?
↳ *(relevé du 2026-12-26 : décisions 1, 4 et 5 rendues le 24/11, décision 2 le 25/11 ; seule la (3),
suppression ou remplacement d'un objet, reste ouverte.)*

**Décisions de Fabien (2026-11-24)** : (1) **OUI** — la description par défaut, les classes en
« Avancé » ; *« ce que le système a compris doit être montré à l'utilisateur et les réglages le
refléter »*. (2) à EXPLICITER (sa question : des exemples comme ceux de SAM3, et/ou des mots-clés
comme ceux de l'Imager ?). (3) à rediscuter quand le reste sera en place — ne bloque que E.
(4) **OUI** — couleur et profondeur d'abord, relations ensuite. (5) **feu vert**, essai fait (§17bis).

**Ordre du 2026-11-24** — 0 : vérifier le 19/11 en service ; A (socle) : A.1 noms unifiés, A.2 routeur
par concept, A.3 barrière de régression, A.4 demande structurée, A.5 modale et volet ; B attributs
(couleur, taille, profondeur, puis relations) ; C modes de rendu simples ; D suivi par SAM3 entre
images-clés ; E suppression / remplacement. Le domaine reste celui du §17bis : tout ce qui suit est
écrit au COMMUN (`detection_ensemble`, `detections`, `model_coverage`, `detection_base`) pour que le
Detector et l'annotation du monde Data le reprennent sans copie.

**Livré le 2026-11-24** :
- **0** ✅ rejoué au navigateur sur le serveur servi (lecture seule, compte 1) : les trouvés par
  libellé sur la bande, « Ce qu'on floute » dans la modale, les classes trouvées offertes à la page
  d'édition. Un défaut relevé et corrigé : l'avis de la page d'édition d'une IMAGE (#1047, « copie en
  préparation ») était effacé après la construction des briques — `wama-surface.js` ne pose plus
  l'état par défaut que si l'état « Chargement… » est resté.
- **A.1** ✅ un NOM COMMUN par objet : `model_coverage.canonical_class` (premier nom de chaque groupe
  d'équivalences, `_ALIAS_CLASSES` ordonné) ; `detections.common_label` le lit pour `labels`,
  `objects_by_label` et `without_labels` — « face » d'un modèle à classes et « human face » d'une
  description sont UN libellé, et un nom déjà rangé sous l'ancienne graphie reste reconnu.
  Les classes offertes à la page d'édition viennent du serveur (`surfaces._offered_classes`).
- **A.2** ✅ `detection_ensemble.route_concepts` : chaque concept va au détecteur dédié qui le couvre
  (la couverture de l'app, rappel mesuré et curseur compris), le reste au modèle qui lit une
  description, qui ne reçoit QUE cette part (`prompt` du descripteur, lu par
  `FrameDetectionBackend.prompt_of`) ; tous dans `DetectorSet` → un document. Les concepts d'une
  description se découpent par UNE règle (`detection_base.prompt_concepts`, SAM3 et LocateAnything).
  Branché derrière « auto » en mode Description (`anonymizer/tasks._routed_description`) ; un modèle
  désigné garde son chemin. Le document porte le `plan` (concept → modèles).
- **A.3** ✅ barrière sur de VRAIS fichiers (copies non enregistrées de #1436 et #1293/#1290, même
  fichier) : Classes et Description routée trouvent EXACTEMENT les mêmes objets avec les mêmes modèles
  (6 = 6, 1842 = 1842) ; l'ancien chemin SAM3 seul en trouvait 3 et 83. Banc WIDER FACE sur les
  MÊMES 150 images (non enregistré — mesure partielle) : yolov9e rappel 0,798 / précision 0,80
  (93 ms) ; SAM3 0,722 / 0,63 (241 ms) ; LocateAnything 0,50 / 0,77 (29,6 s ; 0,986 sur les grands
  visages, 0,016 sur les minuscules). Le routage des visages vers le détecteur dédié est donc fondé
  sur la mesure, et LocateAnything n'est pas un détecteur de visages.
- **A.4** 🔄 ce que le système a COMPRIS est gardé et montré : `sam3_prompt_processed` + `prompt_trace`
  (convention `<champ>_processed` de la pipeline de prompts, `app_metadata.keep_processed_prompt`),
  l'état à deux temps de `WamaPromptEnrich` (« Comprendre la description » / « Compris ») et, sous le
  champ, « Compris : concept → modèles » (`tasks.description_plan`, lecture pure). La forme
  structurée À ATTRIBUTS (`of`, `color`, `plane`…) n'est PAS écrite : elle ne sert qu'à B, et un
  concept seul n'en a pas besoin — elle arrivera avec B.
  ✅ **Le même geste en mode Classes (2026-12-06, Fabien : « prévoir les modèles en fonction de la
  reconnaissance du prompt »)** : sous le select de modèle, sur « auto », « Prévu : Visage → … ·
  Plaque → … » (`tasks.classes_forecast`) — la couverture que le lancement consulte sous « auto »
  (`needs_parallel_detection`, même appel, mêmes réglages), servie avec les valeurs de la modale. Elle
  se TAIT sous un modèle désigné (le lancement peut le compléter par la couverture) et dès qu'on change
  les objets, le curseur ou le mode dans la modale (elle dit les réglages enregistrés). La prévision
  COMMUNE sous le select, elle, se taisait déjà pour l'anonymizer (liste de plusieurs tâches,
  `auto_model.forecast_is_silent`) : aucun « auto » `silent` à déclarer. *Revérifié le soir même* :
  l'app ne garde que le CALCUL — la note est celle de la prévision commune
  (`WamaParams.showItemAutoPreview`, forme `parts`), qui la montre sur « auto » seulement et ne la
  laisse pas effacer par la réponse du domaine, muette pour cette liste. Tenu par
  `tests_model_keys.DesignatedModelAgainstCoverageTest` (prévision = modèles lancés), la modale
  servie (`WritersAndReadersTest`) et `tests_auto_model.PreviewOriginTest` (la note, en V8). ⏳ joué
  au navigateur ; prévision vivante pendant l'édition ; ⏳ le volet droit (« Compris » non plus n'y
  est pas : les deux vivent dans la modale).
  ↳ *(relevé du 2026-12-26 : écrite avec B le 25/11 (`detection_attributes.read_concept`, `read_request`).)*
- **A.5** ✅ *(relevé du 2026-12-26 : livré le 25/11, cibles proposées précochées comprises.)* le libellé
  du champ devient « Ce qu'il faut anonymiser ». ⏳ La description par défaut
  attend (2) : passer le défaut d'une card neuve en Description sans cible par défaut ferait flouter
  RIEN (une description vide ; `wama-modes.js:131` retient le premier mode quand aucun n'est rangé).
- Alignement demandé par la session du portage : la consigne de l'anonymizer est un port PORTÉ PAR UN
  RÉGLAGE (`app_registry`, `ports_carried_elsewhere: {'prompt': 'réglage sam3_prompt'}`), retirée des
  écarts de `tests_port_fields` — pour la jumelle `anonymizer_01` aussi : son entrée de catalogue est
  une COPIE de celle de sa source (`sandbox.py`, `copy.deepcopy(app_catalog[src])`), mesuré
  (`app_ports_carried_elsewhere('anonymizer_01')` rend le réglage). `GAPS` est vide.
- Les `static/` des jumelles `composer_01`, `imager_01`, `anonymizer_01` resynchronisés par la route
  (`app_sandbox substitute <jumelle> static`) : ils portaient encore l'envoi à la main du 23/11.
- Le banc de rappel (`bench.py`) mesure aussi les modèles qui LISENT une description (la classe
  demandée devient leur `prompt`, `_bench_descriptor`), par le même ensemble que celui qui floute.
- Revérification (même jour) : l'état d'un prompt à deux états est posté par le cycle COMMUN de la
  modale (`WamaParams`, lu au contrôleur) — les copies de l'imager et du composer sont retirées, la
  garde ramenée au commun (`tests_shared_reads.TheModalsPostTheDisplayedFaceTest`) ; la règle de
  découpage gardée là où elle l'était (`tests_sam3_concepts`).

**Décision de Fabien (2026-11-25)** : (2) **OUI** — les cibles proposées d'office en chips
PRÉ-COCHÉES (*« vu qu'on travaille ici sur l'anonymizer, les classes à flouter pour l'anonymisation
sont souvent les mêmes »*) ; puis B.

**Livré le 2026-11-25** :
- **A.5** ✅ les cibles proposées sont DÉCLARÉES une fois, sur le champ (`PROMPT_TARGETS[...]
  ['vocabulary']`, `app_metadata.py`) : visages, plaques d'immatriculation, textes, logos, écrans
  cochés ; tatouages, badges, documents, personnes offerts — chacune avec son concept. Lue par :
  le défaut d'une card neuve (`Media.sam3_prompt` = `default_prompt`, `target_mode` = description,
  les classes en second mode « Classes (avancé) », `app_modes`) ; la PALETTE sous le champ
  (`Param.keywords`, rendue par `WamaParams` → `WamaPromptChips`, mots-clés système semés par
  `seed_prompt_keywords`, palette d'UN domaine `only`, un mot-clé perso ajouté y reste) ; la
  COMPRÉHENSION — un terme déclaré se comprend sans LLM (`_vocabulary_split`, à côté des paroles
  épargnées), seul le texte libre part à la pipeline ; la modale montre « Compris » dès la
  naissance de la card (`description_plan`). Barrière sur vos images, LLM COUPÉ (copies non
  enregistrées) : #1436 6 = 6 visages (+ 3 plaques), `faces_02` 1842 = 1842 (+ 6 textes, 1 logo).
  ⚠ Les cards neuves floutent davantage par défaut (textes, logos, écrans : SAM3 en plus) ; le
  coût vidéo n'est pas mesuré.
- **B** ✅ *(relevé du 2026-12-26 : terminée le 25/11.)* (couleur, taille, profondeur) : l'étape «
  Qualification », optionnelle, entre détection
  et floutage (`function_specs`, process `qualify`, interrupteur `qualify_objects`, profondeur
  `qualify_depth`) ; les attributs DÉTERMINISTES dans le document (`attrs`, brique commune sans
  Django `common/utils/detection_attributes.py` : couleur majoritaire des pixels de l'objet,
  part de l'image, plan par la médiane de la carte de profondeur — moteur commun `depth_engine`,
  modèle installé par la route, une image par seconde, la piste reprend le plan mesuré) ; lus
  comme les libellés (`detections.colors/sizes/planes`, `OUTPUT_PROPERTIES`) ; « Ce qu'on
  floute » les choisit sans redétecter (`blur_skip_colors/sizes/planes`,
  `detections.without_attributes` — un objet sans l'attribut reste flouté). Le floutage lit le
  plus proche amont qui rend des détections (`upstream_output`), plus le champ seul.
- **Revérification (suite complète, 11 727 tests)** : quatre rouges de ce chantier, réparés —
  `qualify` sans ETA (`tasks.qualify_eta`, apprise, clé propre à la profondeur) ni étiquette `gpu`
  sur sa fonction ; et, mis au jour par le nouveau défaut, l'outil `add_to_anonymizer` JETAIT une
  description donnée en mode Classes (un nœud du Studio ne la transmettait plus) : elle est gardée
  comme au volet, qui la masque sans l'effacer ; le témoin de `tests_setting_keys` enregistrait
  le mode devenu défaut. Les 21 autres rouges ne touchent aucun fichier du chantier.
- **B — attributs tirés de la DESCRIPTION** ✅ (même jour) : « la voiture rouge » est comprise
  `red car` (skill `anonymizer-detection`, vocabulaires de `detection_attributes`), lue sans LLM en
  concept + attributs (`detection_attributes.read_concept`). Le routeur commun
  (`detection_ensemble.route_concepts`) fait chercher la classe NUE au détecteur dédié et garde
  l'attribut dans son plan (`attrs`) ; le modèle qui lit une description reçoit la phrase entière et
  l'entend lui-même (pas d'`attrs` : rien à mesurer après lui). Le floutage ne garde que les objets
  compatibles (`detections.within_request`, un objet non qualifié reste flouté). La demande RÈGLE
  la qualification (« les réglages le reflètent ») : `tasks.switch_requested_qualification` active
  l'interrupteur du process (lu de `ProcessSpec.toggle`) et la profondeur pour un plan demandé, au
  départ de la tâche (avant que le lancement ne choisisse ses étapes, `task_skeleton.
  _selected_steps`) — ou à la détection pour un texte libre compris à CE lancement : la console dit
  alors que ▶ qualifie et floute de nouveau, sans redétecter. La modale montre « Compris : car
  [red] → … ». ⚠ Choix fait : la demande ÉCRIT l'interrupteur (jamais ne le coupe) plutôt que
  d'être une troisième source d'IMPOSITION à côté de `required_by` / `required_by_steps` : la
  demande n'est comprise qu'au lancement (LLM), que ni la bande ni la modale ne savent juger. À
  reprendre au commun quand le Detector (§17bis) voudra la même règle.
- **B — relations et rang** ✅ (même jour) : « le visage de la personne au pull rouge » → `face of
  red person`, « la plus proche » → `nearest` (skill `anonymizer-detection`), lus sans LLM
  (`detection_attributes.read_request` : rang en tête, relation au premier `of` / `on`). Le routeur
  fait chercher les DEUX objets ; le pas garde `rank` et `of` ; un objet demandé seulement pour
  relier a son pas `owner` — cherché, jamais flouté pour lui-même. La sélection
  (`detections.within_request`), image par image : un objet appartient à un autre quand son CENTRE
  est dans sa boîte — la règle du banc de rappel (`containment_v1`), portée dans
  `wama_data/functions/geometry/shapes.box_centre_inside` à côté de `box_iou` et que le banc lit
  désormais (revérification : une première version inventait « 60 % de la boîte ») ; il n'est
  écarté que sur PREUVE (un contenant vu et mesuré, incompatible) ;
  le rang garde le premier de l'image (profondeur pour `nearest` / `farthest`, part de l'image pour
  `largest` / `smallest`), TOUS quand l'un n'est pas mesuré. La demande active ce qu'elle mesure
  (`detection_attributes.measures_of`, règle COMMUNE que l'anonymizer traduit en ses réglages :
  la couleur du contenant, la profondeur d'un rang de distance ; une relation sans attribut ne
  mesure rien — revérification : elle était d'abord écrite dans `anonymizer/tasks.py`). ⚠ Le rang est PAR IMAGE : sur une vidéo, « la plus
  proche » peut changer d'objet d'une image à l'autre — par piste, à décider avec D (suivi).
- **B — un contenant DÉCRIT départage** ✅ (2026-12-24, relevé de Fabien sur une photo de famille demandée par
  Discord, card #6858 : « le visage de la petite fille vêtue de rouge » a flouté les CINQ visages détectés, dont
  un faux visage sur un tablier). Le plan était juste (`face` par le détecteur de visages, `of` « little girl
  wearing red », la fille trouvée par SAM3 à 0,83) ; c'est la règle ci-dessus qui ne pouvait rien écarter : un
  contenant qui va ENTIER au modèle à description n'a aucun attribut à mesurer, ce modèle ne rend que ce qui
  répond à la phrase, donc les autres personnes ne sont jamais vues — et « ni contenant vu : flouté » valait
  pour tous. Désormais le routeur dit ce contenant `described` dans `of` (`route_concepts` : tout contenant
  que le modèle à description cherche lui-même, nom nu compris — « logo on bus » —, jamais celui d'une
  exception), et la sélection s'y fie (`detections._belongs`) quand il PROUVE sur l'image
  (`_proving_owners`) : trouvé AVEC ASSURANCE par un modèle (`_sure`, le seuil de ce qu'une exception épargne ;
  jamais une zone posée à la main) ET tenant au moins un des objets demandés — alors ce qui est hors de tous
  ceux qu'il a trouvés n'est pas le sien. Trouvé nulle part, sans assurance, ou ne tenant aucun des objets
  demandés (le masque d'un vêtement, le visage manqué par son détecteur) : rien n'est prouvé, tout reste
  flouté, et le floutage le DIT (`described_owners_proving_nothing`). Ce que la règle laisse net est dit aussi
  (« N détection(s) hors de « … », laissée(s) nette(s) »). Une zone posée à la main n'est jamais écartée ;
  le contenant se lit SOUS le seuil de floutage (`described_owner_labels` : relever le seuil ne retire pas le
  contenant peu sûr qui gardait un visage flouté) ; sur une vidéo, l'objet qu'il tient sur une image reste le
  sien là où il est manqué (`_held_objects`). Rejoué en lecture seule sur les détections de la card : 5 visages
  floutés → 1, image repeinte regardée. Relu le jour même par un relecteur à contexte neuf, qui a trouvé deux
  chemins laissant NET à tort (la zone manuelle, le contenant qui ne tient aucun visage) — corrigés, gardés.
  Gardes : `tests_detections` (le plan RENDU par le routeur, l'image peinte, les voisins qui ne changent
  pas), `tests_detection_ensemble`, `anonymizer/tests_model_keys` ; contre-épreuves par mutation, rouges.
  ⚠ Limites, dites : (1) un document détecté AVANT ce jour garde son plan sans la marque — il faut rejouer la
  détection, pas le seul floutage ; (2) la réponse du modèle est CRUE : une réponse fausse mais assurée (une
  autre personne en rouge trouvée, la fille manquée) floute le mauvais visage et laisse le bon net — c'est
  dit par le compte, pas empêché ; de même « face of child » à trois enfants dont deux trouvés laisse net le
  visage du troisième ; (3) un contenant d'une classe DÉDIÉE (« face of person » par le détecteur de
  personnes) garde la règle prudente, l'objet que rien ne contient reste flouté — mais sous un modèle à
  description DÉSIGNÉ, « person » lui revient et porte la marque : périmètre à trancher par Fabien (la marque
  pour toute recherche par description, ou pour les seules phrases qualifiées) ; (4) sur une vidéo, les images
  où le contenant ne prouve rien floutent tout ce qui est demandé à son sujet — une vidéo que la personne
  décrite quitte floute ensuite tout le monde, et les trous comblés entre deux images l'étendent ; le floutage
  le DIT depuis la seconde relecture (`described_owner_proof` : « trouvé que sur N image(s) sur M ») ; un visage
  qui change de piste
  sur une image où sa propriétaire est manquée et où une autre répond peut rester net ; (5) le rang de PLACE
  (`_chosen_by_place`) ne lit pas l'objet tenu ailleurs ; (6) `may_answer` (`_spared`, chemin « tout sauf »)
  garde l'ancienne règle, sans la réponse du contenant décrit — l'inversion n'épargne que le prouvé ;
  (7) le contenant décrit se lit au seuil 0 et `_held_objects` accepte un contenant peu sûr : sur une vidéo,
  une boîte posée UNE fois, sans assurance, sur une autre personne floute son visage sur toute la piste (sens
  prudent, non dit — l'ampleur dépend du plancher du modèle, non mesurée) ; (8) si le visage de la personne
  décrite est lui-même sous le seuil, elle ne prouve rien : tous les AUTRES visages sont floutés et pas le
  sien — l'avertissement est émis, et dit depuis la relecture de `7afb1da65` « tout ce qui a été DÉTECTÉ […]
  reste flouté, à lui comme aux autres ; vérifier le résultat » ; (9) un contenant
  demandé AUSSI pour lui-même (« son visage, et elle ») n'est pas lu sous le seuil — il serait flouté à 0.
  Second relecteur neuf (revérification du soir, sur le commit) : les messages n'étaient émis que pour un
  contenant seulement LU (`described_owner_labels`) alors que la règle joue pour tout contenant décrit —
  ramené à un accesseur (`described_owners`), gardé ; gardes ajoutées : image sans réponse, contenant aussi
  demandé. Non gardés : exception, inversion et rang combinés à un contenant décrit, et la formulation de
  ces messages (les tests n'en lisent que des fragments). ⚠ Mesuré à la relecture de `f50d7d75b` : la page
  d'édition qui demanderait une image en direct (étape 5) n'appelle pas `blur_selection` — aucune vue ne le
  fait, la tâche est son seul appelant ; la docstring qui citait une vue inexistante est corrigée.
  **Seuils, constatés sur les deux cards du même fil** : un seuil s'applique bien — 0,25 par défaut, 0,15 pour
  les visages (déclaré, pour ne pas laisser un visage net) ; les mandarines (#6857, classe « orange » de
  YOLO) : quatre vraies à 0,72–0,96, et trois faux à 0,33–0,47 (une pomme, un petit fruit, une banane) floutés
  avec elles — un seuil à 0,5 ne gardait que les mandarines. Réglage de la card, pas un défaut de la route.
  **Éprouvé en service le 2026-12-25** (worker `gpu` relancé à 1 h 05, les deux cards rejouées ENTIÈRES par
  l'outil de l'assistant, copies et photo avant/après) : #6858 — le plan écrit à la détection porte
  `described`, les 7 détections sont les mêmes (6 visages, la fille à 0,827), 1 visage choisi et peint au lieu
  de 5 (celui que tient sa boîte, 0,862), une seule zone changée (0,16 % de l'image, contre 2,4 % en 8 zones),
  aucun pixel changé dans les cinq autres boîtes de visage, et le floutage dit « 4 détection(s) hors de
  « little girl wearing red », laissée(s) nette(s) ». Témoin #6857 (par classes, hors de la règle) : 12
  détections, 7 choisies, les quatre mêmes zones. Entrées inchangées. ⚠ Vu, non corrigé : le document d'une
  UNION garde le plancher le plus HAUT de ses modèles (`detections.py`, `union['conf_floor'] = max(floors)` —
  0,3 ici, celui du modèle à description, quand la card demande 0,05) alors que le détecteur de visages est
  bien descendu à 0,05 (un visage à 0,07 est au document) : l'avertissement « seuil 0,15 sous celui de cette
  détection (0,3) » est donc faux pour les visages de cette card.
- **B — fin** ✅ (même jour, question de Fabien : « as-tu regardé tout ce qui est en place dans le
  cam analyzer ? » — en partie seulement : le moteur commun `depth_engine` et son défaut, pas
  pourquoi ce défaut ni ses briques) :
  - **le modèle, MESURÉ pour l'anonymizer** : le défaut ZoeDepth-KITTI avait été choisi au banc du
    cam_analyzer (rig grand-angle derrière vitrage, `CAM_ANALYZER_CHANGELOG` du 2026-09-28) et
    repris sans vérification. Banc en lecture seule sur ses images (visages en foule #1292/#1293,
    #1436, rue SEQ08-01 #2337 ; 23 images, 1 221 paires d'objets de même classe ; arbitre = taille
    apparente, le plus grand est le plus proche) : ZoeDepth **96,2 %** des paires bien classées en
    1,1 s/image GPU, Depth Pro 96,3 % en 6,7 s, DA-V2 Small 93,1 % en 0,3 s. Le défaut tient pour
    CLASSER (plan, rang) ; Depth Pro ne s'impose que pour des mètres (« à environ 10 m »).
    Consigné au moteur (`depth_engine.DEFAULT_DEPTH_MODEL`) ;
  - **la mesure d'un objet** à côté de celle du cam_analyzer : `depth_geometry.masked_depth`
    (médiane sous l'objet, 96 %) près de `contact_depth` (contact au sol, 90-93 % sur ces objets
    qui ne touchent pas le sol) — `detection_attributes.depth_of` y délègue ;
  - **l'OBJET d'une vidéo** : SEQ08-01 n'a AUCUNE piste — la profondeur d'une image par seconde
    n'atteignait que 226 objets sur 5 498, et « la plus proche » ne classait presque rien.
    `detections.object_keys` dit le même objet par sa piste, sinon par la chaîne de ses maillons
    (`_links`, la règle de l'interpolation et d'`object_chain`) : la qualification reporte la
    profondeur sur l'objet (**4 541 / 5 498**), et le RANG se juge par objet (médiane de ses
    mesures, `_object_measures`) — rejoué sur la vidéo : 30 changements de plaque retenue au lieu
    de 34 sur 308 images ; 488 images gardent toutes leurs plaques (un objet jamais mesuré :
    flouté, le côté sûr). Qualification de 813 images : 156 s ;
  - **un texte libre qualifie dès le premier ▶** : la description est comprise au départ de la
    tâche quand la détection va jouer (`tasks.understand_description`, celle de la détection),
    avant que le lancement ne choisisse ses étapes.
- **C — modes de rendu simples** ✅ (même jour) : ce qui REMPLACE les pixels d'une zone est une
  seule fonction de la brique commune (`blur_utils.cover` ; les modes déclarés dans
  `detections.RENDER_MODES`, module sans OpenCV que le champ de la card lit) — flou, pixellisation
  (blocs de la moitié du noyau : le même réglage d'intensité), masque plein noir — que les trois
  chemins du floutage appellent (forme, rectangle, ellipse progressive) : la zone, ses bords et
  son fondu restent les mêmes. L'INVERSION (`blur_detections(..., invert=True)`) couvre l'image
  entière puis remet la sélection d'origine avec les mêmes finitions ; une image sans objet est
  couverte en entier (`detections.rewrite_media(..., paint_empty=True)`). Deux réglages de la card
  (`blur_mode`, `blur_invert`, migration 0046 additive, `db_default`), qui ne périment que le
  floutage. ⏳ l'inversion par la seule PROFONDEUR (« tout l'arrière-plan ») attend la carte de
  profondeur gardée (ci-dessous) ; le Cam Analyzer (`blur_detections_inside`) ne prend pas encore
  le mode.

**Demandes de Fabien (2026-11-25, après C) — proposées, ordre à confirmer** :
↳ *(relevé du 2026-12-26 : plan validé le 25/11 ; étapes 1 à 4 livrées, étape 5 entamée (marche 1 le 29/11).)*
- la PROFONDEUR choisie comme tout modèle d'un sous-process (catalogue `depth-estimation`, « auto »
  et curseur rapide/qualité — le motif du describer, `asr_model` + `quality_intent`) ; un curseur
  à DEUX POIGNÉES (le plan à flouter, « celui du milieu ») — un type de réglage commun de
  `WamaParams`, aucun n'existe ;
- l'INVERSION PAR CATÉGORIE de réglage (libellés, couleurs, tailles, profondeur), à côté de
  l'inversion d'ensemble livrée en C ;
  ✅ **Étape 4 livrée (2026-11-28)** — ces deux demandes :
  - **le modèle de profondeur** est un réglage de la card (`Media.depth_model`, migration locale
    0049 additive) : un select du catalogue (tâche `depth-estimation`, `model_config.DEPTH_SPEC`),
    « auto » en tête ; au lancement, `tasks.depth_model_key` rend le modèle désigné, sinon le
    tirage du sélecteur commun (`auto_model.model_for_task`) au curseur de la card
    (`precision_level`, celui que la prévision sous le select lit aussi). Le modèle est chargé par
    le backend qui SERT sa clé, pris à la porte commune (`backends.manager.backend_instance_for_key`
    → `DepthProBackend` / `ZoeDepthBackend`, donc vu du gouverneur de ressources) : une clé que
    rien ne sert fait échouer l'étape en la nommant (`ModelNotServed`), jamais un autre modèle à sa
    place. La durée apprise d'un modèle désigné a sa clé (`qualify_eta`).
    ⚠ **Ce que le tirage rend aujourd'hui, MESURÉ (base réelle, 2026-11-28)** : deux modèles
    installés, aucun noté — l'échelle des signaux n'a que la taille (`STAGE_LABELS['vram']`), donc,
    carte graphique LIBRE (22,5 Go, le 28 à 17 h), ZoeDepth sous 50 et Depth Pro à partir de 50,
    la position par défaut du curseur (44 cards sur 54). *(Précisé à la revérification du
    2026-11-29 : carte OCCUPÉE — 0 Go libre, mesuré à 2 h —, le budget écarte Depth Pro et le
    tirage rend ZoeDepth jusqu'à 79, Depth Pro à partir de 80, le seuil où le budget cesse de
    borner ; la prévision servie sous le select disait alors ZoeDepth à 20 comme à 50.)* Or le
    banc du 25/11 les donne à égalité pour CLASSER (96,2 % contre 96,3 %), Depth Pro
    six fois plus lent (6,7 s contre 1,1 s par image, une image par seconde de vidéo). Aucune card
    réelle n'emploie encore la profondeur (0 sur 54). Le tirage n'est pas touché (la mesure
    interne est le système qui doit le dire, `WAMA_QUALITE §10`) ; la prévision sous le select dit
    « taille seule, aucune note ». **Décision attendue** : garder « auto » par défaut tel quel,
    ou ranger au banc la mesure d'ordre des paires (les deux modèles notés à égalité, le moins
    cher gagne) — un troisième modèle léger (DA-V2 Small, 93,1 % en 0,3 s) donnerait alors au
    curseur trois positions réelles ;
    ✅ **Décision de Fabien (2026-12-01)** : *« c'est un manque. Un modèle plus léger et plus
    rapide de même qualité devrait être choisi à la place du plus lent. »* Livré le jour même :
    ↳ *(relevé du 2026-12-26 : rendue et livrée le 01/12, à qualité égale le modèle le plus léger et le
    plus rapide est choisi.)*
    - **la règle, au sélecteur commun** (toutes les apps) : un modèle que la mesure interne ne
      DISTINGUE pas d'un modèle moins coûteux sort du lot avant le curseur
      (`model_selector._without_costlier_twins`, `QualityLadder.ties`). « Même qualité » est la
      règle décidée au `WAMA_QUALITE §4` (précisions du 2026-11-12) et jamais codée : le
      bootstrap APPARIÉ de la différence, item par item (`internal_quality.indistinguishable_pairs`
      → `wama_data.functions.uncertainty`) ; un intervalle qui contient 0 = même qualité. Seule la
      mesure interne porte ses items, donc son incertitude ; les étages tiers et a priori sont
      inchangés. La prévision sous le select le DIT (« même qualité, plus coûteux : … »,
      `predict_model_choice.same_quality`) ;
    - **la mesure, au banc standard** : protocole `depth-order` (`bench.py`, commande `bench`),
      arbitre = la taille sur le jeu annoté WIDER FACE val (de deux visages d'une image, le
      nettement plus grand est le plus proche), profondeur lue sous la boîte par la mesure de la
      qualification (`detection_attributes.depth_of`), ligne `ResultEvaluation` qui garde ses
      images (`PER_ITEM_KEY`), vitesse dans la boucle d'ETA. **Mesuré (120 images, 7 954
      paires)** : ZoeDepth 94,2 % en 0,37 s/image, Depth Pro 93,9 % en **0,21 s/image** — même
      qualité (intervalle −0,7 à +2,6 points), et c'est Depth Pro le plus RAPIDE : les durées du
      25/11 (1,1 s contre 6,7 s) sont démenties, chargement et chauffe hors temps ici ;
    - **ce que le tirage rend** (avant → après, base réelle, 1 890 tirages de 66 lots) : 22
      différences, toutes dans le lot `depth-estimation` — carte libre, ZoeDepth à partir du
      curseur 50 → Depth Pro partout ; carte pleine, ZoeDepth jusqu'à 79 (le budget écarte Depth
      Pro, 8 Go contre 2), comme avant. Rien d'autre ne bouge. *Avant la règle, la même mesure
      aurait rendu l'absurde : Depth Pro en « rapide », ZoeDepth en « qualité ».*
    ⏳ DA-V2 Small n'est pas au catalogue (non installé, non demandé) ; la même règle vaudrait
    pour les détecteurs (`model_coverage.couvrir_classes`, son propre arbitrage rappel × vitesse),
    non touché ;
  - **le plan à flouter** : `Media.blur_depth_span`, un réglage du type commun `interval` (un
    curseur à deux poignées de `WamaParams`, `INPUT_MODEL_MATCHING §7ter`) — la place de chaque
    OBJET entre le plus proche (0) et le plus lointain (100) du document
    (`detections.depth_positions`, par objet comme un rang, échelle logarithmique : elle ne dépend
    pas de l'unité du modèle), les objets posés en repères sous le curseur ; le floutage ne garde
    que la plage (`detections.within_depth_span`), sans redétecter ni requalifier ; un objet sans
    profondeur reste flouté. Il REMPLACE « Plans floutés » (premier plan / arrière-plan,
    `REMOVAL_LEDGER R255` — 0 card le portait) ; l'attribut `plane` reste pour une description
    (« in the background ») ;
  - **l'inversion par catégorie** : `Param.invertible` — « Inverser » échange les cases d'une
    liste (libellés, couleurs, tailles : la valeur dit le résultat), « hors de la plage » inverse
    la profondeur (`"outside"` dans la valeur). L'inversion d'ensemble (`blur_invert`) reste.
    ✅ *Confirmé par Fabien le 2026-12-01 : « L'inversion est pour chaque réglage l'inverse de la
    sélection. Pour la profondeur, si la sélection est de 10 à 20 m, on prend de 0 à 10 et de
    20 m à l'infini » — ce que fait `within_depth_span` (`outside`). ⚠ La plage était en POSITIONS
    (0 le plus proche, 100 le plus lointain, échelle log), pas en mètres : ZoeDepth ne rend pas
    de mètres (`depth_engine.DEPTH_MODELS['zoedepth-kitti']['metric_scale'] = False`, échelle à
    ancrer) — question posée à Fabien.*
    ✅ **Décision de Fabien (2026-12-01) : « (b) en mètres, puisque Depth Pro est le plus
    rapide. »** Livré le jour même :
    - **la plage en mètres** depuis la caméra (`detections.DEPTH_SPAN_M` = 0,5 à 100 m), bouts
      OUVERTS — une poignée au plus près vaut « dès 0 m », au plus loin « jusqu'à l'infini » ;
      l'exemple de Fabien (10 à 20 m inversé) floute 0–10 m et 20 m–∞ (`within_depth_span`). Les
      repères sont les distances des objets (`depth_meters`, par objet, deux chiffres
      significatifs comme le curseur, `depth_shown`) ; les positions de 0 à 100 sont retirées
      (`REMOVAL_LEDGER R265`, 0 card ne portait de plage) ;
    - **le type commun `interval` gagne deux déclarations** (`Param.scale = "log"`,
      `Param.open_ends`, `INPUT_MODEL_MATCHING §7ter`) : piste logarithmique (0,5–2 m y prend la
      place de 25–100 m) et bouts ouverts dits par le libellé (« dès 10 m », « en deçà de 10 m ») ;
      le cas linéaire est inchangé ;
    - **un modèle MÉTRIQUE** : la capacité de catalogue `metric_depth`, dérivée du moteur
      (`model_registry._discover_depth_models` ← `DEPTH_MODELS[…]['metric_scale']`) ; le tirage
      « auto » de la profondeur l'exige (`model_config.DEPTH_RESOLUTION`, affinage commun
      `requires` ajouté à `auto_model.RESOLUTION_KEYS`, lu au lancement par
      `tasks.depth_model_key` et par la prévision sous le select) ; repli : le modèle métrique du
      moteur (`depth_engine.METRIC_DEPTH_MODEL`). Un modèle DÉSIGNÉ non métrique reste un choix de
      l'utilisateur : la plage le dit sans effet (« la profondeur de cette qualification n'est pas
      en mètres ») et les repères ne s'affichent pas. Effet : carte pleine, « auto » rend Depth Pro
      au lieu de ZoeDepth (il était déjà tiré carte libre) — pic MESURÉ 3,7 Go ; la déclaration du
      catalogue disait 8 Go, ramenée à 4 Go le jour même (`model_registry._discover_depth_models`,
      prise à la synchro du démarrage) ;
    - ⚠ **ce que le banc ne mesure pas** : l'exactitude des MÈTRES — `depth-order` mesure l'ordre.
      Depth Pro est métrique par déclaration (et s'est montré aberrant derrière le vitrage du rig
      du cam_analyzer, banc du 28/09) ; une mesure d'échelle (objets de taille connue, plaques)
      reste à faire ;
    - **pourquoi la vitesse avait « fluctué »** (question de Fabien) : le banc du 25/11 comptait le
      CHARGEMENT dans le temps par image. Remesuré sur ses 23 images dans un processus neuf : le
      premier `from transformers import AutoModelForDepthEstimation` coûte ~117 s (import et CUDA,
      à travers `/mnt/d`), payés par le premier modèle chargé — Depth Pro ce jour-là (≈ 129 s / 23
      ≈ 6 s par image). Ensuite : chargement 12 s (Depth Pro) et 8 s (ZoeDepth), 0,20 s et 0,41 s
      par image. Ni un autre processus GPU (16 % d'occupation avant la mesure), ni la taille des
      images. Consigné au moteur (`depth_engine`, en-tête de `DEFAULT_DEPTH_MODEL`).
    **Mesure d'ÉCHELLE (2026-12-01, suggestion de Fabien : « une corrélation profondeur / taille de
    visage ? »)** — lecture seule, script de session : pour chaque visage, la profondeur sous sa
    boîte contre la distance que sa taille implique (sténopé : focale estimée par Depth Pro ×
    0,23 m ÷ hauteur en pixels). Selfie géant (`faces_02` agrandi ×4, 530 visages détectés) et
    les 120 images WIDER du banc (2 266 visages vrais). Rapport modèle ÷ sténopé :
    | distance (sténopé) | Depth Pro selfie | Depth Pro WIDER | ZoeDepth selfie | ZoeDepth WIDER |
    |---|---|---|---|---|
    | 2–5 m | 0,73 | 0,69 | 0,24 | 0,37 |
    | 5–10 m | 0,69 | 0,65 | 0,22 | 0,22 |
    | 10–15 m | 0,65 | 0,62 | 0,18 | 0,18 |
    | 15–30 m | 0,55 | 0,54 | 0,13 | 0,10 |
    | 30–60 m | 0,46 | 0,54 | 0,10 | 0,055 |
    - **Depth Pro tient jusqu'à ~15 m, puis écrase le lointain** (ce que Fabien constatait) : le
      niveau (~0,7) dépend de la taille de visage supposée, la PENTE non — 25 à 40 % de moins
      au-delà de 15 m qu'au proche ; ordre très bon (corrélation de rang 0,97 selfie, 0,92 WIDER) ;
      ses cartes plafonnent (selfie : 49 m au plus, immeubles du fond compris ; WIDER : 19–23 m
      en médiane du haut des cartes). Au-delà de ~50 m tout est « loin » : c'est le bout ouvert ;
    - **ZoeDepth n'est pas une échelle** : ses cartes plafonnent à ~5 m sur TOUTES les images
      (médiane du maximum 4,9 m), son rapport au sténopé s'effondre avec la distance, et son
      rapport à Depth Pro varie d'un facteur ~3 entre quartiles d'une image à l'autre (corrélation
      de rang au sténopé 0,47 sur WIDER) ; il CLASSE bien dans une image (banc `depth-order`).
      Aucune correspondance a priori ZoeDepth → mètres n'existe donc ;
    - **ZoeDepth ne fait pas gagner de temps** : chargement 8 s contre 12 s, mais 0,41 s par image
      contre 0,20 s ; seul gain, la mémoire (2,2 Go contre 3,7 Go).
    ✅ **Décision (a) de Fabien (2026-12-01) : l'unité du curseur suit ce que sait faire le
    modèle** — livrée le jour même, et l'échelle reste LOGARITHMIQUE quel que soit le modèle (la
    finesse au premier plan) :
    - **mètres** pour une qualification par un modèle métrique, **positions relatives** (0 = l'objet
      le plus proche, 100 = le plus lointain du document, log) sinon — `detections.depth_unit`
      (propriété de sortie), `depth_positions` revenue (R265 amendé) ;
    - **une déclaration commune neuve** : un réglage dont la déclaration dépend d'une propriété de
      la sortie de l'élément (`Param.variants_from` + `Param.variants`), résolue par card avant ses
      choix (`process_pipeline.item_schema_choices`) ; un `interval` à variantes porte son UNITÉ
      dans sa valeur (`{"unit": "m" | "%"}`), assainie aux bornes de cette unité
      (`param_schema._coerce_interval`), jamais lue dans une autre au navigateur ; l'API de
      l'assistant dit l'unité (`tool_api`) ;
    - **au changement de modèle, mêmes objets** : la qualification traduit la plage par l'IDENTITÉ
      des objets — ceux de la plage dans l'ancienne qualification, retrouvés par leur clé
      (`object_keys`) dans la nouvelle, en donnent les bornes (`detections.convert_depth_span` ; un
      bout ouvert reste ouvert ; sans objet commun, par l'étendue d'un document en mètres) — et le
      dit à la console (`tasks._depth_span_in_unit_of`). *Revérification du 2026-12-02 (relecteur
      neuf) : la première version traduisait par l'étendue du seul ancien document, qui ne
      garantissait pas les mêmes objets, et ouvrait un bout sans regarder de quel côté.* Au plus
      près : un modèle qui ne range pas les objets dans le même ordre peut en faire entrer un de
      plus. Aucune correspondance a priori : la mesure ci-dessus en montre l'impossibilité.
      ⏳ La jumelle `anonymizer_01` déclare encore l'ancienne plage en positions (0 card, mesuré) :
      à sa régénération. ✅ Les manifestes de Depth Pro et de ZoeDepth ré-exportés après la synchro du
      catalogue (2026-12-02, `70a3b65b5` : 4 Go, `metric_depth`).
    **Cam Analyzer, la cause des cartes aberrantes de Depth Pro (remesurée le 2026-12-01, lecture
    seule)** : la FOCALE n'y est pour rien — les « ≈ 134 px réels » étaient la fiche (110° H), le
    champ MESURÉ (`camera_intrinsics`, 30/09 : 73,7° avant, 70,9° arrière) donne fx ≈ 256 / 270 px,
    Depth Pro estime 296 / 301 px (constats corrigés : CHAINE §E, `ENA_CASA.md`, `depth_estimator`).
    En profondeur, la focale ne fait d'ailleurs que mettre la carte à l'échelle (`transformers`,
    `post_process_depth_estimation` : profondeur ∝ focale) : elle ne peut pas casser une forme. La
    BASSE DÉFINITION est hors de cause (images ordinaires réduites à 384 px : corrélation de rang
    0,997 avec la pleine taille, échelle ×1,04). La DISTORSION en explique une part : l'étage 2
    (`ground_plane_from_stored_depth`, nourri en mémoire) sur image redressée par la distorsion
    mesurée — cartes quasi uniformes 8 → 3 (avant), 15 → 1 (arrière) — mais le plan de sol reste
    rejeté (tangage −26°, hauteur 0,17 m). Reste le VITRAGE (reflets d'habitacle), non prouvé faute
    d'images prises sans lui. ⚠ Les cartes Depth Pro du 28/09 ne sont plus stockées (l'étage 1 a
    été rejoué avec ZoeDepth).
    ✅ *(relevé du 2026-12-26 : accordé et livré le 01/12 (DIODE, banc `depth-metric`), puis KITTI le
    02/12 et DDAD le 03/12.)* **Un jeu d'ÉVALUATION de la profondeur** (demande de Fabien : « tant qu'on
    ne pose pas les
    choses correctement, on risque de tourner en rond ») — la mesure par les visages n'est qu'un
    arbitre indirect (taille supposée, focale estimée). Les bancs de référence publiés pour la
    profondeur métrique monoculaire (Depth Pro les cite) : **DIODE** (intérieur + extérieur, laser,
    val de 771 images, ~2,6 Go ; profondeurs lointaines en extérieur), **KITTI** (conduite,
    lidar), **NYUv2** et **iBims-1** (intérieur), **ETH3D**, **Middlebury**, **Sintel** / **Spring**
    (vidéo, synthétiques), **Booster** (surfaces transparentes et spéculaires — le cas du vitrage,
    scènes d'intérieur). Proposé : DIODE val d'abord, puis KITTI ; ⚠ licences à vérifier au fichier
    avant tout téléchargement (non affichées dans ce qui a été lu). Route WAMA : un lecteur de
    vérité terrain de profondeur dans `dataset_formats.READERS` (il n'y a aujourd'hui que des
    boîtes), une référence sous la racine des jeux (`bench.benchmark_reference`), un protocole de
    banc métrique (AbsRel, δ < 1,25, PAR BANDE DE DISTANCE) rangé comme `depth-order`
    (`ResultEvaluation` + items) — que le sélecteur lit déjà. Décision de Fabien attendue (jeu,
    licence, place sur le partage : chantier « datasets du partage », `WAMA_APPRENTISSAGE §8ter`).
    ✅ **Accordé par Fabien le 2026-12-01** (« ok pour le lecteur de profondeur […] ok pour les
    datasets […] dans le dossier des datasets », sans attendre la réorganisation : les jeux neufs
    entrent DIRECTEMENT à leur place cible) — livré le jour même :
    - **licences lues au site** : DIODE **MIT** (diode-dataset.org, section *License*), lien direct,
      MD5 publiés ; KITTI **CC BY-NC-SA 3.0**, « academic use only », téléchargement derrière un
      COMPTE (`user_login.php`) — à récupérer par Fabien (« manually selected validation and test
      data sets », 2 Go) ;
    - **DIODE val sur le partage** : `archives/diode/v1/val.tar.gz` (MD5 vérifié contre la valeur
      publiée), `sources/diode/v1/val` (771 images : 325 intérieur, 446 extérieur — 6,4 Go
      extraits), provenance dans `sources/diode/v1/README.wama.md`, référence
      `benchmarks/depth_diode_val_v1/reference.json` (chemins relatifs) ;
    - **le lecteur de vérité terrain de profondeur** (`dataset_formats.DEPTH_READERS` : `read_diode`,
      `read_kitti_depth` ; `read_depth_map` rend mètres + pixels valides) — utile hors du banc à tout
      usage qui confronte une profondeur estimée à une mesurée (Fabien : placer un instrument 3D
      par rapport à une personne filmée) ;
    - **le banc métrique** `bench --task depth-metric` (`bench._bench_depth_metric` : AbsRel et δ1
      par bande de distance VRAIE, en mètres et après mise à l'échelle médiane par image — la
      forme ; vitesse dans la boucle d'ETA ; `--record` range le δ1 manqué, image par image).
    **Mesuré sur DIODE val (771 images, NON rangé)** :
    | | Depth Pro | ZoeDepth-KITTI |
    |---|---|---|
    | δ1 en mètres (part des pixels à moins de ×1,25) | **0,44** (AbsRel 0,44) | 0,09 (AbsRel 0,65) |
    | δ1 de la FORME (échelle médiane par image) | **0,82** | 0,69 (AbsRel 0,27) |
    | intérieur / extérieur, δ1 en mètres | 0,68 / 0,21 | 0,18 / 0,005 |
    | δ1 en mètres par bande : 0-2 / 2-5 / 5-10 / 10-15 / 15-30 / 30-60 / 60+ m | 0,59 / 0,60 / 0,39 / 0,40 / 0,12 / 0,10 / 0,19 | 0,34 / 0,12 / 0 / 0 / 0 / 0 / 0 |
    | δ1 de la forme, mêmes bandes | 0,87 / 0,87 / 0,80 / 0,82 / 0,78 / 0,53 / 0,40 | 0,69 / 0,70 / 0,71 / 0,74 / 0,68 / 0,45 / 0,12 |
    | ms par image (chauffe hors temps) | 202 | 239 |
    Lecture : ZoeDepth-KITTI n'est pas utilisable en mètres hors de son domaine (conduite) — il
    plafonne, aucun pixel juste au-delà de 5 m ; Depth Pro tient le mieux à moins de 5 m et décroît
    ensuite ; une large part de son erreur est d'ÉCHELLE par image (0,44 → 0,82 une fois l'échelle
    calée) — ses « 10 m » sont une indication, pas une mesure. Au-delà de 30 m, même la FORME se
    perd : c'est le bout ouvert du curseur. Concorde avec la mesure par les visages.
    ✅ **Ranger la mesure — règle décidée par Fabien (2026-12-01, « ok pour ta proposition ») : la
    mesure qui compte suit l'EXIGENCE du tirage** (`model_selector._internal_values`, détail au
    `WAMA_QUALITE §4`) : le banc des mètres dit la capacité qu'il départage
    (`detail['requirement']` = `depth_engine.METRIC_CAPABILITY`) ; un tirage libre de la profondeur
    lit l'ordre (la règle « même qualité → le moins coûteux » continue de jouer), un tirage qui
    exige des mètres lit les mètres. Mesure rangée (`--record`) après la vérification des tirages
    réels.
    ✅ **KITTI déposé par Fabien et mesuré (2026-12-02)** — `archives/kitti_depth_selection/v1/`
    (SHA-256 au README), la seule partie à vérité extraite (`val_selection_cropped`, 1 000 images de
    conduite, lidar accumulé), référence `benchmarks/depth_kitti_val_v1` ; appariement image ↔
    profondeur vérifié sur les 1 000 noms (séquence, image, caméra) et contre le lidar brut :
    | KITTI val, 1 000 images | Depth Pro | ZoeDepth-KITTI tel que publié | ZoeDepth-KITTI borne 80 m (150 images) |
    |---|---|---|---|
    | δ1 en mètres | **0,80** (AbsRel 0,16) | **0,00** (AbsRel 0,86) | **0,89** (AbsRel 0,16) |
    | δ1 de la forme | 0,95 | 0,96 | (la même : la borne ne change que l'échelle) |
    | δ1 en mètres, 2-5 / 5-10 / 10-15 / 15-30 / 30-60 / 60+ m | 0,78 / 0,81 / 0,80 / 0,79 / 0,77 / 0,62 | 0 partout | 0,84 / 0,88 / 0,91 / 0,92 / 0,88 / 0,71 |
    | ms par image (1216×352) | 206 | 1 681 | — |
    - **Depth Pro en conduite tient ses mètres jusqu'à 60 m** — bien mieux que sur DIODE extérieur
      (0,21) : il compresse les distances d'un paysage, pas d'une rue ;
    - **la VRAIE focale** (question de Fabien ; KITTI publie la matrice de chaque caméra) : Depth Pro
      l'estime ×1,11 trop longue (quartiles 1,09–1,16) ; sa carte remise à la vraie focale passe de
      0,80 à **0,85**. Elle compte, elle n'est pas l'essentiel — et elle RETIRE au-delà de 30 m
      (0,77 → 0,71), où elle compensait l'écrasement du lointain ;
    - 🔴 **ZoeDepth-KITTI ne « plafonne » pas : sa configuration publiée est fausse.** Sur son propre
      jeu d'entraînement il rend une forme presque parfaite et des mètres faux d'un facteur constant
      (×6,87, quartiles 6,7–7,0). `Intel/zoedepth-kitti` publie `bin_configurations: [{name: nyu,
      max_depth: 10}]` — la borne du modèle d'INTÉRIEUR ; les auteurs entraînent et évaluent KITTI à
      `max_depth: 80` (dépôt GitHub `isl-org/ZoeDepth`, configuration du jeu `kitti`). La profondeur est
      proportionnelle à cette borne (module ZoeDepth de `transformers`, centres des intervalles). Les constats « plafonne à
      ~5 m », « aucun pixel juste au-delà de 5 m » et « pas une échelle » des mesures du 01/12
      décrivent donc la configuration, pas le modèle. Avec 80 m (modèle monté en mémoire, rien
      d'écrit) : meilleur que Depth Pro en conduite, 0,33 contre 0,21 sur DIODE extérieur, et
      **inutilisable en intérieur** (0,04 contre 0,68) — un modèle de conduite ;
    - ⚠ KITTI est son jeu d'ENTRAÎNEMENT : 206 des 1 000 images viennent de séquences des listes
      Eigen d'entraînement ou de validation (forme 0,99), 774 de séquences de test (0,95).
    ✅ **Un jeu de conduite qu'AUCUN des deux n'a vu (2026-12-03 ; Fabien : « trouver d'autres datasets
    pour ne pas tester que sur un dataset sur lequel le modèle est entraîné »)** — **DDAD** (Toyota,
    lidar longue portée ; jeu de TEST des deux articles), par le recueil d'évaluation de MoGe : 0,6 Go,
    sans compte, empreinte publiée vérifiée, CC BY-NC-SA 4.0 ; `sources/ddad_monocular_geometry/v1`,
    référence `benchmarks/depth_ddad_val_v1`, lecteur `dataset_formats.read_monocular_geometry` (la même
    forme sert ETH3D, iBims-1, Sintel). Vérité coupée à 80 m, rien de rangé :
    | DDAD, δ1 en mètres (forme) | Depth Pro | … à la vraie focale | ZoeDepth publié | ZoeDepth 80 m |
    |---|---|---|---|---|
    | caméra AVANT, 217 images | 0,33 (0,94) | 0,54 | — | **0,73** (0,81) |
    | 250 images, quatre caméras | **0,41** (0,85) | 0,36 | 0,00 (0,75) | 0,30 (0,75) |
    - ZoeDepth corrigé mesure en conduite pour une caméra AVANT comme celle de KITTI, vue ou non à
      l'entraînement (les auteurs publient 0,84 sur tout le jeu de validation, autre cadrage) ; sur les
      caméras latérales, à une autre focale, il se trompe d'un facteur. Il ne lit pas la focale ;
    - Depth Pro : **0,80 sur KITTI ne se généralise pas** (0,33 à 0,41 ici) — sa FORME reste la meilleure
      (0,94), son échelle par image est l'erreur. « À 10 m » en extérieur est une indication ;
    - ⚠ ne pas mesurer Metric3D v2 sur DDAD (il l'a vu) ; **nuScenes mini** (4 Go, conditions à accepter sur
      le site) est le seul jeu de conduite relevé qu'aucun des cinq modèles comparés n'a vu.
    ✅ **La borne est corrigée au moteur (2026-12-03, GO de Fabien)** — `max_depth: 80` déclaré dans
    `depth_engine.DEPTH_MODELS`, posé dans la configuration au chargement. La carte est multipliée par 8, rien
    d'autre (7,992 à 8,000 sur trois images ENA).
    - **Cam Analyzer, comparé avant et après** (session de référence, lecture seule) : plan de sol identique
      (13,05°, 84 906 points), distances identiques. Corriger la borne SEULE l'aurait déplacé (13,27°, distances
      −1 %) : ses seuils s'appliquent avant l'ancrage, ils ont suivi l'échelle (`depth_estimator.PLANE_LIMITS`).
      Les cartes déjà stockées ne sont pas réécrites : chacune dit sa borne, la lecture la ramène à celle du
      jour. Détail : `CAM_ANALYZER_CHANGELOG` ;
    - **Anonymizer inchangé** : `metric_scale` reste faux (juste en conduite, faux en intérieur) — les mètres y
      restent à Depth Pro, ZoeDepth garde ses positions de 0 à 100.
    ⚠ **KITTI n'est PAS rangé** (`--record`) : une mesure rangée est une ligne par modèle et par
    métrique, KITTI aurait effacé DIODE — celle que le tirage lit — et fait décider un jeu de conduite
    pour des photos de personnes. Le banc le REFUSE désormais (`bench.keep_other_set`, les quatre bancs
    à jeu nommé) ; la catégorie d'entrée comme population reste `WAMA_QUALITE §4.4`.
    ⏳ Le modèle employé par chaque sous-process est ÉCRIT (ligne de process `model_key`, révision
    `model_keys`) et PRÉVU sous chaque select (« Prévu : … », visible quand le select l'est) ;
    aucune vue trouvée qui l'affiche sur la card après le traitement — à vérifier à l'écran.
    ⏳ La profondeur en VIDÉO (plans séparés d'une vidéo générée, cohérents d'une image à l'autre)
    demande un modèle vidéo, relatif : aucun au catalogue, prospection à faire.
    **Éprouvé de bout en bout (2026-12-02, Fabien : « est-ce que tout est fonctionnel ? »)** — sur
    le service relancé (vrais workers, vrais modèles), compte de test, par les outils de l'assistant
    (la route d'un dépôt) ; cards et fichiers retirés ensuite :
    - « le visage de la personne la plus proche » (selfie géant, 3 467 objets) : plan compris
      (`face`, rang `nearest`, relié à `person`), qualification avec profondeur déclenchée par la
      consigne (Depth Pro), UN visage flouté — à 1,33 m (4 détections, celles des deux détecteurs de
      visages réunis sur le même) ;
    - « visages » + qualification avec profondeur : 2 181 visages floutés ; plage « jusqu'à 5 m » :
      466 ; inversée : 1 715 (466 + 1 715 = 2 181) ; seul le floutage rejoué (détection et
      qualification non relancées) ;
    - « voiture rouge » (une image de la rue SEQ08) : plan compris (`car`, couleur `red`), couleurs
      qualifiées, 2 voitures floutées sur 51 objets.
    ⚠ Trouvé en passant : `qualify_depth` posé SANS `qualify_objects` (possible par l'assistant, pas
    à l'écran où il est caché) était ignoré sans un mot — la ligne de chaque argument conditionnel
    le dit désormais, pour tous les outils et pour TOUTE la grammaire de `show_if`
    (`param_schema.condition_text`, à côté de `condition_met` et `condition_fields` ; la première
    version ne disait que `equals` et laissait 76 arguments muets — gardes `tests_mcp_server`,
    `tests_cap_from_js`) ; le
    libellé de la profondeur ne parle plus de « premier plan / arrière-plan ».
    **Scénario de gestes ajouté** `common.surface_output_settings` (générique : toute surface à
    témoin dont un réglage se lit sur la sortie) : couleurs, tailles, seuils par classe, libellés et
    plage de profondeur montrent leurs choix sur les pages de correction image et vidéo et reçoivent
    chacun un geste, relu en base ; la sortie repassée en profondeur non métrique, la plage passe à
    sa variante. Le témoin porte les deux documents d'une vraie card, brut et QUALIFIÉ
    (`ui_smoke._qualified_witness`). Détail et contre-épreuves : `WAMA_VERIFICATION §3`, geste 2b.
    **La CONSIGNE mesurée avec le vrai modèle de langage (2026-12-02, 4 passages par phrase, sans
    cache)** — « l'idée du prompt général […] est bien fonctionnel ? » : oui pour un rang
    (« la plus proche », « la plus grande »), une couleur, la couleur du possesseur, un plan, une
    taille (24/24), et 16/20 sur cinq phrases jamais vues. Rejoué chaque semaine par
    `common.prompt_understanding` (phrases DÉCLARÉES au champ, `PROMPT_TARGETS[…]['examples']`).
    Ce qui n'est pas compris, et ce qui a été essayé :
    - ✅ **l'EXCEPTION (2026-12-03, GO de Fabien)** — « tous les visages sauf celui du premier plan » donnait
      « human face, human face not in the foreground » : TOUT était flouté. La consigne est comprise « face
      except face in the foreground », le plan porte un pas ÉPARGNÉ (`except`, `from`), et la sélection vaut
      `ET(demandé, NON(OU(épargnés)))` — les connecteurs de BIND (`wama_data/core/conditions.but_not`),
      évalués sur un masque par OBJET au lieu d'un masque par ligne de temps. Ce qui la rend sûre :
      · **la prudence est inversée** : une demande garde un objet dans le doute, une exception n'épargne que
        ce qui est PROUVÉ (`detections._spared`) — attribut lu et majoritaire sur l'objet, rang jugé sur tout
        le média, objet d'une autre classe trouvé à 0,5 au même endroit ; jamais une zone posée à la main ;
      · **revu le soir même par un relecteur neuf : sept façons de laisser quelqu'un net sans preuve, corrigées**
        (gardes `test_nobody_is_left_sharp_on_a_doubt`, `test_in_a_video_a_proof_does_not_pass…`) : « les visages
        des enfants » se fiait à un « enfant » trouvé à 0,3 ; « sauf le mien » s'en remettait au modèle à
        description (jamais cherché désormais, `PERSONAL`) ; un modèle qui ne note pas ses boîtes passait le
        seuil (`scored`) ; le second prenait la place d'un premier douteux ; un voisin à demi recouvert suivait ;
        « tout sauf les visages et les plaques » floutait les plaques ; une zone dessinée sous le nom épargné
        disparaissait. Et une preuve démentie trois images de suite ne vaut plus là. ⚠ Limite : un RANG ne voit pas
        une piste qui change de personne (deux personnes qui se croisent) — il faudrait comparer leur apparence ;
      · **une couleur ne prouve que si elle est celle de l'objet** (`color_sure`) — trouvé en regardant les
        vraies photos : une personne en vert devant un hall rouge était lue « rouge » et restait NETTE, et un
        joueur en blanc est « vert » à 66 % de sa boîte (la pelouse). Sur 144 personnes et véhicules de
        COCO128, 8 couleurs de boîte sont sûres ; avec un contour (SAM3), 40 % suffisent. « sauf la voiture
        rouge » épargnera donc peu avec un détecteur à boîtes : c'est le sens voulu du doute ;
      · **dit** : le badge « sauf » dans « Compris : » de la ⚙, et à la console ce que chaque exception a
        laissé net — ou « rien d'assez sûr à épargner, tout est flouté » ;
      · **quelqu'un de PRÉCIS n'est jamais cherché (2026-12-04)** — « sauf Paul », « sauf mon fils », « sauf moi »
        (`names_somebody`) : un mot personnel, ou, hors des objets, tout mot qui n'est pas un mot commun ADMIS (« paul »
        en minuscules, « le badge de Marie », « Guy »). Un mot commun qui manque à la liste coûte une exception qui ne
        joue pas, jamais quelqu'un laissé net. L'exception ne joue pas, et c'est dit (`VOID_EXCEPTIONS`) à la
        console, et à l'ouverture de la ⚙ une fois la consigne comprise (✨ enregistré ou premier lancement — ⏳ pas
        pendant la frappe) ; « sauf le logo Renault » reste cherché. De même « les personnes sauf les personnes »,
        que le modèle de langue écrit de « tout le monde sauf moi » ;
      · **« TOUT sauf… » se lit sans le modèle de langue (2026-12-04)** — « tout sauf les visages et les plaques »
        était compris « face, license plate » 4 fois sur 4 : l'INVERSE, sans un mot. Les mots se reconnaissent
        en TÊTE de la phrase tapée, geste ou « toute l'image » compris (`natural_logic`, `everything` ;
        `resolve_everything`), et le lancement est refusé en disant quoi faire, « Inverser » activé ou non. Aucune
        liste ne connaît toutes les tournures : quand la phrase dit « sauf » et que le texte compris ne porte AUCUNE
        exception, le lancement est refusé aussi (`lost_exception`). ⚠ « ne floute rien sauf les visages » l'est donc
        également : il faut écrire « les visages » ;
        Deux ajouts à la consigne système essayés d'abord et retirés : dans la section de l'exception, les autres
        phrases reculaient (« toutes les plaques sauf… » 0/4) ; dans une section à part, rien ne reculait mais la
        phrase restait comprise à l'envers (0/4) ;
      · **relu à neuf le 2026-12-04** — la première version lisait « tout sauf… » comme la sélection quand
        « Inverser » était activé : « tout sauf la personne en rouge » laissait tout le monde net, et « Inverser »
        désactivé ensuite (qui ne refait que le floutage) rejouait le plan à l'envers. Et en vidéo, une preuve
        qu'on ne revoit plus d'une seconde ne vaut plus : la piste a pu passer à quelqu'un d'autre. La profondeur est
        mesurée une image par seconde : un plan repris de l'objet entre deux mesures (`plane_inherited`) ne prouve ni
        ne dément rien. ⚠ Limite : un RANG (« la plus proche ») ne voit pas une piste qui change de personne ;
      · ✅ **« Inverser » ne garde net que ce qui est PROUVÉ (décision de Fabien, 2026-12-04)** — la sélection y
        reste nette, et suivait la prudence d'une demande : une personne à la couleur incertaine répondait à « la
        personne en rouge ». La prudence se retourne désormais partout (`sharp=True`) :
          – la demande se prouve par les règles des exceptions (`detections._spared`) ; une couleur ou une taille
            décochée, et la plage de profondeur, se prouvent autour de CHAQUE image (`_proven_near`, une seconde) ;
          – une exception retire tout ce qui PEUT y répondre (`_spared(doubt=True)`) : « sauf Paul », que rien ne
            sait reconnaître, retire donc tous les visages ; « sauf les enfants » lit aussi un « enfant » sous le
            seuil, et le visage qu'un enfant contient ; « sauf la plus proche », la première de chaque image ;
          – l'interpolation ne rend net ni un passage écarté (réglage, doute ou retrait à la main), ni ce que seule
            la position relie (`by_frame(sharp_from=…)` : sur une vraie vidéo elle ajoutait 413 visages à 376,
            52 désormais), et rien n'est prolongé.
        Le floutage dit combien sont floutés faute de preuve. Une demande nue (« les visages ») et une zone posée à
        la main restent nettes : rien à prouver. ⚠ Ce que le détecteur a cherché sans le trouver (« sauf les
        enfants ») n'est pas là : un enfant NON DÉTECTÉ comme tel reste net. ⚠ Le prix : une couleur lue dans une
        boîte est rarement sûre, donc « la personne en rouge » floute vite tout le monde sans contours fins. Sur la
        page d'édition, un objet DÉSIGNÉ y reste net (la page le dit) ; pour flouter quelqu'un, retirer sa zone (✕)
        sur toute la séquence. Hors « Inverser », 26 vraies cards : sélection identique ; seule différence voulue, une
        vidéo analysée une image sur N, où « démenti trois images » compte les images de la VIDÉO et non les
        images analysées (une piste lue bleue deux secondes restait nette) : jamais moins de flou ;
      · **sans prix pour les autres phrases** : la règle de l'exception dans la consigne système faisait
        reculer « les petits visages » (3/4 → 1/4). Elle n'est plus envoyée qu'aux phrases qui disent une
        exception (`[[when except]]`, `prompt_skills.applicable`) ; les autres reçoivent leur consigne au
        caractère près. Vrai modèle, 4 passages : 35/36 sur neuf phrases à exception, dont trois rejouées
        chaque semaine (`common.prompt_understanding`).
      Une consigne qui dit SEULEMENT quoi épargner (« tout sauf les visages ») est refusée, en renvoyant à
      « Inverser ». ⚠ Éprouvé : vraies photos annotées, vraie qualification, vrai floutage, vrai modèle de
      langue, et de bout en bout sur deux vraies vidéos (2026-12-04, extraits de 5 s, code de l'arbre) : « toutes les
      personnes sauf celle en rouge » ne laisse nette que la personne en rouge, « tous les visages sauf celui de Paul »
      floute tout en le disant, « tous les visages sauf celui du premier plan » laisse nettes les TROIS personnes
      mesurées entre 2,1 et 2,8 m (le premier plan est une mesure, pas une seule personne ; pour une seule : « sauf le
      plus proche »). Cet essai a trouvé deux défauts plus anciens, corrigés :
      · **une consigne déjà comprise était retraduite du français** — « car » (la voiture) devenait « because », que
        SAM3 cherchait : depuis le 2026-11-25, « les voitures » pouvait ne rien flouter (`already_english`) ;
      · rien de retenu à flouter sur une vidéo faisait échouer l'étape (`by_frame`, prolongement des objets).
      · **des traînées floues fines sur les façades** (✅ 2026-12-04, question de Fabien : « formes peu sûres, ou vrai
        défaut au floutage ? ») — un défaut, à la DÉTECTION : quand le masque d'un objet est en plusieurs morceaux,
        `masks.xy` d'ultralytics les relie par un trait (`merge_multi_segment`), et le trait se floutait. Le moteur lit
        le masque (`mask_to_polygons`, comme SAM3) : un polygone par morceau, fût-il d'un pixel de large. Mesuré sur cinq images de la rue
        (yolo11m-seg) : 21 formes sur 116 en plusieurs morceaux. Au seuil 0,15, sur dix images, six portaient des traits :
        jusqu'à 36 000 pixels floutés pour rien par image, tous venus de formes peu sûres (0,15 à 0,32) — ce sont elles
        que le modèle rend en miettes ; le trait, lui, n'était dans aucun masque. ⚠
        Le contour est dans le document : une card déjà détectée garde ses traits jusqu'à une nouvelle détection. Les
        petites taches isolées d'un masque, elles, sont bien du modèle : elles se règlent au seuil. ⏳ Même lecture
        (`masks.xy`) au segmenteur de chaussée du cam_analyzer (`road_segmenter.py`), non touché ;
      · **revérification du soir, deux relecteurs neufs (✅ 2026-12-04)** — sous « Inverser », ce qu'on ÉCARTE est
        désormais RECOUVERT là où il touche ce qui reste net (`detections.left_out_over`, `sharp_objects`,
        `blur_utils._bring_back`) : rendre net le rectangle d'une personne rendait net le visage décoché qu'il contient, ou
        la voisine qu'il recoupe, depuis que l'inversion existe (25/11). Chaque objet net est jugé contre chaque écarté,
        sans ordre de peinture (le premier correctif peignait par couches : un bus décoché au fond redécouvrait un piéton
        décoché devant une voiture gardée). N'est PAS recouvert par un écarté :
        – le même objet vu deux fois (même piste ; sinon même place, à moins de deux pistes ou de deux couleurs sûres) ;
        – un objet que l'écarté CONTIENT, d'une autre classe (personne décochée, visage gardé) — sauf la classe d'une
          exception, et sauf deux classes à la même place (« voiture » et « camion ») : dans le doute, flou ;
        – une zone posée à la main, sauf par ce que l'utilisateur a retiré dedans (✕). La console dit combien restent nettes.
        Une classe cherchée pour relier seulement (la personne du « visage de la personne en rouge ») ne recouvre rien. Un
        RANG se juge aussi parmi les objets PROCHES du seuil (plus de la moitié, `RANK_DOUBT`), jamais parmi le bruit ni un
        morceau d'un objet sûr ; quand le premier est sous le seuil, rien ne reste net et la console dit quoi régler.
        Hors « Inverser » : une forme agrandie reste couverte, même en plusieurs morceaux. Les tests d'avant comptaient des
        boîtes ; les nouveaux regardent les PIXELS. Mesuré sur 26 vraies cards : sélection identique, inversée ou non ; le
        masque, lu dans la seule boîte de l'objet, donne les mêmes pixels (139 formes) en 0,3 ms au lieu de 0,7 ; peinture
        inversée en 1080p, avec des écartés : 21 ms pour 20 objets (10 avant), 87 ms pour 150 (21 avant).
        ⚠ Avec un détecteur à RECTANGLES, deux personnes qui se recoupent se floutent sur la partie commune : c'est le
        prix, les contours le réduisent. ⏳ Les miettes d'un masque (quelques pixels isolés) font de petites taches NETTES
        sous « Inverser » : sans risque, disgracieux — n'y garder que les morceaux d'une taille utile, à voir avec Fabien.
        ⏳ **Le seuil sous « Inverser », à trancher par Fabien** (vu en service le 2026-12-05) : un seuil bas est prudent quand
        on floute ce qu'on trouve, et l'inverse ici. Sur la rue, une « voiture » à 0,20 — notre propre habitacle, de la
        moitié de l'image — a laissé net tout ce côté. Proposé : sous « Inverser », un seuil plus haut par défaut
        (0,5 ?), toujours réglable ; en attendant, le relever à la main suffit, sans redétecter.
      ✅ Par la file en service le 2026-12-05 (une exception et une inversion, images regardées).
    - ⏳ **LES OPÉRATEURS LOGIQUES EN LANGAGE NATUREL** (rapprochement demandé par Fabien le 2026-12-03) —
      la LOGIQUE est commune (`core/conditions`, monde Data), les MOTS aussi (`common/utils/natural_logic.py`,
      l'exception et « tout sauf » seuls). Il reste à dire « et », « ou », « mais pas » dans une chaîne de conditions du
      Segmenter : intention et bornes à `WAMA_DATA_WORLD §9ter.6` ;
    - ⏳ **la couleur d'un objet posé sur un autre** — « le logo bleu sur le camion » : « logo on blue
      truck » ou « blue logo on white truck » (0/4), alors que « la plaque blanche de la voiture
      noire » est juste 4/4 ; et « les plaques du fond » devient « backplate » ou « name badge » (0/4) :
      la phrase est TRADUITE avant d'arriver au modèle qui en tire les concepts ;
    - **deux remèdes mesurés, aucun retenu** : une règle et un exemple de plus dans
      `anonymizer-detection.md` répare le logo 2 fois sur 4 et CASSE « les petits visages » (4/4 → 0/4) ;
      donner la phrase telle que tapée au même modèle : 39/48 contre 40/48 (le logo 4/4, mais « le
      visage de la personne la plus proche » 2/4). La variation vient aussi de la température (0,3,
      `STEADY_TEMPERATURE`). ⏳ À reprendre avec un jeu de phrases plus large (`WAMA_QUALITE`, levier
      « skills ») — pas à l'œil.
    ✅ **Les objets à flouter du mode Classes entrent au schéma (2026-12-03, décision de Fabien)** — un
    champ compact, le même au volet, dans la ⚙ d'une card ou d'un lot et au Studio : détail à
    `INPUT_MODEL_MATCHING §7ter`, retraits `R277`. 🔴 Trouvé par le relecteur neuf : une liste vide, ou des
    objets que le modèle DÉSIGNÉ ne connaît pas, finissait en card « réussie » sur un fichier intact ; le
    lancement le refuse désormais, en le disant (`tasks._refuse_blind_model`).
    ✅ Trouvé en le mesurant, corrigé : la clé de cache de l'enrichissement portait le NOM du skill,
    pas son texte — un skill corrigé, ou celui qu'un compte édite, servait l'ancienne réponse sept
    jours (`prompt_enrichment.enrich_generative`, garde `tests_skill_provenance`).
  Tenu par `tests_wama_params_fields` (V8), `tests_item_settings_contract`, `tests_detections`,
  `anonymizer.tests_task`. ⏳ « tout l'arrière-plan » par la seule profondeur (sans objet) attend
  toujours la carte de profondeur gardée ; ⏳ la jumelle `anonymizer_01` suit à sa régénération ;
  **Revérification (2026-11-29)** — quatre écarts de ma main ramenés à leur domicile : la
  profondeur a ses backends au contrat depuis septembre (`depth_backend.py`), et la glu de
  qualification appelait le moteur en direct depuis le 24/11 — donc hors du gouverneur — pendant
  qu'une fonction neuve, `depth_engine.engine_key`, redisait « ce modèle est-il servi ? » à côté
  de la porte commune : la glu passe par `backend_instance_for_key`, `engine_key` est retirée
  (née et retirée dans la même étape) ; la clé de catalogue se lit par la brique des clés
  (`model_keys.model_id`, au lieu d'un `split` réécrit dans `qualify_eta`),
  `depth_engine.catalog_key` rend la clé du défaut ; les deux bornes d'une plage passent par la
  borne unique du schéma
  (`param_schema.coerce_params`, au lieu d'un bornage écrit à part dans `_coerce_interval`) ;
  l'outil de l'assistant DIT la forme de la valeur d'une plage (`tool_api._arg_text`, type JSON
  `object`, garde générique `tests_mcp_server` — sans elle « interval [0–100%] » se devinait).
  Le serveur rechargé sert bien l'étape (page lue : la plage, le select, quatre réglages
  inversibles, plus aucun « Plans floutés » ; la route des options rend les deux modèles et sa
  prévision). ⏳ Relevé pour la session du cam_analyzer, rien touché : son
  `depth_estimator.depth_model_for` lit une clé de MOTEUR dans la session et retombe en silence
  sur le défaut pour une clé inconnue, et appelle le moteur en direct, là où la card de
  l'anonymizer porte une clé de catalogue servie par la porte commune des backends — deux formes
  du même choix ;
- « Quoi afficher » (`show_preview`, `show_boxes`, `show_labels`, `show_conf`) quitte les réglages
  de la card : l'aperçu « Pendant » est toujours là, et boîtes / libellés / confiance deviennent
  des options d'AFFICHAGE de l'aperçu quand il montre des boîtes ;
  ✅ **Étape 3 livrée (2026-11-28)** — les quatre réglages, leur groupe et leur section du volet
  sont sortis du schéma de la card (`REMOVAL_LEDGER R253`) ; la surcouche commune
  (`WamaPreviewOverlay`) porte trois bascules — boîtes, libellés, confiance —, gardées par
  navigateur, les mêmes pour le volet, la visionneuse, Comparer et la face « Pendant » ; celle-ci
  existe toujours pour une vidéo, son image publiée TELLE QUELLE avec ses détections en donnée
  (`preview_utils.publish_partial(overlay=)`, `PartialFrames.publish` : un troisième terme par
  vue) — un seul dessin, celui du navigateur, donc les pointillés sous le seuil de floutage et
  les bascules y valent aussi ; une détection DÉDUITE (interpolée) y reste grise, en pointillé,
  sans confiance ; le dessin côté serveur (`detections.draw`) et `register(overlay_options=)`
  sont retirés. Les quatre colonnes de `Media` restent le temps de la relance (`R254`) —
  *2026-11-29, relance mesurée : les quatre champs et celui de « Plans floutés » ont quitté le
  modèle (migration locale 0050 : défaut en base, puis sortie de l'état seul, le motif
  d'`accounts/0030`) ; leurs colonnes se suppriment après la relance SUIVANTE, les processus
  en service les nommant encore dans chaque requête — supprimées le 2026-11-30, migration
  locale 0051, après une relance complète mesurée (compagnons compris)*. Tenu par
  `tests_cap_from_js` (options d'affichage, document en ligne), `tests_preview_variants`,
  `tests_preview_faces`, `anonymizer.tests_task`, et le geste `common.preview_during` étendu.
- le SEUIL DE DÉTECTION au floutage (la détection garde ses boîtes avec leur confiance) — le
  Cam Analyzer le fait déjà (`display_anonymization.confident`, seuil par classe, avant
  l'interpolation) ;
- tout réglage d'un process rapide (CPU, ou GPU court) RÉGLABLE EN DIRECT dans l'aperçu et la page
  d'édition ; la page d'édition ouverte pendant le traitement, au moins aussi complète que
  l'aperçu (Pendant, versions lisibles de la card et de sa card mère, comparaison
  `media-preview.compareView`), tout en briques UI déclarées ;
  🔄 **Étape 5, marche 1 (2026-11-29) — les réglages du floutage SUR la page d'édition** :
  - ce que le floutage couvre, et comment, est UNE fonction (`anonymizer.tasks.blur_selection` :
    corrections, seuils, demande, « ce qu'on floute », plage de profondeur, interpolation, réglages
    de rendu), sortie de la glu `_blur` qui la lit — la tâche comme une page qui ESSAIE des
    réglages posés sur l'élément sans l'enregistrer ; la marche suivante (l'image peinte en
    direct) la lira telle quelle ;
  - les deux pages (image, vidéo) déclarent les réglages qui ne périment QUE l'étape qu'elles
    rejouent (`surfaces.BLUR_SETTINGS`, lus par l'accesseur commun `process_pipeline.declared_stales`
    — celui de `AppPipeline.watched_of` — : un réglage neuf du floutage y entre de lui-même, un
    réglage qui périme aussi une autre étape n'y est jamais) et les
    montrent au volet par la brique commune `item_settings` — écrits par la route commune des
    réglages, comme la ⚙ ; « Appliquer » rejoue le floutage ;
  - au commun : les réglages d'une page reçoivent les choix lus sur la sortie de l'élément
    (`options_from` — `surface_views._settings_of` → `item_schema_choices`, sur le schéma de
    l'élément `app_modes.element_schema`, la lecture de la ⚙), et la
    brique montre un réglage que le schéma réserve à un contexte de saisie (`contexts`) : la
    déclaration de la surface fait foi.
  Tenu par `tests_surfaces.SettingsOfAPageTest` (générique : toute surface) et
  `anonymizer.tests_task`. *Revérifié le 2026-11-29 au soir : deux lectures écrites à part
  ramenées à leur accesseur commun (`declared_stales` au lieu d'une relecture de `Param.stales`,
  `element_schema` au lieu du schéma principal de l'app).* ⏳ Restent de l'étape 5 : l'image
  peinte EN DIRECT depuis ce tri — **forme décidée par Fabien le 2026-11-29 (« on verra à
  l'usage »)** : le SERVEUR recalcule le tri à chaque réglage changé (`blur_selection`, 0,3 s
  mesuré sur SEQ08-01) et rend la géométrie par image, le NAVIGATEUR peint (flou, pixellisation,
  masque), sans aller-retour pendant la lecture — les règles du tri restent écrites une seule
  fois, en Python (l'écart à la cible du 25/11, « aucun aller-retour à chaque réglage », est
  voulu) ; la page
  ouverte pendant le traitement ; les versions lisibles de la card et de sa card mère ; la
  comparaison en brique ;
  ✅ **Désigner un objet, à l'écran (2026-12-04)** — Fabien ne trouvait pas comment cliquer sur un objet pour le
  flouter dans toute la séquence : le bouton n'existait que dans le panneau « Suivi d'objet », sous les versions, hors
  de vue à 1080 comme à 1000 pixels de haut. Il est maintenant dans les OUTILS de l'image (l'outil s'annonce à la brique
  qui montre le média, bus `pick-offer` / `pick-toggle`), le panneau au-dessus des versions, et il vient à l'écran au
  clic ; l'attente du modèle se dit (87 s à froid) ; Échap ou un clic à côté renonce (l'outil restait
  pris). Joué en service, vrai moteur : un clic, 75 images sur 75, accepté, appliqué, la personne floutée partout — la
  chaîne entière qu'attendait le palier du 2026-11-16. Tenu par le scénario `common.axis_follow`. Une disposition de
  page déjà ENREGISTRÉE par un utilisateur n'est pas touchée : le bouton des outils y est quand même ;
- la VITESSE : mesuré sur SEQ08-01 (813 images 1280×720, 13 854 formes) — sélection +
  interpolation 0,3 s pour toute la vidéo ; peinture 36 ms/image (masque plein 34 : le flou n'y est
  pour rien) ; fichier complet 65 s (décodage 3,6, peinture 29,5, encodage ~32). Profil : la moitié
  de la peinture dans le fondu de chaque forme (un flou gaussien de noyau 101 par forme, au flou
  progressif 100) et un tiers dans la composition sur la boîte qui RÉUNIT toutes les formes (l'image
  entière, en flottants) — deux défauts d'algorithme, OpenCV est déjà en C++.

**Décisions de Fabien (2026-11-25, soir) — plan validé, étape 1 livrée (`96bc87a39`)** :
- **SEUIL au floutage, PAR CLASSE**, réglé à côté de « Ce qu'on floute », et dans l'aperçu et la
  page d'édition partout où le changer a un sens. L'affichage montre tout, la confiance lisible,
  ce qui est sous le seuil en pointillé (en attendant l'étape 5) ; la bande « trouvé » et les
  choix de « Ce qu'on floute » ne comptent que ce qui sera flouté. Défauts : la meilleure valeur
  MESURÉE par classe, 0,25 sans mesure (mesures existantes : plaques EgoBlur au seuil 0,1 —
  `PROSPECTION_PIPELINE.md:2395` — et visages WIDER au seuil 0,25 — `:2517` —, chacune à UN seuil :
  aucune courbe, à mesurer sur ces deux bancs). Une card déjà détectée garde son ancien plancher :
  la relancer.
- **Le PLANCHER de la détection** (question de Fabien : « pourquoi pas tout détecter et filtrer à
  l'affichage ? ») : c'est le seuil le plus bas utile, MESURÉ (la courbe rappel/fausses alertes
  qui s'aplatit), pas un choix — « tout » au sens strict, c'est des centaines de boîtes de bruit
  par image (`MAX_DETECTIONS = 5000`, `anonymize.py:17`) que la qualification, le suivi et chaque
  lecture paient. Le document le DIT (`conf_floor`) et c'est aussi le bas du curseur d'affichage.
  Filtrer après coup rend exactement ce qu'aurait rendu la détection au seuil (la NMS garde la
  boîte la plus sûre), sauf ce que le SUIVI jetait : ⚠ `venv_linux/lib/python3.12/site-packages/ultralytics/trackers/track.py:96-97`
  garde les seules boîtes associées par BoT-SORT (nouvelle piste ≥ 0,25, second appariement ≥ 0,1,
  `venv_linux/lib/python3.12/site-packages/ultralytics/cfg/trackers/botsort.yaml:7-9`).
- **SUIVI COMMUN** (« profite-t-on du tracking comme dans le cam analyzer ? ») : aujourd'hui YOLO
  suit par le BoT-SORT d'ultralytics réglé par défaut, les autres détecteurs (EgoBlur, RT-DETR,
  SAM3 image, LocateAnything) ne suivent rien — d'où SEQ08-01 sans aucune piste et la chaîne de
  maillons (`object_keys`). Proposé : un suivi a posteriori sur le DOCUMENT (après l'union des
  modèles, tout détecteur), qui associe aussi les boîtes peu sûres ; puis le seuil jugé par
  OBJET (un objet sûr une fois est flouté sur toute sa vie) ; les pièces du tracker du cam_analyzer
  qui valent en espace image (recollage, doublons, vote de classe) passent au commun.
- **ANONYMISATION D'IMAGES / VIDÉOS COMMUNE et VISION COMMUNE** : le texte a `common/privacy/`
  (moteur + service préchauffé :8003). Pour l'image, les pièces sont déjà au commun (détecteurs,
  `detection_ensemble`, document `detections`, qualification, `blur_utils`, `video_render`), mais
  la CHAÎNE (comprendre → détecter → suivre → qualifier → choisir → peindre → encoder) vit dans
  `anonymizer/tasks.py` et le cam_analyzer a la sienne. Le cam_analyzer est le second consommateur
  attendu par §17bis : la chaîne s'extrait au commun, le Detector, le futur montage vidéo, le
  Studio et le monde Data la consomment. Pas de processus résident (la GPU passe par les workers
  et le gouverneur) ; le clic interactif a déjà le sien (`live_track_task`).
- **Le direct pendant la lecture** : la cible de l'étape 5 est un aperçu peint dans le NAVIGATEUR
  depuis le document gardé (aucun aller-retour serveur à chaque réglage) ; le fichier final est
  rendu par le serveur avec les mêmes réglages. Hors du direct : changer de modèle de profondeur ou
  détecter une classe nouvelle (GPU).
- Cam_analyzer : les apports à remesurer de son côté sont consignés
  (`CAM_ANALYZER_CHAINE_TRAITEMENT.md §Autres limites n°9`).
- **Ordre du traitement** (question de Fabien, même soir : « le suivi, la profondeur, la couleur
  devraient passer après le filtre du seuil ? ») : deux seuils. Le PLANCHER (à la détection) — sous
  lui rien n'existe, rien n'est traité. Le SEUIL DE FLOUTAGE (par classe, réglable en direct) —
  jugé par OBJET (sa meilleure confiance), il vient donc APRÈS le suivi, qui a besoin des boîtes
  peu sûres pour prolonger un objet sûr (BYTETrack : `venv_linux/lib/python3.12/site-packages/ultralytics/trackers/byte_tracker.py:292-294`,
  une boîte faible ne fonde jamais une piste). La qualification se fait au-dessus du PLANCHER : la
  profondeur est une carte PAR IMAGE quel que soit le nombre de boîtes
  (`detection_attributes.py:164`), le reste quelques ms par boîte — sans quoi baisser le curseur
  ferait apparaître des objets sans couleur ni plan, à requalifier au GPU. ✅ *(relevé du 2026-12-26 :
  mesuré le 26/11, +27 à +29 % d'objets au plancher 0,10 et +55 à +60 % à 0,05 ; plancher par défaut
  fixé à 0,05.)* surcoût à MESURER
  (2b) ; s'il est réel, qualifier au-dessus du seuil choisi et le reste à la demande. Ordre :
  détecter au plancher → suivre tout → confiance de l'objet → qualifier → choisir et afficher.
- **Suivi : alignement anonymizer ↔ cam_analyzer** (Fabien : « s'appuyer sur ce que fait le cam
  analyzer […] aligner pour ne pas traîner deux réécritures ; ne rien casser, ne rien perdre, ne
  rien dégrader dans le cam analyzer ») : le commun a déjà une règle « même objet »
  (`detections._links`, gloutonne, même libellé exigé) ; le cam_analyzer suit en deux étages —
  BoT-SORT d'ultralytics par caméra pendant la détection (`cam_analyzer/tasks.py:1189`, à 0,10 :
  le « stockage exhaustif » de `tasks.py:1039` ne l'est pas sous 0,25 pour un objet NOUVEAU,
  `venv_linux/lib/python3.12/site-packages/ultralytics/trackers/track.py:96-97`), puis le suivi global en repère monde (`multicam_tracker.annotate_global_tracks`)
  dont quatre pièces valent en espace image : recollement un pour un (`one_to_one_stitches`),
  doublons d'une même image (`duplicate_chain_merges`), vote de famille (`dominant_family`), boîte
  distincte (`claims_distinct_box`). Plan (étape 2c) : ces pièces passent TELLES QUELLES dans
  `wama_data/functions/kinematics/` (le cam_analyzer y prend déjà `hermite_gap`,
  `trajectory_twins`) et le cam_analyzer les importe de là, prouvé par une comparaison
  ancienne/nouvelle version sur ses vraies entrées ; un suivi COMMUN après détection sur le
  document (le même traceur de la librairie, sur l'union des modèles, les boîtes non suivies
  GARDÉES — il rend l'indice de chaque boîte, `venv_linux/lib/python3.12/site-packages/ultralytics/trackers/byte_tracker.py:224`), puis ces pièces en pixels ;
  `_links` lit ces pistes. Le cam_analyzer ne change pas de comportement : son adoption est une A/B
  de sa session (n°9 c).
  - ✅ **Marche 1 (2026-11-26, `82ee46a7d`)** : les quatre pièces sont au monde Data
    (`wama_data/functions/kinematics/track_association.py`), DÉPLACÉES mot pour mot, le vocabulaire
    des familles passé par l'appelant (`dominant_family(families=…)`, le cam passe `CLASS_FAMILY`) ;
    HEAD contre nouvelle version, 20 000 comparaisons, 0 différence ; suites cam + Data vertes (798).
  - ✅ **Marche 2 (2026-11-26)** — le SUIVI COMMUN : `common/utils/detection_tracking.track_document`,
    appelé par l'ensemble des détecteurs sur l'UNION (`detection_ensemble.DetectorSet.detect`) ; le
    traceur et le réglage du cam_analyzer (BoT-SORT, `botsort.yaml` de la librairie), sans image
    (`gmc_method: none`) ; une classe à la fois ; une boîte suivie reçoit sa piste (`o<n>`), AUCUNE
    n'est retirée ; la boîte se retrouve par sa classe, qui porte son indice (celui que rend le
    traceur est le rang dans le sous-ensemble filtré, `venv_linux/lib/python3.12/site-packages/ultralytics/trackers/byte_tracker.py:405`). Et le chemin YOLO d'une
    VIDÉO ne suit plus pendant la détection (`anonymize.py`, `.predict()` au lieu de `.track()`) :
    `.track()` remplaçait les détections par les seules pistes du traceur (`venv_linux/lib/python3.12/site-packages/ultralytics/trackers/track.py:93-97`) — le
    plancher 0,05 et le seuil 0,15 des visages ne jouaient pleinement que sur les images. Mesuré en
    lecture seule sur deux vraies vidéos, chemin de HEAD contre nouveau, aux seuils de la card :
    #182 (visages) floutées 1 188 → 1 350, objets 40 → 50 ; #178 (visages + plaques) 6 261 → 7 085,
    343 → 412 ; **aucune boîte floutée avant n'est absente après** (IoU 0,5, même image, même
    classe). Les boîtes ne sont plus les boîtes LISSÉES du traceur, mais celles du détecteur. SAM3
    (description) garde son propre suivi par propagation.
  - ✅ **Marche 3 (2026-11-26)** — le seuil jugé par OBJET : le suivi commun pose sur chaque boîte
    suivie la meilleure confiance de sa piste (`object_conf`) ; `detections.confident` la lit avant
    celle de la boîte (un objet sûr reste flouté là où sa confiance faiblit, une boîte non suivie
    se juge seule), et sa jumelle du navigateur aussi (`WamaPreviewOverlay.belowThreshold`, la page
    d'édition la porte par `WamaDetections.objects`) — confrontées en V8 (`tests_cap_from_js`). Le
    cam_analyzer, qui délègue sa règle : INCHANGÉ — `confident` de HEAD contre le nouveau sur ses 4
    documents réels (117 182 boîtes, seuils de ses 4 profils, 3 132 comparaisons), 0 différence ;
    aucun de ses documents ne porte `object_conf`.
    ✅ **Revérification (2026-11-27)** — deux règles « même objet, meilleure confiance » coexistaient
    (le compte des objets trouvés par la CHAÎNE `_links`, le seuil par la seule piste du traceur) :
    une seule désormais, `detections._object_chains`, qui sert `found_objects` (sortie identique
    à HEAD sur 32 documents réels, 105 243 objets, 0 différence) et `with_object_conf` (posée à la
    fin de la détection, ensemble des détecteurs ET SAM3) ; le suivi ne donne plus que les pistes.
    Ferme le reste « un objet relié par la seule chaîne se juge boîte par boîte ». Mesuré sur
    #178 : 0 boîte perdue contre le jugement par piste, 5 828 gagnées — des images FAIBLES
    (0,05-0,15 pour 5 201) d'objets longs (plus de 5 images pour 5 849 boîtes faibles d'objets
    sûrs) ; #182 : 0 perdue, 251 gagnées. Et `dataset_formats.annotations_digest` ramené aux
    lectures communes (`provenance.sha256_of`, `output_process.files_fingerprint`) : l'empreinte
    de WIDER déjà rangée est la même.
- ✅ **Étape 2a livrée (2026-11-25, soir)** — le seuil de floutage PAR CLASSE :
  `detections.confident` / `threshold_of` (portés du cam_analyzer, `display_anonymization.confident`
  y DÉLÈGUE : mesuré avant le déport, 4 documents réels du cam_analyzer, 117 182 boîtes, les seuils
  des 4 profils et 3 000 cas tirés, AUCUNE différence ; suites du cam_analyzer et de
  `wama_data/functions` vertes, 798 tests) ; la détection au PLANCHER (`DETECTION_FLOOR` = 0,10,
  provisoire, la confiance de stockage du cam_analyzer ; gardé `conf_floor` par chaque détecteur,
  SAM3 garde le sien) ; `detection_threshold` devient le seuil de FLOUTAGE commun (`stales`
  floutage), `blur_class_thresholds` le seuil propre d'une classe (curseurs sous « Ce qu'on
  floute », forme commune `mapping` à `numeric_values`, `INPUT_MODEL_MATCHING §7ter`) ; bande
  « trouvé » et choix comptés au seuil (`found_above`), aperçu et page d'édition en pointillé sous
  lui. Une card détectée avant garde son seuil d'alors : la console le dit quand un seuil passe
  dessous. ✅ *(relevé du 2026-12-26 : 2b livrée le 26/11, 2c (marches 1 à 3) les 26 et 27/11
  (`82ee46a7d`).)* 2b mesure (plancher, défauts par classe), 2c suivi commun puis seuil jugé par OBJET
  (aujourd'hui la bande compte l'objet à sa meilleure confiance, le floutage juge encore chaque
  boîte).
- 🔄 **Étape 2b (2026-11-26) — mesurer le plancher et les seuils, et une régression de 2a
  rattrapée.**
  - **Régression de 2a, corrigée** : EgoBlur garde son seuil MESURÉ (0,1 à son échelle, « ses
    scores n'ont pas l'échelle de YOLO » : 59,5 % des plaques à 0,1, 50 % à 0,25,
    `egoblur_backend.py:4-7`) ; depuis le seuil de floutage commun, ses boîtes entre 0,1 et 0,25
    auraient été écartées au floutage (`anonymizer/tasks.py` `_blur` → `detections.confident`).
    Aucun document réel n'en portait (mesuré, lecture seule : 0 document EgoBlur), la prochaine
    card de plaques aurait perdu ~10 points. ✅ L'ÉCHELLE des scores entre au contrat commun des
    détecteurs (`FrameDetectionBackend.own_scale_threshold` / `to_common_score` / `to_own_score`,
    `common/backends/detection_base.py`) : un modèle qui déclare son seuil mesuré voit ses scores
    ramenés à l'échelle commune (ce seuil vaut `DEFAULT_THRESHOLD`, linéaire par morceaux) et
    reçoit le plancher de la card à SON échelle — le seuil par défaut floute ce que son seuil
    gardait, et le plancher s'applique à lui. SAM3 garde le sien (0,3 > 0,25 : rien de perdu ;
    son échelle reste à mesurer). ⚠ Faster R-CNN d'EgoBlur ne rend rien sous ≈ 0,125 commun (son
    seuil interne) : son `conf_floor` dit 0,10, le balayage montre des crans 0,02–0,10 identiques.
  - ✅ **Le balayage de seuils au banc** (`bench --task detect-boxes|detect-recall --sweep`,
    `model_manager/services/bench.py` `SWEEP_THRESHOLDS`, `at_thresholds`, `sweep_rows`) : les
    détecteurs passent UNE fois au plus bas cran, chaque seuil se lit par la règle commune
    `confident` ; rappel, précision, détections par cran, gardés au détail d'une mesure
    (`detail['sweep']`) ; un cran sous le plancher réellement appliqué n'est pas rendu.
    Honnêteté de la lecture : `yolov9s-face-lindevs` sur 400 images, passe directe à 0,25 contre
    ligne 0,25 du balayage — rappel 0,733 des deux côtés, 4 595 contre 4 598 détections (+0,07 %,
    les deux échelles de l'image ne sont pas strictement préfixe-stables ; côté du flou en plus).
  - **Mesuré, WIDER FACE val, 400 images régulières, IoU 0,5** (rappel / précision / détections) :

    | seuil | yolov9e-lindevs | yolov12l-face | yolov9s-lindevs | egoblur-face |
    |---|---|---|---|---|
    | 0,02 | 0,874 / 0,41 / 11 400 | 0,874 / 0,42 / 11 065 | 0,842 / 0,45 / 10 104 | 0,509 / 0,81 / 3 348 |
    | 0,05 | 0,856 / 0,56 / 8 222 | 0,854 / 0,57 / 8 071 | 0,818 / 0,61 / 7 141 | (idem) |
    | **0,10** | 0,833 / 0,67 / 6 636 | 0,831 / 0,69 / 6 482 | 0,793 / 0,73 / 5 821 | 0,509 / 0,81 / 3 348 |
    | 0,15 | 0,813 / 0,73 / 5 947 | 0,813 / 0,75 / 5 762 | 0,774 / 0,79 / 5 239 | 0,506 / 0,83 / 3 270 |
    | 0,20 | 0,799 / 0,78 / 5 505 | 0,796 / 0,80 / 5 326 | 0,755 / 0,83 / 4 878 | 0,502 / 0,85 / 3 150 |
    | **0,25** | 0,784 / 0,81 / 5 180 | 0,783 / 0,83 / 5 033 | 0,733 / 0,85 / 4 598 | 0,497 / 0,87 / 3 057 |
    | 0,30 | 0,770 / 0,84 / 4 918 | 0,766 / 0,86 / 4 751 | 0,718 / 0,88 / 4 362 | 0,487 / 0,90 / 2 896 |
    | 0,40 | 0,738 / 0,88 / 4 464 | 0,732 / 0,91 / 4 322 | 0,682 / 0,92 / 3 962 | 0,469 / 0,94 / 2 666 |
    | 0,50 | 0,704 / 0,92 / 4 107 | 0,685 / 0,94 / 3 910 | 0,645 / 0,95 / 3 634 | 0,454 / 0,96 / 2 536 |

    Lecture : la courbe NE s'aplatit PAS à 0,10 pour les visages YOLO (+2,3 points de rappel à
    0,05, +4 à 0,02, au prix de +24 % puis +72 % de détections et d'une précision à 0,41) ; le
    SURCOÛT de la qualification au plancher 0,10 = **+27 à +29 % d'objets** suivis et qualifiés
    au-delà de ceux floutés à 0,25 (+55 à +60 % à 0,05) ; la passe à 0,02 coûte aussi du temps de
    détection (130 contre 88 ms/image pour `yolov9s`, NMS sur plus de candidats). Rien rangé
    (`--record` aurait remplacé les mesures du jeu complet, 3 226 images, par un échantillon).
  - **Le banc des plaques** : la référence de contenants du 2026-10-10 (320 images, 4 caméras,
    `containment_v1`, empreinte `9170b4b5…`) n'a jamais été rangée sous `benchmarks/` — faite à la
    main dans une session, sans recette ; seules ses 16 mesures à 0,25 restent en base.
    ✅ Le banc PRÉVU par `WAMA_APPRENTISSAGE §8bis` point 4 est posé (2026-11-26) :
    `benchmarks/plates_lpr_v11_val_v1/reference.json` désigne la validation de « License Plate
    Recognition v11 » (Roboflow, CC BY 4.0, 2 048 images, vraies boîtes) là où elle est, sans la
    copier ni la déplacer (le rangement sous `sources/` attend la réorganisation) ; le format YOLO
    entre au lecteur commun (`dataset_formats.read_yolo`, `READERS['yolo']`, empreinte d'un dossier
    d'étiquettes `annotations_digest`). ⚠ Jeu d'entraînement courant des détecteurs de plaques
    publiés : biais à dire (✅ établi le 2026-12-04 : les cinq `license-plate-finetune` ont été
    entraînés dessus, leurs poids le disent ; la fiche et le banc aussi). Première passe arrêtée par le poste (mémoire pleine) ; ✅ **mesurée le
    2026-11-26 soir** (`bench --task detect-boxes --benchmark plates_lpr_v11_val_v1 --sweep
    --limit 500`, un processus par modèle, 8 détecteurs représentatifs, 543 plaques ; rien rangé) —
    rappel / précision / détections :

    | seuil | egoblur-lp | rtdetr-v2 | finetune-v1x (onnx) | finetune-v1s (onnx) | yolo11l_panoramax | yolov8m_face_plate_1080p | yolov8s_face_plate_720p | sam3 |
    |---|---|---|---|---|---|---|---|---|
    | 0,02 | 0,972 / 0,73 / 726 | 0,971 / 0,60 / 873 | 0,961 / 0,71 / 737 | 0,963 / 0,76 / 692 | 0,696 / 0,59 / 640 | 0,750 / 0,77 / 529 | 0,794 / 0,63 / 683 | — |
    | 0,05 | (idem) | 0,958 / 0,88 / 590 | 0,960 / 0,78 / 664 | 0,960 / 0,82 / 638 | 0,676 / 0,65 / 567 | 0,737 / 0,83 / 483 | 0,783 / 0,70 / 607 | — |
    | 0,10 | (idem) | 0,952 / 0,93 / 554 | 0,956 / 0,83 / 628 | 0,956 / 0,87 / 600 | 0,650 / 0,68 / 519 | 0,722 / 0,87 / 452 | 0,777 / 0,75 / 560 | — |
    | 0,15 | 0,971 / 0,76 / 695 | 0,941 / 0,95 / 539 | 0,956 / 0,86 / 604 | 0,952 / 0,88 / 586 | 0,641 / 0,72 / 483 | 0,711 / 0,88 / 437 | 0,762 / 0,78 / 533 | — |
    | 0,25 | 0,967 / 0,83 / 634 | 0,934 / 0,96 / 529 | 0,956 / 0,90 / 579 | 0,952 / 0,90 / 573 | 0,617 / 0,74 / 451 | 0,692 / 0,90 / 416 | 0,748 / 0,80 / 506 | — |
    | 0,30 | 0,965 / 0,87 / 599 | 0,934 / 0,97 / 525 | 0,952 / 0,91 / 570 | 0,950 / 0,91 / 570 | 0,610 / 0,75 / 441 | 0,676 / 0,91 / 404 | 0,737 / 0,82 / 486 | 0,950 / 0,87 / 596 |
    | 0,50 | 0,941 / 0,96 / 531 | 0,917 / 0,98 / 508 | 0,943 / 0,94 / 544 | 0,939 / 0,93 / 547 | 0,545 / 0,81 / 365 | 0,623 / 0,93 / 362 | 0,663 / 0,89 / 406 | 0,941 / 0,92 / 556 |

    Lecture : (a) sur ce jeu la courbe des plaques est PLATE sous 0,25 — EgoBlur gagne 0,5 point
    de rappel de 0,25 au plancher, RT-DETR 1,8 point à 0,10 —, le seuil y règle surtout la
    précision : **aucun seuil mesuré n'est posé pour les plaques**, le seuil commun (0,25) garde
    leur rappel ; (b) ce jeu est FACILE (plaques grandes et nettes) : EgoBlur y trouve 97 % des
    plaques contre 60 % sur les caméras embarquées basse résolution du banc par contenants
    (2026-10-10) — il ne remplace pas un jeu de caméras du labo ; (c) la précision LOCALE d'EgoBlur
    par tranche, recalé sur l'échelle commune, vaut 0 à 6 % sur [0,10-0,30) ici, 20 à 24 % sur les
    visages de WIDER : l'étalonnage dépend du modèle, de la CLASSE et du JEU — d'où un étalonnage
    par (modèle, classe), agrégé sur plusieurs jeux ; (d) SAM3 garde son seuil propre (0,3) : le
    balayage ne rend rien dessous, comme voulu ; (e) les deux `license-plate-finetune` ONNX
    coûtaient 0,7 à 1,3 s par image contre ~60 ms pour les autres : ✅ **vérifié et corrigé le
    2026-11-26** — ultralytics crée SA session onnxruntime, dont le fournisseur CUDA échouait
    (`libcudnn.so.9: cannot open shared object file`) : la session tournait sur le PROCESSEUR, en
    silence. Le préchargement des bibliothèques CUDA des paquets `nvidia-*`, qui ne vivait que dans
    `onnx_providers`, en sort (`onnx_utils.preload_cuda_libraries`) et `backends/anonymize.py`
    l'appelle avant un YOLO `.onnx` : session sur CUDA, 8 ms par image à 640 px. ⚠ Reste mesuré :
    chaque NOUVELLE forme d'entrée coûte 70 à 300 ms au premier passage (le mode de recherche
    cuDNN n'y change rien d'utile : `DEFAULT` 70-95 ms mais 40-65 ms ensuite, contre 10-25) ;
    l'Anonymizer choisissant la taille d'inférence par image, un LOT d'images de tailles toutes
    différentes le paie à chaque image (banc : encore 750 ms par image), une vidéo une seule fois.
    ⏳ Si un lot d'images doit aller vite : regrouper les tailles d'inférence ONNX par paliers.
    Garde : `tests_onnx_runtime` (une session créée par une librairie, dans un processus NEUF,
    atteint la carte une fois préchargée ; contre-épreuve sans préchargement : le processeur).
    Non mesurés : les autres variantes `yolov8*_face_plate_*`, `finetune` n/m/l, LocateAnything 3B
    (trop lent pour 500 images).
  - ✅ **Décisions de Fabien (2026-11-26), appliquées** : (1) plancher **0,05** par défaut
    (`DETECTION_FLOOR`) ET un réglage EXPLICITE de la card, « Plancher de détection (a priori) »
    (`Media.detection_floor`, migration locale `anonymizer/0048`, groupe Modèle, périme la
    détection) : la confiance demandée au détecteur, distincte du seuil de floutage — il fait foi
    (`tasks.detection_floor` ne descend plus au plus bas seuil ; un seuil sous lui le dit à la
    console) ; (2) seuil de floutage des **visages 0,15** par défaut, comme seuil MESURÉ d'une
    classe : `detections.MEASURED_CLASS_THRESHOLDS`, déclaré au réglage (`Param.key_defaults`,
    forme commune de la correspondance à nombres), lu sous les valeurs propres de la card par
    `process_pipeline.item_thresholds` (tâche, bande « trouvé », choix, aperçu) et par le
    formulaire (curseur à 0,15, ↺ « revenir au seuil mesuré »). Le cam_analyzer n'est pas touché :
    sa règle reçoit ses propres seuils de profil.
  - 🔄 *(relevé du 2026-12-26 : accord du 26/11, points ① et ② livrés le 27/11 (`score_calibration.py`) ;
    reste ③, sur décision, avec d'abord un jeu de plaques issu des caméras du labo.)* **L'ÉTALONNAGE par
    modèle — proposition (question de Fabien : un seuil par classe ne suffit
    pas si l'échelle des scores varie d'un modèle à l'autre)**. L'utilisateur garde UN curseur par
    classe ; c'est le score de chaque modèle qui se ramène à une échelle COMMUNE, mesurée :
    *la précision locale* — la part des détections justes autour d'un score, « la chance que la
    boîte soit vraiment un visage ». Le balayage la donne déjà, tranche par tranche (WIDER,
    400 images) : `yolov9e` 3 % sur [0,02-0,05), 8 %, 15 %, 17 %, 24 % sur [0,20-0,25), 29 %, 38 %,
    51 % sur [0,40-0,50) — les scores YOLO sont déjà proches de cette échelle, donc l'adopter ne
    bouleverse pas les seuils actuels ; `yolov9s` un peu sous-confiant (42 % sur [0,20-0,25)) ;
    EgoBlur visages après son ancre (`own_scale_threshold`) 24 % sur [0,20-0,25) : l'ancre unique
    tient. Marches : ① le balayage rangé (`--record --sweep`) garde ces tranches par (modèle,
    classe, jeu) ; ② une courbe monotone score → précision locale en est tirée (régression
    isotone) et appliquée à la détection pour TOUS les moteurs (le chemin YOLO compris,
    `backends/anonymize.py`), l'ancre déclarée restant le repli et un modèle non mesuré disant
    « non étalonné » ; ③ les seuils mesurés d'une classe se lisent alors sur cette échelle.
    **Plusieurs jeux** : chaque mesure porte l'identité de son jeu (`reference_sha256`) ;
    l'étalonnage agrège les jeux déclarés d'évaluation, et un jeu sur lequel le modèle a été
    entraîné (`lindevs` ↔ WIDER, les YOLO plaques ↔ Roboflow probablement) est écarté ou signalé
    pour lui — d'où, plus tard, le corpus d'évaluation agrégé (`WAMA_APPRENTISSAGE §8bis`). D'ici
    là : une évaluation approximative, dite comme telle. Décision attendue avant ①-③.
    → GO de Fabien le 2026-11-26 (« on revient à l'étalonnage par couple ensuite »).
    ✅ **① et ② (2026-11-27)** — `model_manager/services/score_calibration.py` : `bench --task
    detect-boxes --sweep --record` garde le balayage par (modèle, classe, jeu) en `ResultEvaluation`
    à VALEUR NULLE (`internal_quality.internal_scores` écarte toute ligne sans valeur : le choix des
    modèles ne la lit jamais), et ne range plus, en balayage, la mesure principale (un échantillon
    ne remplace pas la mesure du jeu complet) ; `curve(model_key, classe, exclude=…)` réunit les
    jeux, tranche par tranche (comptes exacts `tp` gardés par cran, grille étendue jusqu'à 0,90),
    et rend la précision locale monotone (ajustement isotone) ; `calibrated(courbe, score)`.
    ⏳ ③ L'APPLICATION change ce qui est flouté : elle exige la PROVENANCE de chaque boîte (le
    modèle qui l'a vue, aujourd'hui absente d'une union, `detections.merge`), un score étalonné
    gardé à côté du score brut, et des seuils mesurés relus sur cette échelle — mesure avant/après
    et décision d'abord.
    **Mesuré le 2026-11-27** (11 balayages rangés, WIDER 400 images, LPR v11 500 images ; les 19
    mesures principales du choix des modèles inchangées, 3 226 images) — score brut → précision
    locale à 0,15 / 0,25 / 0,50 : visages yolov9e 0,16 / 0,27 / 0,55, yolov12l 0,17 / 0,28 / 0,66,
    yolov9s 0,23 / 0,38 / 0,70, EgoBlur 0,21 / 0,30 / 0,64 ; plaques EgoBlur 0,02 / 0,05 / 0,50,
    RT-DETR 0,34 / 0,34 / 0,68, SAM3 0,02 / 0,03 / 0,23, finetune-v1s 0,07 / 0,15 / 0,38,
    yolov8m_face_plate_1080p 0,44 / 0,57 / 0,76. ⚠ **Ne PAS appliquer ③ aux plaques sur ce seul
    jeu** : LPR v11 est FACILE, ses vraies plaques ont toutes un score haut, les scores faibles y
    sont des fausses alertes — sur les caméras embarquées du labo, c'est l'inverse (EgoBlur 59,5 %
    de rappel à 0,1 contre 50 % à 0,25, 2026-10-10) : étalonner sur LPR v11 ferait DÉFLOUTER les
    plaques réelles. Les visages bougent peu (YOLO proche de l'identité). Préalable : un jeu de
    plaques des caméras du labo (vraies boîtes), puis ③ par classe, la classe sans jeu
    représentatif restant non étalonnée.

**Restes nommés (2026-11-25)** : ✅ B : attributs tirés de la DESCRIPTION, relations et rang
(ci-dessus) ; ✅ le rang par objet sur une vidéo (sans attendre D : piste ou chaîne) ; ✅ un texte
libre qualifie au premier ▶ ; ✅ qualification avec profondeur jouée sur une vraie vidéo (lecture
seule) ; ⏳ un objet jamais mesuré laisse son image non classée — mesurer plus souvent quand un
rang est demandé, si le besoin se montre ; 🔄 *(relevé du 2026-12-26 : forme décidée et réglages sur la
page livrés le 29/11, versions de la card et leur comparaison par la brique `card_versions` ; restent la
peinture en direct, la page ouverte pendant le traitement et les versions de la card mère.)* **réglage
EN DIRECT dans la page d'édition**
(proposé par Fabien le 2026-11-25 : curseur de profondeur, matrice de couleurs — tout est déjà
gardé, seule la profondeur demande le GPU) : la page montre aujourd'hui le document brut, la
sélection ne vit que dans la modale ; à faire en gardant la règle en Python (`within_request`),
une profondeur relative à la scène (ZoeDepth n'est pas métrique) et la CARTE de profondeur gardée
comme l'étage 1 du cam_analyzer (`DepthFrame`) — décision attendue ; ⏳ le compte 22 a enregistré une description VIDE
en mode Description (réglage du volet, antérieur) : ses cards neuves ne décrivent rien — à lui
dire, rien n'est touché ; ✅ *(relevé du 2026-12-26 : jumelle recréée le 29/11 avec ces champs.)* la
jumelle `anonymizer_01` n'a ni les champs de la qualification ni
le défaut (copies du 23/11, tests propres déjà cassés à l'import).

**Restes nommés (2026-11-24)** : ✅ A.5 et la décision (2) (2026-11-25) ; ✅ *(relevé du 2026-12-26 :
livrée avec B le 25/11 (`detection_attributes.read_concept`).)* la forme structurée à
attributs avec B ; ✅ jumelle `anonymizer_01` régénérée (`app_sandbox substitute anonymizer_01 apps`, ses
champs de port, `TWINS_AWAITING_PROJECTION` vidé) après le commit des champs neufs de `Media` ;
⏳ ses tests PROPRES échouent à l'import — `tasks.py`/`views.py` générés le 23/11 sans les fonctions
que les tests copiés de la source appellent (`detect_media`, `new_media_settings`, `process_media`,
`check_sam3_installed`…, mesuré `manage.py test wama.anonymizer_01`) : reste du générateur
(`tasks_gen`/`views_gen`), antérieur à ce chantier, hors de la suite complète ;
⏳ `WamaDetections.labelChoices` propose « face » quand la
surface ne donne rien (`wama-detections.js`, le défaut de l'anonymizer écrit dans une brique
commune) — à tirer de la déclaration de l'app quand le Detector la reprendra ; ⏳ LocateAnything :
29,6 s par image sur une foule — réservé aux concepts qu'aucun détecteur dédié ne couvre, et la
vidéo attend D (suivi par SAM3 entre images-clés).

### 17ter. Reconstruction 2D→3D + chaîne objets 3D (consigné 2026-08-18 — NON ouvert)

> Cas d'usage moteur (Fabien 18/08, domicile = `STUDIO_VISION.md` chaîne 3) : photo de véhicule(s)
> → segmentation (detector §17bis) → reconstruction 3D → médiathèque → passerelle **virtualib**
> (librairie d'objets 3D existante hors WAMA) → simulation Unreal Engine ; retour 3D→2D via
> l'Imager (insertion dans un décor généré). Même règle qu'au §17 : **capability-first** (§16.6) —
> d'abord un manifeste `function` « image→3D » (nœud studio natif), une app dédiée seulement si
> l'usage le justifie.

**Candidats modèles (prospection à jouer — chaîne Ollama-first/HF existante)** : **TRELLIS**
(Microsoft, MIT), **TripoSR** (Stability+Tripo, MIT), **Hunyuan3D-2.x** (licence communauté
Tencent — OK recherche Lescot, à vérifier pour livrables partenaires/valorisation),
**Stable Fast 3D / SPAR3D** (Stability community). Mono-image → mesh texturé, VRAM ~6–16 Go
(passe sur la 4090). Licence+auteur en base comme d'habitude (politique licences).

**Conversions 3D au CONVERTER (intention Fabien, 2026-08-30 — formats À DÉFINIR)** : des
conversions d'objets 3D pourraient rejoindre le converter média — objets Blender, Unreal
Engine, formats d'impression 3D, etc. Rien n'est listé ici volontairement (« à définir ») :
le jour venu, le geste est balisé — la nature `3d` existe (`OBJECT3D_EXTENSIONS`, pivot GLB
déclaré ci-dessus), ajouter les formats = étendre `SUPPORTED_CONVERSIONS` du `format_router`
ET son miroir `DOCUMENT_EXTENSIONS`-like (une entrée `'3d'` d'`input_types`/`output_types` du
converter), la card/le menu « Envoyer vers » suivent PAR DÉRIVATION. ⚠ Le témoin
hors-vocabulaire de `tests_codegen_lot` est un `.glb` : il devra changer À NOUVEAU quand le
converter déclarera `3d` (l'invariant survit, pas le témoin — c'est prévu par son docstring).

**⚠ Reconstruction PLAUSIBLE, pas métrique** : les faces occultées sont HALLUCINÉES (un véhicule
partiellement visible sort complet mais inventé). Parfait pour des props de simulation ; EXCLU
pour toute reconstruction mesurée. → à déclarer en **métadonnée** du modèle/de la fonction
(même geste que la licence au §17), pas en mémoire humaine. **Niveau de qualité = PROGRESSIF
(décision Fabien 18/08)** : commencer par le plus facile (mono-image, props plausibles), puis
approfondir en testant jusqu'où on peut aller (multi-vues, fidélité au véhicule réel).

**Trous d'infrastructure (dans l'ordre)** :
1. ✅ **Taxonomie (fait 2026-08-18)** : catégorie `'3d'` + `OBJECT3D_EXTENSIONS` (pivot **GLB**)
   déclarées dans `common/app_registry.py` — `normalize_types`/`category_of_path`/ports studio/
   `TYPE_GROUPS` médiathèque en dérivent (validé : `glb→['3d']`) ; type d'asset `object3d`
   déclaré dans `media_library/models.py` (migration 0013, no-op SQL, appliquée WSL2).
2. ✅ **Médiathèque : ingest + aperçu des objets 3D — FAIT le 2026-09-13 (soir)**, sur A′ :
   - **ingest** : un `.glb`/`.gltf` déposé (ou rangé depuis une sortie d'app) reçoit ses
     `attributes` LUS du fichier par la sonde commune (`media_probe.probe_object3d` — table
     des matières glTF, sans décoder : format, faces, rig, animations) et un MIME `model/…`
     (`mime_utils`, qui PRIME sur la stdlib — elle ne connaît aucun format 3D) ; ce que
     l'utilisateur saisit prime sur la sonde (`services.enrich_asset_from_file`, posé sur les
     deux chemins d'entrée) ;
   - **aperçu** : `media-preview.js` ouvre pour `model/…` la visionneuse commune
     `common/js/wama-3d-viewer.js` (module ES, three vendorisé : GLTF/GLB et FBX, cadrage sur la
     boîte englobante, orbite, grille, 1ʳᵉ animation jouée, contexte WebGL libéré à la
     fermeture), chargée À LA DEMANDE par l'importmap — une page sans importmap retombe sur le
     téléchargement sans erreur. La médiathèque inclut l'importmap ; obj/stl/ply/usd sont
     acceptés à l'ingest mais restent au téléchargement (aucun loader vendorisé) ;
   - **attesté** : cube GLB fabriqué octet par octet (tests) → 12 faces, riggé, 1 animation
     lus ; dans le navigateur : card `fa-cube`, `<canvas>` WebGL monté dans la modale, méta
     « GLB • 1 maillage • 1 animation », canvas retiré à la fermeture, 0 erreur console (8/8).
   - ⚠ **TROUVÉ EN CHEMIN : `three.core.js` MANQUAIT sur disque depuis le vendoring du 21/08**
     (le build est scindé depuis r170, `three.module.js` n'est qu'une façade qui l'importe) :
     TOUT import de `three` — TalkingHead compris — tombait en 404 dans le navigateur, et la
     garde `VendoringTest` ne demandait que la façade. Récupéré depuis npm (0.180.0, façade
     vérifiée identique), versionné avec la LICENSE (MIT), `update_vendors.sh` et la garde
     complétés.
3. ✅ **Port studio 3D — le port existe, mais il nomme une NATURE MÉDIA** (rectifié le
   2026-09-17, décision de Fabien : *« on garde object_3d dans le monde média »*).
   ⚠ Ce point disait, du 13/09 au 17/09 : « `DataType.OBJECT_3D` déclaré, et la nature
   `object3d` le porte en `data_type` ». **Ce type était un JUMEAU** — la même chose nommée
   deux fois, une par monde — et le SEUL du dépôt. Mesuré avant retrait : **1 producteur**
   (`studio.image_to_3d`), **aucun consommateur**, **zéro occurrence dans le Lab**, et
   `Nature.data_type` n'était lu que par un test.
   **Ce qui tient désormais** : un objet 3D est un FICHIER média, sa nature est `3d`
   (`MEDIA_CATEGORIES`) ; le port de sortie de la fonction nomme cette nature, et le
   vocabulaire admis aux ports accepte déjà les natures média
   (`app_registry.known_port_types`) sans fusionner les deux taxonomies. Le futur nœud
   d'insertion (trou 6) attendra donc un port `3d`, pas un type de donnée.
4. 🔄 **Manifeste `function` « image→3D » + backend — ÉCRIT le 2026-09-13, NON EXÉCUTÉ**
   (le premier run GPU se fait avec Fabien — règle crashs hôte) :
   - **modèle** : `huggingface:triposr` au catalogue (`_discover_image_to_3d_models`, poids
     `stabilityai/TripoSR` MIT sous `MODEL_PATHS['vision']['triposr']`, moteur `triposr`,
     `capabilities.reconstruction='plausible'` — déclaré, pas en mémoire humaine). Retenu vs
     TRELLIS / Hunyuan3D-2 / SF3D parce que SEUL sans extension CUDA à compiler ;
   - **backend** `common/backends/image_to_3d_backend.TripoSRBackend` (contrat commun, ENGINE
     `triposr`, résolu par `backend_for_key`) sur le code VENDORISÉ (~~`tools/setup_triposr.sh` :
     clone épinglé + marching cubes → PyMCubes + `rembg` paresseux~~ *depuis le 2026-09-30 : route
     `library`, voie vendor — `manage.py install_library triposr`, dépôt épinglé
     `manifests/libraries/triposr.json` + correctif `patches/triposr_pymcubes_lazy_rembg.diff` ;
     `tools/setup_triposr.sh:26-27` n'en est plus que le lanceur — corrigé le 2026-10-31*) ; poids ~~par
     `hf_hub_download(cache_dir=…)`~~ DÉCLARÉS et installés par le pilote `files` du model
     manager depuis le 2026-10-18 (`TRIPOSR_FILES`, règle « par la route » d'`AGENTS.md`), la
     tâche studio attendant l'installation (`model_readiness.ensure_installed`) ;
   - **fonction** `studio.image_to_3d` (`studio/function_specs.py`, ports `image` → `3d` —
     DEUX natures média depuis le 2026-09-17, cf. point 3 ci-dessus ; `OBJECT_3D` jusque-là,
     tâche GPU `studio.gpu_tasks:image_to_3d_task` routée sur la file `gpu`, pas
     `studio`) ; **l'exécuteur passe désormais les FICHIERS de l'amont par port** à une fonction
     app-bound, et reconnaît un résultat-fichier (le nœud « Sortie » le range en médiathèque avec
     ses attributs lus) ;
   - attesté sans GPU : 9 tests (spec, ports, impl, catalogue → backend, contrat, routage,
     fichiers par port) ; **reste** : `--allow --apply` de `trimesh` + `PyMCubes` par la route
     `library`, `setup_triposr.sh` (le lancer : il passe par la route `library`), et le premier maillage — vérifier l'ORIENTATION des faces
     (permutation d'axes de torchmcubes reproduite, non attestée).
5. **Passerelle virtualib** : APRÈS collecte en médiathèque ; **IMPORT ET EXPORT (décision
   Fabien 18/08)**, export d'abord ; lien inter-mondes déclaré (manifeste), pas de glu ad hoc.
   *Précisé par Fabien le 2026-12-25 : la médiathèque d'objets 3D développée en interne se branche dans les DEUX
   sens, et WAMA se relie à Unreal pour réutiliser les modèles dans des scénarios d'expérimentation ou des scènes
   d'entraînement. Constat du jour : les sources de la médiathèque ne savent que chercher et télécharger
   (`media_library/providers/base.BaseProvider`), rien n'y dépose.*
6. **Insertion dans une scène générée** (retour 3D→2D ET avatar-dans-décor, chaîne 4 studio) :
   couture PARTAGÉE — règle du second consommateur, cf. `STUDIO_VISION.md ⚑ Convergence`.
   NE PAS extraire par anticipation.

**APP DE MODÉLISATION 3D — ✅ DÉCIDÉE par Fabien le 2026-12-25, ⏳ rien n'est écrit.** *« On n'est pas obligé de
faire tout dans la même app. On peut déjà commencer par une app pour la modélisation, notamment pour modéliser
des personnages. […] Les personnages pourraient alors être directement réutilisables dans l'Avatarizer »* — le
périmètre de départ est donc la modélisation ; Unreal et les scénarios d'expérimentation pourront vivre
ailleurs. Ses questions du jour :
comment évaluer les modélisations sans card pour les porter, le coût d'une app qui envoie ses demandes aux
programmes 3D (Blender, Unreal…), et un outil comme MakeHuman — des corps réglés à la main, ou générés en LOT.
- **L'évaluation n'a pas besoin d'une app** : `ResultEvaluation` (contre une référence) et les contrôles SANS
  référence (`result_evaluation.register_check`, déclarés par process) l'affichent sur toute card. Ce qui manque
  est la card du résultat 3D.
- **Forme proposée** : le programme (Blender d'abord) est un réglage ; entrées texte, image, 3D ;
  sorties `.blend`, `.glb`, vues. Un Blender sans fenêtre PAR CARD, avec sa scène, jamais celui que l'utilisateur
  a ouvert. Administrateurs seulement tant que l'exécution de code n'est pas isolée.
- **Commencer par les PERSONNAGES** : réglages déterministes, ni modèle de langage ni code écrit par un modèle, lots
  reproductibles par graine. Ne pas réécrire MakeHuman : son extension pour Blender, MPFB (code GPL v3 ou plus,
  éléments CC0 ; génération aléatoire en masse depuis la 2.0.17), à essayer sur Blender 5.3 et par script —
  aucun des deux n'est vérifié.
- **L'Avatarizer consomme les personnages, sans que l'app soit calée sur un moteur** (Fabien, même jour : *« il
  pourra prendre de nouveaux modèles par la suite, il n'est pas figé »*). La chaîne existe : le fichier porte des
  ATTRIBUTS lus par la sonde (`media_probe.probe_object3d` : `rigged`, `face_rig`, `visemes`), le modèle déclare
  ce qu'il exige, `input_attribute_verdict` tranche (`avatarizer/workers.py`). Aujourd'hui TalkingHead demande un
  visage aux 52 formes ARKit : un profil d'export « avatar parlant » les porterait. Un nouveau modèle déclare
  ses exigences, l'app n'a pas à le connaître.
- **Premiers essais avant l'app** : un personnage MPFB, sans fenêtre et par script, qui PARLE dans l'Avatarizer ;
  puis le même, de Blender à Unreal, squelette ANIMABLE à l'arrivée. Epic documente
  un serveur MCP officiel et expérimental à partir d'Unreal 5.8 ; des imports en série iraient mieux par un script fixe.
- ⚠ Pour l'entraînement de modèles : des curseurs tirés au hasard ne sont pas une population réelle — les
  répartitions se choisissent, et chaque sortie garde « synthétique » avec ses réglages.
- **Réponse de Fabien, 2026-12-25** : la médiathèque 3D interne n'a pas encore d'API, elle est à construire
  pour cette communication ; il part, lui, sur la dernière version d'Unreal, mais son labo emploie une version
  antérieure pour les expérimentations (le serveur MCP officiel, à partir de la 5.8, n'y servira donc pas).
  Ces communications viennent APRÈS : l'app se construit d'abord **AUTONOME**, chaînable avec d'autres
  (l'Avatarizer par exemple). Il cherche de son côté de meilleurs modèles pour l'Avatarizer.

**SENS INVERSE 3D→2D — arbitrage à trancher (question Fabien 19/08) : avec ou sans modèle IA ?**
Le retour 3D→2D se décompose en DEUX étapes que rien n'oblige à traiter pareil :
  a. **Rendu** (objet 3D → image sous un point de vue) : **DÉTERMINISTE, aucun modèle IA
     nécessaire** — Blender headless (`bpy`, CLI) ou three.js offscreen, tous deux déjà dans
     l'orbite du projet (three.js sera vendorisé pour la preview médiathèque, trou 2 — ✅ vendorisé le
     21/08, cœur complété le 13/09, aperçu médiathèque livré). Un
     modèle IA ici serait une régression : on perd le contrôle exact de la pose, de la focale
     et de l'échelle, qui sont précisément ce qu'on veut MAÎTRISER pour une expérimentation.
  b. **Harmonisation** (le rendu doit *appartenir* au décor : lumière, ombre portée, grain,
     perspective) : **c'est là — et là seulement — qu'un modèle IA se justifie**. Candidats :
     img2img/inpainting à faible force conditionné par profondeur (qwen-image-edit est DÉJÀ
     actif), ou un modèle de compositing/relighting dédié si la qualité ne suit pas.
  → **Règle proposée** : commencer SANS modèle IA (rendu + collage), mesurer, n'ajouter le
  modèle qu'à l'étape (b) si le résultat ne tient pas — même discipline que « capability-first ».
  ⚠ Ne PAS confondre avec la **synthèse de vues nouvelles** (novel view synthesis) : elle sert
  à *fabriquer* des vues quand on n'a pas de 3D ; ici on A la 3D, donc elle est hors sujet.

**PoC sans attendre l'app detector** : SAM3 (déjà prompt-piloté dans l'anonymizer) → crop →
modèle 2D→3D → GLB. Partie GPU : **avec Fabien uniquement** (règle crashs hôte).

**AVATARS — deux usages déjà prospectés (ne pas re-prospecter)** : la veille complète est
`docs/construction/archive/PROSPECTION_AVATARS_2026-08-17.md`, **mise à jour le 2026-09-30 par
`docs/construction/archive/PROSPECTION_AVATARS_2026-09-30.md`** (cf. §Études/veille) (12+ candidats, licences vérifiées au fichier ;
⚠ Hunyuan EXCLUT l'UE). (a) **consignes offline** avec avatar « scientist » → EchoMimicV3-Flash
/ StableAvatar ; (b) **mode avatar temps réel de l'AI-Assistant** → 1ʳᵉ voie **TalkingHead**
(MIT, rendu NAVIGATEUR three.js, zéro VRAM serveur, visèmes FR). **Le lien avec le 3D est
direct et sous-exploité** : (b) rend un GLB dans le navigateur — c'est le MÊME moteur de rendu
que le trou 2 (preview médiathèque) et que le rendu (a) ci-dessus. Vendoriser three.js une
fois sert les trois. L'« avatar avancé intégré dans un décor » (chaîne 4 studio) est la
rencontre des deux chantiers : avatar rendu + insertion dans une scène générée (point 6).

## 18. Réorganisation de l'arbre en MONDES — **1ʳᵉ marche FAITE le 2026-08-22 (monde Data)**

- **Constat 2026-07-27** : `wama/common/` (14 sous-packages) mélange glu de plateforme (sa vraie
  vocation) et services de domaine qui préfigurent des mondes. Le problème n'est PAS la taille,
  c'est le mélange des étages.
- **Cible** : un monde = un package frère de `wama/` (précédent vivant : `wama_lab/`). Si le monde
  Data grossit → `wama_data/` à côté, PAS un éclatement de `common/`.

### ✅ Marche 1 — le monde DATA est sorti de `common/` (2026-08-22, demande de Fabien)

La cible ci-dessus était juste et a été suivie **à la lettre** : `wama_data/` est une racine sœur,
pas un éclatement de `common/`. Ce que la prévision n'avait pas tranché, c'est **où passe la
frontière** — et c'est la seule vraie décision :

> Le registre de fonctions et la taxonomie de types RESTENT dans `wama/common/catalog/`. Fait
> mesuré, pas doctrine : `wama_lab/cam_analyzer/function_specs.py` y déclare des fonctions du
> **Lab**, et les manifestes `function`/`dataset` du substrat en dépendent. Les loger dans
> `wama_data` ferait dépendre le Lab et le substrat du monde Data.

**Défaut trouvé et corrigé au passage** — c'est lui qui rendait le déport risqué : `load_all()`
citait `wama.common.data` ET `wama_lab.cam_analyzer` **en dur**. Le substrat nommait deux mondes,
donc le déport l'aurait cassé **silencieusement** (catalogue à moitié vide, aucune erreur). Le
registre parcourt maintenant les apps installées ; chaque monde se déclare dans son `ready()`.

⚠ **Les conditions d'ouverture n'étaient PAS remplies** (portage anonymizer/imager non fini) —
décision de Fabien, à qui la structure coûtait plus cher que l'attente. Ce que la condition
protégeait a donc été vérifié explicitement à la place : `check_app_conformity` re-passé après le
déménagement, **grille inchangée** (la grille analyse `wama/<app>/`, que le déport ne touche pas),
`conformity_report.json` identique. Reste vrai pour la suite : ne PAS enchaîner sur le monde
Médias tant qu'un chantier multi-instances est ouvert — un refactoring d'imports transverse casse
toutes les partitions à la fois.

- **Marches suivantes (non ouvertes)** : monde Médias (`wama/` confond encore plomberie projet +
  10 apps média + plateforme transverse), puis structuration interne de `common/` — `utils/`
  (61 fichiers, 9 859 lignes) et `static/` (8 384) sont les vrais blocs, pas `data/` (5 107, 13 %).
  ↳ *Mesure du 2026-10-26 : `utils/` 100 fichiers, 29 149 lignes ; `static/` 35 938 lignes (js + css
  hors vendors) — le déséquilibre s'est creusé.*
  **Sortir Data n'a PAS désengorgé `common/`** et ce n'était pas le but : la justification est
  doctrinale.

### 18.0bis Génération-MIROIR + surfaces de travail (idées Fabien 2026-08-03 soir, cadrées)

**① Génération-miroir (pilote)** — régénérer UNE app simple depuis son manifeste (bac à sable
worktree) et la CONFRONTER à l'app portée. Le diff devient un instrument qui sépare :
trou de PORTAGE (la générée l'a, la portée non) vs spécificité NON DÉCLARÉE (la portée l'a,
le manifeste l'ignore → trou du FORMALISME, à déclarer). Garde-fous : comparaison par le
COMPORTEMENT (grille + smoke Playwright + endpoints sur l'app générée), jamais par diff
textuel ; PROLONGEMENT du roundtrip existant (même corpus, même gate consistency), pas un
2ᵉ mécanisme. Candidat n°1 : converter (93 %, zéro modèle IA) ; sinon reader. Bénéfice :
même sans finir les ports à la main, la boucle générer→diff→corriger-le-manifeste converge.
✅ *Marqué le 2026-11-10* : pilote converter du 2026-08-11 (`app_regen_check`, jumelle `converter_01`).

**② Surfaces de TRAVAIL déclarées** — les apps exigent souvent une UI dédiée complémentaire
(édition médias, correction transcription, édition texte). Germe EXISTANT : la page de
correction du transcriber (TRANSCRIBER_CORRECTION.md) = première « surface de travail »
attachée à une card, hors file. Cible : la DÉCLARER comme facette du manifeste (type de média,
primitives requises — forme d'onde, synchro texte, recadrage, diff…) + petit catalogue de
primitives d'édition vendorées que les manifestes composent. Le pipeline « cloner une app
GitHub → l'observer au Playwright → transposer » = récolte de PRIOR-ART UX (précédent
MusicVideoGenerator), pas une transposition automatique (colle spéculative).
🔄 *Marqué le 2026-11-10* : registre `common/surfaces.py` et facette `surfaces` rendue par `codegen/surfaces_gen.py` ; ~~⏳ aucun manifeste d'app réelle ne la porte encore~~ → le soir même, la facette est EXTRAITE des apps réelles (crochets par chemin pointé, `WAMA_MANIFEST_SPEC`) ; ⏳ les crochets de page (`value`, `saved`, `edit_state`) et les fonctions anonymes restent refusés.

**③ Portage wama-lab** — EN DERNIER : la valeur des apps lab EST leur UI dédiée ; ② est le
prérequis (sinon on les aplatit dans le moule card-centric ou on re-code du spécifique).
**Séquence actée : imager → pilote ① → formalisme ② → lab.**

### 18.1 Analyse critique en anticipation du monde DATA (2026-08-03, revue avec Fabien)

**Ce qui est sain** : le précédent `wama_lab/` (monde = package frère) fonctionne ; l'enveloppe
des manifestes porte déjà `world` ; les kinds `dataset`/`function`/`pipeline` existent ; tout
l'outillage d'auto-maintenance (grille, redondances, faits, gate nocturne) est world-agnostique.

**Trois problèmes structurels du couple `wama/` + `common/`** :
1. **`wama/` confond trois étages** — plomberie projet (settings/celery/urls), monde MÉDIA
   (10 apps) et plateforme TRANSVERSE (`common`, `accounts`, `model_manager`, `media_library`,
   `studio`, `filemanager`, `api`). Décision ACTÉE : monde = package frère (`wama_data/` dès son
   premier commit, avec ses commons internes) ; `wama/` = plateforme + monde média ASSUMÉ et
   documenté (déplacer 10 apps portées serait un churn injustifié).
2. **`common/` mélange les étages, et le bon critère de tri n'est PAS le sujet** mais la
   **largeur de consommation** : ≥ 2 mondes = transverse (`ffmpeg_utils` : média + lab + data) ; 1 seul monde = ça appartient au monde (`tts/` : synthesizer + avatarizer = média).
   Étiqueter les sous-packages dans `common/README.md` AVANT la naissance de data — sinon les
   briques data (dataframes, map-matching — embryons déjà dans cam_analyzer) tomberont dans
   `common/` par gravité.
3. **`wama/tool_api.py` (~2 700 l. au 03/08 ; 4 906 l. au 2026-10-26) confond moteur et implémentations** — moteur transverse
   (`execute_tool`, sanitize, bornes) + outils du monde média. Scission au fil du code-gen F6
   (chaque app générée possède son `tool_api.py`, la racine garde moteur + registre) — pas avant.

**Le risque data** : la médiathèque (`media_library`/`UserAsset`) est médiacentrée ; sans
généralisation en *bibliothèque d'assets typés* AVANT la première app data, un `data_library`
jumeau naîtra (duplication fondatrice). **La chance data** : premier monde **manifests-first** —
corpus, roundtrip, rôle librarian et grille existent AVANT sa première ligne ; écrire le
manifeste d'abord et développer le code-gen facette par facette contre lui, au lieu de créer un
4ᵉ legacy à porter.

### 18.2 Contrôle MÉCANIQUE de la structure — `check_structure` (outil ③ de l'auto-maintenance, à créer)

> Même patron que §16.9 : règles = contrats déclarés, vocabulaire consommé depuis les registres
> (`APP_CATALOG` — jamais recopié), corpus d'acceptation = les violations VIVANTES, pragma
> d'exception motivé (`wama:structure-ok — <raison>`), scénario au stage `consistency` nocturne.

Règles sur le graphe d'imports (AST, top-level ET locaux) — **état MESURÉ au 2026-08-03** :
| Règle | Mesure | Statut |
|---|---|---|
| `common/` n'importe JAMAIS d'une app (inversion d'étage) | **12 violations** (`app_registry`, `batch_parsers`, `batch_utils`, `document_export`, `llm_utils`, `reference_comprehension`…) | backlog de triage (comme les 73 du détecteur de redondance) |
| app média → app média interdit | **0** | acquis à VERROUILLER |
| monde → monde hors glu déclarée (common/tool_api/capacités) | **1** (`cam_analyzer/utils/sam3_road_analyzer.py` → anonymizer) | à instruire : la brique SAM3 est-elle transverse ? *(relevé du 2026-12-26 : ce cas est soldé (SAM3 est au substrat depuis le 07/09), mais un autre import existe, `cam_analyzer/utils/display_anonymization.py` vers `wama.anonymizer.parallel_detection`.)* |
| module de `common/` consommé par UNE seule app | à mesurer | informatif : candidat au rapatriement (symétrique du détecteur de redondance) |

**Acceptation** : l'outil doit retrouver les 12+1 violations ci-dessus. Ne pas le livrer sans.
Création : idéalement AVANT l'ouverture du §18 (il mesure le point de départ du déménagement)
et AVANT la première app data (il garde la frontière du monde naissant).

### 18.3 Exporter une app HORS de WAMA — ⏳ prospectif (idée de Fabien, 2026-11-06), rien d'ouvert

> Idée : exporter à terme **n'importe quelle app construite dans WAMA** — exemple de départ, le
> converter, sans GPU —, par exemple en exécutable Windows, par extraction et génération
> DÉTERMINISTES : sans LLM, comme la génération d'apps elle-même. Mesuré et consigné le jour même ;
> on y reviendra.

**Condition posée par Fabien** : une app n'est exportable que si elle est **complète et
fonctionnelle par génération depuis son manifeste** — le conventionnel rendu par `codegen`, les
moteurs déclarés (`processing.backend_routes`) recopiés tels quels, puisqu'ils sont le métier.
État au 2026-11-06 (registre du bac à sable, `converter_01`, substitutions de la nuit) : `apps`,
`urls`, `views`, `templates`, `tasks`, `function_specs`, `params` générés tiennent ; `models` revient
au témoin (`cross_app_options`, lu par `utils/cross_app.py:45`, perdu à la génération : le manifeste
ne porte que `cross_app_options_legacy`) ; restent copiés `utils/` (4 fichiers, 523 lignes),
`converter.js` (692) et `base.html` ; 26 emplacements de glu marqués (vues 15, tâches 11). Le suivi
de cet écart vit dans `WAMA_APP_GENERATION_ROUTE §11 #41`, pas ici.

**Fermeture d'import du converter, MESURÉE le 2026-11-06** — analyse statique par AST (rien n'est
importé ni exécuté), trois sortes d'arêtes : *à l'import* (niveau module ou classe, `AppConfig.ready()`
compris), *différée* (corps de fonction), *par chaîne* (chemin pointé écrit en littéral). Script
hors dépôt, reconstructible sur cette description.

| périmètre | modules | lignes | librairies tierces |
|---|---|---|---|
| le converter seul | 19 | 2 955 | — |
| démarrage : imports + `ready()` de common, accounts, converter + middlewares, context processors, templatetags | 97 | 37 538 | 6 : django, celery, pgvector ; optionnelles django_redis, psutil, django_auth_ldap — **aucune lourde** |
| + imports différés | 556 | 186 156 | 94 (torch, transformers, diffusers, nemo, TTS, ultralytics, litellm, mcp…) |
| + chemins écrits en chaîne | 670 | 216 552 | 101 |
| pour comparer : tout `wama/common` | 1 191 | 262 440 | |

Ce que dit la mesure :
1. **Le démarrage est sain** : aucune librairie lourde n'est chargée à l'import, la discipline des
   imports différés tient.
2. **Mais le substrat n'est pas étagé** : les 111 imports différés partis du démarrage mènent TOUS
   au même bloc d'environ 466 modules, aucun n'en est indépendant. La fermeture statique ne borne
   donc rien. Trois PONTS le soudent, chacun importe une dizaine d'apps :
   `accounts/permissions.py:341` → `tool_api` (15 apps) ; `common/utils/auto_model.py:195` →
   `cloud_models` → `model_registry`, dont la découverte nomme 10 apps ; `filemanager.views`
   (11 apps). Exemple mesuré alors : le converter atteignait diffusers en 6 sauts, par le
   gestionnaire de l'imager — retiré le 2026-12-03 (`R280`), la fermeture est à remesurer.
   ⚠ Et un pont **à l'import**, donc au démarrage de toute app : `common/app_registry.py:1872`
   importe `wama.converter.utils.format_router` au niveau du module (chargé par
   `common/apps.py:151`). Le substrat dépend de l'app converter : n'importe quelle app exportée
   l'emporterait, et sans elle `CONVERTER_OUTPUT_FORMATS` vaut `{}` en silence (`except
   ImportError`). Mesuré en comparant la jumelle `converter_01` à sa source : elle charge le
   paquet `wama.converter` dès le démarrage par ce seul chemin.
3. **Les pages tirent d'autres apps** : 32 gabarits (24 de common) ; `base.html` charge l'avatar de
   l'assistant (talkinghead, mediapipe, three.js, un `.glb`) ; des `{% url %}` vers filemanager (14),
   media_library, model_manager, transcriber, accounts ; le JS commun appelle `/model-manager/`,
   `/tts/`, `/avatarizer/`.
4. **Le manifeste n'énumère pas ce que l'app exige pour tourner** : `requires` = PyMuPDF seul
   (`manifests/apps/converter.json`, bloc `requires`) ; manquent Pillow, py7zr, rarfile, pypandoc,
   Chromium/Playwright ou WeasyPrint (`common/utils/html_render.py:9-17`) et les binaires ffmpeg et
   pandoc. Un export ne peut pas s'en servir comme liste d'empaquetage.
   *Précisé le 2026-11-06 (soir, mesuré) : quatre causes, pas une.* ① py7zr, rarfile, pypandoc,
   pdf2docx n'étaient pas SEMÉS (`library_index.librairies_de` ne cite qu'une librairie semée) —
   ✅ semés le jour même avec toute librairie que le code WAMA importe (décision de Fabien,
   `WAMA_MANIFEST_SPEC §7.4` point 3) ; ② Playwright et WeasyPrint passent par une BRIQUE commune
   (`html_render`), que la jambe d'app ne suit pas — ⏳ qu'une brique déclare ses paquets comme un
   moteur, à décider avec ce chantier ; ③ ffmpeg, pandoc, Chromium sont des outils système (strate
   3, `WAMA_MANIFEST_SPEC §7.4` point 5) — ⏳ ; ④ Pillow n'est PAS un trou de la règle : la
   dérivation le trouve (`['PyMuPDF', 'pillow']`), le manifeste du corpus était seulement périmé.
   ↳ *Relevé du 2026-11-10* : `requires` porte aussi pdf2docx, pillow, playwright, py7zr, pypandoc, rarfile, weasyprint (`b9081fe64`) ; ffmpeg, pandoc et Chromium restent non déclarés.

**Piste retenue pour étude — deux étages, le CŒUR et les APPS.** Fabien : empaqueter WAMA entier
pour un convertisseur n'a pas d'intérêt ; produire séparément le cœur et les apps, si. C'est
l'**achèvement de ce §18** (ses « marches suivantes », la scission de `tool_api` du §18.1 point 3),
pas un chantier neuf :
- **le cœur** : file, cards, paramètres, squelette de tâche, route des modèles, gouverneur,
  sélecteur, UI commune. Il n'importe aucune app ni aucun service de plateforme (assistant,
  partage, journal, mémoire, passerelle, studio) ; ces services deviennent des EXTENSIONS
  découvertes parmi les apps installées — « le registre ne connaît jamais ses producteurs »
  (`AGENTS.md`, règle des mondes), comme le registre de fonctions depuis le 2026-08-22 ;
- **les apps** : générées depuis le manifeste, plus leurs moteurs déclarés ;
- **l'export** : le cœur + N apps + un profil d'exécution autonome (SQLite, file `memory://` déjà
  décidée par `common/services/runtime_side.py`, un compte local, registre du gouverneur en
  mémoire), puis un gel (PyInstaller ou Nuitka). Tout déterministe ;
- **la garde** : « la fermeture du cœur ne contient aucune app », un budget qui ne peut que
  descendre — c'est la 1ʳᵉ règle de `check_structure` (§18.2, toujours à créer) étendue aux
  imports différés.
Le même découpage servirait WAMA lui-même : apps installables à la carte, déploiement d'un
sous-ensemble, multi-nœud.

**Apps à modèles IA** : faisable, mais l'app embarque la route d'installation (`install_from_spec`,
`model_readiness`), le catalogue, le sélecteur, le gouverneur, ses moteurs et leurs librairies
(torch CUDA : plusieurs Go) ; et le gouverneur doit d'abord savoir tourner hors de l'hôte WAMA —
§Gouvernance des ressources, point 6.

**Garde-fous et décisions de Fabien** :
- ⚠ ne pas ouvrir pendant un chantier multi-instances : un refactoring d'imports transverse casse
  toutes les partitions à la fois (§18, « Reste vrai pour la suite ») ;
- à trancher : le périmètre du cœur (comptes, partage, assistant) ; le moment ; l'ordre des ajouts
  au gouverneur ; une exception à « tout côté WSL » pour construire un `.exe` (ou d'abord un
  exécutable Linux depuis WSL) ; les licences de redistribution (pandoc GPL, PyMuPDF AGPL, ffmpeg
  selon sa compilation — `LICENSING.md`) ; et le pont `app_registry.py:1872` — la session des
  jumelles (2026-11-06) le range au substrat, pas au générateur, et propose un registre de formats
  DÉCLARÉ par l'app, lu sans l'importer ; elle cite le point 4 (`requires`) depuis
  `WAMA_APP_GENERATION_ROUTE §11 #41` ;
- rien d'existant : aucun `pyinstaller|nuitka|pywebview|briefcase` dans le code ni dans `docs/`
  (2026-11-06). Le plus proche, l'intégration au shell de l'OS (phase 12 du tableau des phases),
  est un autre sujet.

---

## 19. Passerelle de canaux conversationnels (Tchap/Matrix, Discord) — OUVERT le 2026-08-20

> **Domicile de ce chantier.** Le sujet n'était qu'une ligne d'horizon H3 (« Connecteurs
> conversationnels (Mattermost/Matrix) — après modèle de menace de l'assistant »). Arbitrage
> Fabien du 2026-08-20 : **ouvert**, en commençant par le maillon interne (étape 0) qui ne
> dépend d'aucun tiers. La ligne H3 renvoie désormais ici.

**Intention.** Utiliser WAMA depuis un canal de discussion — deux usages distincts :
1. **Usage utilisateur (labo)** : déposer un fichier, lancer une tâche, suivre son statut,
   récupérer la sortie — soit exactement ce que l'AI-Assistant sait déjà faire (48 outils ; 127 au 2026-11-10).
2. **Usage développeur (Fabien, depuis smartphone)** : lancer des audits/cartographies à
   wama-dev-ai, et déclencher des tâches Claude Code — surface SÉPARÉE et verrouillée.

**Ordre d'attaque (arbitré 20/08).** Tchap **d'abord** (souverain, DINUM, open source),
Discord ensuite (usage réel du labo). ⚠ Ce n'est pas un compromis : Tchap étant un fork
Element/Synapse, la DINUM confirme qu'« il n'y a pas de spécificité Tchap par rapport à
Matrix ayant un impact sur la création d'un bot ». Un adaptateur écrit contre **Matrix**
se développe et se teste sur un Synapse local, puis se pointe vers Tchap sans changement
de code. Précédents à lire AVANT d'écrire : le dépôt d'exemple **officiel**
[`tchapgouv/tchap-sample-bot`](https://github.com/tchapgouv/tchap-sample-bot),
[`etalab-ia/albert-tchapbot`](https://github.com/etalab-ia/albert-tchapbot) (bot LLM DINUM),
et le REX Insee (`simplematrixbotlib` / `matrix-nio`).
⛔ **Botpress abandonné** (piste 2025 non aboutie) : l'agent EST WAMA (boucle + outils) ;
Botpress n'ajouterait qu'une orchestration concurrente à maintenir.

> ⚠ **CORRECTION 2026-08-21 (reprise de Fabien — j'avais durci à tort).** J'avais écrit que la
> démarche DINUM était un préalable « à lancer tôt ». **C'est faux si le domaine est déjà
> autorisé** : on crée alors le compte du bot **comme un compte agent ordinaire, sans aucune
> démarche**. La demande à la DINUM (`tchap@beta.gouv.fr`) ne concerne QUE les domaines non
> encore référencés. Vérification à faire une fois, sur la page d'accueil de Tchap, avec
> l'adresse `@univ-eiffel.fr`. Les universités sont éligibles (établissements publics).
>
> **Ce qui EST une vraie contrainte, en revanche** (et que je n'avais pas vu) :
> - ⚠ **la notion de « compte de service » n'existe PAS sur Tchap** → le compte du bot est
>   soumis au **renouvellement périodique par email** (~11 mois). Il faut donc une **boîte mail
>   réellement accessible** pour le bot, et un rappel calendaire : sinon le bot meurt tout seul
>   au bout d'un an. À décider avec le service info du labo (alias ou vraie boîte).
> - ⚠ **l'inscription échoue SILENCIEUSEMENT** si l'adresse n'appartient pas à un domaine
>   référencé — un échec de création de compte ne dira pas pourquoi.
> - Bac à sable : `tchap.incubateur.net` accepte les adresses `*.gouv.fr`, mais les serveurs y
>   sont **instables et réinitialisables sans préavis** — ne rien y bâtir de durable.

**Bonnes pratiques Matrix/Synapse à intégrer DÈS l'écriture** (source : doc technique DINUM) :
- **`allowed_room_ids`** — restreindre le bot à une liste de salons explicite (patron du
  `config.toml` de `tchap-sample-bot`). C'est la garde la moins chère contre un bot invité
  n'importe où ; à poser dès le premier jet, pas après.
- **Ne JAMAIS se reconnecter à chaque appel** : partager l'access token. Sinon on crée des
  centaines de sessions et un volume de données considérable.
- **Délai entre invitations** en masse → rate-limits Synapse et frontaux web.
- Les droits ne s'accordent qu'à un compte **ayant déjà rejoint** le salon (à savoir pour
  promouvoir le bot administrateur).
- Un salon peut être créé directement (`POST /_matrix/client/v3/createRoom`) — l'invitation
  n'est pas obligatoire.

### 19.0 Extraction du moteur d'assistant — ✅ LIVRÉ 2026-08-20

Préalable à tout le reste, et bénéfique seul. La boucle agentique était enfermée dans une
vue session+CSRF (`views._chat_with_ollama`) : seule la page web pouvait converser.
Extraite en brique commune — **UN cerveau, N surfaces**.

| Livrable | État |
|---|---|
| `wama/common/services/assistant_engine.py` (`run_assistant_turn`) — mécanisme déclaré | ✅ |
| `POST /api/v1/assistant/chat/` (TokenAuthentication) = porte des canaux tiers | ✅ |
| `views.py` 750 → 332 lignes ; la vue web est un CLIENT du moteur | ✅ |
| Cloud passé par `llm_chat()`/LiteLLM **avec la boucle à outils** | ✅ |
| `_sanitize_history` — un client token ne peut pas injecter de tour `system` | ✅ |
| Validation bout-en-bout au navigateur (demande un LLM) | ✅ éprouvée en usage réel (fil web, §19.2, 2026-10-18, `3f817b0e`) |

**Deux défauts corrigés au passage** (trouvés en lisant le code déplacé) :
- `_chat_with_claude` **supprimée, pas déplacée** : elle appelait le SDK `anthropic` en
  direct sur un modèle FIGÉ (`claude-sonnet-4-20250514`, périmé) et **sans aucun outil** —
  choisir « claude » dans le sélecteur donnait un assistant amnésique de WAMA, incapable de
  lancer une tâche. Même piège que `_route_model_by_context` : un nom figé ne casse que le
  jour où l'on s'en sert.
- L'historique client n'était pas assaini — sans conséquence en même-origine+CSRF, mais
  inacceptable derrière un token.

**Persistance de conversation DIFFÉRÉE** (décision Fabien 20/08) : la brique mémoire/RAG est
en cours de livraison dans une autre instance (`WAMA_MEMORY.md`). `history` reste fourni par
le client à chaque tour (localStorage côté web, store du bot côté canal), exactement comme
avant. La jonction se fera **sans changer la signature** de `run_assistant_turn`.
✅ *Levée* : store §19.5 (`a48ead95`, 21/08) ; web et API tenus côté serveur depuis le 2026-09-15
(`a678ca94`, `wama/views.py:326`).

### 19.0bis Portes FICHIERS de l'API v1 — ✅ LIVRÉ 2026-08-21

Trou trouvé **en vérifiant, pas en supposant** : `/filemanager/api/…` est écrit pour un
navigateur — aucune authentification par token, et son `get_user()`
(`filemanager/views.py:26`) retombe sur l'**utilisateur anonyme partagé** hors session. Un
bot porteur d'un token s'y voyait refuser par CSRF ; et dans tout montage contournant le
CSRF, il aurait déposé les fichiers dans l'espace **anonyme** au lieu de celui du membre du
labo, **sans aucune erreur**. Sans ces portes, la passerelle ne peut ni recevoir une pièce
jointe ni rendre un résultat — préalable **dur**, pas un confort.

| Livrable | État |
|---|---|
| `POST /api/v1/files/upload/` (multipart `file`) → `{id,name,path,size}` | ✅ |
| `GET /api/v1/files/download/?path=…` | ✅ |
| `filemanager/services.py` — geste de dépôt **partagé** avec la vue web, qui l'adopte | ✅ |
| Gardes prouvées : tiers → 403, traversée `..` → 403 (3 formes), non-régression vue web | ✅ |

⚠ La garde d'accès reste `is_path_allowed()` **réutilisée telle quelle** — dupliquer une
garde de sécurité est la pire espèce de duplication : les deux copies divergent, et c'est
la moins relue qui laisse passer. Corollaire préservé : ajouter une app à `APP_CATALOG`
continue de suffire pour que ses fichiers deviennent accessibles.

### 19.1 Passerelle — cœur commun + adaptateurs 🔄

```
Tchap/Matrix ──┐
Discord ───────┤→  passerelle (1 process, N adaptateurs)  →  /api/v1/assistant/chat/
(futur…) ──────┘                                             /api/v1/tools/run/
                                                             /api/v1/files/{upload,download}/
```

Un **cœur commun** (appariement d'identité, entrée/sortie de fichiers, formatage) + un
**adaptateur mince par protocole** — jamais de logique métier dans un adaptateur.

**✅ Appariement d'identité — LIVRÉ 2026-08-21** (`wama/gateway/`, mécanisme
`gateway_identity`). Le canal **propose**, WAMA **dispose** : la personne demande la liaison
dans le canal → code court ; elle le saisit **déjà connectée à WAMA** → c'est cette session
authentifiée qui apporte la preuve, et la liaison est scellée sur SON compte. Un code volé
dans une discussion ne sert donc qu'à se lier soi-même à l'identité du voleur — aucun accès.
`account_for()` est la garde que tout adaptateur appelle avant d'agir ; elle rend `None`
pour un inconnu, ce qui doit se traduire par une invitation à se lier, **jamais** par un
traitement « en anonyme » (le piège mesuré en 19.0bis). 16 assertions vertes, scénarios
d'attaque compris (usage unique, réappropriation, pilonnage, expiration, déliaison d'autrui).
Décisions structurantes : app **hors `APP_CATALOG`** (sinon 0/72 dans la grille), **pas**
nommée `channels` (collision Django Channels), **pas** de `ScopedVisibility` (un secret ne
se partage pas — patron `UserProfile`).

**✅ Cœur + adaptateur DISCORD + `run_gateway` — LIVRÉS 2026-08-21.** Ordre inversé sur
arbitrage Fabien : **Discord avant Tchap**, parce que c'est nettement plus simple (ni
adresse mail institutionnelle à demander, ni E2EE, ni renouvellement annuel). ⚠ Réserve
consignée : Discord est **propriétaire et hors UE** — pour des données de recherche SHS
sensibles, la cible reste **Tchap** ; Discord sert le confort d'usage et le développement.

| Livrable | État |
|---|---|
| `gateway/core.py` — décide tout, ne connaît aucun protocole | ✅ |
| `gateway/adapters/discord_bot.py` — traduit, ne décide rien | ✅ |
| `manage.py run_gateway <canal>` (+ `--check` qui valide sans se connecter) | ✅ |
| 16 assertions vertes (sans réseau, sans LLM, sans GPU) | ✅ |
| Bout en bout réel (jeton Discord, serveur du labo) | ✅ **ÉPROUVÉ le 2026-08-22** |

**✅ Épreuve réelle du 2026-08-22** — bot `WAMA#3080` connecté au serveur du labo, salon
**privé** dédié, appariement bouclé (`demande` 19:16:16 → `liaison confirmée … → fabien.moreau`
19:16:31). Chaque maillon a fonctionné pour de bon : Discord livre le **contenu** du message,
l'adaptateur route vers le cœur, l'ORM écrit, la réponse repart dans le canal, et l'écran du
profil scelle la liaison sur le compte de la **session** authentifiée.

**Modèle d'usage arrêté par Fabien (2026-08-22)** — *« WAMA n'ira pas dans les canaux Discord,
le labo ne sera jamais d'accord. WAMA aura son propre canal. »* WAMA a donc **son** salon, il
n'entre pas dans ceux du labo. D'où la règle du code : dans un **salon déclaré**
(`WAMA_DISCORD_ALLOWED_CHANNELS`) il répond **sans mention** ; **partout ailleurs il est muet,
mention comprise** — la liste blanche **prime sur** la mention. Sans liste blanche il retombe
sur « répond si mentionné », que `run_gateway` signale explicitement comme n'étant PAS le
modèle retenu.

**Autres gardes** : une réponse **privée** n'est jamais publiée dans un salon (DM fermés → on
le dit, on ne replie pas) ; plafond 25 Mo en entrée ; aucune réponse aux bots ; un inconnu
obtient une invitation à se lier, **jamais** un traitement « en anonyme ».

⚠ **Trois pièges d'exécution.** `handle_message` est **bloquant** et touche l'ORM → appelé via
`asyncio.to_thread`, sinon le bot fige pour tout le monde pendant qu'une personne attend.

⚠ **L'intent `message_content` est privilégié** — et la panne n'est **PAS** celle que ce
document annonçait. Il y était écrit « le bot reçoit les événements mais `message.content`
arrive vide, panne silencieuse ». **Faux, mesuré le 22/08** : `discord.py` lève
`PrivilegedIntentsRequired` **à la connexion** et le process **meurt**, message de remède
compris. La panne est explicite et immédiate — bien plus facile à traiter que ce qu'on
craignait. Remède : portail développeur → application → **Bot** → *Privileged Gateway Intents*
→ cocher **MESSAGE CONTENT** seul (ni Presence ni Server Members : le code n'en demande aucun).

⚠ **Salon privé = le rôle du bot doit y être autorisé explicitement**, sinon il ne voit rien,
ne reçoit rien et **ne dit rien** — aucune erreur nulle part. C'est LA panne silencieuse de ce
chantier, celle contre laquelle il faut prévenir quiconque déclare un salon privé.

**✅ QR d'appariement — LIVRÉ 2026-08-31.** Le bot joint au code un QR (brique commune
`common/utils/qr.py`, mécanisme `qr` — segno, BSD-3, licence lue au texte) encodant la page
de profil avec `?link_code=<code>` ; la page PRÉREMPLIT le champ sans jamais soumettre
seule. **Zéro changement au modèle de sécurité** : le QR épargne la retape, la preuve reste
le clic « Relier » de la session authentifiée. Exige `WAMA_PUBLIC_URL` (env, cf.
`.env.example`) — sans elle, comportement historique (code seul), repli DIT en log ; segno
cassé → code seul aussi (le QR est un confort, jamais le chemin). Livré avec :
`Reply.attachments` (pièces sortantes EN MÉMOIRE, jamais écrites dans `media/` — le
symétrique du `Attachment` entrant), envoi `discord.File(BytesIO)` dans l'adaptateur,
6 tests (dont scannabilité RÉELLE : PNG décodé par OpenCV, pas « le PNG existe »).
⚠ Garde à ne jamais lever : le QR n'encode JAMAIS un jeton qui connecterait le scanneur
(QRLjacking) — `pairing_url()` porte cette doctrine. Validation ÉCRAN restante : un `!lier`
réel en DM avec `WAMA_PUBLIC_URL` posée (le harnais ne couvre pas le rendu Discord).
↳ **Trou de trajectoire découvert ET réparé dans la foulée (2026-08-31)** : le champ caché
`next` des 3 gabarits de login valait `request.path` (la page de login ELLE-MÊME) — **aucun
lien profond n'était honoré après connexion**, pour tout `@login_required`, pas que le QR ;
et le lien « S'identifier » de l'accueil (`LOGIN_URL='/'`) perdait le `?next=` reçu. Réparé
(`firstof request.GET.next …` × 3, lien d'accueil, `login_view`) avec la garde
anti-redirection ouverte (`url_has_allowed_host_and_scheme`, hôte courant seul) posée dans
le MÊME geste — ouvrir le fil `next` sans elle aurait créé un redirecteur ouvert au moment
où le QR met des liens profonds en circulation. 4 tests : `accounts/tests/tests_login_next.py`.
↳ ⚠ **RECTIFIÉ le 31/08 (revue de session)** : il était écrit ici que la trajectoire du QR se
perdait au lien « S'identifier » de l'accueil. **Faux — mauvaise maille.** Ce lien n'est rendu
que par `clearChatHistory()` (donc après un clic « Effacer ») ; au chargement, c'est un
placeholder codé en dur qui s'affiche. La maille porteuse est la **modale de login**, ouverte
automatiquement par la présence de `?next=`, dont le champ caché faisait partie des 3 corrigés.
La réparation était juste, l'explication non — *et c'est l'explication qu'on relit.*
↳ **Jumeau traité le 31/08** : `anonymizer/views.py::reset_user_settings` est le SEUL autre
consommateur de `next` du dépôt (balayage exhaustif) et n'avait **aucune** garde. Il a reçu la
même — c'est ce que « une garde se pose avec ses jumeaux » demandait, et qui manquait au geste
initial.

**⏳ Reste :**
- ✅ ~~**Store de conversation**~~ — livré le 2026-08-21 (§19.5, `a48ead95`) ; `_HISTORIQUES` supprimé
  (`gateway/core.py:46`). Texte d'origine : l'historique est
  aujourd'hui **en mémoire du process**, perdu au redémarrage.
- **Adaptateur Matrix/Tchap** (`matrix-nio[e2e]`, E2EE obligatoire — salons chiffrés).
- **Fichiers — sortie** : les `output_url` des `get_*_status` exigent une session → le bot
  re-télécharge via `/api/v1/files/download/` (✅ existe) et re-poste en pièce jointe. Le
  câblage `Reponse.fichiers` existe ; reste à le nourrir depuis les résultats d'outil.
  ✅ *Fait* : `Reply.files` nourri par `_produced_files` depuis les `tool_steps` (`7a5f6b30`, 29/08) ;
  un fichier trop volumineux est dit.
- **Discord** : slash commands **générées depuis `TOOL_REGISTRY`** (métadonnée-driven
  jusque dans Discord), en remplacement des commandes texte `!lier`/`!aide`.
  ✅ *Étape posée le 2026-11-06 : les commandes de l'assistant sont DÉCLARÉES une fois
  (`common/services/assistant_commands.py`, `/concile`, `/competence`, `/effort`, `/modele`,
  `/oublier`, `/code`, `/aide`) et jouées par `conversation_turn` pour le web, l'API et les canaux
  (`WAMA_LLM §A`) ; la passerelle ne garde que `lier`/`delier`.* ⏳ *Reste : générer les commandes
  NATIVES (`app_commands`) de cette déclaration — et de `TOOL_REGISTRY` si l'intention d'origine
  tient.*
- **Rate-limit** par identité de canal (§19.4 ④) — l'appariement borne le *qui*, pas le
  *combien*.
- ✅ **SUPERVISION — LIVRÉE le 2026-08-22.** `run_gateway discord` est désormais lancé par
  `start_wama_prod.sh` avec la garde `if ! pgrep` des autres services, arrêté avec eux en
  tête de script (donc sur du code à jour, et journaux tournés fenêtre fermée), et journalisé
  dans `logs/gateway-discord.log` (ajouté à `RUNTIME_LOGS`). **`--check` conditionne le
  lancement** : une instance sans jeton, sans `discord.py` ou avec des NOMS de salon au lieu
  d'identifiants saute le bloc **en le disant**, au lieu d'envoyer l'échec dans un fichier que
  personne ne lit. Ce qui a motivé le correctif : le crash de l'hôte du 22/08 a emporté le bot
  et rien ne l'a relancé — *une passerelle morte ne se voit pas*.
  ⚠ **`start_wama_dev.sh` ne lance PAS le bot, délibérément** : un bot répondant à de vrais
  utilisateurs depuis un code en cours d'édition n'est pas souhaitable, et deux process sur le
  même jeton traiteraient chaque message deux fois. La passerelle appartient à la prod.

> ✅ **Périmé, retiré le 22/08.** Il était écrit ici que « `confirm_link()` n'a pas encore
> d'écran ». **Faux** : l'écran existe et a servi à l'épreuve réelle — `accounts/views.py:864`
> (`channel_link_confirm`, route `profile/channel/link/`) + section « Canaux de discussion »
> de `profile.html:641-643`. C'est précisément cet écran qui apporte la preuve d'identité.

> ✅ **Faux bloquant retiré (vérifié le 21/08).** J'avais écrit ici que
> `POST /filemanager/api/import/`, session-only, bloquerait le parcours. **C'est faux** :
> les outils `add_to_<app>(user, file_path, …)` prennent un **chemin** et copient
> eux-mêmes le fichier dans la file. Le parcours « envoie un fichier → transcris-le »
> fonctionne donc de bout en bout sans cet endpoint, qui ne sert que le bouton d'import
> de l'UI web. Le porter en v1 reste souhaitable, ce n'est pas un préalable.

### 19.5 Store de conversation — ✅ LIVRÉ le 2026-08-21

| Livrable | État |
|---|---|
| `common/models.py` — `Conversation` + `ConversationTurn` (migration `common.0008`) | ✅ |
| `common/services/conversation_store.py` — fil, historique, enregistrement, effacement | ✅ |
| `assistant_engine.conversation_turn()` — enveloppe ; le moteur reste **sans état** | ✅ |
| La passerelle **adopte** le store — `_HISTORIQUES` (dict en mémoire) **supprimé** | ✅ |
| 16 assertions vertes, dont **3 fils distincts** pour un même utilisateur | ✅ |
| UI (menu des discussions, chat de l'accueil et du volet) | ✅ 2026-12-04 — marche 1, ci-dessous |

**Un fil = `(user, surface, thread_key)`** — c'est ce qui fait qu'un DM Discord, un salon
Matrix et un onglet de navigateur sont trois conversations distinctes sans que le moteur ait
à le savoir. Décisions structurantes : **3ᵉ table** et surtout pas `MemoryItem` (deux natures
⇒ deux tables — l'accident du 19/08) ; contrainte d'unicité sur le fil (sinon deux messages
simultanés du même salon scindent l'historique **en silence**) ; historique servi en ordre
**chronologique** même tronqué (à l'envers, il produit des réponses incohérentes sans que
rien ne le signale) ; `tool_steps` et modèle tracés (une conversation doit rester
**vérifiable** : qu'a-t-il lancé, avec quels arguments) ; **best-effort sur le stockage,
jamais sur la réponse**.

Reste : ~~l'UI web (liste des fils)~~ (✅ 2026-12-04) ~~et la **projection** vers la mémoire~~
(✅ 2026-12-01, les propositions de fin d'échange, `WAMA_MEMORY §6`) ; la marche 2, ci-dessous.

> ✅ **PLUSIEURS FILS, REPRIS PARTOUT — marche 1 (au web) ✅ 2026-12-04, marche 2 ✅ 2026-12-06** (Fabien : *« le fil
> n'est pas le même côté Discord et côté assistant. De plus, le fil est unique de chaque côté […]
> J'imagine éventuellement un menu déroulant avec toutes les discussions d'un utilisateur et la
> possibilité d'entamer de nouvelles discussions »*).
>
> ✅ **Les messages envoyés, rappelés par ↑ / ↓ (2026-12-26, demande de Fabien : « comme dans claude […] les 100
> derniers messages envoyés par conversation »)** — `conversation_store.sent_messages`, servis par
> `ai_chat_thread?sent=1` ; un début de texte filtre, ↓ rend le brouillon, les fichiers joints reviennent. Un
> envoi en ERREUR est gardé dans l'onglet (par compte et par discussion) et se rappelle après rechargement.
> La question d'un tour TUÉ avec son serveur s'écrit au fil à la relecture (`record_lost_turns` ; preuve :
> `process_control.process_identity`). Gestes : `ui_smoke_menus._sent_messages_gestures`. **Discussions
> parallèles** éprouvées le même jour : quatre tours à la fois (trois discussions d'un compte, une d'un autre
> portant la MÊME clé), chacun rend son mot de code, aucun ne contient celui d'un autre. *Limites connues* :
> une commande de compétence se rappelle deux fois (`/x Q` gardée par l'onglet, `Q` écrite au fil) ; un tour
> `/concile` tué juste après avoir écrit sa réponse serait dit perdu (la marque garde le message tapé, le fil
> sa forme amorcée).
>
> **Ce qui existe déjà** : le magasin tient plusieurs fils par compte, leur donne un titre (tiré du
> premier message), sait les lister (`conversations_of`, retirée le 2026-12-07 au profit de
> `discussions_of`, R290) et en effacer un (`clear`) ; c'est l'intention
> du premier jour (*« reprendre une conversation ailleurs, en tenir plusieurs de front »*, en-tête de
> `conversation_store.py`). Ce qui manquait : le web écrivait toujours dans le fil à clé VIDE, donc un seul.
> **Mesuré** (04/12, base réelle) : 31 fils (25 web, 5 API, 1 Discord). Un fil web de 452 messages en
> ~28 séances, un fil Discord de 206 messages en 15 : des sujets sans rapport s'y suivent, et le modèle
> n'en relit que les 20 derniers messages — changer de sujet perd l'ancien, y revenir aussi.
>
> **L'obstacle au fil COMMUN web ↔ Discord** : `thread_key` y sert à DEUX choses, l'identité du fil et
> l'ADRESSE où poster (l'id du salon, `gateway/core.py`, `discord_bot.py`). `job_follow_ups` filtre par
> surface, et l'accord en attente est rangé par `surface:clé` (`pending_actions.thread_of`).
> **Forme proposée** : un fil appartient au COMPTE ; chaque lieu (le web, le message privé Discord,
> l'API) retient quel fil y est OUVERT. L'adresse du canal reste au canal.
> - **Marche 1 — plusieurs fils au web ✅ 2026-12-04** : dans la brique de chat commune (accueil et
>   volet, `data-threads-url`), le titre de la discussion affichée ouvre la liste (revenir, renommer,
>   supprimer) et « + » en ouvre une vierge — l'ancienne est gardée, quand « Effacer » supprime celle-ci.
>   - Une seule fonction, `conversation_store.act_on_thread`, pour le menu (`ai_chat_threads`) et pour
>     l'assistant (`list_my_discussions`, `manage_my_discussion` — supprimer attend l'accord).
>   - Le compte retient la discussion OUVERTE (`open_key`, réglage `assistant.open_thread_web`) : la même
>     à l'accueil, au volet, sur un autre appareil. Chaque message dit pourtant la sienne (`thread`) :
>     deux onglets peuvent en montrer deux.
>   - Une discussion neuve n'est qu'une clé tant que rien n'y est dit ; son titre vient de la première
>     QUESTION, posé avant la réponse.
>   - Un tour qui court encore est DIT par le serveur (entrée `running`) : quittée ou rechargée en pleine
>     réponse, la page remontre la question et l'attente. Jusque-là, la question disparaissait jusqu'à
>     la réponse.
>   - Fins de tâche et accord en attente : dans la discussion d'où ils viennent, elle seule.
>   - Vu au navigateur (serveur à part, moteur remplacé) : les gestes à l'accueil et au volet, le menu
>     sur un téléphone.
>   - **Relecture du même jour, corrigé** : au volet, un message envoyé avant que la discussion soit connue
>     partait dans la PREMIÈRE (il attend maintenant la réponse du serveur) ; une session expirée vidait le
>     fil affiché ; une discussion ouverte par l'assistant coupait sa voix (elle attend « écrit et dit », comme
>     une page, et reprendre la parole l'annule) ; « Effacer » pendant une réponse faisait revenir la question ;
>     l'accord pour supprimer se demandait même quand le geste serait refusé ; le menu s'arrêtait à 50
>     discussions sans le dire. La marque du tour en cours vit dans le magasin (`conversation_store.turn_running`).
> - **Marche 2 — le même fil partout ✅ 2026-12-06** : le menu montre aussi les fils nés sur Discord, et le message
>   privé Discord peut reprendre un fil du web, par des commandes déclarées une fois
>   (`assistant_commands.COMMANDS` : lister, nouveau, reprendre). Les fins de tâche et l'accord en
>   attente suivent le FIL, plus la surface.
>   - L'obstacle levé : `thread_key` reste l'identité du fil, l'ADRESSE passe au TOUR —
>     `ConversationTurn.place` (`web`, `api`, `discord:<id du salon>` ; vide pour les tours d'avant,
>     dits là où leur fil est né), migration `common.0061`. Un fil né ailleurs se désigne par son
>     numéro (`#43`, `conversation_store.find` / `key_in`) ; un numéro qui ne désigne plus rien
>     redevient une discussion vierge du lieu, comme une discussion effacée au web.
>   - Le message privé retient son fil ouvert (réglage `assistant.open_thread_discord`, le même que
>     celui du web) ; `/discussions`, `/nouvelle`, `/reprendre <n°>` y jouent `act_on_thread`, et le
>     chat web suit la discussion qu'elles ouvrent. Les outils `list_my_discussions` /
>     `manage_my_discussion` agissent LÀ OÙ L'ON PARLE (`conversation_store.speaking`, posé par
>     `conversation_turn` le temps du tour).
>   - Un salon (`IncomingMessage.private` faux) garde son fil, marqué `Conversation.shared` : il ne
>     se liste ni ne se reprend, et commandes comme outils des discussions y sont refusés (décision b).
>     Mesuré avant (lecture seule) : un seul fil Discord, le n° 43, en message privé (sa clé n'est pas
>     celle du salon dédié, et la passerelle se tait ailleurs) — il entre au menu tel quel (décision d).
>   - Fins de tâche : cherchées dans les tours DITS sur la surface (`said_on`), racontées au lieu du
>     tour qui a lancé la tâche, postées à son adresse (`address_of`, `tell`, `told_since`). L'accord
>     en attente est rangé à l'identité du fil désigné (`conversation_store.identity`).
>   - Gardes : `tests_assistant_surfaces.SameThreadEverywhereTest`,
>     `tests_dev_job_follow_up.ChannelFollowUpOfADevJobTest` (la fin revient au message privé),
>     `gateway.tests.ForgetGestureTests` (le message privé parle dans le fil ouvert). ⏳ Vu dans un vrai
>     message privé Discord et au navigateur.
>   - **Revérification du 2026-12-07 (relecteur neuf), corrigé** : des sous-agents en couloirs
>     parallèles perdaient le lieu qui parle (un fil d'exécution ne reçoit pas les `ContextVar`) — dans
>     un salon, l'outil des discussions se croyait au web et listait les discussions privées ; chaque
>     couloir tourne désormais dans une copie du contexte du tour (`assistant_engine._run_lanes`). Une
>     action accordée par « oui » s'exécute, elle aussi, là où l'on parle. Un numéro (`#43`) ne
>     désigne une discussion que depuis un lieu où l'on converse, et une seule définition la lit
>     (`conversation_store.discussion`, à côté de `discussions_of`) : l'API garde ses clés, un fil de
>     l'API ne s'ouvre pas au web. `/discussions` est refusé dans un salon, comme l'outil.
>     `conversations_of`, sans appelant, est retirée (`REMOVAL_LEDGER R290`). ⚠ Reste connu : un fil de
>     salon d'avant la marque ne la prend qu'à son message suivant — mesuré ici, aucun (le seul fil
>     Discord est un message privé).
> - Dans les deux, l'outil d'assistant qui va avec (`/api-outils`).
> - **Marche 3 — les discussions, famille à auteur ✅ 2026-12-23** (Fabien : *« aligner ce qu'on a
>   fait pour la liste des conversations sur les briques communes »*, puis « Famille + page » et le
>   partage « en lecture ») : le menu du chat était construit à la main, sans recherche, volet ni
>   partage. Les discussions deviennent le registre `discussions` (`registries_builtin`, `OWNED`,
>   gestes `common/services/user_discussions.py`, sur `OwnedGestures` comme les pipelines) :
>   - la page « Mes discussions » (`common:discussions_catalog`, menu Mon espace) en tuiles de la
>     charte commune — barre de filtrage, volet, menu « … » et clic droit montés par
>     `data-wama-inspecte` ; le menu du chat reste le sélecteur rapide et y mène (« Toutes les
>     discussions… », `data-discussions-url`) ;
>   - un seul chemin pour les gestes : renommer (`conversation_store.rename`), reprendre
>     (`act_on_thread('open')`) et supprimer (`clear_thread`, qui passe désormais par le retrait
>     commun `ownership.remove_row` : une discussion partagée clôt ses partages, ses lecteurs
>     prévenus) servent le menu, la page et l'assistant ;
>   - le PARTAGE EN LECTURE : `Conversation` prend la portée commune (`ScopedVisibility`, migration
>     additive `common.0073`, `visibility` avec `db_default`) et la modale « Partager… », personne
>     comprise. Qui la reçoit la voit sur sa page et la LIT (`common:discussion_read`, outil
>     `read_discussion`) ; il ne la renomme, ne la reprend ni ne la supprime, et elle n'entre pas
>     dans SON menu — reprendre, c'est y écrire (`_discussions` reste à l'auteur). L'administrateur
>     n'y voit pas tout (`listable_by`, objet de travail) ;
>   - ce qu'EST une discussion n'a qu'une définition, `conversation_store.discussion_rows` (et
>     `listed` pour écarter les fils vierges) : celles d'un compte, la page et le compte du registre
>     en dérivent. Le retrait, d'où qu'il vienne (page, `manage_registry_entry`, outil), passe par
>     `user_discussions.delete` : jamais pendant que l'assistant y répond
>     (`conversation_store.answering`, 409), et l'accord que l'auteur attendait part avec elle
>     (`forget_side_state`), même quand c'est un administrateur qui la retire — trois écarts du
>     relecteur neuf du 2026-12-23, corrigés le jour même ;
>   - gardes : `tests_assistant_surfaces.DiscussionsTest` (page, gestes, partage en lecture, retrait
>     pendant une réponse, accord de l'auteur) et les gardes génériques des familles à auteur
>     (`tests_registry_provenance` : signature des gestes, retrait commun, partage nommé — leur
>     fixture remplit désormais la clé déclarée `owner_key`, qu'une discussion sans titre n'a pas) ;
>     geste navigateur `common.discussions_page` (`ui_smoke_menus`).
>   - ✅ **EXPORTER une discussion entière (2026-12-25)** — Fabien : *« exporter une discussion
>     complète depuis la page des discussions »* : le bouton ⬇ commun
>     (`wama_actions.download_button`) sur chaque tuile et sur la page de lecture, un lien par
>     format — Markdown, texte, PDF, Word (`common:discussion_export`, `user_discussions.export`).
>     ENTIÈRE (l'en-tête du fichier dit ce que portent les outils : leur nom et leur verdict,
>     les rapports des sous-agents entiers ; une vague se reconnaît à son OUTIL) :
>     tous ses messages depuis le premier (la page de lecture en montre les 200
>     derniers), la ligne des outils de chaque tour, et les rapports des sous-agents EN ENTIER avec
>     la conclusion de l'arbitre — un message et l'historique servi au modèle les coupent. La règle
>     de lecture est celle de la page (`_row` : la sienne ou une partagée ; une discussion qu'on ne
>     voit pas rend 404). Le rendu est celui de tout texte que WAMA assemble
>     (`document_export.render_text_document`), le même que le document de sortie de l'assistant
>     (`make_document`, `WAMA_HARNESS §9` « Relevé du 2026-12-25 »), qui exporte aussi une
>     discussion à la demande (`source='discussion'`). Le gabarit, lu à chaud, n'offre le bouton
>     qu'une fois la route servie (relance du serveur). Gardes : `DiscussionsTest` (export entier,
>     formats, bouton des deux pages, 404 puis partage) et `tests_downloads` (le rendu), chacune
>     avec sa contre-épreuve ; geste navigateur dans `common.discussions_page` — le ⬇ de la tuile
>     rend le fichier —, **joué le 25/12 sur le serveur jetable : 9/9**, contre-épreuve rouge.
>   - **⏳ Les discussions À PLUSIEURS** (Fabien, même jour : *« parfaitement aligné pour permettre
>     plus tard le partage en collaboration pour introduire des discussions à plusieurs »*). Posé
>     pour qu'elles s'ouvrent à UN endroit : QUI ÉCRIT dans une discussion n'a qu'une définition,
>     `conversation_store._discussions`, que la page (boutons, `can_write`), ses gestes et l'outil
>     `read_discussion` lisent (`user_discussions.writable`), sans la redécider ; la clé d'un fil se
>     donne POUR un compte (`key_in(…, user)` : le numéro `#43` dès qu'il est à un autre — sinon il
>     l'ouvrirait vierge). Tenu par `test_who_writes_in_a_discussion_is_decided_once_by_the_store`.
>     Reste, le jour venu : (1) ouvrir `_discussions` par la règle commune d'écriture
>     (`scoping.can_edit` : l'auteur ou un collaborateur accordé, `access_requests.collaboration_grant`)
>     et déclarer `collaborate` aux `share_modes` du registre ; (2) chaque tour dit QUI l'a dit
>     (`ConversationTurn`, migration additive ; `record_exchange` le reçoit ; l'historique servi au
>     modèle nomme les voix) ; (3) un seul tour à la fois PAR DISCUSSION (`turn_running` est rangé
>     par compte, comme `answering` — *depuis le 2026-12-25 les tours d'une discussion s'y rangent
>     un par marque, et le second SAIT que le premier court (`WAMA_HARNESS §9`, « Relevé du
>     2026-12-25 ») ; « un seul à la fois » reste à décider*) ; (4) le retrait reste à l'auteur (`ownership.remove_row`, E2) —
>     le menu d'un collaborateur propose « quitter », pas « supprimer ».
>
> ✅ **Tranché par Fabien le 2026-12-04** (« Ok pour 1 à 4. Au web uniquement ») — chaque recommandation
> est retenue : (a) par défaut, web et message privé Discord ouvrent-ils le MÊME fil, ou
> chacun le sien avec reprise à la demande (recommandé : chacun le sien — deux sujets en cours ne se
> mélangent pas) ? (b) un SALON Discord partagé ne reprend jamais un fil privé (recommandé : ses autres
> membres le liraient) ; (c) la durée de garde des vieux fils (recommandé : aucune limite d'abord, puis
> une limite au registre des limites, `accounts/limits.py`) ; (d) les fils actuels restent tels quels
> (recommandé : les découper inventerait des frontières).

<details><summary>Contexte d'origine (question de Fabien du 21/08) — conservé</summary>

> ⚠ **VÉRIFIÉ le 2026-08-21, à rebours d'une impression répandue : il n'existe RIEN.** Ni
> modèle, ni table, ni migration — grep exhaustif sur `Conversation|ChatMessage|Thread|
> Dialogue|Turn|Session` et sur toutes les migrations. `wama/common/migrations/` s'arrête à
> `0007_memoryitem_ragchunk`. Le chantier mémoire a livré `MemoryItem`/`RagChunk`, qui sont
> **autre chose** : des souvenirs et des fragments RAG, écrits par `sync_memory` — et
> `PROV_ASSISTANT` (`common/models.py:629`) n'a **aucun producteur**, donc aucun tour de chat
> n'y entre. Il ne faut pas compter sur un store déjà prêt : il est **entièrement à écrire**.
> *Relevé du 2026-11-10* : producteur `remember_fact` ; la projection d'un fil clos reste à faire.
>
> Ce que le chantier mémoire apporte quand même, et qu'il faut réutiliser : `ScopedVisibility`
> (gouvernance multi-utilisateur héritée), `Embedded`, `content_hash`, et le `recall()`
> hybride. ⚠ Et sa **leçon à respecter** (`WAMA_MEMORY.md:44-58`) : deux natures de données
> ⇒ deux tables. Un tour de conversation (re-jouable, purgeable, volumineux) n'a rien à faire
> dans `MemoryItem` (non re-dérivable, jamais purgé) — c'est un **3ᵉ modèle**.
>
> **La jonction utile n'est donc pas le stockage, c'est la PROJECTION** : un fil clos peut
> produire un `MemoryItem` de provenance `assistant`, **non approuvé par défaut**
> (`WAMA_MEMORY.md §6`). C'est là que les deux chantiers se rejoignent, nulle part ailleurs.

Question de Fabien (21/08) : « plusieurs conversations en parallèle, et le multi-utilisateur ? »

- **Multi-utilisateur : déjà acquis.** Chaque appel porte son `user`, les outils filtrent
  tous sur `user=`, le gating F7 s'applique. Le seul point de contention est le **GPU**
  (Ollama sérialise) → de la latence arbitrée par le gouverneur, pas un défaut.
- **Multi-conversation : inexistant.** L'historique vit en `localStorage` côté web et **en
  mémoire du process** côté passerelle. ⚠ Et la brique mémoire livrée (`common/memory/`)
  **ne le couvre pas** : c'est `remember/recall/forget` sur des souvenirs et des fragments
  RAG — deux natures de données, deux tables (la leçon du 19/08 : une purge ciblée avait
  détruit 13 évaluations parce que deux natures cohabitaient).
- **Ampleur : modérée**, précisément parce que l'extraction du §19.0 a mis le moteur au bon
  endroit — `run_assistant_turn(user, message, history=…)` prend **déjà** l'historique en
  paramètre. On ajoute `conversation_id`, on résout l'historique en base au lieu de le
  recevoir du client, et **le moteur ne change pas d'une ligne**. Le travail est dans les
  modèles + l'UI (liste de conversations).
- **La passerelle le rend nécessaire, pas seulement souhaitable** : un DM Discord et un
  salon Matrix **sont** des conversations distinctes — `core.py` a déjà la notion de `fil`.
  `_thread_key()` donne la clé naturelle, et `_HISTORIQUES` était le seul appelant à remplacer.

</details>

### 19.7 Skills de RÔLE de l'assistant + contexte du laboratoire — ✅ LIVRÉ 2026-08-21

> **Recadrage de Fabien, justifié.** J'avais conclu « rien à câbler » après avoir vérifié que
> l'enrichissement des prompts de génération se faisait déjà dans les apps
> (`process_prompt_for`). C'était répondre à côté : il ne parlait pas d'enrichir des prompts,
> mais de donner à **l'assistant** un rôle, un domaine et la connaissance du laboratoire.

⚠ **Deux natures de skills, aux contrats opposés** — les confondre coûte une passe LLM
inutile (enrichir un prompt déjà enrichi) ou un assistant sans posture :

| Famille | Destinataire | Contrat | Où |
|---|---|---|---|
| **Enrichissement** (`imager-image`…) | LLM d'enrichissement, au lancement d'une tâche | transforme un prompt, rend le prompt seul | dans l'app (`process_prompt_for`) |
| **Rôle** (`assistant-*`) | l'assistant lui-même | ne transforme rien : posture, domaine, interdits | prompt système (`assistant_engine`) |

**4 domaines déclarés** (`common/utils/assistant_skills.py::DOMAINES`) : `general`,
`science` (RAG), `design` (RAG), `dev` — **5** depuis le 2026-08-29 : + `investigation` (web, sans
RAG, `e23ef2d4`) — **7** depuis le 2026-10-29 : + `critique` et `methodology` (postures de
réflexion non annoncées, `announced=False`, `WAMA_HARNESS §7.4`, `347bf7e6`) ; un 8ᵉ, `models`
(2026-10-30), est dans l'arbre de travail, non commité au 2026-10-31, commité depuis (`1f812587b`, relevé du 2026-11-10) (`assistant_skills.py:65-92`) — **12** depuis le 2026-11-16 : + `facts`, `intuition`, `benefits`, `ideas` (chapeaux de De Bono, postures non annoncées) — **13** depuis le 2026-11-26 : + `bibliography` (le bibliographe du concile, `WAMA_HARNESS §7.4`). Ajouter un domaine = une entrée au registre + un
fichier `assistant-<clé>.md`, **aucune vue à modifier**.

**Le contexte du laboratoire** est ce qui rend l'assistant « du labo » plutôt que générique —
sans lui, « propose-moi un logo pour le Lescot » oblige à redécrire le laboratoire à chaque
demande, ce qui vide le RAG de sa raison d'être. Trois gardes : **déclaré** (seuls les
domaines `rag=True` paient la recherche — pas de vectoriel sur « où en est ma
transcription ? ») ; **data-gated** (aucun extrait pertinent → prompt **inchangé**, jamais de
bruit injecté) ; **fail-safe** (toute panne rend `''` — le RAG est un bonus de contexte, pas
une dépendance de la conversation). Chaque extrait porte sa **référence** : un contexte sans
provenance n'est pas vérifiable.

`domain` est propagé sur `run_assistant_turn`, `conversation_turn` et
`/api/v1/assistant/chat/`. Rétro-compatible : sans domaine, rôle `general`, aucun rappel.

**✅ *(relevé du 2026-12-26 : clos le 10/11 par décision de Fabien, pas de sélecteur, la commande
`/competence` suffit ; rien ne reste.)* Reste** : le sélecteur de domaine dans l'UI web
(`domains_for_ui()` est prêt et dérivé
du registre) et, côté passerelle, la déduction du domaine depuis le canal (un salon `#dev`
→ domaine `dev`). ⚠ L'UI touche `home.html`, fichier disputé — cf. §19.6 ②.
↳ *Relevé du 2026-10-31* : le code a pris l'autre voie pour la passerelle — l'assistant charge
lui-même sa compétence par l'outil `charger_competence` (`tool_api.py:2838`), et le commentaire
`tool_api.py:2859-2862` écarte explicitement la déduction par le nom d'un salon. `domains_for_ui`
(`assistant_skills.py:108`) n'a toujours aucun appelant hors test. Retirer ces deux ⏳ (ou garder
le sélecteur UI comme doublure de l'outil) est une décision de Fabien.
↳ *2026-11-10* : le choix manuel existe aussi par `/competence` (`f5400183c`) ; la décision du sélecteur UI reste à Fabien.
↳ *Décision de Fabien, 2026-11-10* : pas de sélecteur dans l'interface pour le moment, on s'en tient aux commandes. `/competence` seule (ou `/competences`, `/skills`) liste les compétences qu'on peut imposer ; l'annonce au modèle le dit, pour une demande en clair, en nommant aussi les postures d'agent qu'elle n'annonce pas (un vrai modèle en citait 6 sur 8, mesuré en service) ; la page des skills affiche la frappe de chacune. `domains_for_ui` est retirée (`REMOVAL_LEDGER R235`), la déduction du domaine depuis le canal reste écartée (arbitrage du 21/08).

### 19.6 ⚠ CONTRAT À DÉFENDRE entre les 3 chantiers de l'assistant (posé le 2026-08-21)

Trois instances travaillent en parallèle sur l'assistant : **mémoire & RAG**, **avatar
parlant**, **passerelle de canaux**. Cartographie croisée faite ce jour — voici ce qui doit
être tenu, avant que quiconque code la suite.

**① Le moteur reste TEXTE.** `run_assistant_turn` rend du texte et des étapes d'outil ; il ne
doit jamais porter d'audio. Le risque est concret : pour synchroniser ses visèmes, l'avatar
pourrait être tenté de faire remonter le WAV dans le tour d'assistant — et un bot Discord se
retrouverait à recevoir du base64 dont il n'a rien à faire. **La TTS reste une étape CLIENTE
post-réponse** (ce que fait déjà `home.html` : il appelle `/api/tts-kokoro/` après coup). Si
l'avatar a besoin de timings de visèmes, ils viennent d'un **endpoint TTS distinct**, jamais
du tour d'assistant. C'est la contrepartie de « UN cerveau, N surfaces » : le contrat commun
ne porte que ce qui vaut pour toutes les surfaces.

**② `home.html` va devenir disputé.** Trois chantiers veulent y écrire la même semaine :
langues (fait), toggle avatar (annoncé §17ter), liste de conversations (§19.5). **Sortir le
JS du chat vers `common/static/` avant** d'y toucher à trois, sinon les conflits seront
mécaniques et répétés. ✅ *Fait le 2026-09-26* : brique commune `WamaAssistantChat`
(`common/js/wama-assistant-chat.js`), deux densités accueil / volet *(marqué le 2026-10-31)*.

**③ Collisions — ⚠ ce ne sont PAS que des conflits git, c'est de la PERTE DE TRAVAIL.**
`wama/common/mecanismes.py` et `wama/tool_api.py` reçoivent des *append* des trois
chantiers : conflits mécaniques, à absorber. **Mais le 2026-08-21, deux éditions ont été
purement et simplement ÉCRASÉES** — `common/models.py` (les modèles `Conversation`
disparus, fichier revenu à sa taille d'avant) puis `assistant_engine.py`
(`conversation_turn` disparue). Cause : les instances partagent **le même arbre de
travail**, donc il n'y a ni merge ni conflit — la dernière écriture gagne, en silence.

> **Protocole à tenir tant que plusieurs instances travaillent sur l'assistant :**
> 1. **Commiter immédiatement** après chaque édition d'un fichier partagé — un fichier
>    commité se récupère, un fichier écrasé non commité est perdu.
> 2. **Relire juste avant d'écrire** (l'outil d'édition le signale, mais une réécriture
>    complète du fichier, elle, ne le signale pas).
> 3. **Vérifier après coup** que l'ajout est toujours là (`grep` du symbole), surtout avant
>    de bâtir dessus : les deux pertes ci-dessus ont été détectées par l'échec du test
>    suivant, pas par l'édition elle-même.
> 4. Fichiers actuellement disputés sur ce chantier : `common/models.py`,
>    `common/services/assistant_engine.py`, `common/mecanismes.py`, `tool_api.py`.

**④ État réel au 21/08** : l'avatar n'a livré que des **vendors** (three.js, TalkingHead) et
un partial d'importmap — **aucun template ne l'inclut encore**, donc zéro collision à ce jour
(et rien dans les docs de statut : invisible pour qui les lit). La mémoire **n'a pas touché**
`assistant_engine.py` ; son seul chemin vers l'assistant est l'outil `memory_recall`, déjà
scopé — donc rien à re-garder côté canal, il fonctionne dans le bot comme sur le web.
↳ *Plus vrai depuis le 2026-09-22* : l'avatar est inclus dans tout volet (`base.html`,
`common/_assistant_avatar.html`, `8e7beb00`) ; la mémoire a aussi `remember_fact` (écriture, 11/10).

> ⚠ **CECI N'EST PLUS VRAI depuis le 2026-08-21 (instance mémoire).** J'ai touché
> `assistant_engine.py` — une seule fonction, `_ollama_call` : elle résolvait Ollama par un repli
> **codé en dur sur `127.0.0.1`**, qui sous WSL2 désigne la VM et non l'hôte. L'assistant ne
> marchait donc que parce que `start_wama_prod.sh:44` exporte `OLLAMA_HOST` *(export déplacé depuis dans `scripts/wama_services.sh:23`, renvoi `start_wama_prod.sh:71`)* — hors du script
> (commande de gestion, cron, test, shell) c'était un 503 systématique, alors que les 8 autres
> consommateurs d'Ollama passent par la brique `common/utils/ollama_host` et marchent partout.
> Trouvé en testant l'assistant de bout en bout. **Commité immédiatement** (protocole ③) ; diff
> vérifié comme exclusivement mien avant commit, aucune édition de l'autre chantier écrasée.

### 19.2 Notifications proactives — gain rapide, indépendant du bot ✅ (2026-10-06)

`notify_job()` (`common/utils/notifications.py`) est déjà LE point unique appelé par toutes
les apps en fin de tâche. Y brancher un fan-out vers les canaux (en plus de l'email) donne
« ✅ transcription terminée + fichier » en DM — **sans toucher une seule app**, et sans
polling. À faire dès que l'appariement d'identité existe.

✅ **LIVRÉ le 2026-10-06**, sous une forme qui suit l'intention mais pas la lettre — et la
différence est mesurée (Discord, card #1047 : « vous serez notifié dès la fin », rien n'est venu) :
- **Le point unique est `notify_job_end(item, app_id, …)`**, appelé par le squelette commun :
  `notify_job` n'avait ni l'élément ni l'app, donc rien pour retrouver une conversation. Le
  propriétaire reçoit désormais AUSSI la notification dans WAMA (`notify_on` seul) — seuls les
  collaborateurs l'avaient —, et elle DÉSIGNE l'élément (`app` + `object_type` + `object_id`,
  convention `RunOutcome`).
- **Pas un fan-out en DM, le FIL D'ORIGINE** (décision de Fabien) : la passerelle poste dans la
  conversation d'où la tâche a été créée ou lancée ; une tâche lancée du web n'y poste rien.
- **Pas « sans polling »** : le worker Celery ne parle pas à Discord, seul le process de la
  passerelle le fait. Elle RELÈVE donc `common.Notification` toutes les 15 s avec un curseur
  par canal (`ChannelCursor`) — le geste même de la cloche du web, qui relève toutes les 60 s.
- **L'origine est LUE, pas déclarée** : les étapes d'outils du store de conversation
  (`tool_api.items_of_step` — création = clé uniforme `item_id`, lancement = argument principal),
  la FAMILLE (clé du `DetailRegistry`) départageant les deux modèles de l'enhancer.
- **Le résultat rejoue le geste « statut »** (`get_<famille>_status` → `_produced_files` →
  légende de l'original), et l'échange s'enregistre au fil avec cette étape RÉELLE.
Détail, contrôles et contre-épreuves : `WAMA_LLM.md §2026-10-06`.

✅ **Le FIL WEB aussi, le 2026-10-18** — Fabien : *« l'assistant ne semble pas recevoir de trigger
quand un travail est terminé, alors qu'une notification arrive. Il doit manquer un câblage
ici »*. La ligne « une tâche lancée du web n'y poste rien » parlait des CANAUX ; le fil web n'avait
lui-même aucun récit de fin. Ce qui ne dépend pas de la surface (origine, geste « statut », sorties,
enregistrement au fil) est SORTI de `gateway/core.py` dans la brique commune
`common/services/job_follow_ups.py` (mécanisme `job_follow_ups`) ; la passerelle la lit, le web
aussi. Côté web, pas de relève de plus : la cloche annonce déjà chaque relève
(`wama:notifications`) ; le chat y poste les ids des fins de tâche (`api/ai-chat/follow-ups/`), le
serveur raconte au fil celles d'une tâche lancée DEPUIS ce fil — une fois, quel que soit le nombre
d'onglets —, et le chat les affiche et les DIT (sauf pendant une réponse ou une lecture en cours).
La sortie part en lien absolu (le chat ne fait des liens que des adresses http(s)).
⚠ Délai : celui de la cloche (60 s au plus). Gardes : `tests_job_follow_ups_web` (chaîne réelle,
une fois, contre-épreuves : tâche lancée depuis sa page, depuis un canal, notification d'un autre ;
V8 : une demande par relève, un seul chat parle) — cinq contre-épreuves par mutation, rouges.

✅ **Le même jour, le récit manquait encore** — Fabien : *« j'ai eu une notification de fin de
tâche, mais l'assistant n'a pas réagi »*. Mesuré en base (flou de l'élément anonymizer 1436, lancé
du fil web) : fin à **10:49:18**, tour enregistré à **10:49:19** — un tour s'enregistre à la FIN de
sa réponse, et la recherche d'origine, héritée de la passerelle (06/10), ne lisait que les tours
ANTÉRIEURS à la notification. Une tâche plus rapide que la réponse qui la lance n'était jamais
racontée, sur aucune surface. Deux défauts, deux gestes :
1. la borne est retirée (`_assistant_turns`) ;
2. la fenêtre qui restait — une relève passée PENDANT le tour ne trouve aucun fil et ne revoit plus
   la notification — se ferme au moment déterministe : `conversation_turn`, point commun des
   surfaces, joint au tour enregistré les fins arrivées pendant lui pour ce qu'il a désigné
   (`job_follow_ups.notices_of_turn`) ; le web les raconte par `web_follow_ups` et les rend avec la
   réponse (le chat les écrit à sa suite et les dit après elle), la passerelle les ajoute à sa
   réponse avec leurs fichiers. Le geste « trouver le fil, verrouiller, une seule fois, enregistrer »
   est sorti en `job_follow_ups.tell`, lu par les deux ; la relève d'un canal ne reposte pas une fin
   déjà racontée. Gardes : `tests_job_follow_ups_web` (+4), `gateway.tests.JobFollowUpTests` (+1) —
   sept contre-épreuves par mutation, rouges.

✅ **Le cas Discord MESURÉ le même jour** (demande de Fabien). Il restait une fenêtre de double récit
sur un CANAL : la fin du tour raconte par `tell` (verrou, « déjà racontée ? », enregistrement,
puis publication), mais la relève du canal (`gateway.core._follow_up`) vérifie « déjà racontée ? »
SANS verrou, publie, et n'enregistre qu'APRÈS (`record_follow_up`). Une relève qui tombe entre
l'enregistrement du tour et celui de son récit raconte donc la fin une seconde fois.
- **Reproduit** de façon déterministe (sonde jetable, relève forcée au milieu de `tell`) : 1 récit
  par la réponse du tour + 1 par la relève.
- **Chiffré** sur la base vivante, en lecture seule : les étapes de la fenêtre durent ~20 ms en
  médiane (sonde 1 ms, fil d'origine 5 à 9 ms, statut 6 ms) ; le seul récit de fin de tour réel
  mesuré est arrivé **60 ms** après son tour. La relève passe toutes les 15 s, et il faut en plus
  que la tâche ait fini moins de 15 s avant la fin du tour (sinon une relève l'a déjà consommée
  sans fil) : **≈ 0,4 %** de ces tâches rapides. Le web n'est pas concerné (sa cloche passe par
  `web_follow_ups` → `tell`, sous verrou).
- ✅ **Corrigé, décision de Fabien** : *« on aligne la relève sur tell, mais trouve une solution
  pour détecter une panne de Discord et renvoyer le message au retour »* — et *« on réutilise, on
  ne réinvente rien »*. La relève raconte par `tell` (verrou, « déjà racontée ? », enregistrement,
  PUIS publication) ; `record_follow_up` est retiré (`REMOVAL_LEDGER` R150). Le renvoi n'ajoute
  ni table ni file d'envoi : le FIL sait ce qui a été raconté (`job_follow_ups.told_since`, la
  lecture du fil posée à côté de son écriture `record` — revérification du 18/10 : elle vivait
  d'abord dans la passerelle, qui n'y ajoute que la forme du canal, `core.told_follow_ups`),
  l'HISTORIQUE du salon ce qui a été montré — lu comme le rattrapage des messages manqués lit le
  sien (`channel.history`, `_catch_up`). Un envoi qui échoue (5xx, coupure, client non
  prêt) se DIT (`_deliver_follow_up` rend False ; un fil supprimé n'est pas « à reprendre ») et
  marque l'état de santé de la passerelle (`health['undelivered_since']`, à côté de
  `disconnected_since`) ; une réponse de tour non publiée aussi (elle portait peut-être des fins
  racontées) ; le démarrage marque sa fenêtre (un arrêt a pu tomber entre l'enregistrement et la
  publication). Dès que le client est prêt, la relève publie ce que le fil a raconté et que le
  salon ne montre pas (`_redeliver_follow_ups`), jamais ce qu'il montre, dans la borne du
  rattrapage (`CATCH_UP_MAX_AGE_S`, 1 h), puis efface la marque. Gardes : `gateway.tests` (+7 :
  relève par `tell`, ordre inverse, reconstruction du fil, envoi refusé dit, écart seul publié,
  borne, reprise au tour suivant) — sept mutations rouges. ⚠ La course elle-même (deux connexions)
  n'est pas rejouée en test : un `TransactionTestCase` viderait la base de test PARTAGÉE en
  cascade ; elle est tenue par le verrou de ligne de Postgres, pris des deux côtés par `tell`.

✅ **L'ENTRE-DEUX : la progression du job DANS l'échange, le 2026-10-20** — Fabien : *« ajouter la
barre de progression globale à l'assistant, mais directement dans l'échange : l'utilisateur sait
où en est le statut du job sans avoir à redemander systématiquement pour un traitement long »*. La
relève racontait la FIN ; rien ne montrait le chemin. Rien de neuf n'est lu :
- **le serveur** joint à la réponse d'un tour ses éléments encore en cours
  (`job_follow_ups.turn_jobs`, lus par `turn_designations`), chacun dans l'état de SA CARD :
  `tool_api.job_progress`, la ligne du geste « statut » (`_status_row`, sortie de `_status` pour
  être partagée : progression vivante au cache, place dans la file GPU) plus le statut normalisé et
  l'ETA a priori de ses process (`process_runs.launch_eta`) ; `GET api/ai-chat/jobs/?items=` les
  relit (bornés aux éléments de l'utilisateur) ; le fil rechargé rend sa barre à la réponse qui a
  lancé un traitement encore en cours (`views._chat_thread`, dix derniers tours) ;
- **le chat** rend le bloc commun des cards (`common/_card_progress.html` : badge, barre
  `.wama-progress-*`, %, ETA par `WamaEta` — chargé désormais par `base.html`, protégé contre une
  seconde définition) et le suit par `WamaApp.Poller` (3 s, pause en onglet caché, arrêt quand tout
  est fini) ; le libellé et la couleur d'un état sont ceux de `WamaApp.statusLabel` /
  `statusBadge` (`state_presentation`), et un élément qui attend porte la pastille « En file » de
  SA card (`WamaSchedule.queueChip`, exportée pour cela ; entrée `queued` seulement, comme
  `decorate`) ; le libellé de l'élément est le nom déclaré par la ligne, sinon la règle commune
  `batch_views.element_label` ;
- **la fin** demande la relève de la cloche tout de suite (`WamaApp.checkNotifications`) : elle est
  racontée par le chemin de la relève, une fois, au lieu d'attendre jusqu'à 60 s.
Gardes : `tests_assistant_job_progress` (chaîne réelle : card, fil, vues ; V8 sur le chat ET la
pastille servis) — douze contre-épreuves rouges. ⏳ Les tâches de DÉVELOPPEMENT (`dev_*`) n'ont pas
de progression déclarée : pas de barre ; les canaux (Discord) n'en ont pas non plus — un message ne
se met pas à jour comme une bulle.
*Revérification du même jour* : trois RECOPIES de ma main ramenées — une table état → libellé/couleur
écrite dans le chat (`JOB_BADGES`) à côté de `WamaApp.statusLabel`, le texte « En file · N tâches
avant » à côté de `wama-schedule.js::queueChip`, un libellé `name or famille #id` à côté
d'`element_label`. 🔚 **Écart CONSIGNÉ, non ramené** : la progression VIVANTE a DEUX lecteurs —
`tool_api._status_row` (`progress_key` de la triade, valeur ou dict `pct`) et
`progress_views.make_progress_views._live` (crochet `progress_of`, sinon `<app>_progress_<pk>`) ;
et l'ETA a priori de `job_progress` ne lit que `launch_eta`, quand celle de la card
(`progress_views._estimate`) retombe sur le triplet `eta_for` de l'app — une app sans process
déclarant leur ETA a une barre sans ETA d'amorce dans l'échange. Le remède est UNE lecture
« progression + ETA d'un élément » que les deux appellent ; elle touche les dix apps (`progress_of`,
`eta_for` sont déclarés à leur `make_progress_views`) : un chantier, pas un correctif.
*(Un visiteur sans compte reçoit 200 et une liste vide : l'assistant est une app PUBLIQUE, le
middleware lui donne une identité éphémère — la règle d'`ai_chat`, pas une fuite.)*
↳ *Relevé du 2026-11-10* : aucune app ne déclare plus `eta_for` ; l'écart d'ETA est sans objet, reste la double lecture de la progression.
✅ **Et les FACES de l'élément sous sa barre, le 2026-10-28** (Fabien : *« intégrer la preview dans
l'échange avec l'assistant pour avoir le rendu preview — entrée/during/comparaison/sortie »*) : la
ligne porte l'adresse d'aperçu commune (`job_progress.preview_url`) et monte l'afficheur de faces
du volet, devenu commun (`WamaMediaPreview.faceViewer`) — Pendant pendant le calcul, la Sortie à la
fin, les onglets et Comparer, le double-clic vers la visionneuse. Détail et preuves :
`WAMA_APP_GENERATION_ROUTE.md §F3b` (« ② SOLDÉ »). ⏳ Les canaux (Discord) ne montrent pas de face
non plus.
✅ **Trois trous de l'aperçu dans l'échange, le 2026-11-04** (relevés à la question de Fabien :
*« la preview complète est-elle bien fonctionnelle depuis l'assistant ? […] Est-ce bien tout
automatisé ? »*, corrigés à sa demande) :
- **une tâche plus rapide que la réponse n'avait AUCUN aperçu**, et **le fil rechargé perdait celui
  de chaque résultat** : `turn_jobs` ne rendait que les éléments en cours (filtre `in_flight_only`,
  retiré). La ligne d'un élément fini s'ouvre sur la Sortie (face par défaut de `faceViewer`) ; un
  bloc déjà tout fini n'est pas suivi par le Poller (`jobsBlock`). Plus la tâche était rapide, moins
  on en voyait ;
- **les liens « 📥 Télécharger » écrits par l'assistant restaient en Markdown brut** : le statut
  rend des adresses `/media/…` RELATIVES, le chat ne liait que `http(s)`. Il lie désormais ce que
  vérifie le contrôle des liens de la réponse, au même motif (`assistant_engine._URL_IN_TEXT`) — et
  ni espace ni guillemet dans l'adresse : un `"` y sortait jusque-là de l'attribut `href` ;
- **un LOT lancé par l'assistant n'était suivi nulle part** (ni ligne, ni fin racontée au fil) :
  `launch_batch` est générique, sa famille ne se lisait pas à son nom. `items_of_step` lit son
  résultat (`started`, `app`, `ids`) : les cards filles lancées sont désignées dans la SURFACE que
  le domaine déclare (`app_modes.domain_surface` — `audio_enhancer` pour un lot audio de
  l'enhancer), validée par la vue du lot avant le lancement. Au plus `TURN_JOBS_MAX` (20) lignes.
Gardes : `tests_assistant_job_progress` (tour, fil rechargé, lot réel de deux domaines et fil
d'origine retrouvé ; V8 sur les liens et le bloc fini) et `tests_tool_item_contract`.
~~⏳ Restent : le Studio (`run_studio_pipeline`) et l'installation de modèle (`install_model`) n'ont
pas de famille suivie (hors `TRIAD_SPECS`) — ni ligne, ni fin racontée au fil.~~ → soldé le
2026-11-06 (« L'installation d'un modèle et le Studio suivis comme une card », ci-dessous). ~~un lot de plus de
20 éléments n'en montre que 20, chacun raconté à sa fin~~ → soldé le 2026-11-05 (ci-dessous).

✅ **Un LOT lancé est UNE ligne et UNE fin, le 2026-11-05** (Fabien : *« mettre à jour la barre de
progression de lot et à la fin de chaque card fille remplacer la preview par la suivante, en
laissant un lien de téléchargement et d'accès aux cards […] aller jusqu'au bout d'un lot sans
surcharger le fil de discussion »*, et *« un menu déroulant permettant de switcher d'une preview à
une autre […] avec un seul champ preview »*). Rien n'est recalculé :
- **la ligne** (`tool_api.batch_progress`, lu par `turn_jobs` et `ai_chat_jobs` — clé
  `batch:famille:id`) : l'état est celui du BOUTON, la vue `batch_status` de la card mère
  (`_batch_view`, sa garde comprise) ; la barre et les compteurs sont ceux de sa card
  (`_batch_card.html` : terminées / total, ✓ ⟳ ✗, mêmes repères `data-batch-field`) ; le titre est
  son identité (`batch_identity`) ; l'ETA agrégée par le ticker de lot de `WamaEta`
  (`data-eta-ids`) ; le ZIP est le bouton ⬇ (`_batch_zip_url`, extrait de `get_batch_result`) ; le
  lot dans l'app, sa page de file (`journal.family_queue_url`). Le lot est fini quand plus aucune
  fille n'est dans un état OUVERT (`process_runs.OPEN_STATES`) ;
- **un seul aperçu**, l'afficheur de faces commun avec TOUS ses onglets : il suit la dernière fille
  FINIE (celle qui a fini en dernier, pas la dernière de la liste), ◀ ▶ et la liste choisissent une
  fille (le suivi s'arrête, « Suivre » le reprend), un clic sur « ✗ n » montre le premier échec ; la
  visionneuse (double-clic) passe d'une fille à l'autre comme entre les cards d'une file —
  `faceViewer(…, {sequence})` → `openSequence` par `addressSequence`, le voisin chargé par son
  ADRESSE (`_loadAddress`, la règle de `_loadCard`) ;
- **une seule fin** (`job_follow_ups.tell` → `_tell_batch`) : la fin d'une fille d'un lot que le
  tour a LANCÉ n'est pas racontée seule ; le lot l'est, une fois par lancement, quand plus rien n'y
  bouge — titre, comptes, échecs NOMMÉS (cinq au plus), ZIP et lot dans l'app, sur l'outil
  réellement joué (`get_batch_result`). Un canal n'y joint aucun fichier (`outputs_to_join`). Une
  fille relancée SEULE garde sa propre fin ;
- **au-delà de 20 éléments seuls** (« tout lancer » d'une file) : une ligne « + N autres — ouvrir
  la file » par famille (`kind: 'more'`).
Au passage, `notifications._job_url` lit la même règle de page (`family_queue_url`) : son repli
`/<paquet>/` donnait des liens morts (`/media_library/`, `/cam_analyzer/`) aux notifications de
partage. Gardes : `tests_assistant_job_progress` (`LaunchedBatchTest` sur un vrai lot du
describer : une ligne, la fille jamais lancée, la route, « + N autres », la fin racontée une fois
et pas de pièce jointe, la fille relancée seule, la page d'une surface et du Lab ;
`ChatShowsALaunchedBatchTest` en V8 : suivi, choix, dernière fille finie, routage, visionneuse),
`tests_tool_item_contract` (`batch_of_step`) — dix mutations, toutes rouges ; geste
`common.preview_chat_batch` (`ui_smoke_preview`) joué sur la page servie, rouge à sa
contre-épreuve. ⚠ Une fin n'est racontée que si l'utilisateur reçoit ses notifications dans WAMA
(`wants_in_app_notification`) — comme pour un élément seul.

✅ **L'installation d'un modèle et le Studio suivis comme une card, le 2026-11-06** (Fabien : *« vérifie
qu'on a une barre de progression à l'installation d'un modèle depuis le model manager, puis on
l'étend à l'assistant avec message. Ensuite, on s'occupe du studio […] À voir si on peut faire
quelque chose d'universel et pérenne »*). Constat d'abord : le model manager n'avait PAS de barre —
un voile modal et une phrase, une installation à la fois, perdue au F5 ; seul Ollama portait un
pourcentage ; une installation lancée par l'assistant n'y apparaissait pas, et aucune fin
d'installation n'était notifiée. Rien n'a été inventé à côté :
- **la mesure** (`model_installer.InstallMeter`) : une pour tous les pilotes — octets comptés par
  `download_asset` (yolo, github, files et leurs membres d'archive), dossier `blobs/` du dépôt
  mesuré pendant `snapshot_download` (ses barres par fichier ne se branchent pas), `completed/total`
  d'Ollama — rapportée au poids de la garde d'espace (`install_weight_gb`, un seul calcul pour les
  deux), plafonnée à 99 % jusqu'à la fin, publiée au cache de la clé avec l'ÉVÉNEMENT de
  l'installation (`install_id`) ;
- **l'élément** d'une installation est son événement daté (`InstallEvent`, qui existait) : sa ligne
  (`install_history.progress_row`, au contrat de `job_progress`) attend tant que la tâche n'a rien
  publié et ne lit que l'avancement de CET événement ; la card du modèle porte le bloc commun
  (`WamaApp.progressBlockHtml` / `paintProgress`, extraits du chat au 2ᵉ lecteur), plusieurs
  installations à la fois, reprises à l'ouverture de la page avec leur issue (`?since=`) ;
- **la fin** est notifiée à qui l'a demandée par LA fin commune (`notify_job_end`, qui reçoit un
  destinataire explicite pour un élément qui ne nomme personne) ; sans demandeur (ligne de
  commande), personne ;
- **les familles suivies hors des files** (`common/services/job_families.py`) : l'app qui possède le
  modèle de l'élément l'inscrit dans son `ready()` — le model manager ses installations (outil
  `install_model`, statut `list_installations(install_id)`), le Studio ses exécutions (outil
  `run_studio_pipeline`, statut `get_studio_run_status`). `job_progress`, `items_of_step`,
  `job_follow_ups` (origine, statut rejoué) et le calendrier les lisent sans les connaître ;
  `install_model` rend son élément par la clé uniforme `item_id`. La famille est l'app qui POSSÈDE
  l'élément, pas celle qui garde l'outil (`install_model` est gardé par `registries`) ;
- **le Studio** : sa ligne se lit sur ce que l'exécuteur publie (`node_states`, `lot_progress`, lignes
  `ProcessRun`), sa fin passe par `RunOutcome` et `notify_job_end` (il n'envoyait que l'e-mail),
  le calendrier date un run fini et prévoit la fin d'un run en cours (`STUDIO_VISION` marche 5).
Gardes : `model_manager/tests/tests_install_progress.py`, `studio/tests/tests_run_follow_up.py`,
`model_manager/tests/tests_install_page.py`, `common/tests/tests_progress_paint_js.py` (V8), et
`tests_model_layout` lue désormais sur le comportement de `tree_bytes` — 24 contre-épreuves, toutes rouges, jouées DANS le processus de test (`/contre-epreuve`,
`mutate_in_process.py` : rien n'est écrit dans l'arbre partagé). La somme des tailles sous un
dossier a un domicile (`common/utils/disk_utils.tree_bytes`) : la mesure, la désinstallation, la
découverte d'un snapshot et la purge d'un dossier de travail la recalculaient. Au passage, une
garde de ma main du 2026-11-05 comparait la ligne d'un LOT au numéro de sa card fille et ne passait
que quand les deux coïncidaient (`tests_assistant_job_progress`, corrigée). ⏳ L'aperçu des sorties
d'un run du Studio dans l'échange (le Studio n'a pas d'adapter d'aperçu) ; une installation n'a pas
d'aperçu non plus — sa fin dit l'issue et la vérification d'empreinte. ⏳ Écart d'alignement
CONSIGNÉ, non ramené : les tâches de DÉVELOPPEMENT (`dev_*`) gardent leur chemin propre
(`notifications.DEV_JOB_APP`, `job_follow_ups.dev_origin_conversation`, statut par le relais MCP) au
lieu d'être une famille de `job_families` — leur désignation est un identifiant de fiche (texte), leur
statut passe par `mcp_client`, deux différences que le registre ne porte pas encore.
Revérification du même soir — quatre écarts de ma main, ramenés : la barre d'un run de LOT du Studio
comptait les échecs comme de l'avancement, alors que la règle d'un lot est « réussis / total »
(`_batch_card.html`, `queue-actions.js`, `tool_api.batch_progress`) ; la ligne de suivi était écrite
trois fois (card, installation, run) — une seule désormais, `job_families.line` ; l'avancement d'une
installation était lu au cache sans la garde commune qui refuse une tâche que Celery ne dit plus
vivante (`task_progress.progression_en_cours`) ; la boucle de la card renonçait après dix échecs, quand
une barre de WAMA ne renonce jamais (`wama-global-progress.js`) — une relance du serveur l'aurait
figée. ✅ Puis, à la demande de Fabien (« on règle les 3 »), les orphelins — *constat corrigé le
même soir, mesuré : la ligne disait « aucune réconciliation » pour un run du Studio, sur la foi
d'un relevé de `reconcile_queue_of` seul ; or la réconciliation au démarrage d'un worker relancé
(`process_control.reconcile_dead_worker_tasks`, `wama/celery.py` `worker_ready`) retient tout
modèle portant `status` + `task_id` (`work_models`), `StudioRun` compris.* Restaient : les
éléments d'un run de LOT (seul le run lancé portait sa tâche — chacun porte désormais celle qui
l'exécute), la page du Studio (elle réconcilie à l'ouverture, comme celle de chaque app), et
l'installation (`InstallEvent.task_id`, posé à l'envoi par `install_history.set_task` ; une
clôture DÉCLARÉE, `close_interrupted`, que `_mark_reconciled` emprunte : la fin et le motif
s'écrivent par le journal ; la page du model manager réconcilie à l'ouverture, une installation
n'ayant pas de propriétaire). ⚠ Le champ demande sa migration (`model_manager/0033`, sur le disque
comme toutes les migrations) AVANT la relance.
✅ *Appliquée, WAMA relancé (clôture du 2026-11-07 ; relevé du 2026-11-10).*

### 19.3 Canal DÉVELOPPEUR (surface séparée, verrouillée) 🔄 *(relevé du 2026-10-26)*

- **wama-dev-ai** n'a **aucune API** (CLI pur : `run_audit.py`, `run_codegen.py`). Wrapper
  minimal = tâche Celery en file **basse priorité** qui lance le CLI `--non-interactive` et
  reposte le rapport de `wama-dev-ai/outputs/`. Reste Phase 1 read-only : le canal déclenche
  et lit, **jamais n'applique**. ⚠ Aucune charge GPU nocturne non gouvernée (crashs hôte).
  ✅ *Relais livré autrement* : surface MCP `wama-dev` (`dev_tools.py`, `130b6b18`, 15/09), relayée
  par l'assistant (`mcp_client.py`, `3fb712fe`, 22/09) — tâches détachées, jamais appliquées ; la
  fin est racontée au fil d'origine, Discord compris.
- ✅ **Claude Code sur l'abonnement — LIVRÉ le 2026-08-21** (`common/services/claude_code.py`,
  outil `ask_claude_code`, mécanisme `claude_code`). Appel réel prouvé depuis Django/WSL2.
  Trois faits mesurés qu'il faut connaître avant de s'en servir :
  - ⚠⚠ **`ANTHROPIC_API_KEY` doit être retirée de l'environnement du sous-processus.** Claude
    Code la préfère à l'abonnement ; WAMA la renseigne dans `.env` pour LiteLLM. Hériter de
    l'environnement Django aurait **facturé l'API en croyant utiliser l'abonnement**, sans
    que rien ne le signale. L'environnement est donc construit explicitement.
  - ⚠ **Le CLI est un binaire Windows** (`~/.local/bin/claude.exe`) alors que Django tourne
    dans WSL2. L'interop le lance, mais **seulement avec un environnement propre** — sinon
    l'appel meurt sur `C:/Program: No such file or directory`. Même correctif que ci-dessus.
  - ~~⚠⚠ **Coût de base élevé** : « réponds uniquement OK » → `total_cost_usd ≈ 0,99`, le
    contexte du projet étant rechargé à chaque invocation ; le coût dépend du dépôt, pas de la
    question.~~ **RÉFUTÉ par la mesure du 31/08 — voir le tableau A/B/C plus bas.** Ce chiffre
    est le cas FROID : le cache de prompt traverse les invocations, et le régime courant est
    à ~0,03 $. ⚠ Cette puce est restée vraie-en-apparence dix jours et a servi d'argument
    CONTRE l'ajout d'un fournisseur, six lignes avant qu'on l'ajoute — *barrer un fait réfuté
    ne suffit pas s'il reste lisible comme un fait ; c'est pour ça qu'il est barré ET renvoyé.*
  - Sécurité : **lecture seule par défaut** (`Read/Grep/Glob`) ; `write=True` sur intention
    explicite ; garde **appelée dans le corps de la fonction** et non dans le gating d'app (un
    outil sans app est autorisé à tous) ; **trois** vocabulaires de rôle coexistent et le
    prédicat les accepte tous (groupes `dev`/`admin`/`developpeur`, tiers `developpeur`/`admin`,
    plus `is_staff` — cf. §8.9.2bis de `PROFILES_PERMISSIONS.md`). Domicile unique du prédicat :
    `claude_code.subscription_allowed`.
    ↳ *Plus vrai depuis le 2026-10-21* (`182f4a0f`) : le NIVEAU du profil seul décide
    (`accounts.permissions.is_developer`), groupes retirés, `is_staff` dérivé.
- **Contexte historique — VÉRIFIÉ POSSIBLE le 2026-08-20** (ça ne l'était pas lors du premier examen) :
  depuis juin 2026, l'usage programmatique par le titulaire de l'abonnement est supporté et
  couvert par les CGU, avec un crédit mensuel dédié qui n'entame pas l'usage interactif.
  Chemin : `claude setup-token` (token OAuth) → `claude -p "…" --output-format json` en
  headless, ou le **Claude Agent SDK** Python.
  ⚠ **MCP n'est PAS le levier ici** : `claude mcp serve` n'expose que les *outils* de Claude
  Code (Bash/Read/Edit…), pas la boucle d'agent — l'orchestration resterait à notre charge.
  ⚠ Bug connu : le refresh du token OAuth échoue en non-interactif (~10-15 min) → découper en
  invocations courtes plutôt qu'une session longue.

**📏 Vérification du 2026-08-31 (question de Fabien : « le chantier est-il bouclé ? »).**
Mesuré dans le code, pas déduit — **l'abonnement est atteignable, mais par UN SEUL chemin,
et il n'est écrit NULLE PART dans l'UI** :

| Surface | Chemin réel vers l'abonnement | État |
|---|---|---|
| Menu « Provider » de l'assistant | **aucun À CE MOMENT-LÀ** — 2 entrées : `wama-dev-ai (Local/Ollama)` et `claude (Anthropic API)` | ✅ **corrigé le jour même** : 3ᵉ entrée `claude-abo`, gatée |
| Assistant web ET Discord | l'outil `ask_claude_code` (`tool_api.py:2887`), appelé par le modèle | ✅ fonctionne, gardé dev/admin |
| Passerelle Discord | `core.py` appelle `conversation_turn()` **sans provider** → défaut `wama-dev-ai` | c'est le modèle **LOCAL** qui doit décider d'appeler l'outil |

- ⚠ **Ce n'est PAS un oubli de câblage, c'est la doctrine du module** : `claude_code.py`
  énonce en tête qu'il n'est **pas un fournisseur de plus** (ni LiteLLM, ni `llm_chat`) mais
  un OUTIL qui apporte des capacités que WAMA n'a pas (lecture du dépôt, recherche).
  ⚠ **L'argument de coût qui suivait ici est TOMBÉ** : il disait qu'en faire un provider
  ferait passer tout le bavardage par un appel à ~0,99 $. La mesure du 31/08 (plus bas) le
  réfute — c'est ~0,03 $ à cache chaud. Ce qui reste vrai est le plancher de latence
  (~3,3 s), le plafond de 900 s et le bug de refresh OAuth. **La décision (b) a donc été
  prise APRÈS que son principal contre-argument soit tombé, pas malgré lui.**
- 🔴 **Le trou RÉEL était d'ERGONOMIE** : rien dans l'UI ne disait que cet outil existe, et
  en Discord c'est un **petit modèle local** qui devait choisir de l'appeler — jamais mesuré.

**✅ (a) ET (b) LIVRÉS le 2026-08-31** (arbitrage Fabien : « pourquoi pas a et b, tant que
ce n'est visible que pour admin »). Les deux, parce qu'ils ne servent pas le même geste —
(a) rend le chemin DÉTERMINISTE là où il n'y a pas de menu, (b) donne le confort d'un fil
entier sur l'abonnement là où il y en a un.

| Livrable | Où |
|---|---|
| (a) geste `!code <question>` en Discord, annoncé dans `!aide` | `gateway/core.py` |
| (b) fournisseur `claude-abo`, visible admins/devs seulement | `home.html` + `assistant_engine` |
| Prédicat d'autorisation à DOMICILE UNIQUE (3 appelants) | `claude_code.subscription_allowed` |
| Garde au PASSAGE OBLIGÉ des 3 surfaces | `run_assistant_turn` (403) |
| 15 tests (dont l'invariant écran↔garde sur 5 profils) | `common/tests/tests_claude_subscription.py`, `gateway/tests.py` |

↳ *Depuis le 2026-09-16 (relevé du 2026-10-31)* : plus de menu de fournisseurs — le sélecteur de
l'assistant est celui des apps (`wama/assistant/params.py`, `wama/views.py:85-88`), `claude-abo` se
choisit comme MODÈLE (`claude_code:*`), le fournisseur se dérive du modèle ; `abonnement_visible`
a disparu (0 occurrence dans `wama/`) ; la garde reste `claude_code.subscription_allowed`
(`claude_code.py:119`).
Discord aussi (relevé du 2026-11-10) : sans fournisseur imposé, le tour lit le réglage de l'utilisateur, sinon le tirage « auto » (`assistant_engine.resolve_turn_model`).

- ⚠⚠ **Deux avertissements distincts, longtemps confondus** (question de Fabien, tranchée le
  31/08) — ils ne parlent PAS de la même chose :
  1. **facturation** : si `ANTHROPIC_API_KEY` fuit dans l'environnement du sous-processus,
     Claude Code la PRÉFÈRE → **facture réelle** au lieu de l'abonnement. C'est ce que garde
     `_environnement()` ;
  2. **consommation** : `claude -p` est SANS ÉTAT — `demander()` fait un `subprocess.run`.
     Le premier transforme « gratuit » en « payant » ; le second ne parle que de crédit.

**📏 MESURE du 2026-08-31 — le levier n'est pas celui qu'on croyait, et `--resume` est
RÉFUTÉ** (test demandé par Fabien, 3 appels identiques sur le même dépôt) :

| Appel | Coût | Cache |
|---|---|---|
| A — frais, cache **froid** | **0,538 $** | création |
| B — **`--resume A`** | **0,392 $** | *re*-création (38 457 tokens `ephemeral_1h`) |
| C — frais, cache **chaud** | **0,033 $** | **lecture** de 53 143 tokens ← 6 % de A |

- ⚠⚠ **Ce que la note du 21/08 disait est FAUX en régime courant.** Elle affirmait « le
  contexte est rechargé à chaque invocation, ~0,99 $ le message » et en tirait qu'une
  question triviale coûte presque autant qu'une vraie. **Le cache de prompt (TTL 1 h)
  traverse les invocations** : deux appels rapprochés partagent le préfixe. Le coût réel
  d'un usage conversationnel est de l'ordre de **0,03 $**, pas de 1 $.
- ⚠⚠ **`--resume` coûte PLUS qu'un appel frais à cache chaud** — douze fois plus. La session
  reprise construit un préfixe DIFFÉRENT (elle inclut le tour précédent), rate le cache
  partagé et recrée le sien. **Ne pas l'implémenter en croyant amortir** : c'était
  l'hypothèse de départ, et la mesure l'a renversée. *Une intuition d'architecture qui ne
  coûte que 3 appels à vérifier ne se consigne pas sans les avoir passés.*
- Ce qui coûte est le **premier appel après une heure de silence** : espacer les questions
  est plus cher que les enchaîner — l'inverse de l'intuition, et l'inverse de ce qu'un
  utilisateur prudent ferait spontanément.
- **Conséquences appliquées** : libellé d'UI corrigé (« ~1 $/message » → « coût variable »
  — annoncer le pire cas comme cas courant dissuadait d'un chemin peu coûteux), pied de
  réponse `!code` enrichi des deux ordres de grandeur, docstrings de `claude_code.py` et
  `_claude_code_call` réécrites. **La garde admin reste**, mais justifiée par l'ACCÈS AU
  DÉPÔT et le crédit partagé — pas par un coût par message qui n'est vrai qu'à froid.
- ⚠ **Trois vocabulaires de rôle, pas deux** (trouvé en écrivant la ligne d'UI) : aux groupes
  `dev`/`admin`/`developpeur` et aux tiers de profil s'ajoute **`is_staff`**, que `views.home`
  utilisait pour son `is_admin`. Gater l'option dessus faisait diverger l'écran de la garde
  **dans les deux sens**. D'où `abonnement_visible`, calculé par le prédicat unique — et un
  test qui verrouille l'invariant sur 5 profils au lieu de le confier à la vigilance.
- ~~⚠ **`claude-abo` n'a PAS les outils WAMA**~~ — ✅ *depuis le 2026-10-23* (`087ac79a`) le CLI reçoit
  la surface MCP `wama` du compte : les outils passent par `execute_tool`, avec les droits de
  l'utilisateur et sous la garde d'exposition du profil. Texte d'origine : Claude Code répond avec les SIENS (lecture du
  dépôt) et rend un texte final. « Ajoute ce fichier à l'imager » n'aboutira pas par ce
  chemin — c'est le fournisseur local ou `claude` qu'il faut. Consigné dans le module.
- ✅ `.env` complété le 31/08 : `CLAUDE_CODE_OAUTH_TOKEN` et `WAMA_CLAUDE_CLI` y figuraient
  dans `.env.example` mais **pas** dans le `.env` réel (constat de Fabien) — les deux lignes
  y sont désormais, commentées, avec le rappel du piège `ANTHROPIC_API_KEY`.

### 19.4 Ce qui reste à trancher avant de coder 19.1

*(relevé du 2026-12-26 : §19.1 est codé depuis le 22/08 (`run_gateway`) ; restent Matrix/Tchap et la
limite de débit par identité de canal.)*

1. ✅ *(commande de gestion `run_gateway`, supervisée par `start_wama_prod.sh`, 22/08)* **Où tourne la passerelle** : process séparé (`supervisor`/`systemd`) ou commande de
   gestion Django longue ? (Un bot Matrix/Discord est un client à socket persistant — il ne
   vit pas dans un worker Celery.)
2. 🔄 *(`discord.py` ✅, `requirements.txt:115` ; `matrix-nio[e2e]` ⏳)* **Dépendances à installer** : `matrix-nio[e2e]` (+ `simplematrixbotlib` ?), `discord.py`.
3. 🔄 *(bot Discord ✅ ; compte Tchap ⏳)* **Credentials** : compte Tchap du bot (⚠ **aucune** démarche DINUM si le domaine est déjà
   autorisé — cf. correction du 21/08 ; mais il faut une **boîte mail accessible** pour le
   renouvellement ~annuel, faute de compte de service natif), application/bot Discord du labo.
4. **Modèle de menace** (la condition posée par H3, toujours valable) : un canal ouvre
   l'assistant à des messages non sollicités — l'appariement obligatoire (19.1) en est la
   première réponse, à compléter par un rate-limit et une politique de fichiers entrants.

---

## 20. Dépôt officiel de WAMA + licence du dépôt — OUVERT le 2026-08-21

> **Doc de référence du domaine : [`LICENSING.md`](../exploitation/LICENSING.md)** (politique, licences
> traversées, code vendorisé, procédure de dépôt, §7 = décisions en attente). Cette section
> ne porte que **l'état du chantier** — ne pas y recopier la politique, elle divergerait.
> La vue **mesurée** reste la page `/common/licenses/` (`common/services/license_audit.py`).

**Ce qui est LIVRÉ (2026-08-21).**
- Inventaire **complété** : 65 → **102 licences établies sur 119**, **0 « à qualifier »**
  (les 6 licences maison `other` ont été LUES et cataloguées), 30 → **2** attributions
  sans auteur.
- `LICENSE` = **AGPL-3.0**, et `COPYRIGHT` nomme titulaire et auteur. Motif : 36 poids
  ultralytics/YOLOv12 AGPL sont servis **en réseau** ; une clause « non commercial » ne peut
  pas se greffer dessus (incompatible avec l'AGPL des composants liés), et l'effet NC reste
  porté par les licences des **modèles**.
- Nouvelle famille **« Interdite (territoire) »** (rang 6, au-dessus d'`INCONNUE`) : une
  licence LUE qui ne concède aucun droit chez nous interdit plus sûrement qu'une licence
  non lue. Premier cas : `hunyuan-image-2.1`.

**Ce qui reste — dans l'ordre.**
1. 🔴 **BLOQUANT pour tout dépôt : déclarer WAMA à la valorisation UGE** (agent public,
   art. L113-9 CPI → les droits patrimoniaux sont à l'établissement). C'est elle qui
   entérine l'AGPL-3.0 et signe un éventuel dépôt. Aucun dépôt ne se fait sans ça.
2. **`imager:hunyuan-image-2.1` : retirer ou désactiver** — la Tencent Hunyuan Community
   License **exclut textuellement l'Union européenne** (« excluding the territory of the
   European Union ») : aucun droit d'usage, **même en recherche**. Décision Fabien.
   ⚠ Réflexe déjà noté au §17ter pour HunyuanVideo-Avatar — il vaut pour **tout** modèle
   Hunyuan, y compris ceux déjà installés.
   ↳ **Ampleur re-mesurée le 2026-10-26** : 28 fichiers `.py` (jumelle `imager_01` comprise) ; ⚠ c'est
   le **modèle de repli par défaut** de l'imager (`imager/utils/model_config.py:709`).
   ↳ **Ampleur mesurée** : « hunyuan » apparaît dans **15 fichiers** (`imager/params.py`,
   `models.py`, `views.py`, `tasks.py`, un backend dédié `hunyuan_video_backend.py`,
   `model_registry.py`, `settings.py`, `app_registry.py`…). Ce n'est donc pas une ligne à
   supprimer : prévoir un vrai retrait (modèle catalogué + backend + choix d'UI + poids sur
   disque), ou une **désactivation déclarative** si on veut garder la trace de la raison.
3. **Dépôt HAL + Software Heritage** (gratuit, standard recherche, SWHID citable) — ajouter
   un `codemeta.json` au moment du dépôt. APP et enveloppe Soleau = compléments, pas
   substituts (LICENSING.md §5).
4. **Marque « WAMA »** : recherche d'antériorité INPI puis dépôt au nom de l'UGE si le nom
   est libre. C'est le seul levier qui protège vraiment le **nom** ; « déposer l'idée »
   n'existe pas en droit (LICENSING.md §6).
5. **Trous d'inventaire résiduels** (LICENSING.md §4) : 8 poids `yolov8*_face_plate_*.pt`
   sans origine + 2 `yolov9*-lindevs` sans auteur (rejoint « 10 poids sans origine établie »
   du §5b) ; 9 médias utilisateur sans licence (à renseigner par leur propriétaire) ;
   `leaflet-rotate.js` sans en-tête de licence.
6. **Angle mort à combler un jour** : l'audit ne voit que les 4 registres — le **code
   vendorisé** (`static/vendors/`, `common/backends/vendor/codeformer/` = **NTU S-Lab NON COMMERCIAL**)
   a dû être inventorié à la main. Le rattacher au registre `Library` le rendrait mesuré.
   🔄 *Relevé du 2026-10-31* : ✅ pour le code des BACKENDS depuis le 2026-09-30 — CodeFormer,
   MuseTalk, TripoSR au registre `Library`, voie vendor, licence déclarée
   (`manifests/libraries/codeformer.json:11` « S-Lab License 1.0 », `:17` `vendor`), lus par
   l'audit (`license_audit.py`) ; ⏳ `static/vendors/` reste hors registre.

**Relevé du 2026-11-25 — supports d'une discussion juridique, et inventaire remesuré.**
- ✅ Deux pages disent le chantier à un lecteur non développeur (`LICENSING.md §10`) : la
  présentation `/licensing/` (chiffres calculés à l'affichage, `license_audit.briefing`,
  constellation des licences intégrée) et le document de travail `/reports/licensing/`
  (généré, `scripts/reports/build_licensing_report.py`). Elles ne portent aucune politique.
- Les chiffres du « LIVRÉ » ci-dessus datent du 2026-08-21 ; mesuré ce jour : **459 éléments,
  391 licences établies**, 42 non commerciaux, 68 inconnus, et sous AGPL-3.0 **36 modèles et
  3 librairies** (`ultralytics`, `PyMuPDF`, `LibreTranslate`) — le motif de l'AGPL ne tient donc
  pas au seul Ultralytics.
- Les points 1 à 4 de « ce qui reste » sont INCHANGÉS : rien n'est déclaré ni déposé, et
  `hunyuan-image-2.1` est toujours au catalogue (l'Imager en hérite « interdite »). ⏳ Le lien
  « Source » de l'interface (AGPL art. 13, `LICENSING.md §7`) n'est pas posé non plus.

---

## 21. App **Writer** (ex-« Editor ») — mise en forme assistée des sorties TEXTE (vision Fabien, 2026-09-01) → élargie le 2026-09-30 : documents HTML générés et hébergés (§21.5)

> **Consigné le jour où la question s'est posée, à faire APRÈS le portage du monde Médias.**
> Ne rien modifier d'ici là : la modale de texte du reader reste en l'état (cf. §21.1).

### 21.1 Le constat qui l'a déclenchée (mesuré, 2026-09-01)

Reader produit du **markdown** (c'est un de ses formats de sortie déclarés). Sur une même
card (constat Fabien, card 43, image PNG passée à SAM3) :

| surface | ce qui s'affiche | pourquoi |
|---|---|---|
| **card** | `SAM3 frame 5500 : 8 mask(s) stopline: 0.555 …` | l'extrait passe par le **compactage markdown COMMUN** (`wama-inspector.js::_compacteTexte` : retire `#`, `**`, `-` — *aujourd'hui `media-preview.js::_compactText`, l.243*) — écrit pour tenir dans une piste de card |
| **modale texte intégral** | `# SAM3 frame 5500…` / `- **stop_line**: 0.555` | `showTextModal` → `showPreviewModal({text_content})` → **`pre.textContent = …`** (`media-preview.js:448` — *aujourd'hui la face texte `_textPane`, `media-preview.js:1737` ; repères recalés le 2026-10-31*) : le texte EXACT, dans un `<pre>`, sans rendu |

**Ce n'est pas un choix, c'est un effet de bord** : le compactage a été écrit pour la card, la
modale n'a jamais eu de rendu. Les deux ont chacune leur logique (extrait lisible / résultat
exact et téléchargeable) — ce qui déroute, c'est que **rien ne dit à l'utilisateur qu'il
regarde une source markdown**. Trois issues étaient possibles : (a) laisser brut, (b) RENDRE
le markdown, (c) bascule « rendu / source ». ✅ **(c) RETENUE par Fabien le 2026-09-01** — la
seule qui n'enlève rien (le brut reste accessible, donc téléchargeable et vérifiable), et le
comportement naturel d'un éditeur. Elle se livre AVEC l'éditeur, pas avant : c'est déjà la
moitié de sa surface.
⚠ Ne PAS traiter ça comme « une spécificité reader à retirer » : le compactage est déjà
COMMUN, seul le rendu de la modale manque au parc entier.
↳ *2026-10-14 (relevé du 2026-10-31)* : un résultat de process déclaré `result_format='markdown'`
est RENDU dans la face texte commune (`preview_utils.py:690-695` → `docs_catalog.render_markdown` ;
`media-preview.js:1763` `wama-result-formatted`) — déclarants : `transcriber/function_specs.py:243`,
`describer/function_specs.py:175`. La bascule rendu/source (c) et le reader restent ⏳ (§21.4).

### 21.2 La vision

**Un bouton ÉDITER sur toute app qui produit du TEXTE**, dans l'esprit de la correction
assistée du Transcriber (pilote livré : `wama/transcriber/TRANSCRIBER_CORRECTION.md`,
`ROADMAP §… Transcriber`) — mais pour la MISE EN FORME, pas la correction de contenu :

- l'utilisateur met en forme son texte **dans WAMA**, puis télécharge le résultat **mis en
  forme**, au lieu de récupérer un brut à retravailler ailleurs ;
- **optionnel** : le brut reste toujours disponible, personne n'est obligé de passer par là ;
- **éditeur ASSISTÉ par IA**, avec des **profils de mise en forme automatique** (rapport,
  compte-rendu, transcription verbatim, notes…) — le pendant « forme » des profils de
  fidélité déjà actés pour la transcription (`project_transcription_fidelity_profiles`) ;
- candidat naturel à devenir une **app Editor** du monde Médias (entrée = un texte produit
  par une autre app ou déposé ; sortie = un document mis en forme), donc consommatrice des
  mêmes briques : card d'entrée, file, volet, manifeste — et productrice pour le Converter
  (md → pdf/docx, chaîne déjà en place).

### 21.3 Pistes à ÉVALUER (aucune retenue — vérifier avant de choisir)

Éditeurs riches open-source déjà répandus : **TipTap** (sur ProseMirror), **Novel**
(WYSIWYG à complétion IA), **BlockNote**, **Milkdown**, **Toast UI Editor**, **Editor.js**.

⚠ **Trois filtres AVANT toute adoption** — ils ont déjà disqualifié des briques ailleurs :
1. **licence** compatible avec le dépôt (`LICENSING.md` : WAMA est **AGPL-3.0**) — et à
   inscrire au registre `Library`, comme toute dépendance ;
2. **hors-ligne** : assets servis en LOCAL, jamais par CDN (règle du dépôt, cf.
   `reference_offline_assets_local`) ;
3. **l'IA passe par la couche LLM commune** (`WAMA_LLM.md`) — pas d'appel direct à un
   service tiers depuis l'éditeur, et pas de second routage de modèle.

### 21.4 Séquencement

**APRÈS le portage du monde Médias.** D'ici là : ne rien changer au rendu de la modale
(décision Fabien du 2026-09-01), et ne pas « corriger » l'écart card/modale en isolé — il se
tranche avec la bascule rendu/source de l'éditeur.

### 21.5 Élargissement du 2026-09-30 — générer, mettre en forme, héberger (Fabien)

> **Le besoin.** Un espace où l'utilisateur fait générer par l'IA puis héberge dans WAMA ses
> présentations HTML (l'équivalent de ses pptx/pdf), ses rapports de traitements Data/Lab, et des
> pages web posées sur des pipelines (ex. une interface de bibliographie avancée). **La plus-value
> visée** : créer et héberger une présentation HTML **en quelques minutes, avec tout le contexte** —
> données, rapports d'analyse, tout ce que WAMA produit.
> ⚠ Cette section **complète** §21.1-21.4 : la séance du 30/09 est partie sans les avoir vues
> (relevé par grep le jour même, avant consignation). Rien de 21.1-21.4 n'est contredit ; 21.3 est
> recadré ci-dessous.

#### Décisions actées (2026-09-30)

1. **Une app du monde Médias, au format standard, schéma-driven** : 1 card = 1 document
   (présentation, rapport, page). Entrée = un **prompt** + des **cards envoyées** vers l'app (une
   card de pipeline d'analyse ou de génération) + le **RAG**. ▶ = générer / régénérer.
2. **Le fond et la forme sont séparés.**
   - **Fond** = un texte structuré en sections, rédigé par l'IA, corrigeable **à la main ou par
     prompt, section par section**.
     ✅ 2026-12-04 — « par prompt, section par section » a sa brique COMMUNE
     (`services/text_proposals.py`, panneau « Propositions » de la page d'édition du Writer) : la
     consigne porte sur la section sélectionnée ou sur tout le texte, la réponse arrive en
     propositions à accepter une à une, la version précédente reste. Le même panneau sert au
     Transcriber, au Reader et au Describer (Fabien, 04/12 : « les propositions par paragraphes
     pourraient aussi être en partie un mécanisme du Writer »).
   - **Forme** = un rendu par format, produit par un LLM à partir du fond et d'une **consigne de
     forme** (« ce tableau sur deux colonnes », « style sobre »).
   - **On édite le fond, on DEMANDE la forme, on n'édite JAMAIS l'aperçu.** Aucune barre d'outils de
     mise en forme : c'est ce qui sépare l'app d'un éditeur manuel auquel on aurait ajouté de l'IA.
     L'aperçu sert à voir et à naviguer (un clic renvoie à la section du fond).
3. **HTML d'abord, en préparant les autres formats** : le format de sortie est un paramètre
   DÉCLARÉ, dont HTML est la seule valeur du premier jet. PDF tiré du HTML par le navigateur intégré
   (`common/utils/html_render.py`, Chromium) ; docx et autres ensuite, par les chaînes déjà en place
   (Pandoc au converter). **Le LLM écrit dans le langage source d'un format (HTML/CSS…), jamais un
   binaire.**
4. **Héberger est une capacité COMMUNE, pas une fonction de l'app** : tout résultat de WAMA doit
   pouvoir se publier (rapport Cam Analyzer, transcription rendue…). Publier = rendre une **version**
   visible à une adresse de l'espace personnel, avec les crans de la ligne de partage
   (`WAMA_COLLABORATION.md §2.1`). WAMA reste **interne, non exposé sur Internet** ; le choix du LLM
   (local, Albert, cloud) **suit le niveau de publication** voulu par l'utilisateur.
5. **Une page hébergée = des fichiers STATIQUES + l'API WAMA.** WAMA sert les fichiers tels quels,
   le code s'exécute dans le navigateur du visiteur ; tout ce qui est dynamique passe par l'API
   existante (`tool_api`) **avec les droits du visiteur**. **Jamais de code serveur fourni par
   l'utilisateur** (du code généré par IA exécuté sur le serveur du labo). Exemple : la page de
   bibliographie est une interface ; la recherche, le dédoublonnage et les citations sont un
   **pipeline déclaré dans WAMA** que la page appelle.
6. **Versions** : chaque prompt de modification crée une révision DANS la card, sans polluer la
   file ; l'hébergement publie une version. Conception et ordre : `WAMA_COLLABORATION.md §7.1` et
   marche **8a**, passée en tête le même jour, avec **cette app comme premier consommateur**.

#### Recadrage de §21.2 / §21.3

- §21.2 tient : un texte produit par une autre app reste une entrée possible (bascule rendu/source
  de §21.1 comprise — le rendu est l'aperçu, la source est le fond).
- §21.3 : les éditeurs riches cités (TipTap, Novel, BlockNote…) ne concernent plus que l'éditeur
  **du fond**, sans mise en forme manuelle ; leurs trois filtres restent. Cet éditeur est la brique
  commune de `WAMA_COLLABORATION.md §6.3` (texte + code, suivi par auteur, l'IA auteur comme un
  autre).
- Recoupe **§8c Phase 3** (WAMA Notebook : génération de contenu depuis un corpus) — à réconcilier,
  pas à doubler.

#### Positionnement — état de l'art relevé le 2026-09-30

L'idée existe **par morceaux**, jamais réunie :

| famille | exemples | ce qui manque au regard de §21.5 |
|---|---|---|
| suite bureautique + IA | Copilot (Word/PowerPoint), Gemini (Docs), GenOffice (Apache-2.0) | éditeur manuel complet auquel on greffe l'IA — exactement ce qu'on écarte |
| générateurs IA d'abord | Gamma, Genspark, NextDocs ; **open source** : Presenton, ALLWEONE (Apache-2.0, auto-hébergeables, Ollama/Anthropic) | ne connaissent que ce qu'on colle dans le prompt |
| un fond, N rendus | Quarto (sur Pandoc) : html, revealjs, docx, pptx, pdf, beamer | tout à la main |
| document → diapositives | PPTAgent (EMNLP 2025), Paper2Slides | démonstrateurs, sans suite |
| rapports de données statiques | Observable Framework, Evidence | le modèle « statiques + API », écrit à la main |
| pages générées hébergées | artefacts Claude, Canvas ChatGPT | le geste « générer → publier à une URL » |

Convergence notable : tous finissent en **plan d'abord** (on valide le plan, l'IA rédige).
**Ce que seul WAMA peut faire** : (a) les **sources sont des cards** — chaque section sait d'où elle
vient (traçabilité) ; (b) le document **vit avec ses données** — un run refait passe les sections
dépendantes en `STALE` (`WAMA_APP_GENERATION_ROUTE.md §10.6`) ; (c) la **forme s'hérite** comme le RAG
(université → labo → équipe → utilisateur) ; (d) les **corrections nourrissent la mémoire**. Hors de
ce terrain (un document sans source WAMA), ne pas concurrencer ces outils ; Presenton serait à
évaluer comme moteur si le besoin se confirme.

#### Inventaire mesuré le 2026-09-30 (catalogue `AIModel` en base, 151 modèles)

**Aucun modèle de mise en forme** : la forme est un RÔLE confié à un LLM.
- **Rédiger + écrire le HTML** : Anthropic (Opus 5, 4.5→4.8, Sonnet 5, Fable 5/5.1, Haiku 4.5,
  `claude_code:default`), Albert (`qwen3-coder-30b`, `gpt-oss-120b`, `deepseek-v4-flash`,
  `mistral-small-3.2`, `gemma-4-31b`), local (`qwen3.8`, `gemma4`, `qwen3.5:4b`). ⚠ **Opus 5.5
  absent du catalogue** — à ajouter. ↳ *Comblé (relevé du 2026-10-31)* : relecture nocturne des
  clés depuis le 2026-10-04 (`cloud_models.refresh_all_keys`, `cloud_models.py:462`, créée parce
  qu'Opus 5.5 manquait), et la ligne existe au corpus (`manifests/models/anthropic__claude-opus-5-5.json`,
  manifeste exporté du catalogue le 2026-10-04, `ee50af74`).
- **Regarder le rendu** (boucle rendu → capture → critique → correction) : les modèles
  image-texte (Anthropic, `gemma-4-31b`, `mistral-small-3.2`, `ministral-3-8b` sur Albert) + la
  capture Chromium déjà en place.
- **Illustrer** : `flux-1-dev`, `stable-diffusion-xl` (téléchargés), `hunyuan-image-2.1` et
  `qwen-image-2` (rendu de texte, non téléchargés). **Texte alternatif** : `describer:blip`.
  **RAG** : `bge-m3`, `qwen3-embedding:4b`.
- **Sens inverse** (pdf/pptx existant → fond) : `reader:olmocr`, `glm-ocr`, `doctr`,
  `albert:lightonocr-2-1b` ; `PP-DocLayoutV3` et `table-transformer` au catalogue, « en attente
  d'intégration ».
- **Plus tard** : présentation commentée (synthèse vocale + `avatarizer:talkinghead`).
- **Le manque est côté LIBRAIRIES** : rien de vendorisé pour les diapositives (reveal.js), les
  graphiques, les formules (KaTeX), les diagrammes (Mermaid) — à servir en local, filtres de §21.3.
  Les schémas : SVG/Mermaid écrits par le LLM plutôt qu'un modèle d'image. Le converter n'écrit ni
  pptx ni tex aujourd'hui (`converter/utils/format_router.py:40-41`).
- Au passage : deux doublons indisponibles au catalogue (`albert:openai/gpt-oss-120b`,
  `albert:qwen3-coder-30b-A3b-instruct`) à côté de leurs équivalents valides. ✅ Supprimés le
  2026-10-22 par la route (`cloud_models.drop_renamed`), après vérification en direct chez Albert :
  deux renommages.

#### Risques connus

- **Les formats ne sont pas isomorphes** (une diapositive ≠ une page docx) : c'est pourquoi on
  n'édite que le fond.
- **Le rendu par LLM est instable** : régénérer change la disposition. Il faudra pouvoir **figer**
  le rendu d'une section (D3).
- **Le périmètre explose vite** (présentations, docx, tex, sites, bibliographie, Nextcloud) : un
  format, un usage à la fois.

#### Étapes proposées

1. Writer HTML : fond + forme + aperçu, cards envoyées, révisions (marche 8a). 🔄 2026-10-01 :
   créé DE ZÉRO au bac à sable (`writer_01`, `WAMA_APP_GENERATION_ROUTE §10.5`) — entrées par jetons
   (`prompt`, `reference_document`), consigne par le pipeline de prompts (`kind: 'intent'`,
   `reference_field`), UN process tant que P3 n'existe pas. ✅ Glu qwen3.8 appliquée, génération
   réelle (154 s) : le terme témoin du document de référence est dans le HTML, la révision 1 porte
   `result_text` et le modèle employé. Deux défauts d'outil corrigés en route : `ctx.app_id` absent
   du contrat (référence ignorée sans message), entrées comptées comme sorties de révision.
   ✅ Le soir, sur les remarques de Fabien à la page : bouton « Ajouter à la file » (le
   générateur ne savait pas faire une card à consigne — mode attache dérivé des ports, brique
   commune `WamaApp.addToQueue`), curseur rapide/qualité au manifeste, choix « auto » tiré par le
   seul chemin de la prévision, tuiles Importer · Médiathèque · URL sur tous les ports
   (`WAMA_APP_GENERATION_ROUTE §10.5`, fin du bloc REVÉRIFICATION). Mesuré : ajout consigne +
   référence, prévision = lancement (qwen3.8), réglage resté « auto ».
   ✅ 2026-10-05 — la référence de MISE EN PAGE, par la route : le Writer a DEUX process sur le
   patron du composer (`write` → le FOND dans `draft_file` ; `layout` → le HTML depuis le fond, la
   consigne de forme et le port `reference_layout`, lu en lecture `form` —
   `reference_comprehension.comprehend_files(reading=)`), déclarés par des manifestes `pipeline`
   et `function` autorés (`manifests/app_drafts/`). Le GÉNÉRATEUR a appris les apps à plusieurs
   process et les glus sont venues du rôle `codegen` (Albert), jamais écrites à la main
   (`WAMA_APP_GENERATION_ROUTE §10.6`, position commune du 05/10, bloc ✅). Mesuré : forme reprise
   sans le texte du modèle ; changer la forme ne rejoue que `layout`, le fond reste intact.
   🔚 Ensuite (décisions) : la RÉÉDITION d'un document produit ailleurs (comme la reprise d'une
   transcription : séparer `work_result`/`attach_result` de l'évaluation, puis la page d'édition
   — chantier SURFACES), les sources cards/RAG, l'hébergement, la promotion hors du bac à sable.
   ✅ 2026-10-13 — **la PAGE D'ÉDITION du fond, par les briques** (décisions de Fabien le jour
   même) : 2ᵉ surface du chantier SURFACES (`WAMA_APP_GENERATION_ROUTE §F3b`), DÉCLARÉE dans le
   manifeste (facette `surfaces`, `WAMA_MANIFEST_SPEC`) et GÉNÉRÉE (`surfaces_gen`) — règle D5.
   Le fond corrigé s'écrit **dans le fichier média du fond** (`draft_file`), comme le texte saisi
   du synthesizer devient son fichier de travail ; `layout` passe périmé par l'empreinte de sortie
   et « Appliquer » le rejoue ; une révision « corrigé à la main » (8a) garde la trace. Annuler /
   rétablir = l'historique COMMUN (`contenteditable` + rafales, la règle du Transcriber).
   Briques neuves, universelles : `text_sections`, `html_preview`. Refus 409 sur état périmé et
   verrou doux portés au noyau, donc à TOUTES les surfaces (`WAMA_COLLABORATION §2`).
   🔚 **Étape 2, décidée le même jour** : générer des paragraphes du fond PAR PROMPT et mettre à
   jour la forme PAR PROMPT — chacun un geste qui modifie la donnée, donc un process déclaré
   (`§10.6`), glue par le rôle `codegen`. Restent aussi : la consigne de forme sur la page (elle
   s'édite à la ⚙ et périme déjà `layout`) ; le clic dans l'aperçu → section du fond (impossible
   dans un cadre isolé sans script : à reprendre avec des ancres posées par `layout`).
   🔄 2026-10-13 (soir) — **retours de Fabien sur le live, et ses décisions** : *« Si à chaque
   modification du fond il faut régénérer, ça me paraît long »* → **les deux** : *« remise en forme
   par section si la section est complètement modifiée, forme réutilisée si seulement un bout de
   phrase est modifié — la quantité de modifications définit le process d'ajustement »* ;
   *« conserver les versions »* (le temps des versions de cards communes) ; *« conserver les
   styles HTML générés pour réappliquer un style à une autre présentation »*.
   - ✅ **Versions** : fichiers de révision GARDÉS pour le Writer (20 + publiées,
     `WAMA_COLLABORATION §7.2`), brique de surface « Versions » (reprendre = geste annulable).
   - ✅ **Briques d'ajustement** (`common/utils/document_sections.py`, mécanisme
     `document_layout`) : découpage du fond (règle de `text_sections`, tenue sous V8), plan par la
     part de mots changés (`text_metrics`, seuil `PATCH_CEILING` = 0,3), remplacement de texte dans
     la forme sans modèle, remise en forme d'UNE section par le modèle de la glu, repères
     `data-wama-section`, réponse sans enrobage de code HTML et avec `<meta charset>` (deux restes soldés).
     Base = copies gardées + photo de ce que le process surveille (`ctx.previous_snapshot`,
     squelette) : la forme demandée a changé → tout refaire. Montrées au rôle `codegen` pour le
     seul process qu'une surface rejoue. La GLU `layout` se régénère PAR LE RÔLE (D5).
     ✅ **Glu appliquée le 2026-10-13 et VALIDÉE SUR LE LIVE le 2026-10-14** (card du compte de
     test, trois « Appliquer » depuis la page d'édition) : bout de phrase → texte remplacé sans
     appel (6 s), section réécrite → elle seule remise en forme (6 s), rien changé → « Fond
     inchangé », HTML identique à l'octet (3 s). Il a fallu un correctif du squelette : la photo
     du dernier rendu se perdait au passage à la file GPU (`ROUTE §10.6` 4.5, `b20a3957`).
   - ✅ **Styles** : le chemin existe sans geste neuf — « Ajouter à la médiathèque » range le
     HTML rendu (Document), le port « Modèle de mise en page » en reprend la FORME, jamais le texte
     (`reference_comprehension`, lecture `form`). ⏳ Une nature « Style de présentation » à part
     (comme « Voix ») est possible : une entrée de `media_library/natures.py`, mais une migration
     des choix de la médiathèque et ses tests figés à mettre à jour — décision de Fabien.
   ✅ 2026-11-01 — **le Writer depuis l'assistant, et le type « CV »** (demandes de Fabien sur
   Discord) : outils `add_to_writer_01` / `start_writer_01` / `get_writer_01_status`, DÉRIVÉS de
   la déclaration du manifeste comme ceux d'une jumelle le sont de sa source (facette `tool_api`,
   créateur depuis la vue de dépôt, nœud du Studio — `WAMA_APP_GENERATION_ROUTE §11 #43`) ; mesuré :
   une présentation « style jardinier » depuis un PDF de référence (document 396, SUCCESS). Type de
   document `cv` déclaré au manifeste (`app_drafts/writer.json`) et RÉGÉNÉRÉ par la route
   (`app_sandbox substitute writer_01 params+models`), migration `0003`. La glu des process
   transmet la CLÉ du type (`cv`) : une retouche à la main pour passer son libellé a été retirée
   — la glu se régénère par le rôle `codegen` (D5), jamais à la main.
2. Publier (capacité commune).
3. PDF par Chromium.
4. docx / tex / pptx par Pandoc.
5. Nuages de fichiers (Nextcloud, WebDAV) : nouveau type au registre des sources externes
   (`common/external_sources.py:88-102`, aucun type « stockage » aujourd'hui — ✅ *type `stockage` créé le
   2026-10-10, `external_sources.py:257` ; sources `nextcloud`, `google_drive`, `onedrive`, `5bbeb349`*) + identifiants par
   utilisateur dans le profil ; lecture ET écriture.
   🔄 **Approche DÉCIDÉE le 2026-10-10 (Fabien) : rclone sous le « dossier connecté » du
   filemanager**, pas un serveur MCP. Le raisonnement, pour ne pas le refaire :
   - **Où** : la connexion se fait au FILEMANAGER, comme un partage réseau (décision de Fabien).
     Un `MountedFolder` n'est qu'un CHEMIN (`filemanager/models.py:55-66`) : l'arbre, l'aperçu et
     « Envoyer vers » le lisent comme un dossier (`filemanager/views.py:289-345`, `:2531-2557`).
     Tout ce qui fournit un chemin s'y branche donc sans toucher l'aval.
   - **Pourquoi rclone** (MIT) : plus de 70 stockages (WebDAV avec réglage Nextcloud, SMB, SFTP,
     S3, OneDrive…) sous UNE commande ; `rclone mount` (FUSE, présent dans WSL : `/dev/fuse`,
     `fusermount3` setuid, vérifié ce jour) rend le chemin qu'attend le montage. C'est la couche
     universelle et ouverte demandée ; `davfs2` ne ferait que WebDAV. Les options de chaque
     stockage sont publiées en JSON (`rclone config providers`) : la fenêtre de connexion pourra
     s'en GÉNÉRER pour les types suivants, au lieu d'un formulaire par type.
   - **Pourquoi pas MCP pour CET usage** : MCP donne des OUTILS à un LLM (décision du 15/09) ; le
     filemanager, les workers et l'aperçu d'une vidéo de 2 Go veulent un flux d'octets, pas un appel
     d'outil rendant du JSON. **L'un n'empêche pas l'autre** (Fabien, 10/10) : un serveur MCP
     Nextcloud (fichiers, Deck, agenda, Talk — plusieurs existent, tiers) servira l'ASSISTANT le
     jour où il sera déclaré (WAMA est client de serveurs MCP externes depuis le 2026-12-24, §8d
     Phase 3 étape 5).
   - **Authentification** : Nextcloud derrière SSO / FIDO2 → un **mot de passe d'application**
     (Paramètres → Sécurité → Appareils & sessions), révocable à part, saisi dans la fenêtre de
     connexion avec l'URL WebDAV (`…/remote.php/dav/files/<identifiant>/`). FIDO2 ne vaut que pour
     la connexion du navigateur. Le secret est stocké CHIFFRÉ (`secret_crypto.EncryptedTextField`)
     — ce qui permet aussi le remontage au redémarrage, que le SMB n'a pas (mot de passe jamais
     gardé, `filemanager/views.py:2498-2502`).
   - **Réseau** : Nextcloud de l'établissement joint PAR L'EXTÉRIEUR, donc par le proxy sortant
     (`http_proxy.outbound_proxies`) passé à rclone. Source déclarée au registre en type
     `stockage`, hébergement `private` — la PREMIÈRE source de ce niveau (`external_sources.py:81-86`).
   - ✅ **L'ADRESSE se pose sur la page « Sources externes »** (Fabien, 10/10 : « pourquoi pas
     les champs à compléter directement dans l'interface du registre des sources, modifiable
     uniquement par l'admin ? ») — même ligne d'instance que la clé (`InstanceApiKey.base_url`),
     même résolution (page → réglage → `.env` → défaut). Ouvert aux sources qui le DÉCLARENT
     (`address_editable`) : Nextcloud, Albert, ILaaS, OpenRouter, SearXNG. Le Nextcloud déclare
     aussi `address_required` (son défaut n'est qu'un exemple) ; posé, le filemanager le PROPOSE
     dans « Connecter un dossier ».
     **Relevé du même jour, ce que la page ne tient PAS encore** (Fabien : « à vérifier si
     d'autres sources ne l'ont pas non plus ») :
     - adresses exclues À DESSEIN : Ollama (`assistant_engine.py:578` lit l'environnement
       d'abord, `ollama_host` réécrit pour WSL2), services locaux TTS/MCP/WAMA (l'adresse est
       celle où `start_wama_prod.sh` les LANCE) ;
     - jetons lus HORS du registre, donc ni visibles ni posables sur la page : ~~`GITHUB_TOKEN`
       (`prospector.py:1601`, `benchmark_sync.py:827` — les sources `github` n'ont pas
       d'`api_key_env`)~~ *✅ au registre depuis le 2026-10-12 (`262992c9`) : clé facultative de
       la source `github_api` (`external_sources.py:783`), lue par `api_key('github_api')`
       (`prospector.py:2051`, `benchmark_sync.py:849`) — relevé le 2026-10-31* ; le REPLI du jeton HF de `pyannote_diarizer.py:157`
       (`settings.HUGGINGFACE_TOKEN` quand l'appelant n'en passe pas — la clé d'instance posée
       sur la page n'y est pas vue) ; le repli SANS utilisateur de `claude_code.py:197`, qui lit
       l'environnement et non `external_sources.api_key` ; `WAMA_DISCORD_TOKEN` (Discord n'est
       pas une source déclarée) ;
     - réglages d'INSTANCE qui ne sont pas des sources (SMTP, liaison LDAP, domaine SMB, proxy
       sortant, `WAMA_PUBLIC_URL`) : question à part — une page de réglages d'instance ?
   - ✅ **Premier essai réel réussi (10/10, Fabien) ; puis CONNEXION PAR LE NAVIGATEUR (11/10)** —
     Fabien : *« la clé est longue, ce n'est pas très pratique […] Login Flow v2 si c'est encore
     plus pratique »*. Nextcloud Login Flow v2 (`remote_mounts.login_flow_*`, vérifié sur le nuage
     de l'établissement par le proxy) : « Se connecter par le navigateur » ouvre un onglet du nuage
     — connexion de l'établissement et FIDO2 y marchent —, l'utilisateur ACCORDE l'accès, WAMA
     reçoit un mot de passe d'application nommé « WAMA » dans *Appareils & sessions*. Le jeton
     d'interrogation reste dans la SESSION ; l'adresse d'interrogation doit être sur l'hôte du
     nuage ; l'identifiant WebDAV est demandé au serveur (OCS `cloud/user`), distinct du nom de
     connexion ; le mot de passe est RÉVOQUÉ si le montage échoue et quand le dossier est retiré.
     Le mot de passe du COMPTE n'est jamais stocké par ce chemin. La saisie identifiant + mot de
     passe reste possible (tout mot de passe que le nuage accepte en WebDAV). Le premier essai
     avait rendu un 405 : adresse non complétée (page web) — corrigé dans `5bbeb349`.
     **Essai réel par le navigateur RÉUSSI le 11/10** (Fabien : « ça marche »). Tenu par
     `filemanager/tests.py::RemoteMountTests` (15 tests, dont 5 du flux : montage avec le mot de
     passe accordé, adresse d'interrogation étrangère refusée, révocation à l'échec et au retrait,
     mot de passe SAISI jamais révoqué, flux expiré abandonné sans interroger le nuage).
   - ✅ **TOUTES LES CONNEXIONS DISTANTES PAR rclone, en TYPES DÉCLARÉS (11/10)** — Fabien :
     *« si ça permet d'aligner et de centraliser tous les types de connexions distantes, c'est
     exactement ce qu'il nous faut. Par exemple, si on veut ajouter google drive »*. Avant :
     `remote_mounts.py` passait bien par rclone, mais pour le seul WebDAV (`:webdav:` et
     `RCLONE_WEBDAV_*` en dur), et le SMB restait au montage du noyau (`sudo mount -t cifs`,
     mot de passe jamais gardé, donc jamais remonté au redémarrage).
     - `remote_mounts.STORAGE_TYPES` : `webdav`, `smb`, `drive` (Google Drive), `onedrive`
       (OneDrive / SharePoint). Un type DÉCLARE ce que l'utilisateur saisit (champs, libellés)
       et sa connexion (invité, Login Flow, OAuth) ; rclone dit le reste (`rclone config
       providers` : stockage présent dans le binaire installé, options-mots de passe à
       obscurcir, aide). Chaque option part en `RCLONE_<STOCKAGE>_<OPTION>` ; montage, secret
       chiffré, proxy, vérification avant montage, refus expliqués, remontage, révocation :
       communs. La fenêtre « Connecter un dossier » GÉNÈRE ses champs depuis le type
       (`storage_form`) au lieu de trois champs écrits à la main.
     - **SMB par rclone** : sans `sudo` ni `cifs-utils`, mot de passe gardé chiffré → remonté au
       redémarrage ; même résolution des noms courts, même domaine du site, mêmes textes de refus
       (`views._mount_refusal`, partagé avec le repli). Le montage du noyau ne reste que le REPLI
       d'une installation sans rclone. Les deux partages existants (montés par le noyau) ne
       changent pas ; un partage RE-connecté passe par rclone.
     - **Google Drive, OneDrive** (OAuth 2, code + PKCE) : l'utilisateur accorde l'accès dans un
       onglet du fournisseur, le retour (`/common/oauth/callback/`, commun depuis le 2026-12-24) échange le code, monte et
       enregistre ; la fenêtre de WAMA interroge la même route que le Login Flow. Le jeton est
       gardé chiffré, renouvelé avant chaque remontage, révoqué au retrait (Google ; Microsoft
       n'a pas de révocation par jeton). Le CLIENT OAuth est celui de l'établissement, posé par
       un admin sur la page Sources externes (sources `google_drive`, `onedrive`, clé
       `identifiant:secret` ; adresse de retour `<WAMA>/common/oauth/callback/`,
       `WAMA_PUBLIC_URL` d'abord) ; sans client posé, le stockage n'est pas proposé. OneDrive :
       l'adresse de la source porte le tenant de l'établissement.
     - Tests : `StorageTypeTests` (3, dont « chaque option passée à rclone existe dans le rclone
       installé »), `SmbByRcloneTests` (5), `OAuthStorageTests` (7) ; mécanisme déclaré au
       registre (`mecanismes.py`, `remote_mounts`).
     - ✅ **SMB par rclone éprouvé en réel le 12/10** (partage de l'établissement, domaine,
       sous-dossier) — un serveur SMB de test (impacket) avait déclenché l'EDR du poste et a été
       retiré : l'essai s'est fait sur un vrai partage. Le premier refus (« identifiants
       refusés ») était juste : le navigateur avait rempli l'identifiant du NUAGE, distinct de
       celui de l'annuaire du partage. D'où : les champs d'identifiants de la fenêtre ne sont plus
       jamais remplis par le navigateur (`autocomplete` `off` / `new-password`).
       ⚠ Un shell `wsl.exe` ouvert à part n'a pas l'espace de noms de montage de gunicorn : un
       montage rclone vivant y paraît absent (`mountpoint` faux, dossier vide) — lire
       `/proc/<pid du démon>/mountinfo`.
     - ⏳ Google Drive et OneDrive attendent un client OAuth déclaré chez le fournisseur
       (décision de l'établissement : des données de recherche y transiteraient).
     - **12/10, premier essai réel après relance** : un dossier retiré « réapparaissait » et
       demandait un second retrait. Mesuré aux journaux : l'accès accordé dans le navigateur, le
       montage a pris 18 s, pendant lesquelles la fenêtre disait encore « en attente » — Fabien a
       cliqué « Connecter » avec les identifiants remplis par le navigateur : DEUX
       enregistrements du même montage. Corrigé : `views._save_remote_mount` n'enregistre jamais
       deux fois le même point de montage pour un utilisateur (réponse `already`, mot de passe
       d'application en trop révoqué, jeton OAuth neuf GARDÉ à la place de l'ancien — le révoquer
       retirerait l'autorisation entière) ; la fenêtre rend les deux voies EXCLUSIVES
       (identifiants repliés sous le bouton du navigateur, « Connecter » inactif pendant une
       connexion par le navigateur). ⚠ Et un défaut de SÉCURITÉ vu au passage :
       `remote_mounts.mount` prêtait un montage déjà vivant SANS revérifier les identifiants —
       or son nom vient du serveur, de l'identifiant et du chemin, pas du compte WAMA ; un autre
       compte tapant la même adresse et le même identifiant l'obtenait avec n'importe quel mot de
       passe. Les identifiants sont désormais vérifiés avant tout prêt. +4 tests.
       Puis la VRAIE cause de la lenteur, mesurée le même soir sur le nuage réel : monté en 2 s,
       mais `subprocess.run(rclone mount --daemon, capture_output=True)` attendait la fin des
       TUBES jusqu'au délai (90 s) — WAMA répondait « échec », révoquait le mot de passe
       d'application que le démon employait, et laissait un montage fantôme ; la connexion par
       identifiants « marchait » parce qu'elle tombait sur ce montage vivant. Sortie vers
       `DEVNULL`, erreurs vers un fichier temporaire : 1,7 s, monté au retour ; un délai dépassé
       démonte. +2 tests (aucun tube ; une erreur de montage reste lue et expliquée).
   - ⏳ Ensuite : écriture des RÉSULTATS vers le nuage (bute sur `-o`, jamais une destination —
     `MEDIA_STORAGE_TIERING §8.1` cas 5) ; serveur MCP Nextcloud pour l'assistant ; un type de
     plus = une entrée de `STORAGE_TYPES` (SFTP, S3, Dropbox… tous connus de rclone).
6. Pages statiques + API WAMA.

#### Deuxième marche proposée (2026-12-07) — le PDF dans WAMA, puis l'éditer dans le Writer ⏳

Demande de Fabien le 2026-12-07 : une étude d'ensemble du PDF dans WAMA (qui l'utilise, quels
outils pour lire, éditer, mettre en forme, exporter), et pour le Writer une deuxième marche —
éditer et remettre en forme un PDF, générer le fond section par section par des modèles locaux
et distants, finir la page d'édition, ajouter des formats d'entrée et de sortie. **Rien n'est
construit ; ce bloc est l'état des lieux et le plan proposé.** La règle D5 ci-dessous tient : la
marche passe par la route (manifeste, rôle `codegen`), pas par une écriture de Claude.

**Mesuré le 2026-12-07** (`pip list` des deux venvs ; `hasattr` sur PyMuPDF 1.27.2.2 dans
`venv_linux`) — ⚠ **corrigé le soir même** (cartographie, ci-dessous) : la première version de
ce relevé donnait pour INEMPLOYÉS le caviardage, `insert_htmlbox` et `get_layout`, et pour
inexistants `read_segments` / `write_replacements`. C'était faux : ce sont deux fonctions de
WAMA (`common/utils/document_text.py:1228`, `:1246`), pas de PyMuPDF, et elles emploient ces
trois appels. *Un relevé par motif dans le paquet tiers ne dit rien de ce que WAMA en fait.*
- **PyMuPDF** (AGPL, la licence du dépôt) est la librairie PDF de WAMA : lire le texte page par
  page (`document_text.read_pdf_pages`, `:1349`), repérer les pages sans couche texte
  (`pages_without_text`, `:799`), compter et rendre les pages (`common/utils/pdf_pages.py:23`,
  `:63`), assembler images et PDF (`pages_to_pdf`, `:96`), embarquer des vidéos (`:156`) — et
  **ÉDITER SUR PLACE** : `read_segments` / `write_replacements` lisent les passages d'un PDF (ou
  docx, txt, md) puis les réécrivent en gardant le reste — texte dessous supprimé
  (`add_redact_annot` + `apply_redactions`, `:516-517`, `:1180-1183`), nouveau texte posé dans
  le même cadre au style d'origine (`insert_htmlbox`, `:1169`), pages scannées comprises (OCR à
  positions). Consommateurs : l'Anonymizer (`common/privacy/engine.py:240-254`) et le Translator
  (`common/utils/translator.py:268`). Inemployés : `Page.find_tables`, `Document.get_toc` /
  `set_toc`, `Story` + `DocumentWriter`, `widgets` (formulaires), `subset_fonts`.
- **`pymupdf-layout` 1.27.2.2** (venv_linux) est APPELÉ, pour repérer les figures d'une page
  (`document_text._figure_regions`, `:733-744`, `page.get_layout()`). ⚠ Sa licence, déclarée à
  son manifeste (`manifests/libraries/pymupdf-layout.json`) et sur PyPI pour cette version, est
  **« PolyForm Noncommercial OR Artifex Commercial »** — pas l'AGPL du dépôt, et absente de
  `LICENSING.md`. PyMuPDF 2.x (PyPI : 2.2) a fusionné `pymupdf-layout` et `pymupdf4llm` dans le
  paquet principal, annoncé « AGPL ou commercial » ; la licence de ses modèles de mise en page en
  2.x reste à lire.
- Installés aussi : `fpdf2`, `weasyprint` 69.0, `pdf2docx`, `pdf2image` (repli de `pdf_pages`
  seulement, poppler absent : repli inopérant), `pdfplumber` (aucun import), `pypdfium2` (par
  docTR), `playwright` 1.61 et ses Chromium, `easyocr` (venv_win seulement, inemployé : c'est de
  l'OCR, pas du PDF). Absents : `pymupdf4llm`, `pypdf`, `pikepdf`, `reportlab`, `docling`,
  `marker`, `pdf_oxide`, Typst ; ni LibreOffice, ni poppler, ni qpdf/ghostscript sous WSL ;
  `pandoc` 3.1.3 et `xelatex` présents.
- ⚠ `venv_win` porte un paquet **`fitz` 0.0.1.dev2** sans rapport avec PyMuPDF, qui partage son nom
  d'import : un `import fitz` peut y charger le mauvais module. `import pymupdf` l'évite.
- **Six moteurs produisent du PDF** : pandoc + xelatex (converter), Chromium par Playwright (brique
  `common/utils/html_render.py` — HTML → PDF préféré, `:102`, et export d'une page de WAMA,
  `common/services/page_pdf.py:159`), WeasyPrint (repli de la même brique, `:166-182` : installé
  ET utilisé, en repli seulement), fpdf2 (exports « PDF » du Reader, du Describer et du
  Transcriber, `common/utils/document_export.py`), PIL (image → PDF, `converter/backends/
  image_backend.py:181`) et PyMuPDF (assemblage, réécriture). Le compte de pages a sa brique
  (`pdf_pages.pdf_page_count`) ; `filemanager/views.py:1775` l'atteint encore par
  `reader.tasks._count_pdf_pages`, qui y délègue.

**PDF → Markdown et Markdown → PDF : existent-ils ?** (question de Fabien, mesuré le 2026-12-07)
- **PDF → Markdown : oui, mais À PLAT.** Le converter écrit « `## Page N` » puis le texte de la
  page (`converter/backends/document_backend.py:72-85`) ; le Reader garde le texte natif d'un PDF
  numérique (`reader/tasks.py:74-101`) et n'envoie à l'OCR que les pages scannées. Ni titres, ni
  listes, ni tableaux ne sont reconstruits depuis la couche texte — seuls les modèles d'OCR, sur
  des images de pages, rendent un Markdown structuré.
- **Markdown → PDF : oui, par deux chemins qui ne rendent pas la même chose.** Le converter passe
  par pandoc + xelatex (`document_backend.py:182-190`, `--sandbox`) : la structure est gardée.
  Le bouton « PDF » du Reader, du Describer et du Transcriber passe par fpdf2 APRÈS avoir retiré
  le Markdown (`document_export.py:452-484`, `strip_markdown` `:42`) : le document sort sans
  titres ni tableaux. Deux chemins pour une capacité — l'écart à résorber, quelle que soit la
  librairie retenue.
- Le Writer (`writer_01`) rend un fond Markdown puis un HTML autonome
  (`wama/writer_01/function_specs.py:17-31`) : aucune sortie PDF propre, mais la brique
  HTML → PDF existe déjà.

**Candidats externes** (lus le 2026-12-07 sur GitHub et PyPI ; vitesses et scores = ceux des
AUTEURS, jamais une mesure WAMA) :

| outil | licence | ce qu'il fait | remarque pour WAMA |
|---|---|---|---|
| **WeasyPrint** 70.0 (69.0 installé) | BSD-3 | HTML + CSS (dont CSS Paged Media) → PDF, variantes PDF/A, PDF/UA, PDF/X (`site-packages/weasyprint/pdf/__init__.py:23`) | DÉJÀ en place, en repli de Chromium ; ne lit ni n'édite un PDF |
| **pdf_oxide** 0.3.78 | MIT ou Apache-2.0 | cœur Rust : texte, mots, tableaux, images, Markdown et HTML par page, formulaires, annotations, signets, fusion, création | version < 1.0, créé en 2025 ; « alternative à PyMuPDF sans AGPL » — l'AGPL n'est pas une contrainte ici ; aucune réécriture d'un passage dans son cadre annoncée |
| **PyMuPDF 2.2** | AGPL ou commercial | `to_markdown()` intégré (ex-pymupdf4llm), mise en page par modèle sur CPU | montée de version majeure depuis 1.27 ; licence des modèles à lire |
| **docling** 2.156 | MIT (code) | PDF/Office → Markdown/JSON structuré, modèles de mise en page et de tableaux | chaîne de MODÈLES (poids à installer par la route) |
| **marker-pdf** 2.2.1 | Apache-2.0 (code), poids OpenRAIL-M modifiée | PDF → Markdown/JSON, OCR et mise en page | poids restreints en usage commercial |
| **MinerU** 4.3 | Apache-2.0 + conditions additionnelles | PDF/Office → Markdown/JSON, plusieurs niveaux de modèles | licence propre à lire |
| **pypdf** 7.3 / **pikepdf** 10.18 | BSD-3 / MPL-2.0 | fusion, découpe, formulaires, chiffrement / réparation, réécriture structurelle, métadonnées XMP | recouvrent ce que PyMuPDF fait déjà |
| **pdfplumber** 0.11 / **pypdfium2** 5.15 | MIT / BSD-3 + Apache-2.0 | caractères, rectangles, tableaux / rendu PDFium | installés, pdfplumber sans usage |
| **Typst** (binding `typst` 0.15) | Apache-2.0 | composition typographique par balisage → PDF, sans LaTeX | nouveau langage de gabarit |
| **Paged.js** | MIT | CSS Paged Media dans Chromium | complète le moteur déjà préféré |

**Avis du concile du 2026-12-07** (forme `review`, sous le compte de Fabien ; quatre avis sur
quatre modèles distants — Albert deepseek-v4-flash et gemma-4-31b, ILaaS qwen-3.8-27b et
gemma-4-31b — arbitre Albert gpt-oss-120b, qui n'a pas siégé ; 198 s ; un relecteur a rendu un
classement vide). Dossier : la cartographie ci-dessus, options A (consolider sur PyMuPDF),
B (A + WeasyPrint moteur principal), C (pdf_oxide), D (docling ou marker), E (Typst).
- **Accord des quatre** : **A** pour lire, PDF → Markdown et éditer. pdf_oxide écarté pour
  l'instant (< 1.0, vitesse mesurée par son auteur, aucune réécriture dans le cadre, et
  l'argument « sans AGPL » ne joue pas pour un dépôt AGPL) ; docling, marker et MinerU écartés
  (chaînes de modèles, donc le sujet de l'OCR, et licences de poids restreintes pour deux
  d'entre eux) ; Typst écarté (un langage de composition de plus). L'édition du Writer =
  `document_text.write_replacements` en troisième consommateur. **fpdf2 à retirer des exports**
  au profit de Markdown → HTML → `html_render` (il détruit le Markdown, F5b). PDF → Markdown
  structuré par PyMuPDF 2.x `to_markdown()`, après mesure.
- **Désaccord** — le moteur de Markdown → PDF : WeasyPrint principal et Chromium pour les seules
  pages à JavaScript (deux avis, dont le mieux classé en relecture, et l'arbitre) contre Chromium
  seul, comme aujourd'hui (deux avis). Et le sort de pandoc + xelatex pour la sortie PDF du
  converter : à ramener au même chemin (trois avis) ou à garder.
- **Le point que tous relèvent** : `pymupdf-layout` 1.27 est sous licence non commerciale (F3).
  Deux avis présentent la montée à PyMuPDF 2.x comme le correctif de licence ; l'arbitre l'écrit
  comme acquis (« modèles sous AGPL ») — **ce n'est PAS établi** : la licence des modèles de
  mise en page en 2.x reste à lire.
- **Relu après le concile, confronté au code** (*l'unanimité n'est pas une mesure*) :
  - ✗ « retirer pypdfium2 » (deux avis, l'arbitre) : c'est une dépendance de docTR, pas une
    lecture de WAMA — le relecteur critique l'avait dit ;
  - ✗ « retirer pdf2docx » (un avis) : c'est le seul chemin PDF → DOCX qui garde la mise en page
    (`document_backend.py:88-107`) ;
  - ✗ « retirer pandoc » (un avis, l'arbitre) : pandoc sert toutes les conversions de documents
    du converter (docx, odt, epub, rtf, tex…), pas seulement le PDF ; seule sa sortie PDF par
    xelatex est en question ;
  - ✗ « créer `pdf_reader` / `pdf_writer` » (l'arbitre) : les briques existent déjà —
    `document_text`, `pdf_pages`, `html_render` ; en écrire de nouvelles ferait le second
    chemin que la décision prétend éviter ;
  - ✓ pdfplumber : aucun import dans `wama/`, `wama_data/`, `wama_lab/` (grep du 2026-12-07),
    donc retirable par la route ; pdf2image : repli inopérant de `pdf_pages`.
- **Mesures demandées avant de trancher** : `to_markdown()` de PyMuPDF 2.x contre l'extraction
  actuelle sur des PDF réels (titres, colonnes, tableaux) ; `find_tables` ; WeasyPrint contre
  Chromium sur le HTML du Writer ; non-régression de `document_text` (caviardage,
  `insert_htmlbox`, OCR à positions) après la montée 2.x.

**Décisions de Fabien attendues** : (a) la licence de `pymupdf-layout` 1.27 (garder, retirer,
ou monter à PyMuPDF 2.x après lecture de sa licence) ; (b) monter PyMuPDF 1.27 → 2.x (majeure,
les deux venvs, par la route) ; (c) le moteur de Markdown → PDF (WeasyPrint principal ou Chromium
seul) et le sort de la sortie PDF par xelatex ; (d) retirer fpdf2 des exports ; (e) retirer
pdfplumber et pdf2image par la route ; (f) pdf_oxide à revoir à sa 1.0, contre une mesure WAMA.

**Décisions de Fabien du 2026-12-08** :
- (b) **accord pour monter PyMuPDF** — c'est la PREMIÈRE marche de la rationalisation. ⚠ La 1.27
  avait été FIGÉE exprès le 2026-11-10 (`4828335d7`, plus haut : « sa 2.0 dépend d'`onnxruntime` »,
  qui masquerait `onnxruntime-gpu`, patch n° 10 d'`AGENTS.md`) : la montée passe par la route avec
  les dépendances tenues (`no_deps`, comme `pymupdf-layout`), puis les mesures ci-dessus.
- (d) précisé : il s'agit des exports de TEXTE des cards (« PDF » au téléchargement du Reader, du
  Describer et du Transcriber, `document_export.generate_*_pdf`, fpdf2, qui retire le Markdown) —
  PAS de l'export des présentations HTML, qui passe par Chromium (`page_pdf.py`) et rend bien.
- **Rationaliser sans régression, ni perte, ni casse** ; aucune librairie n'est la meilleure
  partout : on garde deux ou trois librairies, chacune à son meilleur usage MESURÉ, plutôt qu'une
  seule qui aurait des limites selon le cas.
- **Ordre** : les restes en cours (lectures, fusion, analyse) d'abord ; le chantier PDF ensuite.

**Plan proposé, par marches** (chacune une décision de Fabien) :
1. **Le commun d'abord** : les deux briques existantes — `pdf_pages` (pages, images, assemblage)
   et `document_text` (texte, passages, mise en page, réécriture) — portent LA lecture PDF ; elles
   gagnent ce qui manque (tableaux `find_tables`, sommaire `get_toc`) au lieu d'une brique neuve.
   Aucune librairie neuve.
2. **PDF → fond du Writer** : un PDF en entrée devient un fond STRUCTURÉ (sections depuis la mise
   en page et le sommaire, tableaux gardés) — le Writer sait déjà travailler un fond par sections
   (`document_sections`).
3. **Éditer un PDF sur place** : quand la forme d'origine doit rester, c'est
   `document_text.write_replacements` — DÉJÀ construit et éprouvé par l'Anonymizer et le
   Translator — que le Writer appelle (un troisième consommateur, pas un second chemin) ; remettre
   en forme quand elle doit changer (le process `layout` existant, puis une sortie PDF).
4. **Génération par section** : un process déclaré qui écrit UNE section par prompt, tiré par le
   sélecteur commun (locaux et distants, curseur rapide/qualité) — l'« étape 2 » du 2026-10-13
   ci-dessus, jamais construite.
5. **Formats** : sortie PDF par la brique HTML → PDF existante (`html_render` : Chromium, puis
   WeasyPrint en repli — à garder telle quelle ou à inverser, cf. l'avis du concile ci-dessous),
   puis docx / tex / pptx par pandoc (étape 4) ; entrées docx et md.

#### Décisions ouvertes

- ~~**D1 — Nom**~~ ✅ **TRANCHÉ le 2026-10-01 (Fabien) : `Writer`.** « Editor » était trop large (un
  futur éditeur vidéo ou audio) ; *Writer* suit la famille des apps en -er et fait la paire avec
  **Reader** (lire / écrire des documents). Le §21 garde « Editor » dans son récit daté.
- **D2 — Moteur de diapositives** à vendoriser (reveal.js ou autre) — licence, hors-ligne.
- **D3 — Figer un rendu** de section : comment, et que devient-il quand le fond change ?
- **D4 — Envoyer une CARD, pas un fichier** : l'app a besoin du contexte de la card (réglages,
  modèle, résultats, provenance — `to_dict()`), pas seulement de ses fichiers ; ce que transporte
  aujourd'hui `common/services/send_to.py` est **à mesurer**, non lu le 30/09.
- ~~**D5 — Séquencement**~~ ✅ **TRANCHÉ le 2026-09-30 (Fabien)** : *« ce que je veux, c'est
  qu'on complète la route en priorité. L'app n'est pas urgente du tout. Je veux éprouver la route
  de construction avec des LLM locaux comme qwen3.8 ou souverains comme gpt-oss (Albert). Je ne
  veux pas une construction par Claude. Mais si pour y arriver tu dois partir d'un manifeste que
  tu écris à la main, ok. »* Donc :
  - **l'Editor est le CAS D'ÉPREUVE de la route** « app de zéro » (`WAMA_APP_GENERATION_ROUTE.md
    §10.3`, cible actée jadis sur le Translator) — pas une app à livrer vite ;
  - **la construction est faite par les rôles de WAMA** (`wama-dev-ai`, modèles locaux ou
    souverains), jamais écrite par Claude ; seul le **manifeste `app` de départ** peut être écrit à
    la main (c'est le trou unique de `ROUTE §10.5`) ;
  - **la marche 8a part d'abord**, seule — premier jet livré le jour même
    (`WAMA_COLLABORATION.md §7.2`), capturé en service sur le Transcriber.


---

## 22. **Profils de réglages** — généraliser le mécanisme du converter à toutes les apps

> Décision Fabien du 2026-09-01, en réponse à la question « faut-il retirer la colonne
> `ConversionJob.profile` ? ». **Non : c'est l'inverse.** Le profil n'est pas un résidu,
> c'est une fonctionnalité à ÉTENDRE — « un utilisateur enregistre un profil de réglage
> pour le réappliquer ailleurs ».

### 22.1 L'existant (mesuré le 2026-09-01)

Le **converter est la seule app** à avoir des profils nommés : modèle `ConversionProfile`
(nom, description, `media_type`, `output_format`, `options`), 3 routes
(`profile_list`/`profile_save`/`profile_delete`) et l'UI dans son volet. Les 9 autres apps
n'ont rien d'équivalent — un utilisateur qui a trouvé ses bons réglages ne peut pas les
nommer ni les rejouer.

⚠ Deux limites de l'implémentation actuelle, à ne pas reproduire en généralisant :
- la colonne `ConversionJob.profile` (FK) n'est **jamais écrite ni lue** — un job ne se
  souvient pas du profil qui l'a produit. À **câbler** en même temps (une ligne au dépôt),
  pas à supprimer ;
- le profil s'applique **côté client** (le JS remplit les champs du volet), donc il n'existe
  aucune trace serveur de « ce job vient du profil X ».

### 22.2 Ce que la généralisation exige

1. **Un modèle COMMUN** (`common/`), pas un `<App>Profile` par app : un profil = `{app,
   user, nom, description, valeurs}` où `valeurs` est validé par le SCHÉMA de l'app
   (`params.py`) — même source que la modale, le volet et les défauts. Une app n'écrit rien.
2. **Les gestes** (enregistrer / appliquer / supprimer / renommer) sont les mêmes partout →
   briques communes + endpoints conventionnels, comme la famille `batch_*`.
3. **Portée** : un profil doit pouvoir être rejoué sur une AUTRE app quand les params se
   recouvrent (le format de sortie, la qualité…) — à trancher : profil par app (simple) ou
   profil transverse filtré par le schéma cible (plus riche, plus ambigu).
4. Le job garde une **trace** du profil appliqué (la colonne existante, enfin câblée).

### 22.3 🔴 Le vrai obstacle : l'UI/UX, pas la technique (point Fabien)

*« On empile des champs, il faudra trouver une façon de présenter ça sans surcharger l'UI. »*
Ajouter un sélecteur de profil + enregistrer/supprimer sur 10 apps, dans une modale et un
volet qui portent déjà 5 à 19 champs, sature l'écran.

**Piste déjà posée, à réutiliser** : les **sections `entrée / réglages / sortie`** actées
pour les paramètres (modale ET inspecteur), miroir des sections d'INFOS de la card v3
(`CARD_DESIGN §11`). Le profil devient alors une **ligne d'en-tête de la section RÉGLAGES**
(« Profil : ⟨aucun⟩ ▾ · 💾 »), pas un bloc de plus : il qualifie la section qu'il pilote.
À dessiner avec la maquette v4 (`CARD_DESIGN §11.10`), pas à improviser app par app.

### 22.4 Séquencement

APRÈS le portage du monde Médias (le mécanisme se déclare au schéma — donc après que les 10
apps aient un schéma homogène et des réglages en colonnes, cf. §22.2 point 1).

### 22.5 ⏳ Profils de réglages — ils se gèrent DANS L'APPLICATION, comme au converter

> Demande de Fabien (2026-09-26) : des profils d'usage pour le transcriber (entretien, réunion,
> sous-titrage), *« alignés sur la notion de profils systèmes et utilisateurs pour ne pas ajouter
> un nouveau chemin de profil »*, puis *« le converter a des profils système mais on ne les a pas
> identifiés comme tel »* et *« on ne réinvente rien, on porte au commun et on fait adopter »*.
> Le même jour, la première construction a été retirée et le chantier renvoyé en session dédiée.

⚠ **CORRECTION (2026-09-27, Fabien)** — cette section disait jusqu'ici « PLAN ALIGNÉ : les
profils vivent dans la MÉDIATHÈQUE » (`SystemAsset` / `UserAsset`, une nature `settings_profile`)
et l'attribuait à une décision de Fabien. **Il ne l'a jamais prise, et la récuse** : *« je ne
pense pas que ce soit une bonne idée de mettre les réglages dans la médiathèque… Les profils de
réglages se gèrent directement dans l'application. On l'a déjà mis en place dans le
converteur. »* L'orientation médiathèque venait d'une INTENTION de juillet
(`WAMA_APP_CONVENTIONS §2bis.3`, spec migrée d'un audit, jamais implémentée) promue en décision
par l'agent qui rédigeait. *Une intention citée n'est pas une décision ; l'attribuer à quelqu'un
sans sa phrase, c'est l'inventer.*

**La cible** : le mécanisme de profils du converter — gérés dans l'app, depuis sa modale
(`profile_list` / `profile_save` / `profile_delete`, `wama/converter/views.py:760` / `:783` / `:830` ; modèle
`ConversionProfile` : utilisateur, nom, contexte `media_type`, valeurs `options` en JSON,
`wama/converter/models.py:7`) — se **porte au commun** et s'adopte app par app. Les profils
SYSTÈME restent déclarés dans le code de l'app (au converter : ses préréglages de qualité, cf.
ci-dessous).
✅ **Décidé le 2026-12-05 (Fabien)** : un profil de réglages ne porte PAS la disposition de la page. *« On ne peut
pas mélanger des presets de formats de sortie, de conversion et des presets de templates »* — l'interface d'une
app (ses briques, ses onglets, ses volets) est un second objet, choisi ailleurs, et DANS cette interface on change
de profil de réglages (`WAMA_VOLETS §3-ter`, préréglages de page). Précisé le soir même : un troisième objet, les
**surcouches** (ce qu'une brique d'image ou de vidéo dessine par-dessus le média, jamais dans le résultat), *« Il y
a les réglages, les calques d'overlay et les interfaces d'applications. »* — nommées « surcouches » le même soir
(Fabien : « Ok pour calque et surcouche ») : un **calque** entre dans le fichier exporté (une card d'une
composition), une **surcouche** jamais (`WAMA_VOLETS §3-ter`).

**Ce qui a été construit puis RETIRÉ le 2026-09-26.** Un modèle commun `SettingsProfile`
(système en code, utilisateur en base) avec une fabrique de vues, adopté par le converter et le
transcriber, testé — retiré avant tout commit (table vide, appliquée puis défaite sur la base
live). Le motif invoqué, « un second registre d'instances à côté de la médiathèque », tombe avec
la correction ci-dessus : cette construction était **dans la bonne direction**, et c'est elle
que le chantier reprendra.

**Ce qui est acquis (constats, à reprendre tels quels)** :
- **Les préréglages de qualité du converter SONT ses profils système** (`quality_presets`,
  web/balanced/max par type de média) — le §23.2quater le disait (« un preset = un profil GÉNÉRAL
  commun à tous »), sans que le code les nomme ainsi. Un profil système converter se déclare
  comme une **position du curseur** `quality_intent` (le réglage déclaré au schéma), que le
  serveur étale déjà en réglages d'encodage (`_quality_spread`) ; déclarer `quality_preset`,
  `preset` ou `optimize` n'est pas possible : le schéma ne les porte pas (relevé par la garde
  ci-dessous à sa première exécution).
- ~~⚠ **Constat converter, non corrigé** : les préréglages audio écrivent `audio_bitrate` `160k` et
  `224k`, que le select du schéma ne propose pas (128/192/256/320) — la modale affiche « Auto » sur
  une valeur réellement posée.~~ ✅ **Corrigé le 2026-11-25** (décision de Fabien : ajouter les
  débits manquants) : 160k et 224k aux choix, et une valeur INTERPOLÉE entre deux positions du
  curseur (187k…) prend le choix le plus proche, lu au schéma (`quality_presets._on_schema_choices`).
  La garde à reprendre ci-dessous est posée pour le converter
  (`test_every_notch_of_the_slider_lands_on_a_choice_of_the_schema`, chaque cran de 0 à 100).
- `ConversionProfile` : **0 ligne** en base live (mesuré le 2026-09-26), aucun `ConversionJob`
  ne pointe un profil — la migration de données est gratuite.
- **Garde à reprendre** : pour toute app qui déclare des profils système, chaque valeur doit être
  un réglage que SON schéma déclare, et une valeur de ses choix.
- Le geste client : une ligne « Profil ▾ · 💾 · 🗑 » en tête de la section Réglages (§22.3),
  greffée par `WamaParams.settingsModal` — profils système puis « mes profils » (et partagés) ;
  choisir écrit dans le formulaire, Enregistrer écrit sur l'élément (§23.2quater).
- ⏳ **Un profil nomme une CATÉGORIE d'entrée** (Fabien, 2026-10-28) : « Entretien », « Réunion »,
  « Sous-titrage » disent aussi la population où les modèles se comparent — à décider avec le
  chantier de la catégorie (`WAMA_QUALITE §4.4`) : le profil POSE la catégorie, ou elle est un
  réglage à part.
- Les trois profils d'usage du transcriber, en réglages qui EXISTENT : *Entretien (verbatim)* —
  pas de prétraitement, filtre de parole `auto`, diarisation, ni résumé ni cohérence ; *Réunion
  (compte rendu)* — diarisation, résumé `meeting`, cohérence ; *Sous-titrage* — filtre de parole
  `on`, sans diarisation, ni résumé ni cohérence.

**Le chantier** (session dédiée) :
1. porter au commun le mécanisme du converter : un modèle de profil utilisateur (app, nom,
   contexte, valeurs du schéma en JSON), la fabrique des trois vues (`profile_list/save/delete`,
   mêmes routes que le converter) ; les profils système déclarés par l'app dans son code ;
2. la ligne cliente « Profil ▾ · 💾 · 🗑 » greffée par `WamaParams.settingsModal` ;
3. le converter l'adopte en gardant le contrat de son JS (migration de `ConversionProfile`
   gratuite : 0 ligne), puis le transcriber avec ses trois profils ; le générateur
   (`views_gen`, bouchons `profile_*` aujourd'hui) émet la fabrique ;
4. restes connus : trace du profil appliqué (§22.2 point 4), le volet (contexte `panel`), la
   politique de cohérence par usage (`TRANSCRIBER_CORRECTION §8.4`) qui n'a pas encore de réglage.

---

## 23. 🔴 Réglages en COLONNES : oui — défauts en BASE : **pas partout** (mesuré 2026-09-01)

> Découvert en préparant l'uniformisation demandée par Fabien (« il faut donc le faire dans
> les modèles Django ? »). **La réponse est OUI pour les colonnes, NON pour les défauts** —
> et l'ignorer tuerait une fonctionnalité en silence.

### 23.1 L'état RÉEL du parc (params de contexte `item`)

| | params | en colonnes | dont `default=` | hors colonne |
|---|---|---|---|---|
| **converter** | 19 | 2 | **0** | **17** |
| **enhancer** | 9 | 5 | 5 | **4** |
| les 8 autres | 4 à 18 | toutes | quasi toutes | 0 |

8 apps sur 10 sont donc **déjà** au standard « un réglage = une colonne, avec son défaut » —
Django pose les valeurs à la création, sans aucune cascade. Les seuls déviants sont le
**converter** (17) et l'**enhancer** (4). *(La mesure « 4 apps » d'abord annoncée comptait
les JSONField ; or ceux de transcriber/anonymizer/imager portent des RÉSULTATS — segments,
classes floutées, images générées — pas des réglages. Compter le conteneur ne dit rien de
ce qu'on y range.)*

### 23.2 ⚠ Pourquoi le converter ne doit PAS recevoir de défauts en base

Le converter a une couche que les autres n'ont pas : les **préréglages de qualité**
(`utils/quality_presets.py`) — `web`/`balanced`/`max` posent `quality` 80/90/98 (image),
`video_quality` 23/20/16, `audio_bitrate` 160k/224k/320k. Et l'arbitrage est :

```python
merged = dict(defaults_du_preset)
merged.update(base_options)      # ← une option EXPLICITE écrase le preset
```

Donc le preset ne s'applique **que sur ce que l'utilisateur n'a pas réglé**. Poser
`default=85` sur une colonne `quality` rendrait TOUS les jobs explicites → **les trois
préréglages cesseraient d'agir, sans erreur ni message**. Même effet pour `video_quality`
et `audio_bitrate`.

**La forme juste** : colonnes **NULLABLES** (`NULL` = « non réglé, le preset décide »), et
les défauts restent au **SCHÉMA** — ils y servent l'AFFICHAGE (ce que la modale propose),
pas la donnée. *Une couche qui arbitre a besoin de distinguer « absent » de « posé » ; un
default en base détruit cette distinction.*

**Corollaire pour la cascade générée** (`param_schema.applicable_defaults`, livrée le
31/08) : elle pose les défauts du schéma sur l'élément naissant. C'est juste pour une app
SANS couche d'arbitrage ; **la porter au converter tuerait ses presets de la même façon**.
À conditionner explicitement le jour du portage.

### 23.2bis ⚠ RETOURNEMENT (question de Fabien, 2026-09-01) — le converter est le seul CONFORME

> *« Disons qu'on ait des paramètres par défaut, l'utilisateur applique un preset, les
> paramètres sont surchargés par le preset. Ça ne règle pas le problème ? »*

**La cascade proposée est la bonne** — et c'est la formulation juste du besoin :

```
défauts (schéma)  <  preset choisi  <  réglages EXPLICITES de l'utilisateur
```

Mais elle exige une chose que le §23.2 n'avait pas nommée : **savoir ce qui est explicite**.
Un preset ne peut agir que sur ce que l'utilisateur n'a PAS réglé — encore faut-il pouvoir
les distinguer. Mesure du 2026-09-01, défauts en colonne des 8 apps « conformes » :

| app | défauts neutres (0/''/False) | défauts **significatifs** | exemples |
|---|---|---|---|
| anonymizer | 1 | **15** | `blur_ratio=25`, `detection_threshold=0.25` |
| imager | 2 | **10** | `guidance_scale=7.5`, `num_images=1` |
| synthesizer | 0 | **7** | `language='fr'`, `pitch=1.0` |
| composer | 0 | **4** | `duration=10.0`, `model='musicgen-small'` |
| reader · describer · transcriber · avatarizer | 1-4 | **3** chacune | `max_length=500`, `output_format=TXT` |

**Conséquence, contre-intuitive et importante** : dans ces 8 apps, la valeur en base (500,
7.5, `'fr'`) est **indiscernable** d'un choix délibéré de l'utilisateur. Le jour où on leur
généralise les profils/presets (§22), **leur preset ne pourra agir sur AUCUN de ces champs**
— exactement le défaut que le §23.2 décrivait pour le converter… sauf que le converter, lui,
ne stocke QUE l'explicite (son JSON `options` ne contient rien d'autre). **C'est pour cette
raison que ses presets fonctionnent, et il est donc le seul déjà conforme au besoin.**

**La forme cible n'est donc pas une exception du converter, c'est le STANDARD** :
- la **base** ne porte que ce que l'utilisateur a POSÉ (vide/NULL = « rien posé ») ;
- les **défauts** vivent au **schéma** (une seule déclaration, qui sert l'affichage ET la
  valeur effective) ;
- le **preset** s'insère entre les deux, et peut enfin agir.

**Brique commune à écrire** — `effective_settings(item, schema, preset=None)` : défauts du
schéma ← preset ← valeurs posées. Elle remplace trois couches qui font aujourd'hui le même
travail chacune dans son coin : `converter/utils/quality_presets.resolve_options`, les
défauts en dur des backends (`options.get('gif_fps', 12)`) et `param_schema.applicable_defaults`.
✅ *Écrite (relevé du 2026-10-31)* : `param_schema.effective_settings(schema, posees, preset,
contexte)` (`param_schema.py:685`), lue par `converter/tasks.py:144` et par les tâches générées —
la signature diffère de celle prévue ici (le schéma et les valeurs posées, pas l'élément).

**Séquencement** : le converter d'abord (portage en cours — colonnes nullables, défauts au
schéma) ; les 8 autres **avec** la généralisation des profils (§22), pas avant — leur
comportement actuel est juste tant qu'aucun preset ne s'y applique. ⚠ Ne PAS le faire à
l'occasion d'un autre chantier : déplacer un défaut de la base au schéma change ce que les
tâches lisent, et se valide app par app.

### 23.2ter ⚠ Conflit RÉVÉLÉ par le portage (2026-09-01, à trancher avec Fabien)

La cascade GÉNÉRÉE du dépôt (`_reglages_du_depot`) **stocke** les défauts applicables du
schéma sur l'élément naissant — c'est ce que Fabien a demandé le 31/08 (« les chips de la
section RÉGLAGES ne doivent pas être vides »). Or le §23.2bis établit que **stocker un
défaut le rend indiscernable d'un choix** : sur un job ainsi créé (`quality=85` posé en
base), le préréglage de qualité ne pourra plus agir. Les deux exigences sont légitimes et
se contredisent sur UN point : *où* vivent les défauts affichés.

La sortie propre existe déjà : les chips et le volet peuvent afficher les valeurs
EFFECTIVES (`effective_settings` — défauts ← preset ← posé) sans les stocker. C'est un
changement du générateur (affichage calculé au lieu de valeurs posées à la création), pas
une ligne. **En attendant : le bac à sable stocke les défauts (sans conséquence — sa tâche
est un stub, aucun preset n'y agit), l'app réelle ne les stocke pas.** À trancher avant la
marche B (le jour où la tâche générée convertit vraiment).

### 23.2quater ✅ TRANCHÉ (Fabien, 02/09) — le MODÈLE ÉVÉNEMENTIEL remplace la cascade au lancement

> Ce paragraphe REMPLACE la doctrine des §23.2bis/ter : le « retournement » du 01/09 (ne
> stocker que l'explicite pour que le preset puisse arbitrer au lancement) est CADUC — non
> parce qu'il était faux, mais parce que le modèle qui le rendait nécessaire a changé.

**Le modèle : le dernier geste écrit ; les gestes globaux écrasent.**
- **Création** → l'élément naît COMPLET : les défauts applicables du schéma sont ÉCRITS en
  base (chips pleines dès la naissance — la demande du 31/08 et les presets enfin réconciliés) ;
- **Preset** = un profil GÉNÉRAL commun à tous (un profil = propre à l'utilisateur) : le
  choisir ÉCRIT ses valeurs dans les colonnes AU CLIC — l'utilisateur VOIT l'effet réel,
  le retouche à la volée, l'enregistre en profil s'il veut. La colonne `quality_preset`
  n'est plus qu'une TRACE ; **la tâche lit les colonnes, point** ;
- **Reset « ↺ Par défaut »** (brique commune `WamaParams.applyDefaults`) : remplit le
  FORMULAIRE des défauts — c'est Enregistrer/Appliquer qui écrit (l'utilisateur voit avant
  d'écraser) ; il remet TOUT à plat, réglages individuels compris ;
- **Lot** : mêmes règles sur les filles — un geste global du lot écrase toutes les filles,
  un réglage fait sur une fille individuelle survit jusqu'au prochain geste global.

**Livré le 02/09 (converter, mesuré au navigateur)** : naissance complète · preset au clic
(update/batch_update/quick_convert étalent `preset_values`) · `api_presets` (la table
SERVIE — l'effet réel du preset s'affiche dans la modale rapide du Filemanager, décision
Fabien : montrer l'effet sans devenir un formulaire) · 💾 « enregistrer comme profil » au
VOLET (il n'existait que dans la modale d'item) · type de média POSABLE À LA MAIN au volet
(composer un profil « à froid » exigeait un fichier) · « ↺ Par défaut » dans les modales
item ET lot · tests des presets recalés au nouveau modèle.

**Restes** : readMainPanelOptions lit aussi les champs MASQUÉS (un profil image embarque
gif_fps/gif_width inertes — mineur, à filtrer par visibilité) · l'étalement du preset au
clic côté GÉNÉRÉ s'émet avec la marche B · le reset des AUTRES apps (synthesizer a le sien,
maison, volet seul) converge sur la brique avec la généralisation des profils (§22).
↳ *Relevé du 2026-11-10* : le synthesizer passe par `WamaParams.applyDefaults`.

### 23.3 Ce qui reste à trancher

- ✅ *(relevé du 2026-11-10 : colonnes en place, `wama/converter/models.py:105-122`, jumelle comprise ; enhancer aussi)* **converter** : 17 réglages → colonnes NULLABLES + migration des valeurs de `options`
  (properties `options`/`cross_app_options` reconstruites depuis les colonnes, pour que les
  ~8 lecteurs actuels — `resolve_options`, backends, `cross_app`, `gear_data`, chips —
  continuent sans modification) ; **enhancer** : ses 4, même forme.
- **enhancer + anonymizer** : seules apps sans `user_settings` commun (table `UserSettings`
  maison) — à porter ou à assumer comme variante déclarée.
  ✅ **Soldé** — la brique est durable depuis le 2026-09-15 (`UserAppSetting`, 2ᵉ issue
  ci-dessous) ; l'anonymizer y est passé le 2026-09-27, l'**enhancer le 2026-09-29** : sa table
  n'était en fait jamais ÉCRITE (7 lignes, toutes aux défauts du modèle — aucun choix perdu), et
  le modèle, le débruitage et le blend du volet ne partaient qu'avec « Tout démarrer ». Le dépôt
  les poste désormais, l'élément naît complet et le volet est mémorisé
  (`read_panel_settings` / `save_panel_settings`). Table à retirer après rechargement
  (`REMOVAL_LEDGER R83`).
- Validation par **régénération de `converter_01`** (la facette `data` porte alors les
  colonnes, le modèle généré les a).

#### 23.3bis CARTOGRAPHIE des réglages — mesurée en base le 2026-09-09 (demande de Fabien)

> Écrite parce que la question « porter enhancer + anonymizer ? » ci-dessus s'est discutée
> **quatre échanges durant sur un malentendu de vocabulaire** : « réglages utilisateur »
> désigne QUATRE choses dans WAMA, et une seule est concernée. Fabien : « les réglages
> utilisateurs sont persistés dans les cards. De quels réglages parles-tu ? » — il avait
> raison, et la carte manquait.

| couche | où | durabilité | mesure du 09/09 |
|---|---|---|---|
| **réglages d'un ÉLÉMENT** | colonnes SQL de la table de l'app | **durable** | le plus ancien transcript (20/11/2025) porte ses 7 réglages ; converter 20 ; synthesizer garde modèle et voix depuis 12/2025 |
| **préférences d'INTERFACE** | `accounts.UserProfile` | **durable** | 14 lignes, 23 champs (langue, unités, disposition, niveaux RAG) |
| **profils NOMMÉS** | `ConversionProfile`, `AnalysisProfile` | **durable** | converter 0, cam_analyzer 4 |
| **PRÉ-REMPLISSAGE du prochain dépôt** | `common/utils/user_settings.py` → **cache Redis** | **30 jours glissants** | 430 clés en base 1 ; 60 clés examinées, **0 sans expiration**, ~28,6 j restants ; Redis en instantanés (`appendonly no`) |

**Ce que la 4ᵉ couche porte réellement** (mesuré, `grep` des appels) : converter = le dernier
format de sortie par type de média ; describer et transcriber = quelques défauts de
formulaire. **Aucun réglage de job n'y passe.** C'est un confort, pas une donnée de travail —
d'où l'invisibilité totale du défaut. L'expiration n'a AUCUN rapport avec la rétention des
médias (`UserProfile.media_retention_days`, illimitée par défaut) : elle vient d'une ligne de
juillet, justifiée par analogie avec la durée de l'historique du transcriber.

**Conséquence pour la décision ci-dessus** : l'anonymizer (15 lignes) et l'enhancer (7 lignes)
sont les seuls dont le PRÉ-REMPLISSAGE est durable. Les porter tels quels le rendrait
périssable — on alignerait vers le régime le moins bon. Trois issues, au choix de Fabien :
aligner malgré tout (homogène, sans risque pour les jobs) · **rendre la brique durable
d'abord** (un modèle commun `{user, app, nom, valeur JSON}`, unicité sur les trois premiers,
mêmes signatures publiques donc zéro ligne changée dans les 11 apps, cache conservé en lecture
devant, 430 clés recopiées) · ne rien faire (variante assumée, ce que la ligne ci-dessus
autorise déjà). ✅ **TRANCHÉ par Fabien le 2026-09-15 : la brique devient DURABLE** (« les
réglages de cards sont bien persistés en base par utilisateur, mais les réglages globaux
utilisateur ne le sont pas ») — déclenché par le choix de modèle de l'assistant, qui doit être
une préférence persistante lue par toutes les surfaces (§8d Phase 3). ⚠ Dans tous les cas, la table de l'anonymizer demande un **TRI** : 8 champs
sont des préférences d'affichage (console, aperçu, boîtes, étiquettes) dont le domicile est
`UserProfile`, 8 autres sont du pré-remplissage (floutage, seuil, précision, invite SAM3).
**Précédent utile : l'imager a fait ce portage le 2026-08-11** — sa table a été supprimée par
migration (`0016_delete_usersettings`) au profit de la brique, défauts dérivés du schéma.


### 23.4 Présentation du REDIMENSIONNEMENT (question Fabien, 02/09) — à dessiner avec la card v4

État réel : deux champs px, et le **verrou de proportion existe déjà implicitement**
(`image_backend.py:151-162` — une seule dimension posée → l'autre suit le ratio ; le help le dit
depuis le 02/09, il affichait un « 0 = inchangé » trompeur). Pistes de Fabien, à trancher
en une passe de design (PAS champ par champ) : mode **relatif/absolu** (un % se prête au
SLIDER, des px non — 1 à 8000 px au curseur est imprécis) ; **unités** → renvoi au réglage
du profil utilisateur plutôt que dupliquer ici ; verrou de proportion à EXPLICITER (une
icône 🔗 entre les deux champs qui dit le comportement déjà réel). Concerne aussi
l'enhancer (mêmes gestes). À traiter avec la maquette v4.

### 23.5 Marche B — cadrage ACTÉ (Fabien, 02/09)

- **Étages 1-2 : GO.** ① glu générée (fait) ; ② composition DÉCLARÉE des backends
  EXISTANTS (converter d'abord — manifeste : routage nature→backend, le générateur émet
  la composition) + familles à GABARIT pour les modèles connus.
  ✅ **B1 CLOS le 02/09 au soir, MESURÉ** : `backends/__init__.ROUTES` (contrat commun
  normalisé sur les 5 backends) → manifeste (`processing.backend_routes`) → corps composé
  par `tasks_gen` (import RELATIF AU PAQUET — la jumelle résout SES copies) → **la jumelle
  a CONVERTI un PNG réel en JPEG lisible (SUCCESS, `converter_01/…/output/`)**. Le critère
  de sortie de la chaîne de génération est atteint.
  ✅ **B2 entamé le même soir** : backend Table Transformer (reader) — 1er des « CONNUS »
  de la liste installs, testé SUR LES POIDS RÉELS (6/6) ; restes au commit `0fcd6f3d`
  (câblage `extract_tables`, FastWan, TTS).
- **⚠ Fonctions data ≠ backends (précision de Fabien, retenue)** : le `function_catalog`
  est le catalogue des fonctions DATA (mondes Data/Lab — le floutage peut y être une
  fonction data). Un backend d'app média N'EST PAS une entrée de ce catalogue — la voie
  « backend = fonction du catalogue » un temps envisagée est ÉCARTÉE pour le monde Médias.
  La jonction avec les nouveaux backends (3ᵉ instance) reste le CONTRAT backend commun.
- **Étage 3 (code vraiment nouveau, wama-dev-ai assisté) : EN ATTENTE** — terminer ce qui
  est connu et en place avant de se lancer sur du neuf.
- Préalable à B1 : l'arbitrage **§23.2ter** (défauts affichés vs stockés).

---

## 24. ÉTAT CONSOLIDÉ DES CHANTIERS — relevé **MESURÉ** du 2026-09-10

> **Demande de Fabien (2026-09-10)** : « retrouver tout ce qui est en cours et non terminé,
> consigner où on en est, et évaluer l'avancement par rapport à la vision ».
>
> **Méthode — ce qui distingue ce §24 d'un résumé de docs** : chaque ligne ci-dessous est soit
> une **sortie de commande**, soit une **ligne de code citée**. Aucune n'est recopiée d'un `.md`.
> C'est délibéré : sur les 5 écarts trouvés en le construisant, **5 fois la doc était en retard,
> jamais le code** — dont deux dans la boussole des Horizons, qui se déclare pourtant « fait foi ».
>
> **Ce document ne remplace rien** : `PROJECT_STATUS §REPRISE` garde le récit jour par jour,
> `docs/construction/mondes/WAMA_VISION_COMPLET.md` garde le cap. Le §24 est la **photo transversale** qui manquait.

### 24.1 La plateforme est SAINE — les 8 contrôles, mesurés le 2026-09-10

| contrôle | mesure |
|---|---|
| suite complète (WSL2, `venv_linux`) | **1997 tests, `OK`** — 0 skip (venv_win en skippe 11 : Linux est le plus strict) |
| `check_docs` | 0 cassée / 0 périmée sur 1539 — **0 cible distincte** |
| `manifest_export --check` | corpus **à jour**, 202 manifestes + 1 autoré |
| `manifest_roundtrip --all` | **10/10** apps, fidélité OK |
| `check_templates` | 0 défaut / 152 |
| `check_skills` | 0 défaut franc · 2 candidats `n=1` (13 j) · 1 promu / 14 |
| `migrate --check` | aucune migration en attente |
| `check_app_conformity` | converter **100 %** · describer **100 %** · reader 97 % · enhancer/synthesizer/transcriber 95 % · anonymizer/avatarizer/composer 94 % · imager 92 % |

Registres : **14**. Catalogue de fonctions : **62**. Studio : **10 runners sur 11** (seul
`audio_enhancer` n'en a pas). Mémoire, base réelle : **28 `MemoryItem`** (souvenirs) et
**0 `RagChunk`** (fragments) — ⚠ **deux mécanismes distincts, tous deux implémentés**, et le 0
est l'état NORMAL (voir §24.5-7 : l'entrée au RAG est un geste, pas un balayage).

### 24.2 Les DEUX chantiers actifs — partition à respecter

| # | chantier | instance | fichiers à NE PAS toucher |
|---|---|---|---|
| 1 | portage / card d'entrée v4 / **ajustement des entrées selon les modèles disponibles** | active | `manifests/codegen/*`, `tests_codegen_*`, `filemanager/views.py`, `imager/{views,tests}.py`, `CARD_DESIGN.md`, `wama-subscription.js` |
| 2 | **cam_analyzer** — filtre des garés, D.3, accéléromètre | active | `wama_lab/cam_analyzer/**` |

### 24.3 🔴 CE QUI EST BLOQUÉ SUR UN ARBITRAGE DE FABIEN (rien n'avance sans)

| # | quoi | où | pourquoi c'est bloquant |
|---|---|---|---|
| B1 | ✅ **REFAIT le 2026-09-30** (`parked_off_road`, défaut ON, `features.py:307` ; `166295b1`, 145 → 1 549 garés) — **Le filtre des garés est à REFAIRE** | `§CLÔTURE 09/09` | verdict mesuré : **55 garés reconnus sur 3887 véhicules**, dans une session où la navette est à l'arrêt **77 % du temps**. Le seuil (4 s) est **en dur**, non réglable. Ne PAS le baisser tel quel. ⚠ Le vrai verrou est en AMONT : tant que le placement est à ±20 %, aucun critère d'étalement ne sépare un garé d'un mobile lent |
| B2 | **`fields_from_params`** — « pièce 3 » | `§CLÔTURE 09/09 ①` | une fonction dont les champs dépendent de ses paramètres ne peut pas les déclarer statiquement. La suite naturelle est une capacité sur `FunctionSpec`, **mais `WAMA_APPRENTISSAGE §9` interdit explicitement d'y toucher**. **Bloque toute fonction statistique** — ⚠ *motif corrigé le 12/09 (`db18c113`) : §9 ne bloque pas ; le vrai palier est `produced_fields` projeté au corpus et lu par le diagnostic de chaînage, à décider avec B3* ⏳ |
| B3 | diagnostic de chaînage : **refuser** ou **AVERTIR** ? | `§CLÔTURE 09/09 ②` | `diagnostiquer_chainage()` est écrit, testé (7 gardes), rend 0 refus sur le pipeline réel — et **n'est appelé par personne**. Une ligne dans `launch_graph` suffit. La question est de POLITIQUE, pas de code (~52 refus légitimes ailleurs au catalogue) |
| B4 | **25 souvenirs `dev-ai` validables, non validés** | `§REPRISE 09→10/09` | *(Fabien : « à moi de voir plus tard » — sorti de la file, gardé ici pour mémoire)* |
| B5 | ✅ **Rattrapé le 2026-09-12** (`dd88031d`, `.gitignore:162`) — `.gitignore:31 `build/`` avale `three.module.js` | reporté depuis le 07/09 | **un clone frais n'a pas le cœur du 3D**. Trou de VERSIONNEMENT, pas de test |
| B6 | ✅ fait (`0a2b2fe4` 22/09, `24af7c85` 20/10) — régénérer les **jumelles de bac à sable** | `§REPRISE 06/07-09` | touche leurs tables (migrate zero + recréation) — GO explicite requis |

### 24.4 ⚠ TROIS TROUS MESURÉS CE JOUR, qui n'étaient consignés NULLE PART

**① L'API de l'assistant n'est pas « incomplète par app » — elle est incomplète par VERBE et par MONDE.**
Mesuré (`tool_descriptions()`, 59 outils) : la **triade `add_to`/`start`/`get_status` est
COMPLÈTE, 11 apps sur 11, zéro trou** — `TRIAD_SPECS` la GÉNÈRE (`tool_api.py:4294` ; `tool_descriptions()` `:4883`). *Le relevé
par noms de fonctions donnait l'inverse : `start_describer` n'est écrit nulle part, il est
construit à l'import.* Ce qui manque est ailleurs, et vérifié **par le sens, pas par le préfixe** :

- **verbes absents** : aucun outil ne sait **supprimer**, **annuler**, **dupliquer**, ni **régler**
  un élément, ni **récupérer un résultat produit** comme fichier. L'assistant sait créer, lancer,
  observer — il ne sait pas défaire. *(Les seules occurrences de « télécharger » concernent
  l'entrée d'un fichier dans reader et l'état de téléchargement d'un modèle.)*
- **surfaces transversales absentes** : registres, permissions, rôles, journal, RAG, tests
  nocturnes → **aucun outil** ; la mémoire est en **lecture seule** (`memory_recall` — ni
  écriture, ni approbation) ; le Studio n'a que `list`/`run`/`status` de pipelines.
- ↳ *Relevé du 2026-10-31 (ces deux puces sont la photo du 2026-09-10)* : ont désormais leur
  outil — supprimer (`delete_item`), dupliquer (`duplicate_item`), récupérer un résultat
  (`get_item_result`), écrire en mémoire (`remember_fact`), RAG (`add_file_to_rag`,
  `add_item_to_rag`, `list_my_rag`), registres (`list_registries`), droits (`get_my_access`),
  calendrier (`get_my_calendar`), notifications (`list_my_notifications`), partages
  (`list_my_shares`) — `wama/tool_api.py`. Restent sans outil : annuler, régler (①quater 4 ci-dessous),
  tests nocturnes (①quater 6).
  ↳ *Relevé du 2026-11-10* : arrêter (`stop_item`) et régler (`update_item_settings`) ont leur outil depuis le 2026-11-02 (`0232c9e73`) ; reste sans outil : les tests nocturnes (①quater 6).

⚠ Cela nuance la philosophie §5 d'`AGENTS.md` (« chaque app expose son API à l'assistant IA
(`tool_api.py`) ») : il n'y a pas un `tool_api.py` par app mais **un seul fichier central**
(`wama/tool_api.py`, 3255 lignes).

**🔴 CADRAGE FABIEN (2026-09-10) — les mondes Lab et Data attendent** (trop de chantiers
ouverts). L'API se complète **sur le monde MÉDIA et sur le TRANSVERSAL**, quick wins d'abord.

**① bis — `add_to_*` n'est PAS aligné sur l'import de l'UI. Mesuré, à deux niveaux.**
*(Question de Fabien ; elle porte, parce que le chantier 1 révise CETTE chaîne en ce moment.)*

| niveau | ce que fait l'API | ce que fait l'UI | conséquence |
|---|---|---|---|
| **ce qu'il accepte** | **8 listes d'extensions EN DUR** (`tool_api.py:42-61` et `:679` — `_MEDIA_EXTS`, `_DESCRIBER_EXTS`, `_TRANSCRIBER_EXTS`, `_READER_EXTS`, `_AUDIO_ENHANCER_EXTS`…) | ports **déclarés**, appariement entrée↔modèle | un modèle installé ou un port ajouté **ne change rien** à ce que l'API accepte |
| **comment il copie** | `copy_into_app_input` : **0 appel** dans tout `tool_api.py` ; l'anonymizer recopie le geste à la main (`shutil.copy2` + boucle anti-collision, `:159-170`) | `copy_into_app_input` (`media_paths.py:202`), adopté par les vues d'app | provenance, dédup et contrat `WamaImport` **ne remonteront jamais** à l'assistant |

⭐ **Et la brique déclarative est DÉJÀ dans le fichier** : `inspect_user_file` appelle
`capabilities_for_path()` (`common/utils/intake.py:128`), qui compose les ports depuis les
déclarations. *Un grep étroit sur `input_slots`/`accepts` rend 0 et ferait écrire « l'API ne
consulte pas les ports » — c'est faux : elle le fait, dans UN outil sur 59.* Le geste est donc
un **raccordement**, pas une construction : brancher les `add_to_*` sur ce que `inspect_user_file`
sait déjà lire. ⚠ À faire **après** le chantier 1, ou avec lui — pas contre lui.

✅ **SOLDÉ le 2026-09-28, avec le chantier 1** (étape 1 du plan card v4, demande de Fabien :
*« ajoute l'assistant à l'étape 1 […] autant rendre les choses uniformes »*). Les deux niveaux :
- **ce qu'il accepte** : les listes d'extensions en dur sont RETIRÉES ; les outils lisent le
  catalogue (`accepts_file`, `category_of_path`) — l'anonymizer, le même filtre que sa vue ;
- **comment il copie** : il ne copie plus — `add_to_*` passe par `media_paths.designate`, la
  brique des vues d'upload (`received_inputs`) : un fichier du sas est POINTÉ, avec sa provenance.
- 🔴 **Et un trou de sécurité fermé au passage** : `_resolve_user_path` ne vérifiait que le
  confinement dans `MEDIA_ROOT`, où `users/<autre>/…` se trouve — l'assistant recopiait ou lisait
  (`inspect_user_file`, `look_at_image`) le fichier d'un AUTRE utilisateur. Garde :
  `media_paths.readable_by`. Contrat générique `tests_tool_api_designation` (les outils à
  `file_path` sont trouvés, pas nommés), contre-épreuve 2 mutations / 2 rouges.

**① ter — ce que les TESTS disent qu'il manque** (suggestion de Fabien : les scénarios
utilisateurs guident l'API). `run_nightly_tests --list` catalogue **14 familles de gestes ×
17 apps**. Recoupées avec les 59 outils :

| geste utilisateur (×17 apps) | couvert par l'API ? |
|---|---|
| `import` | ✅ `add_to_*` — mais désaligné (① bis) |
| `processing` / `batch_processing` | ✅ `start_*` + `get_*_status` |
| `batch_import` · `url_import` · `folder_import` · `send_to` | ❌ |
| `settings` · `duplicate_delete` · `clear_all` | ❌ |
| `queue_search` · `queue_dnd` · `inspector_actions` | ❌ |
| `batch_actions` · `batch_extract` | ❌ |

**2 familles couvertes sur 14.** C'est la mesure la plus parlante du trou, et elle ne doit rien
à une opinion : ce sont les gestes que le dépôt teste déjà comme étant ceux de l'utilisateur.
↳ *Relevé du 2026-11-10 (la mesure ci-dessus reste celle du 2026-09-10)* : `settings`, `duplicate_delete`, `clear_all` et `batch_actions` ont désormais leurs outils.

**① quater — ordre proposé (quick wins d'abord, à valider)**

1. ~~**Lectures transversales**~~ — ✅ **FAIT le 2026-09-11**, en deux incréments. **59 → 64
   outils**, **20 gardes** (`common/tests/tests_tool_api_lectures.py`) :
   `list_my_items` + `get_item_detail` (décision `WAMA_MEMORY §9ter`, jalon 12 — suivie telle
   quelle, ses 2 réserves traitées) · `list_registries` (les 14 registres avec leur `nature`) ·
   `get_my_access` (tier, rôles, apps permises **ET refusées** — un assistant qui ignore le
   refus ne peut qu'omettre une app en silence) · `list_my_memories`.
   🔴 **La garde qui compte** : `list_my_memories` n'expose JAMAIS `en_attente=True` — cette
   branche n'est **pas scopée** (`memory/store.py:697` `list_memories`, branche `:729`, staff seulement côté vue) et rendrait
   des souvenirs d'autrui, non approuvés. Le test l'atteste, et **refuse d'être vacueux**
   (il échoue si la file de revue est vide, donc s'il n'exclut rien).
2. ⏸ **`url_import` / `folder_import` / `batch_import`** — les briques existent et sont testées
   par 17 scénarios chacune ; l'API n'en expose aucune. 🔴 **EN ATTENTE, cadrage Fabien du
   2026-09-11** : c'est le périmètre `import / connexion / montage` qu'une instance refond
   (domicile par utilisateur, en vue du chiffrement des dossiers). Ne pas l'ouvrir contre elle.
3. ~~**`preview` d'un job en cours**~~ — ✅ **FAIT le 2026-09-11** : `get_item_preview(app, pk,
   side)` avec `input` / `output` / **`during`**. `sides.has_during` dit qu'un job en cours a
   déjà quelque chose à montrer — « où en est mon job » se répond donc avec la sortie PARTIELLE
   réelle, pas un pourcentage. Réutilise `unified_preview` en entier (mêmes adapters, même
   permission). 🔴 Sa garde : les adapters appellent `build_absolute_uri()`, donc la requête
   synthétique fabrique un FAUX hôte — s'il fuitait, l'assistant proposerait un lien mort
   présenté comme valide. Deux tests, dont un qui ne peut pas être vacueux.
4. ~~**Verbes de cycle**~~ — ✅ **FAIT le 2026-09-11** : `delete_item`, `duplicate_item`,
   `clear_my_queue` (qui REFUSE sans `confirm=true` et compte avant de vider). Ils appellent la
   **vue de l'app** (route lue par `route_variants`), car les `reset_fields`/`clear_fields` sont
   spécifiques — les recopier eût créé une 2ᵉ vérité.
   🔴🔴 **Leur garde n'était portée par RIEN** : transverses par leur NOM, ils échappent à
   `tool_accessible` (app_id → None) **et**, passant par une requête synthétique, à
   `AppAccessMiddleware`. `_refus_app()` est donc écrit dans leur corps, et le test vérifie
   D'ABORD que les deux couches sont inertes — sinon il croirait tester la garde.
   ❌ **`settings` retiré de cette étape** : la route `update` n'existe que sur **2 apps sur 15**
   (converter + jumelle). C'est un trou côté APPS, pas côté API — rien construit dessus plutôt
   qu'une surface à moitié couverte qui mentirait sur ce qu'elle offre.
   ↳ *Prémisse levée (relevé du 2026-10-31)* : la route conventionnelle `settings/<int:pk>/`
   (`update_settings`) existe sur 9 apps sur 10 (`enhancer/urls.py:21`, `transcriber/urls.py:58`,
   `imager/urls.py:51`… ; l'anonymizer seul manque, critère `settings_route`). Le verbe `settings`
   n'a plus d'obstacle côté apps ; aucun outil de réglage dans `tool_api.py` — la décision reste à
   Fabien (`§25.2`).
   ↳ *Relevé du 2026-11-10* : l'anonymizer a sa route depuis le 2026-10-31 (`94d81d261`), donc 10 apps sur 10 ; l'outil existe (`update_item_settings`, `0232c9e73`). Vérifier si `§25.2` tient encore.
   ↳ *Vérifié le 2026-11-10, à la demande de Fabien* : soldé. L'outil est au registre, donc servi aussi par l'API REST (`tools/run/`) et le MCP ; il n'y a plus de décision à prendre sur ce verbe.
5. ~~**Raccordement de `add_to_*`** (① bis) — ⏸ même attente que le point 2.~~ ✅ **FAIT le 2026-09-28**
   (`1d995811` : les outils fichier DÉSIGNENT comme les vues d'upload, voir ① bis).
6. **Lancer les tests nocturnes** depuis l'assistant (`run_nightly_tests` est une commande de
   gestion ; ⚠ scénarios GPU exclus par défaut — ne pas ouvrir cette porte sans le gouverneur).

**① quinquies — le geste MÉDIATHÈQUE, hors de cette file (2026-09-11/12)**

Décision Fabien : *« on rend commun et on porte sur les apps de façon universelle ; c'est à
ajouter dans les "…", pas comme bouton d'action principal »*. Mesuré avant de coder : le geste
**existait déjà, écrit TROIS fois**, et **8 apps sur 10 ne l'avaient pas du tout**
(`composer/views.py:669`, sa jumelle, et l'ajout d'une voix du synthesizer — vue retirée le
2026-09-30, `REMOVAL_LEDGER R89`).

- ✅ **Brique commune** `media_library/services.py::export_item_to_library` + une route unique,
  générique par construction (résultat lu au schéma canonique) — 20 gardes.
  ⭐ **Elle ne construit AUCUN chemin** : `upload_to` décide du domicile, donc elle **suivra** la
  refonte des dossiers utilisateur (chiffrement) au lieu de la figer. C'est précisément ce que
  les 3 copies font mal. Un test l'atteste ; mécanisme `library_export` au registre (138 → 139).
- ✅ **`add_to_media_library` devient TRANSVERSE**. Il était gaté sur `media_library` du seul fait
  de son nom. ⚠ Mesuré : la politique est `roles: []`, donc le gate était *permissif en pratique*
  — le défaut n'était pas un refus d'aujourd'hui, c'est que `AppAccessPolicy` est **éditable en
  base** : restreindre la médiathèque aurait cassé **en silence** un geste universel.
- ✅ **Deux entrées dans le « … »** (`CARD_DESIGN §2bis`) : « Ajouter à la médiathèque… » avec
  sous-menu des **rôles** rendus par le serveur (un `.mp3` peut être voix/musique/bruitage — le
  rôle est FOURNI, jamais deviné), et **« Ajouter au RAG »**, qui n'était que dans l'inspecteur.
  **Smoke navigateur** : les 4 entrées rendues, sous-menu `[Voix, Musique, Bruitage]`, **0 erreur
  console**, fixture nettoyée.
- ✅ **Dépréciation FAITE le 2026-09-12** — et le relevé du 11/09 qui annonçait « 3 copies »
  était **faux d'un tiers** : la vue du synthesizer (retirée le 2026-09-30, R89) n'est PAS le même geste, c'est
  l'**upload d'une voix personnalisée** (`request.FILES`, nom requis, extensions de voix), qui
  ne part d'aucun résultat d'app. *Compter une ressemblance de surface comme une duplication est
  la même faute que conclure d'un nom de route.* Les **2** vraies copies (composer + sa jumelle)
  délèguent ; leurs routes et leur contrat de réponse `{success}` sont **conservés** (leur front
  les consomme — on déprécie l'implémentation, pas la porte), et ce qui leur appartient reste
  chez elles : le rôle dérivé du `generation_type`, et le refus du double export.
  **Un gardien AST** refuse qu'une vue d'app recopie le geste — contre-épreuve faite sur la
  version d'avant : il accuse bien la ligne 688 qui vient d'être retirée.
- ✅ **3ᵉ surface** : `add_item_to_media_library` (assistant). Menu « … » · route d'app · outil —
  une seule brique, donc les mêmes refus partout.

**② Le Data Analyzer est DÉCIDÉ depuis le 2026-08-25 et n'existe pas.**
`WAMA_DATA_WORLD §11.8` le tranche (« l'app-file du monde Data, hérite de la file Médias »).
Mesure : **aucun fichier, aucun dossier** ne porte ce nom dans le dépôt. C'est le **point
d'entrée du monde Data** que Fabien nomme — donc le chantier qui débloque l'usage réel de tout
le socle Data déjà construit.

**③ Trois critères rouges reviennent sur PRESQUE TOUTES les apps** — ce sont eux, le reste du
portage, et non « 5 apps à porter » :

| critère | facette | ce qu'il dit | portée |
|---|---|---|---|
| `backend_routes` | F5 | paquet `backends/` présent **sans `ROUTES`** → `tasks_gen` laisse le stub `NotImplementedError` | ~toutes |
| `task_skeleton` | F5 | tâche d'item **hand-rolled** — gardes/progress/ETA réécrits au lieu de `run_item_task` | ~toutes |
| `detail_spec` / `triad_specs` | F3/F6 | détail en adapter CODE seul, **non projetable au manifeste** | ~toutes (🔶) |

↳ *Photo du 2026-09-10, dépassée* : les remesures datées d'`AGENTS.md` (§Conventions UI) donnent
`task_skeleton` VRAI pour 6 apps (2026-10-02) et `detail_spec` VRAI pour 9 apps (2026-10-03) ; l'état
présent est `logs/conformity_report.json` / `/apps/` — ne pas lire ce tableau comme l'état courant
*(renvoi ajouté le 2026-10-31, grille non rejouée)*.

### 24.5 Les chantiers OUVERTS, par ordre de dépendance (rien d'inventé : chaque ligne a sa source)

1. **Chaîne d'entrée** (chantier 1) — câblage `WamaImport` app par app ; port `live` encore
   littéral ; **provenance en base** (décidée « OUI, PROPREMENT » le 07/09 : 1ʳᵉ relation
   générique de WAMA, `grep` = zéro `GenericForeignKey` aujourd'hui) ; `-r` puis `-o` de lot
   (décision du 07/09 : **`-r` est le plus grave** — un lot de clonage de voix est impossible
   *en silence*) ; 6 lignes dans `RETENTION_MODELS` (D9). ✅ *(relevé du 2026-10-26)* : `WamaImport` 10/10 dès le
   08/09 (`21798ac8`) ; provenance en base (`InputProvenance`, `3e24975a`, 11/09 — sans
   `GenericForeignKey`, c'est voulu) ; D9 : les dix apps (`a6171a43`, 02/10).
2. **cam_analyzer** (chantier 2) — B1 puis bascules D.3, accéléromètre (MESURER l'axe avant),
   réétalonner σ, `ego_rotation`/`osm_control_nodes`, #7 bâtiments IGN, `locate_anything`.
3. **Studio** — exécuter un pipeline de fonctions **depuis le bouton ▶** (jamais fait) ;
   **marche E** : recharger un manifeste `pipeline` DANS le canvas (l'export existe, l'import
   non) ; batch orchestré et fan-out parallèle. ⚠ Aucun harnais JS n'existe : la seule
   attestation du JS Studio est le smoke navigateur.
   🔄 *(relevé du 2026-10-26)* : marche E — un pipeline DÉCLARÉ s'ouvre au canvas (`5dcfdea1`), l'import d'un
   manifeste quelconque reste ⏳ ; lot orchestré ✅ (`2e73ca7d`) ; gardes V8 (`py_mini_racer`) dans
   `studio/tests/`. **+ (15/09)** moteur commun et card = instance
   de pipeline (`WAMA_APP_GENERATION_ROUTE.md §10.6`, marches P2-P5).
4. **Monde Data** — **Data Analyzer** (24.4② ; décision du 15/09 : app-file entrant dans
   `APP_CATALOG`, monde `data`) ; D18 (D16 faite le 2026-12-24, `WAMA_DATA_WORLD §13.20` ; D19 close le 2026-12-20) ; audit SQLite→HDF5 (🔴 bloque `.wds`) ;
   2ᵉ manifeste + A2/A3/A4 du plan d'expérience.
5. **API — monde MÉDIA + TRANSVERSAL** (24.4① *quater*), dans cet ordre. ⚠ **Les mondes Lab et
   Data n'en font PAS partie** (cadrage Fabien 2026-09-10) : ils viendront après, quand il y
   aura moins de chantiers ouverts. Ne pas les rouvrir en croyant « compléter l'API ».
6. **MCP server** — 🔄 **OUVERT le 2026-09-15** (`§8d Phase 3` : étapes 1-2 livrées et mesurées,
   3-5 ⏳ — *2026-10-26 : 1-3 ✅ ; 5 🔄, surface dev `3fb712fe` et abonnement Claude Code `087ac79a` ;
   4 ⏳*). Cadre `§16` appliqué (réutiliser MCP, outils dev/admin en **process séparé**).
   ~~Trancher d'abord la contradiction `AGENTS.md` / `§8d`~~ — **LEVÉE par Fabien le 15/09** :
   wama-dev-ai est en phase 4, seul MCP restait ; MCP = OUTILS, la sélection reste la brique.
   Reste valable : porter les chaînes de repli **RAM-aware** avant que `select_model_for_role`
   adopte la brique VRAM-aware, sinon on PERD une capacité.
7. **Mémoire & RAG — DEUX mécanismes, tous DEUX implémentés** (rectification Fabien 2026-09-10).
   ⚠ **Ne pas relire « 0 `RagChunk` » comme un manque** : l'entrée au RAG est un **GESTE de
   l'utilisateur, jamais un balayage** (`memory/index.py:2`). Une 1ʳᵉ version balayait les sorties
   de toutes les apps — **939 fragments écrits sans que personne n'ait rien demandé** — et a été
   PURGÉE le jour même sur objection de Fabien, sans perte (un `RagChunk` est re-dérivable par
   construction). Une base à 0 fragment est donc l'état NORMAL d'un compte qui n'a pas fait le
   geste. *Le trou serait un balayage automatique, pas son absence.*
   Restaient : ~~bascule d'embedder + réindex~~ ✅ (`993b8a8c`, 19/10) ; ~~jalon 12~~ ✅ (11/09).
8. **i18n** — `§10.A` ; ⚠ **fuite constatée le 09/09** : le générateur de gabarits émet du
   français **en dur, sans marquage de traduction** — toute app générée naîtra non traduisible.
9. **Dette nommée, non enterrée** — `folder_input_id` sur 3 cards (pending rendu explicitement
   par la session du 09/09) ; 6 gabarits (**8** au 2026-10-26) incluent encore `wama-inspector-autofill.css` en local ;
   `start_analysis`/`start_sam3_only` servies sans appelant front ; geste 10 (progression qui
   AVANCE) ; scénarios GPU écrits et EN ATTENTE de la rampe CUDA.

### 24.6 Avancement par rapport à la VISION — la DISTRIBUTION, pas un pourcentage

`docs/construction/mondes/WAMA_VISION_COMPLET.md` porte déjà un marquage d'état par section. Relevé automatiquement
sur ses **50 sections** (2026-09-10) :

| état | sections | lecture |
|---|---|---|
| 📜 doctrine seule | 10 | principes — rien à « livrer » |
| ✅ livré | 6 | fermé |
| ✅🔄 livré + extension en cours | 9 | le socle tient, la couverture grandit |
| ✅⏳ livré + reste non commencé | 6 | |
| 🔄 en cours | 7 | |
| 🔄⏳ | 1 | |
| ⏳ non commencé | 10 | dont Story Director, SI labo, gouvernance des IA — **gatés volontairement** |
| (aucun marqueur) | 1 | §2.1, descriptif |

Sur **39 sections « à construire »** (hors doctrine pure) : **21 ont un socle livré** (6 + 9 + 6),
**8 sont en cours**, **10 ne sont pas commencées**.

🔴 **Pourquoi PAS un pourcentage unique.** Passer de cette distribution à « WAMA est à N % »
demande de **pondérer** un ✅🔄 contre un 🔄 — et cette pondération est une **DÉCISION**, pas une
mesure. Avec des poids plausibles on obtient de 45 % à 60 % **sur les mêmes données** : le nombre
dirait alors le poids choisi, pas l'état du projet. *Un nombre ne se trie pas sans son SENS.*
La distribution ci-dessus, elle, est vérifiable et ne bouge que si le code bouge.

### 24.7 Faut-il un mécanisme d'évaluation de la progression ? — **il en existe DÉJÀ trois**

Vérifié avant de proposer quoi que ce soit (`mecanismes.py` : **133 mécanismes** (*237 au 2026-11-10*), aucun ne porte
sur la progression ; `vision_probe` concerne la capacité VISION d'un modèle, rien à voir).

| ce qui existe | ce qu'il mesure | généré ? |
|---|---|---|
| `check_app_conformity` | **89 critères** (*114 au 2026-11-10*) × 10 apps — l'ADOPTION du standard d'app | ✅ oui, écrase les booléens déclarés |
| `WAMA_VERIFICATION §3` | le catalogue des **GESTES** exécutables — le FONCTIONNEMENT | partiellement (nocturne) |
| marquage ✅/🔄/⏳ de la vision | l'avancement par section de vision | ❌ **écrit à la main** |

**Le trou réel est là** : le seul instrument qui parle de la VISION est le seul qui ne soit pas
généré — donc le seul qui dérive en silence. C'est exactement le défaut que `doc_facts` a corrigé
partout ailleurs (6 faits générés aujourd'hui : `conformite`, `mecanismes`, `modeles`, `outils`,
`roundtrip`, `wama_data`).

**Proposition (NON implémentée — arbitrage Fabien) : un 7ᵉ fait `doc_facts` = `vision`** (*le 7ᵉ est
pris par `arborescence_docs` depuis le 14/09 : ce serait le 8ᵉ*), qui
relit les marqueurs des 50 sections et régénère le tableau du §24.6. Coût ≈ une fonction de
30 lignes, sur le patron exact de `_fait_conformite()`.

⚠ **Et sa limite, à dire d'emblée** : cela rendrait la DISTRIBUTION générée et infalsifiable,
mais **les marqueurs eux-mêmes resteraient déclaratifs**. Ce serait une grille d'**ADOPTION**,
jamais de **FONCTIONNEMENT** — la distinction que `WAMA_VERIFICATION §2` interdit de confondre.
Un ✅ posé à la main sur une section resterait une intention. **Le rendre vraiment mesuré**
supposerait d'accrocher chaque section de vision à un signal existant (un critère de grille, un
geste nocturne, un registre).

🔴 **SÉQUENCEMENT ET FORME — rectifié le 2026-09-12 par deux mesures.** J'avais présenté le choix
comme *« consolidée (peu coûteux) ou MESURÉE (coûteux) »*. **La seconde branche n'existe pas sous
cette forme**, et l'ensemble est à faire **APRÈS la refonte doc** (`§25`), pas avant :

1. **« Mesurée » n'est pas coûteux, c'est CONTRADICTOIRE.** Mesuré : **4 sections de vision sur
   50 citent du code**. Accrocher les 46 autres supposerait de réécrire la vision pour qu'elle
   cite du code — c'est-à-dire d'en faire un document de STATUT. Or le contrat de rôle des docs
   (en tête de ce fichier, 2026-07-20) pose *« Vision = le cap, marquage GROSSIER »* et *« chaque
   info vit à UN seul niveau »*. Ce n'était pas un arbitrage coût/bénéfice : c'était une option
   qui contredit le contrat.
2. **Le fait `vision` doit ATTENDRE `§25`.** Il écrirait un bloc dans
   `docs/construction/mondes/WAMA_VISION_COMPLET.md`, que la refonte va **trier en sous-dossiers** — or la table
   `doc_facts.FAITS` associe un fait à un CHEMIN. Écrire le fait maintenant, c'est livrer une
   entrée dont la cible bouge la semaine suivante, dans un fichier (`doc_facts.py`) que
   l'instance doc édite. Le coût d'attendre est ≈ nul : une vision à horizon années ne change
   pas de distribution en quinze jours.
3. **L'agrégation des mesures existantes N'EST PAS une nouvelle surface à créer — c'est la leur.**
   `wama/common/dev_docs.py` est déjà *« des générateurs qui rendent du markdown depuis un
   registre, que les PLANS de `docs_catalog.py` citent »*. Un `doc_facts` séparé ou une page
   `/common/etat/` de mon cru serait une **surface concurrente**, ce que `AGENTS.md` interdit.
4. ⚠ **Et leur doctrine tranche une chose que ma proposition ignorait** : un générateur cité par
   un plan *« n'écrit AUCUN nombre lu en base dans un fichier versionné — il changerait d'une
   installation à l'autre et le fichier serait toujours périmé »* (`dev_docs.py:14-15`). Or
   l'essentiel de ce que je voulais agréger EST lu en base (totaux de registres, mémoire, RAG).
   Donc cette moitié **ne peut pas être un doc versionné** : elle doit être une page **calculée à
   la lecture** — motif qu'ils ont déjà (`parcours`, `briques`, à reverser en plans, `§25.1 ⑥`).

**Forme retenue, à exécuter après `§25`** : ① un fait `vision` (≈30 lignes, patron
`_fait_conformite`) qui rend la DISTRIBUTION infalsifiable et datée — en disant dans le bloc
qu'elle consolide des DÉCLARATIONS, donc une grille d'ADOPTION ; ② l'état MESURÉ (grille, gestes,
registres, mécanismes) en **page calculée à la lecture**, dans la machinerie de `§25`.
↳ *Contradiction relevée le 2026-10-31* : la machinerie des pages calculées a été RETIRÉE le
2026-09-14 (`§25.1 ⑥` ; `common/dev_docs.py:18-21`) — ② demande donc soit de la recréer, soit une
autre forme (aucun nombre lu en base dans un `.md`, `dev_docs.py:14-15`) : à trancher. L'intention ②
reste.
⭐ **Et ne jamais les fondre en un seul chiffre** : ① dit *« où l'on se croit »*, ② dit *« ce qui
est vérifié »*. Les additionner reproduirait le défaut que `§24.6` refuse.

### 24.8 Balayage des blocs ANTÉRIEURS de `PROJECT_STATUS` — ce qu'il a appris (2026-09-10)

> Demande de Fabien : « balayer les blocs antérieurs en remontant, en vérifiant AU CODE ce qui
> est périmé dans la doc ». Passe faite ce jour sur les **sections de tête §0-§33** et par
> sondage ciblé sur le corps (33 affirmations falsifiables extraites au motif « à créer / n'existe
> pas / manquant / non construit », puis vérifiées une à une).

**🔴 Le résultat structurel — les deux moitiés du fichier ne vieillissent PAS pareil.**

| partie | nature | vieillissement | verdict du balayage |
|---|---|---|---|
| **§0-§33** (tête, juin-juillet) | se présentent comme **l'état courant** | 🔴 **mauvais** — un « reste à faire » de juillet se lit comme vrai aujourd'hui | 5 corrections sur 7 sections regardées |
| **§REPRISE / §CLÔTURE** (corps) | **instantanés DATÉS**, append-only | ✅ **bon** — un bloc daté ne prétend rien sur le présent | 1 correction sur 5 sondages |

⭐ **La leçon** : ce n'est pas l'âge qui périme une ligne, c'est sa **prétention au présent**.
Les blocs datés restent vrais *en tant que photos* ; les sections de tête deviennent fausses sans
qu'une seule ligne ne bouge. → Un avertissement a été posé **en tête de `PROJECT_STATUS.md`**,
et les sections non re-mesurées y sont **déclarées comme telles** plutôt que laissées pour bonnes.

**⚠ Et le biais va dans le sens INVERSE de celui qu'on redoute.** La doctrine met en garde
contre des statuts qui SURESTIMENT l'avancement. Ici, **quatre corrections sur cinq annonçaient
comme RESTANT une brique qui EXISTE** : `_batch_card.html`, l'UI de drag&drop, les runners
imager/converter, la fondation RAG. *Une doc qui sous-estime le code fait refaire ce qui est
fait — c'est aussi coûteux qu'un statut trop optimiste, et bien plus difficile à repérer.*

**Corrigé et daté** : §0 (gardes de redélivrance — périmé sur les DEUX termes, et le mécanisme a
changé : la garde est désormais héritée de `run_item_task`) · §1 (hook RAG « dépend de
`wama/rag/` » — paquet inexistant) · §6 (titre « non construit » contredisant son propre corps) ·
§9 (« RAG non démarré ») · §2bis (scores de grille faux de 20 à 50 points) · §15 (runners) ·
§18 (deux briques « à extraire » déjà extraites) · §23.2 (table des docs).

**Vérifié et CONFIRMÉ ENCORE VRAI** (ne pas rouvrir en croyant que c'est périmé) :
`manage.py check_structure` **toujours absent** (dû avant la 1ʳᵉ app data, `§18.2`) · **UI de
l'Explorer** à créer · `APP_CATALOG` = **14 entrées** (10 apps + 4 jumelles ; *2026-10-26 : 10 apps + les
jumelles du registre local `sandbox_apps.json`, nombre variable selon l'installation*), `media_library`,
`cam_analyzer`, `face_analyzer`, `studio` et `model_manager` en sont bien absents · Presidio/
GLiNER (§7) **non construits** · le JS inline de `home.html` reste à extraire — ⚠ **631 lignes
mesurées, pas « ~500 »** : il a GROSSI depuis l'annonce.
↳ *Plus vrai depuis (relevé du 2026-10-31)* : Presidio + GLiNER2 + bardsai livrés le 2026-10-28
(`wama/common/privacy/`, `87911aa4`, `§16.4bis`) ; le chat de l'accueil extrait le 2026-09-26 en
brique commune (`common/js/wama-assistant-chat.js`) — reste un seul `<script>` en ligne de ~115
lignes (`templates/home.html:32-149`).

**Reste à balayer** (non fait ce jour, déclaré) : les `§REPRISE` du **2026-08-29 au 09-03**, et
les sections §20bis-§33 en détail. Le sondage ci-dessus suggère un rendement faible — les blocs
datés vieillissent bien — mais il n'en fait pas la preuve.

### 24.9 Relevé du 2026-10-26 — la ROADMAP et la vision confrontées au code, d'un bout à l'autre

> Demande de Fabien : *« la doc semble très en retard par rapport à l'existant du code, notamment
> roadmap et vision »*. Mesuré : l'en-tête disait 2026-07-20 (3 025 commits depuis). Méthode
> (`/doc-sync §2`) : six lectures parallèles (cinq tranches de ce fichier, la vision entière),
> puis chaque constat RE-VÉRIFIÉ au code avant d'être appliqué (lignes rouvertes, sha vérifiés —
> un sha cité par une lecture n'existait pas : écarté). Règle tenue : un CONSTAT faux se corrige,
> une INTENTION ne se retire jamais (sa marque change, datée), une trace datée reçoit un relevé.

- **Statuts passés**, chacun daté et sourcé à sa ligne : Frise (droits sur modèles 🔄, cinq jalons
  d'octobre ajoutés), Horizons H1-H3, §1.2, §2, §5, §5b, §6, §7, §8, §8b, §8c, §8d (étapes 3, 4,
  4c, 5), §9.2bis, §10.B, §13, §16, §17, §17bis, §19, §20, §21, §24 (B1, B2, B5, B6, 24.4①
  quater 5, 24.5), §29 ci-dessous.
- **Restés VRAIS** (vérifiés, non touchés) : B3 (`diagnostiquer_chainage` sans appelant), Data
  Analyzer absent, i18n du générateur, `check_structure` absent, outils d'import par lot / URL /
  dossier absents de `tool_api`, Matrix ⏳, `translate_output` sans appelant, Hunyuan non retiré,
  porte de confidentialité avant-cloud non construite (`wama/common/privacy/` existe dans l'arbre
  mais N'EST PAS versionné — travail d'une autre instance, non compté ; report décidé par Fabien
  le jour même, H2 point 4).
  ↳ *Plus vrai depuis le 2026-10-28* : porte livrée et versionnée (`common/privacy/gate.py`,
  `f8ff1641`), appelée par `llm_utils.py:828` et `claude_code.py:322` ; détail `§16.4bis`
  *(relevé du 2026-10-31)*.
- **Décidé le jour même, sur ce relevé** (Fabien) : la porte de confidentialité est reportée
  (H2 point 4, vision §12.1) ; l'« indexation automatique » du Describer au RAG est retirée, l'entrée
  au RAG reste un geste (§8b Phase 3). ↳ *Report levé le 2026-10-28 (« un objectif »), porte livrée
  le même jour — `§16.4bis`.*
- **Repères de ligne décalés, non réécrits** (les blocs qui les portent sont des traces datées) :
  `wama/settings.py:165-167` → `:236-238` ; `start_wama_prod.sh:271` → `:275` ;
  `resource_governor` `resident_models` → `:524`, `idle_models` → `:770` ; `wama/views.py:254`
  (Kokoro) → `:618` ; `model_selector._best_by_vram` → `:405` ; `tool_api` `get_item_detail` →
  `:2605`, `look_at_image` → `:1270`, `translate_text` → `:1548` ; `prompt_pipeline` traduction →
  `:159` ; `translator.translate_output` → `:98` ; `common/models.py` `ScopedVisibility` → `:574` ;
  `backend_inventory` `TASK_CONTRACTS` → `:671-694` ; `accounts/views.py` `channel_link_confirm` →
  `:824`. `_app_of` (§5b) n'existe plus : la clé se résout à la lecture
  (`backends.manager.catalog_keys_for_owner`).
  ↳ *Recalés le 2026-10-31 (ces repères ont eux-mêmes dérivé)* : `tool_api` `get_item_detail` →
  `:3055`, `look_at_image` → `:1544`, `translate_text` → `:1844` ; `translator.translate_output` →
  `:103` ; `ScopedVisibility` → `common/models.py:575` ; `TASK_CONTRACTS` → `:671-698` ;
  `channel_link_confirm` → `accounts/views.py:864` ; `--workers 1` → `start_wama_prod.sh:283`
  (commentaire), `:305` / `:351` / `:374`.
- **Doc générée** : le fait `WAMA:FAIT(registres)` du §25.1 se régénère par `doc_facts`, jamais à la
  main.
- **Pourquoi la doc avait décroché** : rien ne faisait suivre le STATUT de la section qui planifiait
  un livrable. `/doc-sync §1` (passe courte) est désormais appelée par douze skills (`2eca1fe2`).

### 24.10 Relevé du 2026-11-10 — seconde passe longue, depuis le 2026-10-26

- **Méthode** : sept lectures par tranche (la ROADMAP en six, la vision entière) contre le code et les commits depuis le 26/10, puis chaque preuve relue avant édition, et 26 shas vérifiés. Règle : constat corrigé, intention marquée, trace datée complétée sans être réécrite.
- **Sections touchées** : la marque ou le relevé des lignes dont le chantier a avancé (couche LLM, gouverneur, sortie commune, documents, Studio, outils de l'assistant, provenance) ; comptes d'outils (127), de critères (114) et de mécanismes (237).
- **Resté vrai** : aucun lien `.md` ni chemin de code cité n'est absent. Sur la vision, les marques des mondes tiennent, à des compléments près.
- **Repères de ligne décalés** : `tool_api.py`, `assistant_engine.py`, `model_selector.py`, `model_installer.py`, `mecanismes.py` et quelques autres ont glissé. Sur les traces datées ils ne sont pas réécrits : ils se lisent par symbole.
- **Non tranché, faute de preuve ouverte** : le bouton ▶ d'un pipeline de fonctions, la tuile Médiathèque de l'Imager et de l'Avatarizer à l'écran, les deux rayons du Cam Analyzer, `folder_input_id` de l'Imager, et la ligne « quatorze sites » du §5b.
- **Décisions demandées à Fabien, non prises ici** : la condition de Zen (« servi hors du poste », WAMA l'étant déjà sur le réseau interne) ; D-e, l'archétype de surface de la page vidéo ; le sélecteur de domaine, maintenant que `/competence` existe ; si `§25.2` tient encore ; le mot « embryon » du Face Analyzer dans la vision.
- **Réponses de Fabien, le même jour** : Zen, D-e, sélecteur de domaine et « embryon » tranchés, chacun à sa section. `§25.2` vérifié : le verbe `settings` est soldé, la part structurelle de la révision reste ouverte.


## 25. Documentation — trois publics, UNE source de vérité (ouvert le 2026-09-11)

> **Cadre** : `AGENTS.md §Trois docs, trois publics` (la règle) et la règle CONSTAT / INTENTION
> (`AGENTS.md §VÉRIFIER LA ROUTE`). Ce § porte la MÉCANIQUE et son ordre de construction.

**La cible (Fabien, 2026-09-11).** Une seule source de vérité, qui tient par trois appuis : les
**registres** (la vérité tenue à jour de ce qu'utilise WAMA — mais pas exhaustive), la **doc de
construction à jour** (intentions, décisions, pourquoi, pièges) et la **confrontation au code**.
Les docs **développeur** et **utilisateur** DÉRIVENT de la doc de construction et y injectent les
faits des registres. Toutes sont des `.md`, lisibles depuis le dépôt ET depuis WAMA
(`/common/docs/`), rangées par audience puis par sous-catégorie. Les registres seuls ne suffisent
pas à les générer : ils disent ce qui existe, pas pourquoi ni comment s'en servir.

💡 *2026-11-12 (Fabien)* : un **quatrième public**, extérieur — un site web de WAMA qui publie ses
évaluations et ce qu'elle a appris — dériverait de la même façon (jamais rédigé à part) : `§30.3`,
intention `WAMA_VISION_COMPLET §10.4`.

**Ce qui existe au 2026-09-11** : le catalogue des docs (`common/docs_catalog.py`, lecteur,
registre `docs`) ; `check_docs` (doc → code) ; `doc_facts` (blocs `WAMA:FAITS`) ; trois pages
développeur CALCULÉES à la lecture (`common/dev_docs.py`) — un amorçage, pas la cible.

### 25.1 La mécanique, dans l'ordre (on part des REGISTRES : la structure la plus stable)

| # | pièce | état |
|---|---|---|
| ① | **Faits en ligne** : `<!-- WAMA:FAIT(registre/clé/champ) -->valeur<!-- /WAMA:FAIT -->`, résolus depuis `Registry.entries`, régénérés par `doc_facts`, confrontés par `--check` (`common/fact_tags.py`). Le registre des registres en compte aujourd'hui <!-- WAMA:FAIT(registres) -->30<!-- /WAMA:FAIT --> | 🔄 livré le 2026-09-11 ; fiches déclarées pour quelques registres, les autres à suivre |
| ② | **Marquage des sections** de la doc de construction — par SECTION, pas par paragraphe (le coût connu de DITA) : `<!-- WAMA:SECTION(audience=developpeur,utilisateur; type=guide; nature=constat; etat=✅) -->` sur la ligne qui suit le titre ; une sous-section sans balise hérite. `type` ∈ tutoriel · guide · reference · explication (Diátaxis). **Double vérification** (Fabien) : `nature=constat` ⇒ ✅, `nature=intention` ⇒ 🔄 ou ⏳ — `check_docs` refuse les incohérences (`common/doc_sections.py`) | 🔄 livré le 2026-09-11 (syntaxe validée par Fabien) : marquage, contrôle, extraction ; pilote : `AGENTS.md §Trois docs` ; les docs de fond seront marqués à la révision (§25.2) |
| ③ | **Plans des docs dérivées** : un plan déclaré dans `docs_catalog.py` (étapes `Excerpt` = section marquée de la doc de construction, `Facts` = bloc calculé depuis un registre) → `.md` écrit par `doc_facts`, lisible hors WAMA (`common/doc_plans.py`). Refusé : source ou section introuvable, section non marquée pour ce public | 🔄 livré le 2026-09-11 ; pilote `docs/dev/registres.md` (« Les registres de WAMA ») |
| ④ | **Confrontation doc → doc** | ✅ **gratuite** : la dérivation étant MÉCANIQUE, une source modifiée change le fichier produit et `doc_facts --check` le voit. Une empreinte des sources ne servirait que si un humain ou un modèle réécrivait le texte |
| ⑤ | **Porte registre** pour la doc utilisateur : un fragment n'y apparaît que si le registre confirme ce qu'il décrit — la vision reste entière dans la doc de construction, et n'arrive chez l'utilisateur qu'une fois implémentée | 🔄 livré le 2026-09-14 : clé `porte=registre/clé[/champ]` du marquage, **obligatoire** pour une section qui parle à l'utilisateur (`check_docs` refuse aussi une porte qui vise un registre inconnu ou sans fiches). `doc_plans` n'y fait entrer ni une intention, ni un fragment dont le registre ne confirme pas l'objet : retenu, jamais cassé, et tracé en commentaire `WAMA:PORTE-FERMEE` (compté par `doc_facts`). Pilote : `docs/utilisateur/transcriber-correction.md`, dérivé de `TRANSCRIBER_CORRECTION.md §9` écrit et confronté au code ce jour, porte `apps/transcriber` ; l'intention de guidage (§9.4) y est retenue. ⚠ **Limite** : la porte a la granularité des registres — l'éditeur de correction n'a pas de fiche, c'est l'APP que le registre confirme |
| ⑥ | Reverser les pages calculées à la lecture en `.md` générés | ✅ fait le 2026-09-14 : `docs/dev/parcours.md` et `docs/dev/briques.md` rejoignent `docs/dev/registres.md`. Le mécanisme des pages calculées (champ `generator`, liens de site réservés) est RETIRÉ, faute d'usage. Les docs dérivées sortent de `check_docs` : leurs SOURCES y restent, et elles-mêmes sont confrontées par `doc_facts --check` |

### 25.1bis La REPRISE autrement — journal, handoff, état présent (orientation validée par Fabien le 2026-09-14)

`PROJECT_STATUS.md` fait **13 896 lignes** (relevé du 2026-09-14) et mêle deux natures qui ne
vieillissent pas pareil (`§24.8`) : des blocs DATÉS, vrais à leur date, et des sections qui se
présentent comme l'état courant. **À séparer en trois, AVANT la révision de fond (§25.2)** :

1. **Un journal** — en ajout seul, découpé par période (un fichier par mois, dans un dossier `journal` de `suivi`),
   sur le modèle de `CAM_ANALYZER_CHANGELOG.md` : une entrée datée ne se réécrit jamais.
2. **Un handoff COURT** — réécrit à chaque clôture : le point d'entrée 🔚 et les décisions en
   attente, rien d'autre. Ce qu'il contenait la veille part au journal.
3. **L'état présent** — plus de prose : généré ou mesuré (`§24`, blocs `doc_facts`, grille de
   conformité, registres).

⏳ À construire : le découpage de l'existant (les `§REPRISE` / `§CLÔTURE` vers le journal, SANS
réécriture), l'adaptation des skills `/reprise` et `/cloture`, la déclaration au catalogue des docs
(le journal avec `journal=True`).

### 25.2 Réviser la doc de construction — APRÈS la mécanique, quand le monde Médias sera abouti

1. **D'abord, vérifier qu'aucune INTENTION légitime n'a été supprimée** par le balayage de
   `PROJECT_STATUS` du 2026-09-10 (`§24.8`, confrontation au code). La règle constat/intention
   n'était pas écrite ce jour-là : relire ses corrections une à une, en particulier les « reste
   à faire » retirés, et remettre — marqué ⏳ — ce qui était une intention et non un constat.
   ✅ **Fait le 2026-09-14.** Relus : les 3 commits du balayage (`5263f337`, `96c101cc`,
   `819fe782`) et tout `.md` amputé du 10 au 12/09 (`c473ee1b`, `360d8e1b`, `60456ecc`,
   `3718293a`, `08c5f6b3`). Le balayage de `PROJECT_STATUS` n'a **rien perdu** : il barre et
   corrige en place, et garde les intentions (hook RAG, geste d'indexation, P2/P3 des cards —
   l'extraction de `_batch_card` visait la déduplication, tenue : 10 apps sur `_queue_entry.html`).
   **La perte était dans la boussole de ce fichier** (`c473ee1b`) : trois intentions retirées
   avec le constat faux voisin — consolidation des mécanismes d'UI, extraction des dernières
   briques communes, hiérarchie du RAG — **restaurées** en tête (H1, H2). L'archive supprimée
   par `08c5f6b3` était un doublon créé par la même session (contenu dans `archive/CONTEXT.md §5`).
   ⚠ **Reste une décision à Fabien** : le verbe `settings` de l'API a été écarté **sur mesure**
   (`§24.4① quater`, « route `update` sur 2 apps sur 15 ») — une intention sortie sans décision.
   ↳ *Prémisse levée (relevé du 2026-10-31)* : la route `settings/<int:pk>/` existe sur 9 apps sur
   10 (anonymizer seul manque, critère `settings_route`) ; plus d'obstacle côté apps, la décision
   reste à Fabien.
   ↳ *Relevé du 2026-11-10* : 10 apps sur 10 depuis `94d81d261` ; la décision sur le verbe `settings` reste à Fabien.
   ↳ *Vérifié le même jour* : ✅ soldée, `update_item_settings` couvre ce verbe depuis le 2026-11-02 (`0232c9e73`).
2. **Puis la révision de fond**, sur les seuls docs qui portent la connaissance (pas
   `PROJECT_STATUS`, pas les changelogs) : marquer audience × type par section, séparer
   constats et intentions, remplacer chaque chiffre recopié par une balise ①.
3. Ensuite, ajouter une app, une librairie, un modèle — tout ce qui vit dans un registre — ne
   pourra plus faire dériver la doc.

↳ *Relevé du 2026-11-10, mesuré à la demande de Fabien (« on a révisé la doc déjà »)* : **soldé en partie.** ✅ Le point 1 et son reste sont soldés. ✅ La confrontation des CONSTATS au code est faite : audit de 680 écarts sur 47 docs appliqué le 2026-10-31, passes longues `§24.9` et `§24.10`, sous la règle constat / intention. ⏳ La part STRUCTURELLE du point 2 ne l'est pas : 4 sections portent `WAMA:SECTION` dans les 53 docs du catalogue (`AGENTS.md` 1, `WAMA_DATA_WORLD` 1, `TRANSCRIBER_CORRECTION` 2), une seule balise de fait en ligne existe, et 7 docs ont un bloc généré. Le point 3 n'est donc pas atteint, et le préalable `§25.1bis` non plus (aucun dossier de journal, `PROJECT_STATUS` à 30 285 lignes). Cette part reste une intention ; seule une décision la retire.

### 25.3 D'où vient cette approche (pour ne pas la réinventer)

Chaque pièce est éprouvée ailleurs ; l'assemblage l'est moins. **DITA** (OASIS) : attribut
`audience` et filtrage à la publication, *maps* = plans (③). **Markdoc** (Stripe) : variables et
conditions dans du Markdown. **tfplugindocs** (Terraform) et **Home Assistant** (manifestes
validés par `hassfest`) : gabarits écrits à la main, valeurs tirées d'un schéma (①). **Backstage**
TechDocs : catalogue d'éléments + `.md` à côté du code. **Diátaxis** : le type de doc compte autant
que le public (②). Moins courant : la doc de DÉCISIONS comme source des deux autres, la porte
registre (⑤), la confrontation dans les deux sens.

### 25.4 Décisions du 2026-09-11 (soir)

- **Plans des docs dérivées** (③) : déclarés dans `common/docs_catalog.py`, à côté de la
  déclaration du doc — une seule liste, contrôlable.
- **Pilote de ③** : la doc développeur « Les registres de WAMA ».
- **Emplacement — VALIDÉ par Fabien**, à faire dans une **session DÉDIÉE** (toutes les autres
  instances en pause) : toute la doc dans `docs/`, classée par audience, et un `README.md` racine
  qui porte l'arborescence et les liens.
  ```
  README.md  AGENTS.md  CLAUDE.md          ← seuls restent à la racine
  docs/construction/  architecture/ ui/ ia/ mondes/ exploitation/ suivi/ archive/
  docs/dev/            docs/utilisateur/    ← GÉNÉRÉS, ne pas éditer
  ```
  Trois exceptions : `AGENTS.md` et `CLAUDE.md` restent à la racine (lus là par les outils
  d'agents) ; les docs de MODULE restent à côté de leur code (le catalogue et le README les
  rendent visibles) ; l'archive va DANS `construction/` (d'anciens docs de construction — une doc
  générée ne s'archive pas, elle se régénère). Le sous-dossier pourra porter la FAMILLE, que le
  catalogue n'aura plus à déclarer.
  **Coût mesuré** (2026-09-11) : ~440 citations dans 175 fichiers de code, tests et skills, ~660
  dans 68 `.md` — dont les journaux et archives, qu'on ne réécrit PAS (faits d'histoire).
  **Premier geste de la session** (demande de Fabien, 2026-09-12) : relever la CARTE du jour —
  `python manage.py check_docs --carte` (les `.md` du dépôt, déclarés / non déclarés / déclarés
  mais absents). Des sessions écrivent d'ici là : un inventaire recopié serait faux au moment
  d'agir. C'est aussi la liste de ce qu'il faut DÉCLARER avant de déplacer quoi que ce soit.
  **Méthode** : `git mv` (historique conservé), skill `/renommage-api` (grep exhaustif des
  citations), `check_docs` en filet — ⚠ après avoir levé son exclusion de `docs/` dans l'index des
  noms, sans quoi toute citation par nom nu casserait. À faire AVANT la révision de fond §25.2.
  ✅ **FAIT le 2026-09-14** (session dédiée, seule active). **Palier A** `78b9bbe5` : la carte lit
  ce que git suit ; 8 docs de module déclarés. **Palier B** : 71 fichiers déplacés par `git mv`,
  citations recalées par un moteur à cinq règles — une par FORME de citation — lancé à blanc
  puis relu diff par diff. Deux formes n'ont été vues qu'en cours de route, et c'est la leçon :
  les COMMANDES écrites dans les skills (`git show HEAD:…`) et les champs `doc` suivis d'une
  ANCRE (`'…md §3'`, révélés par 46 échecs de test). Les noms nus en commentaire restent valides :
  les noms sont uniques, et `check_docs` indexe désormais `docs/`.
  ✅ **Palier C** (2026-09-14) : le `README.md` racine porte l'arborescence de la doc en bloc
  GÉNÉRÉ depuis le catalogue (`doc_facts`, fait `arborescence_docs`) — la table écrite à la main
  qu'il remplace citait 11 docs sur 45. Le README est déclaré : la carte n'a plus aucun `.md`
  non déclaré, et `check_docs` contrôle désormais ses liens.
- **Langue** : la doc reste en FRANÇAIS pour l'instant. Plus tard : l'harmoniser en anglais et la
  faire entrer dans l'i18n (`§10`) pour la traduction complète de WAMA.

## 26. Transparence des contenus GÉNÉRÉS et données PERSONNELLES des médias — chantier de réflexion GLOBAL (ouvert le 2026-09-30)

> Décision de Fabien, le 30/09, après l'état des lieux « voix personnalisées, droits, RGPD »
> (`MEDIA_STORAGE_TIERING §9.7`) : *« Pour le moment, pas de tampon audio. On attend de voir
> comment ça se met concrètement en place et on prévoit un chantier de réflexion complet sur le
> sujet pour tous les médias. C'est un chantier à faire globalement. »* ⏳ **Rien n'est tranché
> ici** : c'est le cadre des questions, pour ne pas les rouvrir app par app.

**Ce qui existe au 2026-09-30** (première marche, usage RECHERCHE) :
- la mention « Contenu généré par IA (WAMA <app>, modèle …) » dans les MÉTADONNÉES du fichier —
  brique `common/utils/generated_media.mark_as_generated` (copie de flux, ne fait jamais échouer
  un travail). Premier adopteur : le **synthesizer** (précise « voix clonée ») ;
- le **consentement au partage** d'un asset qui porte une personne (`Nature.personal` : voix,
  parole) et sa trace (`common.ShareConsent`) — `WAMA_COLLABORATION`, `MEDIA_STORAGE_TIERING §9.7`.

**Les questions du chantier** (à instruire, pas à trancher ici) :

| axe | question | point d'appui |
|---|---|---|
| portée | quelles apps produisent un contenu « généré » (imager, composer, avatarizer, synthesizer, enhancer ?) — et un contenu **transformé** (anonymizer, enhancer) l'est-il ? | registre d'apps (`APP_CATALOG`) — déclarer, ne pas lister en dur |
| forme | métadonnée seule (état actuel) · filigrane (audio : ex. AudioSeal ; image : filigrane invisible) · standard de provenance signé (C2PA) | adoption par `generated_media`, déclarée par nature de sortie |
| réglementaire | calendrier et exemptions du règlement européen sur l'IA (art. 50 : marquage des contenus synthétiques, mention des hypertrucages) ; l'exemption « recherche scientifique » couvre-t-elle les usages réels (rôle « communication ») ? | **DPO / juriste** — WAMA ne tranche pas |
| personnes | quelles natures portent une personne (visage d'un avatar, image, vidéo, parole) → `Nature.personal` ; consentement à l'AJOUT d'un média d'autrui, en plus du partage ? | `MEDIA_STORAGE_TIERING §9.7`, `PROFILES_PERMISSIONS` |
| licences | licence du MOTEUR héritée par la sortie (XTTS `cpml-1.0` = non commercial) — l'afficher sur le résultat ? | catalogue (`AIModel.license`), `LICENSING.md` |
| retrait | que deviennent les sorties produites avec une voix/un visage dont le consentement est retiré ? | aujourd'hui : elles restent, seules les FUTURES échouent (`VoiceUnavailable`) |
| registre RGPD | fiche de traitement « clonage de voix », AIPD | côté université : WAMA RÉFÉRENCE, n'absorbe pas (`WAMA_DATA_WORLD §13.16`) |

## 27. WAMA sur TABLETTE — relevé du 2026-10-10, trois étapes livrées (12 et 16/10)

> Question de Fabien, le 10/10 : *« Ce serait bien de pouvoir utiliser WAMA sur tablette
> aussi. Est-ce faisable rapidement ou un chantier à part ? »* Réponse mesurée : **un chantier à
> part, qui se découpe bien et commence par des corrections peu coûteuses.** Aucune doc n'en
> parlait avant ce relevé (seule trace : « mobile-friendly », `MODES_QUEUE_UX.md`).

**Le relevé** — profil iPad Pro 11 émulé par Chromium (tactile, portrait et paysage), 18 pages,
lecture seule sur le live, compte `wama_ui_smoke_v3`. Toutes en 200, **zéro erreur console,
aucun débordement horizontal**. Les défauts sont ailleurs :

| axe | mesuré | domicile |
|---|---|---|
| mise en page | trois colonnes fixes : centre 346 à 394 px sur 834 en portrait, 626 sur 1194 en paysage ; canvas du studio 158 px en portrait ; barre du haut qui se chevauche en portrait | `WAMA_VOLETS §9.5` |
| glisser au doigt | ✅ explorateur → app (jsTree : toucher pour sélectionner puis glisser, `filemanager.js:261`) · ✅ studio : relier deux ports (toucher, toucher) · ❌ studio : ajouter un nœud, défiler, déplacer, pincer · ❌ file `wama-queue-dnd` (fusionner, réordonner, sortir d'un lot) : le glisser ne démarre jamais, testé sur transcriber, imager, converter · ❌ éditeur du transcriber (lu dans le code, non joué) : onde, frontières et ordre des segments | brique de gestes à créer (étape 3) |
| cibles | presque toutes sous 44 px (59 sur 66 au transcriber) ; sous 24 px : 16 au transcriber, 12 à l'anonymizer, ports du studio à 11 px | étape 1 |
| survol | boutons-icônes expliqués par la seule infobulle : 16 à 24 par app, 45 à la médiathèque ; 14 règles CSS qui ne montrent une action qu'au survol (actions des cartes de la médiathèque, import d'un résultat de recherche, plein écran de l'aperçu) | étape 1 |

**L'ordre proposé** :
1. ✅ **Une règle commune pour les écrans tactiles** — **LIVRÉE le 2026-10-12** :
   `common/css/wama-touch.css`, montée par `base.html` en dernier, critère unique
   `(pointer: coarse)` ; convention `.wama-reveal-host` / `.wama-reveal` pour ce qui n'apparaît
   qu'au survol (montré aussi au clavier, toujours au doigt) ; forme d'emploi :
   `WAMA_APP_CONVENTIONS §23`, garde `tests_touch`. **Mesuré**, mêmes 16 pages en iPad portrait,
   1 247 cibles hors libellés et liens dans le texte (que la norme exempte) : sous 24 px
   **109 → 0**, sous 44 px **1 152 → 601** ; les deux pages du Lab, passées après, n'ajoutent
   aucune cible sous 24 px. Ce qui reste à 24-43 px est VOULU (cases, interrupteurs, curseurs au plancher de 24 ; lignes de l'explorateur à 32, la
   variante `large` de jsTree) ; aucun débordement horizontal, volets ouverts ou repliés ; à la
   souris, rien ne change (process 19 × 15, interrupteur 32 × 16, lignes à 24). Défaut induit
   trouvé et corrigé au passage : la saisie de l'assistant écrasée à 18 px par ses boutons
   agrandis (elle prend désormais sa ligne au doigt), la barre de zoom du studio rognée.
   ⚠ Précision du relevé du 10/10 : sur les « 14 règles » de survol, **quatre sites** cachaient
   vraiment une action (aperçu plein écran — défini DEUX fois, dans `media-preview.css` et
   `filemanager.css`, fusionnés —, actions et import de la médiathèque, pastille de la
   frontière) ; les autres changeaient l'apparence de l'élément survolé lui-même, ou venaient
   des bibliothèques tierces. ⏳ **Reste** : les boutons-icônes qui ne s'expliquent que par leur
   infobulle (`title`, invisible au doigt) — à traiter avec les gestes (étape 3).
   ✅ Traité à l'étape 3 (2026-10-16) : l'appui long sur une commande montre son `title`.
2. ✅ **Les volets et les barres** — **LIVRÉE le 2026-10-12** (le repli manuel par la
   frontière l'était le 10/10) : deux **contextes de largeur** sous le `lg` de Bootstrap
   (volets repliés d'office, un seul ouvert, mémoire à part — le choix fait en grand n'est
   jamais écrasé), volet ouvert qui POUSSE le centre plutôt qu'un tiroir qui le recouvre (glisser
   de l'explorateur, clic sur une card : le centre reste vivant) ; **barre du haut et pied** en
   grilles `1fr auto 1fr`, libellés effacés derrière leur icône par requête de conteneur.
   **Mesuré**, 6 pages × 6 profils : chevauchements de la barre **33/36 → 0** (le défaut existait
   aussi au BUREAU, dès 1 280 px volets ouverts), pied recouvert → 0, centre en portrait 394 →
   834 px. Gardes : `tests_panel_toggle` (amorce + brique jouées dans V8) et le scénario nocturne
   `common.layout.tablet`, vérifié rouge sur l'ancienne mise en page. Détail et raisons :
   `WAMA_VOLETS §9.5`.
3. ✅ **Une brique commune de gestes au pointeur** — **LIVRÉE le 2026-10-16** :
   `common/js/wama-gestures.js` (`WamaGestures`), montée par `base.html`. Trois choses :
   - **suivre un pointeur** (`WamaGestures.track`) sur une surface qui dessine elle-même :
     glisser avec seuil (un appui qui tremble reste un clic), PINCER à deux doigts ; Pointer
     Events, donc souris, stylet et doigt par le même code. Adoptée par le **studio** (nœud,
     fond, pincement) et l'**onde** de l'éditeur du transcriber (vue, borne — saisie à 16 px au
     doigt contre 6 à la souris —, lecture, mini-carte, pincement) : plus aucun
     mousedown/mousemove/mouseup chez eux ;
   - **le glisser HTML5 au doigt**, sur tout `[draggable="true"]` : appui long puis le doigt bouge
     → `dragstart`, `dragover` sous le doigt, `drop` seulement si accepté, `dragend`, avec un
     `dataTransfer` réel et une vignette qui suit ; la liste défile au bord. La **file**
     (`wama-queue-dnd`), la **palette** du studio et l'**ordre des segments** marchent au doigt
     SANS une ligne de plus chez eux. À la souris, la brique ne fait rien (glisser natif) ;
   - **l'appui long** : sur une commande qui porte un `title`, son INFOBULLE (le reste de l'étape 1)
     sans déclencher la commande ; ailleurs, un `contextmenu` — le menu de card et celui de l'arbre
     s'ouvrent comme au clic droit, ce que l'iPad n'offre pas ; sur ce qu'on glisse, l'appui long
     SOULÈVE : bouger glisse, relâcher ouvre le menu. Un appui seulement lent, qui n'a rien
     montré, garde son clic ; les champs de saisie gardent leur appui long natif.
   **Le cam_analyzer n'avait rien à porter** : ses deux glisser sont un dépôt de FICHIERS depuis
   le bureau et un marqueur Leaflet (qui gère le doigt lui-même). L'explorateur non plus
   (jsTree, ✅ au relevé).
   **Mesuré** sur de VRAIS événements tactiles (protocole de Chromium, iPad portrait) — scénario
   nocturne `common.gestures.touch`, écritures du navigateur interceptées : catalogue → canvas
   (+1 nœud), nœud déplacé, fond défilé, pincement 100 → 250 %, appui long « Zoomer » → infobulle
   sans zoomer ; card glissée sur une autre (cadre de fusion), lâchée dehors sans envoi, appui
   long → menu de card, appui long ⚙ → « Paramètres » sans modale ; onde pincée ×1,0 → ×4,7,
   lecture déplacée au toucher, segment glissé sur un autre (cible désignée). **Contre-épreuve**
   (brique remplacée par une coquille de même API) : les **dix** gestes rouges — dont ⚙ qui ouvre
   sa modale et « Zoomer » qui zoome à l'appui long. **À la souris rien ne change** : les neuf
   scénarios existants qui touchent ces pages verts sur le code neuf (`common.history.studio`,
   `transcriber.queue_dnd`, `common.correction_conflict`…), et une sonde souris (nœud, fond aux
   boutons gauche et du milieu, molette, désélection, onde glissée / cliquée / molette) 13/13.
   Garde : `tests_gestures` (la brique jouée dans V8 sur un faux DOM : séquence du glisser, refus
   du dépôt, balayage qui reste un défilement, menu, infobulle, clic gardé ou retenu ; `track` :
   seuil, boutons, pincement ; et aucun code tactile dans les pages). Forme d'emploi :
   `WAMA_APP_CONVENTIONS §23`.
   *Revérification sur le live relancé (même jour)* : le glisser du catalogue a échoué une fois
   sur cinq — le catalogue du studio se redessine à sa seconde réponse réseau, parfois PENDANT
   l'appui long, et l'élément tenu, retiré de la page, ne faisait plus remonter les mouvements du
   doigt jusqu'au document. La brique les écoute désormais aussi sur l'élément touché (garde V8
   `test_the_drag_survives_the_page_redrawing_the_held_element`, rouge sur la brique d'avant) ;
   3/3 verts sur le live ensuite.
   *Couverture des gestes complétée (même jour, question de Fabien : « tous les tests
   nécessaires, y compris les gestes utilisateurs ? »)* — la souris n'était gardée que par une
   sonde jetable. Nouveau scénario nocturne **`common.gestures.mouse`**, la garde du PC : studio
   (catalogue au glisser natif, nœud, fond aux boutons gauche et du milieu, molette, désélection),
   file (survol commun, case au clic, à Espace, plage Maj, décocher), onde (molette, glisser,
   clic), cloche (repos / survol) — 19/19 sur le live, contre-épreuve (brique vide, file et
   feuille d'avant la case) rouge sur chaque geste qui en dépend. `common.gestures.touch` gagne
   l'appui long sur l'ARBRE, la cloche au doigt, deux cases touchées, la liste qui défile au bord
   pendant un glisser et l'outil Bornes. Il a trouvé trois défauts de la brique, corrigés et
   gardés en V8 (chacun rouge sur la brique d'avant) : (1) au bas de l'écran le doigt est sur le
   PIED fixe et la page ne défile pas (son conteneur, si) — le défilement au bord ne se
   déclenchait jamais ; c'est désormais la liste de l'élément tenu qui défile ; (2) les entrées
   de l'arbre portent leur nom en `title` : l'appui long y montrait ce nom au lieu du MENU — un
   `title` qui redit le texte visible n'explique rien ; (3) la durée d'un appui se lit aux
   horodatages des événements, pas à la minuterie : sur une page occupée, un toucher bref passait
   pour un appui long et perdait son clic. Un faux rouge de l'instrument aussi, élucidé par trace :
   une borne lâchée EN MOUVEMENT lance une inertie, et le navigateur prend le toucher suivant
   pour l'arrêter, sans clic — le scénario immobilise le doigt avant de le lever, 4/4.
   ⏳ **Reste** : la sélection MULTIPLE de la file au doigt (aujourd'hui Ctrl/Maj ; au doigt on
   porte une card — les actions de groupe de l'inspecteur restent atteignables par le clavier) ;
   un essai sur une vraie tablette (ci-dessous).
   ✅ *Sélection multiple au doigt : soldée le jour même* par la CASE de sélection des cards
   (demande de Fabien, « comme dans Suno ») — cocher ajoute, comme Ctrl+clic, à la souris comme
   au doigt (`CARD_DESIGN §3bis`). Reste l'essai sur une vraie tablette.

**Ce que le relevé ne dit pas** : c'est Chromium qui émule, pas Safari sur un vrai iPad — Safari
gère peut-être le glisser HTML5 natif par appui long ; un essai sur une vraie tablette tranche ce
seul point. Les pages du Lab n'ont pas été passées (adresses non résolues par la sonde) ;
l'éditeur du transcriber a été lu, pas joué.
*(2026-10-16 : l'éditeur est désormais joué, au doigt et à la souris. Le glisser natif de Safari,
s'il démarre, est écarté pendant un appui suivi par la brique — deux glisser du même élément se
marcheraient dessus ; l'essai sur un vrai iPad reste le seul juge de ce point.)*

**Relevé du 2026-10-28 — DE L'ÉCRAN 21:9 AU TÉLÉPHONE** (question de Fabien : « toute l'UI de
WAMA sera bien propre quel que soit l'écran : grand écran incurvé, plusieurs écrans juxtaposés,
tablette, smartphone ? »). 8 pages (accueil, transcriber, imager, anonymizer, journal, calendrier,
médiathèque, studio) × 8 écrans émulés (3 440 × 1 440 et 2 560 × 1 080 en 21:9, 2 560 × 1 440 à
l'échelle 1,5, 1 920 × 1 080, portable 1 366 × 768, tablette paysage et portrait, téléphone
390 × 844), mesures de `common.layout.tablet` plus les éléments qui sortent de la fenêtre :
- **du portable au 21:9 : rien à reprendre** — ni chevauchement de la barre ou du pied, ni
  défilement horizontal, ni élément hors de la fenêtre ; le centre s'élargit (2 800 px en 21:9).
- **tablette** : propre (un libellé de 10 px hors du cadre à l'anonymizer en paysage — élucidé et
  corrigé plus bas).
- **téléphone** : aucun défilement horizontal, mais trois débordements : le pied (« Disque »
  coupé de 66 px) — ✅ corrigé le jour même, sous 576 px le titre laisse sa place et les jauges ne
  gardent que leur pourcentage ; ✅ les boutons du chat de l'accueil (réglages, avatar : jusqu'à
  140 px hors de l'écran) passent sous le titre ; ✅ la barre du calendrier (FullCalendar : vues
  semaine et jour, 150 px) passe à la ligne — tous deux le même jour, à la demande de Fabien.
- **plusieurs écrans** : une fenêtre par écran, et depuis le même jour un panneau s'ouvre « dans une
  autre fenêtre » (`WAMA_VOLETS §3-ter`). ⚠ Un canevas dessiné pour la densité de pixels de la page
  peut paraître flou sur un écran d'une autre densité.
- ✅ **Le relevé est devenu un scénario nocturne, `common.layout.screens`** (le même jour, accord
  de Fabien) : les 8 écrans × l'accueil, le journal, le calendrier et l'index de chaque app que
  WAMA découvre (`discoverable_apps` — jumelles comprises, 28 pages, 224 mesures ; les pages du
  monde Lab n'en sont pas). En plus des mesures de `common.layout.tablet`, tout élément VISIBLE
  hors de l'écran ; ce qu'un ancêtre coupe exprès (`overflow: hidden`, un texte abrégé) n'en est
  pas, ce qui fait défiler son conteneur de côté, si. Sa première passe en a trouvé deux de plus,
  corrigés : le chevron de la card « Nouvel élément » hors de l'écran au téléphone (sa rangée passe
  désormais à la ligne, `_new_item_card(_v4).html`) et un libellé de réglage de l'anonymizer
  interdit de passer à la ligne, qui débordait du volet en tablette paysage. Contre-épreuve : le
  défaut du pied remis dans le navigateur → rouge. Un vrai téléphone et un vrai écran incurvé
  restent les seuls juges de leur rendu.

---

## 28. THÈMES — sombre, clair, UGE… (ouvert le 2026-10-17, demande de Fabien)

> *« On commence le chantier de thème »* — après le contrôle de contraste (`WAMA_VERIFICATION
> §10`), qui devait tenir quand WAMA aurait plusieurs thèmes ou modes (« sombre / clair / UGE /
> etc »). Ce paragraphe est le domicile du chantier ; il prolonge la recommandation « Voies
> alignées » (début du document : `data-bs-theme` de Bootstrap 5.3 + tokens CSS dans `common/`)
> et `CARD_DESIGN §9.3` (tokens des tuiles).

**Le modèle, posé le 2026-10-17 :**
- **Déclaration** : `wama/common/themes.py` — `THEMES` (clé, libellé, mode natif de Bootstrap),
  `DEFAULT`, `theme_for(request)`. Registre `themes` (DÉRIVÉ, page Registres). Le contexte
  (`context_processors.theme`) le passe à toute page ; `base.html` le pose sur `<html>` :
  `data-wama-theme` (les tokens) et `data-bs-theme` (le mode de Bootstrap).
- **Valeurs** : `common/css/wama-theme.css`, chargé avant toute autre feuille — un bloc
  `:root[data-wama-theme="<clé>"]` par thème, le thème par défaut aussi sur `:root` seul (une page
  hors de `base.html` reste lisible). Un composant ne pose plus de couleur, il lit un token
  (`var(--wama-text-label)`).
- **Mesure** : `common.contrast` joue chaque thème déclaré (`WAMA_VERIFICATION §10`).
- **Garde** (`tests_theme`) : chaque thème déclaré définit CHAQUE token ; aucun bloc sans thème
  déclaré ; aucun `var(--wama-…)` sans repli qui ne soit défini quelque part ; les fichiers portés
  restent à zéro couleur ; et le **budget des couleurs écrites en dur**, égal à la mesure, qui ne
  peut que descendre — **862** dans les feuilles CSS, **883** dans les gabarits au 2026-10-17
  (`app_modern.css` en tête, 163). Hors budget, chacun avec sa raison : `wama-theme.css` (le
  domicile), une copie de Bootstrap, les documents EXPORTÉS (palette `prefers-color-scheme`), les
  maquettes rangées en `docs/`. Le JS n'y est pas : ses couleurs sont surtout des palettes de
  dessin (canvas, graphes), mesurées au rendu.

**Ce que le premier palier a livré (2026-10-17)** : le socle ci-dessus et un premier adopteur, la
**card commune** (`wama-card-v3.css`, 17 couleurs → 0), dont les libellés faibles sont remontés
(`--wama-text-label`, 6,0:1 — décision de Fabien).

⚠ **Constat qui ordonne la suite** : le sombre d'aujourd'hui est PEINT À LA MAIN sur un Bootstrap
en mode CLAIR — d'où `bootstrap='light'` dans sa déclaration. Mesuré : poser `data-bs-theme="dark"`
sur les 30 pages de `common.contrast` ne change aucun rapport (un lien y gagne : `#0d6efd` →
`#6ea8fe`) et rien de visible sur les pages capturées — mais ces pages ne montrent pas les états
INTERACTIFS que le mode natif repeint : alertes (une `alert-warning` devient sombre, et l'exception
`btn-outline-dark` de `tests_contrast` deviendrait fausse), champs de formulaire, tableaux, modales,
listes déroulantes.

**Ordre retenu :**
1. ✅ Socle + card commune (ci-dessus).
2. ✅ **Basculer le sombre sur le mode natif** (`bootstrap='dark'`, 2026-10-17, GO de Fabien).
   *Mesuré avant de trancher* (site réel, lecture seule) : 166 états — les 30 pages de
   `common.contrast`, leurs menus déroulants ouverts, chacune de leurs modales ouverte tour à
   tour —, styles calculés de chaque élément visible comparés entre les deux modes (même DOM,
   transitions coupées) et contraste axe des deux modes. Aucun texte illisible ni avant ni après ;
   75 sortes de changements (3 087 éléments), presque tous des gains : liens `#0d6efd` → `#6ea8fe`,
   `code` éclairci, séparateurs et menus déroulants sombres (celui de la page Users était BLANC),
   onglets, croix `btn-close` blanche d'office. **Un seul défaut** : les alertes — `app_modern.css`
   forçait sur toutes les variantes le texte « emphasis » du mode CLAIR, en `!important` ; leur fond
   suivant le mode, `alert-secondary` des modales de lot (composer, describer) tombait à **1,88:1**.
   Les huit blocs deviennent une règle qui lit `--bs-alert-color` (mêmes valeurs en mode clair,
   justes en sombre) ; garde `tests_theme.ModeFollowingComponentsTest`. Le `btn-outline-dark` posé
   dans une alerte du transcriber devient `btn-outline-warning` (son exception de `tests_contrast`
   tombe), et `bg-body` sort des fonds clairs de la garde de code. Ce que la mesure ne voyait pas,
   relu dans le code : toasts et accordéon portent des fonds fixes (`bg-success`, `bg-dark`), aucune
   infobulle ni popover Bootstrap n'est employée. Joué ensuite sur serveur éphémère :
   `common.contrast` vert, plus aucun faible dans les modales, `transcriber.preview` et
   `anonymizer.preview` verts. Budget CSS 862 → 854.
3. ✅ **Porter les feuilles communes** sur les tokens (2026-10-18, GO de Fabien) — les seize
   feuilles de `common/css/` sauf `wama-catalog.css` (en cours dans une autre session à ce
   moment-là), ~560 couleurs : budget CSS 854 → **284**, ce qui reste est aux APPS (studio,
   gestionnaire de fichiers, présentation, enhancer, Lab) et à `wama-catalog.css`.
   *La règle du portage* : il ne change AUCUN rendu — chaque couleur prend un token dont la valeur
   sombre est la sienne au caractère près. Une couleur de la palette Bootstrap employée pour son
   sens lit la variable de Bootstrap (`--bs-primary`, `--bs-danger-rgb`…) ; un VOILE translucide
   lit les canaux d'un token (`rgba(var(--wama-overlay-rgb), .06)`, `--wama-accent-rgb`,
   `--wama-collab-rgb`…) au lieu d'un token par opacité — un thème clair inverse
   `--wama-overlay-rgb` et tous les voiles clairs suivent ; le reste prend un token NOMMÉ par son
   rôle, par section (visionneuse — `--wv-*` devenues des alias —, notifications, surfaces,
   réglages, assistant…). Les valeurs voisines (`#e5e7eb` / `#dee2e6`, `#198754` / `#28a745`…)
   restent distinctes : les fondre est une décision de charte.
   *Une seule famille de changements, VOLONTAIRE* : les textes gris `#6c757d` / `#7a838c` (3,3 et
   4,0:1 — la règle « jamais un gris moyen sur fond sombre », celle des libellés de la card), et
   `#555` / `#6b7280` d'un aperçu vide et d'un compteur, passent sur `--wama-text-label` (6:1) —
   état de l'assistant, heure du lecteur audio, onglets de port, titre de section de l'inspecteur,
   menu de card, filtre vide…
   *La preuve, à deux étages* : (1) statique, à chaque remplacement — l'outil de portage RÉSOUT
   le token lu (WAMA ou Bootstrap, mode sombre) et exige la valeur remplacée canal par canal,
   sinon rien n'est écrit ; (2) au navigateur, sur le site réel — les styles calculés de chaque
   élément visible (et de ses pseudo-éléments) comparés entre les feuilles de HEAD et les feuilles
   portées : 166 états (30 pages, menus ouverts, chaque modale), plus 41 rejoués DANS LE MÊME
   CHARGEMENT (feuilles permutées en place) pour neuf pages dont les données avaient bougé entre
   deux passages — **seul écart : l'état de l'assistant, une des remontées volontaires**. Ce que
   la preuve navigateur ne voit pas (pages d'édition, états non ouverts) repose sur l'étage 1.
   *Garde* : les seize feuilles inscrites à zéro couleur (`tests_theme.TOKENISED`), chaque token
   de canaux vaut trois entiers ; l'instrument a été affûté dans le même geste (une valeur citée
   en commentaire, une couleur aux canaux lus d'une variable ne comptent plus).
   ✅ *Feuilles d'APPS* (2026-10-18, GO de Fabien) : arbre de fichiers et volets
   (`filemanager.css`), Studio, Cam Analyzer, `wama-catalog.css`, accueil — 186 couleurs, mêmes
   règles et même double preuve ; sections neuves de `wama-theme.css` par app (`--wama-fm-*`,
   `--wama-studio-*`, `--wama-cam-*`, `--wama-cat-*`), un `--wama-indigo` partagé (arbre et
   canevas). Remontés à `--wama-text-label` dans le même geste : `#718096` de l'arbre (aide,
   chargement, substitut ; 4,2 et 4,0:1), `#6f7890` des sous-groupes de la palette du Studio
   (3,8:1) et `#6c757d` de la zone de dépôt et du libellé de navette du Cam Analyzer. Preuve
   navigateur rejouée DANS LE MÊME CHARGEMENT (feuilles permutées en place, serveur éphémère : la
   prod était arrêtée) sur 178 états — les 30 pages, le Studio, le Cam Analyzer, menus et modales :
   seuls écarts, ces remontées. **Deux feuilles MORTES supprimées au lieu d'être portées** (`REMOVAL_LEDGER` R145, R146) :
   `enhancer/css/style.css`, plus chargée depuis le 2025-12-13, et `composer/css/index.css`, jamais
   chargée. Budget CSS 284 → **54**.
   ⚠ *La présentation* (`wama-presentation.css`, 54) est une page AUTONOME : elle n'étend pas
   `base.html`, donc ne recevait pas `wama-theme.css`. Ses trois gabarits (présentation,
   architecture, archive v2) le chargent désormais avant sa feuille — garde
   `tests_theme…test_a_standalone_page_loads_the_tokens_before_a_sheet_that_reads_them`, contre-épreuve
   sur HEAD : les trois relevés. Sa feuille portée (tokens `--wama-pres-*`) n'a suivi qu'une fois
   les workers nés APRÈS l'édition des gabarits (relance de 12:06, gabarits de 11:53) : un
   gabarit est mis en cache par worker, et une feuille portée servie avec l'ancien gabarit aurait
   rendu la scène sans couleurs. Preuve : les trois pages RENDUES par leurs vues (le compte de test
   n'y a pas accès), feuilles permutées dans le même chargement — 2 003 éléments, **0 écart** ;
   contre-épreuve, sans `wama-theme.css` presque tous changent. **Budget CSS 0** : plus aucune
   feuille de WAMA n'écrit de couleur.
   ✅ *Les styles des PAGES* (2026-10-18, GO de Fabien) — blocs `<style>`, bloc `app_styles`,
   attributs `style=` et couleurs de DESSIN des `<script>`, dans 66 gabarits. L'instrument d'abord
   affûté : dans un gabarit, un commentaire se retire dans son langage (un `accept="video/*"`
   ouvrait un « commentaire » CSS qui avalait la page) — **871** couleurs, et non 795. Tokens par
   FAMILLE plutôt que par page : la palette « nuit » des pages du compte et d'Apps
   (`--wama-night-*`), les TONS des pastilles des pages catalogue (`--wama-tone-*`, `--wama-cat-*`),
   les natures de souvenir partagées avec les skills (`--wama-kind-*`), le lecteur de doc, la
   médiathèque, le model manager, l'éditeur du transcriber (qui retombe sur `--wama-edit-*`), la
   coquille des apps, la présentation v1 archivée. Un canvas ou un graphe Chart.js ne lit pas
   `var(--…)` : brique commune **`WamaApp.themeColor(token[, alpha])`** (`wama-app-base.js`), qui
   rend la valeur du thème actif (Face Analyzer). Remontés à `--wama-text-label` dans le même
   geste : les gris écrits dans les pages (`#6c757d`, `#555`, `#666`, `#6b7c89`, `#6c7a8a`), soit
   les derniers faibles de `WAMA_VERIFICATION §10` — de 57 à 4, ceux qui restent sont des
   composants Bootstrap et une couleur de donnée. Les pages autonomes qui lisent désormais les
   tokens (démo des modes, présentation et architecture v1) chargent `wama-theme.css` ; la garde
   des pages autonomes suit aussi leurs styles propres et leurs `{% include %}` (contre-épreuve :
   les deux archives v1 de HEAD relevées). *Preuve* : statique à chaque remplacement (même outil,
   étendu aux gabarits) ; au navigateur, chaque page RENDUE deux fois, par le code de HEAD (worktree
   jetable) et par l'arbre, puis comparée JS coupé (même DOM) — 39 pages, ~47 000 éléments, seuls
   écarts les remontées ; Apps, dont une section dépend de l'ordre des rendus, rejouée en premier
   rendu de deux processus. JS actif : aucune erreur de console, `themeColor` juste sur chaque page.
   Non couverts au navigateur (vérification statique seule) : l'éditeur du transcriber (aucune
   transcription au compte de test), Users et la matrice d'accès (refusées). **Budget gabarits
   0** : plus aucune couleur écrite dans WAMA, hors documents exportés et maquettes de la doc.
   ⏳ *Reste* (`WAMA_VERIFICATION §10`) : les boutons Bootstrap « outline » sur fond sombre
   (Apps, Profil) — une règle commune, décision de charte ; la couleur d'un événement du calendrier.
4. ✅ **Le thème CLAIR** (2026-10-18, demande de Fabien : « on passe au second thème clair
   d'abord », l'UGE ensuite, charte reçue) — `Theme('light', 'Clair', bootstrap='light')`.
   *Le sombre était aussi écrit dans les CLASSES* : ~1 400 `bg-dark`, `text-light`, `text-white(-50)`,
   `table-dark`, `btn-outline-light`, `dropdown-menu-dark`, `btn-close-white`, `navbar-dark` dans
   117 gabarits, JS et Python, portés par script vers leurs équivalents qui suivent le mode
   (`bg-body`, `text-body-emphasis`, `text-body-secondary`, `.table` seule, menu et croix natifs,
   `link-body-emphasis`, et une variante commune `btn-outline-emphasis`) — un texte blanc posé sur
   un fond de palette fixe (badge, toast, bouton plein) reste blanc. Le mode sombre NATIF du
   Bootstrap 5.3.0 de WAMA est plus terne que les classes `-dark` retirées (tables et menus en
   #adb5bd, texte secondaire à 4,9:1) : `.table`, `.dropdown-menu`, la barre du haut et
   `text-body-secondary` portent donc, lues sur les tokens, les valeurs de `table-dark`,
   `dropdown-menu-dark`, `navbar-dark` et du `text-white-50` éclairci — un seul menu dans WAMA, celui
   de la barre du haut. Le pied de page lit `--wama-footer-bg`, l'aperçu de la card du transcriber
   rejoint la zone commune `wcv3-preview`.
   *Les valeurs ne sont pas peintes à la main* : le clair est le **miroir de luminance** du sombre
   (`wama/common/theme_mirror.py`, Y' = 0,0525/(Y+0,05) − 0,05, teinte et chroma gardées), qui
   conserve EXACTEMENT chaque rapport de contraste WCAG — un texte lisible en sombre l'est en clair,
   la hiérarchie des gris aussi. Exceptions DÉCLARÉES avec leur raison dans `themes.py` :
   `LIGHT_SURFACES` (structure sur le Bootstrap clair : #fff, #f8f9fa…, jamais plus sombres que
   leur miroir), `LIGHT_FIXED` (ombres, papier, vidéo, carte, présentations autonomes, et les
   couleurs VIVES — accent, états, palette des badges — avec le texte qu'on y pose : leur
   identité ne change pas ; lues comme TEXTE, quatorze d'entre elles passent par un jumeau `-text`
   qui suit le miroir), `LIGHT_HAND` (`--wama-data-ink` : une couleur de DONNÉE, celle d'une app,
   assombrie de moitié quand elle est lue comme texte). Bootstrap clair : `text-warning`,
   `text-info` et leurs boutons à contour lisent la teinte « emphasis » du mode, le lien le miroir
   de `--wama-link`. Une région peut FIXER son thème (`data-wama-theme` + `data-bs-theme` : l'encart
   au dégradé de l'accueil) — les blocs ne sont plus limités à `:root`.
   *Gardes* : `tests_theme.LightThemeIsTheMirrorTest` (chaque token clair = le miroir, ou déclaré ;
   chaque exception nomme un token ; contre-épreuve de la règle elle-même) ;
   `tests_contrast.LightTextNeedsADarkBackgroundTest`, la forme symétrique annoncée — un texte clair
   fixe exige un fond sombre fixe dans sa liste de classes, et aucun fond sombre n'est plus écrit
   dans une classe (trois exemptions, fond venu d'un parent, chacune avec sa raison).
   *Preuves* : (1) sombre inchangé — 39 pages RENDUES par HEAD (worktree) et par l'arbre, feuilles
   servies de chaque côté, ~43 000 éléments : seul écart `text-light` #f8f9fa → #fff (cinq pages
   aux données qui suivent le code comparées par alignement des éléments) ; (2) `common.contrast`
   joue les DEUX thèmes, 60 pages : aucun texte illisible ; en clair, il est resté deux familles
   faibles, puis plus que les événements du calendrier (couleur de donnée, déjà faibles en sombre).
   ⏳ *Reste* : ~~choisir son thème (étape 5)~~ (✅ 2026-10-19) ; les boutons « outline » faibles et la couleur d'un
   événement (charte) ; ~~le thème UGE, qui partira de la charte (`claude/Charte_Gustave_Eiffel/`)~~
   (✅ 2026-10-19, étape 6).
5. ✅ **Le choix de l'utilisateur (2026-10-19)** — *« ok pour le Profil avec Auto »* (Fabien).
   *Où* : la page **Profil**, carte « Apparence », à côté de la langue et des unités — une
   préférence qu'on règle une fois ; la barre du haut reste aux gestes fréquents (mode simplifié,
   cloche). Le « menu du compte » prévu ici n'a pas été retenu.
   *Quoi* : **Automatique (suit le système)**, puis chaque thème déclaré (`themes.choices()` : la
   liste s'allonge seule avec UGE). ~~Automatique, le défaut de tout compte~~ → **le SOMBRE est le
   défaut** de tout compte et du visiteur sans compte (Fabien, 2026-10-19, le soir même : *« la
   plupart des gens ont leur système en clair, or le thème sombre est plus agréable
   actuellement »*) ; Automatique se choisit.
   *Comment* : un réglage durable `user_settings` (app `common`, nom `theme` — pas de migration),
   lu par `theme_choice(user)` ; un choix qui n'est plus déclaré retombe sur Automatique. Le serveur
   pose le thème d'un choix explicite ; « Automatique » ne se résout que dans le navigateur
   (`prefers-color-scheme`) : `common/js/wama-theme.js`, chargé SYNCHRONE dans le `<head>` avant
   toute feuille (pas d'éclair), lit `themes.declared_for_pages()` (`#wama-theme-declared`) et
   suit le système s'il change page ouverte. Au Profil, le choix se pose sur place
   (`WamaTheme.apply`) puis s'enregistre (`accounts:profile-theme`).
   *Gardes* : `tests_theme.ThemeChoiceTest` (défaut, choix lu par toute page, refus, choix périmé,
   route et carte du Profil, ordre dans `base.html`) et `ThemeScriptTest` (le script dans V8 :
   Automatique suit le système et ses changements, un choix explicite non ; contre-épreuves —
   écoute retirée, résolution retirée — rouges). Smoke navigateur sur le serveur éphémère : les
   deux modes du système, le changement page ouverte, le choix enregistré, aucune erreur JS.
   ~~⚠ *Conséquence* : Playwright émule un système CLAIR par défaut — les captures nocturnes
   (vignettes des briques UI, vidéo des gestes) passent en clair pour le compte de test~~ —
   **soldé par le défaut sombre** (Fabien : *« garde le sombre pour les captures nocturnes »*) :
   le compte de test ne choisit rien, il reçoit le sombre quel que soit le système que Playwright
   annonce. Garde : `test_nothing_chosen_means_dark_whatever_the_system`.
6. ✅ **Thèmes DÉRIVÉS d'une charte : Université Gustave Eiffel et La Suite numérique**
   (2026-10-19 — Fabien : *« on passe au thème UGE ? J'aimerais aussi un thème la suite
   numérique »*). Un thème dérivé déclare sa base (`Theme.base = 'light'`) : il figure dans la
   LISTE DE SÉLECTEURS du bloc clair de `wama-theme.css`, en reçoit les 421 valeurs, et son propre
   bloc ne redéfinit que l'identité (~20 propriétés : accent, liens, indigo/violet, page, défilement,
   et la primaire de Bootstrap `--bs-primary*`). Quand le clair se régénère, les dérivés suivent.
   *Chartes* : `themes.CHARTERS` — UGE depuis `claude/Charte_Gustave_Eiffel/…V2-4.pdf` p. 7
   (principale indigo #2f2a85 Pantone 2746C, dix secondaires, gris de page #f1f2f2 relevé sur ses
   pages) ; La Suite depuis **Cunningham**, son design system (github.com/suitenumerique/cunningham,
   **MIT**, un mode clair et un sombre), chaque couleur dans le rôle que Cunningham lui donne
   (fond de marque brand-550 #1167d4, texte de marque brand-700, lien brand-600, page gray-025).
   Les couleurs de SENS (succès, échec…) restent celles du clair. Polices non embarquées : TT Norms
   (UGE) est sous licence commerciale (nommée depuis, 6bis) ; Roboto Flex (La Suite) est libre, elle passerait par
   `tools/update_vendors.sh` (servie depuis, 6ter). Ni Marianne ni logo de l'État (réservés aux services de l'État).
   *Bootstrap* : 5.3.0 écrit #0d6efd EN DUR dans `.btn-primary`, `.btn-outline-primary`,
   `.nav-pills`, `.pagination` — `app_modern.css` les fait lire `--bs-primary`, teintes de
   survol/appui calculées comme Bootstrap (`color-mix` avec `--bs-black`, 15/20/25 %) : même rendu
   en sombre et en clair, seul écart l'anneau de focus du bouton plein (13,110,253 au lieu de
   49,132,253). Les autres composants (champs, cases, barres, menus) lisaient déjà `--bs-primary`.
   *Gardes* : `tests_theme.DerivedThemeTest` — le dérivé est dans la liste de sa base (un seul
   niveau), reçoit chaque token, chaque couleur de son bloc vient de sa charte (hex, `rgba`,
   canaux), une teinte déclarée est le mélange qu'elle dit, ses textes passent 4,5:1 sur le blanc
   et sur sa page ; contre-épreuves : une couleur étrangère relevée, le dérivé retiré de la liste
   ne reçoit plus que 16 tokens sur 421. `common.contrast` joue chaque thème déclaré.
   ⏳ *Reste* : ~~une variante SOMBRE de La Suite~~ ; ~~le logo de l'université dans la barre du
   haut~~ (✅ 2026-10-19, 6bis) ; boutons « outline » et calendrier (charte).
6bis. ✅ **La Suite en sombre, le logo et la police de l'UGE** (2026-10-19 — Fabien : *« oui pour
   le logo UGE et La Suite en sombre, mais la suite de base en version claire »* ; *« TT Norms est
   payé par l'UGE pour être utilisé »*).
   *La Suite sombre* : `lasuite-dark`, `base='dark'` — dans la liste de sélecteurs du bloc SOMBRE,
   avec les rôles du thème sombre de Cunningham (`.cunningham-theme--dark`) : page gray-900, fond de
   marque brand-550 sous un texte blanc (5,1:1), textes de marque brand-100/250/300, palette
   brand-350/450. `Theme.charter` nomme la charte d'un dérivé (les deux La Suite partagent la leur).
   La garde de contraste lit désormais les fonds de la BASE : le blanc en clair, les surfaces du
   sombre en sombre ; la primaire, fond d'un bouton plein, passe 4,5:1 sous son texte blanc — en
   sombre elle n'est pas lue comme texte (aucune couleur ne passe 4,5:1 des deux côtés).
   *Logo* : `Theme.logo` (le fichier fourni `WEB/logo_univ_gustave_eiffel_rvb.svg`, tel quel →
   `common/images/themes/logo-uge.svg`) ; la barre du haut pose le logo de chaque thème qui en a un
   (`theme_logos`, contexte), `filemanager.css` ne montre que celui du thème actif — le Profil
   change le thème sans recharger. Charte p. 9-12 : à gauche, à l'écart du logo WAMA (interdit :
   « un nouveau principe d'endossement »), couleurs d'origine (#171c8f dans le fichier — la p. 7
   annonce #2f2a85 pour le même Pantone : le fichier n'est pas retouché, « interdit de modifier les
   couleurs »), 26 px de haut = 126 px de large (minimum 25 mm ≈ 95 px) ; sous 780 px de barre, il
   s'efface au lieu de rétrécir (mesuré : à 781 px, 12 px d'écart de chaque côté, aucun débordement).
   *Police* : la licence fournie avec TT Norms est un contrat Monotype **poste unique** (§4 : pas
   sur un serveur dont les postes ne sont pas tous licenciés ; §7 : pas de distribution ; §9 : pas
   de conversion, donc pas de `.woff2`) et le dépôt est PUBLIC : la police est **nommée, jamais
   servie** — `--bs-body-font-family: "TT Norms Pro", "TT Norms", Tahoma, …` ; un poste où
   l'université l'a installée l'affiche, ailleurs Tahoma, le repli que donne la charte (p. 8).
   `themes.LICENSED_FONTS` + garde : aucun fichier de ces polices dans les dossiers statiques, aucun
   `@font-face` qui les déclare. ⏳ Si l'université détient une licence **web** (webfont), la
   servir hors dépôt (dossier non versionné, comme `AI-models`) : décision de Fabien.
   *Gardes* : `DerivedThemeTest` (dérivé du sombre compris), `ThemeIdentityTest` (logo servi et
   copié dans `staticfiles/`, règle d'affichage par thème, police nommée et non servie) ;
   contre-épreuves rouges : dérivé sombre retiré de la liste, lien trop sombre, couleur hors charte,
   règle du logo retirée ; la garde de police sur des sources écrites pour elle.
   ⚠ *Vécu* : `context_processors.theme` lisait `t.logo` — un worker qui n'avait pas encore importé
   le context processor l'a lu neuf avec l'ancien `themes` : toutes ses pages en 500 (96 erreurs
   journalisées de 23 h 02 à 23 h 05, rechargement de gunicorn à 23 h 18 sur accord de Fabien). Lu
   désormais par `getattr`.
6ter. ✅ **La police de La Suite, Roboto Flex** (2026-10-20 — Fabien : *« ok pour Roboto Flex par
   update_vendors. On laisse TT Norms uniquement si le poste en dispose »*). Paquet Fontsource
   `@fontsource-variable/roboto-flex` **5.3.0** (publié le 2026-07-19, **SIL OFL 1.1**), celui que
   Cunningham importe : `index.css` (axe de graisse, famille « Roboto Flex Variable ») et ses six
   sous-ensembles `.woff2` (~110 Ko en tout ; le navigateur ne tire que celui qu'il affiche, le latin).
   *Route* : section `roboto-flex` de `tools/update_vendors.sh`, qui accepte désormais des noms de
   section en arguments (`bash tools/update_vendors.sh roboto-flex` ne retélécharge que celle-là),
   puis `collectstatic` — essayé à blanc d'abord : ses deux autres copies étaient identiques à
   l'octet. *Déclaration* : `CHARTERS[…]['font']` (`family`, `stylesheet` ; UGE : `TT Norms Pro`,
   sans feuille) ; `themes.font_stylesheets()` → contexte `theme_font_sheets` → `base.html` charge
   chaque feuille sur toute page (une `@font-face` ne télécharge rien tant qu'aucun thème ne
   l'emploie, et le Profil change de thème sans recharger) ; les deux blocs La Suite posent
   `--bs-body-font-family: "Roboto Flex Variable", …`. *Garde* : `ThemeIdentityTest` — la famille
   de la charte est la première de chaque thème qui en vient, une police servie est tirée par la
   route, copiée à l'identique dans `staticfiles/`, déclare sa famille et des fontes présentes ; une
   police sous licence n'a jamais de feuille. Contre-épreuves rouges : police retirée du bloc
   sombre, copie servie absente, une fonte absente. *Mesuré* (serveur éphémère) : sous La Suite
   claire et sombre, la fonte latine est chargée (200) et appliquée ; sous Sombre et UGE, aucune
   requête de police. TT Norms reste nommée, servie seulement par un poste qui l'a (Fabien se
   renseigne sur une licence web).
7. 🔄 **Personnaliser son thème** (question de Fabien, 2026-10-19 : charte complète ? palettes à
   cliquer ? une image dont un LLM tire le thème ?) : toutes les voies produisent la MÊME chose,
   quelques couleurs-graines, et UN générateur en dérive le bloc avec les gardes ci-dessus
   (contraste ajusté jusqu'à 4,5:1) — jamais 421 tokens édités à la main. Ordre retenu :
   (1) ✅ palettes et couleur d'accent à cliquer au Profil (2026-10-20, ci-dessous) ; (2) ✅ import
   d'une CHARTE (PDF) pour un labo, une équipe, un établissement (2026-10-20, ci-dessous) — le LLM lit les valeurs dans le
   texte (comme la p. 7 de la charte UGE), un humain valide, le thème est partagé selon la portée
   (même héritage que la visibilité, `§29`) ; (3) ⏳ une image : la palette s'en extrait sans LLM
   (regroupement des couleurs en OKLab), le LLM ne sert au plus qu'à choisir les rôles. Les deux
   dernières voies ne produiront que de nouvelles GRAINES pour le même générateur.
   **Voie (1), livrée le 2026-10-20** (Fabien : *« puis la personnalisation des thèmes »*).
   *Déclaration* : deux thèmes `custom-light` et `custom-dark` (`Theme.generated`), « Personnalisé
   (clair) / (sombre) » au Profil, dans la liste de sélecteurs de leur base comme un dérivé — mais
   sans bloc dans `wama-theme.css` : le leur est GÉNÉRÉ. `themes.PALETTES` : onze couleurs d'accent
   à cliquer (la première, bleu, est celle d'un compte qui n'a rien choisi), toute autre au
   sélecteur de couleur. Réglage durable `user_settings` `common/theme_accent` à côté de
   `common/theme`. *Générateur* : `wama/common/theme_generator.py` — base + accent → les ~20
   propriétés d'un bloc de charte (accent, liens, primaire de Bootstrap et ses teintes, page teintée
   de 5-6 %) ; chaque couleur lue comme texte est assombrie (clair) ou éclaircie (sombre) jusqu'à
   4,5:1 sur chaque fond de la base et sur la page, la primaire jusqu'à 4,5:1 sous son texte blanc
   — un jaune devient ocre sur le clair, d'où la pastille qui montre la couleur OBTENUE. Les fonds
   sont lus dans `wama-theme.css`, jamais recopiés. *Service* : `themes.generated_css` → contexte
   `theme_generated_css` → `<style id="wama-theme-generated">` dans `base.html`, après les tokens ;
   au Profil, l'enregistrement (`accounts:profile-theme`, champ `accent`) rend le bloc, posé sur
   place. Une graine qui n'est pas `#rrggbb` est refusée (400) : rien de saisi n'entre tel quel
   dans la feuille. *Gardes* : `tests_theme.GeneratedThemeTest` — 366 graines (tout le cercle des
   teintes, clartés et saturations, noir, blanc, jaune pur) dans les deux bases, aucun texte sous
   4,5:1 ; le bloc ne pose que des tokens de sa base ; graine refusée ; servi sur toute page et
   seulement sous un thème généré ; ordre dans `base.html` ; le scénario de contraste pose le bloc
   (`ui_smoke_contrast.apply_theme`, exécuté sur une fausse page). Contre-épreuves rouges : lien
   non ajusté, graine non validée, thème retiré de la liste de sa base, scénario sans le bloc,
   `base.html` sans le bloc, contexte qui ne le sert pas. *Mesuré* : `common.contrast` sur les
   deux thèmes personnels, 60 pages, aucun texte illisible — mêmes points faibles que le Clair et le
   Sombre (événements du calendrier, boutons « outline ») ; smoke au Profil (serveur éphémère) :
   choix, pastille, sélecteur, autre page, retour à UGE, aucune erreur JS — réglages du compte de
   test restaurés à l'identique (il reste sans choix : captures sombres).
   **Voie (2), livrée le 2026-10-20** (Fabien : *« Oui, recharge gunicorn, puis on attaque la voie
   2 »*). *Lecture* : `wama/common/theme_charter.py`, en deux étages. Les RÈGLES relèvent les couleurs
   ÉCRITES (hexadécimal `#rrggbb`, triplets RVB/RGB), chacune avec les 120 caractères qui la
   précèdent ; le texte vient de la brique commune `extract_batch_file_text` (PDF, Word, texte). Le
   LLM local (`llm_chat`, modèle tiré par le catalogue) choisit PARMI ELLES la principale et propose
   le nom, la base et la police : une couleur qu'il rendrait sans l'avoir lue est refusée, et les
   règles reprennent la main (le libellé « Couleur principale » dans le contexte immédiat, sinon la
   première couleur franche) — elles la prennent aussi sans LLM. *Mesuré sur la charte UGE* (36
   pages) : 11 couleurs, principale #2f2a85, « Université Gustave Eiffel », TT Norms, base claire —
   3 fois sur 3 avec qwen3.5:4b, et la même principale par les règles seules. Deux pièges de
   l'extraction PDF, chacun tenu par un test : le libellé COLLÉ au code d'avant (`#ef7d00Couleur
   principale`, où `\b` ne voit pas de frontière de mot) et le code collé au mot qui suit (le « C »
   de « Couleur » pris pour un 7ᵉ chiffre). Le premier « principes » du document (page 2) faisait
   prendre le bleu nuit : seul un libellé PROCHE désigne une couleur. *Validation* : modale du Profil
   (bloc `extra_modals` de `base.html` — logée dans le contenu, son voile interceptait chaque clic,
   vu au navigateur), pastilles de la couleur OBTENUE, contexte de la couleur choisie, nom, base,
   police, portée. Rien n'est enregistré avant « Enregistrer et appliquer ». *Stockage et
   provenance* (`§29`) : `common.UserTheme` (`ScopedVisibility`, migration `common/0033`
   APPLIQUÉE) ne garde que les GRAINES (base, accent, police NOMMÉE — jamais servie) et la trace de
   la lecture (`source`) ; naît PRIVÉ à son auteur ; se partage par le service commun
   `sharing.partager` (qui reconnaît désormais le propriétaire `owner` d'un élément de catalogue) et
   les portées que `portees_offrables` offre ; un ADMIN seul le rend SYSTÈME (sans propriétaire,
   public, auteur et valideur gardés dans `source` — décisions a et b ; par
   `manifests.ownership.promote_owned_row`, la règle d'`ingest.promote` pour une LIGNE sans
   manifeste, ramenée là à la revérification du 2026-10-20) ; l'admin voit tout
   (`catalogue_visible_q`, décision c). Le registre `themes` passe en provenance `mixed`
   (`owner_model='common.UserTheme'`). *Choix* : `charter:<pk>` au Profil ; le thème posé est le
   personnalisé de SA base, avec ses graines (`themes.account_generated_css`) ; tout autre choix
   quitte la charte, et une charte retirée ramène à la couleur d'accent du compte. *Gardes* :
   `tests_theme.CharterThemeTest` (9 tests : relevé, libellé collé, choix du LLM borné, indice et
   typographie transmis, police nommée, parcours lecture → privé → partagé → promu → retiré avec
   quatre comptes, quitter la charte, place de la modale, refus de ce qui n'est pas une charte).
   Neuf contre-épreuves rouges : couleur
   inventée acceptée, libellé collé, code collé, police non vérifiée, chartes non filtrées par la
   portée, `partager` sans `owner`, promotion sans contrôle admin, choix qui garde la charte, modale
   dans le contenu. *Mesuré au navigateur* (serveur éphémère, vrai LLM) : import de la charte UGE,
   proposition juste, thème posé (primaire #2f2a85, « TT Norms » en tête), partage public, autre
   page, aucune erreur JS — thème créé supprimé et compte de test restauré à l'identique.
   ⏳ *Reste* : la voie (3), l'image ; une charte qui ne donne ses couleurs qu'en CMJN ou en
   Pantone (aucun hexadécimal ni RVB) n'est pas lue — la conversion CMJN → écran est approximative,
   à décider avant de la proposer. ⏳ *Écart consigné à la revérification du 2026-10-20* : le thème
   se PARTAGE par sa propre vue (`accounts.theme_charter_manage`, qui appelle bien le service
   `sharing.partager`), pas par le point d'entrée commun `common:share` ni sa modale — celui-ci ne
   connaît que les éléments de FILE (`PreviewRegistry`, cible cherchée par `user=`), et un élément de
   CATALOGUE (propriétaire `owner`, `owner_model` du registre) n'y a pas d'entrée. C'est le même
   manque que le « Partager » d'un pipeline (`§29`) : à combler une fois pour les deux, au point
   d'entrée commun, et la vue du thème s'y ralliera.
   **Les BANDES du thème UGE, le 2026-10-20** (Fabien : *« Pour le thème UGE, peux-tu t'inspirer
   du site web aussi pour l'améliorer : https://www.univ-gustave-eiffel.fr/. Je le trouve un peu
   fade (fond blanc) »*). *Relevé sur le site* (navigateur, couleurs CALCULÉES des zones) : des
   aplats indigo #2f2a86 pleine largeur, des bandes gris clair, un pied bleu nuit #0e273b, le rouge
   #d2213c des boutons d'appel et du trait sous chaque titre, TT Norms — toutes déjà des couleurs de
   la charte, au code près. Le thème ne redéfinissait que l'accent : la barre, les volets et le pied
   restaient ceux du clair. *Six tokens neufs*, les « bandes » de la page, déclarés dans les deux
   bases avec la valeur d'avant (`themes.LIGHT_FIXED` pour les fonds, miroir pour les textes) :
   `--wama-panel-head-bg` / `-text` (en-têtes « Explorateur », « Panneau »),
   `--wama-header-action-bg` / `-hover` (le bouton plein « Applications »), `--wama-tab-rule` (le
   trait de l'onglet actif, `var(--wama-accent)` par défaut, donc la couleur de chaque thème
   personnalisé), `--wama-footer-text` / `-muted`. Le bloc `uge` en fait l'indigo, le bleu nuit et
   le rouge du site, et passe en indigo les titres de section des volets (`--wama-fm-label`) ; le
   blanc entre à sa charte (texte sur les bandes). *Piège vu au navigateur* : le titre du pied
   était un `<small>`, et la règle `small` d'`app_modern.css` (`!important`) le laissait sombre sur
   le bleu nuit — c'est un `<span>` désormais, et le pied ne porte plus `text-body-secondary`.
   *Gardes* : `tests_theme.ThemeTokensTest` — le texte de chaque bande passe 4,5:1 sur son fond sous
   CHAQUE thème (fond translucide posé sur la page), et le pied lit ses couleurs du thème ; trois
   contre-épreuves rouges sur les vrais blocs altérés en mémoire, une sur le `base.html` d'avant.
   *Mesuré* (serveur éphémère) : scénario de contraste, 90 pages sous Sombre, Clair et UGE, aucun
   texte illisible ; captures : sombre et La Suite inchangés.
   ⏳ **Le thème accordé au STYLE d'une consigne (2026-12-25, demande de Fabien)** : *« éventuellement
   le lier au thème de wama qui s'ajusterait au style demandé (avec bascule on/off pour ne pas
   l'imposer à l'utilisateur, off par défaut) »*. Rien d'écrit. La matière existe : un style
   (`§16.6`) porte sa palette en hexadécimal dans sa fiche, ce que lit déjà la voie d'une charte. La
   bascule « Accorder l'interface au style » est un réglage du compte, **désactivée par défaut**, et la
   garde de contraste des thèmes s'applique au thème obtenu.

## 29. PROVENANCE de tout ce qui entre dans WAMA — privé à son auteur, « Système » une fois promu (ouvert le 2026-10-18, demande de Fabien)

> *« Tout ce qui entre dans WAMA, les briques UI, les modèles, les librairies, les fonctions, etc.,
> suit la logique des droits, comme les apps. L'idée étant de pouvoir restreindre certains modèles
> ou éléments en privé. Les publics sont estampillés "système" comme pour les médias. Ça
> permettrait aux utilisateurs d'avoir leurs propres briques UI, notamment à la création d'app
> bac à sable. L'app reste à son auteur tant qu'elle n'est pas promue. On aligne ça sur toutes les
> capacités qui s'ajoutent dans WAMA. »* Intention ⏳ : rien n'est construit au-delà de l'existant
> relevé ci-dessous. — 🔄 *2026-10-27 : 4ter livrée (prononciations, mots-clés de prompt).* — 🔄 *2026-10-26 : étapes 1-4bis et 6a-6b livrées (ci-dessous) ; restent les
> briques UI et jumelles (5), la pastille et la facette (6) ; au budget `TO_CARRY` : `apps`,
> `libraries`, `ui_bricks` (`tests_registry_provenance.py:28`).* Décisions a–d rendues le jour même (plus bas).

**Deux axes existent déjà, et ce ne sont pas les mêmes :**
- **qui a le DROIT** — profil et rôles : `accessible(user, kind, element_id)`, point unique de
  décision (`PROFILES_PERMISSIONS §8.2`) ;
- **à QUI c'est** — propriétaire et portée : `ScopedVisibility` + `scoped_visible_q`
  (`WAMA_COLLABORATION §4`).

Les INSTANCES (cards, lots, médiathèque, fonctions d'utilisateur, mémoire, RAG) ont le second. Les
éléments du CATALOGUE n'ont que le premier, et seule la famille `app` y est réellement gardée. La
demande revient à donner le second axe aux éléments du catalogue, **avec le même mixin et le même
vocabulaire**. On n'ajoute pas un troisième axe.

**Relevé du 2026-10-18 (lu dans le code) :**

| famille | ce qui existe | ce qui manque |
|---|---|---|
| médias | DEUX tables : `SystemAsset`, sans propriétaire, gérée par les admins (`media_library/models.py:161`), et `UserAsset`, `ScopedVisibility` (`:71`) | — c'est le modèle à suivre |
| apps et jumelles | `accessible(user, 'app', …)` ; le bac à sable a UNE règle quelle que soit la politique (`accounts/permissions.py:527-538`, dans `_app_accessible` `:519` ; les faits dans `accounts/app_access.py`) : un administrateur toutes ses apps, un développeur les siennes et celles qu'on lui OUVRE (`accounts.AccessGrant`, 2026-11-02), un utilisateur simple aucune — la dérogation « créateur quel que soit son profil » est RETIRÉE le 2026-11-02 (décision de Fabien) ; le créateur lu de `created_by` dans le registre gitignoré `sandbox_apps.json` (`common/sandbox.py:35`) | une provenance hors de `ScopedVisibility`, et aucun geste de promotion commun aux autres familles |
| modèle, librairie, fonction, skill | déclarées dans `KIND_DECISION` comme « S3 » (`accounts/permissions.py:135-142`) : `accessible()` répond OUI (`:488-489`) | tout : aucun propriétaire sur `AIModel` (`model_manager/models.py:664`) ni sur `Library` (`common/models.py:1159`) ; `FunctionSpec.visibility/owner` sont déclarés mais jamais filtrés (`catalog/function_catalog.py:232-238`) |
| manifestes, la porte d'entrée de toute capacité | `owner` + `visibility` stockés, bac à sable = `private` (`common/models.py:1069`, `Manifest` ; `visibility` `:1096`) | jamais filtrés, et les portées sont des CODES (CharField) que `scoped_visible_q` ne sait pas lire (`PROFILES_PERMISSIONS §1.6`) |
| pipelines du Studio | propriétaire seul (`studio/models.py:30`) | la portée |

| briques UI | déclarées dans le code (`common/mecanismes.py`), donc système par construction | une brique d'UTILISATEUR n'a aucun lieu |
| sélection automatique | `select_model()` (`model_selector.py:505`) | elle ne reçoit pas le compte : un modèle privé y serait choisi pour n'importe qui |
*(Repères recalés le 2026-10-31 ; le tableau reste la photo du 2026-10-18. Depuis, par les étapes
ci-dessous : `AIModel` hérite de `ScopedVisibility` (`model_manager/models.py:664`) et `model`,
`function`, `skill` se décident par la provenance — `KIND_DECISION`, `accounts/permissions.py:135-145`
—, `library` restant « S3 ».)*

**Le modèle proposé :**
1. **Tout élément du catalogue a une provenance.** Soit il est **système** : sans propriétaire,
   géré par les admins, comme `SystemAsset`. Soit il a **un auteur et une portée**
   (`private` / `unit` / `project` / `public`). Un élément qu'un utilisateur ajoute **naît privé**,
   comme toute chose dans WAMA (`WAMA_COLLABORATION`, principe 1).
2. **La décision reste UNIQUE.** `accessible(user, kind, id)` = *visible pour lui* (sa portée)
   **ET** *permis* (la politique de rôle ou de profil, puis `AccessGrant` à S3). Chaque famille
   déclare dans `KIND_DECISION` où vit sa provenance. Aucun lecteur ne la relit à sa façon.
3. **Promouvoir est UN geste, le même pour toutes les familles.** L'élément passe de privé à
   système, validé par un ADMIN (décision b) dans la file de `PROFILES_PERMISSIONS §8.7 S4`. L'auteur reste
   cité, pour l'attribution, mais ne possède plus l'élément. Pour du CODE (brique UI, backend, app
   jumelle), promouvoir revient à le DÉPLACER vers `common/` ou vers l'app réelle, et à le
   déclarer au registre. Ce geste de développement reste humain (`ROUTE §10.5`).
4. **Toute capacité NOUVELLE déclare sa provenance, et un contrôle la tient** : une garde parcourt
   les familles du catalogue (`registries.overview()`). Elle échoue si l'une d'elles n'a pas de
   porteur déclaré. La liste n'est pas close, et le contrôle ne la ferme pas.
5. **L'utilisateur voit la provenance partout de la même façon** : une pastille « Système »,
   « à moi » ou « partagé par X » sur chaque card du catalogue, comme celle de la médiathèque, et
   une facette standard dans la barre de filtres (« mes / système / partagés », celle de S1).

**Frontières voulues :**
- une **librairie** s'installe dans un venv PARTAGÉ : « privée » veut dire *non proposée aux
  autres*, jamais *isolée* ;
- les poids d'un **modèle** vivent dans `AI-models`, qui est partagé : « privé » veut dire
  invisible des catalogues, des sélecteurs des apps, de la palette du Studio, de l'assistant et de
  `select_model`. Ce sont autant de lecteurs à porter, et une seule lecture oubliée suffit à tout
  ouvrir (`WAMA_COLLABORATION §4.4`) : d'où un critère de conformité, comme `scoped_reads`.

**Décisions de Fabien (2026-10-18) :**
- a. **Système ≠ public partagé : OUI.** Un auteur qui partage en « public » garde la main sur
  l'élément ; un élément système est tenu par WAMA (la distinction `UserAsset` public /
  `SystemAsset`). L'enveloppe le dit déjà : `owner: None = système/builtin`
  (`manifests/envelope.py:36`).
- b. **Une promotion est validée par un ADMIN seul.**
- c. **Pour le moment, l'admin voit tout**, éléments privés d'autrui compris. On ajustera plus tard.
- d. **Le porteur de la provenance : LES DEUX**, le registre et le manifeste, puisque le manifeste
  est la projection des registres. Point vérifié en profondeur ci-dessous.

**Vérification du point d (2026-10-18, lue dans le code).** Le manifeste et le registre ne
s'échangent pas la provenance dans le même SENS pour chaque famille
(`WAMA_MANIFEST_ARCHITECTURE §7bis`). Donc « les deux » veut dire : **la ligne du registre porte la
provenance pour filtrer** (`visible_to`, rapide, au runtime), **l'enveloppe la porte pour voyager**
(export, ré-import, aller-retour), et `extract` comme `write_back` la transmettent dans les deux
sens. Ce qui change d'une famille à l'autre, c'est **d'où la provenance NAÎT** :

| famille | sens mesuré | la provenance aujourd'hui | où elle doit naître |
|---|---|---|---|
| fonction d'utilisateur | les deux sens | ✅ **déjà portée des deux côtés** : `extract` lit propriétaire, portée et scopes sur `UserFunction` (`builtin/function.py:102-115`), `write_back` les écrit et EXIGE un propriétaire (`:157-191`) | **le modèle à suivre** |
| librairie | ENTRANT (manifeste → `Library`) | perdue : `extract` écrit `public` en dur (`builtin/library.py:207`, `:282`), `Library` n'a aucun propriétaire | dans le manifeste, puis projetée sur la ligne |
| modèle | SORTANT (disque → `AIModel` → manifeste) | perdue : la ligne naît du disque, jamais d'un manifeste (`builtin/model.py:398-400`) ; `extract` écrit `public` en dur (`:259`) ; `install_from_spec(spec, token)` ne reçoit pas le compte (`model_installer.py:1879`) | au GESTE d'installation (qui l'a lancé), écrite sur la ligne, puis extraite |
| pipeline du Studio | SORTANT, pas de `write_back` | propriétaire extrait, portée `private` en dur (`builtin/pipeline.py:395-396`) | sur la ligne (`studio/models.py:30`) |
| app jumelle | fichier de manifeste → code généré | seulement `created_by` dans le registre gitignoré des jumelles (`app_sandbox.py:918-921`) ; les apps livrées sont `public` en dur (`builtin/app.py:325`) | au registre des jumelles ET dans l'enveloppe du brouillon |
| brique UI, skill | aucun kind de manifeste ; registre = le CODE (`mecanismes.py`) | système par construction ; une brique d'utilisateur n'a aucun lieu | proposition : une brique d'utilisateur vit dans le paquet de SA jumelle et en hérite la provenance — pas de registre neuf ; sa promotion la déplace vers `common/` et l'inscrit à `mecanismes.py` |

**Trois écarts que la vérification a trouvés, à refermer AVANT de rendre quoi que ce soit privé :**
1. **« privé » veut dire aujourd'hui « en attente de validation ».** `Manifest.is_sandbox` vaut
   `visibility == 'private'` (`common/models.py:1122-1124`), et `proposals.pending()` liste TOUT
   manifeste privé comme une proposition à valider (`manifests/proposals.py:94`). Le manifeste
   d'un modèle privé d'utilisateur tomberait donc dans « Propositions à valider » de l'admin. Il
   faut séparer les deux états : *privé* est une portée, *promotion demandée* est une demande (la
   file de S4).
2. **Une promotion donne aujourd'hui l'élément à l'admin qui valide, au lieu de le rendre
   système.** `proposals.apply` écrit `owner = <valideur>` puis promeut (`proposals.py:135`, `apply`) ;
   `ingest.promote` ne change que la portée (`ingest.py:115-122`). Avec la décision a, promouvoir
   met `owner` à `None` et garde l'auteur pour l'attribution (dans `source`), sans écraser le
   proposant.
3. **Le corpus VERSIONNÉ suit le registre à chaud** (`manifests/corpus.py:3-5`) : l'installation
   réexporte le manifeste dans `manifests/`, qui est publié avec le dépôt PUBLIC. Un modèle privé y
   serait exporté. La règle existe déjà pour deux familles — les pipelines du canvas n'y vont
   jamais, les fonctions d'utilisateur seulement à la clé explicite
   (`commands/manifest_export.py:23-26`, `:60`). Elle se généralise : **seul un élément système
   entre au corpus versionné.** ⚠ Les brouillons d'app de `manifests/app_drafts/` sont déjà
   versionnés alors qu'ils sont `private` (`writer.json`, `translator.json`) : le brouillon d'un
   utilisateur ne doit pas y atterrir.

**Ordre proposé :**
1. ✅ **Le contrat (2026-10-18).** Aucune décision d'accès ne change. Ce qui a été posé :
   - **La déclaration vit sur le REGISTRE**, pas dans `KIND_DECISION` comme proposé plus haut :
     c'est lui qui liste les éléments, et un registre neuf ne peut pas naître sans passer par
     `register()`. Chaque `Registry` déclare `provenance` (`registries.PROVENANCES` : `system`,
     `owned`, `mixed`, `aggregate`, `to_carry`). La ligne porteuse est nommée par `owner_model`, et
     la famille d'accès par `access_kind`, le lien vers `KIND_DECISION`.
   - **`register()` refuse** une provenance inconnue, et un `owner_model` sans provenance portée
     (ou l'inverse).
   - **La garde `wama/common/tests/tests_registry_provenance.py`** échoue sur :
     - un registre qui ne déclare pas sa provenance ;
     - une ligne porteuse qui n'hérite pas de `ScopedVisibility` ;
     - une famille d'accès listée par zéro ou plusieurs registres ;
     - une famille gardée « par la portée » sans éléments portés.
   - **Le budget `TO_CARRY_BUDGET` ne peut que descendre** : `models`, `apps`, `libraries`,
     `skills`, `ui_bricks`.
   - **Mesuré** : 9 registres `system` (dont les trois du monde Data), `rag` et `memories`
     `owned`, `functions` `mixed` (`UserFunction`), `licenses` `aggregate`, et les cinq du budget.
   - **Affichage** : la provenance se lit sur la page des Registres et dans `docs/dev/registres.md`.
2. ✅ **`Manifest`, la porte d'entrée (2026-10-18).** Aucune décision d'accès d'un registre ne
   change ; ce qui a été posé :
   - **Écart 1 — privé ≠ promotion demandée.** La demande est un état
     (`Manifest.promotion_requested_at`, `is_pending`) que `proposals.propose` pose et que la file
     lit (`proposals.pending`, et la vue « Valider/Rejeter » du model manager). « Rejeter » close
     la demande : la proposition d'un rôle, qui n'est à personne, sort du magasin ; le manifeste
     d'un auteur lui reste, privé.
   - **Écart 2 — promouvoir rend au système.** `ingest.promote(obj, by=…)` vide le propriétaire,
     publie, close la demande, et nomme l'auteur et le valideur dans `source` (`proposed_by`,
     `promoted_by`). L'ancienne forme `promote(obj, visibility, scopes)` ne changeait que la
     portée, et `proposals.apply` donnait l'élément à l'admin qui validait : **8 des 13**
     manifestes du magasin, passés au système par la migration `common/0030` (valideur gardé).
   - **Écart 3 — seul le système entre au corpus versionné.** `manifest_export` refuse un manifeste
     qui a un propriétaire, extrait ou autoré, `--force` compris. Mesuré avant : les 539 fichiers du
     corpus sur disque sont tous sans propriétaire ; les brouillons `app_drafts/` aussi (privés, mais au
     projet). La garde relit tout le dossier `manifests/`.
   - **Portées lisibles par le filtre commun.** `Manifest.objects` est un `ScopedManager`, et
     `scoped_visible_q` compare les portées en CODES quand le modèle les porte en clair (lu sur le
     type du champ) : aucune seconde lecture des portées.
   - **La traduction propriétaire/portée** entre enveloppe et ligne de registre vit dans
     `common/manifests/ownership.py` (`envelope_of`, `row_fields`, `is_system`), tirée du kind
     `function`, le seul qui la faisait. Son `write_back` perdait au passage la portée PROJET.
   - **Gardes** : `tests_manifest_ownership` (aller-retour, quatre comptes sur le filtre, export
     refusé, corpus relu) et trois tests de plus dans `tests_manifest_proposals`. Six
     contre-épreuves, une par brique neutralisée : toutes rouges.
   - **Ce que l'étape ne fait PAS** : aucune page ne liste encore les manifestes d'un compte ; la
     promotion d'une FONCTION d'utilisateur passe le manifeste au système, mais sa ligne
     `UserFunction` reste à l'auteur (devenir système, pour une fonction, c'est entrer au catalogue
     CODE : étape 4). ~~⚠ **À trancher** : le geste « Valider » reste ouvert aux comptes
     admin **et dev** (décision du 2026-09-29), là où la décision b dit « admin seul » — à régler
     avec les quatre prédicats « gérer » à unifier (`PROFILES_PERMISSIONS`).~~
     ✅ **Tranché le 2026-10-20 (Fabien)** : *« Pour le moment, « Valider » est réservé à l'admin
     seul. Les devs proposent, les admins valident, les utilisateurs utilisent. On verra plus
     tard si on fait évoluer ça. »* `api_manifest_proposal_decide` refuse (403) tout compte qui
     n'est pas administrateur (`permissions.is_admin_tier`), Rejeter compris ; la liste reste
     lisible des développeurs, qui y proposent, et dit `can_decide` : la page masque alors les
     boutons (« En attente de validation par un administrateur »). Garde :
     `tests_manifest_proposals.test_a_developer_reads_the_queue_but_only_an_administrator_decides`,
     contre-épreuve rouge (`is_admin_tier` rendu toujours vrai).
3. ✅ **`AIModel` et ses lecteurs (2026-10-18).** C'était la famille la plus exposée à une
   fuite. Ce qui a été posé :
   - **La ligne porte la provenance.** `AIModel` hérite de `ScopedVisibility` et gagne `owner`
     (vide = système). Sa portée vaut `public` par défaut, en base aussi (`db_default`) : une ligne
     naît du disque, sans auteur. La migration `model_manager/0025` est APPLIQUÉE à la base, et
     les 794 modèles sont système.
   - **La provenance naît au geste d'installation** (décision de Fabien, même jour) : un
     administrateur installe pour le système, puisqu'il est celui qui promeut ; un développeur
     garde le modèle qu'il fait naître, privé (`model_installer.install_owner`). Seule une ligne
     APPARUE prend un auteur : un modèle déclaré par une app, ou un système réinstallé, ne change
     jamais de main (`provenance.record_after_install`). L'auteur est posé AVANT l'identité,
     donc avant le réexport au corpus.
   - **Un filtre des catalogues, un seul** : `catalogue_visible_q` (`common/models.py`). Le
     système et le public sont vus de tous, ses propres modèles et sa portée de chacun, tout de
     l'administrateur (décision c, et c'est le seul lieu où elle s'ajustera). Sans compte, seul le
     système passe. « Administrateur » veut dire ici le niveau `admin` du profil, nommé une seule
     fois (`permissions.is_admin_tier`). C'est l'une des trois définitions qui coexistent
     (`PROJECT_STATUS`, clôture du 2026-10-16), et la décision de Fabien à leur sujet se
     reportera à cet endroit. → **Tranchée le 2026-10-21** : c'est désormais LA définition
     (`PROFILES_PERMISSIONS §1.10`).
   - **La décision unique** : `KIND_DECISION['model'] = 'provenance'`. `accessible(user, 'model',
     clé)` lit la ligne que le registre déclare (`owner_model`, et le champ neuf `owner_key`), par
     `registries.carried_rows`, la même lecture que la promotion. Le registre `models` passe `mixed`
     et sort du budget `TO_CARRY`.
   - **Les lecteurs qui listent ou tirent pour un compte filtrent par lui** :
     - `select_model(user=…)`, `get_registry_models(user=…)` et `list_models(user=…)` ;
     - le tirage « auto » des apps, qui passe le compte de l'élément (`resolve_model_choice`) ;
     - la page du catalogue, l'API des selects et sa prévision ;
     - l'assistant (`list_ai_models`, `get_ai_model`, la recherche) ;
     - le tirage de développement et celui de l'assistant outillé ;
     - la couverture de classes (`couvrir_classes(user=…)`).
   - **Les dérivations au niveau de l'app s'en tiennent au système** : ports d'entrée, méta
     d'appariement, options côté serveur et couverture affichée par l'anonymizer. Un fait d'app
     vaut pour tous ses comptes.
   - **Manifeste** : `extract` lit la provenance sur la ligne (`ownership.envelope_of`), et un
     modèle système garde exactement l'enveloppe d'avant, donc le corpus ne bouge pas.
     `write_back` ne la projette pas (sens SORTANT). Un modèle privé n'est pas une cible du
     corpus (`manifest_export._model_keys`). **Promouvoir** le manifeste rend aussi la ligne au
     système (`ownership.promote_row`, trouvée par le registre du kind, pas codée par kind).
   - **Gardes** : `model_manager/tests/tests_model_provenance` (quatre comptes face à chaque
     lecteur, naissance de l'auteur, manifeste, corpus, promotion), et deux cas de plus dans
     `tests_registry_provenance`. **Quinze contre-épreuves, toutes rouges** (huit brèches en
     mémoire, sept mutations par édition).
   - **Ce que l'étape ne fait PAS** :
     - Les lectures PAR CLÉ restent ouvertes : faits d'un modèle déjà choisi, chargement par un
       backend, gestes de gestion du model manager (admin et dev). Une clé privée TAPÉE à la main
       au lancement n'est pas refusée ; `accessible(user, 'model', clé)` est prêt, sans appelant.
     - Les tirages sans compte (alignement du transcriber, extracteur de partition du composer,
       ensemble de l'anonymizer, repli de contexte de l'assistant) ne voient que le système : un
       auteur n'y retrouve pas son modèle privé.
     - Aucun geste « Demander la promotion » à l'écran : le service existe (`proposals.propose`),
       le bouton ira avec la pastille (étape 6). (2026-10-20 : livré pour les skills et les
       thèmes de charte, étape 6a ; un modèle garde sa route par manifeste.)
     - Aucun critère de conformité ne mesure encore les lecteurs (le `scoped_reads` des
       catalogues).
4. ✅ **Les fonctions, les pipelines du Studio — les skills restent à porter (2026-10-19).**
   Décisions de Fabien le même jour : une fonction du code dérive sa provenance de son app ; un
   pipeline enregistré est un objet de TRAVAIL ; les skills restent « à porter ».
   - **Une fonction du CODE n'a pas d'auteur à elle, elle a l'app qui la porte.** Mesuré : 93 des
     143 fonctions nomment leur app, dont 35 dans des jumelles (le générateur n'émet que des
     process `binding: app`, `function_specs_gen.py:119`). Les 50 autres sont pures et vivent dans
     `wama_data`. Leur app se lit par `function_catalog.spec_app`, la lecture qui donnait déjà leur
     monde (`ROUTE §10.6` point 6.1). La fonction est système dans une app réelle, et à son créateur
     dans une jumelle, par la décision des apps (`_app_accessible`).
   - **Une seule règle, partout.** `accessible_specs(user, specs)` sert les listes, et
     `accessible(user, 'function', clé)` sert la décision : `KIND_DECISION['function'] =
     'provenance'`.
     - Le registre `functions` nomme la ligne d'une fonction d'utilisateur (`owner_key='key'`).
     - Il nomme aussi, par le champ neuf `Registry.element_app`, l'app d'une fonction du code :
       `registries.declaring_app`, lu par `_provenance_accessible` quand l'élément n'a pas de
       ligne.
     - Lecteurs : la palette du Studio, la page du catalogue de fonctions (elle listait à tous les
       process des jumelles), le lancement d'un graphe (`launch_graph`, qui sert aussi l'assistant),
       et l'export au corpus. Depuis `492f0df6` (même jour, `§16.11` piste 4), le lancement lit la
       palette du compte (`studio/services/palette.palette_nodes`) au lieu de sa propre boucle :
       même décision pour une fonction, et en plus l'app fermée et le nœud inconnu.
     - Une fonction PURE suit l'app Django qui la contient : les 50 sont dans `wama_data`, app
       commune et non publique. Revérifié le 2026-10-19 sur les politiques réelles : tout compte
       connecté les voit (52 fonctions sans rôle, 143 pour un développeur), aucun anonyme. Avant
       l'étape, aucun filtre ne s'appliquait à elles.
   - **Retrait de la seconde provenance.** `FunctionSpec.visibility` et `owner` sont retirés : rien
     ne les remplissait, et pourtant la palette les lisait. Les 112 manifestes du corpus perdent ces
     deux clés de leur `body` (`REMOVAL_LEDGER R154`).
   - **Une fonction d'UTILISATEUR** (`UserFunction`, gagne `ScopedManager`) passe le filtre des
     catalogues : son auteur et l'admin la voient. Promouvoir son manifeste ne touche pas la ligne,
     dont le propriétaire est obligatoire (`promote_row` le lit sur le champ) : sa promotion la fait
     entrer au catalogue code, un geste de développement (écrit à l'étape 2).
   - **Un pipeline ENREGISTRÉ est porté comme une card** (`WAMA_COLLABORATION §4.7`).
     - Le modèle : `StudioPipeline(ScopedVisibility)`, migration `studio/0004` APPLIQUÉE (naît
       privé ; défaut posé aussi en base, pour le code en service). Les 2 pipelines existants sont
       privés à leur auteur.
     - Les lectures : `listable_by` / `visible_or_404` pour la liste, le détail et l'assistant
       (par son nom, le sien d'abord). La suppression par `owned_or_404`. Enregistrer sous le nom
       d'un pipeline partagé en fait sa copie.
     - Le lancement refuse un pipeline que le compte ne voit pas, et le manifeste lit la provenance
       sur la ligne (`private` y était écrit en dur).
     - L'administrateur n'y voit pas tout.
   - **Un pipeline DÉCLARÉ en code** s'ouvre si chacun de ses nœuds est accessible
     (`studio.views._declared_pipelines`). Les pipelines des jumelles se disaient système et
     publics, donc listés à tous.
   - ~~**Skills : toujours `TO_CARRY`** (budget de `tests_registry_provenance` inchangé). Un skill
     d'utilisateur est une intention (`WAMA_LLM §0bis`, « ❌ pas de skill par utilisateur ») sans
     porteur décidé. Deux pistes lues, à trancher : le souvenir de type `procedural` (`WAMA_MEMORY
     §11`, déjà propriétaire et portée), ou une ligne propre que le résolveur
     (`prompt_skills.resolve_skill`) lirait avant les fichiers.~~ → piste 2 retenue, étape 4bis.
   - **Constat corrigé** : la ligne « `FunctionSpec.visibility/owner` … jamais filtrés » du relevé
     ci-dessus était FAUSSE dès son écriture. La palette lisait le champ depuis le 2026-09-09
     (`061439cc`), et le commentaire du code le disait « sans lecteur » depuis le 21/09.
   - **Gardes** : `common/tests/tests_function_provenance` (10), `common/tests/tests_pipeline_provenance`
     (8), un cas de plus dans `tests_registry_provenance` ; le faux compte de
     `studio/tests/tests_declared_pipelines` porte désormais un profil (le point d'accès décide). **Quinze
     contre-épreuves, toutes rouges** (neuf brèches en mémoire, six mutations par édition).
   - **Ce que l'étape ne fait PAS** :
     - Aucun geste « Partager » pour un pipeline : la nature n'est pas déclarée au geste commun
       (`WAMA_COLLABORATION` marche 3).
     - ~~Un nœud que la palette ne connaît pas disparaît en silence à l'ouverture d'un pipeline
       (relevé par une autre session, `ROADMAP §16.11` piste 4). L'étape le rend plus probable,
       puisqu'un pipeline pourra être partagé : à corriger AVANT le geste « Partager ».~~
       ✅ **Soldé le 2026-10-19 (`492f0df6`, autre session, GO de Fabien)** : le canvas garde le
       nœud, marqué indisponible, avec ses réglages et ses liens, et le lancement le refuse en le
       nommant (`§16.11` piste 4).
     - Une fonction d'utilisateur se crée toujours dans l'admin seule.
4bis. ✅ **Les skills de prompt (2026-10-20).** Décision de Fabien : *« Les skills utilisateur
   vivent dans le registre des skills. Comme pour le RAG, il faut bien distinguer les skills
   système, les skills privés, le partage de skills. Suivre la route universelle et uniforme de
   WAMA sur la question des rôles, du partage, etc. Tout ce qui entre dans WAMA doit suivre la
   logique de l'organisation, des rôles, des droits et du partage. »* Piste 2 : une ligne propre.
   - **La ligne** : `common.PromptSkill(ScopedVisibility)`, migration `common/0034` APPLIQUÉE.
     `owner` vide = système ; un skill par nom et par compte, un seul système par nom. Même
     contrat et même grammaire de nom que les fichiers (`prompt_skills.is_valid_name`). C'est la
     forme du thème de charte (`UserTheme`, même jour), pas une variante.
   - **La résolution** (`prompt_skills.resolve_skill(…, user=)`) : à chaque nom candidat, le
     skill du compte, puis le système promu, puis le fichier. Un skill PARTAGÉ ne s'applique pas
     tout seul : il se voit et se COPIE (« opter », comme les niveaux du RAG) — il ne s'impose à
     aucun membre de la portée. Sans compte (tâche de fond), le système seul. Hors Django
     (wama-dev-ai), les fichiers seuls, comme avant.
   - **Les appelants passent le compte** : la pipeline de prompts (hooks A et A bis), le bouton ✨
     (`api_enrich_prompt`), l'ingestion (`enrich_instance_prompts`), les paroles du composer
     (`write_lyrics_for`). ⏳ Restent sans compte : le cam_analyzer (`enrich_on_demand` dans sa
     tâche) et les skills de RÔLE de l'assistant (`assistant_skills`, fichiers seuls).
   - **La décision unique** : `KIND_DECISION['skill'] = 'provenance'` ; le registre `skills` passe
     `mixed` (`owner_model`, `owner_key='name'`) et sort du budget `TO_CARRY`. Une ligne peut
     porter le nom d'un fichier : le champ neuf `Registry.in_code` le dit, et la ligne privée
     d'un autre compte ne retire pas le fichier système (`permissions._provenance_accessible`).
   - **Les gestes** (`common/services/user_skills`, route `common:skills_manage`, section « Mes
     skills » de la page des skills, « Personnaliser » sur un skill système) : créer (privé),
     modifier et partager (son auteur, par `sharing.partager`), copier, supprimer (son auteur
     ou un admin), **rendre système (un admin seul**, `ownership.promote_owned_row`, auteur gardé
     dans `source`) — jamais par-dessus un fichier du dépôt, dont le remplacement reste un geste
     de développement.
   - **Gardes** : `common/tests/tests_skill_provenance` (14), un cas de plus dans
     `tests_registry_provenance`. Sept contre-épreuves, toutes rouges, sur cinq brèches (table
     ignorée, partage imposé, `in_code` aveugle, tout compte admin, fichiers du dépôt ignorés).
   - **Revérification (même jour)** : partage COPIABLE confirmé par Fabien. Trois recopies
     ramenées à leur domicile, toutes trois nées au Profil pour les thèmes de charte et recopiées
     par les skills : la portée comme choix d'un `<select>` et son écriture
     (`sharing.scope_choices`, `scope_value`, `share_scope`, ex-`accounts/views._theme_scopes` et
     `_share_theme`), la provenance d'une ligne et ses gestes (`ownership.provenance_of`,
     `may_remove`, `promote_by` — *devenu `promote_element` en 6b, `ownership.py:91`, `deb31eea`* —, ex-`themes.charter_choices` et `theme_charter_manage`). Et,
     relevé par Fabien, **« Mes partages » montre TOUS les partages** : elle ne parcourait que les
     surfaces de file ; les éléments de catalogue qui ont un auteur y entrent, dérivés des
     registres (`sharing.catalogue_owned_rows`, `WAMA_COLLABORATION §5.3`).
   - **Ce que l'étape ne fait PAS** : ~~aucune demande de promotion par l'auteur (le bouton ira avec
     la pastille, étape 6)~~ (✅ ci-dessous, 6a) ; pas de manifeste `skill` (le corpus versionné
     n'en porte pas) ; un skill de rôle d'assistant n'a pas de version d'utilisateur.
4ter. ✅ **Les prononciations de la voix et les mots-clés de prompt (2026-10-27).** Fabien : *« Est-ce
   que ce genre de liste a sa place parmi les registres ? »*, puis *« Oui, lance-le, et aligne aussi
   les mots-clés »*. Deux registres `mixed` neufs, sur la route de 4bis (aucun `access_kind` : rien
   ne se décide par profil) :
   - `pronunciations` — `common.Pronunciation` (migration `common/0037` APPLIQUÉE), le fichier
     `common/tts/pronunciations.json` est le système (`in_code`), gestes dans
     `services/user_pronunciations`, page `common:pronunciations_catalog` ;
   - `prompt_keywords` — `PromptKeyword` porte enfin `owner` et la portée (`media_library/0021`
     APPLIQUÉE, sans coupure : la colonne garde `user_id` ; `0022` à la relance), le tronc commun
     passe public, gestes dans `media_library/keywords.py`, page = l'onglet « Mots-clés » de la
     médiathèque.
   - Les gestes d'une ligne d'auteur à l'écran sortent dans un gabarit commun
     (`common/_owned_row_gestures.html`), que la page des skills emprunte aussi.
   - Détail, voix et service vocal : `WAMA_LLM.md` (vocalisation, 2026-10-27 soir). Gardes :
     `tests_pronunciations`, `media_library/tests/tests_prompt_keywords`.
4quater. ✅ **Les interfaces de page (2026-12-06).** Fabien : *« B, « interface », par page […] tout
   compte propose […] pour le niveau unité, pour le moment, c'est l'admin de wama qui valide. »*
   Registre `page_interfaces` (`common.PageInterface`, `mixed`, page de compte), sur la route de 4bis :
   gestes dans `services/page_interfaces`, page `common:interfaces_catalog` (Mon atelier) ; une
   validée devient le défaut de la page (`volet.default_layout`), les comptes qui l'avaient disposée
   en sont prévenus (crochet facultatif `after_promotion` d'une famille, appelé par
   `ownership.promote_element`). Gestes d'auteur par la vue LUE AU REGISTRE (`common:registry_gestures`,
   la même aiguille que l'outil `manage_registry_entry`) — ⏳ prononciations, skills et jeux de
   données gardent chacun leur vue écrite à la main pour partager / retirer / rendre système, et leur
   page son JS de gestes : à porter sur elle. ⏳ Le niveau unité (un responsable d'unité qui valide) :
   aucun mécanisme, forme à trancher. Détail : `WAMA_VOLETS §3-ter`. Garde :
   `tests_volet.PanelBricksTest`.
   ✅ **Renommées et fusionnées le soir même** (revérification demandée par Fabien) : l'objet
   s'appelle **« agencement »** (décision de Fabien après l'avis du concile, le mot « interface »
   gardé pour l'interface d'une APPLICATION) — registre `page_layouts` (`common.PageLayout`, table
   RENOMMÉE, migrations `common 0057`–`0059`), une seule page **Mon atelier › Agencements**
   (`common:page_layouts_catalog`) qui remplace « Mes pages » (Mon espace) et « Interfaces », un
   geste **« Adopter »** (outil `adopt_page_layout`). Détail : `WAMA_VOLETS §3-ter`, « Fusion et nom ».
4quinquies. ✅ **Qui fait les gestes d'auteur d'un registre : la page, ou l'élément ? (question du
   2026-12-07, TRANCHÉE le 2026-12-13 : B).** Fabien : *« Oui, je veux des gestes universels,
   parfaitement alignés dans tout wama »* — et pour les registres, décision déjà consignée dans le code
   (`DEFAULT_APP_ACCESS['registries']`, aucun rôle) : *« consultation simple à tout compte, sauf la
   section Admin, réservée aux administrateurs. Et selon les droits pour l'accès aux infos et
   modifications. »*
   - **Fait le 2026-12-13.** La troisième condition est retirée partout : `tool_api._registry_entry`
     ne lit plus la page (ni n'écarte les lignes système : un administrateur les retire par
     l'assistant comme par la page, D4), `views.family_gestures` non plus, la route des gestes sort
     du droit d'app comme celles de partage et de promotion (`permissions._registry_gestures_route`),
     et `register()` n'exige plus de page d'une famille à gestes. Ce qui décide, sur tous les chemins :
     ce que le compte VOIT (filtre commun) et les règles de l'élément (son module de gestes). Le
     visiteur reste refusé (`middleware.visitor_refusal`). Gardes :
     `tests_registry_provenance.AuthorGesturesByTheAssistantTest` (aucune page lue, une ligne système
     retirée par un administrateur dans chaque famille, refusée à un compte ordinaire) et
     `tests_access_points.RegistriesAccessTests` (la route de chaque famille ouverte à un compte
     ordinaire, politique réduite à un rôle) — contre-épreuve : 8 rouges. La ligne de politique en
     base, qui portait encore le rôle ingénierie, est alignée sur le code (`PROFILES_PERMISSIONS §1.5`,
     point 8).
   - *Historique de la question :* Fabien : *« ce sont les droits d'accès et d'actions aux
   registres qui décident ce qu'un utilisateur peut y faire […] un utilisateur peut ne pas accéder au
   registre, mais utiliser l'assistant pour y apporter des modifications. C'est peut-être nécessaire. »*
   - **Mesuré.** Deux droits existaient déjà : l'ACCÈS aux pages (politique `registries`,
     `permissions.py:121`, limitée au rôle ingénierie sur cette instance : 10 comptes actifs sur 18 ;
     page de compte ouverte à tous, `Registry.account_page`) et l'ACTION, au niveau du registre
     (actualiser : `registries.is_authorized`, `permissions.can_manage_registries`) et de l'élément
     (`sharing.partager`, `ownership.may_remove`, `ownership.promote_element`). Les 6 et 7/12, une
     troisième condition s'y est ajoutée : avoir le droit d'ouvrir la PAGE du registre, pour l'outil
     `manage_registry_entry` (`tool_api.py:6958-6964`), la vue `registry_gestures` (`common/views.py`, alors l. 2991-2993),
     la route des gestes (`permissions._registry_gestures_page`, `993fa1421`) ; `register()` exige
     une page de toute famille à gestes, ce qui ferme la porte aux thèmes.
   - **Écart qui en résulte.** « Retirer le partage » et « Demander la promotion »
     (`common/urls.py:192, 195`, hors de tout droit d'app) restent ouverts à l'auteur depuis la page
     et lui sont refusés par l'assistant quand la page du registre lui est fermée.
   - **Avis du concile du 2026-12-07** (six chapeaux, compte de Fabien ; blanc Albert
     `deepseek-v4-flash`, rouge ILaaS `qwen-3.8-27b`, jaune Albert `gemma-4-31b-it`, noir ILaaS
     `gemma-4-31b`, vert Albert `gpt-oss-120b` ; arbitre `qwen3.8` local, hors des avis ; 375 s, cinq
     avis sur cinq). ⚠ Une première passe du matin, lancée sous le compte de test « 100 % local », a
     tourné sur un seul petit modèle : écartée, et cause corrigée (`WAMA_HARNESS §7.4`, 2026-12-07).
     Rouge, jaune et noir retiennent B (le noir la nomme « D, hybride », même contenu) ; le vert
     retient C (droit d'action déclaré par registre, plus restrictif que la lecture) ; le blanc ne
     tranche pas (« peut-être nécessaire » n'est pas une décision). L'arbitre retient B **sous
     condition** que Fabien confirme qu'un auteur sans le droit Registres peut agir sur SON élément
     par l'assistant, sinon A. Quatre exigences communes à A et B : retirer la vérification de page de
     `manage_registry_entry` (sous B) ; un même geste, un même compte → un même résultat sur tous les
     chemins, routes de partage et de promotion comprises ; D4 appliquée partout. ⚠ Relu : l'arbitre
     attribue à Fabien la correction de routage du 7/12 (`993fa1421`), écrite par une session de
     développement ; et il propose de garder cette correction, qui juge encore la route des gestes
     sur la page du registre — sous B, cette route n'aurait plus de droit d'app à suivre.
   - **Options** : A (la page conditionne tous les gestes, par tous les chemins) · B (la page ne
     décide que de la lecture ; les gestes suivent l'élément, page, routes communes et assistant) ·
     C (deux droits réglables par registre). B retire la troisième condition ; la route des gestes,
     logée sous `/common/registries/`, sort alors du droit d'app comme celles de partage et de
     promotion, qui n'en relèvent d'aucun (`permissions.app_id_for_path:297-314` ; l'exemption
     déclarée existe déjà, `ROUTES_SUBSTRAT:286`). Rien ne bloque aujourd'hui : aucune ligne d'auteur en base dans les registres
     mixtes.
5. ⏳ *(2026-11-10 : `apps` et `ui_bricks` toujours au budget `TO_CARRY`)* Les briques UI d'utilisateur et les jumelles : la provenance déclarée, et la promotion par
   déplacement vers `common/`.
   **Relevé du 2026-12-04 (question de Fabien : « je croyais qu'on avait géré la promotion d'une app du
   bac à sable au commun ») : DÉCIDÉE, pas construite.** Ce qui existe et qui y ressemble : la promotion des
   lignes d'auteur (étapes 4 et 6a : skills, thèmes, modèles, prononciations, mots-clés, manifestes) et
   l'ouverture d'une app du bac à sable à d'autres développeurs (`accounts.AccessGrant`,
   `request_app_access` / `grant_app_access`). Pour une app, rien : `app_sandbox` n'a pas d'action de
   promotion, `access_requests.promotion_family` n'admet que des lignes de catalogue, `apps` est au budget
   `TO_CARRY` (`tests_registry_provenance`). Le parcours voulu est celui du 2026-11-07 (`WAMA_VOLETS.md`,
   « Décisions de Fabien », point 3) : valider au volet → installer au bac à sable → PROMOUVOIR, en
   choisissant les rôles qui y accèdent.
   *Déjà là, à ne pas réécrire* : `write_back_app` projette les facettes d'un manifeste dans les registres
   du code et ses rôles dans `AppAccessPolicy` ; `app_sandbox._rename_text` renomme un paquet ; la demande, la
   réponse et la supervision d'une promotion (`access_requests`, `pending_kinds`).
   *Ce qui manque*, dans l'ordre où on le rencontre :
   1. le GESTE (page des applications, administrateur) et sa demande par un développeur ;
   2. le paquet définitif : `writer_01` → `writer` (nom, tables, routes, gabarits, statiques, dossier des
      médias), ses entrées aux registres, sa glu — aujourd'hui hors de git (`.gitignore`, `wama/*_NN/`) — versionnée ;
   3. les cards déjà faites dans l'app d'essai : les emporter ou non (⏳ décision de Fabien) ;
   4. l'accès par rôle à la place du droit propre au bac à sable ; la provenance « Système », l'auteur gardé ;
   5. le retrait de l'app d'essai, la relance, et les contrôles d'une app réelle (grille, tests génériques,
      outils de l'assistant, nœud du Studio).
   Du code entre dans le dépôt : le geste PRÉPARE et contrôle, le commit reste humain.
   *Premiers cas* : `translator_01` et `writer_01`, les deux apps nées d'un manifeste. Les dix autres `_NN` sont
   des jumelles : les promouvoir voudrait dire REMPLACER l'app d'origine, un autre geste, non décidé.
6. 🔄 La pastille et la facette. *(2026-11-10 : la pastille existe sur les lignes d'auteur, `ownership.provenance_of` ; ⏳ sur chaque card du catalogue, et la facette « mes / système / partagés ».)*
   - **6a. ✅ « Demander la promotion » (2026-10-20, demande de Fabien), avancé avant la
     pastille.** L'état est celui de `Manifest.promotion_requested_at` (étape 2 : *privé est une
     portée, promotion demandée est une demande*), porté par la LIGNE : champ
     `promotion_requested_at` sur `PromptSkill` et `UserTheme` (migration `common/0035`
     APPLIQUÉE), les deux familles qui ont déjà le geste « Rendre système ». Une brique, à côté
     de `promote_by` *(→ en 6b, `deb31eea` : `promote_by` devient `ownership.promote_element`, la demande
     passe à `access_requests.request_promotion` / `answer_promotion` / `close_promotion`,
     `access_requests.py:313-365` — relevé le 2026-10-31)* : `ownership.request_promotion` (l'AUTEUR, une fois ; les ADMINISTRATEURS
     seuls sont prévenus dans WAMA — pas les développeurs, que `notify_admins` prévient des
     pannes) et `refuse_promotion` (un admin ; la demande se close, l'auteur est prévenu) ;
     rendre système efface la demande. La réponse se donne là où la ligne se gère : « Refuser
     la promotion » à côté de « Rendre système » (page des skills, Profil), et la pastille
     « Promotion demandée ». Types de notification déclarés au panneau de la cloche
     (`notification_panel.STYLE_BY_KIND`). Gardes : `tests_skill_provenance.PromotionRequestTest`
     (4), trois contre-épreuves rouges (tous prévenus, personne prévenu, bouton absent).
   - ~~**Ce que 6a ne fait PAS** : les familles portées par un MANIFESTE (modèle, librairie,
     fonction d'utilisateur) gardent leur route, `proposals.propose` → file « Propositions à
     valider » du model manager, sans bouton d'auteur à l'écran ; aucune file de modération
     unique (`PROFILES_PERMISSIONS §8.7 S4`) — un admin trouve la demande par sa notification.~~
     → 6b ci-dessous (le modèle d'auteur a son bouton ; la file des rôles reste celle des
     propositions de manifestes).
   - ⚠ **Relevé à la revérification (même jour)** : deux lectures de même nature — « les comptes
     actifs que le prédicat du geste admet » — sont nées le même jour. `access_requests.promotion_validators` (ex-`ownership._administrators`)
     (`is_admin_tier`, celui de `promote_by`, aujourd'hui `promote_element`) prévient d'une promotion ; `accounts.moderation.
     account_moderators` (`views.is_admin`, par groupes — travail d'une autre session) prévient
     d'un compte à valider. Chacune suit le prédicat de SA vue de décision, donc elles sont justes
     aujourd'hui ; elles se réuniront quand Fabien tranchera les trois définitions
     d'« administrateur » (`PROJECT_STATUS`, clôture du 2026-10-16). → **Réunies le
     2026-10-21** : toutes deux rendent `permissions.administrators()` (`PROFILES_PERMISSIONS
     §1.10`).
   - **6b. ✅ La MODÉRATION universelle (2026-10-20, demande de Fabien)** : *« ajoute les boutons
     de modération, avec notification systématique aux administrateurs pour se rendre
     directement à la demande, l'inspecter, puis la valider ou la refuser. Quelque chose
     d'universel, uniforme et aligné sur le fonctionnement de WAMA. »* 6a reprenait l'état d'un
     manifeste, posé sur la ligne ; la forme alignée existait déjà : la DEMANDE D'ACCÈS
     (`WAMA_COLLABORATION §4.3`, *la demande et le droit sont la même ligne*).
     - **La demande est une ligne `ObjectGrant`**, niveau neuf `system` (migration `common/0036`) ;
       l'auteur la demande, un ADMINISTRATEUR la tranche (`access_requests.request_promotion`,
       `answer_promotion`, `close_promotion`). Le champ `promotion_requested_at` de 6a est retiré
       des deux lignes (`REMOVAL_LEDGER R164`) : deux états de la même demande auraient divergé.
     - **Une route pour toutes les familles** : `common:api_promotion_request` (registre + pk, ou
       la clé que le registre nomme), brique `wama-promotion.js` (`[data-promotion-request]`) ;
       les familles se lisent aux registres portés dont le propriétaire est facultatif
       (`access_requests.promotion_family`) — skills, thèmes de charte, MODÈLES d'auteur (bouton
       à l'inspecteur du model manager). Une fonction d'utilisateur, au propriétaire
       obligatoire, n'est pas proposée.
     - **La notification mène à la demande** (`/common/requests/<pk>/`, la page des demandes
       d'accès) : famille, auteur, portée, « Inspecter l'élément » (la page de son registre),
       Valider / Refuser ; les mêmes boutons dans la cloche (`notification_panel`). L'auteur est
       prévenu de la réponse ; il voit « Voir la demande » sur l'élément.
     - **Valider = `ownership.promote_element`** : le geste commun de « Rendre système », qui
       promeut aussi le manifeste d'un modèle (`ingest.promote`) et fait suivre le corpus
       (`corpus.follow`) ; « Rendre système » sur la page de l'élément accorde la demande en
       attente. `promote_owned_row` ne touche plus un `source` qui n'est pas une trace JSON
       (celui d'`AIModel` dit d'où vient le modèle).
     - ⚠ **Régression trouvée et réparée au passage** : depuis `c6c428f1` (une page du compte n'a
       plus de volet par défaut), le model manager — page du compte « Modèles » — avait perdu
       TOUT son volet sur le serveur relancé (ressources, propositions à valider, actions) : il ne
       déclarait rien. Il déclare désormais ce qu'il remplit, et le garde des pages du compte
       vérifie aussi l'autre moitié de l'invariant (`tests_volet.test_a_section_the_page_fills_is_rendered`).
     - **Gardes** : `tests_skill_provenance.PromotionRequestTest` (7) ; contre-épreuves rouges :
       tous prévenus, demande jamais close, `source` traitée en trace, cloche ouverte à tous,
       model manager sans volet.
   - **6c. 🔄 Revérification des VOIES DE VALIDATION (2026-12-01→02, demande de Fabien)** : *« Il
     y a les modèles, les backends, les librairies, les app qui utilisent déjà la validation. Les
     souvenirs et le partage aussi. […] vérifier qu'on n'a pas trop de réinventions. »* Inventaire
     relu à la ligne (relecteur au contexte neuf, puis lecture) — treize voies : manifeste proposé
     (`Manifest.promotion_requested_at`), backend (`outputs/backend_*.json`), droit d'installer une
     librairie (`Library.is_allowed`), candidat de prospection (`AIModel.is_proposed`), app / glu /
     tâche d'un rôle (`outputs/`, ligne de commande), souvenir (`MemoryItem.approved_at`,
     `store.review_queue`), partage proposé (`ObjectGrant` `offered`), demande d'accès
     (`ObjectGrant` `requested`), promotion d'un élément d'auteur (`ObjectGrant` `system`), accès à
     une app du bac à sable et rôle métier (`accounts.AccessGrant`), compte en attente. Déjà
     communs : la réponse (`access_requests.close_request`), les destinataires
     (`permissions.administrators`), le partage et les demandes portés par la même ligne.
     - **Doublons relevés** : D1 la demande de promotion d'un manifeste garde sa colonne, quand 6b
       a fait de toute demande de promotion une ligne `ObjectGrant` (`0036` ne l'a retirée que des
       skills et thèmes) — d'où une notification sans Valider/Refuser dans la cloche
       (`notification_panel._REQUEST_URL`) ; D2 l'état « en attente → appliquée » d'une sortie de
       rôle est écrit trois fois, et diverge (`backend_proposals.apply` trace qui et quand ;
       `app_sandbox glue` admet de ré-appliquer une sortie APPLIED, l.1188 ; `run_task.apply_output`
       ne trace ni qui ni quand et n'a pas de refus) ; D3 valider un souvenir écrit sa portée sans
       le partage commun (`store.approve`, l.719-739), là où son jumeau le RAG passe par
       `sharing` (date, cible vérifiée, « Mes partages »).
     - **Trous** : la file des souvenirs ne prévient personne (0 `notify_in_app` dans
       `common/memory/` — soldé le 02/12, ci-dessous) ; l'assistant n'a pas d'outil pour demander un accès ou une promotion,
       ni pour y répondre (seul `answer_offer`, `tool_api.py:4984`) ; aucun geste ne trace le
       passage d'une app du bac à sable en app réelle.
     - **Soldé sans décision** (`356b526c8`) : la description du registre `memories` disait
       « tout pour un administrateur », périmée depuis la décision du 2026-12-01
       (`store.py:765-768`). Puis les GROUPES de ports (`travail` / `prompt` / `reference`), écrits
       à sept endroits, ont un domicile : `function_catalog.INPUT_GROUPS` à côté de `PORT_GROUPS`,
       dans la glu des ports typés — `builtin/app.py` (ex-`APP_INPUT_GROUPS`), trois générateurs,
       deux tests et le rôle `app` le lisent ; valeurs identiques, sorties inchangées.
     - **Accord a priori de Fabien (2026-12-01) : D1**, la promotion d'un manifeste devient une
       ligne `ObjectGrant` `system`. Sous-décisions proposées, à trancher : (1a) le demandeur d'une
       proposition de rôle = le compte qui l'a lancé, sinon aucun (`beneficiary` est nullable) ;
       (1b) la page de décision = `/common/requests/<pk>/`, qui montre le plan (comblés,
       divergences, erreurs), la file du model manager lisant ces demandes ; (1c) les backends
       restent hors de D1 (des fichiers, pas des lignes : `object_id` est un entier) ; (1d) une
       migration recopie les demandes en attente, la colonne reste lisible jusqu'à la relance, puis
       se retire (`REMOVAL_LEDGER`).
     - **Avis du concile du 2026-12-02 sur D2** (six chapeaux, Albert + ILaaS ; 4 chapeaux sur 5 —
       le vert en échec, modèle `mistral-small-3-2-24b-instruct-2506` introuvable chez Albert (404) ;
       l'arbitre, `llama-3.1-8b`, a appelé un outil inexistant et n'a pas conclu : la synthèse est
       la mienne). Blanc : C (les sorties deviennent des lignes, forme `ObjectGrant`). Rouge : pas
       d'option, la rigueur contre la peur de perdre la simplicité du terminal. Jaune : C, en
       gardant la garde de B (voir et refuser au web, appliquer en ligne de commande pour la glu et
       la tâche ; le backend garde son bouton) — « A seule crée un second état à côté
       d'`ObjectGrant` ». Noir : A, extraite de `backend_proposals` (rien à réécrire), qui porte
       aussi la politique de ré-application ; C mélangerait une DEMANDE (accès, partage) et une
       PROPOSITION de code. Réserves communes : une sortie n'est pas une ligne (le coût réel de
       C), l'agent ne doit jamais pouvoir passer sa propre sortie à APPLIED. **Décision de Fabien
       attendue.**
     - ✅ **Décidé par Fabien le 2026-12-02 et livré le jour même** : **D3**, la portée qu'un
       administrateur donne à un souvenir en le validant passe par le partage commun
       (`sharing.moderate_scope` : l'écriture de `partager` — cible nettoyée, ligne datée
       `ObjectGrant` accordée par lui —, sans la règle du propriétaire ni celle de l'unité qui
       couvre : il arbitre, et un souvenir porté au commun reste sans propriétaire) ; la file des
       souvenirs PRÉVIENT (`store.announce_review`, notification GROUPÉE
       `notifications.notify_in_app_grouped` : une par compte, mise à jour tant qu'elle n'est pas
       lue) ; le vocabulaire des entrées est CONSULTABLE (registre DÉRIVÉ `input_ports`, page
       « Entrées des cards » — critère ④ de `WAMA_DATA_WORLD §9quinquies.2`, précédent
       `media_formats` ; un registre à ajout MANUEL reste écarté : second domicile
       d'`INPUT_TYPES`, contournement du refus d'un jeton inconnu). Détail : `WAMA_MEMORY §6`,
       `INPUT_MODEL_MATCHING §6.14`.
     - ⏳ **Reste de D3** : un souvenir partagé n'apparaît pas dans « Mes partages » — cette page
       liste les familles dont le registre déclare `share_modes`, ce qui ouvrirait aussi au
       propriétaire la modale de partage, contre la règle « partager un souvenir se valide par un
       administrateur ». À trancher avec la demande de partage par le compte lui-même.
     - ⏳ **Restent à trancher** : les sous-décisions de D1 (1a à 1d) et D2. Les outils de
       l'assistant pour les demandes viennent APRÈS D1 (règle 5 d'`AGENTS.md`, précédent
       `answer_share_offer`).
     - **D1 et D2 RÉUNIES par Fabien (2026-12-02)** : *« Ce qui est pénible, c'est que chaque
       élément à valider vit uniquement sur la page de son domaine […] il faut que j'aille sur
       chaque page indépendemment pour valider chaque élément. […] Dans Exploitation, il y a déjà
       la section "Opérations". On pourrait ajouter une section "Supervision" par exemple ? […]
       j'aime bien pouvoir valider directement depuis l'assistant […] Que penses-tu de généraliser
       cela ? […] pourrait-on harmoniser, universaliser, uniformiser le fonctionnement avec une
       brique commune ? »*
     - **Avis du concile du 2026-12-02** (six chapeaux, Albert + ILaaS, dossier neutre : sa
       position mot pour mot, dix faits, aucune option proposée ; 4 chapeaux sur 5 — le vert,
       `llama-3.1-8b`, a répondu hors sujet ; l'arbitre, `gpt-oss-120b`, a conclu).
       *Unanimes* : (1) une SECTION « Supervision » de la page Exploitation, pas une page neuve —
       une VUE de ce qui attend, la cloche restant le signal ; (2) valider depuis l'assistant, à
       DEUX vitesses : d'un mot pour ce qui est réversible (partage, accès, promotion), après
       lecture du plan et avec le lien d'inspection pour un modèle, un backend ou une librairie,
       JAMAIS pour appliquer une glu d'app ou une tâche de développement (une écriture dans
       `wama/`, que la doctrine réserve au superviseur) ; (3) une déclaration COMMUNE de ce qui
       attend, lue par la page, la cloche et l'assistant.
       *Partagés sur la forme de la brique* : étendre `ObjectGrant` à une cible par clé (blanc) ;
       une table neuve `SupervisionRequest` avec un rappel par domaine (rouge, retenue par
       l'arbitre) ; un REGISTRE déclaratif sans modèle neuf, comme `common/operations.py` déclare
       les opérations (noir). Objection du noir, vérifiée : l'accord de l'assistant
       (`pending_actions`) est un cache de 15 minutes par fil — fait pour « je m'apprête à faire
       X », pas pour une proposition qui attend trois jours ; l'assistant doit donc LIRE la file
       commune, non la porter.
       *Confronté au code* : la file des propositions est DÉJÀ une brique commune
       (`common/_proposals_queue.html` + `wama-proposals.js`, 2026-11-08), montée par famille sur
       la page de chaque registre (décision de Fabien du 2026-11-07, `WAMA_VOLETS §2`) ; sans son
       paramètre `kind` elle liste toutes les familles, backends compris. **Décision de Fabien
       attendue.**
     - ✅ **Décidé par Fabien le 2026-12-02 (« Ok pour 1 : registre déclaratif », « Pour 2, ok
       aussi ») et livré le jour même** : la brique est un REGISTRE déclaratif, sans table —
       `wama/common/supervision.py` (`PendingKind` : comment LIRE ce qui attend, à quelle VITESSE
       il se tranche, par quel geste EXISTANT ; `waiting`, `decide`). Il ne garde aucun état : il
       relit le magasin de chaque domaine et délègue la décision au geste que le domaine a déjà.
       Chaque domaine pousse ses natures depuis son `ready()` — le substrat
       (`common/supervision_builtin.py` : promotion, demande d'accès, partage proposé, souvenirs,
       sorties de rôle), la gestion des modèles (`model_manager/supervision.py` : manifeste,
       backend), les comptes (`accounts/supervision.py` : accès à une app, rôle métier) ; le
       module du registre n'en nomme aucun. Trois lecteurs : la section « Supervision » de la page
       Exploitation (`common/_supervision.html`, `wama-supervision.js`, route
       `common:api_supervision_decide`), et l'assistant (`list_pending_decisions`,
       `decide_pending` — accord demandé à chaque fois).
       **Les deux vitesses, appliquées** : `word` (partage proposé, promotion, accès à une app,
       rôle) ; `inspect` (manifeste, backend, demande d'accès à une card — l'accepter peut la
       CÉDER) : une ligne sans lien d'inspection n'est pas décidable ; `page` (souvenirs : sur leur
       page) et `terminal` (glu d'app, tâche de développement : VUES avec leur commande, lue à
       `dev_tools.ROLES[…]['applies']`, jamais appliquées) sont refusées par `decide`.
       **Une seule lecture par nature** : la file des propositions et la supervision lisent
       `model_manager.supervision.waiting_proposals` ; « Mes partages » et la supervision lisent
       `sharing.pending_requests` ; la page d'une demande et la supervision répondent par
       `access_requests.answer_any`.
       **Ce que « sans table » coûte, dit** : pas d'historique commun des décisions (chaque
       domaine garde le sien, quand il en garde un) ; pas d'identifiant unique (une ligne se
       désigne par nature + identifiant du domaine) ; chaque affichage relit chaque magasin, dont
       le plan de chaque manifeste ; les sorties de rôle restent des fichiers, sans « qui, quand »
       uniforme (D2 n'est donc PAS soldé : l'état « appliquée » reste écrit trois fois).
     - ⏳ **Restent** : (a) ~~trois voies hors du registre~~ → ✅ soldé le 2026-12-04 (plus
       bas) ; (b) la cloche ne porte toujours pas Valider/Refuser pour un
       manifeste ou un backend (D1, sous-décisions 1a à 1d) ; (c) les outils propres à un domaine
       (`decide_model_proposal`, `answer_share_offer`, `answer_app_access`, `answer_role_request`)
       coexistent avec `decide_pending` — même geste au bout, mais `answer_share_offer` répond
       sans accord quand `decide_pending` en demande un : ✅ unifié le
       2026-12-04 ; (d) la section
       est réservée aux administrateurs (la page Exploitation) : un propriétaire non administrateur
       tranche ses demandes par « Mes partages » ou par l'assistant ; (e) l'état commun d'une
       sortie de rôle (D2).
     - **Point du 2026-12-04** — Fabien : *« Pour 2, oui l'accord partout, on aligne parfaitement.
       […] Pour 3, pareil, il faut aligner complètement […] Je pense qu'il faut attendre la fin du
       travail de l'autre instance pour ne pas se marcher dessus. »* ✅ **Livré le soir même**, la session de
       l'assistant ayant rendu la main (elle porte `answer_share_offer`, celle-ci le registre).
       (c) **DÉCIDÉ : l'accord partout** — `answer_share_offer` attend l'accord comme `decide_pending`,
       et sort de `DIRECT_WRITES` (`tests_tool_effects`), où la session de l'assistant l'avait listé
       exprès (« sa réponse à ce qu'on LUI offre ; elle se retire »). Gardé par `tests_tool_effects` :
       un outil dont le nom commence par `answer_` ou `decide_` n'est jamais listé comme direct
       (la garde passait d'abord par un champ `PendingKind.tool` que rien d'autre ne lisait :
       retiré à la revérification du même jour).
       (a) **Mesuré** : *librairie* — il n'y a RIEN qui attende, le constat du 02/12 était faux :
       `is_allowed=False` est l'état de 111 lignes sur 143, Django compris, et c'est le bouton
       « Installer » d'un administrateur qui le pose (`model_installer.request_library_action`) ; une
       librairie PROPOSÉE par un rôle, elle, est un manifeste, déjà au registre. *Candidats* — 223 en
       base : une ligne chacun noierait la section ; UNE ligne « N candidats », tranchée sur leur page
       (la forme des souvenirs), parce qu'installer demande souvent un choix de variante ou de place :
       ✅ nature `candidate` (`model_manager/supervision.py`), vue des administrateurs et développeurs.
       *Compte en attente* — 0 ce jour ; accepter a son geste (`moderation.activate_accounts`), refuser
       n'en a aucun : ✅ nature `account` (`accounts/supervision.py`), un seul bouton « Activer » — une
       nature peut déclarer qu'elle ne se refuse pas (`refuse_label=''`), et `decide` le dit. Un compte
       pré-inscrit n'y est pas : personne n'attend (`moderation.waiting_accounts`).
       *Relevé au passage* : la page d'une sortie de rôle relisait la déclaration des rôles dans
       `common/views.py` (garde `tests_operations` rouge depuis `e110aefe8`) — une seule lecture
       désormais, `supervision_builtin.role_output_reading`.
       (d) ✅ **DÉCIDÉ (Fabien, 2026-12-04 : « Ok pour 3 ») : la section reste aux administrateurs** — mesuré, aucune ligne n'attend chez les
       15 comptes actifs non administrateurs, et ce qui les concerne (demande sur leur card, partage
       proposé) se tranche déjà à la cloche (`notification_panel.ACTIONS_BY_KIND`), sur « Mes
       partages » et par l'assistant.
       **Un geste, une fonction** — Fabien, le même jour : *« Les modèles candidats sont aussi visibles
       dans le modèle manager. Pour les comptes en attente, ils sont activables aussi depuis la page
       users. Ce n'est pas forcément gênant, mais j'aimerais éviter d'avoir trop de chemins pour les
       mêmes gestes. »* Relevé, écran par écran : les CANDIDATS n'ont qu'un lieu de décision, le Model
       Manager — la supervision n'en montre que le nombre, et son lien ouvre désormais cette page déjà
       filtrée (`?filter=proposed`). Un COMPTE s'ouvre depuis la page Utilisateurs (ligne, sélection),
       la supervision et l'assistant ; le bouton de la ligne réécrivait l'ouverture à la main et ne
       protégeait pas les comptes de visiteur : tous passent par `moderation.activate_accounts`,
       qui note aussi QUI a ouvert. Les autres natures ont plusieurs écrans mais une seule fonction
       finale chacune.
       ✅ **Tranché par Fabien le même jour (« Ok pour toutes tes propositions ») et livré** : (1) l'assistant
       n'a plus qu'UN outil pour trancher, `decide_pending` — `answer_share_offer`, `answer_app_access`,
       `answer_role_request` et `decide_model_proposal` sont retirés (`REMOVAL_LEDGER R284` ; l'API REST et le
       MCP en dérivent) ; `activate_accounts` reste, il sert aussi la sélection. ⚠ Le retrait nu aurait fait
       PERDRE quelque chose : `decide_model_proposal` disait l'étape suivante de la route, que
       `decide_pending` filtrait. Le geste vit désormais à un seul endroit
       (`model_manager/supervision.decide_proposal`, appelé par les boutons de la file, la supervision et
       l'assistant) et son compte-rendu arrive ENTIER. (2) un compte FERMÉ dont la titulaire revient a son
       état, « Fermé, demande à revenir », lu par la page Utilisateurs et listé ici
       (`PROFILES_PERMISSIONS §1.8`). ⏳ Une ligne de compte n'a toujours pas de refus : celle d'une personne
       qu'on ne veut pas rouvrir reste listée.
       🔒 La ligne d'un compte en attente ne donne que son IDENTIFIANT : l'assistant peut la lire avec
       un modèle distant (nom et adresse y étaient, retirés le même jour ; gardé, `tests_directory`).

Relation avec S3 (`AccessGrant`, `PROFILES_PERMISSIONS §8.7`) : S3 répond à « qui a le droit »,
ce chantier répond à « à qui c'est ». Les deux se composent dans `accessible()`, et aucun ne
remplace l'autre.

⏳ **CHANTIER À OUVRIR EN SESSION FRAÎCHE — la SURVEILLANCE GÉNÉRALE de WAMA : fichiers,
appartenance aux comptes, suppression d'un compte, gardes** (décision de Fabien, 2026-12-09).
*« Pour un élément privé non partagé, il ne doit pas passer en système. Je pense qu'il faut passer
par le même système que pour les fichiers inutilisés. Un mécanisme global dans wama qui inspecte
les liens. Aucune promotion au système d'un élément privé. Le mécanisme proposerait la promotion au
système avec vérification et révision si nécessaire, y compris les fichiers à la médiathèque (à
rediscuter) ou la suppression. […] On réutilise, on complète pour faire un fonctionnement
parfaitement aligné, universel et uniforme dans tout wama. Pas de chemins parallèles pour un usage
proche comme le cas actuel. Donc il faut mettre en place un outil de surveillance complet dans tout
wama sur la base de ce qui existe pour la surveillance des fichiers. »* Et sur le compte supprimé :
*« il faut s'assurer qu'on ne perd rien qui est encore utilisé. Et gérer une suppression de compte
proprement et en profondeur. »*
- **Ce qui existe et sert de base (à réutiliser, pas à doubler)** — le motif « relevé de nuit →
  supervision → un administrateur tranche par le geste du domaine » : `media_integrity`
  (`check_media_integrity` : référencé, orphelin, résidu de test, référencé mais absent — deux
  signaux indépendants, jamais le nom seul), `file_references` (qui désigne ce fichier ?
  `referenced_paths`), `unused_models` et `unused_libraries` (marqués la nuit, montrés à la
  supervision, retirés par la route si un administrateur valide), `released_files` (une card
  retirée LIBÈRE ses fichiers, l'utilisateur prévenu), `retention` ; la supervision elle-même
  (`common/supervision.py`, `PendingKind` déclaré par chaque domaine, sans table — 6c ci-dessus) ;
  la provenance et le retrait (`ownership.removal_refusal` / `remove_row`, `access_requests.close_all`).
- **Ce que le chantier ajoute à ces briques** (un seul mécanisme qui inspecte les LIENS, pour toute
  famille — cards et lots, lignes de registre à auteur, manifestes, modèles, fichiers) :
  1. le **compte supprimé** — rien ne part par cascade sans être relevé : ce qu'il possède et que
     personne n'emploie se propose à la suppression ; ce qu'il a PARTAGÉ et qui est encore employé
     revient aux personnes avec qui il l'était (à qui, quand il l'était à plusieurs ou par une
     portée : à décider) ; un élément PRIVÉ non partagé ne devient JAMAIS système — la promotion
     se PROPOSE, avec vérification et révision, comme toute promotion (`access_requests.
     request_promotion`) ; les fichiers : à la médiathèque ou supprimés (à rediscuter) ;
  2. les **liens orphelins** des autres familles, sur le modèle de `media_integrity` ;
  3. les **gardes** : ce que la surveillance relève se montre à la supervision, jamais appliqué
     sans décision.
- **Mesuré le 2026-12-09** : supprimer un compte efface aujourd'hui ses éléments par cascade, SANS
  le geste de retrait, et **le modèle privé d'un compte supprimé deviendrait système** — l'inverse
  de la règle. La mesure (les clés, leur nombre, les deux qui changent la nature d'une ligne) vit en
  `WAMA_COLLABORATION §4.8`, son domicile ; elle ne se recopie pas ici.

## 30. NOTATION COMPLÈTE DES MODÈLES, puis PUBLICATION des évaluations — site web de WAMA (ouvert le 2026-11-12, demande de Fabien) 💡

> Intention : `WAMA_VISION_COMPLET §10.4` (publier) et `§1.5` (répétabilité, reproductibilité).
> Méthode et décisions : `WAMA_QUALITE` §0 « AVIS DU 2026-11-12 », M8, M9, Q10. Rien d'implémenté ;
> ce plan dit l'ORDRE, il ne recopie pas la méthode. ⚠ Deux domiciles qu'il ne double pas : la
> SÉLECTION centralisée vit en **§5b** (30.1 en est la suite, pointée là-bas), l'ordre des paliers
> de MESURE en `WAMA_QUALITE §9` (P0–P6, la mesure d'entrée est P4).
> 📜 *2026-11-18 (recadrage de Fabien)* : la mesure interne devient un **système de mesure STANDARD
> de WAMA**, adopté app par app dans les trois mondes, déclaré au manifeste, planifié par l'existant
> (battement, « Programmer… », campagnes nocturnes et du week-end), borné par la charge. Inventaire,
> cible et questions : `WAMA_QUALITE §10`. **Le tirage ne change pas tant que la mesure n'est pas
> éprouvée** : les points 3 et 4 de 30.1 attendent. Rien d'implémenté.

**30.1 Trous de sélection et de notation (Q10)** — 🔄 avis et décisions de Fabien le 2026-11-12,
avis du concile (« correcte avec corrections ») lu dans `WAMA_QUALITE §0` :
1. ✅ *(sélecteur le 2026-11-12 — 1 365 tirages mesurés, 18 changent, tous en « Rapide », vérifié
   en service le 13/11 ; la prévision le DIT le 2026-11-13 : `WAMA_QUALITE §0` « MARCHE 1 » et
   « MARCHE 2 »)* le curseur
   borne l'inconnu par l'étendue de la POPULATION de l'échelle retenue (du lot à
   défaut), trois verdicts (battu même au mieux ; gagnant même au pire, sur un coût MESURÉ
   seulement ; indéterminé → prudence) et dit l'étage, l'échelle, la population, les modèles non
   comparés — dans le sélecteur commun seul (`model_selector._quality_scalars` / `intent_choice`),
   donc pour toutes les apps et `best_installed` ;
2. ✅ *(2026-11-14 : `WamaModelHelp.qualityNote`, `WAMA_QUALITE §0` « POINT 2 LIVRÉ »)* les notes
   pertinentes dans les descriptions des modèles, CALCULÉES à l'affichage dans l'aide
   commune `WamaModelHelp` (court sous le sélecteur, long en ⓘ — §5b « Descriptions à deux
   tiers »), jamais recopiées dans `description` / `description_short` ;
3. ⏳ une échelle de qualité PRINCIPALE déclarée par tâche, les autres (N, pas deux) par
   dominance — un seuil déclaré seulement s'il se justifie (tranché par Fabien le 2026-11-12 ;
   1ᵉʳ cas : effets sonores du Composer, CLAP puis FAD) ;
4. ⏳ la mesure d'entrée d'un modèle neuf = `WAMA_QUALITE §9` P4 précisé (cases PÉRIMÉES,
   nocturne), à lever de la décision du 28/09 ; priorité aux modèles « indéterminés », mesure en
   priorité GPU la plus basse dans un créneau déclaré ; corpus admis sous conditions (déclaré,
   catégorie, source de vérité, confronté à l'humain, date de revalidation) ; toute note interne
   porte son intervalle de confiance (bootstrap sur les items ; bootstrap APPARIÉ pour comparer
   deux modèles sur les mêmes références) — un écart non significatif ne classe pas.

**30.2 Notes complémentaires** — ⏳ répétabilité et reproductibilité par plan d'expérience (M9,
hors de l'échelle de qualité) ; ⏳ étoiles des utilisateurs lues comme des duels (M8, Q4) —
**après le travail en cours, et seulement si c'est vraiment pertinent** (Fabien).

**30.3 Publication** — 💡 quand la notation est éprouvée sur assez de modèles : rapports
d'évaluation publiés, puis un site web de WAMA (présentation + connaissances acquises). Préalables :
les rapports GÉNÉRÉS de toutes les tâches mesurées (`WAMA_QUALITE §9bis`, transcription encore
recopiée), le quatrième public dérivé de la doc (`§25`), un export séparé de l'instance (`§18.3`,
même logique), la règle de licence et de données (`WAMA_VISION_COMPLET §9.1`). Décision de Fabien
au moment venu.

**30.4 Question consignée, rien à faire** — musique et paysages sonores dans le Composer : deux
MODES plutôt que deux domaines, si leurs réglages divergent (`WAMA_QUALITE §0`, à rapprocher de
`composer/utils/model_choice.py:13-14`).

## 31. EXPLOITER et DÉVELOPPER WAMA depuis WAMA — idées consignées, rien de décidé (ouvert le 2026-11-12, Fabien) 💡

> Consignation de VISION, volontairement peu précisée (« très exploratoire pour le moment »). Rien
> n'est construit de ce qui suit, sauf mention ✅. Né d'une parenthèse sur l'assistant : la relance
> depuis WAMA « fait gagner du temps et permet de continuer à travailler en relançant par étapes,
> comme les étapes du Cam Analyzer — une uniformité de comportement ».

**31.1 Une page d'EXPLOITATION** ✅ 2026-11-14, première version (`common:operations`, menu Admin → Exploitation ; `common/operations.py`, `wama-processes.js`, `wama-operations.js`, `tests_operations`) : les processus y ont déménagé (la page des modèles ne garde que les services), sept opérations déclarées se lancent en tâche de fond (`dev_run_operation`, que l'assistant appelle aussi), les six derniers rapports nocturnes s'y lisent avec leurs rouges et leurs verdicts absents. ⏳ Restent : suivre une opération COMME UNE CARD (aujourd'hui une liste avec la fin du journal ; les familles suivies hors des files, `job_families`, sont la voie) ; lancer un scénario nocturne à la demande (`run_nightly_tests --id` écrit un rapport, qui se mêlerait aux nocturnes) ; les opérations qui ÉCRIVENT (régénérer le corpus, les blocs de doc) — non offertes, à décider. Le constat d'origine — la page du model manager porte désormais des gestes qui ne
concernent plus les modèles : relancer un worker, tous les workers, la passerelle, un serveur MCP,
le serveur web, WAMA entier (✅ 2026-11-11 et 12, `service_supervision.processes_overview`). Fabien :
*« à force de multiplier ce que j'ai le droit de relancer, on alourdit la page du model manager
[…] certaines fonctions pourraient être intéressantes à exécuter depuis WAMA, comme les tests,
check_docs… Ne faut-il pas un endroit pour centraliser tout ça ? »* Piste (session du 12/11, à
valider) : une page d'administration « Exploitation » dans la section WAMA du menu, qui rassemble
(a) les processus à relancer — lus de la même brique, donc déplacés sans réécriture —, (b) des
OPÉRATIONS déclarées (contrôles mécaniques : `check_docs`, `doc_facts --check`,
`manifest_export --check`, `check_app_conformity`, un test ciblé — ✅ `dev_run_tests` pour
l'assistant), lancées en tâche de fond et SUIVIES comme une card, (c) les rapports nocturnes. Le
model manager ne garderait que les services qui tiennent des modèles. À rapprocher de la suite du
pipeline universel (`ROUTE §10.6`) : une opération est un process, une relance par étapes en est le
geste commun.

**31.2 Une app « Coder »** ⏳ — consulter et ÉDITER le code depuis WAMA, développeurs et
administrateurs seuls : en quelque sorte un IDE intégré. Elle porterait aussi la page de RAPPORT
d'une tâche de développement (aujourd'hui la notification ouvre le fil de l'assistant, faute de
page — ✅ 2026-11-12). À articuler avec la levée progressive de la règle « wama-dev-ai ne touche pas
au code » (`AGENTS.md`) et avec les outils d'inspection de l'assistant (`dev_inspect`).

**31.3 Une app de consultation de la BASE** ⏳ — simplifiée, à la manière de pgAdmin ou de SQLite
Studio. Question d'ordre laissée ouverte : avant ou après l'explorateur du monde Data, qui consulte
déjà les données d'un dataset (`WAMA_DATA_WORLD.md`) — les deux lisent des tables, une seule brique
de consultation est à viser.

**31.4 Le menu du compte** ✅ 2026-11-12 (décision de Fabien, « parfaitement schéma-driven ») — quatre
sections DÉCLARÉES (`app_registry.ACCOUNT_SECTIONS` : libellé, rang, icône, `submenu`) : « Mon espace »
dépliée (ce qui n'appartient qu'à moi, libellés en « Mon / Mes »), puis « Mon atelier » (Skills,
Prononciations, Fonctions), « WAMA » et « Administration » repliées en sous-menus — le mécanisme du
menu Applications. Une page change de section par sa déclaration (`register_account_page(section=…)`).
L'intitulé « Mon atelier » reste à confirmer par Fabien (« Ma personnalisation » envisagé) : il se
change en un mot, dans la déclaration.

**31.5 Écrire une FONCTION à soi** ⏳ — trou relevé par Fabien dans « Mon atelier » : les skills et les
prononciations se personnalisent, pas les fonctions (prévu au chantier du monde Data). Idée : un petit
éditeur de code dans la page Fonctions pour en ajouter une à la main, et l'assistant pour l'écrire en
langage naturel — comme pour les skills et les prononciations. À rapprocher de 31.2 (même éditeur).

**31.6 WeasyPrint, sous-exploité ?** ⏳ à vérifier (question de Fabien, 2026-11-12). Mesuré : il est
DÉJÀ dans WAMA, comme moteur de REPLI du rendu HTML → PDF (`common/utils/html_render.py`, en-tête :
Chromium préféré — CSS moderne complet, JavaScript exécuté ; WeasyPrint — CSS partiel, pas de
JavaScript, mais aucun navigateur à provisionner) et dans le converter
(`converter/backends/document_backend.py`). Il ne peut donc pas rendre la présentation (scène 3D,
scripts). À auditer : ce qu'il apporterait pour les DOCUMENTS paginés (en-têtes et pieds de page,
numérotation, signets, métadonnées, pièces jointes, PDF/A) — exports du transcriber, du writer, des
rapports — là où Chromium imprime une page d'écran. Lié : la vidéo lisible dans le PDF de la
présentation (proposition du 12/11, `PROJECT_STATUS`), qui demande une retouche du PDF après rendu.
✅ **La vidéo jouable dans le PDF, livrée le 2026-11-19** (demande de Fabien : « exporter le pdf de la
présentation et que la vidéo soit lisible […] universel et réutilisable sans avoir de nouveau de code à
écrire »). Pas par WeasyPrint — mesuré : sa version 69.0 ne produit aucune annotation multimédia
(seulement des pièces jointes), et il n'exécute pas la présentation. Le rendu reste Chromium ; chaque
étape relève les `<video>` que sa frame CONTIENT (la règle du moteur, `wama-presentation.js`), et
`pdf_pages.embed_videos` (PyMuPDF) les embarque à leur place — annotation Screen + action Rendition,
jouée à l'affichage de la page et au clic, l'image de la page (l'affiche) dessous. Toute vidéo posée
dans une présentation au moteur canvas l'est d'elle-même. Mesuré : export réel de la présentation,
37 pages, 36,4 Mo, la vidéo (30,6 Mo, octets intacts) page 34, à la place de la vidéo de la
diapositive. **Lecture constatée par Fabien** (2026-11-19) : Firefox ✅ ; Acrobat Reader ✅ sur le poste
de développement (Acrobat 26.2 — il ouvre le lecteur multimédia de Windows dans la diapositive) ;
Chrome et Edge ✗ (leur lecteur PDF intégré ne joue aucun multimédia) ; un ancien Acrobat X ✗ (il
renvoie vers une page de téléchargement de lecteur qui n'existe plus). ⏳ Un document A4 (rapports,
fiches) n'embarque pas encore ses vidéos — aucun n'en contient.
✅ **La QUALITÉ de l'export, réglable, le même jour** (Fabien : « un pdf de 35 Mo me semble un peu
conséquent […] un paramètre à pouvoir régler via les capacités du converter […] une petite modale à
l'export pdf […] centralisé et parfaitement aligné sur le fonctionnement du converter ») :
- le converter RÉDUIT une vidéo : `resize_w` / `resize_h` valent pour la vidéo (son moteur les lisait
  déjà), et le plafond `resolution_cap` ramène le côté court à une définition sans jamais agrandir ;
  le cran « Rapide (web) » vidéo passe à 720p en CRF 28 (décision de Fabien) — garde
  `converter.tests.VideoResolutionCapTest`, par ffmpeg réel ; ⚠ trouvé le soir même : déclaré au
  schéma sans COLONNE, le plafond était affiché par la ⚙ et jamais enregistré sur un job de la file
  (le curseur au cran « Rapide » le perdait aussi) — colonne `resolution_cap` ajoutée
  (`converter/0015`, `db_default`), lue par la tâche (`job.options`) ;
- l'export lit la qualité de la SORTIE commune (`output_formats.output_quality_param`, fabrique
  extraite de `output_format_params`) : `page_pdf.export_params` / `read_export_options`, une
  présentation seulement ; la modale est la modale commune (`WamaParams.renderSettingsModal`), ouverte
  par tout lien qui déclare `data-wama-export-options` (`common/js/wama-export-options.js`) ;
- les vidéos sont réencodées en MP4 par la conversion synchrone du converter
  (`apply_inline_conversion`, celle des autres apps), dans un dossier de travail ; les images des pages
  prennent la qualité JPEG du préréglage image (80 / 90 / 98 au lieu de 88 en dur).
Mesuré sur la présentation (37 pages) : Rapide **10,2 Mo** (vidéo 6,8 Mo) · Équilibré 37,3 Mo (vidéo
32,7 Mo, PLUS lourde que la source de 32,1 Mo : ce cran garde la pleine définition en CRF 20) ·
Qualité 51,6 Mo. ✅ Décision de Fabien le même jour : l'export part de « Rapide » (`page_pdf.export_params`
déclare `default='web'` à la fabrique commune, dont le défaut reste « Équilibré » partout ailleurs) —
le bouton de la page de présentation, qui exporte sans modale, aussi. Constat (corrigé le 2026-11-25, ce n'est pas un reste à faire) : le
bouton PDF de la page de présentation elle-même (page autonome, sans Bootstrap ni `WamaParams`)
exporte au cran « Rapide », sans fenêtre de choix — c'est la décision ci-dessus ; le choix de la
qualité reste offert depuis les pages de WAMA (`data-wama-export-options`).

**31.7 La PERSONNALISATION, cartographiée puis alignée** ⏳ — à ouvrir APRÈS le travail en cours
(Fabien, 2026-11-19 : « On ne le fait pas maintenant […] quand on aura terminé le travail en cours »).
Les questions posées, telles quelles :
- **Les options avancées en ACCORDÉON, systématiquement** : elles SURCHARGENT le préréglage ou le
  profil de réglages de l'utilisateur, et permettent du même coup de CONSULTER ce que le préréglage
  ou le profil pose. *Mesuré le 2026-11-19 :* l'accordéon existe au commun (`Param.advanced`,
  `param_schema.py:176`, groupe « Avancé » rendu par `wama-params.js`) et la cascade aussi
  (`param_schema.effective_settings` : défauts du schéma ← préréglage ← réglages posés) ; il est peu
  employé — dans le converter, seule la qualité d'IMAGE est `advanced`, les réglages vidéo que le
  curseur écrit (CRF, définition maximale) sont en clair.
  ✅ *2026-11-25, converter* : tout réglage qu'écrit le curseur est `advanced` (règle lue dans sa
  table, `params.SLIDER_WRITES`), le curseur DIT ce qu'il pose (`Param.effect_source`) et s'applique
  à la naissance (`WAMA_LLM`, bloc « 2026-11-16 — fil web n° 46 », point 7). *Mesuré le même jour, à reprendre ici :* sans étapes déclarées
  (`WAMA_APP_PROCESSES` vide), le rendu par GROUPES de `WamaParams.render` range un réglage
  `advanced` qui a un `group` dans son groupe, à plat — seul l'avancé SANS groupe forme l'accordéon
  (branche `groups` du rendu) ; avec des étapes, il va dans l'« Avancé » de son étape.
  ⏳ *Revérification du 2026-11-26 — le générateur ne suit pas encore :* côté SERVEUR, la
  déclinaison du curseur est du code du converter (`converter/views.py` : `apply_birth_settings`,
  `_remembered_drop`, `_apply_quality_gesture`, la vue `api_presets` ; `converter/tasks.py` :
  `_derive_media_type`). Régénérée, la jumelle recevrait la déclaration (`effect_source`, par son
  schéma) et donc la note — servie par la route du converter RÉEL, que le registre JS
  `EFFECT_SOURCES` nomme par son URL —, mais sa naissance n'appliquerait pas le curseur
  (`converter_01/views.py:84`, `_element_settings` sans couche préréglage) et sa propre vue
  `api_presets` est un trou de glu (501, l.168). Remède, avant la régénération des jumelles : une source d'effet
  DÉCLARÉE côté serveur (clé `effect_source` → déclinaison, enregistrée par l'app), lue par la
  cascade commune (`new_element_settings`), par la mémoire du volet (`save_panel_settings` : ce que
  le curseur a écrit n'est pas un geste), par le geste sur un élément, et servie par une route
  commune, que le JS interroge par la clé seule.
  🔄 *Le même jour :* le registre serveur existe (`common/utils/effect_sources.py` :
  `register_effect_source`, inscrite par le converter dans son `AppConfig.ready()`) ; la naissance
  commune (`new_element_settings`) et la mémoire du volet (`save_panel_settings(context=…)`) le
  lisent, le générateur passe la nature à la mémoire du volet (`views_gen`), et la note sous le
  curseur lit la route commune `common:intent_effect` — `EFFECT_SOURCES` et `_remembered_drop`
  retirés, `api_presets` ne sert plus d'effet. Garde au commun, sur une source de test :
  `tests_birth_settings.ASliderThatWritesSettingsTest`. ⏳ Restent propres au converter, donc pas
  hérités par la jumelle : le geste sur un élément EXISTANT (`_apply_quality_gesture`,
  `_quality_spread` — un outil qui ne poste que la position ; l'interface, elle, poste les champs
  que le curseur a écrits), la trace `quality_preset`, et l'arrivée de la nature d'une ligne d'URL
  (`tasks._derive_media_type`).
  ✅ *2026-11-27 :* la clé de la source s'appelait `converter` — le NOM de l'app, que la génération
  d'une jumelle renomme (`converter_01`) : la jumelle déclarait une source que personne n'inscrit.
  Elle s'appelle `encoding_quality` ; garde `test_every_source_named_by_a_schema_is_registered`
  (toute source qu'un schéma nomme, jumelles comprises, est inscrite et n'est pas un nom d'app ;
  contre-épreuve rouge). La route a son outil d'assistant, `get_slider_effect`. Jumelles :
  `enhancer_01` (vues) et `imager_01` (schéma) régénérées ; ⏳ `converter_01` et `transcriber_01`
  ne se remettent à jour qu'en les RECRÉANT (`app_sandbox remove` + `create` + substitutions) — le
  modèle généré du converter perd `cross_app_options` que sa glu lit, les vues générées du
  transcriber n'ont pas deux fonctions que sa glu importe, et leurs copies datent du 06/11
  (`channels` en 4 caractères, sans `encoder_preset` ; vues qui passent encore
  `item_empty_is_value`). Mesuré : `transcriber_01` est vide, `converter_01` ne porte que cinq lots
  vides du compte des tests nocturnes (`wama_nightly_dev`). Recréation soumise à Fabien ; les
  mots-clés de R248 se retirent après.
  ✅ *2026-11-28 (accord de Fabien) :* les deux jumelles sont RECRÉÉES (retrait, copie fraîche,
  migration ; rien d'autre que les cinq lots vides n'est parti). `converter_01` : apps, schéma,
  urls, vues, gabarits, tâches, `function_specs` et static générés — schéma, vues et tâches
  ENSEMBLE (`params+urls+views+templates+tasks+function_specs` en une substitution : chacun
  seul revient au témoin, les copies se citant) ; son schéma nomme la source `encoding_quality`
  et ses vues naissent par la cascade commune ; `models` reste la copie (trou connu,
  `cross_app_options`). `transcriber_01` : apps, tâches, `function_specs`, static ; le reste est
  la copie fraîche (trou connu : `surfaces.py` et `apps.py:34` nomment `_editor_segments` et
  `correction_saved`, que les vues générées n'ont pas ; `surfaces` n'a rien à générer).
  ⚠ *Trouvé à cette occasion — le TÉMOIN d'une jumelle vieillit.* Une substitution qui échoue
  rend le fichier à son `.temoin`, la copie du jour de la création (`app_sandbox._substitute`,
  « Échec → RETOUR AU TÉMOIN »), jamais à ce qui tenait juste avant. Relevé par AST des témoins
  de vues contre les signatures actuelles de `common/utils` : trois passent un mot-clé retiré
  (`empty_is_value` — `anonymizer_01` à `make_batch_views` ; `enhancer_01` et `reader_01` à
  `make_batch_views` et `new_element_settings`), et celui de `composer_01` passe
  `item_empty_is_value`. Y revenir laisserait la jumelle en erreur d'import — elle seule, ses
  adresses s'incluant sous garde (`common/sandbox.py:413-423`). ⏳ Deux sorties, à décider par
  Fabien : recréer ces quatre jumelles (témoins frais), ou qu'un échec rende le fichier
  d'AVANT la substitution. D'ici là `item_empty_is_value` reste accepté sans être lu
  (`item_views.make_item_views`) : la fin de R248 est suspendue à ce point.
  ⚠ *Second défaut trouvé, réparé à la main :* le retrait d'une jumelle défait ses tables dans
  la base de TEST conservée par `migrate <label> zero` (`app_sandbox._remove`, 1 ter), qui rend
  « rc=0 » sans rien retirer quand la base de test porte les tables SANS leur migration
  enregistrée. Mesuré après la recréation de `converter_01` : ses trois tables d'avant (44
  colonnes, `channels` en 4 caractères) y restaient, et TOUTE suite échouait au montage
  (`relation "converter_01_conversionbatch" already exists`), pour toutes les sessions. Réparé
  sur la seule base de test (`migrate converter_01 0001 --fake` puis `zero`). ⏳ Le retrait
  devrait VÉRIFIER qu'il ne reste aucune table `<label>_%` dans la base de test.
  ✅ *2026-11-29 (accord de Fabien : « recréer les quatre autres jumelles ») :* `anonymizer_01`,
  `enhancer_01`, `reader_01` et `composer_01` sont RECRÉÉES, témoins frais. Mesuré avant le
  retrait : leurs tables étaient vides (base réelle et base de test), aucun fichier touché hors
  substitution ; seules partent neuf révisions de `reader_01`, d'un même compte, sur des éléments
  déjà retirés. La base de test est restée propre après chaque retrait (aucune table, aucune
  migration enregistrée — vérifié avant chaque création). État rendu, celui d'avant :
  `anonymizer_01`, `enhancer_01` et `reader_01` entièrement générées (apps, schéma, urls, vues,
  gabarits, tâches, `function_specs`, modèle, static ; `surfaces` pour le reader) ; `composer_01` :
  apps, schéma, urls, vues, gabarits et static générés, ses tâches, `function_specs` et modèle
  restant la copie (trous de glu : ne pas les régénérer tant que le générateur ne sait pas écrire
  ses glus, relevé du 19/11).
  ⚠ *Trouvé à la recréation de `composer_01` — une copie PÉRIMÉE cachait un trou du générateur.*
  Son groupe schéma + urls + vues + gabarits, généré depuis le 26/11, est d'abord revenu à la
  copie : le modèle du composer déclare depuis le 07/11 le `derive` de son ingest dans ses VUES
  (`wama.composer.views._ingested_name`), que les vues générées ne portaient pas — l'ancienne
  jumelle ne tenait que parce que sa copie du modèle datait du 06/11. Comblé dans le générateur
  (`views_gen.render_views` pose le trou de glu d'une fonction nommée dans les vues, comme
  `tasks_gen`, `function_specs_gen` et `surfaces_gen` pour leurs modules — `ROUTE §S`), garde
  générique `tests_codegen_agreement.WhatAStringNamesIsDefinedByItsGeneratedModuleTest` ; rejouée,
  la substitution tient.
  ✅ *Fin de R248 le même jour :* plus aucun fichier, témoin compris, ne passe
  `item_empty_is_value` — il est retiré de la signature de `make_item_views`.
  ✅ *2026-11-29, le soir (accord de Fabien : « corriger les deux défauts d'`app_sandbox` ») :*
  **① un échec rend le fichier d'AVANT la substitution**, plus le `.temoin` : ce que portait
  chaque fichier est lu juste avant d'écrire (`_held_before`) et rendu tel quel (`_give_back`) —
  un fichier généré qui tenait reste généré, une copie retouchée depuis sa création revient
  retouchée, un module de tâches retiré revient, un fichier neuf est retiré. Le registre suit le
  disque : la cible qui tenait garde son verdict `ok`, l'essai manqué est gardé à côté
  (`last_attempt`), et c'est lui que lit la chaîne pour rejouer un groupe. Des gabarits qui
  tenaient générés ne ramènent plus les vues à leur copie (le couple tient). Le témoin reste la
  référence du diff et la destination d'un `revert` DEMANDÉ — qui, lui, rend toujours la copie du
  jour de création et dit si elle ne rend plus.
  **② le retrait LIT la base de test** (`_twin_leftovers` : tables `<label>_…` et migrations
  enregistrées, par une connexion à part) et la traite EN PREMIER (`_clear_test_database`) :
  `migrate zero` si une migration y est enregistrée ; des tables sans leur migration sont
  rattachées à la première (`--fake`) puis défaites — le geste fait à la main le 28/11 ; s'il
  reste quoi que ce soit, le retrait s'arrête en le nommant, AVANT d'avoir touché la base réelle,
  le registre ou le paquet. La base réelle est lue aussi après son `migrate zero` (elle ne se
  répare pas d'office : le retrait s'arrête et nomme). Gardes :
  `tests_sandbox_coherence.FailedSubstitutionGivesBackWhatHeldTest`,
  `RemovalLeavesNothingInTheTestDatabaseTest`, `TwinLeftoversTest` ;
  `tests_boot_cost.SubstitutionChainTest` (la chaîne lit l'essai).
- **Les profils de réglages de l'utilisateur, et leur ÉDITION** : l'alignement n'est peut-être pas
  terminé. *Mesuré :* la table commune `common.UserAppSetting` (avec `ElementPreference`) cohabite
  avec TROIS modèles propres à une app — `converter.ConversionProfile`, `cam_analyzer.AnalysisProfile`,
  `enhancer.UserSettings` — à confronter à la règle « réglages retenus : UNE clé pour toutes les apps »
  (`2c5befc01`, 2026-11-12) avant toute page d'édition.
- **Une page de personnalisation des FORMATS DE CONVERSION ?** La page « Formats médias » existe
  (registre `media_formats`, section « WAMA ») ; les préréglages de qualité vivent dans le converter
  (`quality_presets.py`).
- **Les raccourcis clavier** se règlent aujourd'hui sur la page « Briques UI » (section « WAMA »,
  `account_page=True`) ; viendra une page de gestion des CONTRÔLEURS (clavier, souris, périphériques,
  capteurs, contrôleurs MIDI…).
- **Une page « Personnalisation » dans « Mon atelier »**, qui centraliserait l'accès à toutes les
  pages de personnalisation — la crainte de Fabien : qu'à force de personnalisations, l'utilisateur ne
  s'y retrouve plus. *Mesuré :* « Mon atelier » compte trois pages (Skills, Prononciations, Fonctions) ;
  le reste de ce qui se personnalise est ailleurs (« Mon profil », « Briques UI », dispositions de
  page — `reset_page_layout` —, thèmes `UserTheme`, pipelines du Studio `StudioPipeline`).
- **La cartographie COMPLÈTE**, actuelle et à venir — Studio (pipelines réorganisés par chacun) et la
  future application de création d'interfaces par assemblage de briques UI (`WAMA_VOLETS §3-ter`)
  compris —, pour vérifier que tout ce qui touche à la personnalisation suit le même fonctionnement
  (déclaré, au commun, provenance et promotion de `ROADMAP §29`).
La règle posée par Fabien pour ce chantier : *« On ne suppose rien, on ne devine rien, on ne casse rien,
on ne perd rien. On aligne, on complète l'existant si nécessaire, on fait les meilleures UI/UX
possibles »* — au commun, réutilisable partout, via les capacités du converter pour ce qui est des
formats et qualités.

## 32. PÉDAGOGIE, INSTRUMENTS, PÉRIPHÉRIQUES, ÉDITION DANS L'APERÇU — idées de Fabien (ouvert le 2026-11-19) 💡

> Renvois SUCCINCTS vers la vision, où vit le détail (Fabien : « compléter la roadmap pour ne rien
> oublier de ce qui est consigné dans la vision, de façon succincte, avec renvoi »). Rien n'est
> construit de ce qui suit, sauf mention ✅ ; aucun ordre n'est décidé.

- **32.1 Application d'enseignement (« Teacher », nom de travail)** ⏳ → vision §6.4 : enseigner,
  s'entraîner, être évalué (langues, matières, les deux ensemble ; musique : notes qui tombent,
  volume main droite / main gauche, volume par piste MIDI, vitesse) ; rapport d'erreurs de l'élève ;
  interfaces par assemblage de briques sur l'axe et le transport communs.
- **32.2 Vidéos de cours, de démonstration, de tutoriel** ⏳ → vision §6.4 : briques vidéo, piano et
  partition composées par l'utilisateur ; domicile (Composer ou autre app) à décider. Demande à la
  brique partition un **défilement continu sur une ligne**, et au mixeur la **gestion du MIDI**
  (volume par piste) — consignés aussi au chantier des pistes (`PROSPECTION_PIPELINE`, bloc du
  2026-11-19).
- **32.3 Instruments 3D jouables, méta-instrument virtuel** ⏳ → vision §6.5 : instruments virtuels
  qui montrent le jeu (contrôleur MIDI ou corporel), contrôle par le corps, les mains, les yeux, la
  tête ; casque de réalité virtuelle ou projection. Domicile à décider.
- **32.4 Gestionnaire de périphériques et de contrôleurs externes** ⏳ → vision §11.4 : équipements
  du PC de l'utilisateur (clavier, souris, contrôleur MIDI, carte son, caméras, micros, contrôleurs
  3D et corporels) ; une voie directe pour la plupart, LSL et RTMaps comme options de flux. ↔ La
  page de gestion des CONTRÔLEURS évoquée au §31.7.
- **32.5 Édition légère dans l'aperçu** → vision §3.6. ✅ 2026-11-19, premier cas : un onglet de
  l'aperçu écrit là où un emplacement de la page le déclare (`BrickSlot.face`, `ROUTE §F3b`) — le
  mixeur des pistes séparées du composer. ⏳ Mixage rapide depuis l'aperçu d'une partition, en
  potentiomètres ; d'autres apps dont l'édition tiendrait dans l'aperçu.
- **32.6 Organiser la file au-delà d'un lot** → `MODES_QUEUE_UX §5quater`. ✅ 2026-11-23 : la
  FAMILLE d'une card (option B du concile du 19/11, décidée par Fabien) — une source seule reste
  une card seule, ses cards dérivées vivent dans un lot à elles rangé SOUS elle, nommées par ce
  qu'elles en sont ; la relation n'a pas de profondeur (film, séquences, plans). Dossiers dans les
  files : rejetés. ⏳ Rendre le lot dérivé sous une source qui est la fille d'un vrai lot ; les
  familles d'avant passent par `manage.py split_family_lots --apply`.
- **32.7 Prompteur intelligent** ⏳ → vision §6.6 : une app dédiée dont le texte ou la partition défile en
  suivant le média, ou l'UTILISATEUR (les notes qu'il joue, sa parole et ses lèvres), la vitesse restant
  réglable à la main. Une brique commune : l'app d'enseignement (32.1) l'emploiera pour suivre le rythme de
  l'élève. Le contrôleur de vitesse attend le registre des contrôleurs (32.4). Candidate au premier essai de
  création d'app par briques : frontière avec 32.1, périmètre et avis du concile en vision §6.6.1 ; préréglages
  de page par niveaux en `WAMA_VOLETS §3-ter` — ~~décisions de Fabien attendues~~ **décidé le 2026-12-05** :
  frontière par le BUT ; premier essai = texte, vitesse à la main, menée par un média ou par les mouvements de la
  bouche, caméra ; l'INTERFACE d'une app (briques, onglets, volets, esthétique, adresse d'une app publiée) est un
  objet À PART des profils de réglages (§22.5), son nom et son niveau restent ouverts ; les surcouches (ce qu'un
  lecteur dessine par-dessus le média) en sont un troisième (session « Anonymizer : édition vidéo et audio »). La
  palette des briques, qui devait venir avant, est livrée le même jour (`WAMA_VOLETS §3-ter`, marches ② à ⑤ :
  remettre, ajouter, dans sa propre fenêtre, et les pages disposées d'un compte à rétablir). Reste la page vierge.

---

## 33. App **Bibliographer** — explorer l'état de l'art en constellation (ouvert le 2026-11-26, demande de Fabien) 💡

> **Statut : cadrage et plan d'attaque. RIEN n'est implémenté, rien n'est décidé hors mention.**
> Demande de Fabien : une app, au bac à sable d'abord, qui part d'une consigne, de fichiers ou
> d'adresses pour interroger des sources de publications scientifiques et rendre une
> **constellation** des publications, avec des facteurs de proximité réglables ; un clic donne la
> fiche (résumé, auteurs, lien d'accès, téléchargement) ; une publication ou une zone sélectionnée
> part vers une autre app (Describer, Writer, future app de vulgarisation). Interface simple, le
> reste délégué à d'autres apps. Construite par la route de génération, pour l'éprouver.
> Précédent déjà écrit : « la recherche, le dédoublonnage et les citations sont un pipeline déclaré
> dans WAMA » (§21.5, décision 5).
>
> **Domicile** : cette section, comme le Writer au §21 avant sa naissance. Quand l'app existera, son
> `README.md` deviendra la référence du domaine (ligne à ajouter alors à la table d'`AGENTS.md` et à
> `docs_catalog.py`).
>
> **Sources** : le code de WAMA lu le 26/11 (lignes citées) et trois recherches web du même jour.
> Marques des faits externes : **[V]** page officielle lue · **[3P]** source tierce seule ·
> **[NV]** non vérifié, à recontrôler avant de coder (liste au 33.9).
>
> **Consignations liées** (ajoutées à la revérification du 2026-11-29 — la première version de
> cette section ne les citait pas) :
> - l'intention vit dans la vision : « ⏳ une source SAVANTE parmi les outils » de l'assistant et de
>   ses sous-agents (`WAMA_VISION_COMPLET` Partie 5, « Plusieurs agents pour une demande ») ;
> - `WAMA_HARNESS §7.4` : un sous-agent n'a aujourd'hui aucune source savante, et « l'outil de
>   lecture d'une source savante s'y rattachera, pas à côté » ; le même jour que cette section, un
>   agent **bibliographe** est entré au concile (`c343c4274`, rôle `bibliography`) : il n'a que le
>   web et recevra l'outil de la marche M1 sans câblage, parce que les outils d'un sous-agent
>   dérivent des marques de lecture (`tool_api.sub_agent_tools`, `tool_api.py:193`) ;
> - la file des chantiers de la clôture du 2026-10-29 portait déjà « une source SAVANTE pour la
>   bibliographie (OpenAlex / HAL / arXiv) » (`PROJECT_STATUS`, point 5 de cette file) : la marche
>   M1 est ce chantier.

### 33.1 Ce que l'app EST — et ce que le premier cadrage avait de faux

Une card = **une exploration**. Ses entrées sont des **amorces** : elles servent à comprendre ce
qu'on cherche (thème, auteurs, méthodes, équipements), pas à être traitées. La matière vient des
**sources externes connectées**. Une publication fournie en amorce peut figurer dans la
constellation, marquée comme amorce.

Un premier brouillon de consigne, rédigé par le concile de WAMA, s'écartait de la route sur cinq
points — gardés ici pour qu'ils ne reviennent pas :

| ce qu'il disait | ce que dit le code |
|---|---|
| le corpus déposé est l'entrée de TRAVAIL | les amorces sont des ports `reference` et `prompt` ; aucune entrée n'est transformée |
| app du monde Data, dans `wama_data/bibliographer/` | le monde Data porte les données expérimentales et le `.wdat` (vision §2.1) ; le Writer, app de documents née de zéro, déclare `world: media` (`manifests/app_drafts/writer.json:320`) ; une app née d'un manifeste est créée sous `wama/<clé>_NN` (`app_sandbox.py:988-990`) |
| constellation par `AppPipeline.graph()` ou `wama-axis.js` | la brique est `wama/common/scenes.py` + `common/js/wama-constellation.js` (mécanisme `proximity_scenes`) |
| fiche par `_about_models.html` et `identity.publications` | ce sont les publications rattachées à un MODÈLE du catalogue (`common/services/model_publications.py`) |
| livrable `bibliographer.manifest.json` | la route lit `manifests/app_drafts/<clé>.json`, ou la sortie du rôle `app` (`ROUTE §10.5`) |

### 33.2 Les entrées acceptables (amorces)

| amorce | ce qu'on en tire | par quoi | fiabilité |
|---|---|---|---|
| consigne libre | thème, mots-clés et synonymes FR ↔ EN, bornes (années, langue, type), auteurs, méthodes et équipements nommés | un LLM vers un schéma fixe ; la cible de prompt commune (`PROMPT_TARGETS`) pour traduire et enrichir | bonne pour amorcer ; une équation booléenne écrite par un LLM a un rappel plus faible qu'une équation d'expert [V] → toujours combinée à la recherche par le sens et à la remontée des citations |
| DOI, adresse arXiv / HAL / PubMed | la notice complète | négociation de contenu `doi.org`, API de la source | très bonne ; fusionner prépublication et version publiée |
| page d'éditeur | balises `citation_*`, Dublin Core, JSON-LD, sinon le DOI trouvé dans la page | **à écrire** : `web_search.read_web_page` ne rend que le texte LISIBLE de la page (`web_search.py:122`), les balises d'en-tête y sont perdues, et il refuse ce qui n'est ni HTML ni texte (`:97`) — donc aussi le JSON d'une API. La lecture des balises part de la page gardée telle quelle (`url_ingest.fetch_html_page`), sous `url_guard` | moyenne (blocage des robots) |
| PDF d'un article | titre, auteurs, résumé, DOI, références | lecture commune des documents (`reference_comprehension`), puis résolution du DOI — la notice de l'API prime sur ce qui est lu dans le PDF | bonne dès que le DOI est trouvé |
| fichier de références (BibTeX, RIS, CSL-JSON, export Zotero ou EndNote) | toutes les notices, les étiquettes et collections de l'utilisateur | `bibtexparser` 2.1 et `rispy` (MIT) [V] — par la route `library` | très bonne ; une entrée sans DOI reste VISIBLE (un outil existant les perd en silence) |
| bibliothèque Zotero | une collection | API Zotero, clé de l'utilisateur au profil | très bonne |
| nom d'auteur, ORCID | ses travaux | OpenAlex, ORCID ; les homonymes sont PROPOSÉS, l'utilisateur choisit | moyenne sans ORCID |
| laboratoire, établissement | ses travaux, ses unités | ROR, structures HAL | lacunes d'affiliation |
| dépôt GitHub | `CITATION.cff`, DOI Zenodo, articles cités | API GitHub (source `github_api` déjà déclarée) | variable |
| jeu de données | les articles qui le citent | DataCite, OpenAIRE | liens rares |
| card d'une autre app (transcription d'un exposé, description d'un document, texte en cours d'écriture au Writer) | son texte sert de consigne | « Envoyer vers » (`send_to`) | à éprouver |
| texte d'un appel à projets | thèmes, méthodes attendues, financeur | comme une consigne | à éprouver |
| profil Google Scholar | rien : ni API, ni droit de collecte | demander l'ORCID à la place | — |

### 33.3 Les sources à connecter

**Ce que WAMA a déjà pour cela** — rien à inventer côté clés :
- le registre `wama/common/external_sources.py` : adresse, proxy selon la portée, sonde, page
  d'obtention de la clé (`api_key_help_url`), plafonds déclarés (`Quota`, lus par
  `common/services/source_quota.py`) ;
- la clé de CHACUN : une source déclarée `user_key=True` reçoit son champ au profil sans liste à
  tenir (`accounts/api_keys.py:35-54`), chiffrée ; règle du 2026-09-15 : un utilisateur n'emploie
  que sa clé ;
- deux familles de connecteurs « un adaptateur par source derrière un contrat » :
  `common/search_engines/base.py` et `media_library/providers/base.py`.

**Ce qui manque** : une famille de sources (clé proposée : `publications`, dans `KINDS`) et un
contrat de connecteur — recherche, lecture d'une notice, références, citations. C'est la troisième
famille de même forme : extraire le socle commun d'abord, ou écrire une troisième base (décision
D5).
✅ *2026-12-01 (marche M1, 33.7)* : la famille `publications` existe au registre, avec les sept
sources de D4 ; le contrat est `common/publications/base.py`. Pour D5, le plus petit geste que la
doctrine impose (« zéro duplication ») : la lecture HTTP d'une source déclarée est sortie de la base
des moteurs de recherche vers `common/utils/source_client.py`, que les deux familles empruntent ; les
connecteurs de la médiathèque n'y sont pas portés — sauf leur transport depuis le 2026-12-25 : `requests`
par `guarded_request`, `urllib` faisait couper les réponses par le proxy (« IncompleteRead »).

**Ce que LitUbik interroge** (son dépôt public lu le 2026-12-01, `backend/app/services/connectors/`,
`snowballing/`, `dedup/` — pour les idées, aucun code repris, licence AGPL) :
- recherche automatique dans **16 bases** : PubMed, OpenAlex, Semantic Scholar, Crossref, Europe
  PMC, arXiv, HAL, **DOAJ**, OpenCitations (boule de neige), `doi.org` (pages d'éditeur, sur
  demande), et, avec une clé, Scopus, IEEE Xplore, CORE, **Lens**, Springer Nature, Web of Science
  Starter ; **recherche manuelle assistée** seulement (aucune API) : EBSCO, ACM DL, **TRID** (la base
  internationale de la recherche en transport — à retenir pour le laboratoire), Compendex, Google
  Scholar ;
- une équation de recherche traduite dans la syntaxe de chaque base ; Crossref n'ayant pas de
  booléen, la logique y est rejouée localement sur titre et résumé ;
- des pauses codées par base (arXiv 3 s, Semantic Scholar sans clé 1 s, CORE 1,5 s, les autres
  0,2 à 0,5 s) — chez nous, le ralentisseur commun lit les plafonds déclarés ;
- une adresse de contact d'INSTANCE pour Crossref, OpenAlex et PubMed, et des clés globales ou par
  projet avec repli — là où WAMA tient la clé de chacun (règle du 2026-09-15, D11) ;
- dédoublonnage (utile à M2) : DOI exact, puis PMID, puis titre normalisé (au moins 15 caractères),
  puis titre approché (`rapidfuzz` ; fusion automatique à 92 et même premier auteur, arbitrage
  manuel de 85 à 92, années à ±1) ; une paire jugée distincte n'est jamais reproposée.

**Mesuré derrière le proxy de l'université le 2026-12-01** : la PREMIÈRE requête à arXiv a reçu
« Rate exceeded » (l'adresse IP est partagée avec tout le campus) ; OpenAlex sans clé annonce un
budget de 0,10 $ par jour (`X-RateLimit-Limit-USD`) pour cette même adresse, soit une centaine de
recherches — la clé de chacun y est nécessaire, pas une option.

**Trois règles tirées de la recherche** :
1. une clé personnelle ne sert que si le quota est attaché à la CLÉ. Pour arXiv, HAL, Europe PMC,
   OpenCitations, DataCite, INSPIRE, Zenodo, ROR, DOAJ, Wikidata et PubMed sans clé, la limite est
   par adresse IP : il faut un ralentisseur côté serveur, par source, quel que soit l'utilisateur ;
2. l'épine dorsale des identifiants : le **DOI normalisé** d'abord, l'identifiant OpenAlex ensuite ;
   Crossref pour retrouver un DOI depuis un titre ; l'API de HAL pour les dépôts sans DOI — le cas
   qui compte le plus pour un laboratoire français ;
3. ce qu'on garde d'une notice suit les conditions de la source : les résumés peuvent être sous
   droit d'auteur (Crossref), HAL interdit l'usage commercial des données extraites [V], Semantic
   Scholar interdit de redistribuer son API [V], arXiv de stocker et resservir un article sans que
   sa licence le permette [V]. Une constellation privée ne pose pas de question ; la publier en
   pose une (D10).

**Palier 1 — ouvertes, sans clé : le premier jet**

| source | ce qu'elle apporte | limite | particularité |
|---|---|---|---|
| Crossref | autorité des DOI, titre → DOI, références déposées, financeurs | 1 requête/s en liste ; 3/s avec une adresse de contact [V] | depuis juillet 2026 la limite « polie » est comptée PAR adresse de contact [V] : une adresse par utilisateur répartit le quota — mais c'est une donnée personnelle envoyée à un tiers, donc un champ que l'utilisateur remplit lui-même (D11) |
| HAL | recherche française, sciences humaines, littérature grise, thèses ; mots-clés FR et EN ; aucune donnée de citation | aucun quota publié [V] | pas d'usage commercial des données [V] |
| arXiv | physique, mathématiques, informatique ; résumé et PDF ; aucune citation | 1 requête toutes les 3 s, pour toutes nos machines [V] | métadonnées CC0 |
| Europe PMC, PubMed | biomédical ; résumés, MeSH, références et citations (Europe PMC) | ~10/s (Europe PMC, [3P]) ; 3/s sans clé, 10/s avec (PubMed) | clé NCBI gratuite au profil |
| OpenCitations | arêtes de citation en CC0 | 180/min par IP [V] | — |
| DataCite, Zenodo | jeux de données et logiciels, liens vers les articles | 500 à 1 000 par 5 min ; 30/min [V] | — |
| ROR, ORCID | organisations ; personnes et leurs travaux | 2 000 par 5 min ; 25 000 lectures/jour par IP | ORCID : usage non commercial |
| theses.fr | thèses françaises : résumé, jury, établissement | plafond de 100 000 résultats [V] | Licence Ouverte 2.0 |
| DBLP, INSPIRE-HEP, DOAJ | informatique ; physique des hautes énergies ; revues en accès ouvert | 15 par 5 s (INSPIRE), 2/s (DOAJ) [V] | selon la discipline du laboratoire |
| `doi.org` | toute notice, et la citation mise en forme dans un style donné | 1 000 par 5 min (DataCite) [V] | — |

**Palier 2 — clé gratuite, posée par chacun au profil**

| source | ce qu'elle apporte | quota avec clé | à savoir |
|---|---|---|---|
| **OpenAlex** | l'index ouvert le plus large : identifiants croisés, ORCID, ROR, thèmes, accès ouvert et lien PDF, références, travaux proches | 1 $ d'usage par jour : lecture d'UNE notice gratuite, liste 0,10 $ les 1 000, recherche 1 $ les 1 000 [V] | clés annoncées en février 2026 ; la doc du 23/11 dit qu'on peut s'en passer pour un dixième du budget [V] — c'est LA source qui justifie la clé de chacun. Résumé absent pour 40 à 55 % des travaux selon l'année [V] |
| Semantic Scholar | citations avec contexte et intention (contexte, méthode, résultat), recommandations, vecteurs SPECTER2 | 1 requête/s par clé [V] | clé sur formulaire, délai d'obtention [NV] ; redistribution interdite |
| CORE | texte intégral en accès ouvert des archives | 1 000 à 5 000 jetons/jour [3P] | — |
| NASA ADS | astrophysique : références, citations, « similaires » | ~5 000/jour [V] | jeton obligatoire |
| OpenAIRE | projets européens, liens article ↔ données ↔ logiciel | 7 200/h [V] | jeton d'une heure |
| Zotero | la bibliothèque de l'utilisateur, en entrée | — | la voie d'import naturelle |
| GitHub, Hugging Face | code, modèles et jeux de données liés à un article | 5 000/h ; 1 000 par 5 min [V] | `github_api` existe déjà au registre |
| Unpaywall | statut d'accès ouvert et lien PDF | — | intégré à OpenAlex en 2026 [V] |

**Palier 3 — clé d'établissement ou payante, fournie par l'utilisateur** : Scopus et ScienceDirect
(clé + réseau de l'établissement abonné), Web of Science Starter, IEEE Xplore, Springer Nature,
Dimensions (son programme gratuit exclut les tableaux de bord et produits dérivés [V] — à demander
avant), Lens (articles et brevets), ISTEX en texte intégral (réseau de l'établissement ; ses
métadonnées sont libres), brevets de l'OEB. Littérature grise : les moteurs de recherche à clé
déjà déclarés (Exa, Staan, SearXNG).

**Palier 4 — pas de connecteur** : Google Scholar (aucune API, conditions qui interdisent la
collecte, procès en cours contre un collecteur [3P]), ResearchGate et Academia (aucune API
trouvée), SSRN (passer par Crossref et OpenAlex), Papers with Code (fermé en juillet 2025 [3P]),
Mendeley (statut ambigu). La demande citait ResearchGate : la réponse est OpenAlex et HAL, qui
couvrent les mêmes travaux par une voie permise.

**À ajouter selon les disciplines** [NV] : ISIDORE (sciences humaines), IdRef (autorités d'auteurs),
Persée, OpenEdition et Cairn (moisson OAI-PMH, métadonnées seules), scanR.

### 33.4 Les facteurs de proximité

Constat de la recherche : dans les comparaisons publiées, le **mélange texte + citations** classe
mieux que l'un ou l'autre seul [V], et aucun outil grand public n'offre un mélange pondéré par
l'utilisateur — ils font choisir UN algorithme (Litmaps : citations, auteurs ou texte) ou n'en
exposent aucun (Connected Papers). Les curseurs « Ce qui rapproche » de la brique de WAMA sont donc
ce qui distinguerait l'app.

Familles de facteurs que la brique sait calculer (`wama-constellation.js:373-396`) : `relation`
(liens comptés entre deux nœuds), `groups`, `hierarchy`, `jaccard` (ensembles portés par chaque
nœud), `same` (même valeur), `closeness` (écart de deux nombres).

| # | facteur | données | famille de la brique |
|---|---|---|---|
| 1 | **similarité du titre + résumé** (vecteurs) | le service de vecteurs de WAMA (espace `text`, qwen3-embedding, multilingue) — pas la recherche par le sens d'OpenAlex, anglophone et facturée | **aucune : à ajouter** (une valeur de similarité par paire, servie pour les k plus proches voisins) |
| 2 | **références communes** | listes de références (OpenAlex, Crossref, OpenCitations) | `jaccard` ; la pondération des références rares demanderait la famille du n°1 |
| 3 | **citation directe** dans le corpus | idem | `relation` — et un lien orienté dessiné |
| 4 | **co-citation** (cités ensemble) | listes des citants, plafonnées par article | `jaccard` ; faible pour un article récent, à dire |
| 5 | **auteurs communs** | identifiants d'auteur OpenAlex, ORCID | `jaccard` |
| 6 | **thèmes** | hiérarchie OpenAlex (domaine > champ > sous-champ > thème), mots-clés, MeSH, catégories arXiv | `hierarchy` |
| 7 | **organisation et financement** | ROR, financeur, contrat (le plus fort) | `groups` — des sphères |
| 8 | revue, langue, type · année | — | `same` · `closeness` — en couleur, en filtre ou en axe plutôt qu'en force |

**Second étage — demande le texte intégral ou une extraction par LLM** : méthodes, **équipements
et dispositifs** (simulateur de conduite, oculomètre, capteur), jeux de données, logiciels,
population et tâche étudiées ; intention de citation (Semantic Scholar) ; similarité de la seule
section « méthodes ». ⚠ Aucun banc d'évaluation général n'existe pour les instruments, et
l'extraction d'entités scientifiques plafonne vers 60 à 80 % [V] : ce sont des étiquettes
**proposées et corrigeables**, jamais des faits, mesurées sur un petit jeu de référence du
laboratoire (50 à 100 articles) — par le système de mesure commun (`WAMA_QUALITE §10`).

**Troisième étage** : proximité par chemins (PageRank personnalisé, pour « à découvrir » plutôt que
pour la distance), jugement d'un LLM sur les seuls voisins, citations « qui appuient / qui
contredisent », brevets et normes. Les signaux d'usage (co-lecture, altmétriques) ne sont plus
accessibles en ouvert en 2026 [V].

**Réglage de départ proposé** (ordre de grandeur donné par la recherche, à éprouver) : texte 40 %,
références communes 30 %, citation directe 15 %, co-citation 10 %, auteurs 5 % ; un facteur absent
pour une paire (pas de résumé, pas de références) sort du calcul de cette paire, et la fiche le
DIT. Trois préréglages lisibles — Contenu, Citations, Personnes — au-dessus des curseurs.

### 33.5 Ce qu'on reprend des outils existants

**LitUbik** (cité par Fabien) n'est pas un outil de carte : c'est un atelier de **revue
systématique** auto-hébergé, du protocole enregistré au diagramme PRISMA, publié en v1.0.0 fin
octobre 2026 sous copyright de notre université, licence **AGPL-3.0** [V]. Il est complémentaire :
le Bibliographer explore, LitUbik cadre la revue. La passerelle juste est un export (RIS, BibTeX)
d'une sélection ; aucun code repris sans décision (D6).

| idée | d'où | pour le Bibliographer |
|---|---|---|
| couleur par statut : amorce, retenu, écarté, suggéré | LitUbik | une coloration de la scène |
| rien n'est appliqué d'office : chaque proposition de l'IA porte sa raison et un seuil réglable ; journal de l'usage de l'IA | LitUbik | règle de l'extraction du second étage |
| bascule constellation ⇄ frise (année × citations) | ResearchRabbit, Litmaps, PUREsuggest | le remède à la pelote : ResearchRabbit a RETIRÉ son graphe libre en 2025 |
| taille = citations, couleur = année ou groupe | Connected Papers | conventions de départ |
| groupes NOMMÉS automatiquement (mots les plus distinctifs, puis une étiquette courte par LLM) | Open Knowledge Maps, Scholar Inbox | nom des sphères |
| « travaux fondateurs » et « travaux dérivés », repères « très cité » et « revue de littérature » | Connected Papers, PUREsuggest | listes du volet |
| **« ce qui manque »** : ce que la sélection cite le plus sans le contenir | Local Citation Network | geste d'élargissement |
| dire **pourquoi** une publication est là (quelle amorce, quel facteur, quelle source) | PUREsuggest | le volet « les plus proches, et pourquoi » de la brique le fait déjà |
| préciser la question d'abord, puis dire **combien du sujet est couvert** | Undermind | étape de compréhension ; arrêt quand un tour n'apporte presque plus rien |
| chemin entre deux publications ou deux groupes | Inciteful | plus tard |
| veille : rejouer une exploration, signaler les nouveautés | Litmaps, Elicit | `scheduled_actions` existe |
| lien d'accès résolu au clic (accès ouvert, résolveur de l'établissement) | PaperQA2, ResearchRabbit | la fiche |
| état partageable, exports BibTeX / RIS | PUREsuggest | sorties |

**Pièges relevés** : la pelote ; la similarité opaque et changeante ; les 100 premiers résultats
présentés comme tout le champ ; les trous de couverture (livres, sciences humaines, hors anglais) ;
les doublons prépublication / version publiée ; la dépendance à UNE source amont (Microsoft
Academic fermé en 2021, OpenAlex devenu payant à l'usage en 2026) ; les revues générées qui
manquent la moitié des références d'experts [3P].

**2D ou 3D** : l'étude de référence (816 nuages de points) trouve que la 3D interactive aide
rarement à séparer des groupes, et que la 2D suffit le plus souvent [V]. La brique de WAMA est 3D.
À trancher (D3).

### 33.6 Ce que WAMA a déjà, et ce qui manque

| besoin | ce qui existe | ce qui manque |
|---|---|---|
| sources, clés au profil, quotas | `external_sources`, `api_keys`, `source_quota`, `network_retry`, `url_guard` | la famille `publications` et ses connecteurs (33.3) |
| comprendre une consigne | pipeline de prompts, `llm_utils.chat_with_catalog_model`, `auto_model.resolve_model_choice` | le schéma des facettes de recherche |
| lire un PDF, une page | `reference_comprehension`, `web_search.read_web_page`, `source_ingest` | la résolution vers un identifiant, le dédoublonnage |
| lien d'une publication depuis son identifiant | `model_publications.publication_links` : arXiv et DOI → adresse, pour les publications des MODÈLES du catalogue ; ses trois adresses sont écrites dans le module (`model_publications.py:22-26`) | UNE lecture « identifiant → notice et lien » pour les deux usages, adresses au registre des sources — pas une seconde à côté |
| vecteurs | service de vecteurs commun : `vectors/service_client.embed(space_key, items)` (`:34`), espace `text` en qwen3-embedding, 1024 dimensions (`vectors/spaces.py:46-50`) | le calcul des voisins entre les textes d'UNE exploration (cosinus sur les vecteurs rendus) ; aucune réduction de dimension dans le dépôt (aucun `umap`, `sklearn` ni `TSNE` hors code vendorisé, relevé du 29/11) |
| constellation | `scenes.py`, `wama-constellation.js` : curseurs, sphères, liens, volet, filtres par la légende, mains | ① une scène liée à UN élément — aujourd'hui `data(user)`, une scène par page (`scenes.py:52-54`, `scene_views.py:42-45`) ; ② la famille de facteur « similarité » ; ③ la **sélection** de plusieurs nœuds (clic, zone, groupe entier) — la brique ne tient qu'UN nœud choisi (`wama-constellation.js:208`, `:543-547`) ; ④ la bascule frise |
| brique de page | registre des briques UI `common/surfaces.py` (`register_brick`) | une brique « constellation » qu'une surface d'app déclare |
| envoyer plus loin | `send_to`, `source_ingest.download_to_user` (une adresse → un fichier du compte), `rag_gesture`, lots | l'envoi d'une SÉLECTION de publications |
| étapes d'une card | `process_pipeline` (`register_app_pipeline`), `task_skeleton` | la déclaration des étapes de l'app |
| assistant, API, MCP | `tool_api` | les outils de l'app et un outil « chercher des publications » (règle du 2026-11-02) |
| naissance de l'app | rôle `app`, `app_sandbox create --from-manifest`, rôle `codegen`, `app_sandbox glue` | — |

### 33.7 Plan d'attaque — deux étages, pour éprouver la route sans tout faire reposer sur elle

Le substrat s'écrit en briques communes, par petites marches vérifiables seules ; l'app naît
ensuite par la route. Chaque marche a sa preuve.

- **M0 — décisions de cadrage** (33.8), puis le manifeste de départ.
- **M1 — la famille de sources** : `publications` au registre ; le contrat d'un connecteur (une
  notice normalisée : identifiants, titre, auteurs, année, résumé, références, accès) ; premiers
  connecteurs Crossref, HAL, arXiv (sans clé) et OpenAlex (clé de chacun) ; ralentisseur par source ;
  sonde ; l'outil de l'assistant, marqué LECTURE (`@tool_effect(READ)`, comme `search_web`,
  `tool_api.py:831`) pour que le bibliographe du concile le reçoive ; sa consigne
  (`prompt_skills/assistant-bibliography.md`) nomme alors l'outil. *Preuve* : l'assistant trouve
  des publications et cite leur source ; un `/concile` réel emploie l'outil ; la garde générique
  des sources tient les nouvelles.
  🔄 *2026-12-01* — ✅ les sept sources de D4 déclarées (famille `publications`, limites lues sur
  les pages officielles) ; ✅ l'adresse de contact de Crossref posée au profil comme une clé de la
  source (D11) ; ✅ le contrat (`common/publications/base.py`, notice `Publication`) et les
  connecteurs OpenAlex, Crossref, HAL, arXiv ; ✅ la recherche dans toutes les bases à la fois,
  fusionnée par DOI, chaque base en défaut DITE (`publications/registry.py`) ; ✅ le ralentisseur
  (`source_quota.wait_for_room`, créneaux réservés dans le cache partagé) ; ✅ la sonde : celle du
  registre couvre d'office toute source déclarée ; ✅ l'outil `search_publications`, lecture, que
  le bibliographe reçoit, et sa consigne qui le nomme. Essai réel : quatre bases en 1,3 s, deux
  notices fusionnées par DOI. Gardes : `tests_publication_sources` (contrat sur une réponse réelle
  de chaque base, clés, fusion, outil), `tests_source_quota.PaceTest`. ⏳ les connecteurs Semantic
  Scholar, Europe PMC, OpenCitations (déclarés, listés comme écarts dans la garde) ; ⏳ un
  `/concile` réel ; ⏳ relancer gunicorn et les workers pour que le profil montre le groupe
  « Publications scientifiques ».
- **M2 — résoudre et dédoublonner** : amorce → identifiant (négociation `doi.org`, titre → DOI,
  BibTeX et RIS par la route `library`), fusion des versions, élargissement par les références et
  les citations (un tour, annulable en bloc). *Preuve* : un fichier `.bib` réel du laboratoire,
  compté — résolus, non résolus, doublons.
- **M3 — la brique constellation étendue**, pour toutes les scènes : scène liée à un élément,
  facteur de similarité, sélection, frise. *Preuve* : aucune régression des scènes existantes
  (utilisateurs, licences, modèles) — leurs scénarios nocturnes (`common.scene.<clé>.ui`,
  `accounts.constellation.ui`) restent verts, et la parité visuelle se remesure comme le 2026-10-21
  (`WAMA_SCENES_3D §4`).
- **M4 — l'app par la route** : manifeste proposé par le rôle `app`, jugé ; naissance de
  `bibliographer_01` au bac à sable ; glu par `codegen` sur les modèles de WAMA ; juges du bac à
  sable et gestes nocturnes. Étapes à DÉCLARER — leçon du Writer : aucun modèle ne devine une
  intention absente de sa matière (`ROUTE §10.5`) : ① comprendre les amorces → ② interroger les
  sources → ③ résoudre et dédoublonner → ④ relier (références, citations, vecteurs) → ⑤ placer,
  grouper, nommer. Chaque étape garde sa sortie : changer un curseur ne réinterroge aucune source.
- **M5 — déléguer** : une publication ou une sélection → Describer (résumé d'un lot), Writer (revue
  de littérature : ses sources sont des cards, §21.5), RAG ; exports BibTeX et RIS.
- **M6 — second étage** : texte intégral en accès ouvert, extraction des méthodes et équipements,
  étiquettes corrigeables, jeu de référence du laboratoire.
- **M7 — veille et complétude** : exploration rejouée à date fixe, « ce qui manque », part du sujet
  couverte.

**Ce que M4 mesure de la route, que ni le Writer ni le Translator n'ont mesuré** : des ports de
RÉFÉRENCE multiples (le Writer n'a déjà aucun port de travail, mais ses deux références sont
simples ; le Translator a un port de travail multiple — `manifests/app_drafts/`) ; un résultat qui
est un GRAPHE (quelle nature de sortie le déclare : à mesurer au manifeste) ; une surface dont la brique
principale est une scène ; des étapes sans GPU dont la durée dépend de quotas externes (attendre un
quota n'est pas échouer) ; cinq étapes déclarées au lieu de deux. Chaque refus d'un générateur est
un manque de gabarit à combler DANS la route, jamais à côté.

### 33.8 Décisions à prendre (Fabien)

✅ **D2, D4, D9 et D11 validées par Fabien le 2026-12-01** (« OK pour D2, D4, D9 et D11, on attaque
M1 »). D5 n'est pas tranchée : M1 en a fait le plus petit geste que la doctrine impose (33.3).

| # | question | proposition |
|---|---|---|
| D1 | nom et clé | `bibliographer` |
| D2 | monde | `media`, comme le Writer et le Translator (les deux brouillons nés de zéro le déclarent) ; le monde ne change aucun mécanisme (vision §2.2) |
| D3 | 2D ou 3D | garder la constellation 3D, cohérente avec le reste de WAMA, et ajouter la frise à la brique ; mesurer à l'usage |
| D4 | sources du premier jet | Crossref, HAL, arXiv, OpenAlex ; puis Semantic Scholar, Europe PMC, OpenCitations |
| D5 | troisième famille de connecteurs | extraire d'abord le socle commun aux moteurs de recherche et aux banques de médias, si la mesure le confirme |
| D6 | LitUbik | passerelle par export ; prendre contact avec ses auteurs ; aucun code repris (AGPL) |
| D7 | lecture fine des PDF (GROBID : en-tête, références, financeurs ; service Java à héberger) | pas au premier jet : le DOI puis l'API suffisent ; à rouvrir avec M6 |
| D8 | Google Scholar, ResearchGate | pas de connecteur |
| D9 | qui écrit quoi | le substrat (M1 à M3) en session de développement ; l'app (M4) par les rôles de WAMA |
| D10 | durée de garde des notices, partage d'une constellation | notices gardées avec le résultat de la card, privé ; publication : à instruire avec les conditions des sources |
| D11 | adresse de contact envoyée à Crossref | un champ au profil, rempli par l'utilisateur, jamais son adresse de compte d'office |
| D12 | une publication est-elle un objet à part (table commune, réutilisable d'une exploration à l'autre) ou une ligne du résultat d'une card ? | ligne du résultat d'abord ; table commune si le RAG ou le Writer en ont besoin |

### 33.9 À recontrôler avant de coder (non vérifié le 26/11)

Délai et politique d'attribution des clés Semantic Scholar, licence de ses vecteurs ; page de
politique d'Elsevier et quotas exacts ; limites de CORE ; licence nommée des métadonnées de HAL ;
conditions d'Europe PMC ; jeton d'ISTEX ; API actuelle de scanR ; ~~budget d'OpenAlex sans clé~~
(mesuré le 2026-12-01 : 0,10 $ par jour) et tarifs (annoncés provisoires) ; points d'accès
« articles » de Hugging Face ; lequel des modèles de
vecteurs classe le mieux un corpus scientifique français + anglais (aucune comparaison publiée
trouvée : mesure locale).

---

## 34. App **Editor** (média : image, vidéo, son) — dossier de création (ouvert le 2026-12-04, demande de Fabien) 💡

> Fabien : « on a le projet d'ajouter des plugins et librairies d'effets qui combleront les manques via
> l'app Editor. Je veux bien que tu consignes tout ça pour ne rien oublier à la création de l'app Editor. »
>
> **Rien n'est construit.** Ce dossier RASSEMBLE : une décision vit là où elle a été prise, et ce dossier y
> renvoie. À lire en entier avant d'écrire le manifeste de l'app. ⚠ L'« Editor » d'octobre (documents) est
> devenu le **Writer** (§21) : ici, il ne s'agit que de médias.

### 34.1 Ce qui est décidé (domicile : `WAMA_APP_GENERATION_ROUTE.md` §10.7.6, 2026-12-01)

- Deux apps : l'Editor (calques, effets, coupe, montage rapide), puis le Monteur / Movie Maker, qui en hérite
  (`STUDIO_VISION`). Le document reste au Writer.
- Un **effet** est une FONCTION du catalogue, déclarée une fois. Une card d'effet, sans fichier, s'ajoute dans
  n'importe quelle app ; ses ports disent ce qu'elle traite (image, vidéo, son) ; elle agit sur une card, ou sur
  tout ce qui est sous elle dans un lot.
- Une **librairie** d'effets s'installe par la route (`library`) et offre des fonctions. Un **plugin** est un fichier
  ajouté par l'utilisateur (VST3, LV2, LUT…), chargé par une librairie hôte : kind `plugin`,
  `WAMA_MANIFEST_SPEC` §6bis. L'environnement qu'il lui faut (Linux, Windows) se déclare.
- Le résultat se voit EN DIRECT pendant le réglage, quitte à baisser la qualité le temps du traitement.
- Réglage automatique d'abord, à la main ensuite — la règle de tout WAMA.
- Ordre : désactiver une card (✅ cards dérivées), extraire une séquence en card, synchroniser, puis les effets.

### 34.2 Les manques à combler

| manque | piste | déjà noté |
|---|---|---|
| retoucher une ZONE d'une image (le masque vient de SAM3 ou d'un texte) | Diffusers, déjà installé | §17bis le met aussi au Detector |
| élargir le cadre | Diffusers ; LaMa pour un fond simple | §7b |
| guider une image par une pose, des contours, une profondeur | ControlNet par Diffusers ; la profondeur est déjà calculée par l'anonymizer | — |
| coloriser une photo en noir et blanc | modèle à chercher (rôle `scout`) | — |
| panoramas, motifs qui se répètent sans raccord | Diffusers | — |
| ralenti, accéléré | RIFE ; à défaut le filtre `minterpolate` de ffmpeg | §7 (phase 10) |
| étirer un son en durée ou en TEMPO (110 → 120 bpm), le caler mesure par mesure sur un autre | filtre `rubberband` de ffmpeg (présent dans WSL), hauteur gardée ; volontaire, jamais d'office | `ROUTE` §10.7 (consigne de tempo, 2026-12-05) |
| stabiliser une vidéo | filtres `vidstab` de ffmpeg | `ROUTE` §10.7.6 |
| couleurs : réglages, LUT | filtres `lut3d`, `colorbalance` de ffmpeg | `ROUTE` §10.7.6 |
| transitions, fond vert, incrustation | filtres `xfade`, `chromakey` de ffmpeg | `STUDIO_VISION` |
| sous-titres incrustés ou en piste | ffmpeg | §8 |
| retoucher une vidéo par une consigne | LiveEdit et ses concurrents, à comparer | « LiveEdit — retouche VIDÉO par instruction » |
| synchroniser deux sons | brique commune, par corrélation | `ROUTE` §10.7.6 |

Les cinq premières lignes viennent de ce qu'imaginairy annonçait ; elle est retirée (`REMOVAL_LEDGER R287`) et ce n'est
pas par elle qu'on les reprendra.

### 34.3 Ce que WAMA a déjà — à employer, pas à réécrire

- La coupe virtuelle d'une entrée et son graphe ffmpeg en un seul encodage (`common/utils/media_cut.py::cut_graph`),
  le process de sortie commun (`services/output_process.py`), la désactivation d'une card
  (`services/card_activity.py`), le mixage en direct (`wama-stem-mix.js`), l'axe comme seule horloge et les pages
  d'édition déclarées (`surfaces.py`), le registre des fonctions (`common/catalog/function_catalog.py`).
- **Mesuré le 2026-12-04 sur la machine** : le ffmpeg de WSL porte déjà les filtres du tableau, et trois
  HÔTES de plugins : `lv2` et `ladspa` (son), `frei0r` (image). Une première série d'effets ne demande donc
  aucune librairie nouvelle. Il n'a pas d'hôte VST : celui-là est à choisir.
- `kornia` (filtres d'image sur la carte graphique) est resté dans l'environnement après imaginairy, sans être au
  registre : si un effet s'en sert, l'y inscrire par la route, sinon elle partira au prochain ménage.

### 34.4 À décider ou à chercher avant de commencer (Fabien)

1. Retouche d'une zone : Editor, Imager ou Detector ? Le §17bis sépare ce qui FABRIQUE un support montré à des
   participants (modification tracée). Une même fonction peut servir les trois.
2. La card d'effet dans toutes les apps : la forme est proposée, pas tranchée (`ROUTE` §10.7.6). **Revue par Fabien le
   2026-12-05** : toute card doit pouvoir porter un effet comme SOUS-PROCESS, qui ne s'applique qu'à elle, glissé
   depuis un panneau des effets et des plugins sur la card, à la place voulue ; la card d'effet n'en est qu'un cas
   particulier (une card dont le pipeline n'est fait que d'effets). Et un réglage d'effet doit pouvoir varier dans le
   temps (images clés). Proposition : `ROUTE` §10.7.15. ✅ 2026-12-06 : la marche 1 des images clés — la donnée, la
   valeur à l'instant t (huit formes de passage, Python et navigateur), les deux déclarations, l'intensité du flou de
   l'Anonymizer pour premier lecteur, la route et les outils de l'assistant (`ROUTE` §10.7.15 ①) ; ⏳ l'écran.
3. Les librairies d'effets et l'hôte VST : aucun choix fait. Le rôle `scout` cherche, la route installe, licence
   vérifiée d'abord.
4. Qui peut ajouter un plugin : c'est du code étranger exécuté par le serveur (isolement, droit, taille).
5. Le relevé des traitements communs à inscrire au registre des fonctions, demandé le 2026-12-01.
6. L'app naîtra au bac à sable par la route d'une app de zéro (`ROUTE` §10.5) : sa mise en service demande la
   promotion d'une app, qui n'existe pas encore (§29, étape 5).
