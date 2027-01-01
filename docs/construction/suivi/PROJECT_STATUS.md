# PROJECT_STATUS.md — Où en est WAMA : le point de reprise

> **Ce fichier est court, et c'est voulu** (`ROADMAP §25.1bis`, décision de Fabien, en service depuis le
> 2026-12-26). Il ne garde que les derniers jours travaillés. Trois natures, trois endroits :
>
> | ce qu'on cherche | où |
> |---|---|
> | où reprendre | les blocs ci-dessous, en partant de la **fin** : les 🔚 de chaque session |
> | ce qui a été fait, et pourquoi | le **journal**, un fichier par mois (index ci-dessous) : une trace, jamais réécrite |
> | l'état présent | rien ici : `/apps/`, `/supervision/`, les registres et `ROADMAP §24` |
>
> **Écrire** : chaque session AJOUTE son bloc en fin de fichier, titré
> `## §REPRISE | §CLÔTURE | §PALIER | §SUITE — AAAA-MM-JJ, « PÉRIMÈTRE » — état — 🔚 …`, sans toucher à ceux
> des autres. `/cloture` lance `python manage.py roll_status`, qui range les blocs anciens au journal, mot
> pour mot.

## Décisions en attente de Fabien

Lues à la ligne qui pose chaque question ; c'est là qu'elle se referme (⏳ → ✅, date, réponse).

<!-- WAMA:FAITS(decisions) — généré par « python manage.py doc_facts », ne pas éditer -->
**97** décision(s) en attente.

