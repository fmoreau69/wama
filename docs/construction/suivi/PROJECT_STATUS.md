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
  - `decision:traces-de-cards-retirees` — les effacer ?) ; ✅ corrigé le 2026-12-27 : l'ENTRÉE d'une card envoyée telle quelle à une autre app écrivait sur la première son propre…
  - `decision:effacement-et-ce-qui-en-est-tire` — proposer aussi de les effacer, par une case ?
- **[Formalisme de card](../ui/CARD_DESIGN.md)**
  - `decision:contenu-de-la-page-direct` — CE QUE PORTE DIRECT, À REPENSER — question de Fabien du 2026-12-13 : « La page Direct sert à une card seule (unique). La preview n'y…
  - `decision:vitesse-et-hauteur-du-son` — Constat à trancher (Fabien) : la « vitesse » change aussi la HAUTEUR, contrairement à sa docstring (« sans changer le pitch ») — c'est vrai…
- **[Volets gauche et droit](../ui/WAMA_VOLETS.md)**
  - `decision:volet-panneaux-de-reglages` — Décision ouverte, pour Fabien : « Paramètres du volet » et « Réglages de l'élément » (brique de SURFACE) sont de même nature — une seule…
- **[Vues 3D : tri et proximité](../ui/WAMA_SCENES_3D.md)**
  - `decision:architecture-en-constellation` — à concevoir avec Fabien avant d'écrire. Le risque est la pelote : 212 mécanismes, des dizaines d'apps, des centaines de modèles d'un coup.…
  - `decision:constellation-des-cards-par-texte` — La proximité sémantique des cards : vectoriser aussi leur TEXTE (transcriptions, descriptions) dans l'espace text, et calculer les voisins…
  - `decision:presentation-cote-a-cote` — Le côte à côte dans la présentation : deux emplacements dans une frame, ou une vue « deux frames » ?
  - `decision:interface-en-3d` — (2026-11-10, §3.7) L'interface progressivement 3D et spatiale : ouvrir le chantier ? avec quelles pistes d'abord (la recherche suggère…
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
  - `decision:qualite-auto-amelioration` — gouvernance de l'auto-amélioration : humain toujours pour les consignes ; auto-ajustement borné pour les paramètres numériques ?
  - `decision:qualite-accord-entre-familles` — la consistance de lignée dans M6 : pondérer l'accord par la diversité des familles (deux YOLO ≠ un YOLO + un DETR) — déclarer la famille où…
  - `decision:modele-neuf-face-aux-mesures` — Modèle neuf face aux modèles mesurés — piste de Fabien, ⏳ à discuter : sur les modèles qui ont À LA FOIS une mesure interne et des notes a…
  - `decision:note-partagee-entre-fournisseurs` — la note d'un modèle sert-elle aussi au même modèle servi ailleurs (au tirage, et pour ne pas le réévaluer) ? Et une version quantifiée…
  - `decision:transcriber-manifeste-translategemma` — Décision de Fabien attendue : ce modèle ne figure plus parmi ceux que les menus du Transcriber proposent — retrait voulu (le manifeste se…
- **[Harnais d'agents — état de l'art](../ia/WAMA_HARNESS.md)**
  - `decision:assistant-liste-outils-une-fois` — ne plus envoyer la liste d'outils DEUX fois (texte et déclaration native) à un modèle qui reçoit la déclaration
  - `decision:assistant-suite-d-une-tache` — faut-il qu'une fin de tâche RAPPELLE le modèle quand l'utilisateur a demandé une suite (« confronte », « puis résume ») ? Un tour de plus…
- **[Monde Data](../mondes/WAMA_DATA_WORLD.md)**
  - `decision:data-zone-spatiale` — Pending nommé : « zone spatiale — paramètre ou port typé ? et faut-il un DataType de surface ? ». À trancher au premier cas réel, pas…
  - `decision:data-sauvegarde-base-partagee` — À ne pas trancher à la légère, et non tranché (Fabien) : le détail du geste de sauvegarde (tout ou partie, quand le proposer), une base…
  - `decision:data-carte-d-alias` — NON IMPLÉMENTÉ — décision de Fabien attendue sur UN point : la carte est-elle un champ du kind dataset (à côté de signals[] / axes[]), ou…
  - `decision:data-reponse-likert` — Tension à trancher : §13.10 range une réponse à niveaux FERMÉS (Likert, oui/non) côté factor (« niveaux fermés → reference_tables ») ; or…
  - `decision:data-magneto` — le magneto : une brique à deux chromes, ou brique + plugin distincts ? — 🔄 appliqué de fait (constaté le 2026-10-31) : une brique de…
  - `decision:data-enregistreur-direct` — Recorder temps réel (LSL/RTMaps/ROS) : dans le périmètre v1 ou différé ?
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
  - `decision:cam-mesures-apprises-figees` — Fabien : figer aussi, par une bascule, les deux mesures que chaque tracking garde pour le suivant (inclinaison par l'écartement des garés…
  - `decision:cam-filtre-reflets-fixes` — Fabien : revoir ou retirer ce critère
- **[Profils, permissions, rétention](../exploitation/PROFILES_PERMISSIONS.md)**
  - `decision:registres-role-ingenierie` — Mesuré le 2026-11-15, et à trancher (Fabien) : sur l'instance en service, la POLITIQUE des Registres en base (AppAccessPolicy, registries)…
  - `decision:compte-envoi-des-mails` — Reste une décision d'exploitation : le mot de passe du compte d'envoi (wama-noreply@, DSI) à poser dans .env (WAMA_EMAIL_PASSWORD) — sans…
  - `decision:card-aux-fichiers-expires` — Position de Fabien, à instruire : « si une durée d'expiration est appliquée et que les fichiers entrée/sortie sont supprimés, que fait-on…
- **[Collaboration — partage et notifications](../exploitation/WAMA_COLLABORATION.md)**
  - `decision:partage-cle-uuid` — Ajout du 2026-10-31 — un élément à clé UUID ne se partage pas (constat, décision à prendre). Les routes communes d'un ÉLÉMENT acceptent…
  - `decision:retirer-un-modele-a-son-auteur` — Modèles (AIModel, owner facultatif) : à trancher par Fabien — « retirer » le modèle d'un auteur, est-ce retirer la LIGNE du catalogue ou…
  - `decision:compte-supprime` — À la suppression d'un compte, que deviennent les versions, les souvenirs et les co-auteurs de ses éléments (étape 7) ? (À QUI revient un…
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
  - `decision:scene-3d-document` — quel nom pour ce document : « mise en scène » ? (rien n'en dépend avant la marche ③)
  - `decision:export-d-app` — Exporter une app hors de WAMA, à trancher : le périmètre du cœur (comptes, partage, assistant) ; le moment ; l'ordre des ajouts au…
  - `decision:librairies-pdf` — (a) la licence de pymupdf-layout 1.27 (garder, retirer, ou monter à PyMuPDF 2.x après lecture de sa licence) ; (b) monter PyMuPDF 1.27 →…
  - `decision:writer-moteur-de-diapositives` — D2 — Moteur de diapositives à vendoriser (reveal.js ou autre) — licence, hors-ligne
  - `decision:writer-figer-un-rendu` — D3 — Figer un rendu de section : comment, et que devient-il quand le fond change ?
  - `decision:writer-envoyer-une-card` — D4 — Envoyer une CARD, pas un fichier : l'app a besoin du contexte de la card (réglages, modèle, résultats, provenance — to_dict()), pas…
  - `decision:marquage-des-contenus-generes` — calendrier et exemptions du règlement européen sur l'IA (art. 50 : marquage des contenus synthétiques, mention des hypertrucages) ;…
  - `decision:licence-web-de-la-police` — TT Norms reste nommée, servie seulement par un poste qui l'a (Fabien se renseigne sur une licence web)
  - `decision:vitrine-instance-ou-site` — La présentation est-elle une page de l'instance (l'accueil des visiteurs, enrichi) ou une partie du site séparé de §30.3, qui n'expose pas…
  - `decision:vitrine-ouvrir-une-app` — « Ouvrir » une app depuis sa card : son onglet Direct (il faut un compte), ou l'app PUBLIÉE à sa propre adresse (WAMA_VOLETS §3-ter, dont…
  - `decision:demo-visiteur-sans-compte` — Un visiteur SANS compte peut-il lire le classeur « Démo » (ses cards et ses médias seuls, par une règle nommée), ou les démonstrations…
  - `decision:bibliographer-connecteurs` — troisième famille de connecteurs
  - `decision:bibliographer-lecture-fine-des-pdf` — lecture fine des PDF (GROBID : en-tête, références, financeurs ; service Java à héberger)
  - `decision:editor-retouche-de-zone` — Retouche d'une zone : Editor, Imager ou Detector ? Le §17bis sépare ce qui FABRIQUE un support montré à des participants (modification…
  - `decision:editor-card-effet` — La card d'effet dans toutes les apps : la forme est proposée, pas tranchée (ROUTE §10.7.6). Revue par Fabien le 2026-12-05 : toute card…
  - `decision:editor-librairies-effets` — Les librairies d'effets et l'hôte VST : aucun choix fait. Le rôle scout cherche, la route installe, licence vérifiée d'abord
<!-- /WAMA:FAITS(decisions) -->

## Journal — où est passée une section

Un renvoi « `PROJECT_STATUS §PALIER 2026-09-19` » se lit dans le mois de sa date ; un renvoi à une section
numérotée (« `PROJECT_STATUS §21.3.6` »), en juin ou juillet 2026 : `grep -n "^## 21" docs/construction/suivi/journal/*.md`.

<!-- WAMA:FAITS(journal) — généré par « python manage.py doc_facts », ne pas éditer -->
- [décembre 2026](journal/2026-12.md) — 32 blocs
- [novembre 2026](journal/2026-11.md) — 161 blocs
- [octobre 2026](journal/2026-10.md) — 229 blocs
- [septembre 2026](journal/2026-09.md) — 131 blocs
- [août 2026](journal/2026-08.md) — 70 blocs
- [juillet 2026](journal/2026-07.md) — 49 blocs, dont les sections numérotées §0 à §42
- [juin 2026](journal/2026-06.md) — 6 blocs, dont les sections numérotées §14 à §19
<!-- /WAMA:FAITS(journal) -->

## §SUITE — 2026-12-25, 0 h 25, « PISTES DU COMPOSER RELANCÉES : LES CINQ PARTITIONS SUR LA GRILLE DE LEUR ORIGINE » — corrige la §CLÔTURE du 24/12 au soir, qui les disait non lancées — 🔚 rejouer la DÉTECTION de #6857 et #6858 après relance du worker `gpu`

> Le script de relance a fini après l'écriture de la clôture. Les cinq cards pistes ont leur étape des
> partitions de pistes rejouée, une à la fois, par la file (aucune erreur) : #1633 (attente comprise,
> trois heures derrière le Cam Analyzer), #1634, #1636, #1637 sous #1632 ; #1626 sous #1625.

**Photo avant / après (lecture seule), chaque piste contre sa card d'origine.**
- #1633, #1634, #1636, #1637 : premières mesures à 0,424 s / 3,088 s / 5,735 s avant ; à −2,354 s / 0,310 s /
  2,974 s après — celles de #1632, à l'identique sur les six premières. #1633 et #1634 : 84 repères et
  dernière mesure à 218,761 s, comme #1632.
- #1626 : premières mesures à 1,493 s avant, à 0,200 s après — celles de #1625 ; 136 repères et dernière
  mesure à 349,174 s, comme #1625. La demi-mesure d'écart relevée le 24/12 n'y est plus.
- ⚠ Observé, non expliqué : #1636 finit à 208,105 s avec 80 repères et #1637 à 221,425 s avec 85, quand
  #1632 finit à 218,761 s avec 84. L'écart de fin existait avant la relance (79 et 84 repères) ; le début
  de la grille, lui, est celui de l'origine.
- #1632 et #1625 : partitions inchangées (mêmes empreintes).
- Les copies d'avant relance restent dans le dossier des journaux, sous-dossier des sauvegardes de relance
  du 2026-12-24 ; elles peuvent être retirées une fois #1859 et ces pistes écoutées.

**Reste.** Les paroles de ces quatre pistes sont marquées périmées (elles l'étaient avant la relance) :
non relancées, hors demande. Anonymizer #6857 et #6858 : toujours à rejouer, worker `gpu` de 17 h 36.

## §PALIER — 2026-12-25, « ORDONNANCEUR DE LOT : GARDE NAVIGATEUR DES PASSAGES (marche 8) + MESURE AVANT LA MARCHE 7 » — 🔚 décision attendue sur l'alignement des lots existants

- **Marche 8, garde au navigateur du dialogue « Lancer plusieurs passages… »** : étape « 3 ter » du geste
  `<app>.batch_actions` (`ui_smoke._batch_passes_round_trip`). Le lot est rendu MESURÉ à la main (une ligne de
  mesure par card, sans modèle, retirée quoi qu'il arrive), le menu de sa card mère offre l'entrée, le dialogue
  s'ouvre, et le ▶ confirmé — INTERCEPTÉ, rien n'est lancé — porte `passes` et `keep_versions`. Jouée sur les
  surfaces évaluables (le Transcriber seul aujourd'hui, `evaluable_surfaces()`), muette ailleurs. Contre-épreuve
  `passes` (la règle retirée de `queue-actions.js` servi) : ROUGE. Famille `.batch_actions` rejouée sur serveur
  jetable : 27 verts, 3 sans lot, 2 rouges sur le défaut CONNU du ⚙ de lot « document » de l'Anonymizer
  (`ocr_scanned_pages` non enregistré) ; 0 réponse 500 ; 0 ligne de mesure fictive restée en base. Tests du
  périmètre : 270 OK. Reste de la marche 8 : le générateur et les jumelles régénérées (`ROUTE §10.6` 4.5, table).
- **Marche 7, script d'alignement des lots existants** : mesuré AVANT d'écrire (`c67a9c44e`,
  `WAMA_QUALITE §10.12.1`) — aucun des 35 lots « même entrée » du Transcriber ni des 4 de l'Anonymizer ne tient
  dans un plan qui ne porte que le modèle. Trois voies écrites là-bas ; rien n'est écrit en attendant.
- Rouge d'une AUTRE session relevé : `tests_domain_page…instruments_read_cards_in_the_shown_pane`
  (`ui_smoke_matching.py:631` `161cfb02e`, `ui_smoke_preview.py:2813` `194c5ea92`, `ui_smoke_surfaces.py:5428`
  `cf3d5690e` — trois lectures de cards hors du volet montré).

## §PALIER — 2026-12-25, « PRÉALABLES DU DATA ANALYZER, SUITE » — livré, WAMA à relancer — 🔚 suite ci-dessous

- `86deab569` restes des tests : un fichier qu'une ligne porte encore n'est plus balayé ; les lignes laissées par un
  scénario tué sont listées au rapport (0 témoin prouvé, 62 à juger), rien n'est effacé (`WAMA_VERIFICATION §3`).
- `647a939da` nature d'un signal déclarée au manifeste, type déclaré confronté à la base (`WAMA_DATA_WORLD §11.8bis` point 2).
- `b23c1bb99` recaler un flux (`pulse_retime`), joindre des segments (juxtaposer, concaténer, raccorder) (§11.8bis point 5, D12).
- ✅ Le même jour, ensuite : la fin de campagne EFFACE les lignes prouvées témoins (accord de Fabien ; `remove_proven_witnesses`),
  et `pulse_detection` tient la dérive de la ligne de base (Journal du 25/12) ; un calcul qui attend sa
  place sur le processeur le dit sur sa card et au canvas (`WAMA_DATA_WORLD §11.8bis` point 8) ; le filtre
  par statut des files est à choix multiple (point 3).
- ✅ Ensuite, le même jour : la mémoire vive entre dans l'admission des calculs (`e8169a5da`, `ROADMAP §Gouvernance`
  point 3) ; un monde déclare ses outils à l'assistant, premier usage `describe_databases` (`538dcc23d`, `WAMA_DATA_WORLD §13.20`) ;
  deux bases de mêmes coordonnées sont nommées, un niveau déclaré en nombre se compare en nombre (§13.20).
- ✅ Le relevé de fond joué par le worker en service (fichier témoin, retiré) : 2,7 s, ligne juste.
- 🔚 Viennent avec leur porteur : les facettes de la file (nature, contenu, projet) avec le Data Analyzer, les passes `cpu_bound` du Lab
  avec leur portage au squelette.
- 🔚 **Non vérifié** : la facette « Signal » au navigateur (aucun jeu ne déclare encore de nature) ; l'attente d'une
  place de calcul vue sur une card.
- ⚠ **`describe_databases` posé à l'assistant après la relance (compte de test développeur, `gemma4:12b`)** : il choisit
  le bon outil, mais deux fois sur deux le modèle écrit des arguments qu'Ollama refuse (« invalid arguments in call to
  tool »), et le tour finit en erreur 500 sans autre essai. Au même passage, à « quels fichiers y a-t-il dans … », il a
  INVENTÉ trois fichiers sans appeler d'outil. L'outil, lui, est gardé par ses tests à travers la vraie porte. À reprendre
  par la session de l'assistant : une erreur d'arguments d'Ollama devrait être rendue au modèle, pas à l'utilisateur.
- ⚠ **Tests, hors périmètre** : `common/runners.balayer_runs_orphelins` retire tout dossier `run-*` VIDE, donc aussi celui
  d'une campagne concurrente qui vient de démarrer (vécu : un test du Face Analyzer rouge à chaque passage pendant que
  d'autres séries démarraient, vert seul). Le remède est un âge minimal, même pour un dossier vide.
- ✅ **Fabien, le 2026-12-25 au soir** : les conversions ne regardent pas la mémoire (`ROADMAP §Gouvernance` point 3).
  ⏳ Les 42 lignes « à juger » du compte de test : la liste détaillée lui est donnée, rien n'est supprimé sans son accord.
- ✅ **La fenêtre d'un enregistrement sur le graphe commun** (marche ⑥ de la `ROUTE`, `WAMA_DATA_WORLD §8.4` points 1 et 2) :
  `/data/window/`, première vue Django du monde Data ; `timeseries_chart` montre plusieurs flux, zoome et glisse
  (geste `wama_data.timeseries_window`, 15/15 sur un serveur jetable). La route n'est servie qu'après une relance de
  gunicorn ; aucune page ne l'emploie avant le Data Analyzer. Et une nature déclarée sur une colonne absente est nommée.
- Rouge d'une autre session : `tests_identifier_language` (1304 > 1302), deux noms neufs de `tests_auto_model.py`.

## §PALIER — 2026-12-25 (nuit), « ORDONNANCEUR DE LOT : LA CARD ET L'APERÇU « PENDANT » REVÉRIFIÉS APRÈS LE RESTE DE LA MARCHE 6 ; MARCHE 7, VOIE (a) DÉCIDÉE » — 🔚 où la card source garde ses listes : décision de Fabien demandée

Question de Fabien : *« as-tu relu le fonctionnement de la card et de la during preview ? J'espère que tu n'as
rien cassé, rien perdu, ni introduit de régression ? »* — relu (`ROUTE §F3b`, `media-preview.js`
`followDuring` / `faceViewer` / `mountCardFaces`, `preview_utils._latest_side`), puis rejoué.

- **Un défaut de ma main, trouvé et corrigé** : le reste de la marche 6 (`86c5714a0`) faisait rougir la garde
  `tests_card_pending_face.EveryCardShowsItsFacesTest.test_the_card_viewer_watches_the_status_every_app_writes`
  — elle figeait l'écriture `attributeFilter: ['data-status']`, et l'observateur des cards surveille depuis
  aussi les pastilles d'étape (`data-s`). Aucun comportement perdu (le statut de la card reste surveillé) : la
  garde dit désormais CE QUI doit rester surveillé (les deux attributs, un seul observateur), contre-épreuves
  rouges pour chacun des deux retirés. Elle n'avait pas été rejouée au livrable.
- **Un trou de preuve comblé** : rien ne gardait « une étape finit PENDANT que la face Pendant est suivie ».
  Test V8 ajouté (`tests_cap_from_js.FaceViewerTest.test_a_step_that_ends_leaves_the_pending_face_followed`) :
  l'aperçu avance sur l'étape rendue, le suivi continue, le partiel suivant reprend la main, la Sortie arrive à
  la fin ; contre-épreuve rouge (un arrêt du suivi glissé dans `advance`).
- **Rejoué** : les 37 modules de tests qui lisent la brique d'aperçu ou son code serveur (1 785 tests) — après
  correction, aucun rouge sur mes fichiers ; les sept gestes communs `common.preview_*` verts (dont
  `preview_during` et `preview_step_end`) ; la famille `<app>.preview` : 17 verts, 6 sans objet.
- **Rouges de la famille `.preview` qui ne viennent pas de ce livrable** (rapports nocturnes relus) :
  `composer.preview` et `synthesizer.preview` (« aucune visionneuse ne s'ouvre ») rouges au moins depuis le 16/12
  et le 12/12, donc avant le livrable du 24/12 ; `anonymizer.document.preview` rouge pendant une saturation de la base
  (« too many clients », 01 h 56), vert rejoué seul, 0 réponse 500 ; jumelles `anonymizer_01` (page en 500),
  `composer_01`, `synthesizer_01`, `translator_01`, `writer_01` (non régénérées).
- **Rouges d'autres sessions relevés en rejouant, par nom** : `tests_preview_entry…no_page_copies_a_text_into_its_title`
  (`wama-queue-depth.js:171`, `166a2af3d` ; `brick-object-tracking.js:115`, `ad6390f76`) ;
  `reader.tests_glm_ocr` et `reader.tests_model_keys` (`_Ctx` sans `place_model`, `20fc6ed5f`) ;
  `tests_task_skeleton_contract…no_glue_composes_its_output_place_by_hand` (`avatarizer/workers.py::_restore_face`) ;
  `tests_volet` ×2 (`brick-segment-list.js`, page des utilisateurs) ; `tests_surfaces.TrackLanesTest` (`earlier`,
  `later`) ; `tests_touch` (deux règles `:hover`) ; `tests_light_inputs` (`ObjectGrant`) ;
  `tests_process_pipeline…fusion…` pour `transcriber_01` (constat du 21/12).

**Marche 7** — décision de Fabien : la voie (a), le plan d'essais porte aussi les réglages de pré- et
post-traitement (avec/sans une étape, plusieurs valeurs d'un réglage), pour toute app et le monde Lab.
Mesuré avant d'écrire, consigné à `WAMA_QUALITE §10.12.1` « Marche 3 » : la règle écrite le 09/12 couvre tous
les réglages qui diffèrent dans les lots réels ; 2 lots sur 35 seulement sont le produit de leurs valeurs ;
garder la liste dans la colonne du réglage demande une migration non additive par réglage. ⏳ Rien n'est écrit
avant la réponse de Fabien sur l'endroit où la source garde ses listes.

## §SUITE — 2026-12-25 (fin de nuit), « CARDS NÉES POSÉES EN PLACE, ANONYMIZER REJOUÉ » — 🔄 écrit, gardé, relu deux fois à neuf ; geste navigateur NON joué — 🔚 jouer `composer.family_gestures` carte libre, puis mesurer la card ajoutée sans entrée

Demande de Fabien (25/12) : « Wama est relancé, tu peux rejouer la détection des 2 cards. Puis on revient au Composer ». Commits `0303e7c2e` puis `36206e6ec` (corrections de la relecture à neuf), non poussés.

**1. Anonymizer — détection rejouée sur #6857 et #6858** (copie et photo avant/après ; `ROADMAP §17quater`, « Éprouvé en service le 2026-12-25 »). #6858, « le visage de la petite fille vêtue de rouge » : le plan porte la marque du contenant décrit, mêmes 7 détections, visages estompés 5 → 1 (celui de la fillette), pixels changés 2,4 % → 0,16 %, rien dans les cinq autres boîtes de visage ; la card le dit (« 4 détection(s) hors de … laissée(s) nette(s) »). #6857 (témoin, classes) : inchangée. ⏳ Écart vu, non corrigé (à la session de l'Anonymizer) : le document de détection garde le plancher le plus haut de ses modèles — l'avertissement « seuil sous celui de la détection » est faux pour les visages de #6858.

**2. Composer — « il faut la tenir à jour en js local, comme pour le reste, pas la page »** (décision du 24/12, `ROUTE §10.6`, bloc « 🔄 Les cards NÉES se posent en place »). Le rechargement entier après le ▶ d'une étape qui fait naître des cards dérivées devient le repli : la brique de file lit la page en arrière-plan, en prend les lots rangés sous la card et les pose à la suite de la card ; repli et accordéon des lots sont rejouables. Replis gardés (rechargement, une fois) : lot de la card changé, page refusée, card née en cours, lot à remplacer où l'on est entré.

**Mesuré.** Classe `APollSaysTheLotOfItsElementTest` : 8 tests verts ; 23 contre-épreuves en mémoire, toutes rouges. Périmètre (24 modules du commun qui lisent ces fichiers, plus les gardes transverses) : 1 388 tests, 10 rouges, aucun ne lit un fichier de cette session — `tests_downloads.TimedLyricsAreTakenAwayAsSubtitlesTest`, `tests_codegen_lot.CheminDeLotTest` (suppression de lot), `tests_domain_page.TheNightlyGesturesSweepEveryDomainTest` (trois scénarios d'autres sessions), `tests_surfaces` (`TrackLanesTest`, `SurfaceLayoutTest` ×2, `LayoutInterfaceTest`), `tests_ui_bricks_page.PageBrickTest` ×2, `tests_mecanismes_scan.OneFileOneOwnerTest` : à leurs sessions (agencement, pistes, registre des briques, sous-titres).

**Relu à neuf deux fois.** Avant le premier commit : le geste navigateur était sauté en silence (le témoin n'a de lot qu'à l'ouverture de la page) et une card née en cours restait figée — corrigés. Sur `0303e7c2e` : l'entrée d'une card lue « le lot d'abord » à côté de la règle du retrait, la marque « une fois » jamais levée, une page lue avant un retrait posée après lui — corrigés dans `36206e6ec`, qui n'a pas été relu à neuf.

**Restes de CETTE session (au Composer), écrits à `ROUTE §10.6`.**
- 🔴 Le geste navigateur de `<app>.family_gestures` (pose en place) n'a PAS été joué : la carte graphique a été prise toute la nuit. Rien n'a donc vu la chaîne réelle (HTML servi, lecture du document, pose). Les scripts sont SERVIS depuis leur écriture : en cas de défaut la brique retombe sur le rechargement.
- ⏳ Une card AJOUTÉE dans la page n'a pas d'entrée de file et le suivi ne dit rien sans lot : ajouter un morceau, le lancer, séparer SANS recharger ne montre aucune piste (antérieur à ce chantier ; à mesurer au navigateur, puis à corriger — c'est le scénario de la demande).
- ⏳ Card née en cours : deux rendus au lieu d'un ; lot posé trop profond ouvert ; card source non redemandée ; naissance sur une card au repos ; branches sans assertion (liste au domicile).

**En attente de Fabien** (inchangé) : « ne pas rejouer » sur un LOT, par fille ou pour le lot ; périmètre de la marque `described` ; formes d'onde du mixeur ; SAM en complément de Demucs après les installations. Les copies d'avant relance (pistes du 24/12, images du 25/12) sont retirables quand le résultat est vu.

## §SUITE — 2026-12-25 (matin), « POSE EN PLACE JOUÉE AU NAVIGATEUR » — ✅ composer et transcriber verts, contre-épreuve rouge — 🔚 mesurer la card AJOUTÉE dans la page (sans entrée de file), puis la corriger

Suite du bloc « CARDS NÉES POSÉES EN PLACE, ANONYMIZER REJOUÉ » : son 🔴 « geste navigateur non joué » est levé (carte libre à 10 h 47, services relancés à 10 h 43).

- **Joué** (serveur jetable de la session, compte de test) : `composer.family_gestures` et `transcriber.family_gestures` verts, avec les quatre verdicts de la pose — même page, lot à la suite de SA card, lot rangé sous une de ses cards, repli suivi sans marque retenue ; `composer.batch_actions` vert.
- **Contre-épreuve navigateur** : la pose neutralisée dans la page seule (le script servi réécrit à la volée, rien sur disque) → scénario ROUGE sur « même page : False », marque retenue ; script réécrit servi six fois.
- **Anonymizer** : les quatre verdicts de la pose verts, mais `anonymizer.family_gestures` ROUGE sur cinq 404 de l'image de son témoin (dossier d'entrée du compte de test). Antérieur à la pose : même rouge dans les rapports du 24/12 à 10 h 41. À qui tient ce témoin d'image (scénarios des surfaces) ; non corrigé ici.
- **Statut** : `ROUTE §10.6` et le registre des mécanismes passent de 🔄 à ✅ pour la pose ; les restes y demeurent, le premier en tête — une card AJOUTÉE dans la page n'a pas d'entrée de file et le suivi ne dit rien sans lot : ajouter, lancer, séparer SANS recharger ne montre aucune piste. NON mesuré au navigateur (il faut une génération puis une séparation réelles sur la carte) : c'est le point d'entrée de la suite au Composer.

## §CLÔTURE — 2026-12-25 (fin de matinée), « NOTES PAR TÂCHE, TIRAGE DE TRADUCTION, FLORES+ » — ✅ revérifié à neuf deux fois, commité ; vagues distantes en cours — 🔚 à la fin de la vague ILaaS, relancer le script des vagues pour les paires en échec, puis commiter le rapport de traduction

**Livré** (local, non poussé) : `2379713d9` (relecture à neuf de `c74cb01d2` : famille d'une tâche
déclarée une fois, `measures.TASK_FAMILIES`, demandée par `select_model` pour le select d'une app comme
pour le service ; espace d'items DÉCLARÉ par la note, jeu et juge ; retrait des items communs qui garde
le spécialiste ; égalité jugée sur les items du rang ; bootstrap filtré et verdict gardé, tirage de
traduction 51 s → 0,4 s) et `0be361fdd` (seconde relecture à neuf : filtre à 30 items au moins, même
population jugée sur les items du rang, spécialiste ancré au classement, note complétée sous un autre
juge sans espace déclaré, juge dans la clé du verdict gardé). Détail et gardes : `WAMA_QUALITE §10.13`,
bloc « revérification ». `0be361fdd` n'a PAS été relu à neuf (chaîne arrêtée, cas de bord gardés par
mutation, `/reverif §0 bis`).

**Décision de Fabien (25/12)** : « phrases communes à tout le lot » — l'intersection se prend sur tout
le lot ; la comparaison par paire de modèles est écartée (classement non transitif). Consignée au
même bloc de `§10.13`.

**Preuves** : 190 tests du périmètre OK (après le dernier commit de code) ; contre-épreuves m25–m40,
16/16 rouges ; photos des tirages : famille seule → 192 tirages changés sur 7 005, tous de traduction,
vides inchangés (225 = 225) ; code de `0be361fdd` contre le précédent → 68 changés, tous de traduction,
dérive des notes en cours de vague ; filtre du bootstrap contre bootstrap complet sur 26 lots réels
figés : 0 différence. `check_docs` 0 cassée / 0 périmée sur 5 381 ; `check_redundancy` : aucune
trouvaille dans les fichiers de la session (la seule de `bench.py` date du 2026-11-26).

**Mesures FLORES+** : translategemma:12b (local) 28/28 paires, en-pl à 2 phrases en échec sur 1 012 après
une reprise (3 au premier passage : ces phrases-là). À 11:12 : Albert deepseek-v4-flash 28/28 ;
ILaaS gemma-4-31b et qwen-3.8-27b 25/28 (3 paires chacun à refaire) ; ILaaS mistral-small-4-119b
25/27 en cours ; Albert gpt-oss-120b démarré ; restent ILaaS mistral-medium et llama-3.1-8b, Albert
ministral-3-8b. Les vagues tournent dans la session qui clôt : elles s'arrêtent avec elle. Ne pas
lancer deux passages ILaaS en même temps (refus 503 vécus).

**Pendings système** : 🔴 relancer gunicorn + workers (le tirage sert `0be361fdd` seulement après) ;
migration LOCALE `model_manager 0039` (familles des notes de traduction, non versionnée, idempotente
avec le remplissage déjà fait) à jouer au `migrate` de la relance ; rapport
`wama/templates/includes/wama_rapport_translation.html` réécrit par les vagues : à commiter à leur
fin ; les copies JSON des notes réécrites (espaces d'items, familles) vivent dans le scratchpad de
la session.

**Laissé de côté (limites de la session)** : nombre d'items communs absent du rapport du tirage ;
coût de `common_items` non mesuré ; espace d'items non migré (voulu) ; tencent/hy-mt2, traducteur
spécialisé d'OpenRouter, non souverain, non mesuré ; 346 erreurs LiteLLM de deepseek en-fr (passage
d'avant, cause non écrite au journal). **Hérités** : admission au niveau dev, F5, proposition
d'identité, levier B, FreeLLM, règle du traducteur choisi à reposer à Fabien, #3199 ; le libellé
« Mes connexions » fait rougir un test de jeton de téléchargement (à l'auteur de `8d42dbca6`).

## §SUITE — 2026-12-25 (après-midi), « L'ASSISTANT DIT CE QU'IL FAIT, DOCUMENT DE SORTIE, EXPORT D'UNE DISCUSSION, RESTES DES CARDS NÉES » — commité `5d419502f`, non poussé — 🔚 relancer, puis les six points à trancher ci-dessous

**Demande de Fabien** (trois livrables, sous `/implementation`) : finir les restes des cards nées posées
en place ; améliorer l'assistant à partir d'un concile vu de l'utilisateur (discussion n° 52, lue par sa
structure seule — outils appelés, verdicts, durées ; son contenu est privé et n'est écrit nulle part) :
« plus agile, explique mieux ce qu'il fait plutôt que de rester muet, guide mieux et puisse renvoyer un
document de sortie » ; exporter une discussion entière depuis la page des discussions.

**Livré, un commit (`5d419502f`, 34 fichiers)** — le détail vit à son domicile, pas ici :
- **L'assistant** → `WAMA_HARNESS §9`, « Relevé du 2026-12-25 » (sept défauts mesurés, leur correction,
  les limites) et la ligne d'état du chantier 4 : le tour DIT ce qu'il fait (événement `progress`, marque
  du tour), les tours d'une discussion se rangent un par marque et le second sait que le premier court,
  une seconde vague ne part pas pendant la première, un arbitre nommé refusé l'est AVANT la vague avec
  les clés ouvertes proches, un couloir muet n'est plus redemandé, des arguments illisibles sont dits,
  Claude Code reçoit une longue consigne par l'entrée standard, la coupe d'une vague passée renvoie au
  fichier.
- **Le document de sortie** (outil `make_document`) et **l'export d'une discussion** (bouton ⬇ commun,
  quatre formats) → `ROADMAP §19.5`, puce « EXPORTER une discussion entière ». Un seul rendu :
  `document_export.render_text_document`.
- **Cards nées posées en place** → `ROUTE §10.6`, « Quatre restes soldés le 2026-12-25 (après-midi) » :
  la card posée nue dans la page, le lot trop profond, la page sans stockage de session, la lecture de
  page abandonnée après 90 s.

**Mesuré dans cette session**
- Périmètre du commun après la dernière écriture de code : **1 963 tests, 10 échecs et 1 erreur, aucun de
  cette session** — par nom : `TimedLyricsAreTakenAwayAsSubtitlesTest` (erreur), `PageBrickTest`
  (prose `queue_front`), `CheminDeLotTest…stale_instance`, `TheNightlyGesturesSweepEveryDomainTest`,
  `TrackLanesTest`, `OneFileOneOwnerTest`, les deux de `NoTemplateRecopiesItsMenuEntryTest` (gabarit des
  sorties de rôle, non touché ici), et les trois sous-cas du budget de langue — passagers : rejoué seul
  juste après, `check_identifier_language` rend « les trois budgets sont tenus, sans marge », et aucun
  symbole de ce commit n'y figure.
- **39 contre-épreuves en mémoire, toutes rouges** (10 pour les cards nées, 29 pour l'assistant et les
  documents) ; trois gardes d'abord aveugles, renforcées puis rejouées (un sous-agent qui écrit la marque
  du tour ; le refus d'un document vide ; le suivi d'un tour dit par la seule réponse du serveur).
- **Navigateur, serveur jetable, carte graphique libre** : `common.discussions_page` **9/9** (⬇ de la
  tuile, attente parlante) et sa contre-épreuve rouge (6/9) ; cards nées **vertes sur composer et
  transcriber** ; contre-épreuves rouges (card nue : « restée sans entrée » ; lot profond : « ouvert »).
  ⚠ La première page servie par un serveur à froid dépasse les 45 s d'ouverture du scénario (composer,
  transcriber) : une exception, pas un verdict — rejouée serveur chaud.

**Pendings système**
- 🔴 **Relancer gunicorn, les workers, la passerelle Discord et le serveur MCP** (geste de Fabien) : le
  Python de ce commit ne sert qu'après. Déjà servi : le JS du chat et des files (il tolère l'ancien
  serveur — sans événement `progress`, l'attente reste le mot d'avant). Le bouton d'export ne s'affiche
  qu'une fois sa route servie (gabarit gardé).
- Non poussé.

**À trancher par Fabien (choix pris par défaut, chacun réversible)**
1. Un couloir distant qui répond reprend les tâches d'un couloir muet : tous les avis peuvent alors venir
   d'UN modèle — le résultat le dit (`one_model`) ; la règle « deux modèles au départ d'un concile » est
   inchangée. Garder, ou refuser la vague ?
2. Un message envoyé pendant une réponse démarre un second tour, qui sait que le premier court, et la page
   suit les deux. L'alternative est « un seul tour à la fois par discussion » (`ROADMAP §19.5`, point 3).
3. Une seconde vague de sous-agents est refusée tant qu'une première court dans la même discussion.
4. La coupe d'un résultat passé reste brute (décision antérieure), sauf pour une vague de sous-agents,
   dont la coupe renvoie à `make_document`.
5. Les lignes « ce que je fais » et les marques de tour ne vivent que sur le web : Discord et l'API v1
   restent muets pendant un tour (⏳ au chantier 4).
6. `make_document` écrit sans demander d'accord (un fichier de plus dans les fichiers du compte, privé).

**Restes de cette session (à elle)** : `docs/dev/briques.md` porte mes entrées dans l'arbre mais n'est pas
commitée (dérivée, périmée par d'autres sessions : à qui la régénère) ; aucune relecture à contexte neuf
n'a été lancée sur `5d419502f` (ni sur `36206e6ec` et `afd327a1c`, hérités) ; restes des cards nées,
dits à `ROUTE §10.6` (2 — inscription commune du suivi, à la session du portage des apps ; 3, 5, 6, 7 et
le reste du 9). **Non traité** : le plancher de confiance du document dans l'Anonymizer (le plus haut des
modèles, d'où un avertissement faux pour les visages) — déjà consigné, à décider avec le périmètre de la
marque « décrit ».

**Vu, pas à moi** : un fichier JavaScript non suivi à la racine du dépôt, daté du 20/12 ; les deux rouges
du gabarit des sorties de rôle ; `doc_facts --check` dit deux blocs périmés (aller-retour des manifestes,
doc des briques). En route, deux tests de `tests_claude_subscription` allégés — l'un était rouge avant
(la porte de confidentialité tournait en process sous un `subprocess.run` remplacé).

**Contrôles attendus au prochain /reprise** : `tests_delegation`, `tests_assistant_surfaces`,
`tests_assistant_stream`, `tests_assistant_voice_js`, `tests_claude_subscription`, `tests_downloads`,
`tests_tool_effects`, `tests_tool_result_budget`, `tests_queue_delete_contract` verts ; les rouges nommés
ci-dessus sont ceux d'autres chantiers ; après relance, `common.discussions_page` se rejoue sur le serveur
en service.

## §CLÔTURE — 2026-12-25 (soir), « NOTES, BANCS DE TRADUCTION, TIRAGE PAR PAIRE DE LANGUES » — ✅ livré, revérifié deux fois à neuf — 🔚 relancer gunicorn + workers, puis lire les vagues FLORES+ à leur fin

**Livré** (domicile : `WAMA_QUALITE §10.13`, bloc FLORES+) :
- `4cd7eabf4` — le traducteur se tire par COUPLE de langues (`select_model(item_group=)`, `measures.translation_group`) ;
- `03887dd13` — une phrase en panne (503, limite de débit, délai) se refait par tours espacés avant la note ;
- `362dd5785` — le traducteur d'une card reste « auto » au lancement (`options_auto="silent"`) : l'étape le tire avec la paire qu'elle lit ;
- `ae44a60ae` — 1ʳᵉ relecture à neuf : le temps appris ne compte que la réponse retenue, une paire n'a qu'un nom (`bench.pair_group`), « par qui » se lit une fois (`internal_quality.group_carriers`) ;
- `ab41782fe` — 2ᵉ relecture à neuf : la garde du nom de paire couvre ses quatre lieux (cinq contre-épreuves rouges), deux paires de même nom sont refusées, la fiche des langues ne lit plus que les notes de traduction.
  ⚠ Ce dernier commit n'a pas été relu à neuf (fin de chaîne, `/reverif §0 bis`) : il ne contient que des cas de bord gardés par mutation.

**Réponse à « appliqué par cards et segments ? compte d'évaluation ? »** — FLORES+ est un BANC, pas un lot :
les notes vivent sur la ligne du MODÈLE (`ResultEvaluation`, une par modèle), se lisent sur la page des
rapports de traduction et sur la fiche du modèle. Le compte `wama_evaluation` ne sert qu'aux lots du
transcriber. Les modèles distants sont mesurés sous le compte qui porte leurs clés (`ACCOUNT_BOUND`).

**Vagues de mesure FLORES+ en cours** (tâches de fond de cette session, sous WSL ; elles s'arrêtent si la session se ferme) :
albert deepseek 28/28 · ilaas gemma-4-31b 28 (25 sans échec) · ilaas mistral-small 28 (26) · ilaas qwen-3.8 28 (25) ·
translategemma 28 (27) · ilaas mistral-medium 20/28 en cours · albert gpt-oss 2 paires (en-fr en reprise depuis 12:45,
Albert lent), les 26 autres sautées pour faire passer Ministral d'abord ; ensuite : Ministral, puis gpt-oss, puis
deepseek (réordonnancement demandé par Fabien) ; puis reprise des paires ILaaS avec échecs. llama-3.1-8b : pas encore commencé.

**Décisions ouvertes, à Fabien** (aucune n'est bloquante) :
1. une clé `language_pair` pour une card qui porte SES deux langues (`translator_01`), ou `silent` seul ;
2. (A) une phrase en panne à tous les tours entre encore dans la note, avec la durée de son dernier échec ;
3. (B) la reprise par tours devient une brique commune (bancs OCR et code) ;
4. (C) la boucle d'Ollama (HTTP 500) est refaite à chaque tour ;
5. le repli du tirage par paire : essayer d'abord la même langue cible ?

**Restes de cette session** : régénérer `imager_01` une fois le réglage « Style » d'une autre session commité
(sa régénération l'aurait emporté) ; commiter `wama/templates/includes/wama_rapport_translation.html` à la fin des
vagues ; la migration `model_manager 0039` n'existe que sur la base locale (migrations non versionnées).
**Hérités, pas de cette session** : `describer_01.tests_pipeline` en `ImportError` (le module des workers manque à la
jumelle) ; `doc_facts` : le bloc « roundtrip » est périmé par le travail en cours d'une autre session.

**Contrôles mesurés à la clôture** : 289 tests OK (bancs, mesure interne, mesures, traducteur, activité vocale,
langue des identifiants, modèles inutilisés, options de modèle) ; `check_docs` 0 cassée / 0 périmée sur 5408,
0 cible distincte ; `check_redundancy` 190 trouvailles, aucune née de cette session ; `check_skills` 0 défaut,
`implementation` promu (n=2), leçon « une garde, chacun de ses lieux » ajoutée à `/contre-epreuve §1`.

## §CLÔTURE — 2026-12-25 (nuit), « LE RAG QUAND LA SOURCE DISPARAÎT (D6) » — ✅ livré, relu trois fois à neuf, commité, non poussé — 🔚 relancer, puis jouer les gestes ⑦⑧ et trancher deux points RAG

**Périmètre** : la règle `WAMA_MEMORY §7ter` « Quand la source disparaît » (carte C1–C7, avis du
concile, décisions D0–D6). Fabien, le 2026-12-25 : « Oui pour les trois » — Q1 A (le texte gardé
`adhoc:` part d'office à l'effacement RGPD), Q2 A (gestionnaire de fichiers et médiathèque DISENT et
proposent « retirer aussi du RAG », case décochée ; le préavis de rétention liste les documents), Q3 A
(« Mon RAG » marque « source disparue » avec « Retirer », jamais d'office), et la confirmation dit
« partagé avec N ».

**Commits (non poussés, dans l'ordre)** : `eb7065ee9` (carte + concile) · `94e14edc4` (D6) ·
`8fbd26031` (1ʳᵉ relecture à neuf : dossier connecté jamais marqué disparu à tort, lecture sous
`is_path_allowed` — un compte faisait parcourir le dossier d'un autre —, médiathèque ne propose que si
le fichier PART, propositions de partage comptées, refus dit) · `eef250850` (2ᵉ : point de montage
distant VIDE = tombé, compte du préavis sans les cards cédées, dossier connecté non parcouru, test
périmé de `tests_assistant_reach` depuis `3c37ee72c`) · `6d3b0da1c` (3ᵉ : le retrait dit les
DOCUMENTS — la route rendait des fragments —, pause de remontage dans `live_mount_path`,
`is_mounted` = `os.path.ismount`). ⚠ `6d3b0da1c` n'a pas eu sa propre relecture à neuf (petit,
chaque branche contre-éprouvée) : à relire si l'on y revient.

**Contrôles mesurés (2026-12-25)** : périmètre 1 472 tests (26 modules) puis, après les deux
dernières corrections, 264 tests OK (`tests_assistant_reach`, `tests_released_files`,
`tests_retention`, `tests_light_inputs`, `accounts.tests_limits`, `accounts.tests_connections`,
`wama.filemanager`). Rouges ÉTRANGERS, nommés : `tests_account_tier` (`draw_snapshot.py:265`,
`4cd7eabf4`), `tests_tool_api_coverage` (`add_to_avatarizer`, port `work`), trois
`media_library…LateBindingTest` (vtt), `tests_mecanismes_scan.OneFileOneOwnerTest` (fichiers
d'autres sessions), `tests_volet` ×2 (`brick-segment-list.js`, aside), `tests_preview_entry`
(`wama-queue-*.js`). Contre-épreuves : 5 + 6 + 4 mutations en processus, toutes rouges sur leur
assertion. `check_docs` 0 cassée / 0 périmée sur 5 408 ; `check_redundancy` 190, aucune dans mes
fichiers ; aucun identifiant français neuf.

**Pendings** :
- 🔴 relancer gunicorn + workers + beat + passerelle Discord + serveur MCP (route `rag_retirer`,
  `api_rag_from_files`, outils `manage_user_file` / `manage_media_asset` / `list_my_rag`, préavis).
- ⏳ gestes navigateur `common.released_files` ⑦ (gestionnaire) et ⑧ (« Mon RAG ») : 🔄 écrits,
  PAS joués.
- ⏳ décisions de Fabien (`WAMA_MEMORY §7ter`) : après une CESSION, le texte gardé du DÉPOSANT n'est
  pas lu par l'effacement RGPD ; un même texte téléversé à part sur « Mon RAG » part aussi ;
  « Retirer de la médiathèque » du menu « … » d'une card sans question RAG.
- ⏳ restes de la 3ᵉ relecture (`§7ter`) : un remontage qui échoue rend encore le point vide
  (préexistant) ; CIFS local ; compte du préavis borné à `EXPIRATIONS_READ_MAX`.
- Pousser les cinq commits : décision de Fabien.

🔚 **POINT D'ENTRÉE** : relancer les services, jouer `run_nightly_tests --id common.released_files`
(gestes ⑦⑧) sur le compte de test, puis trancher les trois points RAG ci-dessus.

## §SUITE — 2026-12-26 (nuit), « REVÉRIFICATION À NEUF DE L'ASSISTANT QUI DIT CE QU'IL FAIT » — ✅ `5d419502f` relu trois fois à neuf, corrigé, commité, non poussé ; 🔄 écrit, pas joué en service — 🔚 relancer web, workers et passerelle, puis rejouer les gestes navigateur

**Périmètre** : la demande de Fabien du 2026-12-25 au soir (« /reverif complète. Tout doit être
parfaitement aligné, universel, schéma-driven ») sur `5d419502f` (le tour dit ce qu'il fait,
`make_document`, export d'une discussion, restes des cards nées). Détail et gardes :
`WAMA_HARNESS §9`, « Relevé du 2026-12-25 » (blocs « Revérification à neuf du même jour » et
« Seconde relecture à neuf »).

**Ce qui a été fait** — deux relecteurs sans le raisonnement de la session sur `5d419502f`, un
troisième sur la correction (`9a5c05950`) ; chaque écart confronté au code avant d'être corrigé.
- *Première correction (`9a5c05950`)* : une marque de tour n'est crue que tant que SON tour donne
  signe de vie (un tour tué par une relance ne bloque plus sa discussion) ; la marque est posée
  par le moteur pour toute surface qui ouvre un tour (web, passerelle, API) ; la note d'ouverture
  ne cite qu'un tour qui fait quelque chose ; le motif d'un modèle refusé vit dans la porte
  commune ; un rapport vide n'écarte pas son couloir ; des avis d'un seul modèle ne font pas un
  concile ; une vague trop longue nomme le document ; le lien du fichier rendu se montre dans le
  chat ; `make_document` ne joint pas une autre discussion dans un lieu partagé ; une entrée sans
  lot suit ses cards nées.
- *Seconde correction (le commit qui porte ce bloc)* : un seul avis rendu sur plusieurs demandés
  n'a ni arbitre ni vote ; un vote écarté ne s'exporte plus « aucune voix » ; retirer la marque
  n'est jamais une raison de perdre la réponse ; le verrou des marques a son jeton ; les deux
  listes de formats de texte restent deux déclarations (deux lectures opposées des relecteurs,
  la plus sûre retenue) ; l'entrée sans lot prend le numéro de lot que le serveur lui donne.
- 23 mutations en cinq jeux, toutes rouges. La seconde correction n'a PAS été relue à neuf.

**Contrôles mesurés** : périmètre et gardes transverses, 1186 tests puis les modules rejoués
après chaque écriture ; `check_docs` 0 cassée sur 5418 ; `doc_facts --check` propre ;
`check_identifier_language` 1300/1300 noms de tests, 2523/2523 code, aucun nom neuf de la
session. **Un rouge étranger** : `tests_downloads.TimedLyricsAreTakenAwayAsSubtitlesTest` — la
jumelle `composer_01` déclare deux briques de surface que le registre refuse, ses surfaces ne se
chargent plus : à régénérer par le chantier de l'agencement.

**Pendings système** : 🔴 relancer gunicorn, les workers et la passerelle Discord (le Python de
`9a5c05950` et du commit de ce bloc n'est pas servi) ; puis rejouer `common.discussions_page`,
`composer.family_gestures` et `transcriber.family_gestures` — non rejoués, la carte graphique
était prise ; rien n'est poussé.

**À trancher par Fabien** (`WAMA_HARNESS §9`, « À trancher ») : (d) des avis d'un seul modèle —
rendus sans conclusion (retenu), ou conclus par un arbitre d'un autre modèle ; (e) Discord
pendant un tour : « écrit… » seul, ou un message d'étape ; (f) `read_discussion` dans un lieu
partagé ; et les trois d'avant (second tour pendant une réponse, seconde vague refusée, accord
avant `make_document`).

**Restes de la session, consignés à leur domicile** (`WAMA_HARNESS §9`, Limites 5 et 6) : le
verrou d'écriture d'une entrée de cache existe en deux copies de même règle (mémoire de
lancement, marques d'une discussion) — une brique commune à extraire ; la marque d'un tour est
rangée par lieu et non par fil ; `doing` n'est pas vidé après un outil ; la porte d'un modèle
admet plus que la liste des clés proches ; le chat et la passerelle ne lisent pas la même
déclaration d'un fichier rendu.

## §SUITE — 2026-12-26 (nuit, après relance), « GESTES NAVIGATEUR DE L'ASSISTANT REJOUÉS » — ✅ trois scénarios verts en service — 🔚 trois décisions de Fabien (`WAMA_HARNESS §9`, « À trancher » d, e, f)

Suite du bloc « REVÉRIFICATION À NEUF DE L'ASSISTANT QUI DIT CE QU'IL FAIT ». WAMA relancé par
Fabien ; supervision : neuf services, aucun en retard sur le dépôt.
- `composer.family_gestures` et `transcriber.family_gestures` : verts (cards nées posées en place).
- `common.discussions_page` : 12/13 puis 13/13. Le rouge venait du SCÉNARIO, pas de la page : le
  geste d'export comptait les liens, or le bouton principal porte lui aussi un format. Il compare
  désormais les formats offerts aux formats déclarés, par leurs valeurs ; contre-épreuve rouge
  (un format déclaré que la page n'offre pas → ce geste seul, 12/13).
- Restes inchangés : ceux du bloc précédent (seconde correction non relue à neuf ; brique commune
  du verrou de cache ; jumelle `composer_01` à régénérer, chantier de l'agencement).

## §SUITE — 2026-12-26 (nuit), « MONDE DATA : REVÉRIFICATION À NEUF DES PRÉALABLES DU DATA ANALYZER » — ✅ deux relecteurs neufs, écarts corrigés ; 🔚 partage des classeurs, puis card et lot universels, puis la page (Fabien, 2026-12-26)

**Périmètre** : `/reverif` de Fabien sur les commits `3b154a04b` … `122041e96` (jonctions, impulsions, outil de
l'assistant, fenêtre d'un enregistrement et son graphe). Aucun modèle touché, aucune migration.

**Corrigé** (détail aux domiciles, `WAMA_DATA_WORLD`) :
- une colonne nommée `b` faisait grouper la courbe par ses VALEURS et non par le temps, sans rien dire ;
- `.csv` et bases SQL ne rendaient pas la même courbe (valeur manquante, dernier échantillon) : comparés désormais ;
- le temps continu de deux segments mis bout à bout pouvait reculer d'un arrondi, et le calcul suivant le refusait ;
- l'assistant nommait des bases (« P01_ville » dit un participant) : il les compte. ❌ Annulé le jour même
  par Fabien : les bases se nomment, et le réglage de confidentialité du profil décide (ci-dessous) ;
- le graphe : un refus se lit, ce qui n'est pas tracé se dit, la fenêtre se relit en lecture et à l'agrandissement.

**Mesuré** : `wama_data` 1129 tests, sous Windows et sous WSL ; scénario `wama_data.timeseries_window` 18/18 en
navigateur (serveur jetable sous Windows) ; onze contre-épreuves rouges ; `check_docs` 0 / 5418. La lecture du motif
d'un refus, qui vivait dans l'envoi de fichiers, est partagée (`WamaApp.jsonOrReason`). ⚠ Le disque D: de WSL est tombé vers 00:36
(quatre suites lancées à la fois à côté des bancs d'une autre session, cause probable, non prouvée ; deux au plus
désormais), WSL a été relancé à 00:52. À refaire si besoin : les bancs de traduction interrompus alors.

**Relu une troisième fois** (`48626544b`) : la correction des signaux lents créait de fausses impulsions au bord des
pertes de signal, un geste long empilait les lectures au serveur, une colonne absente choisie par l'emplacement
faisait refuser la fenêtre, deux bases du même nom comptaient pour une. Corrigés ; scénario 19/19, cinq
contre-épreuves de plus. Cette dernière correction n'a pas été relue à neuf. ⏳ Le balayage des fichiers témoins
n'attend 24 h que dans le dossier temporaire : dans les dossiers des comptes de test, il peut retirer le témoin
d'un scénario joué au même moment par une autre session (jamais un média d'utilisateur).
✅ **Tranché par Fabien (2026-12-26)** : un nom de base suit le réglage de confidentialité du profil, à la porte
commune, comme tout ce que l'assistant lit ; `describe_databases` nomme de nouveau les bases, et la porte lit les
noms écrits à tirets bas (`WAMA_DATA_WORLD §13.20`).

**Rouges d'autres sessions** : `tests_downloads…test_every_step_of_dated_words_is_offered_as_subtitles_by_the_card_and_the_lot`
(cause non cherchée) ; `tests_domain_page…test_the_instruments_read_cards_in_the_shown_pane` — quatre
lectures de cards dans la page entière (`ui_smoke.py`, `ui_smoke_matching.py`, `ui_smoke_preview.py`,
`ui_smoke_surfaces.py` ; commits `2b7bc07cf`, `161cfb02e`, `194c5ea92`, `cf3d5690e`).

**Reste, dans cet ordre (Fabien, 2026-12-26)** : 🔚 (1) le partage des classeurs (étape 3, `WAMA_COLLABORATION §4.9`) ;
(2) la refonte de la card et du lot universels, puis l'étape 4 des classeurs (✅ (1) et l'étape 4 livrés le 2026-12-26) ; (3) la page du Data Analyzer. Sa
première version est une page de file comme les autres apps communes, avec tout ce qui est consigné à son sujet ;
son aperçu (Q9, l'Explorer en premier onglet) attend l'organisation du pipeline et la card universelle.

## §CLÔTURE — 2026-12-26 (nuit), « QUALITÉ : ÉCHECS COMPTÉS, REPRISE DES LOTS, PAGE DES LANGUES (décisions 2 à 6 du 25/12) » — ✅ livré, relu trois fois à neuf, commité, non poussé — 🔚 WSL ne lit plus `/mnt/d` : à réparer par Fabien, puis relancer WAMA

**Périmètre** : décisions de Fabien du 2026-12-25 au soir (`WAMA_QUALITE §10.13`, bloc FLORES+).
Commits : `4989579f0` (livré), puis trois relectures à neuf corrigées — `bcd77696f`, `7c9c8e9d2`,
`4fb2966b0`. ⚠ `4fb2966b0` n'a PAS été relu à neuf (chaîne arrêtée : ses écarts sont corrigés et
tenus par dix contre-épreuves rouges ; un quatrième relecteur reste possible).

**Ce qui sert (après relance)** :
- (2) un échec de card est GARDÉ et compté par modèle : `run_outcome.failure_counts`, ligne « Échecs »
  de la fiche de qualité. Une seule règle d'attribution (`task_skeleton._executed_models`) : une
  réussite nomme les modèles de ses étapes jouées, un échec ceux de son étape et garde en `servis` ceux
  qui ont servi avant lui (leur exécution compte, pas l'échec) ; la version nomme comme le signal.
- (3) la reprise des échecs PASSAGERS en fin de passe d'un LOT (`batch_plan.retake_failures`) : même
  réglage que les évaluations (`WAMA_FAILED_RETRIES`, défaut 3, page des réglages), dite en fin de passe ;
  mode du geste relu dans sa note (`set_mode` la réécrit) ; « Tout arrêter » ne relance rien.
- (5) le repli d'une paire peu mesurée est DIT (`notice`, attaché au modèle qu'il nomme) ;
  page `/common/languages/`, registre `languages`, outil `list_languages`.

**Tests** (sous `venv_win` : WSL ne démarre plus de processus) : 543 tests des modules touchés,
4 rouges nommés, aucun à moi — `tests_identifier_language` (course avec les fichiers de tests d'autres
sessions, VERT rejoué seul), `test_no_glue_composes_its_output_place_by_hand` (glu `_restore_face` de
l'avatarizer, préexistant), `test_the_exported_manifest_is_the_one_of_the_corpus` (imager :
`manifests/apps/imager.json` modifié par une autre session le 25/12 à 16 h 17), `test_the_fusion_…`
(`transcriber_01`, jumelle inchangée depuis le 28/11). Contre-épreuves : 7 puis 10, toutes rouges.

**Infra** : depuis ~00 h 40 le 26/12, WSL rend « Input/output error » sur `/mnt/d` (dmesg :
`dxgkio_escape: Ioctl failed: -22`). Les processus déjà lancés tournent (gunicorn, gateway, MCP) ; aucun
nouveau ne démarre. Réparer = redémarrer WSL = arrêter WAMA : geste de Fabien.

**Mesures en cours** : la vague Ministral (Albert) a buté sur la limite de débit PAR MODÈLE d'Albert et
a REMPLACÉ en-fr réel (53 → 1 012 échecs) ; note `ResultEvaluation` 2758 : fr-en réelle (chrF 66,84),
dix paires à 0. Ministral n'est PAS relancé. llama-3.1-8b (ILaaS) : 11 paires restantes (en-nl, puis
pl, pt, ru, tr, zh dans les deux sens) ; gpt-oss-120b pas commencé.

⏳ **À trancher par Fabien** (`WAMA_QUALITE §10.13`, « Vécu dans la nuit du 25 au 26/12 ») : (1) ranger
ou non une paire dont aucune phrase n'a eu de réponse pour une raison passagère ; (2) ces échecs de
fournisseur comptent-ils dans le taux d'échec du modèle ; (3) retirer de la note 2758 ses dix paires
à 0 en attendant la remesure. Plus les remarques non tranchées des trois relectures (même section).

**Restes** : geste navigateur `common.languages.ui` écrit, pas joué ; gabarit du rapport de traduction
à commiter à la fin des vagues ; `imager_01` à régénérer ; migration LOCALE `model_manager 0039`.

**Pendings système** : réparer WSL, puis relancer gunicorn + workers + beat (+ Discord, MCP) pour
servir `4fb2966b0` ; push = Fabien.

**Contrôles attendus au prochain /reprise** (mesurés cette nuit, sous Windows) : `check_docs` 0 cassée,
0 périmée sur 5418 ; `check_redundancy` 190 trouvailles (aucune sur mes symboles) ; `doc_facts --check`
périmés : mecanismes, outils, roundtrip, wama_data, dev-briques — tous par le travail en cours d'autres
sessions (`mecanismes.py`, `tool_api.py`), ma seule ligne (`card_left`) commitée. `manifest_export
--check` NON joué (WSL).

## §PALIER — 2026-12-26, « ORDONNANCEUR DE LOT, MARCHE 7 : PLUSIEURS VALEURS DE TOUT RÉGLAGE (voie 1), livrable 1 sur 3 » — 🔄 entrée commune élargie, gardée, sans effet sur la base ; ⏳ lecteurs du Transcriber, puis le changement de type des colonnes WAMA ARRÊTÉ — 🔚 livrable 2

**Décision de Fabien (2026-12-26)** : la voie 1 — les listes d'un réglage de pré-/post-traitement vivent
dans la colonne du réglage, convertie en JSON, comme le modèle (`backend`, 21/12). Domicile :
`WAMA_QUALITE §10.12.1`, « Ce que la voie 1 exige, et l'ordre retenu ».

**Livrable 1 (ce palier)** — rien ne change pour un réglage existant (photo avant/après sur la base
réelle : 24 modèles de card, la porte, les plans de tous les lots — 0 différence) :
- `param_schema` : `SEVERAL_TYPES`, la déduction de `Param.several`, `posted_several` typé, les refus
  valeur par valeur ; `auto_model.several_values` garde le type ; `batch_views._within_choices` ;
- `derived_cards.effective_combination` (deux combinaisons qui font la même chose = une variation) ;
  `batch_plan.variation_steps` (une étape imposée en partie est jouée par les variations) ;
- `card_chips` (« avec et sans ») ; `wama-params.js` (choix fixe en vue sobre, seconde case
  « Essayer avec et sans » d'un interrupteur, simple ou d'étape).
- Gardes ÉTENDUES, aucun fichier de test neuf : `tests_item_settings_contract.SeveralValuesOfAnySettingTest`,
  `tests_auto_model.SeveralModelsTest`, `tests_process_pipeline.WhatTheCardShowsTest` (2),
  `tests_detail_spec`, `tests_cap_from_js.SeveralValuesMenuTest` (2) ; douze contre-épreuves en
  mémoire, toutes rouges.

**Ce qui reste, dans l'ordre** : (2) les lecteurs du Transcriber sûrs devant une liste ; (3) le
changement de type des cinq colonnes, validé dans un arbre à part, posé au signal de Fabien, WAMA
arrêté — une colonne booléenne lue par un champ JSON lève `TypeError` (`JSONField.from_db_value`) : ce
livrable ne se pose jamais dans l'arbre d'un WAMA en service. Les gestes navigateur de la ⚙ (cocher
« avec et sans ») s'écrivent et se jouent avec le premier réglage réel, au livrable 3.

**Phasage dit à Fabien (réversible)** : la ⚙ ne coche pas encore plusieurs valeurs d'un nombre, d'un
curseur, de boutons radio ni d'un interrupteur en deux pastilles ; le serveur les accepte.

**Rouges vus, pas de cette session** : `tests_display_format…test_no_duration_is_written_by_hand_outside_the_brick`
(six fichiers d'autres sessions) ; `tests_process_pipeline…exported_manifest…` (`imager`, manifeste
d'une autre session) et `…fusion_is_one_common_step…` (`transcriber_01`, jumelle non régénérée).

## §PALIER — 2026-12-26, « ORDONNANCEUR DE LOT, MARCHE 7 (voie 1), livrable 2 sur 3 : LES LECTEURS DU TRANSCRIBER DEVANT UNE LISTE » — ✅ mesuré, deux lecteurs corrigés, gardé, sans effet sur la base — 🔚 livrable 3, au signal de Fabien, WAMA ARRÊTÉ

Livrable 1 : `6923bc258`. Mesuré sur le pipeline déclaré du Transcriber (`WAMA_QUALITE §10.12.1`,
« Ce que la voie 1 exige », point 2) : quel que soit celui des cinq réglages tenu en liste, toute
étape qui le lit est jouée par les variations — la glu des étapes ne reçoit jamais de liste et n'est
pas touchée. Corrigés : `result_evaluation._configurations` (libellé « oui + non », la liste était
cherchée comme clé) et le bilan de `asr_eval_corpus`. Gardes étendues :
`transcriber.tests_pipeline.TheBestVersionFusesTheVariationsTest`, `transcriber.tests_evaluation` ;
139 tests verts, deux contre-épreuves rouges.

**Reste — livrable 3, le changement de type des cinq colonnes** (`preprocess_audio`, `denoise_model`,
`level_speech`, `vad_mode`, `language_mode`) : préparé et validé hors de l'arbre en service, posé
WAMA arrêté (modèle + migration ensemble), puis `migrate` et relance par Fabien.

## §PALIER — 2026-12-26 (matin), « PARTAGE DES CLASSEURS » (`WAMA_COLLABORATION §4.9`, étape 3) — ✅ livré, joué dans le navigateur, commité, non poussé — 🔚 relancer, puis card et lot universels

**Décision exécutée** (Fabien, 2026-12-24) : partager un classeur partage ce qu'il contient, par le partage de tout
WAMA. Comportement complet au domicile ; code : `services/binder_sharing.py`, crochets de contenu de
`services/sharing.py` (`content_of`, `follow_content`), colonne `ObjectGrant.through_binder` (migration 0082, additive,
jouée sur la base).

**Mesuré** : suites du partage, des lots, des outils, des registres et du RAG vertes ; onze contre-épreuves rouges ;
`common.binders` 17 gestes sur 18. Le geste rouge est la console : deux cards d'un autre scénario
(`temoin_lot_nocturne_1` et `_2`, compte de test) dont les fichiers n'existent plus. Il restera rouge tant qu'elles
sont dans la file de ce compte.

**À relancer** : web, workers, Discord, MCP.

**Relu à neuf deux fois** : `ef91f9a4e` corrige le livrable, puis un second relecteur a trouvé dans cette correction un
défaut bloquant et une règle posée contre une décision de Fabien (l'accord du niveau étendu à toutes les familles à
auteur) ; `87f4d8c04` les corrige. Un troisième, sur ce commit, a trouvé un défaut d'origine : ce qu'on classait dans
un sous-classeur retiré à une personne lui était donné. Corrigé à la cause (`e0a65b093`, `_cut`). Un quatrième, sur
cette correction, y a trouvé une fausse trace de retrait (portée élargie) et deux cas rares, corrigés et gardés. Cette
dernière correction n'a pas été relue à neuf. Détail au domicile.

**Reste, dans l'ordre de Fabien** : 🔚 (1) la refonte de la card et du lot universels, puis l'étape 4 des classeurs
(« Tout lancer », ✅ 2026-12-26, `7e6b51969`) ; (2) la page du Data Analyzer, en page de file, sans aperçu.

## §SUITE — 2026-12-26 (matin), « TROIS DÉCISIONS DE L'ASSISTANT, RELEVÉS SOLDÉS, LIGNE DE TÂCHE QUI MÈNE À SA CARD » — commité, pas en service — 🔚 relancer (web, workers, passerelle Discord), puis jouer `common.preview_layout` et `common.preview_chat_job`

Demande de Fabien (« Ok pour tes trois avis, implémente-les […] corriger et aligner ce que tu
signales »). Domicile du détail : `WAMA_HARNESS §9`, bloc « Trois décisions prises ».
- **Décidé et fait** : l'arbitre CHOISI conclut seul quand un seul modèle a rendu les avis ;
  Discord tient UN message d'étape mis à jour sur place ; `read_discussion` refuse dans un lieu
  partagé.
- **Relevés soldés** : porte d'un modèle = liste (mesurée : 162 lignes d'une autre catégorie
  passaient) ; marque d'un tour rangée au fil ; vague prise en un geste ; « Je lis le résultat
  de … » après un outil ; tour vivant muet qui garde sa marque ; deux appels illisibles de suite
  concluent le tour ; export mis en page borné à 2 000 000 caractères ; fichiers rendus lus d'une
  déclaration ; verrou d'une entrée de cache en brique (`common/utils/cache_entry.py`). Le rôle de
  développement détaché est reclassé : une tâche suivie, pas un écart.
- **Relevés de Fabien** : la ligne d'une tâche dans l'échange mène à sa card et offre ses
  téléchargements sous l'aperçu ; la poignée de Comparer ne sort plus de la référence au bord ; la
  confirmation commune ne laisse plus le navigateur remplir la recherche de la page Exploitation
  (la garde `tests_password_autofill` était rouge depuis le 2026-11-11).
- **Prouvé** : passe ciblée verte hors rouges d'autrui (nommés au message de fin) ; 37 mutations,
  une par ligne gardée, toutes rouges — dont une garde trouvée AVEUGLE et étendue (le compte dérivé
  à zéro d'une card nue).
- ✅ **Joués en service après la relance du 2026-12-26 (07:40), verts** : les deux gestes navigateur
  (poignée menée aux deux bords ; liens de la ligne de tâche, contre-épreuve `neutralize='links'` rouge).
- **Restes** : décisions (a) et (g) de `WAMA_HARNESS §9` ((b) et (c) tranchées le même jour) ; la doc dérivée des briques n'a reçu
  que la section de la brique neuve (elle était déjà en retard sur HEAD) ; jumelle `composer_01` à
  régénérer (chantier de l'agencement) ; un dépassement d'un nom au budget de langue des tests,
  hors de ces fichiers.

## §REPRISE — 2026-12-26 (matin), « BRIQUES UI : REVÉRIFICATION À NEUF, CARTOGRAPHIE DU PORTAGE » — ✅ volets et explorateur corrigés, en service, non poussés — 🔚 session neuve : le portage des pages

**Demande de Fabien** : revérifier l'alignement des volets et des briques ; cartographier ce qui n'est pas porté ; tout
consigner pour une session neuve ; « Temporaires » qui se rouvre ; ce qui a changé à l'œil dans le volet gauche.

**Fait** (`6bed3a8bb`, `337cb6b05`) : deux relectures à neuf, écarts confrontés au code et corrigés au commun (volets entre
768 et 992 px, « Par défaut », inversion au clavier, dossiers qui gardent leur état, traits de l'explorateur). Détail,
gardes et relevé non corrigé : `WAMA_VOLETS §3-ter`, « VOLETS ET BRIQUES, RELUS À NEUF ». La seconde correction
(`337cb6b05`) n'a pas été relue à neuf ; elle est tenue par ses gestes navigateur et leurs contre-épreuves.

**🔚 POINT D'ENTRÉE DE LA SESSION NEUVE — le portage des pages en briques** :
1. lire `WAMA_VOLETS §3-ter`, « CARTOGRAPHIE : CE QUI N'EST PAS ENCORE EN BRIQUES » : tableau par famille, les quatre
   blocages, l'ordre proposé, la méthode et les pièges ; dérouler `/implementation` ;
2. commencer par le blocage 1 (une clé de disposition par page, `volet.page_key`) : tant qu'il tient, ranger le centre
   d'une page `/common/…` rangerait celui de toutes ;
3. premier lot visible : les catalogues à une seule grille ; le Lab reste une session à part (Fabien).

**À trancher par Fabien** : taille et bord d'un volet, par page ou pour toutes. ✅ Tranchés le 2026-12-26 : un cadre
léger autour des briques, cadenas fermé (livré, `af89d968c`) ; une brique par partie d'un catalogue (blocage 4).

**Autres rouges vus, pas de ce chantier** : `test_the_view_offers_what_the_track_allows_on_the_chosen_segments`,
`test_a_section_the_page_fills_is_rendered` (page des langues), `test_a_button_says_its_key_from_the_registry_not_from_its_brick`
(`brick-segment-list.js`), `test_une_page_sans_section_perd_son_aside_et_rend_sa_largeur` ; la file du Converter du compte
de test porte deux cards dont les fichiers n'existent plus (`temoin_lot_nocturne_*.wav`) : elles font échouer le verdict
« console » de `check_tree_send_to_menus`.

## §REPRISE — 2026-12-26 (fin de nuit), « CONFRONTATION DOC ↔ CODE » — ✅ 47 docs confrontées, garde `check_docs --closes`, les quatre suites acceptées par Fabien livrées, relues à neuf — 🔚 le rapport de la première vraie nuit

**Demande de Fabien** : confronter la doc au code, des commits les plus récents aux plus anciens, pour que le suivi des
restes soit à jour ; puis améliorer ce qui la tient à jour au fil des développements.

**Fait** : `dc545c80d`, `219c321c1`, `371fba5fa`, `792e85caf` (environ 440 restes et décisions refermés ou précisés),
`220d6ce37` (`check_docs --closes <commit>` : les lignes OUVERTES de toute la doc qu'un livrable solde peut-être), puis la
correction de sa relecture à neuf (ce commit). Méthode, causes, limites et index des décisions qui attendent Fabien :
`ROADMAP §24.11`. Services relancés à 03:24 ; les commits d'après ne sont pas encore servis.

**Suites, acceptées par Fabien le même jour** : tests de nuit (`631deb1df`), rappel après commit (`f411ca413`), journal
mensuel et point de reprise court (`1a1ead07f`), identifiant par décision et liste tirée des documents (`3fba6c308`), tableaux
tirés des registres (`4c8935413`). Relecture à neuf des cinq, corrigée dans le commit de ce bloc : le rappel tenait l'index
de git fermé aux autres sessions ; une campagne de tests retenue se perdait à une relance de WAMA. Cette correction n'est
pas relue à neuf.

**🔚 Point d'entrée — les tests de nuit** : 396 scénarios le 19/12, 47 le 25/12. Leur plage est rétablie et ils cèdent la place
au développement (`WAMA_VERIFICATION §12.12`) ; lire le rapport de la première vraie nuit après relance (`planned.held`).

**Rouges laissés, par nom** (38 classes rejouées sous WSL le 26/12 à 05:24, 290 tests, sur l'arbre partagé à `477167101` :
40 rouges ; aucun ne vient des commits ci-dessus ; chacun revient au chantier qui a changé le code nommé) :

| tests (`wama.common.tests` sauf mention) | cause lue |
|---|---|
| `tests_global_queue.AutoPlacementTest` ×2 ; `tests_scheduled_actions` : `PlacementTest` ×3, `BatchFileScheduleTest`, `ScheduleRoutesTest`, `ScheduleToolsTest` | ✅ soldés par `631deb1df` (rejoués le 26/12 : 43 tests, tous verts) |
| `reader.tests_glm_ocr.TheOcrContractReadsUprightTests`, `reader.tests_model_keys.LaunchThroughTheCommonDoorTest` | leur faux contexte n'a pas `place_model` — ✅ le 2026-12-26, corrigé par l'assistant (`WAMA_HARNESS §9`, essai réel) |
| `tests_pipeline_provenance` : `ReadingFollowsTheScopeTest`, `OnlyTheAuthorDeletesTest` | le faux lancement ignore `warnings=` ; le refus rend 404, le test attend 403 |
| `media_library.tests.tests_export_service.LateBindingTest` ×3 | format `vtt` ajouté |
| `tests_surfaces.TrackLanesTest` | gestes `earlier` et `later` ajoutés |
| `tests_process_eta.EveryAppProcessNamesItsEtaTest` | `describer.translate` vit dans `common.services.translation_process` |
| `tests_process_watched` : `EverySettingSaysWhatItMakesStaleTest`, `TheDerivationTest` | `negative_prompt` recopié au process `instruction` de l'imager ; `cover_from_remix` ajouté au composer |
| `tests_process_pipeline.SkeletonRunsThePipelineTest` (fusion) | jumelle `transcriber_01` : aucun type fusionnable |
| `accounts.tests.tests_account_tier.NoDecisionReadsADjangoFlagTest` | `model_manager/services/draw_snapshot.py:265` |
| `tests_unbound_names.UnboundNamesTest` | un nom non lié dans un module `tests_tool_item_contra…` |
| `tests_mecanismes_scan.OneFileOneOwnerTest` | `tests_translator.py` cité par deux mécanismes |
| `tests_catalog_heading.NoTemplateRecopiesItsMenuEntryTest` ×2 ; `tests_inspecteur_registre.CablageDeLInspecteurDeRegistreTest` | gabarits `role_output.html` — ✅ le 2026-12-26, déclaré page de lecture ; `_supervision.html` |
| `tests_preview_entry.FullTextOnHoverTest` ; `tests_touch.NothingRevealedOnHoverAloneTest` | un `wama-queue-….js` ; `app_modern.css` |
| `tests_volet.PageControlsTest` ×2 ; `tests_touch.TouchServedCopiesTest` | `Ctrl+` écrit dans `brick-segment-list.js` ; copies servies en retard sur leur source |
| `tests_volet.PagesDeclarantesTest` ; `tests_ui_bricks_page.PageBrickTest` ; `tests_batch_modal_divergence.ThePanelSpeaksForTheLotTest` | volet droit rendu sans section ; `queue_front` compté ; texte cherché absent |
| `tests_domain_page.TheNightlyGesturesSweepEveryDomainTest` | `ui_smoke.py:7446`, `ui_smoke_matching.py` |
| `tests_tool_effects.ApprovalMarkTest` | `file_in_binder` est gardé : le retirer de la liste des écritures directes — ✅ `dc995a8e9` |
| `tests_task_skeleton_contract.TaskSkeletonOutcomeContractTest` | sortie composée à la main dans `avatarizer/workers.py`, `_restore_face` |
| `tests_codegen_lot.CheminDeLotTest` ; `tests_downloads.TimedLyricsAreTakenAwayAsSubtitlesTest` ; `tests_manifest_losses.AnUninstalledModelLeavesTheAppsThatCitedItTest` | forme du retrait changée dans `make_batch_views` ; cause non lue ; `converter.json` absent du dossier de test |
| `tests_hf_cache_routing` : `AudioCraftLocalWeightsTest` (et `CoquiWeightsHomeTest` à sa suite), vus le 2026-12-26 | `mock.patch.dict(sys.modules)` retire torch importé pendant le test, le modèle suivant le réimporte (« already has a docstring ») : importer torch avant le patch |

Rouges sous Windows et verts sous WSL (14 : `tests_claude_subscription` ×6, `tests_light_inputs` ×5, `tests_identifier_language`
×2, `ScheduleScriptsTest`) : du poste ou réparés entre-temps, pas des défauts connus.

## §SUITE — 2026-12-26 (matin), « RELECTURE À NEUF DE baacb40e2 : QUATRE CORRECTIONS, LIMITES ÉCRITES » — 🔚 relancer web, workers, passerelle Discord ; jouer les deux gestes navigateur

Un relecteur sans le contexte de la session a relu `baacb40e2` (44 fichiers) : aucun résultat faux,
quatre points à corriger, tous confrontés au code et corrigés ici ; le reste est écrit comme limite à
`WAMA_HARNESS §9` (« Relecture à neuf de ce bloc »).

- **L'arbitre choisi EN ÉCHEC n'est plus dit avoir conclu** (`_ONE_MODEL_ARBITER_FAILED`,
  `_ONE_MODEL_UNDECIDED`) — le modèle du tour recevait « la conclusion est celle de l'arbitre » à
  côté de « conclus toi-même », et le document exporté l'imprimait au-dessus de « Sans conclusion ».
- **La ligne d'une tâche de l'audio de l'enhancer a son téléchargement** : `download_links` lit
  l'adresse du ⬇ par SURFACE (`export_formats.download_address`, déménagée de `version_views`) ; la
  garde boucle sur toutes les familles suivies, sans nom d'app.
- **Le lien de la ligne va à la CARD** : clic simple → `WamaQueue.openCard` (le geste du journal et
  du calendrier : la file dans l'onglet, la card mise au point) ; le lien nu ouvrait la file en haut
  de page dans un autre onglet.
- Petits : la phrase de la borne des arguments illisibles lit sa constante ; la contre-épreuve du
  geste `common.preview_chat_job` dit quand sa règle n'est plus dans la brique ; un identifiant.

Prouvé : 358 tests du périmètre, un seul rouge et il est à une autre session
(`FullTextOnHoverTest.test_no_page_copies_a_text_into_its_title`) ; cinq mutations en processus,
toutes rouges par leur cause. ✅ Joués depuis, verts : `common.preview_layout`, `common.preview_chat_job`.
À Fabien, en plus de (a) : (g) un modèle de conversation local non installé — refusé à la
porte et offert par le sélecteur (mesuré : 0 cas sur 7 aujourd'hui).

## §SUITE — 2026-12-26 (matin), « NOTES, ÉVALUATIONS : PANNE DU FOURNISSEUR NON RANGÉE, DISPONIBILITÉ, RELECTURE À NEUF » — ✅ commité (`5f3fb49af`, `56e9c9411`, `86b6b8916`), non poussé — 🔚 Fabien tranche le plafond du jour d'Albert, puis relancer

**Décisions 1 et 2 de Fabien (2026-12-26), exécutées** (`5f3fb49af`) : une paire ou une note dont un
élément reste en panne du fournisseur après les relances ne se range pas (la mesure d'avant reste,
« à relancer ») ; un échec du fournisseur va à une ligne « Disponibilité » de la fiche, plus à
« Échecs ». Note 2758 (Ministral) réduite à fr-en avec l'accord de Fabien (copie prise avant).
Détail : `WAMA_QUALITE.md §10.13`, bloc « Tranchés par Fabien le 2026-12-26 ».

**Relecture à neuf** (`4fb2966b0` et `5f3fb49af`) : sept écarts, corrigés ou mesurés (`56e9c9411`,
doc dérivée `86b6b8916`) — même bloc de `WAMA_QUALITE.md`, « Relecture à neuf du même jour ».
⭐ Le plus lourd, MESURÉ : les 11 210 échecs de Ministral (nuit + 05:13) sont des refus de WAMA
lui-même, pas d'Albert — Albert annonce 1 000 requêtes par jour et par modèle, `background_room`
garde la dernière part aux échanges (1 611 comptées). Ils comptaient à la disponibilité d'Albert ;
désormais `network_retry.held_back` → `held` : ni tentative, ni panne, pas de reprise dans la minute.
Aussi : clé refusée / modèle inconnu → à la source (`source_refused`) ; échecs de cards qui tiennent
à WAMA (route, durée maximale, service abandonné) hors du taux du modèle (`run_outcome.NOT_MODEL_*`) ;
OCR aligné sur la traduction ; phrase de fin de lot juste.
Gardes étendues, huit contre-épreuves rouges. Périphérie WSL : 2 205 tests, 3 rouges, aucun à cette
session — `DownloadTokenTest.test_an_access_refusal_says_where_to_set_the_token` (le message dit
« Mes connexions » depuis `8d42dbca6` du 24/12, le test attend « Profil »), fusion `transcriber_01`,
manifeste exporté de l'imager (préexistants).

**⏳ À trancher par Fabien** (au domicile, même bloc) : (i) le plafond du jour d'Albert — une paire
FLORES+ = 1 012 appels, un banc en a 800 par jour et par modèle : aucune paire Albert ne finit dans
la journée (garder les phrases traduites d'un jour à l'autre, échantillon plus petit, ou plusieurs
phrases par appel) ; (ii) un modèle LOCAL en délai ; (iii) la note 2758 garde encore, comptés
« source », les refus de WAMA de la nuit et de 05:13 (10 × 4 048 + en-fr) — les retirer (écriture
en base : son accord).

**Pendings système** : relancer web + workers (la reprise des lots et la fiche de qualité servent le
code neuf) ; vague ILaaS llama relancée à 06:32 (journal au scratchpad de la session, `record_waves`),
Ministral / gpt-oss / deepseek SUSPENDUS (plafond d'Albert, point (i)) ; gabarit du rapport de
traduction non commité (fin des vagues) ; migration `model_manager 0039` non commitée (décision de
Fabien) ; push.

## §SUITE — 2026-12-26 (matin), « CLASSEURS : CONFIRMATION AVANT DE PARTAGER ; CARDS : UNE RÈGLE POUR TOUTES LES DENSITÉS » — ✅ commité (`936cad805`, `dc995a8e9`), non poussé — 🔚 relancer (web, workers, Discord, MCP), puis le reste de la refonte card/lot

**Classeurs.** Classer dans un classeur partagé demande d'abord « Vous êtes sur le point de partager … avec … »,
par tous les chemins ; rien n'est demandé quand rien de neuf n'est donné à voir (`WAMA_COLLABORATION`).
**Densités** (`CARD_DESIGN §11.6ter`) : la card touchée se montre entière et replie la précédente, un bouton la
garde dépliée ; Compact tient sur une ligne étroite ; « Adaptatif » choisit selon la place, puis l'imbrication ;
la pile suit ; l'assistant règle la densité (`set_card_density`). Migration `accounts 0048`, choix seulement.

Prouvé : `<page>.card_density` vert sur cinq pages (converter, reader, transcriber, composer, anonymizer), 5 gestes
sur 14 avec la feuille d'avant ; pile 10/10, agencement des cards 19/19 ; cinq contre-épreuves rouges. Les autres
pages n'ont pas de card au compte de test : non jouées. Le verdict « chercher un classeur » rougissait une fois sur
trois par son témoin (un « a » dans l'étiquette tirée au hasard), corrigé.
⚠ Pas relu à neuf : `936cad805`, `dc995a8e9`.

Rouges relevés, pas à cette session : `tests_ui_bricks_page` (la visionneuse compte `queue_front`),
`tests_mecanismes_scan` (`tests_translator.py` à deux propriétaires), `tests_touch` (copie servie en retard),
`tests_process_pipeline` (fusion `transcriber_01`, manifeste de l'imager). Trois tests ne passent pas sous
Windows (chemins C: et D:), à jouer sous WSL.

⏳ Suite, dans l'ordre de Fabien : reste de la refonte card/lot (aperçu en onglets par process, bande des étapes,
compatibilité avec l'Editor et le Movie Director), « Tout lancer » d'un classeur (étape 4, ✅ 2026-12-26, `7e6b51969`), page du Data Analyzer.

## §SUITE — 2026-12-26 (fin de matinée), « BRIQUES UI : UNE SEULE ALLURE CADENAS FERMÉ, CADRE RÉGLABLE » — ✅ commité (`af89d968c`), non poussé — 🔚 relancer web, workers, passerelle Discord et serveur MCP, puis portage des pages en session neuve

**Demandé par Fabien** : noms de sections homogènes, raison des 11 px de retrait, cadre léger réglable, même allure au
chargement et après le cadenas. Détail et mesures : `WAMA_VOLETS §3-ter`, « UNE SEULE ALLURE, CADENAS FERMÉ ».
- L'écart n'était pas le cache : une page jamais agencée ne monte pas la grille ; ouvrir puis fermer le cadenas la
  laissait montée avec les marges de l'atelier. Les deux états ont une définition commune (`wama-brick-rest.css`).
- L'opacité se règle, une valeur pour le compte (Profil « Apparence », page Agencements, `set_brick_opacity`).
- Sections de l'explorateur : Fichiers, Classeurs, Dossiers connectés, Applications.

**Décidé par Fabien, pour le portage** : une brique par partie d'un catalogue (blocage 4 de la cartographie). Le point
d'entrée de la session neuve ne change pas : le bloc « BRIQUES UI : REVÉRIFICATION À NEUF, CARTOGRAPHIE DU PORTAGE ».
⏳ Pas décidé : taille et bord d'un volet, par page ou pour toutes ; magnétisme.

**Prouvé** : au navigateur, `common.page_controls` 15/15 (quatre contre-épreuves rouges), `describer.layout` 82/82,
`common.centre_layout` 65/65, `common.panel_layout` 33/33, `common.surface_palette` 25/25, `common.surface_layout` 22/22.
682 tests des gardes : cinq rouges, aucun de ce livrable — `test_the_view_offers_what_the_track_allows_on_the_chosen_segments`,
`test_a_section_the_page_fills_is_rendered`, `test_a_button_says_its_key_from_the_registry_not_from_its_brick`,
`test_une_page_sans_section_perd_son_aside_et_rend_sa_largeur` (connus) et le compte des noms de tests, vert au rejeu.

**Vu, pas de ce chantier** : `common.layout.screens` rouge — au model manager sur téléphone, `#filter-status` dépasse de
21 px (identique avant ce livrable) ; `common.tree_send_to_menus` et `common.binders` rouges sur leur console — deux
cards converter du compte de test dont le fichier d'entrée a disparu (`temoin_lot_nocturne_1.wav`, `_2.wav`).

## §PALIER — 2026-12-26 (midi), « ORDONNANCEUR DE LOT, MARCHE 7 (voie 1), livrable 3 sur 3 : PRÉPARÉ ET PROUVÉ HORS DE L'ARBRE EN SERVICE, PAS APPLIQUÉ » — 🔚 le signal de Fabien (WAMA arrêté), puis `l3_apply.sh`

**Domicile** : `WAMA_QUALITE §10.12.1`, « Ce que la voie 1 exige », point 3 (🔄). Commits de ce palier sur `dev`,
non poussés : `4d447de13` (un créateur de l'assistant devant une liste de modèles ; contrat des réglages
élargi), `5b2fae045` (geste navigateur « Essayer avec et sans », écrit, pas joué), `637513698` (les modèles de
chaque app passent les règles du code généré tels qu'ils sont).

**Ce qui attend, hors de `dev`** : la branche `m7-l3-columns` (arbre à part `/home/fmoreau/wt_m7_l3`, côté WSL,
verrouillé ; deux commits, cinq fichiers : `model_keys.py`, `transcriber/models.py`, `params.py`, deux fichiers
de tests) et la migration `0043_transcript_settings_several` (gitignorée). Copies durables et script :
`/home/fmoreau/m7_l3_switch/` (`l3_apply.sh check | files | migrate | manifest | undo`). Le script refuse d'agir
tant qu'un processus de WAMA tourne.

**Prouvé** : schéma (5 différences sur 23 réglages : `several`), données (migration aller et retour sur une
copie des 532 cards réelles, empreinte identique), 1 488 tests comparés par nom des deux côtés (aucun rouge
propre au changement), quatre contre-épreuves rouges.

**Rouges vus, pas de ce chantier** (identiques des deux côtés) : `AlbertProtocolTest` ×3, `tests_settings_surfaces`
×2, `tests_batch_modal_divergence` (1), le manifeste de pipeline de l'imager (1).

**À trancher par Fabien** : `decision:transcriber-manifeste-translategemma` (le manifeste de l'app au corpus,
périmé depuis le 21/12, ne se régénère qu'en acceptant la sortie de ce modèle des menus du Transcriber).

**Ordre au moment du changement** : arrêter WAMA (serveur, workers, beat, passerelle Discord, serveurs MCP) →
`git -C /home/fmoreau/wt_m7_l3 rebase dev` → `l3_apply.sh check` → `files` → `migrate` (photo avant/après des
colonnes, verdict écrit) → commit par chemins explicites (message : `msg_m7_l3.txt`) → `manifest` → relance →
jouer `transcriber.settings` (le geste « Essayer avec et sans » rend alors son premier verdict). À la fin :
retirer l'arbre à part par son chemin depuis WSL, supprimer la branche et la base `test_wama_db_m7l3`.

## §PALIER — 2026-12-26 (après-midi), « CLASSEURS : TOUT LANCER (étape 4), REVÉRIFICATION DE LA SESSION » — ✅ commité, non poussé — 🔚 relancer web, workers, passerelle Discord et serveur MCP, puis le reste de la refonte card/lot

**Livré** : « Tout lancer » d'un classeur (`7e6b51969`), un raccourci où chaque file lance ses propres cards ; domicile
`WAMA_COLLABORATION §4.9`, étape 4. Les étapes 1 à 4 des classeurs sont construites ; restent le ZIP d'un classeur et le
classeur dynamique.

**Revérifié à neuf, quatre relecteurs** (`fb93519b0` à `7e6b51969`, puis chaque correction) :
- « Tout lancer » (`c0111c18c`) : ce qui ne part pas est dit pour de vrai (en cours, désactivées, réglage qui manque) ;
  la demande avant de refaire une card réussie est posée par la route.
- Densités (`53fd29bcc`) : neuf écarts, dont un bouton mort sur la mère d'un lot et « Partagée » par-dessus les gestes.
- Partage d'un classeur (`efd1165ba`, puis le commit de ce palier) : ranger un classeur dans un autre classeur partagé
  pouvait rendre SANS LE DIRE un accès retiré à la main. La première correction recopiait la trace du retrait et en
  laissait de périmées ; retirée. La confirmation juge maintenant tout ce que le geste donnerait, contenu compris, et
  dit ce qu'on avait retiré. **Cette dernière correction n'a pas été relue à neuf** ; elle ne change que la question,
  pas ce que le partage écrit.

**Prouvé** : `tests_binders` 54 verts, `tests_person_sharing` 102, `tests_card_designs` 22, gardes transverses ;
21 contre-épreuves rouges. Navigateur : `common.binders` 23/24, `card_density` sur cinq pages, `converter` cards 19/19.

**Rouges vus, pas de ce chantier** : `common.binders` sur sa console (les deux cards converter du compte de test dont le
fichier a disparu) ; `test_chaque_gabarit_de_card_porte_bien_ce_contrat`, `TrackLanesTest`, `tests_hf_cache_routing` ×2,
`test_the_instruments_read_cards_in_the_shown_pane`, `tests_process_pipeline` (fusion `transcriber_01`, manifeste de
l'imager), `test_chaque_mecanisme_a_sa_section` (un mécanisme ajouté sans regénérer la carte) ;
`test_a_calculation_that_waits_for_its_place_says_it_on_its_line` rouge une fois sous Windows (deux instants égaux à la
microseconde).

⏳ **Suite, dans l'ordre de Fabien** : reste de la refonte card/lot (aperçu en onglets par process, bande des étapes,
compatibilité avec l'Editor et le Movie Director), puis la page du Data Analyzer, en page de file, sans aperçu.

## §CLÔTURE — 2026-12-26 (après-midi), « CONFRONTATION DOC ↔ CODE ET TESTS DE NUIT » — ✅ restes sans décision faits, relus deux fois à neuf, commités — 🔚 lire le rapport de la première vraie nuit

**Périmètre** : `696dbab65`, `b5e27b910`, `0b5045d6d` (suite de `36edc1f6a` et `800fe011b`). Le détail vit à
`WAMA_VERIFICATION §12.12` et `ROADMAP §24.11`.
- Une campagne de nuit coupée par une relance repart, deux fois au plus ; un départ tardif se planifie sur ce qui reste de
  la plage ; le test où elle s'est arrêtée passe après tous les autres ; le rapport s'écrit au fil de l'eau et dit
  l'attente due au développement.
- Lecteur de lot mort retiré (`REMOVAL_LEDGER R330`) ; renvois `fichier:ligne` périmés des docs d'interface remplacés par le
  symbole ; décisions balisées relues une à une (la liste vivante est en tête de ce fichier).
- Relectures à neuf : deux relecteurs, aucun bloquant, écarts corrigés. `0b5045d6d`, qui corrige le second, n'est pas relu.

**🔚 Point d'entrée** : après une nuit jouée sur ce code, lire le dernier `nightly_*.json` : `planned.waited` et `planned.held`
(attentes), `planned.deferred_at_run`, `unfinished` (vide si la campagne a fini), et le nombre de scénarios joués, à comparer
aux 396 du 19/12 et aux 47 du 25/12. Le worker `nightly` et `beat` doivent avoir démarré après `0b5045d6d` (`/supervision`).

**Limites de ce chantier** : une relance ordinaire laisse la campagne finir sur l'ancien code (`§12.12`) ; une campagne qui
lève une exception ne repart pas ; le rappel après commit se perd si une autre session tient l'index à cet instant (dit dans
le hook).

**Contrôles mesurés à cette clôture** : `check_docs` 0 cassée, 0 périmée sur 5 543 ; `tests_nightly_modes` + `tests_operations`
62 verts ; 9 contre-épreuves rouges ; `check_redundancy` 226, aucune dans les fichiers du chantier ; `check_skills` 0 défaut.
`doc_facts --check` : `mecanismes` et `roundtrip` périmés par le travail non commité d'autres sessions, pas régénérés.

**Rouges d'autres chantiers, relevés le 2026-12-26 sur l'arbre partagé** (à reprendre par leur chantier) :
- non commité ailleurs : `tests_identifier_language` (`_declare`, `tests_vendor_install.py`), `test_chaque_mecanisme_a_sa_section` ;
- traitements : `tests_pipeline_provenance` ×2, `SkeletonRunsThePipelineTest` (transcriber_01), `tests_process_eta`
  (describer, imager), `tests_process_watched` ×2, `test_no_glue_composes_its_output_place_by_hand`,
  `tests_export_service.LateBindingTest` ×3, `tests_downloads` (paroles minutées), `tests_manifest_losses` (`converter.json`) ;
- lots : `test_batch_delete_never_deletes_the_batch_through_its_stale_instance`, `ThePanelSpeaksForTheLotTest` ;
- interface : `TrackLanesTest`, `tests_volet` ×2, `NothingRevealedOnHoverAloneTest`, `PageBrickTest`, `FullTextOnHoverTest`,
  `tests_inspecteur_registre`, `tests_domain_page` ;
- comptes et noms : `NoDecisionReadsADjangoFlagTest` (`draw_snapshot.py`), `tests_unbound_names`.

---

## §CLÔTURE — 2026-12-26 (après-midi), « CHOISIR UN MODÈLE NON INSTALLÉ ; ÉCHANGE DE L'ASSISTANT RELU À NEUF » — ✅ commité (`f15475237`), non poussé — 🔚 relancer web, workers, passerelle Discord, serveurs MCP ; jouer `common.absent_model.ui` en service

**Livré** (détail : `PROSPECTION_PIPELINE`, « Le geste au moment du CHOIX » ; `WAMA_HARNESS §9`) :
- Décision (g) : dans tout menu de modèles du catalogue, assistant et apps, un modèle absent reste choisissable ; le choisir
  demande « Installer » (la modale du model manager, même route) ou « Choisir un autre modèle ». Le modèle d'avant sert
  pendant l'installation et si elle échoue. Mécanisme `model_install_question`, aucune ligne par app.
- Décision (a) : deux réponses en parallèle dans une discussion, gardé tel quel.
- Trouvé en route et corrigé : la page d'accueil enregistrait quatre fois les réglages de l'assistant à son chargement ;
  deux tours d'une même discussion se mêlaient à l'écran ; un tour fini pendant la lecture de la discussion se perdait.

**Point d'entrée** : après la relance, `run_nightly_tests --id common.absent_model.ui`. Il est vert sur un serveur jetable ;
en service, la page d'accueil gardait son ancien gabarit en mémoire. → ✅ joué en service le soir même, 1/1.

**Contrôles mesurés** : suite élargie jouée en parts parallèles (109 modules, environ 4 580 tests) ; 98 gardes du choix et de la
voix vertes après la première correction, 86 après la seconde ; chaque correctif rougi par mutation ; gestes
`model_manager.install_choice.ui`, `common.chat_reopened`, `common.preview_chat_job` verts en service ; `check_docs` 0 cassée,
0 périmée sur 5 544 ; `check_redundancy` 226, aucune sur les symboles de ce livrable ; `check_skills` 0 défaut. Corpus de
manifestes : 83 périmés, aucun par ce livrable, pas régénérés.

**Relecture à neuf** : trois relecteurs, dont deux sur la question d'installation. Les trois corrections demandées par le dernier
(valeur posée sans événement, option disparue de la liste, second choix pendant la question) sont gardées par mutation, pas relues.

**Limites de ce chantier**, écrites à leur domicile : recharger la page pendant l'installation perd le choix en attente, pas
l'installation (→ ✅ réglé le soir même, bloc suivant de ce chantier) ; un domaine au seul modèle absent se dit en une phrase,
sans question ; les menus écrits à la main du cam_analyzer (profil) et des réglages d'utilisateur de l'anonymizer n'y passent
pas (→ au portage, décision de Fabien du soir) ; les poids d'un modèle du catalogue sont
déclarés, la modale n'y montre donc pas de variantes.

**Rouges d'autres chantiers, relevés sur l'arbre partagé** et absents de la liste du bloc précédent : `tests_temperature` ×3 ;
`DownloadTokenTest` (« Profil » devenu « Mes connexions ») ; `AssistantSectionRevealsWhatItReceivesUnderV8Test`
(`WamaPanels.reveal` absent du faux objet, depuis `6bed3a8bb`) ; `ListenSharesTheSynthesisChainTest` ;
`OneWritingOfADurationTest` ; `EveryPollingLoopIsTheCommonOneTest` (`wama-processes.js`) ; `AccountMenuTest` (entrée
« Langues ») ; `EntreesParDefautDeLaTacheTest` (`character-creation`) ; `InstallRouteTest` (`vendor_installer.py`, relevé avant
le commit de ce chantier). Le fichier `cp_index_altered.js`, non suivi à la racine depuis le 20/12, n'est pas de cette session.
→ Supprimé le soir (accord de Fabien) : une copie de l'`index.js` du cam_analyzer (`e78665350`), une ligne vidée, reste d'une
contre-épreuve ; rien ne le lisait.

## §SUITE — 2026-12-26 (soir), « NOTES, ÉVALUATIONS : REPRISE DES MESURES INTERROMPUES, DISPONIBILITÉ PAR FOURNISSEUR » — livré — 🔚 `decision:note-partagee-entre-fournisseurs` (`WAMA_QUALITE §10.13`)

Réponses de Fabien au bloc du matin ; détail et avis du concile : `WAMA_QUALITE §10.13`, bloc
« Évaluations interrompues, disponibilité par fournisseur ».
- ✅ Un banc (traduction, OCR) arrêté par une panne ou par le plafond du jour garde chaque réponse et reprend
  où il en était ; ce qui est gardé ne s'efface qu'une fois la note écrite (`pending_passes`). Une paire
  FLORES+ d'un modèle d'Albert finit donc en deux jours.
- ✅ `/common/sources/` : la disponibilité de chaque fournisseur, somme de celle de ses modèles, calculée à
  l'affichage, rien de rangé.
- ✅ Note 2758 nettoyée : 11 185 refus de WAMA retirés, sur neuf paires et en-fr. Le bloc du matin disait
  11 210 et « 10 × 4 048 » : c'était un mauvais compte.
- 🗳 Concile (six chapeaux) : garder les cards des lots terminés ; ajouter une mesure à chaque rejeu au lieu de
  remplacer la note. ✅ Tranché par Fabien le 2026-12-27 : on garde les cards.
- 📏 Tests : périmètre de 2 559, sept rouges, aucun de ce livrable — `DownloadTokenTest`,
  `EntreesParDefautDeLaTacheTest` (tâche `character-creation`, sans modalité), `AdjustmentBasisTest`, le budget
  des noms de classes de test (136 > 135), et la durée des registres (verte rejouée seule). 17 contre-épreuves rouges.
- ✅ Les bancs gardent les mesures qu'ils remplacent, dans la note (`internal_quality.write_bench_note`, seule
  écriture) : date, valeur, protocole, comptes, conditions ; la fiche montre les trois dernières.
  Relue à neuf le soir même (huit écarts, tous corrigés) : une paire de traduction garde SA date, SES
  conditions et son écart ; un passage qui ne rejoue rien ne remplace rien.
- 📏 En service : Ministral (Albert) arrêté au plafond du jour, 641 réponses sur 1 012 gardées (en-fr).
- ✅ Trouvé par cette reprise, corrigé le 2026-12-27 (traduction distante en flux) : un modèle DISTANT qui tourne en boucle (llama-3.1-8b, en-cs, 1 phrase sur
  1 012) est compté à sa source et sa paire jamais rangée — mesures et piste : `WAMA_QUALITE §10.13`.
- 🔴 Relancer gunicorn et les workers : la page des sources et le rejeu de la nuit servent le code d'avant.
- ✅ 2026-12-27 : un modèle LOCAL en délai se relance, puis compte au modèle ; Ollama arrêté ne se range pas.
- 🔄 Albert (Ministral, gpt-oss) : les seules paires avec le français, en-fr en cours.

## §CLÔTURE — 2026-12-26 (nuit), « CHOISIR UN MODÈLE NON INSTALLÉ : LE CHOIX SURVIT AU RECHARGEMENT ; RÉGLAGES DU VOLET » — ✅ commité (`906193856`, `e9372b061`, `6c85dd28a`), joué en service, non poussé — 🔚 au portage, les menus écrits à la main

Suite du bloc de l'après-midi « CHOISIR UN MODÈLE NON INSTALLÉ ». Demande de Fabien : jouer le geste en service, régler la
première limite (recharger la page perdait le choix en attente), laisser la seconde au portage.

- **Le geste `common.absent_model.ui` est vert en service**, et `common.absent_model_reload.ui`, neuf, aussi. Règles et
  limites : `PROSPECTION_PIPELINE`, « Le geste au moment du CHOIX ».
- **Défauts du volet trouvés par les relectures, plus anciens que la demande, corrigés** (`CARD_DESIGN`, « le volet attend
  aussi SES LISTES » et les deux puces suivantes) : une card ouverte avant l'arrivée des listes montrait « auto » au lieu de
  son modèle, et le premier réglage touché l'écrivait ; un réglage touché juste avant de changer de card partait à la
  suivante ; deux réglages de suite laissaient la card sur l'ancienne valeur ; un choix fait par un bouton (graine tirée,
  voix ou fichier de la médiathèque) se voyait sans s'enregistrer.
- **Quatre relectures à neuf** ; la dernière a lu l'arbre avant le commit `6c85dd28a`. Ses corrections (envois un par un,
  card ouverte dans un autre volet, volet inerte attendu, trois boutons) sont dans ce commit et n'ont PAS été relues à neuf ;
  elles ont leurs gardes et leurs contre-épreuves rouges.
- `cp_index_altered.js`, fichier temporaire sans usage : supprimé, avec l'accord de Fabien.

**Restes de ce chantier** (à lui) :
1. ⏳ les menus écrits à la main : profils du cam_analyzer, réglages d'utilisateur de l'anonymizer (au portage, décision de
   Fabien du 2026-12-26) ;
2. ✅ 27/12 (`838e7a354`) une liste de modèles qui échoue n'enregistre plus la première option du menu (`CARD_DESIGN`) ;
3. ✅ 27/12 (`838e7a354`) une installation finie pendant une question se pose, si la question est refusée ;
4. ✅ 27/12 la jumelle `anonymizer_01` (hors dépôt) : son `static/` recopié de sa source.

**Relance** (✅ faite le 27/12 à 01 h 59 ; état au 26/12, 23 h 45) : le JavaScript est servi. Le serveur web est à relancer pour une seule chose, la
raison rendue quand un modèle est « déjà installé » (`model_manager/views.py`, `e9372b061`). `/supervision` dit l'état.

**Rouges laissés, par leur nom — aucun dans les fichiers de ce chantier** (1 727 tests, neuf parts, 23 h 30) :
- `tests_temperature` : `test_a_task_without_a_setting_keeps_its_steady_temperature`,
  `test_the_describer_coherence_reads_the_column_and_none_is_the_models`, `test_the_guard_sees_the_calls` — les appels passent
  depuis peu par `llm_utils.card_llm`, le test cherche l'ancienne forme (commits du 26/12 sur `llm_utils`) ;
- `tests_node_settings.test_every_shown_setting_reaches_the_element` (avatarizer, modeler_01 : ajout refusé sans texte ni audio) ;
- `tests_display_format.test_no_duration_is_written_by_hand_outside_the_brick` (assistant, calendrier, nocturne…, le plus
  ancien vu du 2026-12-01) ;
- `tests_queue_dnd.test_le_menu_d_une_card_garde_ses_quatre_gestes_dans_l_ordre` (entrée « Filiation », `4110f4a3f`) ;
- `tests_preview_entry.test_no_page_copies_a_text_into_its_title` (`wama-queue-*`) ;
- `tests_volet` : `test_a_section_the_page_fills_is_rendered`, `test_a_button_says_its_key_from_the_registry_not_from_its_brick`,
  `test_une_page_sans_section_perd_son_aside_et_rend_sa_largeur` ;
- `tests_inspecteur_registre.test_every_page_declaring_a_container_includes_the_host` (`_supervision.html`) ;
- `tests_settings_surfaces` : `test_no_new_setting_lives_on_one_surface_only`, `test_the_declared_gaps_are_still_real` ;
- `tests_identifier_language` : 136 noms de classes pour 135, 1 301 noms de tests pour 1 300 ;
- geste `transcriber.batch_actions` : un délai de 30 s sur quatre passages, vert avant et deux fois après, sans changement ;
- gestes `composer.settings` et `composer.panel_reflect` : les cards d'essai de la page de partition portent une durée de
  210 s, que le curseur du modèle (30 s) ne montre pas.

**Contrôles attendus** : `check_docs` 0 cassée, 0 périmée sur 5 549 ; `check_redundancy` 241, aucune dans ces fichiers.

## §CLÔTURE — 2026-12-27 (nuit), « UN MENU SANS SA LISTE GARDE LA VALEUR ENREGISTRÉE » — ✅ commité (`838e7a354`), servi, joué en service, non poussé — 🔚 au portage, les menus écrits à la main

Suite et fin du bloc « CHOISIR UN MODÈLE NON INSTALLÉ : LE CHOIX SURVIT AU RECHARGEMENT » du 26/12. Demande de Fabien :
rejouer les gestes après la relance, corriger les limites restantes. Ses restes 2, 3 et 4 sont refermés sur leurs lignes ;
la règle est à `CARD_DESIGN` (« un menu sans sa liste garde la valeur enregistrée »).

- **Joués en service, verts** : `common.absent_model.ui`, `common.absent_model_reload.ui`, `transcriber.settings` (plusieurs
  modèles), `transcriber.batch_actions`, `composer.inspector_actions`, `anonymizer_01.image_video.batch_actions`, et
  `panel_reflect` d'anonymizer, anonymizer_01, reader, synthesizer, transcriber — le dernier porte un geste neuf, « listes en
  échec ». L'anonymizer réel ne le mesure pas (sa ⚙ ne porte pas son modèle), sa jumelle si.
- **Deux relectures à neuf** ; la seconde a relu aussi `6c85dd28a`. Elle a trouvé une régression de la première version : la
  ⚙ d'une card à plusieurs modèles retombait sur « auto ». Servie de 02 h 17 à 02 h 42, aucun réglage enregistré dans
  l'intervalle (journal d'accès). Les deux corrections qui ont suivi n'ont pas eu de troisième relecture ; elles ont leur
  garde, rouge sans elles.
- **Restes, à ce chantier** : ⏳ menus écrits à la main du cam_analyzer et des réglages d'utilisateur de l'anonymizer (au
  portage, décision de Fabien) ; ✅ 27/12 (`91fee0089`) les deux cas de bord rares (mode changé puis autre card cliquée avant la
  liste ; serveur à plus de 5 s pour enregistrer) — bloc « CHAQUE RÉGLAGE À SA CARD ».
- **Rouges** (neuf parts, 02 h 20) : les mêmes que ceux nommés au bloc du 26/12, aucun dans ces fichiers.
- **Contrôles** : `check_docs` 0 cassée, 0 périmée sur 5 566 ; `check_redundancy` 241, aucune dans ces fichiers.

## §CLÔTURE — 2026-12-27, « ÉVALUATIONS : TRADUCTION DISTANTE EN FLUX, RELANCE D'UN MODÈLE LOCAL » — ✅ commité (`bac56025d`, `fbc5ae736`, `1c6ad9b56`), non poussé — 🔚 `decision:note-partagee-entre-fournisseurs`, puis en-fr des deux modèles d'Albert

Décisions de Fabien du jour et détail : `WAMA_QUALITE §10.13`, « Décisions du 2026-12-27 ».
- ✅ Traduction distante en flux et bornée ; une boucle est comptée au modèle, une panne à sa source. Llama a ses 28 paires.
- ✅ Modèle local en délai : relancé, puis compté au modèle ; Ollama arrêté : jamais.
- ✅ Une réponse coupée (traduction locale) ou une page interrompue par une panne (OCR local) n'est plus rendue comme bonne.
- 📏 Deux relectures à neuf : treize écarts, onze corrigés, dont deux que la première correction avait introduits. `1c6ad9b56`
  n'est pas relu à neuf. 21 contre-épreuves rouges. Restes nommés au domicile.
- ⏳ Albert, en-fr : 850 phrases sur 1 012 pour Ministral, gpt-oss en cours ; le plafond du jour arrête la passe, et
  la commande `bench` se relance à la main le lendemain : elle reprend où elle en était.
- ⏳ « Un modèle, une évaluation » n'est tenu par aucun code : la décision ci-dessus l'attend.
- 🔴 Relancer WAMA (web, workers, service de traduction) : le code servi est celui d'avant.
- 📏 Rouges vus, aucun dans ces fichiers : `tests_temperature` (4), `AdjustmentBasisTest`, budget des noms de classes de
  test (136 > 135). `check_docs` : 0 cassée, 0 périmée sur 5 568.

## §CLÔTURE — 2026-12-27 (fin de nuit), « CHAQUE RÉGLAGE À SA CARD » — ✅ commité (`91fee0089`), servi, joué en service, non poussé — 🔚 au portage, les menus écrits à la main

Demande de Fabien : corriger les deux cas rares restants du bloc « UN MENU SANS SA LISTE… », puis clore. Règles à `CARD_DESIGN`.

- ✅ **Les deux cas** : un mode changé puis une autre card cliquée ; un enregistrement de plus de 5 s.
- ✅ **Trouvés en route, hors demande, corrigés parce qu'ils faussaient la même chose** : le volet d'un LOT gardait les
  réglages de la sélection d'avant, que le réglage suivant écrivait sur tout le lot (anonymizer et transcriber depuis le
  27/09, les autres depuis le 12/12 seulement : leur volet n'enregistrait rien avant — corrigé à la mesure le 27/12) ; les boutons d'Actions du volet ne faisaient plus rien après un réglage
  enregistré (introduit le 26/12 par `6c85dd28a`). ⚠ Des lots réglés au volet avant ce jour ont pu recevoir une valeur
  qui n'était pas la leur : ✅ recherché le 27/12, un seul lot possible (bloc « MENU GARDÉ OUVERT »).
- **Deux relectures à neuf** : la première a trouvé les deux défauts ci-dessus ; la seconde, trois défauts de la première
  correction (le volet passait à un partage HOMONYME après un retrait). Leur correction n'a pas été relue une troisième
  fois ; elle est gardée, rouge sans elle. Rien n'a été servi avant ces relectures.
- **Joués en service, verts, onze** : `panel_reflect` d'anonymizer, transcriber, reader, converter, describer, synthesizer ;
  `transcriber.settings`, `transcriber.batch_actions`, `composer.inspector_actions`, `common.absent_model.ui`,
  `common.absent_model_reload.ui`. `composer.panel_reflect` reste rouge (card de test de 210 s, curseur à 30 : dit le 26/12).
- **Restes** : ⏳ menus écrits à la main du cam_analyzer et des réglages d'utilisateur de l'anonymizer (au portage) ; ✅ 27/12
  (`86bd7502d`) le menu ouvert dans le volet et l'ordre des réglages du COMPTE.
- **Rouges** (neuf parts, 03 h 46) : les mêmes que ceux nommés au bloc du 26/12, aucun dans ces fichiers.
- **Contrôles** : `check_docs` 0 cassée, 0 périmée sur 5 568 ; `check_redundancy` 241, aucune dans ces fichiers.

## §CLÔTURE — 2026-12-27 (après-midi), « MENU GARDÉ OUVERT, RÉGLAGES DU COMPTE DANS L'ORDRE, LOTS RELEVÉS » — ✅ commité (`86bd7502d`, `00fb14a4f`), servi, joué en service, non poussé — 🔚 au portage, les menus écrits à la main

Demande de Fabien : chercher les lots qui ont reçu une mauvaise valeur, corriger les deux limites du bloc « CHAQUE RÉGLAGE À
SA CARD », revérifier, clore. Règles à `CARD_DESIGN`.

- ✅ **Menu ouvert dans les Actions du volet** : il le reste quand sa card est rendue à neuf, le clavier à sa place.
- ✅ **Réglages du compte** : un envoi à la fois, dans leur propre file, sans faire attendre une card.
- ✅ **Trouvé en route** : un réglage touché moins d'un quart de seconde avant de quitter la page était perdu ; il part.
  Mesuré dans un vrai Chromium devant un serveur lent, avant et après.
- 📏 **Lots relevés, en lecture seule** : 30 références de lot depuis le 14/10, 26 de lots disparus (surtout ceux des tests de
  nuit) ; sur 4 restants, un seul peut avoir reçu les réglages d'une autre sélection, le lot n° 563 de l'Anonymizer (15/10,
  trois cards). Résultats intacts : ils datent d'avant ; seule une relance lirait les nouvelles valeurs, et les anciennes
  sont retrouvées pour les trois. Un geste voulu n'est pas exclu. ⏳ Question posée à Fabien : les remettre ? Rien
  n'a été modifié. Angles morts : rien n'est tracé avant le 30/09, ni pour un lot supprimé ; un seul réglage changé
  depuis le résultat n'est pas compté.
- **Trois relectures à neuf** : neuf écarts corrigés. `00fb14a4f` (une coupure réseau dite, la taille comptée en octets) n'est
  pas relu à neuf ; ses deux cas sont gardés, rouges sans lui.
- **Joués en service, verts, huit** : `panel_reflect` d'anonymizer, anonymizer_01, transcriber, reader, describer,
  synthesizer ; `transcriber.settings`, `composer.inspector_actions`. L'ordre des envois et le départ de page n'ont pas de
  geste nocturne : tests V8, et la mesure ci-dessus.
- **Restes, à ce chantier** : ⏳ menus écrits à la main du cam_analyzer et des réglages d'utilisateur de l'anonymizer (au
  portage, décision de Fabien) ; ⏳ page quittée derrière un serveur lent : le dernier réglage peut croiser celui déjà en
  route (il faudrait un ordre lu par le serveur) ; ⏳ « un envoi après l'autre » est écrit trois fois en JS (`wama-inspector`,
  `wama-brick-layout`, `wama-card-layout`), candidat à une brique commune.
- **Rouges** (neuf parts, 15 h, aucun dans ces fichiers) : `tests_temperature` (3), `tests_display_format` (durée écrite à la
  main), `tests_preview_entry` (`wama-queue`), `tests_queue_dnd` (« Filiation » au menu), `tests_volet` (3 : page des
  langues, touche écrite dans `brick-segment-list`, page sans section), `tests_inspecteur_registre` (`_supervision`),
  `tests_settings_surfaces` (2), `tests_theme` (`wama-demo`), `tests_identifier_language` (budgets 2524 et 136, rien de ces
  fichiers), `tests_node_settings` (avatarizer, modeler_01).
- **Contrôles** : `check_docs` 0 cassée, 0 périmée sur 5 566 ; `check_redundancy` 246, aucune dans ces fichiers.
