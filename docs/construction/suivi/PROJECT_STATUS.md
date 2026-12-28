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
**103** décision(s) en attente.

- **[Route d'auto-génération des apps](../architecture/WAMA_APP_GENERATION_ROUTE.md)**
  - `decision:pipeline-ordre-des-six-travaux` — L'ordre de la suite, à Fabien (D5, consigné le 2026-11-10) : six travaux restent — l'épinglage de la version référencée (et le signal « le…
  - `decision:garder-sur-un-lot` — À trancher par Fabien — deux relecteurs neufs l'ont lu en sens inverse le 2026-12-24 : « la réponse du lot vaut pour toutes les filles »…
  - `decision:ocr-positionne` — Restent de B, chacun une question avant le code : l'OCR positionné (anonymizer, translator, page de partition —…
  - `decision:coupe-mode-conserver` — décision de Fabien sur le mode « Conserver » et la note. Revérification du 2026-12-02 (relecteur neuf, après la relance) — ramené : ① les…
  - `decision:piste-de-reglage-d-un-lot` — la piste de réglage d'un LOT, à trancher : aujourd'hui un réglage qui varie dans le temps se pose sur une card, pas sur un lot
- **[Formalisme de card](../ui/CARD_DESIGN.md)**
  - `decision:card-pied-de-lot` — à trancher par Fabien, sur maquettes : ce que le pied montre et où (ligne d'évaluation, meilleure version, actions du lot) ; la forme d'un…
  - `decision:contenu-de-la-page-direct` — CE QUE PORTE DIRECT, À REPENSER — question de Fabien du 2026-12-13 : « La page Direct sert à une card seule (unique). La preview n'y…
  - `decision:vitesse-et-hauteur-du-son` — Constat à trancher (Fabien) : la « vitesse » change aussi la HAUTEUR, contrairement à sa docstring (« sans changer le pitch ») — c'est vrai…
- **[Volets gauche et droit](../ui/WAMA_VOLETS.md)**
  - `decision:volet-panneaux-de-reglages` — Décision ouverte, pour Fabien : « Paramètres du volet » et « Réglages de l'élément » (brique de SURFACE) sont de même nature — une seule…
  - `decision:menu-faire-entrer` — un bouton « + » dans l'en-tête, court (fichiers, classeurs et projets, connaissances, connexions, atelier), lu des déclarations des…
  - `decision:place-des-projets` — un projet reste un TYPE de classeur, que le « + » de « Mes classeurs » offre directement (unanimité du concile), au lieu de la section «…
  - `decision:menu-affichage-suite` — ce que ce menu pourrait offrir d'autre (un seul volet, la densité des cards, le thème, l'opacité du cadre, la page Agencements). Gardes :…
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
  - `decision:transcriber-manifeste-translategemma` — Décision de Fabien attendue : ce modèle ne figure plus parmi ceux que les menus du Transcriber proposent — retrait voulu (le manifeste se…
  - `decision:mesures-taches-sans-ensemble` — 52 modèles locaux au moins n'ont aucune mesure possible — segment (10), text-to-music (7), text-to-speech (7), classify, obb, pose et…
  - `decision:notes-sans-decoupage` — 49 notes RÉUSSIES depuis le 20/12 ont été prises d'un seul bloc au-delà de la borne du moteur (Qwen3-ASR 0.6B 19, Parakeet 15, Kyutai 8,…
- **[Harnais d'agents — état de l'art](../ia/WAMA_HARNESS.md)**
  - `decision:assistant-liste-outils-une-fois` — ne plus envoyer la liste d'outils DEUX fois (texte et déclaration native) à un modèle qui reçoit la déclaration
  - `decision:assistant-suite-d-une-tache` — faut-il qu'une fin de tâche RAPPELLE le modèle quand l'utilisateur a demandé une suite (« confronte », « puis résume ») ? Un tour de plus…
- **[Vision d'ensemble](../mondes/WAMA_VISION_COMPLET.md)**
  - `decision:dossiers-de-code-par-nature` — question de Fabien, 2026-12-28 : des apps deviennent inter-mondes, un rangement du code par monde a-t-il encore un sens ? Mesuré : le monde…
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
  - `decision:cam-campagne-des-bascules` — Fabien : lancer l'étape 1 (elle réécrit des passes), puis la campagne 3-4
  - `decision:cam-filtre-reflets-fixes` — Fabien : revoir ou retirer ce critère
- **[Transcriber — correction assistée](../../../wama/transcriber/TRANSCRIBER_CORRECTION.md)**
  - `decision:tout-accepter-les-variantes` — « Tout accepter » abîme le texte voté : le bouton (brick-text-proposals.js, all) applique aussi les mots des autres versions, contre la…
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
  - `decision:composer-3d` — une app pour composer une scène dans WAMA ? à rouvrir quand la marche ③ aura montré ce qu'on corrige à la main
  - `decision:virtualib-acces` — reprendre le contenu de Virtualib dans la médiathèque de WAMA plutôt que s'y connecter ? Et que disent les contrats d'achat des objets ?
  - `decision:export-d-app` — Exporter une app hors de WAMA, à trancher : le périmètre du cœur (comptes, partage, assistant) ; le moment ; l'ordre des ajouts au…
  - `decision:librairies-pdf` — (a) la licence de pymupdf-layout 1.27 (garder, retirer, ou monter à PyMuPDF 2.x après lecture de sa licence) ; (b) monter PyMuPDF 1.27 →…
  - `decision:writer-moteur-de-diapositives` — D2 — Moteur de diapositives à vendoriser (reveal.js ou autre) — licence, hors-ligne
  - `decision:writer-figer-un-rendu` — D3 — Figer un rendu de section : comment, et que devient-il quand le fond change ?
  - `decision:writer-envoyer-une-card` — D4 — Envoyer une CARD, pas un fichier : l'app a besoin du contexte de la card (réglages, modèle, résultats, provenance — to_dict()), pas…
  - `decision:marquage-des-contenus-generes` — calendrier et exemptions du règlement européen sur l'IA (art. 50 : marquage des contenus synthétiques, mention des hypertrucages) ;…
  - `decision:licence-web-de-la-police` — TT Norms reste nommée, servie seulement par un poste qui l'a (Fabien se renseigne sur une licence web)
  - `decision:vitrine-instance-ou-site` — La présentation est-elle une page de l'instance (l'accueil des visiteurs, enrichi) ou une partie du site séparé de §30.3, qui n'expose pas…
  - `decision:vitrine-ouvrir-une-app` — « Ouvrir » une app depuis sa card : son onglet Direct (il faut un compte), ou l'app PUBLIÉE à sa propre adresse (WAMA_VOLETS §3-ter, dont…
  - `decision:data-registres-page` — les entrées et sorties du monde Data (registres data_readers, data_export_formats, data_containers) : une page à elles, et un manifeste par…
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
- [décembre 2026](journal/2026-12.md) — 42 blocs
- [novembre 2026](journal/2026-11.md) — 161 blocs
- [octobre 2026](journal/2026-10.md) — 229 blocs
- [septembre 2026](journal/2026-09.md) — 131 blocs
- [août 2026](journal/2026-08.md) — 70 blocs
- [juillet 2026](journal/2026-07.md) — 49 blocs, dont les sections numérotées §0 à §42
- [juin 2026](journal/2026-06.md) — 6 blocs, dont les sections numérotées §14 à §19
<!-- /WAMA:FAITS(journal) -->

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

**À trancher par Fabien** : ~~taille et bord d'un volet, par page ou pour toutes~~ (✅ par page, 2026-12-27). ✅ Tranchés le 2026-12-26 : un cadre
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
✅ Taille et bord d'un volet : par page (Fabien, 2026-12-27). ⏳ Pas décidé : magnétisme.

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

## §SUITE — 2026-12-26 (soir), « NOTES, ÉVALUATIONS : REPRISE DES MESURES INTERROMPUES, DISPONIBILITÉ PAR FOURNISSEUR » — livré — 🔚 note partagée entre fournisseurs : ✅ tranchée et livrée le 2026-12-27 (`WAMA_QUALITE §10.13`)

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

## §CLÔTURE — 2026-12-27, « ÉVALUATIONS : TRADUCTION DISTANTE EN FLUX, RELANCE D'UN MODÈLE LOCAL » — ✅ commité (`bac56025d`, `fbc5ae736`, `1c6ad9b56`), non poussé — 🔚 note partagée entre fournisseurs : ✅ tranchée et livrée le 2026-12-27, puis en-fr des deux modèles d'Albert

Décisions de Fabien du jour et détail : `WAMA_QUALITE §10.13`, « Décisions du 2026-12-27 ».
- ✅ Traduction distante en flux et bornée ; une boucle est comptée au modèle, une panne à sa source. Llama a ses 28 paires.
- ✅ Modèle local en délai : relancé, puis compté au modèle ; Ollama arrêté : jamais.
- ✅ Une réponse coupée (traduction locale) ou une page interrompue par une panne (OCR local) n'est plus rendue comme bonne.
- 📏 Deux relectures à neuf : treize écarts, onze corrigés, dont deux que la première correction avait introduits. `1c6ad9b56`
  relu à neuf depuis (`cd896a97a`). 21 contre-épreuves rouges. Restes nommés au domicile.
- ⏳ Albert, en-fr : 850 phrases sur 1 012 pour Ministral, gpt-oss en cours ; le plafond du jour arrête la passe, et
  la commande `bench` se relance à la main le lendemain : elle reprend où elle en était.
- ✅ « Un modèle, une évaluation » : tenu par le code depuis le 2026-12-27 (`8b79b357c`).
- 🔴 Relancer WAMA (web, workers, service de traduction) : le code servi est celui d'avant.
- 📏 Rouges vus, aucun dans ces fichiers : `tests_temperature` (4), `AdjustmentBasisTest`, budget des noms de classes de
  test (136 > 135) — les trois soldés le même jour (`cd896a97a`, `b812ce1cf`). `check_docs` : 0 cassée, 0 périmée sur 5 568.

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
  portage, décision de Fabien) ; ✅ 27/12 (demande suivante) page quittée derrière un serveur lent : le plus récent reste
  (`utils/settings_order`) ; ✅ 27/12 « un envoi après l'autre », écrit quatre fois en JS, l'est une fois
  (`WamaApp.sendLine`).
- **Rouges** (neuf parts, 15 h, aucun dans ces fichiers) : `tests_temperature` (3), `tests_display_format` (durée écrite à la
  main), `tests_preview_entry` (`wama-queue`), `tests_queue_dnd` (« Filiation » au menu), `tests_volet` (3 : page des
  langues, touche écrite dans `brick-segment-list`, page sans section), `tests_inspecteur_registre` (`_supervision`),
  `tests_settings_surfaces` (2), `tests_theme` (`wama-demo`), `tests_identifier_language` (budgets 2524 et 136, rien de ces
  fichiers), `tests_node_settings` (avatarizer, modeler_01).
- **Contrôles** : `check_docs` 0 cassée, 0 périmée sur 5 566 ; `check_redundancy` 246, aucune dans ces fichiers.

## §CLÔTURE — 2026-12-27 (soir), « ÉVALUATIONS : NOTE PARTAGÉE ENTRE FOURNISSEURS, QUATRE RELECTURES À NEUF, TESTS SANS ORDRE » — ✅ commité (`8b79b357c`, `cd896a97a`, `0b3b031c7`), non poussé — ✅ fini le 2026-12-28 : en-fr des deux modèles d'Albert, graphique du rapport de traduction

Détail et limites : `WAMA_QUALITE §10.13`, « Décisions du 2026-12-27 » ; lanceur de tests : `WAMA_VERIFICATION §11.4`.
- ✅ La note d'un modèle sert au même modèle servi ailleurs ; le remesurer est refusé, sauf choix explicite (`--remeasure`).
- ✅ Défaut du lanceur de tests corrigé : le registre Celery est rempli avant le premier test, l'ordre ne compte plus.
- ✅ Corrigés en revérifiant : long paragraphe à traduire, page de PDF tombée sur une panne, réponse d'Ollama coupée en
  route (traduction, OCR, assistant), modèles comptés deux fois ; cinq gardes en retard sur le produit remises à jour.
- 📏 24 contre-épreuves rouges ; 255 tirages réels comparés, aucun ne change. `0b3b031c7` n'est pas relu à neuf.
- ⏳ Albert, en-fr : gpt-oss 996 phrases sur 1 012, Ministral 850 ; aucune des deux rangée, le plafond du jour bloque. La
  commande `bench` se relance à la main et reprend où elle en était ; ensuite, revoir le graphique du rapport (non commité).
- ⏳ `decision:identite-unique-du-modele` : 253 des 484 modèles distants n'ont pas de dépôt déclaré, donc ni partage ni refus.
- 🔴 Relancer WAMA (web, workers, service de traduction). `imager_01` à régénérer ; migration 0039 de `model_manager` non commitée.
- ⚠ La base de test partagée garde un compte `wama_nightly_test` écrit hors transaction le 27/12 à 15:58, origine non
  établie : `TurnWaitTest.test_a_test_account_teaches_nothing` est rouge tant qu'il y est. Le retirer attend l'accord de Fabien.
- 📏 Rouges vus d'autres chantiers : budget des routes sans outil (94 mesuré, 95 déclaré), copie servie de `wama-app-base.js`.

## §REPRISE — 2026-12-27 (soir), « BRIQUES UI : L'EXPLORATEUR SE LIT D'UNE PIÈCE, LE MENU D'AFFICHAGE » — ✅ commité (`98fb6a720`, `9dc264ab2`, `bcea8edca`), non poussé — 🔚 la brique « Fichiers » imbriquée, dès l'accord de Fabien

Détail, gardes et proposition : `WAMA_VOLETS §3-ter`, « LES QUATRE SECTIONS DE L'EXPLORATEUR SE LISENT PAREIL », « LE MENU
D'AFFICHAGE », « L'EXPLORATEUR, SUITE ».

- ✅ **Quatre titres, une allure** : flèche, retrait, taille ; un petit « + » et l'icône vers la page, déclarés par la brique ;
  l'icône à la couleur que le menu donne à cette page ; un clic sur un titre replie.
- ✅ **Menu du bouton des volets** : plein écran de la zone centrale, disposition par défaut sans cadenas ; outil
  `show_full_screen`.
- ✅ **Défauts** : filtre du model manager sur téléphone ; médias témoins des lots de test, effacés avant leurs cards ; barre
  du haut qui débordait, cadenas laissé ouvert, sur tablette et téléphone ; épingle d'un volet à trois onglets, hors du volet.
- **Joués, verts** : `common.page_controls` 41/41, `panel_layout` 33/33, `centre_layout` 64/64, `surface_palette` 25/25,
  `surface_layout` 22/22, `binders` 24/24, `tree_send_to_menus` 10/10, `describer.layout` 82/82, téléphone et tablette. Douze
  contre-épreuves au navigateur, toutes rouges. `common.layout.screens` (232 pages, 19 min) a montré les deux derniers
  défauts, corrigés et rejoués à part, pas en entier ; il y reste une étape de card du composer au téléphone (+38 px),
  dans un bloc qu'une autre session modifie.
- **Rouges, aucun de ce travail** : `tests_volet` (page des langues, touche écrite dans `brick-segment-list`, page sans
  section), `tests_ui_bricks_page` (`queue_front` lu dans la visionneuse), `tests_surfaces` (« earlier » / « later »),
  `tests_identifier_language` (2524 et 136), `tests_tool_api_coverage` (deux, lus sur HEAD seul : base neuve d'un worktree).
- ⚠ **À la session « visiteur sans compte »** : `98fb6a720` a pris une modification de `wama-assistant-chat.js` (le chat sans
  bouton de fichier), complète dans ses deux copies ; il n'y a rien à refaire.
- 🔴 Relancer web, workers, Discord et MCP. ⏳ `decision:brique-fichiers-imbriquee`, `decision:menu-affichage-suite`.

## §CLÔTURE — 2026-12-27 (soir), « SUPPRIMER : CE QUE LA FENÊTRE DIT ET PROPOSE, CAS PAR CAS » — ✅ commité (`6f6dddadc`, `c47055abe`, `4382ba41e`, `e68ec0b31`), non poussé, à relancer — ✅ restes soldés le soir même (`bbd0aba17`)
- **Demande de Fabien** : *« selon les filiations, les partages, etc, la modale de suppression propose les choix de
  suppression […] il faut bien ajouter tous les tests nécessaires »*. La table des cas vit à `ROUTE §10.7.17`.
- **Neuf** : la fenêtre nomme ce qui a été tiré d'une card et propose de le supprimer aussi (décoché) ; elle dit qu'une
  card partagée est cédée, pas supprimée ; « Effacer partout (RGPD) » porte la même case (migration `common/0086`,
  APPLIQUÉE à la base réelle) ; l'assistant lit la même question.
- **Défauts anciens, corrigés** : une card privée pouvait être proposée à qui avait reçu sa sœur de lot (depuis le
  23/12) ; deux cards d'un lot partagées à des personnes différentes, l'une pouvait recevoir celle de l'autre ; la fenêtre
  annonçait « définitive » la suppression d'une card partagée et offrait d'en supprimer le fichier. Aucun cas en base :
  aucune cession n'a jamais attendu de réponse au moment de la mesure.
- **Trois relectures à neuf** : chaque correction a ramené des écarts ; la troisième n'en a rendu aucun bloquant. Les
  corrections qu'elle a demandées (`e68ec0b31`) ne sont PAS relues à neuf ; leurs sept mutations rougissent.
- **Traces des cards retirées** : 6 191 lignes comptées, RIEN n'est effacé — `complete_lineage --removed-cards --apply
  --backup <fichier hors du dépôt>` attend le oui de Fabien. → ✅ *donné et joué le 2026-12-27 (nuit) : 6 195 lignes.*
- **Restes, à ce chantier** (`ROUTE §10.7.17`, « Limites dites ») : un asset partagé est retiré à ceux qui l'ont reçu au
  lieu d'être cédé ; la médiathèque et le gestionnaire ne disent pas ce qui a été tiré d'un fichier ; glisser une card hors
  d'un lot laisse la ligne du lot ; le Lab supprime hors de cette fenêtre. → ✅ *les quatre soldés, `bbd0aba17`.*
- **Rouges de HEAD, sur un arbre isolé à `4382ba41e`, d'autres sessions** : `tests_send_to…reveals_the_section…`
  (`WamaPanels.reveal`, `6bed3a8bb`) ; `tests_tool_api_coverage…an_address_the_card_keeps…` (`add_to_avatarizer`) ;
  `tests_process_pipeline…exported_manifest…` (imager, converter : corpus à régénérer) ; `tests_surfaces.TrackLanesTest…`
  (`earlier` / `later`). `…every_file_port_of_every_creator…` n'est qu'un effet de l'arbre isolé (jumelles absentes).
  Dans l'arbre de travail seulement : `tests_retention…recent_copy…` (`modeler_01`, sans entrée).
- **Contrôles** : `check_docs` 0 cassée, 0 périmée sur 5 583 ; `check_redundancy` aucune dans ces fichiers ; gestes
  `common.released_files` 34/34 et `converter.erase_shared` 20/20 sur serveur jetable (leur premier essai s'arrête parfois
  au délai, machine chargée).

## §PALIER — 2026-12-27 (nuit), « UN RÉGLAGE CHANGÉ SE DIT : DE QUOI À QUOI, QUAND, PAR QUI » — ✅ commité (`5d13814b9` et le suivant), non poussé, à relancer (web + workers) — 🔚 versions collaboratives : le mode « modification » (`WAMA_COLLABORATION §3bis.1`, marche 8b)

Demande de Fabien du 27/12 : dire l'ancien réglage sur une étape périmée ; dater et signer la modification quand la card
est partagée ; le rappeler sur la page « Partages » ; fermer le cas du dernier réglage doublé par le précédent ; une seule
file d'envoi en JS. Domiciles : `WAMA_COLLABORATION §2.2, §5.3, §7.0bis` et `CARD_DESIGN`.

- **Livré** : le réglage est un geste de l'historique (`setting_changes`), depuis tous les écrans ; l'étape périmée dit
  pourquoi ; la tuile de « Partages » dit ce que les autres ont modifié ; `settings_order` + `WamaApp.sendLine`.
- **Change pour l'utilisateur** : une étape dont le réglage revient à sa valeur du lancement redevient à jour
  (`settle_back`) ; un curseur de qualité vide rempli de ce qu'il valait déjà ne périme plus rien.
- **Gestes joués** (serveur jetable) : `.setting_history` vert sur les pages de file réelles et les jumelles (trois pages
  sans card à régler sautées : médiathèque, model manager, Studio) ; `common.collaboration_cycle` 12/12 ;
  `common.surface_output_settings`, `common.image_keys`, `common.card_menu_versions`, `composer.stem_mixer`,
  `transcriber.editor_parity` verts.
- **Rouges de HEAD, d'autres sessions** : `tests_process_pipeline…exported_manifest…` (converter, imager) ;
  `tests_surfaces.TrackLanesTest…` (`earlier` / `later`, `02e87df5e`), donc `common.preview_time_zone`. Dans l'arbre
  seulement : `tests_service_control.EnvironmentsTest…`, `tests_process_pipeline…the_line_keeps…` (`modeler_01`).
- **Limites** : une card et le lot qui la contient ont deux adresses, donc deux rangs d'envoi ; un onglet ouvert avant la
  relance garde l'ancien JS jusqu'à son rechargement ; rien d'antérieur à l'historique n'a de date ni d'auteur.
- ✅ Lot n° 563 de l'Anonymizer : ses réglages restent tels quels (« rien à faire », Fabien, 2026-12-28).

## §PALIER — 2026-12-27 (nuit), « ÉVALUATIONS : CARTOGRAPHIE DE L'ENSEMBLE » — ✅ commité (`6ad1bf1bb`, `2f5af16d6`), non poussé — ✅ fini le 2026-12-28 : en-fr des deux modèles d'Albert, graphique du rapport de traduction

Demande de Fabien : vérifier en profondeur les lots d'évaluation, les mesures et les tests de nuit. Détail, chiffres et restes : `WAMA_QUALITE §10.14` ; nuit : `WAMA_VERIFICATION §12.13`.
- ✅ Sept défauts corrigés, dont plusieurs perdaient des mesures en silence ; puis cinq points d'une relecture à neuf (`2f5af16d6`, lui-même non relu).
- 📏 Contre-épreuves rouges pour chaque garde neuve ; 29 ensembles, 112 cases manquantes, dont 19 pour un modèle sans moteur (Cohere Transcribe 2.0).
- ⏳ Deux décisions, à leur ligne au §10.14 : la charge des tests dépasse la nuit ; 52 modèles au moins n'ont aucune mesure possible.
- ⏳ À lire sur le premier rapport de nuit après la relance : `planned.added`, et les 21 cards perdues requalifiées au départ.
- 🔴 Relancer WAMA (web, workers, beat, service de traduction). Migration 0039 de `model_manager` non commitée ; `imager_01` à régénérer.

## §CLÔTURE — 2026-12-27 (nuit), « SUPPRIMER : LES QUATRE LIMITES SOLDÉES, LES TRACES EFFACÉES » — ✅ commité (`bbd0aba17`), non poussé, à relancer (web, workers, beat, Discord, MCP) — 🔚 rien d'ouvert à ce chantier, sauf la limite « une seule portée par lot » (`ROUTE §10.7.17`)
- **Demande de Fabien** : *« Il faut régler les limites que tu indiques et tu peux effacer les traces inutiles »*. Solde les
  quatre restes du bloc « SUPPRIMER : CE QUE LA FENÊTRE DIT ET PROPOSE » du même jour ; domicile `ROUTE §10.7.17`.
- **Livré** : médiathèque et gestionnaire de fichiers disent ce qui a été tiré de ce qui part ; un asset partagé est cédé,
  plus retiré ; les sessions du Lab passent par la fenêtre commune ; la ligne de partage d'un lot suit ses cards. Au passage :
  « Modifier » et « Supprimer » de la page médiathèque répondaient 404 depuis le 17/03.
- **Le droit de collaborer** vit sur les cards que la personne voit ; collaborer sur une card ouvrait ses sœurs de lot. En
  base, huit lots partagés en collaboration, aucun touché. La file dit, dans un lot reçu, quelle card se modifie.
- **Traces des cards retirées** : 6 195 effacées avec l'accord de Fabien, copiées avant dans
  `_backup_provenance_2026-12-27` (à côté du dépôt) ; mesures de qualité et filiations inchangées, comptées avant et après.
- **Relectures à neuf** : cinq. Les quatre premières ont ramené des défauts de droits, tous corrigés avant ce commit ; la
  cinquième, aucun de droit, quatre d'affichage ou de coût. Leur correction n'est PAS relue à neuf ; ses contre-épreuves
  rougissent et ses gestes sont rejoués.
- **Gestes joués** (serveur jetable) : `common.removal_outside_queues` 13/13 (neuf), `common.collaboration_cycle` 17/17,
  `common.released_files` 34/34, `converter.erase_shared` 20/20, et les sept autres cycles de partage et de transfert.
- **Tests** : l'effacement qui emporte ses traces (`follow_deletions`) rendait cinq gardes d'orphelins rouges ou vides ;
  elles fabriquent maintenant leur orphelin sous l'ORM. Quatre rouges intermittents de `tests_kept_revision_outputs`
  élucidés et soldés : deux modèles de l'Enhancer au même numéro partageaient le fichier témoin.
- **Contrôles** : le périmètre rejoué sur un arbre isolé de `bbd0aba17` (1 899 tests), médiathèque et gestionnaire sur l'arbre
  principal (369) : aucun rouge de ce chantier ; 66 modules de plus qui effacent quelque chose, joués avant le commit (2 728 tests). `check_docs` 0 cassée, 0 périmée ; `check_redundancy`
  rien dans ces fichiers ; budget de langue 2522 → 2520. 45 contre-épreuves, dont 30 mutations rouges.
- **Rouges de HEAD, d'autres sessions, laissés** — `tests_tool_api_coverage` : budget des routes sans outil 95 contre 94, et sa
  mesure à la page (`b812ce1cf`), `…an_address_the_card_keeps…` (`add_to_avatarizer`) ; `tests_login_required` de la médiathèque
  (15 routes : 403 au lieu de 302), `tests_media_index…signed_in_account`, `tests_vocals…a_visitor_is_refused` (tous trois : la
  fermeture aux visiteurs) ; `tests_sharing…chaque_gabarit_de_card…` (`_cards.html`, `2b7bc07cf`) ;
  `tests_process_pipeline…manifest…corpus` (imager, converter) ; `tests_codegen_lot…stale_instance` ;
  `tests_manifest_proposals…measured_constraints…` (`e08006228`) ; `tests_task_skeleton_contract…no_glue…` (`_restore_face`,
  avatarizer) ; `tests_surfaces.TrackLanesTest…` (`02e87df5e`). Par les jumelles de l'arbre seulement :
  `…common_step_that_draws…` (`transcriber_01`), `…line_keeps_what_was_applied…` et `tests_retention…recent_copy…`
  (`modeler_01`), `tests_voice_refs…through_the_door` (`avatarizer_01`).
- ⚠ `media_library.tests.tests_object3d` ferme la connexion à la base sur un arbre isolé et fait tomber tout ce qui le suit
  (137 erreurs, vu aussi sur le commit parent) : le jouer à part.

## §PALIER — 2026-12-28 (nuit), « MODE MODIFICATION, ÉTAPE 1 : CHACUN SA VERSION » — ✅ commité (`74d4b90d4`), non poussé, à relancer (web + workers, migration `common/0087`, choix seuls) — ✅ gestes joués en service le 2026-12-28, étape 2 faite le même jour

**Fait** : la personne qui a reçu une card en « Modification » obtient SA version au premier réglage qu'elle change ;
l'originale n'est jamais touchée. Règles, table des classeurs, effacement et limites : `WAMA_COLLABORATION §3bis.4`.
- **Question de Fabien (card partagée à une personne ET rangée dans un classeur partagé avec elle et d'autres)** : le droit
  direct n'est jamais abaissé, chacun a le plus large des siens, le classeur retiré ne reprend que ce qu'il a donné ; un
  classeur se partage aussi en « Modification » ; une version n'entre pas d'elle-même dans un classeur que la personne partage.
- **Preuves** : périmètre en neuf parts sur l'arbre fusionné ; 52 contre-épreuves rouges ; `common.own_version_cycle` 13/13,
  `received_card_duplicate` 6/6, `received_child_alone` 6/6 sur serveur jetable. Quatre relectures à neuf ; la correction de la
  quatrième (« Sortie » d'une version, `output_process.own_sources`) n'a PAS été relue à neuf, ses tests seuls la tiennent.
- **Pas joués en service** : `own_version_cycle`, `received_card_visible`, `received_child_alone`, `collaboration_cycle`,
  `binders`, `person_share_cycle` (les trois derniers rougissent sur le serveur jetable AVEC et SANS ce travail).
- **Rouges antérieurs, établis sur HEAD nu (`b9bce8580`)** : `tests_output_formats…test_the_denoiser_is_drawn_by_its_task…` ;
  `tests_task_skeleton_contract…test_no_glue_composes_its_output_place_by_hand` (avatarizer, `_restore_face`) ; `tests_volet`
  (3) ; `tests_codegen_lot` (instance périmée) ; `tests_tool_api_coverage` (4) ; `avatarizer…SilentAutoTest` ;
  `synthesizer…BarkIsInstalledByTheRouteTest` ; `composer…TheWriteButtonLivesOnTheFieldTest` (401 au lieu de 403).
- **Restent** : étape 2 (suivre l'originale ; se détacher quand le partage est retiré ou l'originale supprimée) ; étape 3
  (consulter et comparer les versions entre tous les participants, en reprendre une). ✅ *étape 2 faite le même jour ; le lot n° 563, rien à faire (Fabien).*

## §CLÔTURE — 2026-12-28 (après-midi), « ÉVALUATIONS ET NUIT ENCHAÎNÉE : DEUX RELECTURES À NEUF » — ✅ commité (`eec6fb7e3`, `f9e29853a`, `3763780df`, `182ad72fd`, `8977cc29d`, `506ec6f77`), non poussé — 🔴 relancer WAMA (beat ET workers) avant la nuit — 🔚 lire la première nuit enchaînée

- 🔴 **Le planning en service est ARRÊTÉ depuis 14:27:48** (défaut de `eec6fb7e3`, corrigé par `8977cc29d`, observé dans `logs/celery-beat.log`) : sans relance,
  ni sauvegarde, ni purge, ni tests, ni action programmée. Relancé avant 01:30, la nuit suit son cours ; après, l'enchaînement part aussitôt.
- ✅ **Nuit** (`WAMA_VERIFICATION §12.14`) : sauvegardes → relance des incomplètes → purge → tests ; la purge exige la preuve que médias et base sont
  sauvegardés dans son passage, sinon elle est reportée à la nuit suivante et le dit (décisions de Fabien du jour).
- ✅ **Mesures** (`WAMA_QUALITE §10.14`) : une mesure s'arrête à l'échéance, reprend la nuit suivante, garde son rang parmi les tests dus, se nomme dans la file.
- 📏 **Traduction** : 12 modèles au rapport, dont 7 sur les 28 paires ; Albert terminé. Restent quatre modèles locaux, une paire chacun, posés par les nuits :
  qwen4, qwen3.8, Gemma 4 31B QAT, Muse-Glimmer. Autres mesures dues : quatre lectures de pages, sept bancs du code, un lot du Transcriber.
- **Preuves** : 22 contre-épreuves rouges sur ces trois derniers commits. ⚠ `506ec6f77` n'est pas relu à neuf (ses gardes seules le tiennent).
- **Rouges connus, laissés** : `tests_tool_api_coverage` (2 : budget des routes sans outil 95 contre 94) ; `tests_limits.LimitsPageTest` (4) et
  `tests_media_tests_hygiene` (4), par le compte `wama_nightly_test` resté dans la base de TEST le 27/12 — Fabien : à la session qui l'a créé.
- ⏳ À lire après la première nuit : heures des étapes (`[chain]`), mesures placées. ⏳ Restes à leur ligne : témoin de vie de `beat`, calendrier de la purge
  reportée (`§12.14`) ; `decision:mesures-taches-sans-ensemble`, cases périmées, supervision des mesures (`§10.14`).
- 🔴 Héritage : migration 0039 de `model_manager` non commitée (Fabien : on ne commite pas les migrations) ; `imager_01` à régénérer.

## §PALIER — 2026-12-28 (après-midi), « MODE MODIFICATION, ÉTAPE 2 : CE QU'ON N'A PAS CHANGÉ SUIT L'ORIGINALE » — ✅ commité (`e3659707d`), relancé, joué en service 19/19 — migration `common/0088` appliquée à la main le jour même : « relancer » depuis WAMA ne joue PAS les migrations (seuls `start_wama_prod.sh` et `start_wama_dev.sh` le font)

**Fait** : la version d'une personne reçoit ce que l'originale a de neuf — réglages, entrées, pistes, étapes ajoutées,
résultat —, sauf ce que la personne a changé chez elle. Partage retiré ou originale supprimée : elle reste, seule.
Brique `common/services/fork_follow.py` ; règles et limites : `WAMA_COLLABORATION §3bis.4`.
- **Étape 1 jouée en service** : `received_card_visible` 7/7, `received_child_alone` 6/6, `collaboration_cycle` 17/17, `binders`
  24/24, `person_share_cycle` 23/23. `own_version_cycle` rougissait par le scénario lui-même (base lue sous Playwright) : corrigé.
- **La ⚙ et le volet n'envoient plus que ce qu'on y a CHANGÉ**, dans toutes les apps (`WamaParams.touched`) : une page ouverte
  depuis un moment remettait les anciennes valeurs, au nom de la personne.
- **Preuves** : `common.own_version_cycle` 19/19 sur serveur jetable (contre-épreuve `neutralize='follow'` rouge) ; `<app>.settings` et `<app>.setting_history` rejoués sur sept apps : deux rouges, rouges aussi sans ce travail (`converter.settings`, 49 montré 50 ; `composer.setting_history`, étape « plan » restée périmée) ;
  49 contre-épreuves rouges ; périmètre large en cinq parts. Trois relectures à neuf ; les corrections de la troisième (texte
  d'un prompt « le mien », menu retombé sur une autre valeur, ordre des verrous d'un renommage) tenues par leurs tests seuls.
- **Cinq rouges de `tests_cap_from_js` étaient les miens** (`5d13814b9`), dits antérieurs à tort : réparés.
- **Rouges antérieurs, établis sur le commit nu `3763780df`** : `tests_auto_model` (6), `tests_process_governance` (4),
  `test_no_glue_composes_its_output_place_by_hand`, `tests_media_tests_hygiene.LesTemoins…` (4), `tests_surfaces.TrackLanesTest…`,
  manifestes imager et converter (`tests_process_pipeline`), `tests_tool_api_coverage` (4), `tests_volet` (3),
  `tests_sharing…chaque_gabarit_de_card…`, `composer…TheWriteButtonLivesOnTheFieldTest…`.
- **Lot n° 563 de l'Anonymizer** : rien à faire (Fabien, 2026-12-28).
- **Idée de Fabien, consignée, pas commencée** : la PROTECTION d'un élément (« Données sensibles », « Verrouillée ») —
  `ROADMAP §16.4bis`, trois questions pour lui.

## §PALIER — 2026-12-28 (fin d'après-midi), « LA CARTE OCCUPÉE N'EST PLUS UN ÉCHEC, LE PLANNING MUET SE VOIT » — ✅ commité (`c1773ec2c`, `cc5d3c77c`, `bf1e0d199`), non poussé — 🔴 relancer WAMA (web, TOUS les workers, beat) — 🔚 lire la première nuit enchaînée

- ✅ **Carte graphique** (`WAMA_QUALITE §10.14`, `ROADMAP` gouverneur cas (b)) : chaque process GPU rend sa mémoire vide ; avant d'attendre, les modèles
  inutilisés partent un par un, jamais la voix gardée chaude ni un modèle en service ; « ne tient pas » se confirme dans la durée ; une mémoire épuisée derrière
  d'autres modèles relance une fois.
- ✅ **Mesures** : le délai de 7 jours ne vaut plus que pour un échec du MODÈLE. Empêchée par la machine, une mesure est due aussitôt, attend la carte, et
  passe après les personnes, dans la file comme derrière une card qui attend sa place. Relevé en lecture seule : 16 de VibeVoice-ASR-HF, 4 de Fluid Speech, 1 de LinTO.
- ✅ **Planning** (`WAMA_VERIFICATION §12.14`) : `beat` muet dix minutes est dit arrêté et relancé ; une purge reportée se lit à sa nuit au calendrier.
- ✅ Trouvé en route, antérieur : un environnement ajouté deux fois en cinq secondes s'écrivait deux fois (`bf1e0d199`).
- ⚠ Change aussi pour une card ordinaire : un refus dû à d'AUTRES modèles attend cinq minutes avant d'être dit, et devient passager (repris dans un lot).
- **Preuves** : deux relectures à neuf (un bloquant, sept corrections) ; contre-épreuves toutes rouges. ⚠ Les corrections de la SECONDE relecture (le tour cédé) ne sont pas relues à neuf.
- ⏳ À voir en service après la relance : les mesures repartent au palier bas ; `logs/beat_sent` avance ; la carte se libère devant une card qui attend.
- ⏳ Limite écrite : la place libérée juste après l'essai d'une card qui attend peut aller à une mesure ; la card passe alors après elle.

## §PALIER — 2026-12-28 (soir), « BRIQUES UI : MES CLASSEURS, PUIS MES FICHIERS » — ✅ commité, non poussé — 🔴 relancer WAMA (web, workers, Discord, MCP) — 🔚 les deux décisions ci-dessous, puis le portage des pages (session neuve, `WAMA_VOLETS §3-ter`)

**Fait** (domicile : `WAMA_VOLETS §3-ter`, « MES CLASSEURS, PUIS MES FICHIERS ») :
- L'explorateur porte deux briques mères : « Mes classeurs », puis « Mes fichiers », une COMPOSITION de quatre briques, « Temporaires »,
  « Dossiers connectés », « Applications » et « Médiathèque » (neuve). Chacune se replie, se sort et se déplace comme toute brique.
- « + » : le dépôt en fenêtre (Temporaires), la card d'import de la médiathèque en fenêtre (Médiathèque, un fichier déposé dessus aussi), la demande
  d'accès (Applications, absent quand rien n'est à demander), une app neuve au bac à sable (développeurs ; le menu « Applications » a le même).
- La recherche lit aussi la médiathèque ; un fichier s'y glisse sur une app. L'icône des applications est celle de la brique, dans le menu aussi.
- Assistant : `list_user_files` lit la médiathèque ; la création au bac à sable passe par `dev_sandbox`.
- **Preuves** : dix contre-épreuves rouges ; scénarios `common.access_windows` (neuf) 10/10, `binders` 24/24, `page_controls` 43/43, `centre_layout` 64/64,
  `panel_layout` 33/33, `surface_layout` 26/26, `surface_palette` 25/25, `tree_send_to_menus` 12/12, `describer.layout` 86/86.
- **Défaut trouvé par le geste joué, corrigé** : le titre de « Mes fichiers », un bouton, ne se tirait pas.
- **Relu à neuf, corrigé avant la mise en service** : lecture hors de `media/` par un administrateur, noms de l'arbre insérés en HTML, et cinq défauts
  d'usage de la médiathèque dans l'arbre. ⚠ Cette seconde passe n'est pas relue à neuf : ses gardes et leurs contre-épreuves la tiennent.
- ⏳ Antérieur, vu en route : le Composer déborde de l'écran sur tablette et téléphone (`common.layout.screens`, 28 pages sur 29).
- ⚠ Une disposition gardée AVANT garde ses briques séparées (trois, deux comptes) : « Disposition par défaut » les réunit.
- ⏳ **À Fabien** : `decision:menu-faire-entrer` et `decision:place-des-projets` (avis du concile et cartographie au domicile). Rien n'est construit.
- **Rouges d'autres sessions, laissés** : `tests_check_templates` (`shares.html:103`), `tests_surfaces` (`…says_its_key…`, `…the_page_fills…`, `…read_from_the_code…`,
  `TrackLanesTest…`), `tests_volet.test_une_page_sans_section…`, budget des routes sans outil (95 contre 94).

## PALIER 2026-12-28 (soir) — le Recorder, et « Une seule card » dans toute app

- **Le Recorder** (`ROADMAP §32.8`, quatre questions fermées par Fabien) : une prise de plusieurs caméras, écrans et
  micros est UNE card de la file ; ▶ en fait UN fichier média sans réencodage (`services/assembly_process.py`). Rien
  n'attend la fin pour être à l'abri : un morceau par seconde, gardé sur le poste et envoyé dans l'ordre
  (`services/live_takes.py`, `wama-live-take.js`) ; page fermée, la prise se reprend. Toute app l'offre en déclarant
  `live_sources`. App née au bac à sable depuis `manifests/app_drafts/recorder.json`, sans glu écrite à la main.
- **« Une seule card / une card par fichier »** (`WAMA_QUALITE`, décidé le 2026-12-08) : l'interrupteur du Reader est devenu
  commun (`common/utils/gathered_files.py`), montré quand les fichiers déposés vont ensemble, lu du port déclaré.
- **Générateur** : une card qui garde tous ses fichiers (`keeps_files`) n'a plus de colonne `input_file`, ses fichiers
  vont à la table commune. Rendu des dix apps identique avant et après.
- **Menu, accueil, `/apps/`** : une section par monde hors Médias, ses apps puis ses pages (`get_app_groups`).
- **Défaut trouvé et corrigé** : le Composer perdait en silence tous les fichiers sauf le premier d'un dépôt réuni sur
  une card ; garde commune `test_no_app_reads_its_work_files_beside_the_common_gate`.
- **Rouges antérieurs, sans mes changements aussi** : route `visitor_chat` sans outil (95 ≠ 94, `tests_tool_api_coverage`
  ×2) ; `composer.tests_vocals` (401 ≠ 403 pour un visiteur) ; `tests_codegen_lot.…stale_instance` ; `tests_volet` ×3 ;
  `tests_account_tier.…django_flag` (`draw_snapshot.py:265`) ; `tests_surfaces.TrackLanesTest` (gestes `earlier`/`later`).
- ⏳ Registre des appareils avec sa page ; lecteur LSL `.xdf` et liaison RTMaps ; sortie `.wdat` quand une piste de données
  entre dans la prise ; dossier distant des enregistrements ; `decision:data-registres-page`.
- 🔴 Relancer WAMA (gunicorn, workers), puis juger `recorder_01` et le promouvoir.

## §PALIER — 2026-12-28 (soir), « MODE MODIFICATION, ÉTAPE 3 : CONSULTER, COMPARER, REPRENDRE » — ✅ commité, non poussé — 🔴 relancer WAMA (web + workers, aucune migration) — 🔚 jouer `common.own_version_cycle` en service

**Fait** : au volet d'une card partagée en « Modification », « Versions des autres » : on les regarde, on les compare à la sienne ;
le propriétaire en reprend une. Brique `common/services/fork_review.py` ; règles et limites : `WAMA_COLLABORATION §3bis.4`.
- **Les quatre limites de l'étape 2 sont levées** : page ouverte tenue à jour sans rechargement, prompt à deux états envoyé
  seulement s'il est touché, option d'une app générée défaite seule, une seule version suivie dans la requête (les autres par tâche).
- **PROTECTION d'un élément** : les trois questions sont décidées (`ROADMAP §16.4bis`) ; rien n'est construit.
- **Preuves** : `common.own_version_cycle` 26/26 sur serveur jetable (rouge sous ses quatre neutralisations), `common.collaboration_cycle` 17/17 ; contre-épreuves rouges, sauf trois où un second contrôle tient la même règle ; périmètre large en
  cinq parts, aucun rouge nouveau. **Trois relectures à neuf**, trois bloquants corrigés : après une reprise, le résultat suivant
  de l'originale aurait effacé le fichier de la personne ; un changement pas encore descendu passait pour reçu, et la reprise
  suivante aurait défait celui du propriétaire ; la limite de versions effaçait des fichiers avant que le geste soit enregistré.
  La troisième, sans bloquant : une coupe de l'originale se posait sur le fichier que la personne avait mis à la place (étape 2).
- ⚠ « Relancer » depuis WAMA ne joue PAS les migrations : une migration commitée se joue par `start_wama_prod.sh` ou à la main.
- **Rouges antérieurs** : ceux du palier « étape 2 », mêmes noms. Au navigateur, antérieurs aussi : `converter.settings` (qualité 50
  montrée 49), `composer.setting_history` (« plan » reste périmée), `common.card_menu_versions` et `imager.prompt_enrich_trigger` (404 en console).