- **[Route d'auto-génération des apps](../architecture/WAMA_APP_GENERATION_ROUTE.md)**
  - `decision:pipeline-ordre-des-six-travaux` — L'ordre de la suite, à Fabien (D5, consigné le 2026-11-10) : six travaux restent — l'épinglage de la version référencée (et le signal « le…
  - `decision:garder-sur-un-lot` — À trancher par Fabien — deux relecteurs neufs l'ont lu en sens inverse le 2026-12-24 : « la réponse du lot vaut pour toutes les filles »…
  - `decision:ocr-positionne` — Restent de B, chacun une question avant le code : l'OCR positionné (anonymizer, translator, page de partition —…
  - `decision:coupe-mode-conserver` — décision de Fabien sur le mode « Conserver » et la note. Revérification du 2026-12-02 (relecteur neuf, après la relance) — ramené : ① les…
  - `decision:piste-de-reglage-d-un-lot` — la piste de réglage d'un LOT, à trancher : aujourd'hui un réglage qui varie dans le temps se pose sur une card, pas sur un lot
  - `decision:modes-des-pistes-de-segments` — faut-il des modes aux pistes de SEGMENTS, comme aux pistes de réglage ? Idée de Fabien, 2026-12-31 (« off/lecture/écriture ? C'est juste…
- **[Formalisme de card](../ui/CARD_DESIGN.md)**
  - `decision:onglet-elements` — l'onglet « Éléments d'entrée » devient-il « Éléments », avec TOUT ce que porte la card (entrées, pistes, extraits, résultats) et ses…
  - `decision:contenu-de-la-page-direct` — CE QUE PORTE DIRECT, À REPENSER — question de Fabien du 2026-12-13 : « La page Direct sert à une card seule (unique). La preview n'y…
  - `decision:vitesse-et-hauteur-du-son` — Constat à trancher (Fabien) : la « vitesse » change aussi la HAUTEUR, contrairement à sa docstring (« sans changer le pitch ») — c'est vrai…
- **[Volets gauche et droit](../ui/WAMA_VOLETS.md)**
  - `decision:volet-panneaux-de-reglages` — Décision ouverte, pour Fabien : « Paramètres du volet » et « Réglages de l'élément » (brique de SURFACE) sont de même nature — une seule…
  - `decision:menu-affichage-suite` — ce que ce menu pourrait offrir d'autre (un seul volet, la densité des cards, le thème, l'opacité du cadre, la page Agencements). Gardes :…
  - `decision:actualiser-les-modeles` — Un développeur peut-il actualiser le catalogue des modèles depuis sa page ? Le registre le réserve à l'administration (une entrée sans…
  - `decision:envoi-apres-session` — Un envoi de réglages reçu après la fin de la session est lu comme accepté (WamaApp.postSettings prend la page de connexion pour une réponse…
- **[Vues 3D : tri et proximité](../ui/WAMA_SCENES_3D.md)**
  - `decision:architecture-en-constellation` — à concevoir avec Fabien avant d'écrire. Le risque est la pelote : 212 mécanismes, des dizaines d'apps, des centaines de modèles d'un coup.…
  - `decision:constellation-des-cards-par-texte` — La proximité sémantique des cards : vectoriser aussi leur TEXTE (transcriptions, descriptions) dans l'espace text, et calculer les voisins…
  - `decision:presentation-cote-a-cote` — Le côte à côte dans la présentation : deux emplacements dans une frame, ou une vue « deux frames » ?
  - `decision:interface-en-3d` — (2026-11-10, §3.7 ; Fabien, 2026-12-29 : menus et fichiers qui défilent, aux contrôleurs ou aux gestes devant la webcam, « dans tous les…
- **[Couche LLM](../ia/WAMA_LLM.md)**
  - `decision:card-d-ecoute-a-l-arret` — Garder ou non la card à l'arrêt : CARD_DESIGN §11.8 exigence 6 (rouvert le même jour)
  - `decision:cle-instance-pour-un-visiteur` — Remarque, antérieure et à trancher : api_keys.key_for rend la clé d'instance à un VISITEUR comme au système, partagée ou non, et…
  - `decision:voie-distante-pour-le-code` — Demande de Fabien du 2026-12-24, ouverte : « trouver une voie distante pour accéder à de meilleurs modèles gratuitement […] même si pas…
  - `decision:salon-partage-rapport` — Un long rapport dans un salon PARTAGÉ : publié jusqu'à 8 000 caractères, ou son début et le lien ?
- **[Prospection de modèles](../../../wama/model_manager/PROSPECTION_PIPELINE.md)**
  - `decision:paddleocr-gguf-officiel` — le rattacher à la main, ou s'en passer (Fabien)
  - `decision:licence-sam-audio` — Licence à trancher (Fabien) : le manifeste de perception_models dit « FAIR Noncommercial Research License » ; mesuré, le code chargé…
  - `decision:bs-roformer-licence` — BS-RoFormer SW (six pistes, meilleur que Demucs en guitare et piano) : intégrable comme second modèle du même contrat (separate_sources),…
  - `decision:ocr-relecture-par-recadrage` — (a) la relecture par recadrage — docTR garde la place, un OCR plus fort (PaddleOCR-VL par Ollama, déjà installé) relit les lignes de TÊTE…
  - `decision:fiche-structurelle-du-distant` — Décision de Fabien : un distant hérite-t-il de la fiche structurelle de sa variante locale (mêmes poids) ? Et ⏳ la réserve ci-dessus vaut…
  - `decision:identite-unique-du-modele` — UNE fonction d'identité sur AIModel, lue par le relais ET par l'appariement des bancs — la lignée DÉCLARÉE (extra_info.base_model /…
- **[Qualité des modèles](../ia/WAMA_QUALITE.md)**
  - `decision:qualite-jeux-echantillons` — où vivent les jeux d'échantillons : manifestes dataset (provenance A2) pointant vers la médiathèque ? un dossier de référence sous…
  - `decision:qualite-vote-humain` — M8 (vote A/B humain) : geste ajouté, contraire au principe de §16.7 — l'admettre pour les tâches subjectives seulement ?
  - `decision:qualite-accord-entre-familles` — la consistance de lignée dans M6 : pondérer l'accord par la diversité des familles (deux YOLO ≠ un YOLO + un DETR) — déclarer la famille où…
  - `decision:modele-neuf-face-aux-mesures` — Modèle neuf face aux modèles mesurés — piste de Fabien, ⏳ à discuter : sur les modèles qui ont À LA FOIS une mesure interne et des notes a…
  - `decision:mesures-taches-sans-ensemble` — 52 modèles locaux au moins n'ont aucune mesure possible — segment (10), text-to-music (7), text-to-speech (7), classify, obb, pose et…
- **[Harnais d'agents — état de l'art](../ia/WAMA_HARNESS.md)**
  - `decision:assistant-liste-outils-une-fois` — ne plus envoyer la liste d'outils DEUX fois (texte et déclaration native) à un modèle qui reçoit la déclaration
  - `decision:assistant-suite-d-une-tache` — faut-il qu'une fin de tâche RAPPELLE le modèle quand l'utilisateur a demandé une suite (« confronte », « puis résume ») ? Un tour de plus…
- **[Monde Data](../mondes/WAMA_DATA_WORLD.md)**
  - `decision:data-zone-spatiale` — Pending nommé : « zone spatiale — paramètre ou port typé ? et faut-il un DataType de surface ? ». À trancher au premier cas réel, pas…
  - `decision:data-sauvegarde-base-partagee` — À ne pas trancher à la légère, et non tranché (Fabien) : le détail du geste de sauvegarde (tout ou partie, quand le proposer), une base…
  - `decision:data-carte-d-alias` — NON IMPLÉMENTÉ — décision de Fabien attendue sur UN point : la carte est-elle un champ du kind dataset (à côté de signals[] / axes[]), ou…
  - `decision:data-reponse-likert` — Tension à trancher : §13.10 range une réponse à niveaux FERMÉS (Likert, oui/non) côté factor (« niveaux fermés → reference_tables ») ; or…
  - `decision:data-magneto` — le magneto : une brique à deux chromes, ou brique + plugin distincts ? — 🔄 appliqué de fait (constaté le 2026-10-31) : une brique de…
  - `decision:data-interpolation-affichage` — reprendre le « jamais d'interpolation » de BIND ? (position pressentie : oui pour la VALEUR, interpolation autorisée en option d'AFFICHAGE…
  - `decision:data-parametres-de-fenetre` — Confirmer que les paramètres de fenêtre restent EN COLONNES (déjà le cas dans le code) — ⚠ MÛRE — « après A », et A est faite (§9ter.6). Le…
  - `decision:data-script-genere` — granularité du script généré : un fichier plat rejouable, ou un module par fonction + un orchestrateur ? (impacte la lisibilité pour un…
  - `decision:data-routes-converter` — routes du Converter (§11) : par le PIVOT par défaut (2N adaptateurs au lieu de N(N−1)), ou route DIRECTE déclarée par paire ? ⚠ Le pivot…
  - `decision:data-forme-du-patron` — forme du patron (§13.5 mode 1) : glob nommé {groupe}/{participant}/… ou expression régulière ? Arbitrage lisibilité pour un chercheur…
  - `decision:data-dossiers-bruts` — les dossiers Data / Raw data à côté des datasets (§13.1) : exclusion déclarée dans source.layout, ou rattachement au kind project ? ⚠ Ils…
  - `decision:data-roles-des-axes` — DEUX rôles ou TROIS ? (§13.3ter) — SDMX n'en a pas pour « l'unité d'observation » : chez lui toutes les dimensions sont des dimensions, et…
  - `decision:data-unite-personnelle` — nature personnelle d'une unité d'observation (§13.16) : observation doit-il déclarer si son unité est une personne physique, et un axe s'il…
  - `decision:data-champ-source-double` — ⚠⚠ source existe à DEUX étages avec DEUX vocabulaires (§13.15) : enveloppe = builtinlibraryfolderextract (d'où vient le MANIFESTE), corps…
  - `decision:data-population-visee` — universe / population (DDI, §13.3ter) — le corpus déclare ce qu'il contient ; il ne déclare pas ce qu'il est censé couvrir (« conducteurs…
- **[Cam Analyzer — chaîne de traitement](../../../wama_lab/cam_analyzer/CAM_ANALYZER_CHAINE_TRAITEMENT.md)**
  - `decision:cam-dimensions-des-objets` — Décision de Fabien : l'allumer sur la session (droite à part), et la caméra droite, qui décroche avec les deux méthodes. 🔄 Diagnostic de la…
  - `decision:cam-repli-des-ancres` — Fabien : cocher ou non abeam_front_fallback sur 4da52df3. ⚠ Le tracking relit sa propre sortie (revu le 2026-12-26 : une relance sans autre…
  - `decision:cam-deux-bascules-de-calibration` — Fabien : cocher aussi marking_pitch sur 4da52df3
  - `decision:cam-peremption-amont-plus-recent` — Fabien : marquer périmée une passe dont un amont déclaré a été recalculé après elle (sur 4da52df3 : « Cap visuel »)
  - `decision:cam-filtre-reflets-fixes` — Fabien : revoir ou retirer ce critère
- **[Transcriber — correction assistée](../../../wama/transcriber/TRANSCRIBER_CORRECTION.md)**
  - `decision:duree-max-d-une-ecoute-decoupee` — chaque passage FINI doit-il reculer la durée max d'une étape ? Elle vaut 400 % de la durée prévue, 15 min au moins (règle de Fabien,…
- **[Profils, permissions, rétention](../exploitation/PROFILES_PERMISSIONS.md)**
  - `decision:registres-role-ingenierie` — Mesuré le 2026-11-15, et à trancher (Fabien) : sur l'instance en service, la POLITIQUE des Registres en base (AppAccessPolicy, registries)…
  - `decision:compte-envoi-des-mails` — Reste une décision d'exploitation : le mot de passe du compte d'envoi (wama-noreply@, DSI) à poser dans .env (WAMA_EMAIL_PASSWORD) — sans…
  - `decision:card-aux-fichiers-expires` — Position de Fabien, à instruire : « si une durée d'expiration est appliquée et que les fichiers entrée/sortie sont supprimés, que fait-on…
- **[Collaboration — partage et notifications](../exploitation/WAMA_COLLABORATION.md)**
  - `decision:responsables-lus-annuaire` — Proposé : responsables lus d'abord dans l'annuaire (le responsable SUPANN de l'unité), un responsable suppléant
  - `decision:export-projet-complet` — Faut-il un export « projet complet » (le manifeste PLUS ses cards et fichiers, en archive) ? C'est un autre geste, celui de l'export d'app…
  - `decision:co-edition-simultanee` — décision d'infrastructure, plus tard : WAMA tourne en WSGI synchrone (gunicorn), sans WebSocket (wama/settings.py:496 évite même le nom «…
  - `decision:figer-historique` — Intention, non décidée : un geste « Figer l'historique » — l'état de la card gardé tel quel, son historique vidé, quand on est sûr de ne…
- **[Médias : stockage et import](../exploitation/MEDIA_STORAGE_TIERING.md)**
  - `decision:expiration-archiver-ou-effacer` — Nuance à trancher conservée (unique à ce doc) : à l'expiration de la rétention, archiver vers le distant plutôt que supprimer (défaut «…
  - `decision:chiffrement-des-medias` — Chiffrement des médias par utilisateur, avec rotation : demandé par Fabien le 2026-11-08, NON DÉCIDÉ (non bloquant tant que WAMA reste sur…
  - `decision:reference-dans-un-lot` — implémenter -r dans un lot, ou le retirer de la doc
- **[Licences & dépôt](../exploitation/LICENSING.md)**
  - `decision:licence-des-modeles-de-service` — (a) 525 modèles de SERVICE (OpenRouter 490, Anthropic, Albert, ILaaS, Claude Code) sans licence — leurs conditions d'usage, pas une licence…
  - `decision:declaration-valorisation` — Déclarer WAMA à la valorisation UGE ; faire entériner l'AGPL-3.0 (§1)
  - `decision:hunyuan-image-retrait` — hunyuan-image-2.1 : retirer ou désactiver (aucun droit en UE, §2)
  - `decision:marque-wama` — Marque « WAMA » : recherche d'antériorité INPI, puis dépôt éventuel
- **[Roadmap](ROADMAP.md)**
  - `decision:converter-agrandissement-video` — agrandissement vidéo différé. Exemple d'origine
  - `decision:concile-par-defaut` — (un concile pour tout compte ? un défaut « cloud si saturé » quand l'établissement partage une clé souveraine, ILaaS ?) attend la décision…
  - `decision:profil-assistant-et-traitements` — Ouvert : séparer au profil l'assistant des traitements d'app (assistant en cloud, données traitées en local) — et ce qu'un assistant…
  - `decision:reclassement-distant` — Confier le RECLASSEMENT des passages retrouvés à un modèle distant, ou le garder local
  - `decision:abonnement-claude-conservation` — DÉCISION : l'abonnement Claude est déclaré hébergé third_party (« sans conservation »). Ce sont les conditions d'un abonnement GRAND PUBLIC…
  - `decision:retouche-video` — Retouche vidéo dans l'Imager : le contrat (D-c) et le choix du moteur (D-d)
  - `decision:filtre-par-forme` — FILTRE PAR FORME — idée de Fabien (2026-12-04), rien de construit, « on verra plus tard » : choisir des objets par leur forme (rond,…
  - `decision:seuil-sous-inverser` — Le seuil sous « Inverser », à trancher par Fabien (vu en service le 2026-12-05) : un seuil bas est prudent quand on floute ce qu'on trouve,…
  - `decision:etalonnage-au-floutage` — ③ L'APPLICATION change ce qui est flouté : elle exige la PROVENANCE de chaque boîte (le modèle qui l'a vue, aujourd'hui absente d'une…
  - `decision:rendu-3d-vers-2d` — SENS INVERSE 3D→2D — arbitrage à trancher (question Fabien 19/08) : avec ou sans modèle IA ? Le retour 3D→2D se décompose en DEUX étapes…
  - `decision:composer-3d` — une app pour composer une scène dans WAMA ? à rouvrir quand la marche ③ aura montré ce qu'on corrige à la main
  - `decision:virtualib-licences` — que permettent les contrats d'achat des objets, et qui peut les voir dans WAMA ? (Fabien les cherchera)
  - `decision:export-d-app` — Exporter une app hors de WAMA, à trancher : le périmètre du cœur (comptes, partage, assistant) ; le moment ; l'ordre des ajouts au…
  - `decision:librairies-pdf` — (a) la licence de pymupdf-layout 1.27 (garder, retirer, ou monter à PyMuPDF 2.x après lecture de sa licence) ; (b) monter PyMuPDF 1.27 →…
  - `decision:writer-moteur-de-diapositives` — D2 — Moteur de diapositives à vendoriser (reveal.js ou autre) — licence, hors-ligne
  - `decision:writer-figer-un-rendu` — D3 — Figer un rendu de section : comment, et que devient-il quand le fond change ?
  - `decision:writer-envoyer-une-card` — D4 — Envoyer une CARD, pas un fichier : l'app a besoin du contexte de la card (réglages, modèle, résultats, provenance — to_dict()), pas…
  - `decision:marquage-des-contenus-generes` — calendrier et exemptions du règlement européen sur l'IA (art. 50 : marquage des contenus synthétiques, mention des hypertrucages) ;…
  - `decision:licence-web-de-la-police` — TT Norms reste nommée, servie seulement par un poste qui l'a (Fabien se renseigne sur une licence web)
  - `decision:vitrine-instance-ou-site` — La présentation est-elle une page de l'instance (l'accueil des visiteurs, enrichi) ou une partie du site séparé de §30.3, qui n'expose pas…
  - `decision:vitrine-ouvrir-une-app` — « Ouvrir » une app depuis sa card : son onglet Direct (il faut un compte), ou l'app PUBLIÉE à sa propre adresse (WAMA_VOLETS §3-ter, dont…
  - `decision:regie-boitier` — quel boîtier exactement ? Il choisit entre (a) et (b). Fabien, 2026-12-30 : « je n'ai pas encore de boîtier » ; l'essai avec des webcams…
  - `decision:bibliographer-connecteurs` — troisième famille de connecteurs
  - `decision:bibliographer-lecture-fine-des-pdf` — lecture fine des PDF (GROBID : en-tête, références, financeurs ; service Java à héberger)
  - `decision:editor-retouche-de-zone` — Retouche d'une zone : Editor, Imager ou Detector ? Le §17bis sépare ce qui FABRIQUE un support montré à des participants (modification…
  - `decision:editor-card-effet` — La card d'effet dans toutes les apps : la forme est proposée, pas tranchée (ROUTE §10.7.6). Revue par Fabien le 2026-12-05 : toute card…
  - `decision:editor-librairies-effets` — Les librairies d'effets et l'hôte VST : aucun choix fait. Le rôle scout cherche, la route installe, licence vérifiée d'abord. Proposition…
  - `decision:conversions-et-places-cpu` — les conversions doivent-elles prendre une place CPU comme les autres calculs, avec un nombre de cœurs plafonné (recommandé ici : la…
<!-- /WAMA:FAITS(decisions) -->

## Journal — où est passée une section

Un renvoi « `PROJECT_STATUS §PALIER 2026-09-19` » se lit dans le mois de sa date ; un renvoi à une section
numérotée (« `PROJECT_STATUS §21.3.6` »), en juin ou juillet 2026 : `grep -n "^## 21" docs/construction/suivi/journal/*.md`.

<!-- WAMA:FAITS(journal) — généré par « python manage.py doc_facts », ne pas éditer -->
- [décembre 2026](journal/2026-12.md) — 80 blocs
- [novembre 2026](journal/2026-11.md) — 161 blocs
- [octobre 2026](journal/2026-10.md) — 229 blocs
- [septembre 2026](journal/2026-09.md) — 131 blocs
- [août 2026](journal/2026-08.md) — 70 blocs
- [juillet 2026](journal/2026-07.md) — 49 blocs, dont les sections numérotées §0 à §42
- [juin 2026](journal/2026-06.md) — 6 blocs, dont les sections numérotées §14 à §19
<!-- /WAMA:FAITS(journal) -->

## §PALIER — 2026-12-29, « WAMA SE CONNECTE À UNE MÉDIATHÈQUE : ESSAI SUR VIRTUALIB » — ✅ commité, non poussé — 🔴 relancer WAMA (web), puis poser l'adresse sur « Sources externes »

**Décision de Fabien** : se connecter aux médiathèques par la recherche multi-sources, ne pas en recopier la base. Détail, relevés et contrat d'API : `ROADMAP §17ter.1`.
- Fait : connecteur `virtualib` (développeurs seulement, à l'essai), archive d'objet admise en médiathèque et rangée en un `.glb`, OBJ couché
  redressé, image d'un objet 3D dans les résultats de recherche. Une source dont l'adresse est à poser ne se propose plus dans la recherche.
- Preuves : onze objets réels sur onze importés en base de test (rien n'est resté dans WAMA) ; geste `media_library.bank_picture` 4/4 sur serveur
  jetable, rouge avec l'ancien script ; contre-épreuves rouges (images voisines, redressement, réserve aux développeurs).
- ⏳ L'unité d'un objet n'est pas connue ; `decision:virtualib-licences`, `decision:virtualib-api`.

## §PALIER — 2026-12-29 (nuit), « UNE LIBRAIRIE S'ESSAIE D'ABORD DANS L'ENVIRONNEMENT EXISTANT, LES NOTES REFAITES » — ✅ commité (`69d9a1b19`), non poussé à 02:57 — 🔴 relancer WAMA ET le service de l'environnement « transformers » — 🔚 faire reproposer Cohere par la route, puis vraie transcription de VibeVoice

- 🔴 **Ne PAS valider les onze librairies « transformers_2 »** (décision de Fabien, 2026-12-28 : ne pas multiplier les venvs, rien valider avant d'être
  sûr de l'emplacement). Mesuré avec le code neuf sur les vrais environnements : l'environnement EXISTANT « transformers » accueille Cohere Transcribe
  2.0 ; sept librairies au lieu de onze (transformers 5.22.2 → 5.27.1, huggingface_hub 1.33.0 → 2.8.0, idna 3.10 → 3.22, quatre ajouts), l'essai jetable passe.
- ✅ **La route** (`INFRA_WSL_VS_WINDOWS`, ligne d'`AGENTS.md`, `/route-modele`) : environnement existant le plus proche d'abord, essayé pour de vrai, un neuf
  en dernier recours et motivé ; un environnement à part se met à jour d'un bloc, et revient à ses versions d'avant en cas d'échec ou d'arrêt brutal.
- ✅ **Notes** (`WAMA_QUALITE §10.14` point 7) : les 49 et les 6 en échec refaites, 55 réussies sur 55 ; `decision:notes-sans-decoupage` refermée.
- ✅ **Première nuit enchaînée** lue (`WAMA_VERIFICATION §12.14`) : sauvegardes puis purge, 01:30 → 01:42, sans relance ; tests à 02:25.
- ⏳ **Pas prouvé** : une vraie transcription de VibeVoice-ASR-HF (seul modèle de « transformers ») avec les versions neuves. La carte est restée prise
  (20 Go) toute la nuit ; suspect, non prouvé : ce service, démarré avant `0df6ba68b`, qui rend sa mémoire. Le relancer le dira.
- **Limites écrites** (`INFRA_WSL_VS_WINDOWS`) : environnement déclaré mais pas construit non essayé ; installation ordinaire sans marque de reprise.
- **Preuves** : 1 877 tests du périmètre, un rouge, antérieur (`test_a_library_validated_with_measured_constraints_reaches_the_corpus_with_them`, d'une autre
  session) ; contre-épreuves toutes rouges ; quatre relectures à neuf. ⚠ La correction de la quatrième n'est pas relue à neuf.

## §PALIER — 2026-12-29 (fin de nuit), « LE RECORDER REÇOIT LES DONNÉES D'UNE EXPÉRIMENTATION » — ✅ commité (`75e337fe5`), non poussé — 🔴 relancer WAMA (web + workers, aucune migration) — 🔚 un essai avec un vrai poste d'acquisition

**Demande de Fabien** (28/12) : l'expérimentation s'enregistre sur les postes, WAMA reçoit les flux au fil de l'eau ; rien à arrêter ; l'instant est
celui de la source ; la synchro ne se perd jamais ; la card porte ensuite le `.wdat`. Détail, limites et mesures : `ROADMAP §32.8`.
- ✅ **Relais du poste** (`wama_data/relay.py`) : écrit d'abord sur son disque, envoie ensuite, reprend seul après une coupure. L'écart entre son horloge
  et celle de WAMA est mesuré pendant toute la prise et rangé à côté ; l'instant de la source n'est jamais modifié.
- ✅ **Card** : une prise avec des données donne un `.wdat` lié à ses vidéos, par l'écrivain qui existait (`containers.write`).
- ✅ **Page « Formats de données »** (`/data/formats/`) : les trois registres d'entrée et de sortie réunis, tri, filtres, recherche ; aucun manifeste par format.
- ✅ **Mondes** : rien ne se déplace, rien n'est figé ; la proposition d'origine sur `wama_data` est citée (`WAMA_VISION_COMPLET §2.2`).
- **Preuves** : 439 tests du périmètre verts après la dernière correction ; toutes les gardes neuves rouges une fois leur règle neutralisée ; gestes
  `recorder_01.live_data`, `recorder_01.live_sources` et `data.formats.ui` verts sur serveur jetable. **Trois relectures à neuf**, toutes utiles : un envoi qui
  mourait en silence, une source rapide qui empêchait de mesurer l'horloge, un marqueur isolé mal placé. ⚠ La correction de la troisième n'est pas relue à neuf.
- **Rouges antérieurs, sans ce travail aussi** : `tests_tool_api_coverage` ×2 (route `visitor_chat`, 95 ≠ 94) ; manifestes exportés de l'imager et du
  converter (`tests_process_pipeline`).
- ⏳ Jamais essayé avec un vrai poste ; ✅ LSL et RTMaps, les deux (`1caf7b03f`) ; ✅ dérive d'horloge décidée et écrite le 2026-12-30 ; le Data Analyzer reste à construire ;
  registre des appareils ; dossier distant ; juger `recorder_01` et le promouvoir.

## §PALIER — 2026-12-29, « BRIQUES UI : LE « + » DE L'EN-TÊTE, UN GROUPE PORTE UN NOM, LES MEMBRES D'UN PROJET » — ✅ commité, non poussé — 🔴 relancer WAMA (web, workers, Discord, MCP) — 🔚 le portage des pages (session neuve, `WAMA_VOLETS §3-ter`)

**Décisions de Fabien** (2026-12-29) : `menu-faire-entrer` et `place-des-projets`, acceptées. Domicile : `WAMA_VOLETS §3-ter`, `WAMA_COLLABORATION §4.9`.
- ✅ **« Mes fichiers » absent chez lui** : sa disposition gardée nommait chaque brique et l'emportait sur la composition. Corrigé à la LECTURE, sa ligne
  en base n'est pas touchée. Un groupe imbriqué à la main se nomme (« Nommer ce groupe »), se tire par son titre, se renomme.
- ✅ **Ajouts déclarés une fois** (`common/additions.py`) : registres, briques et pages n'en écrivent que la clé ; « + » des titres, « + » de l'en-tête,
  `open_page` de l'assistant. Sept registres d'éléments de compte n'en offrent pas, chacun avec sa raison (`tests_additions.WITHOUT_ADDITION`).
- ✅ **Projets** : « Nouveau projet » au « + » de « Mes classeurs » ; membres ajoutés, changés, retirés (`manage_project_member`).
- ✅ **Composer** : pas de débordement, c'est le contrôle qui accusait à tort un défilement voulu (`data-scrolls-aside`).
- **Preuves** (`018af3524`) : dix-huit contre-épreuves rouges ; deux relectures à neuf des droits, corrigées ; ⚠ la dernière correction n'est pas relue
  à neuf (ses tests et deux contre-épreuves la couvrent) ; au navigateur `common.additions` 9/9, `binders` 24/24, `access_windows` 10/10, `surface_layout` 31/31, `layout.screens` 128/128, `page_controls` 43/43,
  `media_library.explorer` 9/9.
- ✅ L'histoire des membres d'un projet et son renommage par son auteur : livrés l'après-midi même (palier de ce jour).
- **Rouges d'autres sessions, laissés** : `test_a_section_the_page_fills_is_rendered`, `test_a_button_says_its_key_from_the_registry_not_from_its_brick`,
  `test_une_page_sans_section_perd_son_aside_et_rend_sa_largeur`, `TrackLanesTest.test_the_view_offers…`, `test_no_decision_reads_a_django_flag`
  (`draw_snapshot.py:265`), `test_the_platform_section_keeps_its_pages` (« Formats de données »), `EveryCreatorTakesAnAddressTest` (avatarizer),
  budget des routes sans outil (94 mesurées, budget 95).

## §PALIER — 2026-12-29 (matin), « LA PROTECTION D'UN ÉLÉMENT : VERROUILLÉE, DONNÉES SENSIBLES » — ✅ commité (`06d5a0d68`), non poussé, migration `common/0089` appliquée — 🔴 relancer WAMA (web, workers, beat, Discord, MCP) — 🔚 jouer `common.card_protection` en service

- ✅ **En service** : `common.own_version_cycle` 26/26 et `common.person_share_cycle` 23/23, l'étape 3 du mode « Modification » est donc jouée.
- ✅ **La Protection** (décisions de Fabien du 2026-12-28 ; règles, choix et limites : `ROADMAP §16.4bis`, « Construit ») : sous-menu « Protection » au clic
  droit d'une card, d'un lot, d'un classeur, d'une ligne de registre ; pastille ; volet ; deux outils de l'assistant (`read_item_protection`,
  `set_item_protection`). Une table par adresse, un niveau calculé à la lecture, qui suit la donnée. Un crochet de lecture pour les sessions de développement.
- ✅ **Deux rouges laissés par `9d88aa4e6`**, relevés par une autre session : les deux tests d'import du Transcriber exigeaient « aucun rappel d'enregistrement »
  au lieu de « aucune tâche mise en file » ; ils mesurent maintenant les tâches.
- ⚠ **Le serveur d'essai envoyait ses tâches aux vrais workers** (broker partagé, base à part) : une conversion « introuvable », quatre messages inconnus, aucun
  effet. Recette corrigée dans `/smoke`.
- **Preuves** : 105 tests, 45 contre-épreuves rouges ; `common.card_protection` 13/13 sur serveur jetable, et les scénarios voisins (classeurs 24/24, partage 23/23,
  versions 26/26, discussions 16/16, menu 9/9) ; tirages de modèles avant/après : 7 350 comparés, aucun ne change. Suite en vingt-cinq paquets, chaque rouge
  rejoué sur le code d'origine. Trois relectures à neuf ; ⚠ les corrections de la troisième, et la porte des membres d'un projet, ne sont pas relues à neuf.
- **Rouges à d'autres** : la route `visitor_chat` (`b812ce1cf`) n'a pas d'outil d'assistant, ni sa raison dans `PAGE_ONLY_ROUTES` (95 routes pour un plafond de 94,
  `test_the_budget_of_routes_without_tool_is_exact` et `test_the_page_measure_is_the_budget_s_measure`) ; et, vu sans la Protection aussi, `common.panel_layout` 32/33 sur serveur d'essai (hauteur de la section de l'avatar).
- ✅ Les deux questions laissées ouvertes ce matin-là sont décidées et construites le même jour (bloc « LEVER LA PROTECTION D'UN AUTRE »).

## §PALIER — 2026-12-29 (matin), « CAM ANALYZER : L'AMONT REFAIT SUR UNE COPIE, LES BASCULES ESSAYÉES » — ✅ commité, non poussé — 🔴 relancer WAMA (web, workers) — 🔚 Fabien choisit entre l'originale et la copie

- ✅ **`4da52df3` non écrite** (empreinte complète identique) ; tout s'est joué sur une copie, `bb74ef6f`, amont refait puis aval.
- ✅ **Ordre des calculs corrigé** : le recalage sur la voie passait avant la focale et la rotation vue ; la trace filtrée n'était refaite qu'au tracking.
- ✅ **`manage.py cam_flag_campaign`** : 51 essais en mémoire, base en lecture seule, verdict par intervalle. Aucune combinaison ne bat celle qui est cochée.
- **Preuves** : rejeu de l'originale = résultats en base ; 19 contre-épreuves rouges ; pas de relecture à neuf. Résultats et limites :
  `CAM_ANALYZER_CHAINE_TRAITEMENT`, « La campagne du 2026-12-29 ».
- ✅ La passe « Calculs profondeur » garde le plan de sol (décidé et écrit le 2026-12-30, `d9f9b8f03`). ⚠ Une seule session mesurée, aucune position vraie de véhicule.

## §PALIER — 2026-12-29 (écrit le 28, posé WAMA arrêté), « LA COMPARAISON DES VERSIONS GUIDE LA CORRECTION » (Transcriber) — ✅ commité (`dc3903f6d`), non poussé — 🔚 après la relance : Fabien juge la page de correction sur une vraie meilleure version

- ✅ **Cinq points validés par Fabien** (`TRANSCRIBER_CORRECTION §8.4`, `§8.5`, guide `§9.2`) : réglage « Fidélité » (selon l'usage, verbatim, cohérence), deux
  verts, liseré et mots soulignés dans le texte, accord relu sur le découpage de la personne, filtre à trois crans et touche `N`.
- ✅ **Au commun, sans rien savoir d'un texte** : `wama-agreement.js`, `Track.shade_by`, `catalog/outcomes.py` (vrais et faux, positifs et négatifs, contre une
  référence ; « accord » entre versions). L'Anonymizer pourra s'en servir ; son `EvaluationSpec` de détection reste ⏳ (`WAMA_QUALITE`).
- ⚠ **Ce qui change à l'écran** : la ligne « Évaluation » d'un lot met en avant la cohérence sauf pour un entretien (58 lots réels sur 80 ; les 22 autres n'ont pas
  ce taux pour toutes leurs cards). Sur ces 80 lots, aucune valeur ni aucun ordre n'a bougé. « Usage » se montre toujours.
- **Preuves** : 1 803 tests joués sur la branche rebasée (`b2d350d7f`), 14 rouges, les mêmes, un par un, sur dev seul ; `wama.transcriber.tests` entier vert (229) ;
  neuf contre-épreuves rouges. Au navigateur, en service, machine au calme (29/12, 13:36) : `transcriber.batch_actions` (la ligne
  « Évaluation » suit la fidélité) et `transcriber.editor_parity` verts. Le rouge « Modes d'écriture » du 28 n'était pas
  « antérieur », comme écrit ici d'abord, ni dû à la charge : le premier appel d'un processus web neuf charge les moteurs (25 à 42 s) ;
  les demandes de la page s'empilaient et l'une d'elles, en retard, perdait la prise. Corrigé (`brick-playback-writing.js`, une demande
  à la fois) ; la lenteur du premier appel aussi, `workers.py` n'important plus `torch` en tête (`TRANSCRIBER_CORRECTION §8.5`).
- ✅ **Revérifié à neuf, les corrections aussi** (quatre relecteurs ; seul le dernier commit, celui des petits restes et de la règle
  « la card porte-t-elle encore sa meilleure version ? », n'a pas été relu à neuf) : écarts confirmés ramenés, petits restes soldés
  (unités, thème clair, page étroite, premier appel lent), deux restes sans résultat faux au même endroit (`TRANSCRIBER_CORRECTION §8.5`).
- ✅ **Après la relance** (29/12 au soir, `6ca814e23` servi) : 425 mesures complétées sous `speech_v2` (716 288 erreurs avant comme
  après, 237 mesures reclassées, aucun taux ni autre détail changé, comparé ligne à ligne) ; rapport de transcription régénéré ;
  `transcriber.editor_parity` et `transcriber.batch_actions` verts en service ; premier appel d'un processus neuf : 0,2 s.
- La migration `transcriber/0044` (additive) était jouée avant le commit.
- ✅ (2026-12-30) Le manifeste `apps/transcriber.json` est régénéré : TranslateGemma retiré, accord de Fabien (`WAMA_QUALITE`).
- **Cohere Transcribe 2** : confié par Fabien à une autre session.

## §PALIER — 2026-12-29 (15:24), « UN MODÈLE DÉCHARGÉ REND TOUTE SA PLACE — service d'un environnement » — ✅ commité — 🔚 « Valider » les sept propositions de « transformers », puis suivre la route de Cohere

- ✅ `a4a462783` : tout déchargement rend sa place (`backends/base._wrap_unload` ; 19 moteurs sur 45 la gardaient, Parakeet 2,4 Go mesurés) ;
  « Tous les workers » renouvelle aussi le service d'un environnement à part, au repos (`service_renew`, `INFRA_WSL_VS_WINDOWS`).
- ✅ Fabien, le 29/12 : d'accord pour remplacer par la route les onze propositions « transformers_2 » par les sept de « transformers »,
  sous réserve de la transcription ; rien n'est validé.
- ✅ La transcription VibeVoice avec les versions neuves (2026-12-29, 16:50) : même texte qu'aujourd'hui à tirage égal, 4 sur 4, une fois coupé
  le code que transformers 5.27 tirait du Hub (`b5de4e2cb`). Les sept propositions ont remplacé les onze ; `WAMA_QUALITE §10.14`, point 8.
- 🔚 Fabien valide les sept ; la route de Cohere, menée à son nom, installe puis propose le manifeste et le backend, à valider aussi.
- Rouges d'autres sessions vus au passage : `tests_identifier_language` (`_declare`, `wama_data/relay_lsl.py`, non commité) et
  `tests_manifest_library.EveryImportedLibraryIsSeededTest` (`pylsl`, `relay`, `rtmaps` sans manifeste).

## §PALIER — 2026-12-29 (après-midi), « UN PROJET SE RENOMME ET GARDE SON HISTOIRE » — ✅ commité, non poussé, relancé le 29/12 à 18:00 — 🔚 session neuve : le portage des pages en briques

- ✅ **Les deux manques des projets** (demande de Fabien) : l'histoire d'un projet, écrite au journal des gestes qui existait, sans table ni migration ;
  « Modifier le projet… » (nom, description) sur la fiche et par l'assistant (`update_project`). Domicile : `WAMA_COLLABORATION §4.9`.
- ✅ **Deux scénarios nocturnes rouges à tort**, signalés par la session du Transcriber : `common.surface_panel_fit` mesurait une section cachée,
  `common.surface_layout` tirait une brique hors de l'écran sans défiler jusqu'à elle. Verts en service ; aucun défaut de l'interface.
- **Preuves** : `tests_binders` 58 tests, dix-huit contre-épreuves rouges, deux de plus au navigateur ; `common.additions` et `common.binders` verts sur serveur
  d'essai ; en service `panel_layout`, `centre_layout`, `page_controls`, `access_windows`, `media_library.explorer` verts ; `common.layout.screens` : 239 mesures
  sur 240, la dernière (délai de chargement du Studio, machine chargée) verte rejouée seule. Deux relectures à neuf, corrigées ; ⚠ la
  dernière correction (compte ou unité supprimés, fins de ligne) n'est pas relue à neuf, ses tests et quatre contre-épreuves la couvrent.
- **Rouges d'autres sessions, laissés** : le budget des routes sans outil (94 mesurées, plafond 95), `test_the_substrate_imports_no_world_for_its_tools`
  (`tool_api.py`, un import de `wama_data`, depuis `dc3903f6d`), et le budget des identifiants (`_declare`, `wama_data/relay_lsl.py`, non commité).
  Deux docs dérivées en retard, `docs/dev/registres.md` et `docs/utilisateur/transcriber-correction.md`, attendent leurs sessions.
- ✅ `decision:projet-proprietaire-et-administrateur` et `decision:explorateur-lien-vers-l-app` : rendues par Fabien et construites le jour même (`6ee04c7d2`).
- 🔚 **Session de portage** : lire `journal/2026-12.md`, « REVÉRIFICATION À NEUF, CARTOGRAPHIE DU PORTAGE », puis `WAMA_VOLETS §3-ter`, « CARTOGRAPHIE ». La
  clé de disposition par page y est la première marche. ✅ La page de correction du Transcriber en largeur étroite a été regardée le soir même
  (1500 à 420 px, rien ne sort de l'écran).

## §PALIER — 2026-12-29 (après-midi), « LSL ET RTMAPS BRANCHÉS SUR LE RELAIS ; SYNCHRONISER DANS LA DURÉE, FILMER À PLUSIEURS CAMÉRAS » — ✅ commité (`1caf7b03f`), non poussé — rien à relancer — 🔚 un essai avec un vrai poste

**Demande de Fabien** : *« les 2, LSL et RTMaps »* ; s'assurer que la synchronisation tient sans surcharger ; plusieurs caméras sur un boîtier Blackmagic avec un
montage projeté en direct. Détail, mesures et recommandations : `ROADMAP §32.8`.
- ✅ **Deux branchements** à copier sur le poste à côté de `relay.py` : `wama_data/relay_rtmaps.py` et `wama_data/relay_lsl.py`. Les instants de la source ne sont
  jamais touchés. 12 tests (57 dans `wama_data.tests_live`), 19 contre-épreuves, toutes rouges.
- ⚠ **Aucun essai réel** : la licence RTMaps de cette machine est échue (Fabien regarde pour un runtime), `pylsl` n'est installé nulle part. RTMaps : joué dans
  son vrai paquet Python, moteur simulé ; LSL : contre une doublure écrite d'après sa source. Pas de relecture à neuf de ces deux fichiers.
- **Études, rien de construit** : tenir la synchronisation dans la durée (corriger le placement, jamais les instants) ; plusieurs caméras et régie en direct
  (le direct écrit une liste de coupes, chaque caméra reste entière).
- ✅ Dérive d'horloge et mode régie décidés le 2026-12-30, le relais se télécharge sur « Formats de données » ; ⏳ `decision:regie-boitier` ; et ce que
  laissait le palier du matin (vrai poste, registre des appareils, dossier distant, `.xdf`, Data Analyzer, juger `recorder_01`).

## §PALIER — 2026-12-29 (après-midi), « LEVER LA PROTECTION D'UN AUTRE ; AUCUN SON À UN MOTEUR DISTANT QUAND LE COMPTE MASQUE SES DONNÉES » — ✅ commité, non poussé, migration `common/0090` appliquée — ✅ relancé et joué le 29/12 au soir — 🔚 session neuve : le domaine AUDIO de l'Anonymizer (`ROADMAP §16.4bis`, « Domaine AUDIO »)

- ✅ **La Protection jouée en service** : `common.card_protection` vert le 29/12 à 14:39.
- ✅ **Lever la protection posée par un autre** (décision de Fabien ; règles et limites : `ROADMAP §16.4bis`) : on la demande à qui la
  tient ; si son compte n'existe plus, un administrateur décide. `services/protection_requests.py`, outil `request_protection_lift`.
- ✅ **Un fichier entier (image, son) ne part que vers un hébergement réglé sur « envoyer tel quel »** : règle de l'OCR étendue à tout
  moteur distant, tirage automatique écarté en un seul lieu. Rien ne change pour un compte aux réglages par défaut.
- **Réponse à la question de Fabien** : la propriété se transfère quand on supprime un ÉLÉMENT partagé, pas quand on supprime un COMPTE,
  où tout part encore d'un coup (`WAMA_COLLABORATION`, « Le compte SUPPRIMÉ »). Chantier à part, déjà prévu.
- **Preuves** : 116 modules de tests joués avant la fusion ; 17 rouges, tous rejoués et rouges sans ce travail ; 19 contre-épreuves rouges.
- ✅ **Joués sur serveur d'essai** : `common.protection_request` 11/11 (deux comptes ; contre-épreuve rouge) et `common.card_protection`
  13/13. ✅ Rejoués en service le 29/12 à 18:25, 11/11 et 13/13.
- **Relu à neuf** : aucun blocage ; sept écarts corrigés ensuite (demandes sans objet fermées, cloches des autres administrateurs, écoute
  de l'assistant ramenée au tirage commun, renvoi sans issue vers le classeur d'un autre, trois phrases périmées). Une seconde
  relecture, sur ces corrections, en a trouvé trois de plus (demandes qui restaient ouvertes par d'autres chemins, demandeur non prévenu,
  balayage dans la transaction du geste) : corrigées. Une troisième a
  trouvé un message faux, un balayage qu'une demande illisible arrêtait et un projet protégé laissé sans personne : corrigés, gardés par
  des tests. ⚠ Ce dernier commit n'est pas relu à neuf.
- ✅ **Les deux choix confirmés par Fabien le soir même** (`ROADMAP §16.4bis`). ⏳ **Supprimer un COMPTE avec des choix** : vérifié, rien
  n'est construit ; demande et contenu de l'écran dans `ROADMAP §29`. En attendant, désactiver un compte plutôt que le supprimer.
- **Rouges à d'autres** (sur `8cc57aea0`, dans un arbre à part) : `tests_tool_api_coverage` ×4, `tests_volet` ×3, `tests_process_pipeline`
  (manifestes `converter`, `imager`), `tests_tool_effects`, `tests_surfaces.TrackLanesTest`, `tests_display_format`, `tests_poller_js`,
  `tests_manifest_proposals`, `tests_account_tier`, `tests_touch`, `tests_account_pages`, un chacun.

## §PALIER — 2026-12-29 (fin d'après-midi), « LA PROPRIÉTÉ D'UN PROJET SE TRANSFÈRE, UN ADMINISTRATEUR LE DÉBLOQUE, L'EXPLORATEUR OUVRE LES APPS » — ✅ commité, non poussé, sans migration, relancé et joué en service — 🔚 session neuve = portage des pages (`journal/2026-12.md §REPRISE 2026-12-26 « BRIQUES UI »`)

**Accord de Fabien** : *« ok pour les trois, déroule et vérifies ce qu'il y a à vérifier »*. Domiciles : `WAMA_COLLABORATION §4.9`, `WAMA_VOLETS §3-ter` ;
les deux décisions du matin y sont refermées.
- ✅ **« Transférer la propriété… »** vers un membre, avec son accord ; l'ancien propriétaire reste « Responsable ». Outil `transfer_project`.
- ✅ **Page « Projets »** du menu Admin : un administrateur ouvre la fiche d'un projet et débloque membres, rôles et propriété, sans le contenu ;
  chaque geste écrit et dit au propriétaire. Il ne s'ajoute pas lui-même. Outil `read_project`.
- ✅ **Explorateur** : chaque ligne d'« Applications » a son bouton « ouvrir », et la liste des domaines quand il y en a plusieurs.
- ✅ **Trouvé en route, corrigé** : la fenêtre de confirmation commune (`WamaApp.ask`) ignorait une réponse donnée pendant son apparition (~0,3 s) ; un
  « Confirmer » ainsi retenu survivait à l'« Annuler » d'après.
- **Vérifié en service** : `common.additions`, `common.binders`, `media_library.explorer`, rejoués verts après la relance de 18:00 ; page de correction du Transcriber à 1500, 1000, 760
  et 420 px : rien ne sort de l'écran, « À revoir » mène au segment suivant.
- **Relu à neuf** : douze écarts, tous confrontés au code ; neuf corrigés. Gardés : les échéances de nuit d'un projet passent avant celles des cards sans
  être isolées (aucun déclencheur connu) ; un administrateur déjà responsable d'un projet n'y lit pas le bandeau « comme administrateur », bien que sa
  proposition de propriété s'écrive « Administration » ; un propriétaire au compte fermé reste « Responsable » après le transfert. ✅ Relu à neuf le soir même : `§CLÔTURE` ci-dessous.

## §PALIER — 2026-12-29 (17:41), « VALIDER CHANGE LA VERSION D’UNE LIBRAIRIE À PART — suite de la route de Cohere » — ✅ commité — 🔚 relancer WAMA, valider `transformers` et `huggingface_hub`, puis suivre la route de Cohere

- Vu par Fabien : deux des sept propositions « transformers » n'étaient pas validables (la file ne comblait que des vides, ces deux-là changent une
  version). ✅ `f91e6b2ec` : le kind `library` déclare ce qu'une proposition remplace (`ManifestKind.revise`, `INFRA_WSL_VS_WINDOWS`). Mesuré sur les
  deux vraies propositions, en lecture seule : plus aucune divergence, une valeur remplacée chacune ; geste joué au navigateur.
- ✅ La coupe `USE_HUB_KERNELS` suit le mécanisme existant (levier C de `hf_weights`) ; il manquait le service de voix, qui ne charge pas les réglages.
- Rouges vus, sans lien avec ces fichiers : `tests_tool_api_coverage` ×3 (budget des routes 94 contre 95 ; `add_to_avatarizer`),
  `tests_mecanismes_scan.OneFileOneOwnerTest` (`tests_result_evaluation.py`, `tests_text_proposals.py`, deux propriétaires chacun),
  `tests_manifest_library.EveryImportedLibraryIsSeededTest` (`pylsl`, `relay`, `rtmaps`).

## §CLÔTURE — 2026-12-29 (18:30), « PROTECTION : LES GESTES JOUÉS EN SERVICE, LA SESSION SE FERME » — ✅ commité, servi, non poussé — 🔚 session neuve : le domaine AUDIO de l'Anonymizer (`ROADMAP §16.4bis`, « Domaine AUDIO »)

- ✅ **Joués contre WAMA relancé** (17:59) : `common.protection_request` 11/11, `common.card_protection` 13/13 ; aucune protection ni
  demande d'essai laissée en base.
- 🔚 **Deux sessions neuves, dans cet ordre** : 1. masquer les données personnelles d'un SON (`ROADMAP §16.4bis`) ; 2. les choix à la
  suppression d'un COMPTE — ✅ fait le soir même (`§PALIER` de 20:30, plus bas) : reste la première.
- 🔚 *(repris du journal du 27/12)* au portage des apps, les menus encore écrits à la main (blocs « UN MENU SANS SA LISTE GARDE LA
  VALEUR ENREGISTRÉE » et « CHAQUE RÉGLAGE À SA CARD »).
- ✅ *(soldées le soir même, `§PALIER` de 20:30)* Limites de cette session : `df37d2b36` n'est pas relu à neuf (cas de bord, gardés par des tests éprouvés) ; le menu des modèles
  propose encore à la main un moteur distant que le profil refuse, et le refus se dit au lancement ; un fichier introuvable vu une
  fois à un premier passage du geste, jamais reproduit.
- **Contrôles attendus** : `check_docs` 0 cassée sur 5 667 ; `check_skills` 0 défaut franc ; `tests_protection` et
  `tests_identifier_language` 135 OK, `tests_notifications` et `tests_docs_catalog` 107 OK ; outils de l'assistant 239, arguments 868.
  Les rouges d'autres sessions sont nommés au palier « LEVER LA PROTECTION D'UN AUTRE » ci-dessus.

## §PALIER — 2026-12-29 (soir), « UNE SEULE RECHERCHE PARTOUT, TRADUITE ; LA RECHERCHE DANS LES MENUS ; L'APERÇU RAPIDE DANS LA CARD » — ✅ commité, relancé et joué en service (`common.nav_search` 18/18), relu à neuf — 🔴 relancer WAMA pour les corrections de la relecture (web, workers, Discord, MCP) — 🔚 session neuve : reprendre Virtualib (`ROADMAP §17ter.1`)

**Demande de Fabien** : brancher toutes les recherches sur la traduction, un seul moteur commun, chercher une page depuis les menus Applications et Profil,
un aperçu dans la card de la médiathèque. Règle, briques et exceptions : `WAMA_VOLETS §10`.
- ✅ **Virtualib vérifiée en service** : ouverte à l'administrateur, masquée aux autres ; « bench » trouve, « banc » non, d'où la traduction.
- ✅ **Moteur commun** (`search_terms.py` et `wama-search.js`), huit recherches écrites à part ramenées à lui (R332).
- ✅ **Deux menus gardés, chaque réponse dit le sien** (décision de Fabien, même soir) : le menu ouvert d'abord, puis « Ailleurs dans WAMA ».
- ✅ **Tirage du traducteur** : il prenait bien un modèle distant souverain par paire de langues, mais la vitesse n'y entrait pas pour le compte
  d'administration, et la recherche ne disait pas sa langue. Corrigé et appliqué ; mesures et ce qui reste : `WAMA_QUALITE` (« la VITESSE non »).
- ✅ **Un test sauté coupait les suivants** : sans Blender installé, `ObjectIsPreparedTest` fermait la connexion (147 erreurs en cascade).
- **Preuves** : 13 tests du moteur, 11 contre-épreuves rouges ; gestes joués sur serveur d'essai : `common.nav_search` 14/14, classeurs et explorateur
  25/25, barre de la médiathèque et aperçu rapide 10/10, banques 5/5, recherche d'une file, `common.nav_sandbox_keyboard` 4/4 (son instrument lisait
  le mauvais sous-menu depuis le 2026-11-12, corrigé).
- ✅ **Relu à neuf le même soir** (deux relecteurs : la recherche et les bancs ; le chantier 3D depuis le 26/12), écarts ouverts un à un et corrigés :
  · *archives 3D, bloquant* : un zip de 300 octets pouvait tenir un worker web 52 s et plus, une ligne sans fin prendre 1,8 Go ; lecture bornée ;
  · *recherche* : une traduction tardive partait avec le mot retapé, puis restait retenue pour lui ; un service muet passait pour « rien à ajouter » ;
    « constructor » arrêtait la recherche ; partages et projets envoyaient des noms de personnes au traducteur ; la complétion d'une personne exigeait
    les accents ;
  · *bancs* : la vitesse apprise d'un modèle pouvait être celle de son jumeau ; une vitesse impossible à prendre effaçait la raison du refus.
  Gardé, non corrigé : `WAMA_VOLETS §10` et `ROADMAP §17ter.1`. ⚠ Ces corrections ne sont pas relues à neuf ; tests et contre-épreuves les couvrent.
- **Rouges à d'autres**, présents avant ce travail : `tests_volet` ×3, `tests_tool_api_coverage` (95 routes contre 94, `add_to_avatarizer`),
  `tests_preview_entry`, `tests_preview_navigation`, `tests_domain_page` (volet montré), `tests_touch`, `tests_account_tier`, `tests_auto_model` (curseur).

## §CLÔTURE — 2026-12-29 (19:30), « BRIQUES UI ET PROJETS : LA RELECTURE À NEUF, LA SESSION SE FERME » — ✅ commité, non poussé ; relancé et vérifié en service à 21:40 — à servir à la prochaine relance : la dernière puce — 🔚 session neuve : le portage des pages en briques

- 🔚 **Session de portage** : lire `journal/2026-12.md`, « REVÉRIFICATION À NEUF, CARTOGRAPHIE DU PORTAGE », puis `WAMA_VOLETS §3-ter`, « CARTOGRAPHIE ».
  Première marche : la clé de disposition par page.
- ✅ **`6ee04c7d2` relu à neuf** : cinq écarts confirmés dans le code et corrigés. Un administrateur déjà membre pouvait prendre le projet pour lui ;
  un geste fait dans l'administration Django n'était dit à personne ; un projet protégé sans propriétaire refusait sans dire qui débloque ; une
  proposition que le serveur refuserait restait offerte ; « Annuler » puis « Confirmer » pendant la fermeture faisait partir le geste.
  L'héritier apprend aussi qu'une proposition tombe (écart gardé jusque-là).
- **Preuves** : `tests_binders` et `tests_access_requests` 159 OK, `wama.filemanager` 107 OK ; onze contre-épreuves rouges ; `common.additions` vert en
  service (le Python d'avant, le script neuf). `check_docs` 0 cassée sur 5 667, `check_skills` 0 défaut franc, budgets d'identifiants tenus.
- ⚠ **Gardé** : les échéances de nuit des projets passent avant celles des cards sans être isolées ; un administrateur déjà responsable ne lit pas le
  bandeau « comme administrateur » ; un propriétaire au compte fermé reste « Responsable » ; une offre devenue caduque parce que le projet est
  protégé montre « Accepter » jusqu'à la nuit, le serveur disant pourquoi il refuse ; Échap pendant l'apparition de la fenêtre (~0,3 s)
  reste sans effet.
- **Ouvert, à Fabien** : `decision:menu-affichage-suite` (`WAMA_VOLETS`) ; le menu unique ou double et sa présentation en 3D sont discutés dans la
  session « WAMA, client MCP et Blender ».
- **Rouges d'autres sessions** : `tests_tool_api_coverage` ×3 (budget des routes, 94 contre 95, ×2 ; `add_to_avatarizer`),
  `test_the_substrate_imports_no_world_for_its_tools`, `test_the_platform_section_keeps_its_pages` (« Formats de données »). Six blocs de doc générée et
  90 manifestes sont à régénérer : aucun ne vient de cette session, ils attendent les fichiers non commités des autres.
- ✅ **Dernière vérification (21:30 → 22:00, WAMA relancé)** — en service : `common.additions` vert, et onze vérifications par de vraies requêtes
  (refus à l'administrateur, formulaire Django, proposition close, projet protégé sans propriétaire). `f4f2859b1` relu à neuf : aucun écart de
  droits, quatre d'avis, corrigés (`projects._end_offers`, `note_administration`) : la personne nommée propriétaire par le formulaire Django
  lisait « rien ne change pour vous » ; qui avait fait la proposition n'apprenait pas qu'elle tombait, et l'histoire ne l'écrivait pas ; un
  responsable désigné, seul à répondre du projet, était remplacé sans l'apprendre ; un projet supprimé n'était pas dit à l'héritier. 201 tests OK
  (projets, demandes d'accès, compte supprimé), six contre-épreuves rouges. Pas relu à neuf : des avis seulement, aucun droit.
  ⚠ Le formulaire Django laisse un administrateur se nommer lui-même : voie de secours, écrite et dite (`WAMA_COLLABORATION §4.9`).
  ⚠ `OwnVersionAcrossTheFleetTest` rouge une fois à 21:38, machine chargée, message perdu (série coupée) ; vert aux deux séries suivantes.

## §PALIER — 2026-12-29 (20:30), « SUPPRIMER UN COMPTE AVEC DES CHOIX ; LES RESTES DE LA PROTECTION » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web, workers, beat), puis jouer `accounts.closure.ui` en service — 🔚 session neuve : le domaine AUDIO de l'Anonymizer (`ROADMAP §16.4bis`, « Domaine AUDIO »)

- ✅ **Le compte supprimé** : règle, choix et limites en `WAMA_COLLABORATION §4.8`, « Le compte SUPPRIMÉ ». Rien n'est réinventé : la cession, le
  retrait et le transfert d'un élément, ceux de la purge. Mécanisme `account_closure`.
- ✅ **Trouvé en route, corrigé** : l'héritier d'un élément PROTÉGÉ ne pouvait jamais accepter la reprise ; un transfert qui échouait en fin de
  course laissait la card sans son fichier (déplacé, jamais remis) ; l'administration de Django supprimait un compte par cascade.
- ✅ **Les trois limites de la clôture de 18:30** : `df37d2b36` relu à neuf et corrigé ; un moteur distant refusé par le compte est grisé dans le
  menu des modèles ; le « fichier introuvable » est le visage 3D de l'assistant (`vendors/avatars/`, non versionné), absent d'un serveur
  d'essai — WAMA en service le sert.
- **Preuves** : 42 tests de la suppression, chaque garde rouge quand on casse ce qu'elle surveille ; partage, protection, retrait, fichiers et
  pipelines rejoués verts ; geste `accounts.closure.ui` joué sur un serveur d'essai, sa contre-épreuve rouge.
- ⚠ **Pas relu à neuf** : les corrections du second relecteur (effacement RGPD déjà demandé, retour des fichiers, une transaction par card).
- **Rouges d'avant, rejoués identiques sur l'arbre principal** : `tests_pipeline_provenance` ×2 (`fake_launch(warnings=)`, 404 contre 403),
  `EveryAppPipelineTest` (corpus d'imager et de converter), `NoDecisionReadsADjangoFlagTest` (`draw_snapshot.py:265`), `tests_limits` ×4,
  `AccessKindTests` et `PreregisterTests` (un compte et une règle laissés dans la base de test), `OneFileOneOwnerTest`, `tests_tool_api_coverage` ×4,
  `CurseurDeQualiteTest` (la jumelle locale `reader_01` a soldé son écart : à retirer de `SLIDER_GAPS`).

## §PALIER — 2026-12-29 (nuit), « CE QUE LAISSE UN COMPTE SUPPRIMÉ, ET CE QUI ENTRE DANS WAMA » — ✅ relancé et joué en service le 2026-12-30 (`accounts.closure.ui`, `common.scene.entries.ui`)

- **Supprimer un compte propose d'abord de faire EXAMINER** ce qui n'était pas partagé : un administrateur ou un responsable de son
  unité le reçoit dans un classeur et décide. Discussions seulement si on le demande, souvenirs jamais, apps du bac à sable à un autre
  développeur ou aux administrateurs. Domicile : `WAMA_COLLABORATION §4.8`, « Le compte SUPPRIMÉ ».
- **« Ce qui entre dans WAMA »**, le schéma 3D des familles d'éléments (niveaux de partage, protection, manques), jumeau de celui des
  droits : bouton « Partage 3D » de chaque page de registre, et la présentation. Domicile : `WAMA_SCENES_3D §1`, avec la doctrine
  « constellation = l'intérieur d'un registre, graphe 3D = le niveau méta » et la liste des manques qu'il montre.
- Le plan d'une suppression a changé de clé de réglage : aucune n'était en cours sur la base réelle (mesuré le 29/12 au soir).
- Preuves : 60 tests de suppression, 21 de scènes, voisins verts ; 34 contre-épreuves rouges ; deux relectures à neuf (la seconde sur les
  corrections de la première ; les corrections de la seconde ne sont pas relues à neuf).
- Rouges vus en route, identiques sans ces lignes : `tests_volet` ×3 (volet des langues, touche écrite dans `brick-segment-list.js`,
  page sans section), `tests_account_pages` (« Formats de données » absent du menu), `tests_doc_plans` (`docs/dev/registres.md` sans la
  page `/data/formats/`), `tests_tool_api_coverage` ×4.

## §PALIER — 2026-12-30 (nuit), « LE CADRAGE AU MODELER » — ✅ écrit et vérifié — 🔚 après la relance : une vraie photo de plus par type d'objet

- **Cadrage de TripoSR** : 0,70 au lieu de 0,85, mesuré sur cinq objets de forme connue sous deux angles, et réglable au Modeler (« Place de l'objet
  dans le cadre », vide = valeur du modèle). Finesse 512 mesurée sans gain : 256 reste. Domicile : `ROADMAP §17ter.1`, avec les tableaux.
- **Les réglages du Modeler suivent enfin le modèle choisi** : aucun ne le faisait, la liaison commune exigeait une source que le Modeler n'a pas
  (`INPUT_MODEL_MATCHING §7`). Vu à l'écran sur un serveur à part, compte de test : 0,70 affiché, réglé, rendu au modèle, grisé sous MakeHuman.
- **UniRig, AutoRemesher, MapAnything** : aucun ne se branche d'un clic ; ce qui manque à chacun, et l'ordre conseillé, au même endroit.
  Une question y est posée à Fabien (refaire le maillage par le Blender en place).
- La jumelle `modeler_01` a sa colonne facultative (migration `0004`, locale) ; TRELLIS.2, Pixal3D et Direct3D-V3 attendaient l'accord de Meta sur DINOv3 (✅ reçu et les deux premiers installés le 2026-12-30).
## §PALIER — 2026-12-30 (nuit), « CE QUI MANQUE VRAIMENT DANS CE QUI ENTRE DANS WAMA ; UNE PAGE PAR REGISTRE » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web) — 🔚 session neuve : choisir dans la liste du `ROADMAP §29`, « Relevé du 2026-12-30 »

- **Joués en service** le 30/12 à 00:03 : `common.scene.entries.ui` et `accounts.closure.ui`, verts.
- **La liste des manques annoncée le 29 était en partie fausse** (Fabien : *« tu n'as pas confronté la doc au code »*) : les apps du bac à
  sable ont leurs auteurs, les pipelines du Studio se partagent, un modèle ne se protège pas par décision. Chaque ligne a été rouverte
  dans le code, puis relue à neuf ; treize manques réels, six décisions, quatre questions et deux points à mesurer sont au `ROADMAP §29`. Les lignes périmées
  de quatre docs sont corrigées sur place.
- **Le schéma 3D ne confond plus** un manque, une décision et un niveau prévu : les registres les déclarent (`missing`, `decided`,
  `planned_levels`), un registre à porter qui ne dit pas ce qui lui manque est refusé.
- **Quatre registres ont leur page** : nœuds de pipeline, outils de l'assistant, pistes de marques, mesures internes — une vue, un gabarit
  (`common/services/registry_pages.py`). L'assistant donne l'adresse de la page de chaque registre (`list_registries`).
- **Les mesures internes se lisent en 1,4 s au lieu de 7,2** (130 requêtes au lieu de 1 321, contenu identique à l'octet) : la page les relit
  à chaque affichage.
- **Preuves** : un millier de tests du périmètre, seize contre-épreuves rouges, les quatre pages exercées dans un navigateur (filtres, tri, volet). Une
  relecture à neuf : cinq écarts, corrigés ; ces corrections-là ne sont pas relues à neuf.
- **Restes de la session, hors de cette liste** :
  - ✅ les trois choix de la revue d'un compte supprimé, tranchés par Fabien le 2026-12-30 (`7bdf34fd0`) ;
  - ✅ 2026-12-30 (`utils/tool_declarations.reserved_to`) — les outils de l'assistant réservés aux administrateurs se refusaient à l'appel, mais restent annoncés à tous (assistant, MCP, API, page) :
    `accessible_tools` ne filtre que par app, aucun outil ne déclare son niveau ;
  - ✅ 2026-12-30 (tous gardés, un inconnu est dit) — `run_nightly_tests` ne gardait que le DERNIER `--id` quand on en donne plusieurs, sans le dire ;
  - ✅ 2026-12-30, doute levé par la mesure (un seul fil concerné, d'un salon privé) — d'anciens fils d'un salon partagé, écrits avant la marque « partagé », pourraient se lire comme privés ;
  - 🔚 le domaine AUDIO de l'Anonymizer (`ROADMAP §16.4bis`) attend toujours sa session.
- **Rouge d'avant, rejoué identique sur l'arbre principal** : `tests_ui_bricks_page.PageBrickTest` (`queue_front` trouvé dans un
  commentaire). Deux tests d'`EveryCreatorTakesAnAddressTest` ne rougissent que dans un arbre sans apps du bac à sable.

## §PALIER — 2026-12-30, « LSL ET RTMAPS RELUS À NEUF DEUX FOIS, LA DÉRIVE CORRIGÉE D'OFFICE, L'EDITOR AU CONCILE » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web + workers) — 🔚 `decision:editor-perimetre`, puis un essai avec un vrai poste

**Demande de Fabien** : *« J'ai des doutes concernant LSL et RTMaps »* ; *« D'accord pour la correction automatique »* ; l'avis du concile sur l'Editor, le montage et
le Composer. Domicile : `ROADMAP §32.8` (relais, synchronisation) et `§34.2 bis` (Editor, faits confrontés au code, avis du concile, recommandation).
- **Les doutes étaient fondés** : un émetteur LSL redémarré déplaçait toute la prise d'avant, un texte mal codé arrêtait l'écoute de tous les flux. Deux relectures à
  neuf ; la seconde a trouvé un défaut grave dans la correction de dérive elle-même (une horloge remise à l'heure réseau coupé). Tout est corrigé et gardé.
- **La dérive se corrige au ▶**, et la card le dit (pastille « N remarque(s) »). Les fichiers du poste se téléchargent sur « Formats de données ».
- **Réemploi** : le lecteur `.wlive` porte le nom de son format (`sources/wlive.py` ; `GardeFouG1Test` était rouge depuis `75e337fe5`), et un seul compte des échantillons
  perdus sert aux `.rec` et au direct (`core/numbering.py`).
- **Preuves** : 1 454 tests du périmètre et des gardes transverses, 41 contre-épreuves rouges, 80 000 horloges simulées. ⚠ Les corrections de la seconde relecture ne sont pas
  relues à neuf ; la page « Formats de données » n'a pas été vue servie ; aucun vrai poste, aucun vrai flux.
- ✅ Tranché le soir même (§PALIER de la nuit) : le jeton du poste, `pyxdf`, le journal du poste, le registre des appareils. Restent `decision:regie-boitier` (pas encore de boîtier), le dossier
  distant, le Data Analyzer, le repère éclair + bip, et juger `recorder_01` puis le promouvoir.

## §PALIER — 2026-12-30, « CAM ANALYZER : LA CAMPAGNE RELUE À NEUF, QUATRE SESSIONS DE TRAVAIL RETIRÉES » — ✅ commité, non poussé — 🔴 relancer WAMA (web, workers) — 🔚 Fabien choisit entre l'originale et la copie

- ✅ **Quatre sessions retirées** (accord de Fabien), leur cas de contrôle sorti d'abord en test ; vidéos intactes, sessions gardées inchangées. Restent l'originale
  `4da52df3`, la copie `bb74ef6f`, la sauvegarde `3c76d784`, et `f62586ec`. ⏳ Les profils 2, 3, 6 et 7 n'ont plus de session : non retirés, Fabien n'a pas été interrogé.
- ✅ **Relecture à neuf de `518e9437c`** : la vidéo annotée d'une copie ne réécrit plus celle de l'originale ; « Cap visuel » marche sur une session neuve ; une copie a ses
  vidéos anonymisées et ses tableaux ; les règles de la campagne corrigées, et un témoin joué. **Aucune des 51 décisions ne change.** Les deux rapports sont régénérés.
- **Preuves** : 514 tests du Cam Analyzer verts, 14 contre-épreuves rouges, base rejouée à l'identique. Gardes transverses : 4 erreurs dans `tests_media_tests_hygiene`, étrangères
  (un compte `wama_nightly_test` resté dans la base de test partagée depuis le 27/12). ⚠ Rien vérifié au navigateur ; les corrections ne sont pas relues à neuf.
- ⏳ Restes : `CAM_ANALYZER_CHAINE_TRAITEMENT`, « Relecture à neuf du 2026-12-30 » ; leviers essayés le soir même (palier du 2026-12-30, soir).

## §PALIER — 2026-12-30 (nuit), « PORTAGE DES PAGES EN BRIQUES UI, ÉTAPE ① » — ✅ commité, non poussé, sans migration, sans effet visible — 🔴 relancer WAMA (web + workers) — 🔚 étape ② : la grille d'un catalogue en pièce commune sur les autres pages, puis la marque (`WAMA_VOLETS §3-ter`, « CARTOGRAPHIE »)

- **Une clé de disposition PAR PAGE** (`volet.page_key_of`) : trente pages de `/common/` en partageaient une. Les apps, le Studio, le
  Lab et l'accueil gardent la leur ; l'ancienne clé partagée n'est pas relue (décision de Fabien), et aucune disposition n'était gardée dessous.
- **La brique mère « Zone centrale » contient ce que la PAGE déclare** (`volet.centre_kinds`) : la file pour une app, `centre=` pour une
  entrée du menu (« Mon RAG »), rien pour une autre. Chaque page du menu, ouverte, ne marque que ce qu'elle déclare.
- **Deux briques inscrites** : `catalog_header`, `catalog_grid` (pièce `common/_catalog_grid.html`, Backends la première). Pas encore marquées.
- **L'assistant** désigne une page par la clé qu'il lui connaît (`journal`, `licenses`, `scene:licenses`) ; un nom sans page est refusé.
- **Les six rouges de la reprise, soldés** : les menus de l'en-tête passent par le clavier commun, trois gardes en retard corrigées ; la page
  Langues l'était par `59cbc59d4`. La touche écrite à la main de `brick-segment-list.js` (`49d4700ff`) en cachait d'autres dans
  `wama-timeline.js` : retirées, l'infobulle lit le registre, et les boutons copier / coller d'une piste y ont leur cible.
- **Preuves** : photo de 67 pages avant/après (apps, pages d'édition et cards identiques) ; neuf contre-épreuves rouges ; au navigateur
  `common.panel_layout` 33/33, `common.centre_layout` 64/64, `common.page_controls` 43/43. ⚠ Ce dernier rougit de cinq gestes dans un worktree
  sans `media/` : « Mes fichiers » y est vide, donc sans flèche. Des fichiers témoins pour le compte de test suffisent.
- **Vus en route, identiques sur le code d'avant, NON corrigés** :
  - ✅ (soldé à l'étape ②, le 30/12 : deux visées du scénario, aucune faute des pages ; 87/87 et 75/75)
    `check_page_layout` ne se joue que sur les pages d'app ; joué sur « Mon RAG » (86/87) et le journal (74/75), il montre deux défauts :
    imbriquer l'assistant sous « Détail de l'élément » n'est pas dit comme fait, et un volet épinglé n'est pas à son bord au rechargement.
    À régler avec l'étape ②, dont c'est le scénario ;
  - ✅ (soldé à l'étape ②) `tests_catalog_heading` : le titre « Outils de l'assistant » est comparé sans son apostrophe échappée (la garde, pas la page) ;
  - ⏳ le scénario de la zone de temps (`check_preview_time_zone`) est en retard sur elle : il n'attend pas les boutons « avant » / « après »,
    et `TimeZoneScenarioTest` relève une forme de piste que le serveur ne rend plus à l'identique (`bars`, `shade_by`) ;
  - ⏳ `tests_domain_page` : des instruments de `ui_smoke.py` lisent les cards hors du volet montré.

## §PALIER — 2026-12-30 (nuit), « DEUX VERSIONS CÔTE À CÔTE ; WAMA NE DÉGRADE PLUS PARAKEET » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web + workers) — 🔚 « Valider » le manifeste de Nemotron 3.5 ASR, puis son backend et celui de Parakeet Ultra

- **Page de correction** : une seconde liste de segments, sur la source au choix, à côté de la première ; « Tout
  accepter » laisse de côté les mots des autres versions et se choisit par type (`TRANSCRIBER_CORRECTION §9.2`).
- **Longueur des passages** : Parakeet passe de 30 à 10 s avec 0,25 s de silence autour (réunions : 86,1 → 36,1 %),
  LinTO de 30 à 10 s (43,6 → 42,1 %) — chiffres corrigés le 30/12, les premiers étaient faux ; Canary, Qwen et Fluid Speech gardent la leur (`WAMA_QUALITE §9bis`).
  ⏳ Leurs notes d'avant sont à rejouer : le tirage « auto » les lit encore.
- **TranslateGemma** retiré des manifestes du Transcriber, du Reader et du Composer (accord de Fabien).
- **Route des modèles** : un Hub muet en fin d'installation ne laisse plus un modèle sans tâche (`PROSPECTION_PIPELINE`).
- ⏳ Suite demandée le 29/12 : l'étape « Traduction » du Transcriber (`ROADMAP`, Phase 4) ; les idées de Murmure à
  compléter sur l'existant (`WAMA_QUALITE`, « Murmure cartographié ») : lots de morceaux, recouvrement, vocabulaire de
  l'utilisateur, direct, nettoyage hors verbatim.
- Preuves : page de correction au navigateur, 15 groupes de gestes sur 15 ; Parakeet rejoué par le chemin réel avec ses valeurs
  déclarées. ⏳ Deux tests rouges ANTÉRIEURS : `tests_volet` (une touche écrite à la main dans `wama-timeline.js`) et
  `tests_manifest_losses` (la citation d'un modèle désinstallé).

## §CLÔTURE — 2026-12-30 (09:27), « COHERE ÉPROUVÉ, 249 TRANSCRIPTIONS RENOTÉES, UNE ATTENTE N'EST PLUS UN ÉCHEC » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web, workers) ET le service « transformers » — 🔚 refaire les cards de Parakeet et LinTO, avec l'accord de Fabien

- ✅ Cohere Transcribe 2.0 mesuré sur ses 19 enregistrements, sans échec : au niveau des meilleurs sur les audios de plusieurs langues (7,7 %),
  premier sur les réunions (35,6 %) ; faible quand passe une langue qu'il n'a pas (russe). Tableau : `WAMA_QUALITE §10.14` point 8.
- ✅ Les 249 transcriptions bilingues refaites entre 0 h 05 et 8 h 42, aucun échec : six moteurs sur neuf divisent leur erreur par 3 à 7.
  Tableau et trois exceptions : `TRANSCRIBER_CORRECTION §5quater`.
- ✅ `2dd1057c2`, `3012729b5`, `67ebb88ab` : attentes du squelette dans toutes les apps, langues et modes d'écriture, pause des tests de nuit,
  reprise des mesures quand un moteur vient d'être servi. Trois relectures à neuf ; les corrections de la troisième (dans `67ebb88ab`) n'ont pas
  été relues à neuf. ⚠ Le service « transformers » garde le squelette d'avant : non relancé, une card du Transcriber y échouerait (`named`).
- ⚠ Cette session a mis les tests de nuit en pause de 4 h 58 à 5 h 58 en réalignant sa copie de travail ; corrigé (`nightly_plan._commit_moment`).
- ⏳ Décisions : `decision:cohere-borne-de-duree`, `decision:duree-max-d-une-ecoute-decoupee`, `decision:mesures-taches-sans-ensemble`,
  `decision:assistant-suite-d-une-tache`.
- 🔚 Après la relance, avec accord (écritures en base) : refaire les 38 cards de Parakeet et LinTO (mesurées avant `d8ed94658`) ; réparer les vitesses
  apprises (`ModelRuntimeStat`), faussées par la campagne jouée sur l'ancien code ; compléter la langue des cards dont le moteur ne la dit pas.
- ⏳ Autres restes de cette session : `sample=False` de VibeVoice à mesurer sur huit enregistrements ; `f91e6b2ec`, `5321c9401`, `031607785` non relus
  à neuf ; jumelles `transcriber_01`, `describer_01`, `composer_01`, `imager_01` à régénérer (session des jumelles).
- Nuit du 30/12 (rapport de 9 h 15, 72 résultats, 53 bons) : 19 rouges. À cette session, corrigés : `wama.composer` (porte des voix, 403), la durée
  écrite à la main de `common/vectors/service_client.py`. `wama.transcriber` (`test_real_runs_are_replayed_once…`) : vert rejoué ce matin, cause non
  établie. À d'autres sessions, causes lues :
  - `wama.accounts` : les 7 mêmes que le 29/12 ; `wama.synthesizer` : `test_the_panel_saver_reads_generated_fields_too` (la phrase cherchée a quitté
    `WamaInspector`), `test_the_declared_names_are_the_ones_the_libraries_read` (cause non lue) ; `converter.object3d` : résultat pas dessiné dans la card ;
  - durées écrites à la main : `nightly_plan.py` (`8b7904fed`), `assistant_engine`, `calendar`, `dev_tools`, `pending_actions`, `wama-app-base.js`,
    `wama-live-sources.js` ; boucles `setInterval` : `wama-live-sources.js`, `wama-processes.js` ;
  - `corpus.system_manifest` lit la base dans un test qui n'en a pas (`4541a4671`) ; `fidelity` sans `stales` ; `negative_prompt` en double (imager) ;
    `backends.html` sans conteneur inspecté ; `_cards.html` et `_one_card_switch.html` sans partage ; commentaire de gabarit `shares.html:103` (`b46ed5168`) ;
  - corpus de manifestes (90) et six blocs `doc_facts` périmés ; 262 avis de sécurité neufs ; médias 31 absents, 11 égarés ; une attribution
    (`148a57628`) sur la seule branche distante `claude/nifty-darwin-qfkqog`, dont la suppression revient à Fabien.
- Contrôles attendus : `check_docs` 0 cassée, 0 périmée ; `check_redundancy` 269, aucune dans les fichiers de la session ; 223 tests verts sur l'arbre
  principal (Transcriber : pipeline, évaluation, langues ; commun : glu, nuit, mesures).

## §PASSATION — 2026-12-30 (10:18), « ÉVALUATIONS, COHERE, QUALITÉ DE TRANSCRIPTION » → session « Lots d'évaluation du Transcriber » — 🔚 relance de WAMA et du service « transformers », puis les 38 cards de Parakeet et LinTO, avec l'accord de Fabien

Demande de Fabien : une seule session sur le Transcriber, ses modèles et sa qualité ; celle des évaluations et de Cohere est close. Ce qui a été fait :
`§CLÔTURE — 2026-12-30`, « COHERE ÉPROUVÉ ». Ce qui passe à l'autre session :

1. **Après la relance** (web, workers ET service « transformers » : sans lui, une card du Transcriber y échoue sur `named`), écritures en base, accord
   DEMANDÉ à Fabien et pas encore donné :
   - refaire les cards de Parakeet (15) et de LinTO (23), mesurées avant `d8ed94658` : cards SUCCESS du compte `wama_evaluation`, audios FLEURS-CS, par
     `tool_api.start_transcriber` ; celles des réunions SUMM-RE aussi (Parakeet y est à 86,9 %) ;
   - réparer les vitesses apprises (`ModelRuntimeStat`) des moteurs locaux, faussées par la campagne jouée sur l'ancien code ; valeurs d'avant dans
     la sauvegarde de la base de la nuit du 29/12 ;
   - compléter la langue et recalculer la note, sans retranscrire, des cards dont le moteur ne dit pas sa langue (Cohere, FrWhisper, Kyutai, VibeVoice).
2. **Décisions de Fabien, posées, sans réponse** : `decision:cohere-borne-de-duree` (conseil : 5 min au lieu de 30, moteur à revalider),
   `decision:duree-max-d-une-ecoute-decoupee` (conseil : oui), `decision:mesures-taches-sans-ensemble`, `decision:assistant-suite-d-une-tache`.
3. **Restes du moteur de Cohere**, à reprendre si son rôle est relancé : `WAMA_QUALITE §10.14` point 8 (trois points). **Restes de l'écoute** :
   `TRANSCRIBER_CORRECTION §5quater`, « Restes relevés par les relectures » (paroles du Composer réécoutées, écriture au fil de la lecture, barre).
4. **À mesurer** : `sample=False` de VibeVoice sur huit enregistrements. **À relire à neuf** : `67ebb88ab` (ses dernières corrections), `f91e6b2ec`,
   `5321c9401`, `031607785`.
5. **À lire** : la première nuit sur le code relancé (mesures reprises seules, pause des tests sur un vrai commit seulement).

## §CLÔTURE — 2026-12-30 (12:37), « UN COMPTE SUPPRIMÉ S'EXAMINE CARD PAR CARD » — ✅ commité, sans migration, rien de servi avant relance — 🔴 relancer WAMA (web et tous les workers) — 🔚 session neuve : choisir dans la liste du `ROADMAP §29`, « Relevé du 2026-12-30 » (quinze manques)

- **Les quatre pages de registres jouées en service** : mesures internes, nœuds de pipeline, pistes de marques, outils de l'assistant, et le
  schéma « Ce qui entre dans WAMA » — verts.
- **La revue d'un compte supprimé est une page** (demande de Fabien) : une card par élément, à garder (en choisissant qui le verra) ou à
  rejeter, un par un ou en masse, avec l'aperçu et le détail de la file. Rien ne bouge avant une décision ; un responsable de l'unité décide,
  un administrateur a toujours la main et lui seul décide de ce qui est protégé ou encore partagé. Discussions et souvenirs non validés
  compris. L'assistant a les deux mêmes gestes. Règles et limites : `WAMA_COLLABORATION §4.8`, « Le compte SUPPRIMÉ ».
- **Un défaut plus ancien corrigé en route** : un lot partagé que tout le monde avait refusé de reprendre se défaisait la nuit suivante, et ses
  cards étaient reproposées une à une aux mêmes personnes, quel que soit le choix de suppression.
- **Trois décisions de Fabien consignées** : figer agencement et thème d'une app publiée pour ses utilisateurs (`WAMA_VOLETS`), le mode de
  partage d'un pipeline dit ce qu'on peut en faire (`ROADMAP §29`, 14 et 15), la protection et le passage d'une session du Lab à son portage.
- **Preuves** : 79 tests de suppression, environ 850 des domaines voisins, une trentaine de contre-épreuves rouges, le geste de la page joué
  dans un navigateur sur un serveur jetable. Deux relectures à neuf ; les corrections de la seconde (`7bdf34fd0`) ne sont PAS relues à neuf.
- **Reste à jouer après la relance** : `run_nightly_tests --id accounts.closure.ui`.
- **Rouge d'une autre session** : `tests_sharing.BriqueDePartageTest.test_chaque_gabarit_de_card_porte_bien_ce_contrat`, antérieur à ce travail.
- Contrôles : `check_docs` sans référence cassée ; 102 décisions en attente ; 90 manifestes périmés par des chantiers en cours d'autres
  sessions (modèles et apps ; aucun ne vient d'ici), non régénérés.

## §PALIER — 2026-12-30 (après-midi), « PORTAGE DES PAGES EN BRIQUES UI, ÉTAPE ② » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web + workers) — 🔚 étape ③ : les catalogues à plusieurs parties (`WAMA_VOLETS §3-ter`, « CARTOGRAPHIE »)

- **Dix-sept catalogues se rangent** : en-tête, compteurs, présentation, filtre, grille, chacun une brique ; et le formulaire d'ajout (sources,
  serveurs MCP) ou le réglage d'opacité (agencements) là où la page en a un. La marque est dans la pièce commune et suit la déclaration du menu
  (`centre=`) : porter une page de même forme = une ligne. Jamais disposée, une page garde son rendu d'avant.
- **Une partie réservée à certains comptes se déclare** (`centre_access`) : l'assistant proposait le formulaire d'ajout à tous. La
  déclaration se lit pour LE compte (`volet.declaration(page, user)`), donc lire, ranger, retirer et remettre disent la même chose.
- **Relu à neuf deux fois** : la seconde relecture a montré que la première correction laissait des chemins ouverts (retirer, remettre). La correction
  suivante, elle, n'a pas été relue à neuf ; une garde la tient sur toutes les pages déclarées, pour deux comptes.
- **Preuves** : au navigateur, dix-sept catalogues verts (filtre et inspecteur dedans), « Mon RAG » 87/87, journal 75/75, contrôles de page
  43/43 ; contre-épreuves toutes rouges.
- **Vus en route, présents sans ce travail** — ✅ corrigés le soir même (`f6600524e`) :
  - ✅ médiathèque, `media_library.layout` : la brique « classeurs », vide (89 px), prenait une taille fausse quand on tirait son bord avant d'avoir
    disposé la page ;
  - ✅ rouges de tests : `tests_domain_page` (titre, instruments), `tests_process_eta` (describer, imager), `tests_surface_witness` (cinq),
    `tests_page_cost.GroupedAccessDecisionTest` (trois), `tests_touch`, `tests_manifest_losses` (converter), `tests_codegen_lot`,
    `tests_preview_navigation.TimeZoneScenarioTest` ;
  - ⏳ `docs/dev/briques.md` et cinq autres blocs générés sont périmés par le travail en cours d'autres sessions.

## §PALIER — 2026-12-30 (soir), « CAM ANALYZER : LE PLAN DE SOL GARDÉ, QUATRE LEVIERS ESSAYÉS SUR LA COPIE » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web + workers) — ✅ suite livrée le 31/12

- ✅ **« Calculs profondeur » garde le plan de sol** quand ⚑ `stable_ground_calib` est cochée (`d9f9b8f03`). Tant que WAMA n'est pas relancé : ni
  « Calculs profondeur », ni « ▶ Calculs », ni « Tout relancer » sur ces sessions. La passe n'a pas été rejouée sur une session réelle.
- ✅ **Profils d'analyse 6 et 7 supprimés** (copies sans session ; sauvegarde relue dans `backups/db/`). Les profils 2 et 3, réglages de Fabien, sont gardés
  (sa réponse, le 31/12).
- ✅ **Quatre leviers essayés en mémoire sur `bb74ef6f`**, rien d'écrit : le relief du sol gagne (hors chaussée 11,50 → 9,62 %), avec un indicateur contraire
  sur les garés ; la couleur en veto dégrade les relais ; les dimensions ne distinguent pas deux véhicules d'une caméra à l'autre ; pondérer
  par la distance ne change rien. Détail et limites : `CAM_ANALYZER_CHAINE_TRAITEMENT`, « Les leviers sans bascule ».
- ✅ *Traité le 31/12.* **Vu en route** : la caméra de référence qui règle l'inclinaison des autres change pour peu de chose, et tout bouge avec elle (même endroit, levier 2).
- **Preuves** : 152 tests du périmètre et trois contre-épreuves rouges pour le plan de sol ; essai neutre identique à la référence, quatre témoins négatifs pour les
  leviers. Pas de relecture à neuf.

## §PALIER — 2026-12-30 (nuit), « LES INSTANTS DE LA SOURCE NE BOUGENT PLUS, LSL SANS RELAIS, BRANCHER UN APPAREIL, L'EDITOR NAÎT » — ✅ commité, non poussé, 1 migration additive — 🔴 relancer WAMA (web + workers) — 🔚 l'essai avec des webcams, juger `recorder_01` et `editor_01`

- ✅ **Le temps** (`7846a9df9`) : un instant donné par la source n'est jamais modifié. Seul un poste dont l'horloge s'écarte de celle des autres leur est ramené,
  ses instants gardés dans `source_time`. Cela remplace la correction d'office écrite le matin (`dc980b780`).
- ✅ **L'acquisition** (`3516b1d53`) : LSL écouté à l'adresse du PC, sans rien y installer ; le relais s'installe d'un double-clic et montre ses erreurs ; WAMA dit
  où en est chaque poste et le geste suivant ; une clé par poste qui ne sait qu'envoyer ; le registre des périphériques et contrôleurs
  (`/common/devices/`) ; le lecteur `.xdf` ; la compétence de l'assistant. Détail : `ROADMAP §32.8`, « Brancher un appareil ».
- ✅ **L'Editor** (`56b15b9a8`) : un domaine, image et vidéo ; né au bac à sable (`editor_01`) avec le process commun « Montage ». Suite : `ROADMAP §34`.
- **Librairies** : `pylsl` 1.20.1 et `pyxdf` 1.18.0 installées par la route, autorisées par la session (`--allow`) ; le système de Windows n'est pas touché.
- **Preuves** : tests du périmètre et gardes transverses verts, hors les rouges ci-dessous ; onze contre-épreuves rouges, dont trois d'abord vertes (gardes aveugles, corrigées) ; au
  navigateur, sur un serveur isolé : le branchement d'un appareil, sur ordinateur et téléphone, et six des sept gestes de l'Editor ; un vrai montage (vidéo + photo,
  fondu) ; le lanceur joué sous Windows. Pas de relecture à neuf. ⏳ Jamais avec un vrai appareil.
- ⏳ **Vus en route, présents sans ce travail, NON corrigés** : `tests_character_creation` (brouillon `modeler`, réglage `foreground_ratio`), `ApprovalMarkTest`
  (`decide_account_review`), `NoDecisionReadsADjangoFlagTest` (`model_manager/services/draw_snapshot.py:265`),
  `EveryCreatorTakesAnAddressTest.test_an_address_the_card_keeps…`.

## §PALIER — 2026-12-30 (nuit), « PORTAGE DES PAGES EN BRIQUES UI, ÉTAPE ③ » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web + workers) — 🔚 étape ④, les pages uniques

- ✅ **Les défauts relevés à l'étape ② sont corrigés** (`f6600524e`).
- ✅ **Toute page de liste ou de registre a une seule forme** (`289258756`, `596be57bc`, `c569d9561`) : trente-quatre pages sur `common/catalog_page.html`,
  « Mes modèles », « Applications », la médiathèque, « Mon RAG », les souvenirs et le journal compris. Sections, onglets et tableaux sont devenus des facettes ; seule
  la source de la donnée varie. Détail, et ce qui reste propre à une page avec sa raison : `WAMA_VOLETS §3-ter`, étape ③.
- ✅ **Retirés** : R335 (barres, onglets et styles propres à ces pages), R336 (116 déclarations de couleurs, `48445d7f4`).
- ✅ **Trouvés en route et corrigés** : un fichier d'un dossier connecté se range vraiment en médiathèque depuis l'explorateur ; le « + » du titre sur une page d'app ;
  le scénario `common.preview_time_zone`, qui ignorait les deux flèches du montage.
- **Preuves** : 1 099 tests du périmètre et 969 des gardes voisines ; onze contre-épreuves rouges ; au navigateur, sur un serveur isolé, 34 catalogues 285/285, volets 33/33,
  ajouts 22/22. Pas de relecture à neuf. ⏳ À rejouer après la relance : `media_library.thumbnails` (le serveur isolé n'avait pas les médias).
- ⏳ **Rouge sur l'arbre, étranger à ce travail** : `tests_theme.HardCodedColourBudgetTest`, 43 couleurs de `common/backends/vendor/pixal3d/index.html`, fichier hors dépôt d'une
  autre session. ✅ Réglé le même soir par cette autre session : la garde ne lit plus le code tiers des moteurs.

## §PALIER — 2026-12-30 (nuit), « MODELER : TRELLIS.2, PIXAL3D, SQUELETTE, LIEU, MAILLAGE PROPRE » — ✅ commité, non poussé, migration `converter.0023` jouée — 🔴 relancer WAMA (web + workers)

- ✅ **Les modèles débloqués par DINOv3** : TRELLIS.2 et Pixal3D installés par la route, au Modeler et au Studio (`cef7a1200`).
- ✅ **Les manques du tableau** : « Refaire un maillage propre » au Converter (`d1e8294ec`) ; « Donner un squelette » (SkinTokens) et « Photos → lieu 3D » (MapAnything) au Studio.
- ✅ **Trouvés en route et corrigés** : couleurs trop pâles de TripoSR ; mémoire vive jamais rendue après un modèle déchargé, tous moteurs confondus (`9bc3384c8`) ; plusieurs photos
  sur un même port de fonction (`3a065593e`) ; deux défauts de la route des librairies (`78aaf0390`).
- **Preuves** : tests du périmètre et gardes transverses verts ; vingt-cinq contre-épreuves rouges ; Converter et Modeler au navigateur, sur un serveur isolé ; les deux fonctions du
  Studio jouées par leur tâche entière, modèle tiré en « auto », sur une pièce filmée et un renard. Pas de relecture à neuf.
- ⏳ Le banc à trente photos : TripoSR noté (0,156) ; TRELLIS.2 ARRÊTÉ à 8 objets sur 30 par le crash du PC (31/12, 01:44), Pixal3D pas commencé. À reprendre carte libre, sur accord de
  Fabien. Direct3D-V3 : plus tard (Fabien, 31/12). Mesures et limites : `ROADMAP §17ter.1`, « Ajoutés par la route ».
- ✅ **Revérifié après le crash (31/12, 03:30-04:00)** : commits, fichiers, empreintes des 46 fichiers de poids, migrations, jeu du banc, tests du périmètre (167 verts). WAMA relancé sert ce
  code. **Joués EN SERVICE** par les workers, compte de test, tout retiré ensuite : « Image → objet 3D » (TripoSR), « Donner un squelette », « Photos → lieu 3D » avec vingt photos sur
  un même port. ⏳ Pas rejoués en service : TRELLIS.2 et Pixal3D (même charge que celle du crash).
- ⏳ **Rouges sur l'arbre, étrangers à ce travail** : `tests_backend_contract_routing` (trois exemptions LaTeX devenues inutiles) ; les tests de `converter_01`, copie du 3 décembre des
  tests du Converter, jamais régénérée.

## §PALIER — 2026-12-31 (nuit), « EDITOR ET ACQUISITION RELUS À NEUF, MONTAGE REPRIS AILLEURS : L'ÉTUDE » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web + workers)

- ✅ **Relus deux fois à neuf, corrigés** (`b0c186260`, `6c0bee9fc`) : le son reste avec son image dans l'Editor et dans la coupe commune à toutes les apps ; un poste
  n'est plus déplacé par le bruit d'un autre. Détail et ce qui reste à construire : `ROADMAP §34`. Le second commit de corrections n'a pas été relu à neuf.
- ✅ **Étude** : reprendre un montage dans DaVinci Resolve, Shotcut ou Blender, un mixage dans openDAW (`ROADMAP §34.5`) ;
  ✅ les deux questions (montage, mixage) tranchées par Fabien le jour même, Resolve installé depuis : palier suivant.
- **Preuves** : tests du périmètre verts ; dix-neuf contre-épreuves rouges ; une vraie card à trois vidéos, la deuxième masquée, montée juste sur `editor_01` (régénéré).
- ⏳ **Rouges sur l'arbre, étrangers à ce travail** : `EveryAppPipelineTest` (manifestes de l'Imager et du Converter en cours chez d'autres sessions),
  `EveryCreatorTakesAnAddressTest`. `tests_port_fields` laisse le compte `wama_nightly_test` dans la base de test gardée, ce qui fait rougir `tests_media_tests_hygiene` ensuite.
- Le geste `batch_actions`, rouge le 30/12 sur l'Editor et le Recorder, venait du serveur d'essai (cache en mémoire, que le scénario ne partage pas) ; à rejouer en service.

## §PALIER — 2026-12-31 (jour), « SYNCHRONISER DEUX SONS : LE CALCUL ; RESOLVE INSTALLÉ, SON PILOTAGE ESSAYÉ SANS ACTIVATION » — ✅ commité, non poussé, sans migration

- ✅ **Après l'arrêt brutal du PC** : rien de perdu (commits, dépôt, fichiers, services vérifiés).
- ✅ **Synchroniser deux sons** : décidé le 2026-12-01, jamais écrit jusqu'ici. Le calcul l'est (`common/utils/sound_sync`) ; aucune app ne l'emploie encore. Suite dans l'ordre :
  `ROADMAP §34`, « Ce qui reste à construire ».
- ✅ **Décidé** : l'ordre des reprises externes, montage et son (`ROADMAP §34.5`). ⏳ Plugins dans WAMA ou station audio pilotée depuis WAMA : à rediscuter après l'essai du pilotage.
- ✅ **Resolve**, activé le jour même : piloté depuis WSL sans relais (montage, fondu, rendu), et un fichier `.otio` écrit comme WAMA l'écrirait s'ouvre et se rend juste
  (« Où en est l'essai », même section). 🔚 Écrire la marche 1, le fichier, au Montage de l'Editor.
- **Preuves** : onze tests, cinq contre-épreuves rouges. ⏳ Pas de relecture à neuf ; mesuré sur des sons fabriqués, pas sur deux vrais appareils.
  autre session.
## §PALIER — 2026-12-31 (nuit), « UN PARTAGE OUVRE CE QUE DIT SON MODE, UNE APP SE PUBLIE » — ✅ commité, 2 migrations additives (`accounts/0051`, `common/0091`)

- ✅ **Une règle pour une app, un pipeline, une card** (décision de Fabien : « la surcharge des droits sur le cas spécifique que le partage permet ») : lecture,
  l'utiliser ; modification, en faire sa version ; collaboration, la changer avec son auteur — pour cet élément-là, quel que soit le niveau du
  compte. Domicile : `WAMA_COLLABORATION §3bis.5` ; briques `accounts/app_access.py`, `studio/services/user_pipelines.py`, `designations.py`.
- ✅ **Fermé en route, présent avant les partages** : un nœud du Studio traitait la card ou la session d'un autre par son numéro, et un fichier écrit à la
  place de son port ; les passes du Lab lancées depuis le Studio échouaient (un compte qu'elles ne prennent pas).
- ✅ **L'app publiée** (`common.PublishedApp`, `/common/published/`) : seule à son adresse, agencement et thème figés pour ses utilisateurs, déverrouillés
  par son auteur. `WAMA_VOLETS` « L'app publiée ».
- ✅ **La revue d'un compte supprimé** décide aussi de ses apps, de ses projets et de ses exécutions du Studio (`accounts/closure_holdings.py`).
- ✅ **Trois restes soldés** : outils réservés non annoncés, plusieurs `--id` gardés, le doute sur les anciens salons levé par la mesure.
- ✅ **La règle « une demande se termine »** : `AGENTS.md` et cinq skills.
- **Voulu** : une version personnelle d'une app s'ouvre à la relance de WAMA ; une app publiée demande un compte (décision du 27/12) ; l'étape d'un pipeline qui
  traite une card de son auteur demande que cette card soit partagée aussi ; un fichier d'un dossier connecté ne se prête pas par un pipeline.
- ✅ **Un nœud est ce qu'il montre** (`canvas_graph`) : un graphe envoyé à la main pouvait afficher un nœud et en exécuter un autre, ou
  mettre en erreur le Studio de ceux qui recevaient le pipeline. Une seule forme, au lancement et en base.
- **Preuves** : cinq relectures à neuf ; les corrections de la cinquième, gardées par des contre-épreuves toutes rouges, ne sont pas relues à neuf.
  Au navigateur, sur un serveur isolé : partage d'une app, d'un pipeline, app publiée, suppression d'un compte.

## §PALIER — 2026-12-31 (petit matin), « PORTAGE DES PAGES EN BRIQUES UI, ÉTAPE ④, ET REVÉRIFICATION DES ÉTAPES ③ ET ④ » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web + workers) — 🔚 ⑤ le Lab, session à part, le face_analyzer d'abord ; puis ⑥ le Studio

- ✅ **Les pages uniques sont en briques** (`5a6bed448`) : accueil, Profil, calendrier, notifications, comptes, droits et limites, lecture d'un document, d'une discussion ou de la sortie
  d'un rôle, demande d'accès, classeur ouvert. Détail et ce qui garde le cadre seul : `WAMA_VOLETS §3-ter`, étape ④ ; retraits : R338.
- ✅ **Trois relectures à neuf, leurs écarts corrigés** (`07aabf9d6`, `5188fb1d9`) : `WAMA_VOLETS §3-ter`, « Relecture à neuf des étapes ③ et ④ ». Le plus gênant venait de ma propre correction :
  dans une banque de médias, corriger un accent rendait Entrée sans effet. ⚠ Les gestes navigateur (`f947283f0`) et la doc n'ont pas été relus à neuf.
- **Preuves, sur la base du 31/12** : 1 131 et 283 tests du périmètre, puis 749 après l'arrivée du partage par modes ; contre-épreuves toutes rouges ; au navigateur, ajouts 24/24, banques 7/7,
  demande d'accès 11/11, fermeture d'un compte, neuf pages de liste ; contrôles de page 43/43 sur WAMA en service.
- **Crash du PC (31/12)** : rien de perdu — commits, fichiers en cours et outillage comparés à leurs empreintes.
- ⏳ `media_library.thumbnails` et le lancement d'une conversion depuis un classeur : à rejouer après la relance (le serveur d'essai écrit ses médias ailleurs).
- ⏳ **Rouges étrangers à ce travail** : `tests_binders…test_every_family_of_a_registry_follows_by_its_own_rule` (pipelines) depuis `f8ac71441`, rouge aussi sans ces commits ;
  `NoDecisionReadsADjangoFlagTest`, pour `model_manager/services/draw_snapshot.py:265`.

## §PALIER — 2026-12-31 (petit matin), « CAM ANALYZER : LE RELIEF DU SOL ET LA CAMÉRA DE RÉFÉRENCE, DEUX BASCULES ÉTEINTES » — ✅ commité (`7ff2dc152`), non poussé, sans migration — 🔴 relancer WAMA (web + workers) — 🔚 Fabien essaie ⚑ `steady_reference_camera` sur la copie

- ✅ **⚑ `steady_reference_camera`** : la caméra sur laquelle les autres règlent leur inclinaison était tirée presque au hasard, puis verrouillée (`4da52df3` sur la
  gauche, `bb74ef6f` sur l'avant, 3,5° d'écart à droite). Choisie avec sa marge d'erreur, c'est l'avant à chaque calcul. Sur `4da52df3`, en mémoire : rayons hors
  chaussée 32,3 → 23,6 % (confirmé) ; contre : identités mêlées 3,44 → 3,84 %, 17 % de positions jugées en moins.
- ✅ **⚑ `ground_relief`** et passe « Relief du sol » (altitudes IGN) : livrée, **sans gain établi** (hors chaussée 11,45 → 10,74 %, dans la marge). Le 9,62 % du 30/12
  venait d'un script d'essai, pas de ce code. Reste éteinte.
- ✅ **La couleur en confirmation** : va dans le bon sens, dans le bruit ; pas de bascule. Le tracker du modèle ne compare PAS l'apparence (`with_reid: False`).
  Suite possible, sur carte graphique : la signature du détecteur. Détail : `CAM_ANALYZER_CHAINE_TRAITEMENT`, « Les leviers sans bascule ».
- ✅ **Profils 2 et 3** : réglages de Fabien, gardés ; la question est refermée.
- **Preuves** : bascules éteintes, calcul identique à celui d'avant (rejeu complet de la copie) ; trois relectures à neuf, la dernière sans écart bloquant (ses corrections n'ont
  pas été relues) ; contre-épreuves rouges. ⚠ Rien n'est écrit dans une session, rien n'a été vu à l'écran, la passe « Relief du sol » n'a pas été lancée en service.

## §PALIER — 2026-12-31 (après-midi), « ESSAIS 3D VISIBLES, APERÇU 3D RÉPARÉ, ÉTAT DES LIEUX DE LA CHARGE » — ✅ commité, non poussé, sans migration ni relance — 🔚 session neuve sur la charge : `ROADMAP §35`

- ✅ **Les essais 3D se voient** : projet « Essais 3D de Claude », tenu par le compte `wama_evaluation` ; vingt-six fichiers de sa médiathèque partagés à ses membres
  (photo de départ, TripoSR, TRELLIS.2 et Pixal3D sur cinq objets, VICTOR par Pixal3D, un squelette, un lieu). Un essai à montrer s'y ajoute, puis se partage au projet :
  tout partager AVANT d'ajouter un membre, sinon il reçoit un avis par fichier.
- ✅ **Un objet 3D dont le TITRE finit par un point et un chiffre s'ouvre** (« Renard - TRELLIS.2 ») : `media-preview.js::_formatOf` lisait le format dans le titre
  avant le fichier. Garde `QuickPreviewTest` ; geste navigateur `common.preview_object3d`, vert, rouge avec l'ancien script.
- ✅ **Le crash du 31/12** : l'instrumentation tournait et n'a rien vu (`INFRA_WSL_VS_WINDOWS`, « 2026-12-31 ») ; 8 Go d'échange orphelin rendus à C:. HWiNFO est arrêté depuis.
- ✅ **La charge, mesurée** (`ROADMAP §35`) : le gouverneur ne borne que les fonctions du catalogue ; la synchronisation des modèles tourne 120 fois par jour au lieu de 12 ;
  aucune compression ; une adresse de catalogue à 16 s de processeur.

## §PALIER — 2026-12-31 (soir), « remplacer le fichier d'une card : la règle, pour toute app » — ✅ écrit, testé, joué — 🔴 relancer web + workers — 🔚 la piste ajoutée (Composer), puis les anciens lots

- **La règle** (accord de Fabien) : remplacer la source périme les étapes, retire de la card les fichiers intermédiaires, détache la référence de l'ancien fichier en le
  disant ; le résultat reste lisible. Rien n'est effacé. Une version gardée et la card d'avant duplication tiennent tous leurs fichiers.
- **Versions** : aucune version n'est proposée par un remplacement. Si elles sont activées, le résultat présent est gardé d'abord, avec son fichier et sa référence ; le
  reprendre rend les deux à la card.
- **Preuves** : dix contre-épreuves rouges ; 3 077 tests, les rouges restants sont ceux d'avant, comparés par nom ; navigateur : `transcriber.card_inputs` 16/16,
  `reader.card_inputs` 15/15, `common.card_menu_versions` 11/11, `transcriber.lot_on_source`, `composer.family_gestures`.
- Au passage : les flèches des deux onglets d'une card s'écoutent sur l'onglet, plus sur toute la page (`PageKeyListenersTest` était rouge depuis la partie 2).
- **Retour arrière** : `git revert` du commit de ce bloc et du précédent, puis relancer.

## §PALIER — 2026-12-31, « ÉDITION À PLUSIEURS : QUI A CHANGÉ QUOI » — une écriture au noyau, toutes les pages d'édition l'ont — ✅ écrit, testé, joué — 🔴 relancer web + workers

Demande de Fabien : la coloration de qui fait quoi, le suivi des modifications et l'information de ceux qui partagent un travail, « quelque soit la
page d'édition », sans rien réécrire par page. Domicile : `WAMA_COLLABORATION §6.4` et `§2.4` (marche 2).

- ✅ **Qui a écrit quoi, en couleur** : lu de l'historique de la card, rejoué (`common/services/edit_authors.py`) ; un module de page monté par le noyau
  (`wama-edit-authors.js`), cinq briques qui disent où elles montrent la valeur, donc toutes les pages d'édition déclarées, jumelles comprises.
- ✅ **Accepter, rouvrir, remettre l'ancien**, sur ce qu'on a lu seulement ; « depuis votre dernière visite » ; présence de chacun ; l'écriture d'un autre arrive seule.
- ✅ **Deux enregistrements se réunissent** (`edit_merge.py`), une liste élément par élément ; ce qui se touche se montre et se choisit.
- ✅ **La file des autres** se rafraîchit quand on écrit dans une card partagée ; la page « Partages » et l'historique disent en mots ce qui a changé.
- ✅ **L'assistant** : `list_item_changes`, `decide_item_changes`.
- ✅ `decision:retirer-un-modele-a-son-auteur` refermée : un modèle promu n'a plus d'auteur, il reste (`WAMA_COLLABORATION §4.8`).
- Relu à neuf deux fois : quinze puis quatorze écarts, corrigés (dont un renvoi sans fin sur un texte de départ vide, et un Ctrl+Z qui effaçait l'écriture de l'autre) ; les
  corrections du second tour sont tenues par neuf contre-épreuves, pas relues à neuf. 44 contre-épreuves rouges. Tirages : 18 000 couples de gestes simultanés, rien de perdu.
- Ce qui a été retiré d'un texte ne se dit qu'à qui peut le corriger ; un lecteur voit le texte du moment et ses auteurs.
- Gestes : `common.shared_editing` (sept pages, deux comptes), `common.correction_conflict`. Aucune migration.
- **Servi et joué après la relance de 17:36** : les six gestes verts en service (le partage d'un pipeline à la seconde fois, seul : la machine était chargée).
- **Relu à neuf une troisième fois après la relance** : quinze écarts, corrigés le soir même. Les quatre qui comptaient : rouvrir un changement accepté puis « Remettre l'ancien »
  rendait un état de frappe ; une correction faite pendant que l'autre coupait ou réunissait des segments se perdait ou se doublait ; une réponse perdue doublait un ajout ; la
  question nommait qui était là, pas qui avait écrit. Aussi : ce qui va ensemble se tranche d'un bloc, l'enregistrement d'une longue transcription coûte dix fois moins,
  les noms de champs d'une app sortis du commun, la file de ceux à qui la card vient d'une unité, d'un projet ou de tous.
- **Cette correction relue à neuf à son tour** : aucun défaut de droits, sept écarts et cinq remarques, corrigés. « Remettre l'ancien » refuse un segment coupé ou réuni dont un
  autre a retouché une borne ; déplacer la limite entre deux segments ne fait plus perdre les mots déplacés ; un segment d'un seul mot réuni reste reconnu ; la question ne nomme
  plus ceux d'avant une relance ; seul sur sa page après une coupure, on n'est plus pris pour un autre. 210 000 réunions tirées au sort : aucun mot perdu, doublé ou rendu.
  🔴 relancer web + workers. Aucune migration.

## §PALIER — 2026-12-31 (soir), « LOTS D'ÉVALUATION DU TRANSCRIBER : Parakeet Ultra évalué, un fichier remplacé ne fausse plus une mesure » — ✅ écrit, testé, joué — 🔴 relancer web + workers

- ✅ **Parakeet Ultra** : 19 enregistrements sur 19, le meilleur des moteurs sur les phrases lues (6,6 % d'erreurs), cinquième sur les réunions. Tableau et lecture :
  `WAMA_QUALITE` ; route suivie : `PROSPECTION_PIPELINE`. ⏳ la longueur de ses passages est une question posée là-bas.
- ✅ **Fichier remplacé** (suite de la règle posée par la session des cards, `CARD_DESIGN` « Remplacer la SOURCE ») : tant que la card n'a pas refait son résultat, il ne se
  mesure plus contre la référence du fichier neuf, ne se compare plus et n'entre plus dans une fusion. « Refait » se lit des étapes (`AppPipeline.made_again`) : la mesure passe
  avant l'enregistrement de la version, une card relancée n'aurait plus jamais été mesurée.
- ✅ **Relevés en route, à nous** : « Fidélité » déclare qu'elle ne périme rien ; dix manifestes en retard régénérés, dont celui du Transcriber que l'export refusait (une
  variable locale prise pour la tâche `transcribe`) ; trois gestes du volet touchaient sans rien changer depuis le 27/12, ils changent un vrai réglage.
- **Preuves** : 366 tests sur la version posée, seuls rouges deux gardes déjà rouges avant (`tests_process_watched`, Imager et Composer) ; huit contre-épreuves rouges ;
  navigateur : `panel_reflect` sur le Transcriber, le Reader et le Describer, les dix gestes de lot et de file du Transcriber et du Describer.

## §PALIER — 2026-12-31 (soir), « PISTE AJOUTÉE À UN MORCEAU ; ANCIENS LOTS EN SOURCE ET VARIATIONS » — ✅ écrit, testé, joué — 🔴 relancer web + workers — 🔚 accord de Fabien, lot par lot

- ✅ **Piste ajoutée** (Composer) : une card du lot, sous le morceau, son fichier remplaçable, son niveau et son départ réglables. Refusion = original − pistes séparées
  désactivées + pistes ajoutées actives ; sans piste ajoutée, même résultat qu'avant. L'écoute en direct suit la même règle, l'assistant fait les mêmes gestes.
- ✅ **Anciens lots « même fichier »** : `manage.py align_variation_lots` liste, et ne transforme que le lot nommé. Un lot est prêt quand ses cards sont exactement les
  variations que sa source ferait naître : 2 sur 53 (Transcriber 442 et 443). ✅ Transformés le soir même, sur accord (sources 7081 et 7082).
- **Preuves** : 3 380 tests, rouges d'avant comparés par nom (un de plus, le manifeste du Composer, régénéré à la suite) ; quinze contre-épreuves rouges ; navigateur :
  `composer.stem_mixer` 10/10 (8/10 quand on neutralise les deux règles), `composer.family_gestures`, `transcriber.card_inputs` 16/16.
- **Retour arrière** : `git revert` du commit concerné, puis relancer ; un lot transformé se rend par `--revert <compte rendu>`.

## PALIER 2026-12-31 (cam_analyzer) — raccords visuels des pistes, la signature visuelle en amont du tracking 360°

- **Demande de Fabien** : pourquoi ne pas activer l'option du tracker, et tester en priorité la signature visuelle. Réponse mesurée
  dans `CAM_ANALYZER_CHAINE_TRAITEMENT.md` levier 3 : l'option `with_reid` ne lit pas notre détecteur et ne franchit aucun trou.
- **Livré, éteint** : passe à la demande « Raccords visuels des pistes » et bascule ⚑ `visual_track_links`. 28 passages, copie
  `bb74ef6f` : relais ratés 1,33 → 0,39 %, confirmé sur les deux moitiés ; aucune dégradation sûre. Éteinte : résultat identique.
- **Essayés, non retenus** : réglages du tracker, raccords sans l'image, accord du sol en plus, refus d'un lien entre caméras.
- 🔴 Relancer web + workers, puis jouer la passe et le tracking sur la copie `bb74ef6f` seule. L'originale `4da52df3` n'a pas été touchée.

## §PALIER — 2026-12-31 (soir), « MIXAGE EN DIRECT D'UN MORCEAU COUPÉ ; BANDE DE LECTURE DANS LE VOLET ; PREMIÈRE FUSION D'UN ANCIEN LOT » — ✅ écrit, testé, joué — 🔴 relancer web + workers

- ✅ **Écoute en direct d'un morceau coupé** (Composer) : les pistes séparées sont remises à leur place, l'axe saute ce qui est masqué (`ROUTE §10.7`,
  « D'un morceau COUPÉ »). Aucun morceau réel n'était touché : 2 cards coupées sur 75, aucune avec des pistes séparées.
- ✅ **Bande de lecture, annuler / rétablir** : passent à la ligne au lieu de déborder du volet, partout (`WAMA_VOLETS`, 2026-12-31).
- ✅ **Lots 442 et 443 transformés** ; leur première fusion reprend les transcriptions déjà faites (`WAMA_QUALITE §10.12`, marche 3).
- Deux idées de Fabien à trancher, écrites à leur domicile : les modes des pistes de segments (`ROUTE §10.7`, modes d'écriture) et l'onglet
  « Éléments » (`CARD_DESIGN`). Rien n'en est écrit.

## §PALIER — 2026-12-31, « L'ALLURE D'AVANT, L'OPACITÉ PAR BRIQUE, LES SECTIONS QUI SE RANGENT » — ✅ livré

- **Demande de Fabien** : retrouver l'esthétique d'avant sur les pages en gardant l'alignement des briques ; une opacité par brique ;
  « Détail de l'élément » pour l'élément seulement ; les sections en sous-briques, pages d'app comprises ; le point du portage.
- **Livré** : `WAMA_VOLETS §3-ter`, « L'ALLURE D'AVANT… » (opacité : agencement, sinon la brique, sinon le compte ; volet droit : la fiche,
  puis ce qui gère la page ; `UIBrick.sections`, `layout.sections`, `orderSections`) et « LE POINT DU PORTAGE », mesuré page par page.
- **Prouvé** : `common.brick_sections` 26/26, `common.catalog_layout` sur les pages touchées, contre-épreuves rouges (opacité, ordre du
  volet, ordre des sections).
- 🔴 Relancer web + workers. 🔚 Le Lab, en commençant par le face_analyzer : l'agencement ET les cards, sur le schéma data + média.

## §PALIER — 2026-12-31 (soir), « LA LONGUEUR DES PASSAGES SE MESURE TOUTE SEULE ; TRADUCTION AU TRANSCRIBER ; VITESSES ET LANGUES RÉPARÉES » — ✅ écrit, testé — 🔴 relancer web + workers + services d'environnement

- ✅ **Longueur des passages** (Fabien : « un mécanisme universel et uniforme pour le déterminer automatiquement ») : `engine_tuning` au commun, une app déclare son réglage
  chiffré ; le Transcriber déclare la durée et le silence. Déduit quand c'est possible, sinon mesuré une fois par modèle, avant ses lots d'évaluation. Règle, banc
  et tableau des dix moteurs : `WAMA_QUALITE §9bis`. Deux décisions refermées (Parakeet Ultra, Cohere) et le palier « réglage chiffré » de Q5.
- ✅ **Vitesses apprises** réparées en base (neuf moteurs) ; 300 tirages de parole comparés avant et après, aucun ne change.
- ✅ **Langue et notes** de 70 cards d'évaluation complétées, sans réécoute (`TRANSCRIBER_CORRECTION §5quater`).
- ✅ **Traduction** : étape facultative du Transcriber, éteinte par défaut. Migration additive `transcriber/0045`, déjà jouée. Au commun : un texte qui mêle deux langues se
  traduit. Le manifeste de l'app cite de nouveau `ollama:translategemma:12b`, qui se dérive du choix du traducteur.
- ✅ **Trois gardes rouges** d'autres chantiers corrigées à leur cause (Imager, Composer, Converter).
- **Preuves** : 1 068 tests du périmètre et des gardes, un seul rouge, étranger (`object_bench.py:142`, vitesse apprise sans compte) ; contre-épreuves rouges ; navigateur : `transcriber.step_switches`, neuf (les six interrupteurs de la card et l'onglet
  de la traduction), vert, et rouge quand on neutralise l'écriture ou l'onglet.

## §PALIER — 2027-01-01, « LTX-VIDEO EN PLEINE PRÉCISION N'EST PLUS REFUSÉ » — ✅ écrit, testé, mesuré — 🔴 relancer les workers

- **Demande de Fabien** : une vidéo depuis une photo (#4104), refusée pour 24,3 Go. La garde comptait le transformer entier, que le moteur passe
  couche par couche : 7,3 Go au pic, mesurés à la taille de la card. Déclaration, mesures et gardes : `ROADMAP §Gouvernance`, point 5.i.
- **Preuves** : les deux gardes neuves vertes, quatre contre-épreuves rouges ; périmètre vert sauf un rouge antérieur et étranger
  (`tests_vram_ledger.EnveloppeTest`, `pixal3d_backend.py:135,138`).

## §PALIER — 2027-01-01, « LA CONSIGNE D'UNE VIDÉO S'ÉCRIT D'APRÈS SA PHOTO » — ✅ écrit, testé, mesuré — 🔴 relancer web + workers

- **Demande de Fabien** : la vidéo #4104, refusée le matin, montrait son concert une seconde puis un arbre. L'enrichissement avait inventé la
  scène sans voir la photo. Il la lit désormais d'abord, ou s'abstient : `WAMA_LLM.md` § « Une vidéo qui part d'une image ».
- **Preuves** : la vidéo rejouée aux réglages réels, un facteur à la fois ; huit gardes, onze contre-épreuves rouges ; navigateur :
  les deux gestes neufs d'`imager.prompt_enrich_trigger` verts, le scénario rouge pour l'image absente de la card témoin #4100.
