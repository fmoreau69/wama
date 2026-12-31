# STUDIO_VISION.md — Le studio comme pipeline de production AV assisté par IA

> **Statut : VISION (vague, en cours de maturation).** Capture l'intention de Fabien (2026-06-25)
> pour faire du **studio** (éditeur de pipelines — ex-« méta-app », vocabulaire précisé le 2026-09-15 →
> `WAMA_APP_GENERATION_ROUTE.md §10.6`) un environnement de **production audiovisuelle assistée par IA** :
> constitution de rushs, **montage vidéo automatisé**, **mixage/mastering audio** assisté.
> Les **specs d'outils détaillées** (montage, mixage/mastering) seront fournies plus tard par Fabien.
> Le mixage/mastering est explicitement un **PoC** (aucun outil équivalent n'existe à ce jour).
> *(Constat complété le 2026-11-17 : une première brique de mixage EXISTE, hors du Studio — le
> mixage en temps réel des pistes séparées du Composer, brique commune `stem_mixer` et module
> `common/js/wama-stem-mix.js` (WebAudio, sources calées à l'échantillon, une version de plus suivie
> par l'axe), règle commune `common/utils/stem_mix.py` ; détail : `PROSPECTION_PIPELINE.md`
> « REFUSION des pistes ». Ni mastering ni outil du Studio : l'intention ci-dessus reste ⏳.)*
>
> S'appuie sur le squelette existant : voir `memory/project_meta_app_studio.md`, `MODES_QUEUE_UX.md`
> (§ méta-app), `CARD_DESIGN.md`. Route actuelle : `/studio/` (app Django dédiée `wama/studio`,
> migrée de `common` — corrigé 2026-07-09, l'app studio existe et est montée à la racine des URLs).

## Idée maîtresse
Le **studio** (canvas de nœuds — entrée, sortie, app, fonction, pipeline — + connecteurs typés ;
~~canvas méta-app : nœuds-app~~, vocabulaire précisé le 2026-09-15) n'est pas qu'un orchestrateur de
tâches : c'est l'endroit où l'on **assemble une production**. On y **constitue ses ressources**
(rushs vidéo, pistes audio) puis on les **monte / mixe / masterise** via des apps dédiées,
réutilisées comme nœuds. Le **typage par connexion** (sortie ∩ entrée) garde le tout cohérent.

> ⚠ **Précisé le 2026-09-15 → `WAMA_APP_GENERATION_ROUTE.md §10.6`** : le studio est l'**éditeur en
> graphe du MÊME objet que les cards** — une card porte une instance de pipeline (0..N process) dans
> TOUS les mondes ; le studio est donc leur point commun et en impose l'uniformité. Son catalogue de
> gauche est à renommer « Catalogue » (sections repliables, pipelines sauvegardés visibles,
> glisser-déposer au lieu du clic) — §10.6 point 5.4.

## Le studio est AUSSI une bibliothèque (acté 2026-08-12 — marche D de la route)
Deux extensions actées, **domicile de la doctrine = `WAMA_APP_GENERATION_ROUTE.md §10.4`**
(3 espèces de chaînage : agrément / métier / production — ne pas la redocumenter ici) :
- **Capacités héritées** : une app peut hériter une capacité d'une autre (ex. transcriber ←
  `denoise_audio` de l'enhancer) via l'arête `uses` du manifeste (SPEC §7.5) ; l'utilisateur
  voit une case à cocher, le runtime exécute un micro-pipeline par le MÊME pivot
  (`launch_graph`/`execute_tool`) — le studio comme bibliothèque, pas comme UI.
  *Précisé le 2026-09-15 → ROUTE §10.6 point 7* : l'option = un process `optional` inséré dans le
  pipeline de la card, exécuté par le moteur commun (plus « un micro-pipeline studio de 2 nœuds »).
- **Pipeline sauvegardé = capacité composite** : une `StudioPipeline` enregistrée peut être
  référencée par une app (interop wama-lab ↔ studio ; maillon = write-back du kind
  `pipeline`). ~~Le précédent avatarizer (mode TTS retiré, le studio chaîne TTS → avatar) reste
  la règle pour le chaînage de PRODUCTION.~~ **Corrigé le 2026-09-15** : ce précédent est périmé
  depuis le 2026-08-28 — TTS → avatar est redevenu un **workflow dérivé DANS l'avatarizer** (le texte
  déclenche le TTS, l'audio fourni prime, `MODES_QUEUE_UX.md §2bis`, lignes 93-100) ; la composition
  studio Synthesizer → Avatarizer reste possible mais facultative. Le chaînage de PRODUCTION reste
  l'assemblage entre apps (ROUTE §10.4), sans ce précédent pour exemple.

## Décision d'architecture (Fabien, 2026-06-25) — apps dédiées, pas sous-modules du studio
Le **montage automatisé** et le **mixage/mastering** sont des **apps WAMA dédiées**, **pas** des
sous-modules du studio. Raison : dans WAMA, **une app traite** (entrées → `process()` → sortie, avec
modes/capacités/**page d'édition dédiée**) ; **le studio orchestre** (canvas qui câble des apps). Le
montage prend N rushs + audio → produit un montage = travail d'app.
*Précisé le 2026-09-15 → ROUTE §10.6* : la décision « apps dédiées » tient ; le studio COMPOSE des
pipelines (apps, fonctions, sous-pipelines) et le **moteur commun** les exécute, depuis le studio
comme depuis n'importe quelle file.

Conséquences :
- L'app **« Monteur »** est **automatiquement un nœud du studio** (via `APP_CATALOG`/`studio-nodes`)
  **et** utilisable **standalone** (sa page). File/batch/inspecteur/card = offerts par la coque commune.
- 🔄 → **C'est l'app Editor elle-même** (Fabien, 2026-12-30 ; le 2026-12-01 il devait en hériter) : née au bac à sable avec son premier process,
  « Montage » (images et vidéos à la suite) ; dossier au `ROADMAP §34`.
- **Un seul Monteur, avec des MODES** (pas deux apps d'emblée) :
  - mode **clip musical** (piloté rythme : BPM + dynamique, moteur de `MusicVideoGenerator`) ;
  - mode **narratif** (court-métrage / documentaire scientifique : scénario, storyboard, voix off, B-roll).
  Le noyau est partagé (ingestion rushs, timeline/séquencement, transitions, rendu FFmpeg). La
  différence = la **logique de pilotage** = un **mode** (entrées/réglages déclarés via `app_modes`).
  - ⏳ mode **régie** (idée de Fabien du 2026-12-29, acceptée comme mode le 2026-12-30) : plusieurs caméras, un montage projeté
    pendant la prise ; étude au `ROADMAP §32.8`. C'est un mode de l'Editor (`ROADMAP §34`).
- L'« **environnement à part** » du documentaire = une **page d'édition dédiée par mode**
  (timeline beat-sync vs éditeur scénario/storyboard), déclarée via la capacité
  **`edit_page={route,label,icon}`** (par mode). **On ne scinde en deux apps que si/quand le noyau
  cesse d'être partagé** (anti-fragmentation prématurée).
- ~~**Mixage/Mastering** = **app dédiée** également (édition audio, page type station de mixage),
  **dans un second temps**. Même logique : nœud studio + standalone.~~ → le montage du son va au Composer (Fabien,
  2026-12-30, `ROADMAP §34`) ; ce qui se ferait dehors, dans une station audio : proposition au `ROADMAP §34.5`.

## Quatre chaînes (mêmes briques studio)

### 1. Chaîne VIDÉO — du rush au montage
- **Constituer la base de médias (rushs)** :
  - glisser des **médias vidéo existants** (les siens) ;
  - ajouter une **card batch de prompts** envoyée à l'**Imager vidéo** → **génère des vidéos** ;
  - mélanger généré + importé → ensemble des rushs.
- **Monter** : une **app de montage automatisé** (à concevoir), réutilisable comme **nœud studio**,
  qui prend N rushs (+ éventuellement audio) et produit un montage. Assistance IA (sélection,
  rythme, raccords…). → specs à venir.

- **Prior art (Fabien) : `MusicVideoGenerator`** (https://github.com/fmoreau69/MusicVideoGenerator,
  CLI, jamais terminé). Apporte le **cœur réutilisable = analyse audio pour montage en rythme** :
  synchronisation **BPM + dynamique** (passages forts → coupes plus rapides / visuels plus intenses ;
  mode tempo seul), overlays + chroma-shift entre clips. Le **sourcing média** y était **aléatoire
  depuis des dossiers locaux** (l'idée mots-clés/paroles → creative commons n'a jamais été implémentée).
  - **Le saut WAMA** (au-delà du repo) :
    - **générer** les médias (Imager vidéo) au lieu de seulement les sourcer ;
    - **Describer** pour extraire **mots-clés/thèmes des paroles** — directement depuis l'**audio**
      (transcription) **ou** un texte fourni ;
    - **LLM spécialisés cinéma** pour générer **scénario + storyboard** ;
    - **media_library / providers** (Wikimedia, Pixabay, Freesound…) pour le sourcing creative commons.
  - → Le **nœud « montage »** réutilise l'**analyse rythme/dynamique** de MusicVideoGenerator comme
    moteur de timing des coupes ; le reste de la chaîne (rushs générés/sourcés, keywords, storyboard)
    vient des apps WAMA branchées en amont dans le studio.

### 2. Chaîne AUDIO — de la ressource au master
- **Constituer les ressources audio** :
  - **générer musiques & ambiances sonores** (Composer) ;
  - ajouter ses **propres musiques** ;
  - **découper en stems** des morceaux complets si besoin (outil de séparation de sources) pour
    préparer toutes les ressources.
- **Mixer / masteriser** : une app de **mixage/mastering** assistée IA (workflow différent du
  montage). **PoC** — réflexion déjà entamée par Fabien, specs à venir. Outils envisagés : stems,
  préparation des ressources, traitement assisté.

### Composer — génération musicale personnalisable (style Suno)
Améliorer la **génération de musique dans le Composer** pour la **personnaliser** (dans l'esprit de
Suno ou équivalents), afin qu'elle alimente la chaîne audio avec des ressources de qualité et
contrôlables.

### 2bis. Chaîne FILM — le **Movie Director** (idée Fabien, 2026-09-04)

> Discussion consignée telle qu'exposée, **confrontée au pipeline réel**. Rien n'est décidé ici :
> ce qui suit dit ce que le fonctionnement actuel PERMET, ce qu'il REFUSE, et les manques nommés.

**Le générateur de films, en deux étapes.**

*Étape 1 — les documents.* Une app **Movie Director** tient synopsis → scénario → **découpage** →
**storyboard**, et séquence les plans (court-métrage). Pour chaque plan elle a besoin d'images
d'**entrée et de sortie de plan** : elle envoie donc un **batch de prompts** à l'**Imager**, dont la
sortie **revient** au Movie Director pour être insérée dans les documents. Une fois la boucle
terminée, le Movie Director livre **l'ensemble des documents**.

*Étape 2 — les plans.* Ces documents entrent dans un **second Movie Director**, sur une autre
modalité d'entrée. Celui-ci émet **prompts + fichiers de référence** vers un **Imager vidéo**, qui
produit les plans. Par-dessus, une **couche de contrôle** doit tenir la constance du **style, des
décors et des personnages** d'un plan à l'autre.

#### Ce que le pipeline actuel permet DÉJÀ (mesuré le 2026-09-04)

- **Les entrées multiples existent, et elles sont métadonnée-driven.** `studio_node_ports()` dérive
  trois familles de ports d'entrée : `work` (média, multi), `prompt`, et **`reference`**
  (`reference_image`, `reference_voice`, déclarés sur un mode ou sur le domaine). C'est exactement
  la forme « prompts + fichiers de référence » de l'étape 2 — **rien à inventer**.
- **La composition app↔app est le fonctionnement normal du studio** : un nœud = une app, les liens
  portent `to_port`. Le Movie Director n'est donc pas un cas spécial, c'est une app de plus.
  *(Corrigé le 2026-09-15 : « un nœud = une app » était vrai à la mesure du 09-04 ; depuis le 09-09
  un nœud peut aussi être une fonction ou la source `dataset_input`, et le type `pipeline` est prévu
  — ROUTE §10.6 point 3.1.)*

#### Ce que le pipeline REFUSE aujourd'hui — et pourquoi ce n'est pas bloquant

- **Le graphe est ACYCLIQUE, par construction** : `manifests/builtin/pipeline.topo_order`
  (`pipeline.py:253-283`, utilisé par `studio/tasks.py` ; renvoi mis à jour le 2026-10-31) calcule un
  ordre topologique et **lève** `ValueError('Le graphe contient un cycle — exécution impossible.')`. La « boucle de rétroaction » Imager →
  Movie Director ne peut donc pas être une arête de retour.
- **Mais ce n'en est pas une.** Fabien a lui-même **déroulé** la boucle pour l'étape 2 (« un
  SECOND Movie Director »). Le même geste vaut à l'intérieur de l'étape 1 : *Director-découpage →
  Imager → Director-assemblage*. Trois nœuds, aucun cycle, et chaque nœud garde une responsabilité
  lisible. **La rétroaction est un déroulement, pas une exception au moteur** — c'est d'ailleurs la
  seule forme qui reste ré-exécutable et traçable plan par plan.

#### Les manques RÉELS (nommés, non résolus)

1. **Une sortie unique par nœud.** `studio_node_ports()` rend `{'inputs': [...], 'output': {…}}` —
   **singulier**. Le Movie Director en veut deux (les documents enrichis d'images, puis le jeu
   complet). C'est le seul manque **structurel** de la chaîne, et il est générique : d'autres apps
   voudront séparer « produit intermédiaire » et « livrable ». À traiter comme les ports d'entrée
   l'ont été — **dérivés des métadonnées**, jamais déclarés à la main par app.
2. **La couche de constance (style / décors / personnages).** Ce n'est **pas** une fonction de
   l'Imager ni du pipeline : c'est un **artefact partagé** — une « bible » (chartes de style, fiches
   personnages, images de référence, seeds) que **chaque** nœud générateur consomme par son port
   `reference`. Le port existe ; ce qui manque est l'artefact et sa propagation. Piste naturelle :
   un manifeste (`project` ou `dataset`) plutôt qu'une table d'app — il doit survivre au film et
   se réutiliser. Les modèles récents à édition guidée (qwen-image-edit et sa famille) sont les
   consommateurs attendus de cette bible, pas son substitut.
3. **L'Avatarizer n'est pas au bon endroit dans la chaîne — et pas au bon niveau de maturité.**
   Il n'est ni une étape globale ni un concurrent de l'Imager vidéo : il opère **par plan**, en
   AVAL, sur les plans marqués « personnage parlant », en consommant (a) la fiche personnage de la
   bible et (b) l'audio du **Synthesizer**. Aujourd'hui il fait du **lipsync** (MuseTalk) sur une
   vidéo existante : c'est de la synchronisation labiale, pas de l'animation de personnage
   contrôlée. Le manque est donc **dans l'app**, pas dans le câblage — et il est le plus lourd des
   trois. ⚠ Voir aussi les **licences Hunyuan qui excluent l'UE** pour toute une famille de modèles
   d'avatars parlants.
4. **Les apps qui n'existent pas** : Movie Director (×1, instancié deux fois dans le graphe — pas
   deux apps), et le nœud de **montage** déjà tracé au §1 (chaîne vidéo) qui reste le débouché
   naturel des plans produits.

#### Ce que cette chaîne confirme du modèle WAMA

Le studio n'a besoin d'**aucune notion de « film »** : le Movie Director est une app comme les
autres, ses documents sont des médias, sa bible est un artefact déclaré, et le séquencement est un
graphe. **La seule évolution du moteur propre à cette chaîne est la sortie multiple** (précisé le
2026-09-15 : le chantier du moteur commun — ligne par process, états, `STALE`, nœud `pipeline` — est
distinct, ROUTE §10.6) — le reste est du
développement d'apps. C'est le meilleur signe que le découpage app/studio tient : une ambition
aussi grosse qu'un générateur de films n'ajoute qu'un port.

> **Complété le 2026-11-24 (réflexion demandée par Fabien, `ROUTE §10.7`) — la forme du film DANS LA
> FILE.** Ce qui précède parle du GRAPHE du Studio ; reste à dire ce que sont un film, une séquence
> et un plan une fois produits. Proposition : trois CARDS à trois profondeurs de la relation de
> composition déjà livrée pour les pistes d'un morceau (`MODES_QUEUE_UX §5quater`) — le film porte le
> lot de ses séquences, la séquence celui de ses plans ; l'ordre des cards est l'ordre du montage ;
> la « bible » et le format commun sont portés par la card du film, hérités par ses parties ; les
> prises d'un plan sont les résultats multiples de sa card. Principe validé par Fabien le jour même
> (D1) ; rien n'en est construit : ce que porte chaque étage,
> la page de montage simplifiée et les décisions sont en `ROUTE §10.7`.

### 3. Chaîne OBJETS 3D — de la photo au prop de simulation (idée Fabien 2026-08-18 ; l'ensemble de la 3D : `ROADMAP §17ter.1`)
**Cas d'usage** : image contenant un/des véhicules → **segmentation** (future app **detector**,
YOLO/SAM3 — périmètre = ROADMAP §17bis) → **reconstruction 2D→3D** (modèle mono-image → mesh
texturé) → objet 3D collecté dans la **médiathèque WAMA**, puis **passerelle vers virtualib**
(librairie d'objets 3D existante, hors WAMA, non connectée) → usage en **simulation Unreal Engine**.
- **Retour 3D→2D** : réutiliser l'objet 3D dans l'**Imager** — générer un décor en image, rendre
  l'objet sous un point de vue choisi (« l'aplatir »), l'**insérer correctement placé** dans le
  décor (harmonisation img2img/inpainting + profondeur). Recouvre le périmètre Detector §17bis
  (« remplacer/insérer, traçable comme synthétique »).
  ⚠ **Avec ou sans modèle IA dédié ? Arbitrage tranché en deux étapes** (question Fabien 19/08,
  détail = ROADMAP §17ter) : le **rendu** reste DÉTERMINISTE (Blender headless / three.js — un
  modèle IA y ferait perdre la maîtrise de pose/focale/échelle, justement ce qu'on veut contrôler
  pour une expérimentation) ; seule l'**harmonisation** (lumière, ombre, grain) justifie un
  modèle — et on ne l'ajoute qu'après avoir mesuré que le collage simple ne suffit pas.
- **Chantier technique consigné dans `ROADMAP.md §17ter`** (candidats modèles, licences, taxonomie
  `'3d'`, port `object_3d`, séquencement) — ne pas redocumenter ici.
- **PoC possible SANS l'app detector** : SAM3 (déjà pilotable par prompt dans l'anonymizer) →
  crop → modèle 2D→3D → GLB en médiathèque. GPU : avec Fabien.

### 4. Chaîne CONSIGNE ANIMÉE — avatar parlant dans un décor généré (idée Fabien 2026-08-18)
**Cas d'usage** : chaîner **Synthesizer (TTS) → Avatarizer → Imager (décor)** pour produire des
**consignes animées** présentées à des participants d'expérimentation (SHS) — un avatar parlant,
incrusté dans un décor généré.
- C'est le prolongement DIRECT du précédent de référence (~~mode TTS retiré de l'avatarizer, le
  studio chaîne TTS → avatar~~ — **corrigé le 2026-09-15** : depuis le 2026-08-28 le TTS est un
  workflow dérivé DANS l'avatarizer, `MODES_QUEUE_UX.md:93-100` ; la composition studio reste
  possible, ROUTE §10.4 espèce « production ») : **cas de validation de bout en
  bout** du studio, et candidat naturel au premier **`StudioPipeline` sauvegardé = capacité
  composite** (write-back du kind `pipeline`, maillon restant).
- Trou propre : **l'avatar dans le décor** — voie par défaut = compositing (matte du buste →
  incrustation sur fond Imager) plutôt qu'un modèle avatar à fond de référence, car mutualisable.
- **Modèles d'avatars : DÉJÀ PROSPECTÉS, ne pas re-prospecter** — `docs/construction/archive/PROSPECTION_AVATARS_2026-08-17.md`
  (12+ candidats, licences vérifiées AU FICHIER ; ⚠ Hunyuan EXCLUT l'UE). Deux usages distincts,
  tous deux actés (mémoire `project-avatar-talking`) : **(a) consignes offline** avec avatar
  « scientist » (EchoMimicV3-Flash / StableAvatar) = CETTE chaîne ; **(b) mode avatar parlant
  TEMPS RÉEL de l'AI-Assistant** (1ʳᵉ voie TalkingHead, MIT, rendu navigateur three.js, zéro VRAM
  serveur, visèmes FR) = un autre chantier, mais **le même moteur de rendu** que la preview 3D de
  la chaîne 3 et que le rendu 3D→2D : vendoriser three.js une fois sert les trois (cf. ROADMAP
  §17ter, « AVATARS »). « Avatar avancé intégré dans un décor » = (a) + la couture ci-dessous.

### ⚑ Convergence des chaînes 3 et 4 — couture identifiée, NE PAS construire par anticipation
Les deux chaînes butent sur la **même brique manquante : « insérer un élément dans une scène
générée »** (objet 3D rendu → décor ; avatar détouré → décor : détourage/matte, placement,
perspective, harmonisation lumière). Règle du **second consommateur** (cf. ROADMAP §17bis) : la
première chaîne qui l'implémente le fait dans son app ; la seconde déclenche l'extraction vers
`common/`. La couture est notée ici pour que ce jour-là ce soit une heure, pas une redécouverte.
✅ *2026-12-27* : le DÉTOURAGE est fait, une fois pour les deux chaînes — la fonction « Détourer un objet »
(`studio.cut_out`), écrite pour « photo → objet 3D ». ⏳ Restent placement, perspective et harmonisation lumière.

## Pourquoi ça colle au modèle studio
- Chaque étape = un **nœud** (app, fonction ou pipeline — précisé le 2026-09-15, ROUTE §10.6) à **ports typés** (vidéo in/out, audio in/out, **stems**, **prompt**,
  référence). Le montage = nœud à **entrées multiples** (N rushs + audio). Le mixage = nœud agrégeant
  **pistes/stems**. Le master = nœud final.
- Renforce le besoin déjà identifié de **ports plus riches** dans le studio : **multi-entrées**,
  distinction **travail / référence / prompt / url** (cf. `INPUT_TYPES` d'`app_modes`). À faire avant
  d'exécuter de vrais pipelines.
- Le **composant card** circule entre nœuds (un rush, une piste, un montage = une card).

## Ce qui reste à préciser (Fabien fournira)
- Specs des **outils de montage** (sélection/assemblage/raccords assistés IA).
- Specs **mixage/mastering** (PoC) : séparation en stems, préparation des ressources, chaîne de
  traitement, métriques de mastering.
- Modèles IA candidats (génération vidéo déjà en place côté Imager ; musique côté Composer ;
  séparation de sources, etc.).

## Prochaines marches techniques (côté studio, indépendantes des specs)
1. Ports **multi-entrées** + types **travail/référence/prompt/url** sur les nœuds.
   *(2026-10-20 : les ports typés existent — `studio_node_ports`, union des modèles, un port lu
   = un argument du même nom de l'outil ; l'URL est une MODALITÉ de chaque port, pas un type.
   Ce qui manque est la façon de les ALIMENTER : §Entrées du Studio ci-dessous.)*
2. ~~**Card batch de prompts** comme nœud-source branché sur l'Imager vidéo.~~ Retirée (le
   moteur ne savait pas faire circuler un lot) ; remplacée par la card « Fichier de lot » et le
   lot de la card d'entrée universelle (§Entrées du Studio, 2026-10-20).
3. Réutiliser le **composant card** pour les éléments qui circulent.
4. ~~**Persistance** du graphe puis **exécution** (la file = méta-app à 1 app).~~ ✅ livré le
   2026-07-11 (corrigé le 2026-09-15) ; la formule « file = méta-app à 1 app » est remplacée par
   **card = instance de pipeline** (`WAMA_APP_GENERATION_ROUTE.md §10.6`).
5. ✅ **Une exécution SUIVIE comme un élément** (2026-11-06, Fabien : « le studio est encore en
   construction. À voir si on peut faire quelque chose d'universel et pérenne ») — rien de propre à
   un nœud. Sa ligne (`wama/studio/services/run_progress.py`) se lit sur ce que l'exécuteur publie déjà :
   l'avancement de ses nœuds de traitement (`node_states`), le résumé d'un run de lot
   (`entries.lot_progress`, lu par la règle de la card mère : réussis / total ; chaque élément
   porte la tâche qui l'exécute, et un worker mort se solde comme une card — `work_models`), son début aux lignes d'exécution communes (`process_runs`). Sa fin
   passe par les points communs des traitements : `RunOutcome` (le calendrier la DATE — il dessinait
   chaque run à sa création, en bloc indicatif) et `notify_job_end` (le Studio n'envoyait que
   l'e-mail ; la notification dans WAMA désigne désormais le run). Inscrite comme famille suivie
   (`job_families`) : barre sous la réponse de l'assistant qui a lancé le pipeline, fin racontée
   dans son fil, fin prévue au calendrier. Un nœud ou un monde ajouté au Studio y entre sans
   retouche. ⏳ L'aperçu des sorties d'un run dans l'échange (le Studio n'a pas d'adapter
   d'aperçu) ; un run ne produit pas `STALE` (décision ouverte n°4 de la route).

## Entrées du Studio — la card d'entrée v4 rendue dans le Studio (décision de Fabien, 2026-10-20)

**Le constat.** Le Studio a quatre sources : « Texte », « Médias importés », « Jeu de données »
et « Base connectée » (`studio/services/builtin_nodes.py`, `wama_data/functions/io/nodes.py`).
Elles suffisent au monde Data. Elles ne suffisent pas au monde Médias : « Médias importés » ne
prend qu'UN fichier de la médiathèque et ne vérifie que son existence (`builtin_nodes.py:22-33`).
Il n'y a ni import depuis le poste, ni URL, ni plusieurs fichiers, ni fichier de lot, ni moyen
d'alimenter un port de référence par ses modalités.

La card d'entrée v4 des apps fait déjà tout cela (`CARD_DESIGN §11.10-11.11`) : un onglet par
port, chacun avec ses modalités (Importer · Médiathèque · URL), plusieurs fichiers ou un dossier
sur le port de travail, l'onglet du fichier de lot, et la forme d'entrée déduite des ports.
**On ne réinvente rien : on la rend dans le Studio.**

**Ce qui est décidé :**

1. **Médias et données ne se mélangent pas.** « Jeu de données » et « Base connectée » restent
   les entrées du monde Data.
2. **Une card d'entrée UNIVERSELLE (médias) qui s'adapte à ce qu'elle alimente.** Branchée sur un
   nœud d'app, elle prend les onglets de la card v4 de cette app : `input_slots(app, domaine)`,
   donc l'union des modèles, l'obligation (`required`, `one_of`), la forme d'entrée
   (`entry_form`) et les ports portés ailleurs. L'appariement entrée ↔ modèle (`WamaInputMatch`)
   suit le modèle réglé sur le nœud. Non branchée, elle accepte tout fichier, comme l'assistant.
3. **Ses ajouts vivent dans une MODALE qui reprend la card v4 de l'app, avec le volet droit à
   côté.** Le volet porte les réglages du nœud, déjà générés du schéma de l'app
   (`wama-studio.js`, `renderNodeSettings`). C'est le premier consommateur de la section Entrée
   que `CARD_DESIGN §11.10` point 4 (exigence 8) promettait à la modale ⚙ et à l'inspecteur. La
   même pièce servira ensuite la section Entrée des modales ⚙ des apps.
4. **Des cards SIMPLIFIÉES, déclinées de la même pièce, pour aller droit au but** quand on sait ce
   qu'on ajoute : « Texte », « Fichier(s) de travail », « Fichier(s) de référence » et « Fichier de
   lot ». **« Texte » reste tel quel** : prompts, textes libres, aperçus textuels qui ne sont pas
   des fichiers (décision maintenue — la question est revenue plusieurs fois).
5. **Composer ne met rien en file : les modalités DÉSIGNENT.**
   - Médiathèque : le fichier est pointé, jamais recopié.
   - Poste : le fichier est rangé dans l'espace du compte, puis désigné.
   - URL : téléchargée au lancement, comme au port de référence de la v4 (« un fichier joint
     prime »).

   Au lancement, chaque port arrive dans l'argument du même nom de l'outil
   (`generic_runner.port_arguments`), puis passe par la désignation commune et sa règle de
   lecture. Cela corrige au passage le contrôle de « Médias importés ».
6. **Le LOT dans le Studio, comme dans les apps.** Une card d'entrée peut porter plusieurs
   fichiers. Plusieurs fichiers de travail OU un fichier de lot donnent la même chose : un lot
   (`CARD_DESIGN §11.11 G`, précision du 2026-10-20). **Le pipeline tourne une fois par élément
   du lot** (une card = une instance de pipeline, `WAMA_APP_GENERATION_ROUTE §10.6`). Le moteur
   ne distingue pas les deux voies, pas plus que les apps.
7. **Le live : rien pour l'instant.** Il reste hors du Studio (`app_registry.app_has_live_input`,
   décision du 2026-09-28), mais ce n'est pas exclu : à revoir à l'usage.

**✅ Tranché le 2026-10-20 — comment la card se branche sur l'app : les deux formes, sans
recouvrement** (proposition acceptée par Fabien). Un nœud d'app reçoit ses entrées PAR PORT
(`studio/tasks.py`, une valeur par lien, indexée par `to_port`). Les cards simplifiées par port se
branchent sur les ports existants. La card universelle et le fichier de lot se branchent sur le
port « Entrée de card ». Ce port ne se déclare pas par app : il se DÉRIVE pour tout nœud qui crée
une card (`entries.card_port`, posé par la palette, jamais dans `studio_node_ports` — la card v4
et les manifestes n'en ont pas l'usage). Il porte exactement ce que porte une ligne de lot, une card
entière (`CARD_DESIGN §11.11`, onglet du fichier de lot, 2026-09-29). Côté moteur, sa valeur se
déplie en ports avant `create` (`entries.unfold`). Un port alimenté deux fois — par lui ET par un
lien direct, d'une autre valeur — se refuse au lancement du nœud, en le nommant (la seconde valeur
écrasait la première en silence).

### ✅ Livré le 2026-10-20 — ce qui est fait, et avec quoi

**Les cards** (registre commun des nœuds intégrés, `studio/services/builtin_nodes.py`) :

| card | clé (donnée des graphes) | se branche sur | multiplie |
|---|---|---|---|
| Texte | `text_input` | le port de consigne | — (inchangée) |
| Entrée (universelle) | `card_input` | « Entrée de card » | plusieurs fichiers de travail, ou son fichier de lot |
| Fichier(s) de travail | `media_import` (ex-« Médias importés ») | un port de travail | plusieurs fichiers |
| Fichier(s) de référence | `reference_input` | un port de référence | plusieurs fichiers |
| Fichier de lot | `batch_input` | « Entrée de card » | une card par ligne |

*Côté sorties (ajouté le 2026-12-01)* : le même registre porte « Sortie » (`studio_output`, la
médiathèque) et « Ajouter au RAG » (`rag_output`, texte seul : la sortie d'un élément entre comme
l'élément). Le domicile de ce second nœud est `WAMA_MEMORY §9quater`.

Ce qu'une card désigne vit dans son réglage caché `entry` ; `media_import` lit encore son ancien
`asset_path`, qui garde son sélecteur pour une fonction ou la Sortie (pas de card d'app à rendre).
La palette range les entrées PAR MONDE (`BuiltinNode.world`), dans l'ordre et sous le libellé que
les mondes déclarent (`WORLD_SECTIONS`) : « Entrées · Médias », « Entrées · Données ».

**La modale** (`studio/js/wama-studio-entry.js`, `WamaStudioEntry`) : la card v4 de l'app branchée,
rendue par le serveur (`/studio/api/entry-card/`, le gabarit des dix apps en `compose_only` : tout
se JOINT, la barre de lot — qui crée des cards — n'est pas rendue ; ses ids voyagent avec elle,
déclarés une fois côté serveur), restreinte à ce que la card du Studio DÉCLARE porter
(`BuiltinNode.compose` : `card` tous les onglets ; `files` l'onglet de son port ; `lot` celui du
fichier de lot — par `WamaInputSlots.restrict`, seule lectrice des onglets) ; à côté, le
volet : les réglages du nœud de l'app, par le rendu commun du Studio. Vérifiée dans un navigateur
sur la page servie (dépôt, retenue, onglet seul, fichier de lot compté) — sans erreur console.
Le port qui ACCUMULE les fichiers (un lot) est le port de travail principal que la card DÉSIGNE —
celui dont l'input porte `file_input_id` (`input_slots` : le premier port de travail, la règle
d'`entry_form` que suit le dépliage) ; la modale prenait « le premier onglet », une seconde règle
qu'un port de référence listé en tête aurait fait diverger (revérification du 2026-10-21, garde
`tests_entries.EntryCardViewTest`).

**Le lot** : déplié au lancement (`entries.lot_graphs`, appelé par `launch.launch_graph` avant le
dispatch) en un graphe par élément, joué chacun comme un run ENFANT du run lancé
(`StudioRun.parent`, migration `studio/0005`) ; un élément en échec n'arrête pas les autres ; à la
fin, les cards de chaque nœud d'app forment UN lot de sa file (`consolidate_arrival`). Le canvas
résume chaque nœud par la règle d'un lot d'app (`batch_views.lot_overview`, extraite de
`batch_status` pour n'en avoir qu'une) ; le ZIP du run prend les résultats de tous les éléments.

**Cartographie de l'existant réutilisé** (relevée le 2026-10-20 avant d'écrire — rien de réécrit) :

| besoin | la brique | ce qui a été ajouté |
|---|---|---|
| onglets, modalités, face fichiers | `_new_item_card_v4.html`, `WamaInputSlots` | `compose_only` ; `WamaInputSlots.wire` exposée (une card rendue après le chargement) |
| dépôt joint au port qui l'admet | `WamaImport({attach: 'card'})` | — |
| médiathèque (désignation) | `WamaApp.pickFromLibrary`, `MediaPicker` | — |
| dépôt du poste dans l'espace du compte | `WamaFM.upload` → `enregistrer_fichier_utilisateur` | — |
| garde de lecture d'une désignation | `media_paths.designate` | `check_designation` (les mêmes gardes, sans pointer ni copier) |
| URL téléchargée au lancement | `source_ingest._download` (primitives de l'ingest) | `download_to_user`, au mode que l'app DÉCLARE (`declared_mode`, son `WAMA_INGEST`) ; `is_remote`, LA règle « est-ce une URL » — `remote_mounts.is_remote_url`, même motif, lui délègue depuis le 2026-10-21 |
| lignes d'un fichier de lot | `batch_parsers` (balises, CSV à en-têtes, listes) | `parse_batch_lines` (toutes familles), `line_to_ports` |
| regroupement en lot | `queue_manipulation.consolidate_arrival` | — |
| état d'un lot | `batch_status` de `make_batch_views` | `lot_overview` (la règle, extraite) |
| port = argument de l'outil | `generic_runner.port_arguments` | — |
| ce qu'un nœud reçoit (inspecteur) | `graph_flow.node_context` | les ports d'une card entière |

### ✅ Livré le 2026-10-21 — l'appariement dans la modale, et le `-o` d'une ligne de lot

**L'appariement entrée ↔ modèle** relie la card de la modale au select de modèle de son volet,
par le geste des pages d'app (`WamaInputMatch.init`, slots = ports de la card lus par sa brique,
comme le composer). Le serveur dit quoi apparier (`input_match.card_match`, joint aux ids de la
card) : le select de modèle du schéma (`auto_model.catalog_field`, celui que le tirage lit), son
domaine (`select_match_meta`) et les seuls ports FICHIER qu'il JUGE — ceux qu'au moins un de ses
modèles nomme. Le premier select du schéma ne juge pas toujours la card : l'audio de l'enhancer
alimente son moteur audio, le fichier du describer sa cascade ; jugés par ce select, ils
grisaient TOUS ses modèles (mesuré). Fourni = joint, désigné, URL saisie, ou déjà retenu par la
card. Rebranché à chaque rendu du volet (`mountNodeSettings(…, {onRender})`). Deux propriétés
gagnées par la brique : la bascule qu'une entrée impose est un GESTE (`wamaGesture` — le Studio
n'enregistre que les gestes ; sans lui, le volet montrait le modèle basculé quand le nœud gardait
l'exclu), et une instance dont le select a quitté la page ne fait plus rien. Vérifié sur la page
servie : une image grise les 6 modèles texte → image de l'imager, avec la phrase qui dit
pourquoi ; un modèle choisi puis exclu bascule, et le nœud l'enregistre ; le describer ne grise
rien de plus (contre-épreuve).

**Le `-o` d'une ligne de lot** nomme le résultat de SON élément dans le ZIP du run — ce qu'il
nomme dans le ZIP d'un lot d'app (`output_filename` de la liaison au synthesizer et au composer).
Posé sur l'élément au dépliage (`entry['output']`, `entries.card_lot`), lu par `run_results`,
écrit par l'écrivain commun (`ResultArchive.add_elements(…, name=)` : la souche pour une app
late-binding, l'extension du fichier s'il n'en porte pas). Le NOM seul, comme chez les apps : la
destination reste à faire (`BATCH_FORMAT.md` § `-o`) ; un dossier dans la valeur est retiré — il
serait devenu un chemin dans le ZIP, `..` compris.

**Ce qui reste, nommé :**
- **Les slots de VALEUR dans la modale** (langue, voix clonée, capacité : `langSlot`, `voiceSlot`,
  `capabilitySlot`) et la **modalité** du describer (`modalitySlot`) : la modale n'apparie que les
  ports fichier de la card avec le premier select de modèle du schéma ; les règles propres d'une
  page (les trois selects du describer, le moteur audio de l'enhancer) n'y sont pas.
- **La card universelle NON branchée** n'accepte rien encore : elle prend la forme de la card de
  l'app qu'elle alimente (« Reliez la card à une app »). « Accepter tout fichier, comme
  l'assistant » avant le branchement reste à faire.
- **La destination d'un `-o`** (copie dans un dossier monté, décision du 2026-08-25) : ni les apps
  ni le Studio ne l'appliquent. Et le lot que forment les cards d'un run dans la FILE de l'app
  (`consolidate_arrival`) garde les noms de l'app : le `-o` ne nomme que le ZIP du run, pas encore
  la ligne de liaison du synthesizer et du composer (`output_filename`).
- **Une ligne de lot programmée** (`--when`/`--at`) : laissée de côté en le disant, comme un nom
  inconnu de l'app (2026-12-07, `BATCH_FORMAT` § réglages d'une ligne) — la programmation d'un run du
  Studio n'existe pas.
- **Les colonnes d'une ligne nommées par PORT** valent au Studio (`line_to_ports`) ; les vues de lot
  des apps gardent chacune leur correspondance (`CARD_DESIGN §11.11`, question ouverte des lots).

### ✅ Revérification du 2026-10-22 — « Jeu de données » confronté aux autres nœuds intégrés

Demande de Fabien : confronter le nœud `dataset_input` aux huit autres nœuds intégrés du registre
(`manifests/builtin/pipeline.py`). Ce qui est **aligné** : il est inscrit au registre commun comme
les autres (une déclaration, lue par la palette, l'inspecteur, le lancement et l'exécuteur) ; sa
couleur et son monde (`data`) sont ceux de « Base connectée » ; il déclare ce qu'il fournira
(`emits` : le type DIT) ; il ne se compose pas dans une modale ni ne multiplie (décision 1 :
médias et données ne se mélangent pas) ; son type passe par la porte commune des réglages.

**Corrigé** (mêmes défauts chez ses voisins, ramenés ensemble) :
- un fichier DÉSIGNÉ dans un dossier connecté (`mounts/<id>/…`) passait la garde puis se lisait à
  `MEDIA_ROOT/<chemin>`, une adresse qui n'existe pas pour un montage — dans « Jeu de données »,
  dans la Sortie et dans le fichier de lot d'une card d'entrée. Ils lisent le fichier DISQUE de la
  désignation (`media_paths.designated_file`, par `entries.checked_file`) ; garde
  `tests_function_nodes.ConnectedFolderFilesAreReadTest`, contre-épreuve rouge sur les trois ;
- l'exécuteur recopiait le libellé « Jeu de données » dans son refus d'un amont non typé : il le
  lit au registre — par une RÈGLE (les sources dont le port ne produit que des types de donnée),
  pas par la clé du nœud : le Studio la citait en dur alors que le monde Data l'inscrit
  (revérification, même jour ; contre-épreuve : sans types déclarés, le refus ne nomme plus la
  porte et `test_un_amont_non_type…` rougit).

**✅ Tranché et fait le 2026-10-22 (Fabien : « il faut aligner »).** « Jeu de données » est inscrit
par le monde Data (`wama_data/functions/io/nodes.py`, à côté de « Base connectée » ; même clé, même
libellé, mêmes réglages) et lit son fichier par le lecteur tabulaire, via le pont :
`frames.frame_from_table`, sur une capacité optionnelle du contrat des lecteurs
(`SourceReader.table`, implémentée par `TabularReader` : son décodage et son typage par colonne).
Il lit désormais un TSV, un TXT et un XLSX ; une cellule vide reste une valeur manquante. Gardes :
`wama_data/tests_frames.FrameFromTableTest` (4), le nœud sur un tableur
(`tests_function_nodes.ConnectedFolderFilesAreReadTest`), et la règle « un nœud est inscrit par le
monde qu'il déclare » lue au module qui l'inscrit (`tests_node_settings`) ; contre-épreuves rouges
(l'ancien décodeur remis, le nœud réinscrit par le Studio). Le constat qui l'a motivé :

**Le constat — son DOMICILE et sa LECTURE.** Le contrat du registre veut un nœud « déclaré
UNE fois par son monde » (`pipeline.py:52-64`) ; R2 a déplacé « Base connectée » et « Export » dans
`wama_data/functions/io/nodes.py`, et a laissé « Jeu de données » au Studio parce qu'il n'importe
pas `wama_data` (`d3602860`) — non par décision sur son monde, qu'il déclare pourtant `data`
depuis le 2026-10-20. Conséquence mesurée : il lit son fichier par un SECOND décodeur
(`pd.read_csv(sep=None)`, CSV seul) à côté du lecteur tabulaire du monde Data
(`wama_data/sources/tabular.py` : CSV/TSV/TXT/XLSX, détection du séparateur, typage PAR COLONNE),
alors que le passage « fichier lu → `TypedFrame` » a son domicile dans le monde Data
(`wama_data/frames.py`, le pont). L'aligner, c'est l'inscrire depuis `wama_data` et le faire lire
par ce lecteur via le pont — ce qui change sa lecture (XLSX accepté ; nombres typés par colonne au
lieu de l'inférence de pandas). ⏳ Un JUMEAU de même nature, antérieur, reste dans le monde Data :
`functions/driving/gps_map_match.load_road_map_csv` décode son export MyMaps par `pd.read_csv` avant
d'en lire le WKT. Le passer par le lecteur tabulaire typerait par colonne une colonne `name`
entièrement numérique (flottants au lieu d'entiers), ce qui change les identifiants de sections que
lit le Lab (cam_analyzer) — relevé, laissé à décider. Reste l'intention de
`WAMA_DATA_FUNCTION_CARDS §5` (sélection de colonnes, tri, filtre, plage temporelle), ⏳ non
construite, et deux gardes de chemin différentes entre les deux entrées Data (« Base connectée » :
`filemanager.resoudre_chemin_lisible` ; « Jeu de données » : la désignation).

**⏳ Relevés de la même session, non portés** (consignés à la clôture du 2026-10-26) :
- la règle « un nom de sortie IMPOSÉ reçoit l'extension de son fichier s'il n'en porte pas »
  vit deux fois : à la lecture d'un lot d'app (`batch_parsers.apply_indexed_output_names`, avec
  l'extension DÉCLARÉE de l'app) et à l'écriture du ZIP d'un run du Studio
  (`batch_views.ResultArchive.named`, avec celle du fichier produit). Deux moments, deux sources
  d'extension : à réunir quand la DESTINATION du `-o` sera honorée (point ouvert plus haut) ;
- la fonction `studio.image_to_3d` lit son image par `resolve_under_media_root`
  (`studio/gpu_tasks.py`) : une image d'un dossier connecté est REFUSÉE — elle ne se lit pas de
  travers, mais elle ne se lit pas. Le geste aligné est la lecture de la désignation
  (`media_paths.designated_file`) ;
  ↳ *(relevé du 2026-12-26 : par `resolve_media_file` depuis le 04/12 (`d93456483`) ; reste à vérifier
  une image désignée directement dans un dossier connecté.)*
- `check_redundancy` rapproche `install_history._close` (model manager, fin d'une ligne
  d'installation) de `access_requests.close_promotion` : faux positif par le NOM, natures
  différentes.

---

## PRINCIPE DIRECTEUR (recadrage Fabien 2026-07-12) : le studio consomme le CONTRAT, jamais l'état courant

> Le studio doit fonctionner sur le **schéma d'une app complètement uniforme**, quelle que soit
> l'app. Si un mécanisme manque à une app pour être orchestrable, on **finit le port de l'app**
> (le manque devient un item de portage) — on n'écrit **jamais** de colle côté studio qui
> s'adapte à son état actuel. La colle par app fige l'hétérogénéité et crée une seconde source
> de vérité qui dérive. (Mémoire : feedback_studio_uniform_contract.)

### Le contrat d'app exécutable (spec cible)
Une app est orchestrable quand ces 4 éléments viennent du CONTRAT COMMUN :
| # | Élément | Source unique | État |
|---|---|---|---|
| 1 | **Entrées typées** (ports du nœud) | `APP_CATALOG` / `studio_node_ports()` | ✅ en place |
| 2 | **Création** depuis les entrées | triade `wama/tool_api.py` **normalisée** : `add_to_<app>(user, <entrées typées>, **params)` → clé UNIFORME `item_id` (params filtrés par introspection de signature) | ✅ **10/10** (re-mesuré 2026-08-27 : `item_id` natif ou via wrappers `@wraps` sur toutes les triades) — ⚠ **rectifié le 2026-10-06** : la mesure comptait les dix APPS, pas la branche audio (`add_to_audio_enhancer` ne rendait que `audio_enhancement_id`), et les quatre créateurs historiques encore offerts au modèle (`create_image`…) n'avaient la clé que par leur alias. Désormais rendue À LA SOURCE par chaque créateur, et TENUE : `tests_tool_item_contract`, dérivé du registre d'outils. ✅ **2026-11-25 : un créateur par app** — `add_to_audio_enhancer` retiré (`REMOVAL_LEDGER R246`), `add_to_enhancer` sert ses deux domaines et rend la SURFACE de l'élément créé (`surface`), que suivent lancement et suivi ; ✅ **2026-12-24 : un nœud PAR DOMAINE** (`ROUTE §10.6 4.5`, bloc « ⑦ le 2026-12-24 » ; décidé le 2026-11-14) — une app à plusieurs domaines offre un nœud par domaine (`enhancer.audio`, `imager.video`, `anonymizer.document`…), aux ports, à la sortie, aux réglages et à la card d'entrée de CE domaine ; l'app entière n'est plus un nœud (jusque-là le nœud de l'enhancer ne servait que l'image / vidéo). ✅ **2026-11-26 : l'outil DÉRIVÉ de la card pour toute app** (`tool_api._card_creator`, `REMOVAL_LEDGER R250`) — réelle, jumelle, née d'un manifeste : un argument par port, du nom du port (le contrat du nœud, tenu par construction), la vue de dépôt du domaine postée ; `input_kwarg`, `fixed_kwargs` et `auto_start` retirés du registre des nœuds, `UNWIRED_PORTS_BUDGET` vide (l'image de l'imager, l'audio de l'enhancer, l'avatar, la consigne de l'anonymizer et les résultats du transcriber arrivent à l'élément) |
| 3 | **Suivi + résultat** | clés CANONIQUES de `unified_detail(app, pk)` : `status`/`progress`/`result_file`/`result_text` | ✅ **10/10** (la sortie multi-images de l'imager est entrée au mécanisme préview n°30) |
| 4 | **Params de nœud** | `params.py` (PARAMS_JSON, filtrable par contexte `pipeline`) — JAMAIS de spec locale | ✅ runner générique (2026-07-13) : pointeur `params_module`/`params_attr`, mapping de FORME |

### État courant — ✅ RÉSORBÉ (mis à jour 2026-08-27 ; le suivi fin vit dans PROJECT_STATUS)
Le shim V1 (`runners.py`, 10 adapters manuels) a été **vidé app par app, 10/10 le 2026-07-13** :
il ne reste que la façade `runner_for()` déléguant au runner **GÉNÉRIQUE**
(`generic_runner.py::GENERIC_APPS`, 10 entrées). Ajouter une app au studio = remplir son contrat
+ quelques lignes de `GENERIC_APPS` — jamais un adapter. ⚠ Ce document est une VISION : les états
d'avancement n'y ont plus leur place, ils pourrissaient (les 4 lignes ci-dessus sont restées
fausses 6 semaines) — l'avancement se lit dans `PROJECT_STATUS.md` et la grille.

### Preview entrée/sortie — ✅ LIVRÉ
Le toggle **[Entrée | Comparer | Sortie]** est dans l'inspecteur commun
(`wama-inspector.js`, clés canoniques `source_file`/`result_file`), toutes apps — la décision du
2026-07-12 est exécutée.
