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
**102** décision(s) en attente.

- **[Route d'auto-génération des apps](../architecture/WAMA_APP_GENERATION_ROUTE.md)**
  - `decision:pipeline-ordre-des-six-travaux` — L'ordre de la suite, à Fabien (D5, consigné le 2026-11-10) : six travaux restent — l'épinglage de la version référencée (et le signal « le…
  - `decision:garder-sur-un-lot` — À trancher par Fabien — deux relecteurs neufs l'ont lu en sens inverse le 2026-12-24 : « la réponse du lot vaut pour toutes les filles »…
  - `decision:ocr-positionne` — Restent de B, chacun une question avant le code : l'OCR positionné (anonymizer, translator, page de partition —…
  - `decision:coupe-mode-conserver` — décision de Fabien sur le mode « Conserver » et la note. Revérification du 2026-12-02 (relecteur neuf, après la relance) — ramené : ① les…
  - `decision:piste-de-reglage-d-un-lot` — la piste de réglage d'un LOT, à trancher : aujourd'hui un réglage qui varie dans le temps se pose sur une card, pas sur un lot
- **[Formalisme de card](../ui/CARD_DESIGN.md)**
  - `decision:card-pied-de-lot` — à trancher par Fabien, sur maquettes : ce que le pied montre et où (ligne d'évaluation, meilleure version, actions du lot) ; la forme d'un…
  - `decision:card-entree-imbriquee` — proposition de Fabien du 2026-12-29 : ne plus déployer la section Entrée de l'en-tête ; IMBRIQUER la card d'entrée actuelle, telle quelle,…
  - `decision:contenu-de-la-page-direct` — CE QUE PORTE DIRECT, À REPENSER — question de Fabien du 2026-12-13 : « La page Direct sert à une card seule (unique). La preview n'y…
  - `decision:vitesse-et-hauteur-du-son` — Constat à trancher (Fabien) : la « vitesse » change aussi la HAUTEUR, contrairement à sa docstring (« sans changer le pitch ») — c'est vrai…
- **[Volets gauche et droit](../ui/WAMA_VOLETS.md)**
  - `decision:volet-panneaux-de-reglages` — Décision ouverte, pour Fabien : « Paramètres du volet » et « Réglages de l'élément » (brique de SURFACE) sont de même nature — une seule…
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
  - `decision:cam-plan-de-sol-et-passe-profondeur` — Fabien : que cette passe garde le plan en service quand la bascule est cochée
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
  - `decision:recorder-derive-d-horloge` — une horloge de poste qui dérive est aujourd'hui MESURÉE, dite au ▶, et corrigée à la demande (Studio, « Recaler un flux par ses impulsions…
  - `decision:monteur-mode-direct` — le direct est-il un MODE du Monteur (« un seul Monteur, avec des modes », STUDIO_VISION), qui déclare live_sources comme le Recorder et…
  - `decision:regie-boitier` — quel boîtier exactement ? Il choisit entre (a) et (b)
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
- [décembre 2026](journal/2026-12.md) — 62 blocs
- [novembre 2026](journal/2026-11.md) — 161 blocs
- [octobre 2026](journal/2026-10.md) — 229 blocs
- [septembre 2026](journal/2026-09.md) — 131 blocs
- [août 2026](journal/2026-08.md) — 70 blocs
- [juillet 2026](journal/2026-07.md) — 49 blocs, dont les sections numérotées §0 à §42
- [juin 2026](journal/2026-06.md) — 6 blocs, dont les sections numérotées §14 à §19
<!-- /WAMA:FAITS(journal) -->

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
- ✅ `decision:menu-faire-entrer` et `decision:place-des-projets` : acceptées et construites le 2026-12-29 (palier de ce jour).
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
  entre dans la prise ; dossier distant des enregistrements. (`.wdat` et page des formats : faits le 29/12, `75e337fe5`.)
- 🔴 Relancer WAMA (gunicorn, workers), puis juger `recorder_01` et le promouvoir.

## §PALIER — 2026-12-28 (soir), « MODE MODIFICATION, ÉTAPE 3 : CONSULTER, COMPARER, REPRENDRE » — ✅ commité (`9d88aa4e6`), relancé, joué en service le 2026-12-29 (26/26 et 23/23)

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

## §CLÔTURE — 2026-12-28 (nuit), « LES MESURES REPARTENT, LA ROUTE DE COHERE JUSQU'À VALIDER » — ✅ commité (`fdd397d18`, `c5423925a`, `3ea7d2883`, `f9f86eb0d`, `0df6ba68b`, `5d1287201`), non poussé à 23:35 — 🔴 relancer WAMA (web, workers, beat, services d'environnement) — 🔚 Valider les onze librairies de Cohere, puis laisser la route continuer

- ✅ **Mesures** (`WAMA_QUALITE §10.14`, points 6 à 10) : ce que la machine a empêché se reprend aussi le jour ; 15 VibeVoice sur 16 réussies ;
  à 23:27, 529 réussies, 25 en échec, rien en file. « Mesurer » rejoue désormais une mesure en échec. Une durée à 0 n'est plus « court ».
- ✅ **Carte graphique** : un modèle chargé à moitié se rend vraiment et la tâche attend sa place, une fois ; la card dit l'attente, pas une erreur.
- 🔄 **Cohere Transcribe 2.0** (`INFRA_WSL_VS_WINDOWS`) : son moteur demande transformers 5.27.1, que le principal ne peut pas porter. L'assistant a mené la
  route et déposé ONZE librairies pour l'environnement neuf « transformers_2 », chacune avec son rôle, sans erreur. Valider est humain ; ensuite :
  installation, manifeste, backend, essai, Transcriber.
- ✅ `decision:notes-sans-decoupage` (refaites le 29/12) · ⏳ `decision:mesures-taches-sans-ensemble` (Fabien : « je verrai plus tard »).
- ⏳ Après la relance : « Mesurer » sur Fluid Speech pro (4), LinTO (1) et VibeVoice-ASR-HF (1), les six en échec dont la cause est corrigée.
- ⏳ Écarts relevés, non corrigés, à leur domicile : `WAMA_QUALITE §10.14` points 5, 8, 9, 10 ; `INFRA_WSL_VS_WINDOWS` (une librairie déclarée à part n'est
  plus suivie dans le principal, `Library.targets`).
- ⏳ `manifests/apps/transcriber.json` ne porte pas `duration_field` : son export est refusé pour dix pertes d'un autre chantier. Jumelles `transcriber_01`
  et `imager_01` à régénérer. Migration `model_manager/0039` non commitée (décision de Fabien).
- **Assistant** (qwen-3.8-27b), vu à l'épreuve : il annonce avant l'accord, et promet de revenir quand une tâche finit alors que rien ne le rappelle
  (`decision:assistant-suite-d-une-tache`). Mes deux fils d'épreuve sont effacés. Un échec du rôle « librarian » de 21:30 en supervision est de mon fait.
- **Preuves** : tests du périmètre 433 joués, 1 rouge ; gardes transverses 301, 2 rouges ; Transcriber 228, 3 rouges ; seize contre-épreuves rouges ;
  `check_docs` 0 cassée sur 5632. Deux relectures à neuf. ⚠ `5d1287201`, qui corrige la seconde, n'est pas relu à neuf.
- **Rouges laissés, à d'autres** : `test_the_imports_without_a_distribution_are_the_declared_ones` et `test_every_role_calling_a_model_applies_the_gpu_guard`
  (`4aa907361`, 26/12) ; `test_the_page_measure_is_the_budget_s_measure` et `test_the_budget_of_routes_without_tool_is_exact` (94 routes mesurées, budget 95 à
  baisser) ; `test_a_timed_import_schedules_nothing` et `test_an_anchored_import_queues_nothing_the_alignment_waits_for_the_launch` (suivi des
  versions, `9d88aa4e6`) ; `test_real_runs_are_replayed_once_and_test_accounts_never` (compte resté dans la base de test, au compte qui l'a créé).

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
- ⏳ Jamais essayé avec un vrai poste ; ✅ LSL et RTMaps, les deux (`1caf7b03f`) ; `decision:recorder-derive-d-horloge` ; le Data Analyzer reste à construire ;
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
- ⏳ `decision:cam-plan-de-sol-et-passe-profondeur` ; une seule session mesurée, aucune position vraie de véhicule.

## §PALIER — 2026-12-29 (écrit le 28, posé WAMA arrêté), « LA COMPARAISON DES VERSIONS GUIDE LA CORRECTION » (Transcriber) — ✅ commité (`dc3903f6d`), non poussé — 🔚 après la relance : Fabien juge la page de correction sur une vraie meilleure version

- ✅ **Cinq points validés par Fabien** (`TRANSCRIBER_CORRECTION §8.4`, `§8.5`, guide `§9.2`) : réglage « Fidélité » (selon l'usage, verbatim, cohérence), deux
  verts, liseré et mots soulignés dans le texte, accord relu sur le découpage de la personne, filtre à trois crans et touche `N`.
- ✅ **Au commun, sans rien savoir d'un texte** : `wama-agreement.js`, `Track.shade_by`, `catalog/outcomes.py` (vrais et faux, positifs et négatifs, contre une
  référence ; « accord » entre versions). L'Anonymizer pourra s'en servir ; son `EvaluationSpec` de détection reste ⏳ (`WAMA_QUALITE`).
- ⚠ **Ce qui change à l'écran** : la ligne « Évaluation » d'un lot met en avant la cohérence sauf pour un entretien (58 lots réels sur 80 ; les 22 autres n'ont pas
  ce taux pour toutes leurs cards). Sur ces 80 lots, aucune valeur ni aucun ordre n'a bougé. « Usage » se montre toujours.
- **Preuves** : 1 803 tests joués sur la branche rebasée (`b2d350d7f`), 14 rouges, les mêmes, un par un, sur dev seul ; `wama.transcriber.tests` entier vert (229) ;
  neuf contre-épreuves rouges ; `transcriber.editor_parity` rejoué le 28, seul rouge « Modes d'écriture », antérieur.
- 🔄 **Écrit, pas joué dans un navigateur** : la ligne « Évaluation » d'un lot qui suit la fidélité (`transcriber.batch_actions`), à jouer après la relance.
- La migration `transcriber/0044` (additive) était jouée avant le commit.
- ⏳ Le manifeste `apps/transcriber.json` reste périmé : `decision:transcriber-manifeste-translategemma`, déclarée dans `WAMA_QUALITE`.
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

## §PALIER — 2026-12-29 (après-midi), « UN PROJET SE RENOMME ET GARDE SON HISTOIRE » — ✅ commité, non poussé — 🔴 relancer WAMA (web, workers, Discord, MCP) — 🔚 session neuve : le portage des pages en briques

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
- ⏳ `decision:projet-proprietaire-et-administrateur` (`WAMA_COLLABORATION §4.9`), `decision:explorateur-lien-vers-l-app` (`WAMA_VOLETS §3-ter`).
- 🔚 **Session de portage** : lire `journal/2026-12.md`, « REVÉRIFICATION À NEUF, CARTOGRAPHIE DU PORTAGE », puis `WAMA_VOLETS §3-ter`, « CARTOGRAPHIE ». La
  clé de disposition par page y est la première marche. ⚠ La page de correction du Transcriber en largeur étroite n'a pas été regardée (aucune
  transcription au compte de test).

## §PALIER — 2026-12-29 (après-midi), « LSL ET RTMAPS BRANCHÉS SUR LE RELAIS ; SYNCHRONISER DANS LA DURÉE, FILMER À PLUSIEURS CAMÉRAS » — ✅ commité (`1caf7b03f`), non poussé — rien à relancer — 🔚 un essai avec un vrai poste

**Demande de Fabien** : *« les 2, LSL et RTMaps »* ; s'assurer que la synchronisation tient sans surcharger ; plusieurs caméras sur un boîtier Blackmagic avec un
montage projeté en direct. Détail, mesures et recommandations : `ROADMAP §32.8`.
- ✅ **Deux branchements** à copier sur le poste à côté de `relay.py` : `wama_data/relay_rtmaps.py` et `wama_data/relay_lsl.py`. Les instants de la source ne sont
  jamais touchés. 12 tests (57 dans `wama_data.tests_live`), 19 contre-épreuves, toutes rouges.
- ⚠ **Aucun essai réel** : la licence RTMaps de cette machine est échue (Fabien regarde pour un runtime), `pylsl` n'est installé nulle part. RTMaps : joué dans
  son vrai paquet Python, moteur simulé ; LSL : contre une doublure écrite d'après sa source. Pas de relecture à neuf de ces deux fichiers.
- **Études, rien de construit** : tenir la synchronisation dans la durée (corriger le placement, jamais les instants) ; plusieurs caméras et régie en direct
  (le direct écrit une liste de coupes, chaque caméra reste entière).
- ⏳ `decision:recorder-derive-d-horloge`, `decision:monteur-mode-direct`, `decision:regie-boitier` ; donner le relais depuis « Formats de données » ; et ce que
  laissait le palier du matin (vrai poste, registre des appareils, dossier distant, `.xdf`, Data Analyzer, juger `recorder_01`).

## §PALIER — 2026-12-29 (après-midi), « LEVER LA PROTECTION D'UN AUTRE ; AUCUN SON À UN MOTEUR DISTANT QUAND LE COMPTE MASQUE SES DONNÉES » — ✅ commité, non poussé, migration `common/0090` appliquée — 🔴 relancer WAMA (web, workers, beat, Discord, MCP) — 🔚 session neuve : le domaine AUDIO de l'Anonymizer (`ROADMAP §16.4bis`, « Domaine AUDIO »)

- ✅ **La Protection jouée en service** : `common.card_protection` vert le 29/12 à 14:39.
- ✅ **Lever la protection posée par un autre** (décision de Fabien ; règles et limites : `ROADMAP §16.4bis`) : on la demande à qui la
  tient ; si son compte n'existe plus, un administrateur décide. `services/protection_requests.py`, outil `request_protection_lift`.
- ✅ **Un fichier entier (image, son) ne part que vers un hébergement réglé sur « envoyer tel quel »** : règle de l'OCR étendue à tout
  moteur distant, tirage automatique écarté en un seul lieu. Rien ne change pour un compte aux réglages par défaut.
- **Réponse à la question de Fabien** : la propriété se transfère quand on supprime un ÉLÉMENT partagé, pas quand on supprime un COMPTE,
  où tout part encore d'un coup (`WAMA_COLLABORATION`, « Le compte SUPPRIMÉ »). Chantier à part, déjà prévu.
- **Preuves** : 116 modules de tests joués avant la fusion ; 17 rouges, tous rejoués et rouges sans ce travail ; 19 contre-épreuves rouges.
- ✅ **Joués sur serveur d'essai** : `common.protection_request` 11/11 (deux comptes ; contre-épreuve rouge) et `common.card_protection`
  13/13. 🔚 après relance : `common.protection_request` en service.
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

## §PALIER — 2026-12-29 (fin d'après-midi), « LA PROPRIÉTÉ D'UN PROJET SE TRANSFÈRE, UN ADMINISTRATEUR LE DÉBLOQUE, L'EXPLORATEUR OUVRE LES APPS » — ✅ commité, non poussé, sans migration — 🔴 relancer WAMA (web, workers, beat, Discord, MCP) — 🔚 session neuve = portage des pages (`journal/2026-12.md §REPRISE 2026-12-26 « BRIQUES UI »`)

**Accord de Fabien** : *« ok pour les trois, déroule et vérifies ce qu'il y a à vérifier »*. Domiciles : `WAMA_COLLABORATION §4.9`, `WAMA_VOLETS §3-ter` ;
les deux décisions du matin y sont refermées.
- ✅ **« Transférer la propriété… »** vers un membre, avec son accord ; l'ancien propriétaire reste « Responsable ». Outil `transfer_project`.
- ✅ **Page « Projets »** du menu Admin : un administrateur ouvre la fiche d'un projet et débloque membres, rôles et propriété, sans le contenu ;
  chaque geste écrit et dit au propriétaire. Il ne s'ajoute pas lui-même. Outil `read_project`.
- ✅ **Explorateur** : chaque ligne d'« Applications » a son bouton « ouvrir », et la liste des domaines quand il y en a plusieurs.
- ✅ **Trouvé en route, corrigé** : la fenêtre de confirmation commune (`WamaApp.ask`) ignorait une réponse donnée pendant son apparition (~0,3 s) ; un
  « Confirmer » ainsi retenu survivait à l'« Annuler » d'après.
- **Vérifié en service** : `common.additions`, `common.binders`, `media_library.explorer` (code du matin) ; page de correction du Transcriber à 1500, 1000, 760
  et 420 px : rien ne sort de l'écran, « À revoir » mène au segment suivant.
- **Relu à neuf** : douze écarts, tous confrontés au code ; neuf corrigés. Gardés : les échéances de nuit d'un projet passent avant celles des cards sans
  être isolées (aucun déclencheur connu) ; un administrateur déjà responsable d'un projet n'y lit pas le bandeau « comme administrateur », bien que sa
  proposition de propriété s'écrive « Administration » ; un propriétaire au compte fermé reste « Responsable » après le transfert. ⚠ Ces corrections ne sont pas relues à neuf.

## §PALIER — 2026-12-29 (17:41), « VALIDER CHANGE LA VERSION D’UNE LIBRAIRIE À PART — suite de la route de Cohere » — ✅ commité — 🔚 relancer WAMA, valider `transformers` et `huggingface_hub`, puis suivre la route de Cohere

- Vu par Fabien : deux des sept propositions « transformers » n'étaient pas validables (la file ne comblait que des vides, ces deux-là changent une
  version). ✅ `f91e6b2ec` : le kind `library` déclare ce qu'une proposition remplace (`ManifestKind.revise`, `INFRA_WSL_VS_WINDOWS`). Mesuré sur les
  deux vraies propositions, en lecture seule : plus aucune divergence, une valeur remplacée chacune ; geste joué au navigateur.
- ✅ La coupe `USE_HUB_KERNELS` suit le mécanisme existant (levier C de `hf_weights`) ; il manquait le service de voix, qui ne charge pas les réglages.
- Rouges vus, sans lien avec ces fichiers : `tests_tool_api_coverage` ×3 (budget des routes 94 contre 95 ; `add_to_avatarizer`),
  `tests_mecanismes_scan.OneFileOneOwnerTest` (`tests_result_evaluation.py`, `tests_text_proposals.py`, deux propriétaires chacun),
  `tests_manifest_library.EveryImportedLibraryIsSeededTest` (`pylsl`, `relay`, `rtmaps`).
