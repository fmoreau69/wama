# CARD_DESIGN.md — Formalisme harmonisé des cards WAMA

> **Décision (Fabien, 2026-06).** Figer le formalisme de card **maintenant** (avant la généralisation
> des files), pour éviter des refontes. Priorité : **fonctionnel d'abord, esthétique ensuite** — mais le
> squelette + le code couleur sont arrêtés ici.
>
> **Carte de référence : `wama/converter/templates/converter/_job_card.html`** — la plus aboutie
> (partial Django server-rendered, compacte, sections claires, couleurs distinctes). Toutes les apps
> convergent vers ce formalisme.

## 1. Anatomie d'une card (de haut en bas = ordre chronologique du flux)

```
┌─────────────────────────────────────────────────────────────────────────┐
│ [icône type] Nom du média (clic → aperçu entrée)  [badge cible]           │  ← en-tête (1 ligne)
│                              [ETA] [badge statut]   ⚙ ▶ ⬇ ⧉ 🗑           │  ← + actions (ms-auto)
│ ▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░░░  67 %  · 0:42 / ~1:10                                 │  ← barre PLEINE LARGEUR
│ [aperçu du résultat : miniature / onde / texte tronqué — clic = développer]│  ← aperçu (si terminé)
└─────────────────────────────────────────────────────────────────────────┘
```

1. **En-tête** (compacte, une ligne `d-flex flex-wrap`) :
   - icône type média + **nom** (cliquable → aperçu de l'entrée, via `preview-media-link` commun) + badge cible/format.
     Le nom est rendu ENTIER et coupé par le CSS (ellipse) ; au survol il s'affiche en entier —
     brique commune `WamaFullText` (mécanisme `full_text_on_hover`, 2026-11-13), qui garde dessous
     l'indication que la card avait écrite (« Aperçu »). Jamais de `truncatechars` côté serveur
     sur le nom ni sur l'erreur (`.wcv3-out-error`), jamais de `title` qui recopie un texte coupé
     (gardes : `tests_preview_entry`)
   - **ETA** (`wama-eta`, `data-eta-card`) + **badge statut** (En attente / En cours / Terminé / Échec)
   - **boutons d'action** (`ms-auto`) — ordre + couleurs canoniques (§2)
2. **Barre de progression PLEINE LARGEUR** (`wama-progress-track` + `wama-progress-fill`) quand
   `RUNNING`/`PENDING` : **% + ETA + durée écoulée**. État `ERROR` → message rouge ; `DONE` → nom de
   sortie (vert) ou aperçu.
3. **Aperçu du résultat** (sous la barre, si terminé) : miniature/onde/texte tronqué, clic → développer.
4. **Réglages : PAS dans la card** (la garder compacte). Le bouton ⚙ **ouvre l'inspecteur volet droit**
   (réglages item / batch / général — cf. `WAMA_APP_CONVENTIONS §22`). Un résumé lecture-seule des
   réglages-clés peut éventuellement s'afficher, mais le détail vit dans l'inspecteur.

> ✅ **Livré le 2026-12-24** (`common/utils/card_layout.py`, `WAMA_VOLETS §3-ter` marche 6) — **décidé par
> Fabien le 2026-12-10 : la BANDE DES ÉTAPES devient une brique, et la card une composition de briques.** Constat : la bande (`common/_card_processes.html`, et « Étapes du lot »,
> `_batch_processes.html`) grandit avec chaque étape et chaque information posée à côté ; quand elle
> passe à la ligne, la card devient énorme. Les infobulles aident, mais demandent le survol.
> - **Une seule ligne, toujours** : quand la place manque, une étape se réduit à sa pastille et à une
>   abréviation, la ligne défile horizontalement (fondu sur le bord) ; une étape en cours, en échec ou
>   périmée reste entière ; un clic (ou un chevron) déplie le détail complet ; les infobulles restent.
> - **Une brique d'interface à part entière** (registre `common/surfaces.py`), comme la zone
>   temporelle de l'aperçu, qu'on peut poser par glisser-déposer comme les autres. Aujourd'hui la
>   file (`queue`), la card d'entrée, l'inspecteur et l'aperçu sont des briques ; la bande et le
>   haut de la card (informations par sections, actions) ne le sont pas.
> - **La card, une brique COMPOSÉE** (`UIBrick.contains`, 2026-12-08) de ses parties — haut, aperçu,
>   bande, actions : des noms d'explication, les clés seront en anglais.
>
> **Ce qui est livré** (2026-12-24) :
> - la brique `card`, dans la file, contient sept parts : Entrée, Réglages, Sortie, État, Actions, Étapes,
>   Aperçu (`card_layout.CARD_PARTS` : chacune est la classe que tous les gabarits de card portent déjà) ;
> - **une densité est un préréglage de cet agencement** (décision du 2026-12-14) : le menu des densités gagne
>   « Mon agencement » et « Organiser les cards ». Choisir une densité ne perd pas l'agencement gardé ;
> - **on organise UNE card, toutes suivent**, dans toutes les files du compte : le serveur écrit une feuille
>   de style, rien ne se place card par card en JS ;
> - la bande tient sur une ligne à toute largeur, lot compris. Le nom d'une étape passe avant ses boutons ;
>   sur une card étroite, « + n sans objet » se retrouve en dépliant (`wama-card-v3.js`, `measureBand`).
>
> **Contrat d'un gabarit de card** : `.wcv3` et l'aperçu vivent dans un élément à eux (`.card-body` ou
> `.wcv3-body`), jamais directement dans `.wama-card`, qui est le conteneur mesuré. Gardes :
> `accounts/tests/tests_card_designs.CardArrangementTest`, et `<page>.card_layout` au navigateur.

### 1bis. Cycle de vie état/progression — NON AMBIGU (la barre se transforme, ne disparaît pas)

Problème observé (converter) : la barre n'apparaît qu'en `RUNNING`/`PENDING` → à « Terminé » elle
**disparaît**, et « barre vide (en attente) » vs « barre absente (terminé) » se confond au coup d'œil.

**Règle** : l'état est lisible **à la fois par le badge ET par la barre** (redondance volontaire) :
| État | Badge | Barre / ligne |
|------|-------|---------------|
| En attente (`PENDING`) | gris « En attente » | barre 0 % atténuée (ou absente + badge) |
| En cours (`RUNNING`) | orange/`warning` « En cours » | barre qui se remplit + **% + ETA** |
| **Terminé** (`DONE`) | vert « Terminé » | **barre PLEINE verte persistante** ou ligne « ✓ Terminé · durée · taille » — **jamais absente** |
| Échec (`ERROR`) | rouge « Échec » | barre/ligne rouge + message |

> ⚠ **Le tricolore a UNE source : §8.5** (gris=brouillon · orange=en cours · vert=fini ·
> rouge=échec, pas d'état « config » distinct). Trois copies de ce code couleur avaient divergé
> (jaune/orange/gris selon la section lue — unifiées le 2026-08-27) ; ici ne vit que la règle
> badge+barre, pas la palette.

### 1ter. Card à DEUX ÉTATS (concis ↔ étendu) — universel, mêmes règles partout

**État CONCIS (défaut)** — card légère, scannable :
- en-tête 1 ligne (identité + mini-aperçu entrée + badge statut + ETA + actions) ;
- barre de progression pleine largeur (§1bis) ;
- **aperçu de sortie SYSTÉMATIQUE** : 1 ligne (miniature/onde/extrait) + **infos sortie en-dessous**
  (durée/taille/dimensions… selon l'app) — compact, n'épaissit pas trop (style Transcriber).

**État ÉTENDU (au clic / Entrée)** — la card grandit et révèle les **sections chronologiques communes** :
`Entrée (props complètes)` → `Réglages/options (résumé)` → `Sortie (props + aperçu agrandi)` →
`État/process (avancement, durée, logs courts)` → Actions. **Mêmes sections pour toutes les apps** ;
chaque app remplit ce que son média contient → **cartographier par app pour ne rien perdre**.

### 1quater. Interaction — marche AVEC ou SANS le volet droit

Un **clic** sur une card = 3 effets cohérents : (a) **étend** la card (concis→étendu), (b) la
**sélectionne** (highlight), (c) si le **volet droit** est présent → met à jour l'**inspecteur**
(réglages éditables, §22).
- **Mode avancé** (volet ouvert) : card étendue (lire les infos) + inspecteur (éditer les réglages).
- **Mode simplifié** (volet masqué) : la card étendue porte tout.

**Navigation clavier** : `↑↓` déplacent la sélection (pile ET mosaïque), `Entrée/Espace` étend/replie
la card choisie (`wama:card-activate`), `Échap` la désélectionne. → exploration rapide du contenu sans
souris (réutilise la garde clavier input/textarea/select déjà posée pour l'éditeur transcriber).
⚠ Corrigé le 2026-10-29 sur mesure (inventaire des raccourcis, `WAMA_VOLETS §3-ter`) : cette ligne
annonçait aussi `←→` et « Échap replie » — le clavier de l'inspecteur (`wama-inspector.js`, écouteur
`keyboardNav`) ne gère que ↑/↓, et Échap y désélectionne.
Les ↑/↓ du volet traversent **toute la file**, dans l'ordre de la page : card seule, LOT (sa card
mère, sélection de lot), ses filles, lot suivant… ; une fille d'un lot replié **ouvre son lot**
pour être vue (`WamaInspector.queueStops` / `nextStop`, 2026-10-14 — relevé par Fabien : « ça
bloque ». La card mère porte la classe de card de l'app sans `data-id` : ↓ d'une card seule vers
un lot ne faisait rien, et un lot sélectionné ignorait les flèches).

### 1quinquies. Preview du résultat — modèle à 3 niveaux (divulgation progressive)

> Migré de `CARD_CENTRIC_UI.md §5bis` (2026-07-25, plan doc B1 — décision validée 2026-06, seule
> partie de ce doc non reprise ailleurs). Référencé par `ROADMAP §1.2`.

| Niveau | Geste | Contenu | Rôle |
|--------|-------|---------|------|
| **Card** | toujours visible (sous la barre de progression) | preview **compacte typée par média** : image→miniature · vidéo→miniature+durée · audio→forme d'onde+durée · texte/OCR/transcript→extrait + **ligne de métriques** (« Transcription 77 mots · Diarisation · Résumé 48 mots · Cohérence 88 mots ») | **scanner** la file |
| **Volet droit (inspecteur)** | **clic** sur la card | preview **complète** + paramètres éditables | **détailler** la sélection |
| **Overlay plein écran** | **double-clic** (ou clic sur la miniature) | vue maximisée (transcript intégral, grande image, audio scrubbable) = la modale de preview repositionnée | **inspection approfondie** |

- Card (compact) et volet (complet) se **complètent**, ne se dupliquent pas.
- Le **bouton œil disparaît** : clic = sélection/inspecteur, double-clic = overlay.
- **Coût** : artefacts légers déjà générés (miniature, extrait, forme d'onde) + **lazy-load** des
  vignettes pour ne pas alourdir le rendu de la file.
- Le type de preview compacte est déclaré par app via la brique commune (`preview_registry` /
  `unified_preview` — l'`APP_SPEC.output_preview` du doc d'origine n'a jamais existé).
- **Composant commun (implémenté)** : classe `.wama-card-preview` → `media-preview.js` binde le
  **double-clic** et émet `wama:card-expand` (`detail: {id, url, el}`, *cancelable*). Style dans
  `media-preview.css`. Deux façons d'ouvrir le détail : l'app gère le sien (transcriber : sa
  modale de résultat à onglets — l'événement est alors annulé), sinon comportement par défaut =
  la visionneuse commune, avec ses faces Entrée | Sortie. Le reader interceptait aussi, pour un
  texte seul sans faces : retiré le 2026-10-12 (`REMOVAL_LEDGER R118`). Une app qui intercepte
  est DÉCLARÉE avec sa raison (`tests_preview_entry.CardPreviewsOpenTheCommonViewerTest`).
  Une card FILLE de lot a son aperçu comme une card seule (enhancer aligné le même jour).
  Ouverte depuis une card, la visionneuse NAVIGUE entre les cards de la file (←/→ fichier par
  fichier puis card voisine, ↑/↓ de card en card, face gardée) et, refermée sur une autre card,
  le volet la sélectionne (2026-10-13, `ROUTE §F3b`).
- S'articule avec le **cycle avant/pendant/après** de la preview (`preview_utils`, faces
  Entrée/Comparer/Sortie) — c'est CE mécanisme qui remplace la drop zone du volet droit
  (décision 2026-07-25).
- **La ZONE TEMPORELLE, sous l'aperçu (2026-11-28, décisions de Fabien)** : quand la face montrée
  porte des pistes de marques (les plans d'une vidéo, les parties d'un morceau, les phrases d'une
  transcription), une brique autonome se pose SOUS le média — repliée par défaut (une ligne de
  titre : « Ligne de temps — Parties · 12 · + 3 pistes »), le transport restant celui de l'aperçu ;
  dépliée, la ligne complète, la piste principale, et les autres pistes à la demande. Elle n'a
  PAS de mode de densité à elle : elle est dans l'hôte de l'aperçu, donc là où il est montré
  (card détaillée, volet, échange de l'assistant) et absente là où il est masqué. Chaque segment
  assez large porte une petite CASE (l'ajouter à la sélection, l'en retirer — comme la case d'une
  card dans la file) ; et, sur la piste d'un fichier d'ENTRÉE, qui peut modifier la card y pose
  ses gestes depuis les outils de la zone (2026-11-29) : masquer, scinder à la tête de lecture,
  fusionner, nommer, défaire, tout retirer — le fichier et sa piste ne changent jamais. Ce qui est
  masqué fait la COUPE du fichier dans la card (2026-11-29) : la lecture de l'aperçu la saute (on
  l'écoute encore en s'y plaçant), et une ligne sous les pistes dit le temps masqué et si le
  traitement de l'app le reçoit ou lit encore le fichier entier. Domicile :
  `WAMA_APP_GENERATION_ROUTE.md §10.7.14 ㉑` ; brique `wama-time-zone.js` (mécanisme `time_zone`).

## 2. Boutons d'action — ordre + code couleur (schéma CONVERTER, adopté)

Ordre canonique (conventions UI) · style **sobre** : `btn btn-outline-X btn-sm py-0 px-2`, **icône seule + `title`**.

| Action | Couleur | Icône | Notes |
|--------|---------|-------|-------|
| **Paramètres** | `secondary` (gris) | `fa-cog` | ouvre l'inspecteur volet droit |
| **Lancer / Relancer** | `success` (vert) | `fa-play` ▶ / **`fa-redo` ↻** | état : ▶ Démarrer · ⏳`fa-spinner` En cours (disabled) · ↻ Relancer (si terminé) |
| **Télécharger** | `info` (bleu) | `fa-download` | `<a>` si sortie dispo, sinon `<button disabled>` ; split ▾ formats si pertinent. Card mère de lot : UN seul ⬇, icône et menu (archive ZIP, fichier unique ; `WAMA_APP_CONVENTIONS §9.10`) |
| **Dupliquer** | `warning` (jaune) | `fa-copy` | **jaune** → distinct du Télécharger (bleu) et du Paramètres (gris), zéro collision |
| **Supprimer** | `danger` (rouge) | `fa-trash` | |

> **Pourquoi le converter gagne le débat « couleur dupliquer »** : chaque action a **sa** couleur → reconnaissable
> d'un coup d'œil, sans deux boutons de même teinte côte à côte (≠ reader gris+gris, ≠ enhancer bleu+bleu).

### 2bis. Les « SORTIES COMPLÉMENTAIRES » vont dans le « … », jamais dans la rangée

> **Règle (arbitrage Fabien, 2026-09-08 puis 2026-09-11)** : la rangée ci-dessus est **close à
> cinq**. Tout geste qui *garde* ou *ré-emploie* une sortie — partager, envoyer vers une autre
> app, ranger en médiathèque, indexer au RAG — vit dans le menu « … » (`wama-card-menu.js`,
> section « actions TRANSVERSES déclarées »).
>
> **Pourquoi la rangée ne s'allonge pas** : son ordre est une convention que l'utilisateur
> apprend UNE fois et retrouve dans les 10 apps (philosophie §2). Chaque bouton ajouté la
> rend moins mémorisable pour tout le monde, au bénéfice d'un geste que peu utilisent.

| geste | depuis | forme |
|---|---|---|
| Partager… | 2026-09-08 | modale ; une card à la fois |
| Envoyer vers… | 2026-09-08 | sous-menu **chargé à l'ouverture** |
| **Envoyer le lot vers…** | **2026-10-14** | le même, sur la card **MÈRE** : les sorties de toutes ses cards |
| **Ajouter à la médiathèque…** | **2026-09-11** | sous-menu des **RÔLES** admissibles — ✓ = déjà rangé, clic = retrait (2026-09-14) |
| **Ajouter au RAG** | **2026-09-11** | action directe |

- ⚠ **Un sous-menu ne DEVINE pas.** Le rôle d'un asset n'est pas dérivable du fichier (un `.mp3`
  peut être une voix, une musique ou un bruitage) : le serveur rend les rôles admissibles, et le
  menu ne propose jamais ce que le POST refuserait. Même règle que le pivot assistant — *le rôle
  est FOURNI, jamais deviné*.
- ⚠ **« Ajouter au RAG » existait déjà**, mais **uniquement dans l'inspecteur**, dans sa section
  RAG : il fallait ouvrir le volet pour le trouver. Les deux surfaces ont coexisté sur le même
  endpoint jusqu'au **2026-11-01**, où le bouton du volet est retiré (décision de Fabien : un
  doublon, « l'ajout au RAG se fait par les boutons d'actions ») — le toast du menu dit le même
  état (« 3 fragments · en attente de vectorisation »).
- ⭐ **UN menu contextuel dans WAMA, en CASCADE** (2026-09-14, retour de Fabien). Un sous-menu
  s'ouvre **à côté** de son parent, au survol (délai d'intention de 140 ms) et au clic ; le parent
  reste ouvert et allumé. Il s'ouvrait au clic et **remplaçait** son parent. L'arbre de fichiers a
  quitté le `vakata-context` de jsTree pour la même brique, et le groupe « Bac à sable » du menu
  « Applications » est devenu un sous-menu déroulant du même comportement (plus d'accordéon qui
  refermait le menu au clic).
- ⭐ **Jamais deux entrées pour la même chose l'une sous l'autre** (Fabien, 2026-12-08, règle valable dans
  TOUS les menus contextuels) : deux gestes sur le même objet se rangent sous UNE entrée, avec un sous-menu
  (exemple : « Garder cette version » et « Garder cette version et relancer » → « Versions ▸ … »). Le menu ne
  s'allonge pas. Application aux versions : `WAMA_COLLABORATION §7.0bis`.
- ⚠ **Un menu se ferme sur un geste de l'UTILISATEUR, jamais sur un `scroll`.** Mesuré par la pile
  d'appels du retrait : le clic droit dans l'arbre donne le focus à l'ancre, son conteneur défile de
  lui-même, et l'écouteur `scroll` refermait le menu **7 ms** après son ouverture. Un `scroll` ne dit
  pas QUI a défilé : la brique écoute `mousedown` hors menu, `wheel`, `touchmove`, Échap, `resize`.
- ⭐ **Au CLAVIER** (2026-09-14, demande de Fabien) : le menu prend le focus à l'ouverture ; ↑ ↓
  Début Fin parcourent, → (ou Entrée) ouvre un sous-menu ET y entre, ← remonte, Échap remonte d'un
  niveau puis ferme en rendant le focus à qui l'avait. Même jeu de touches dans le sous-menu
  « Bac à sable » du menu « Applications ».
- ⭐ **État PERSISTÉ de la médiathèque** (2026-09-14) : le sous-menu « Ajouter à la médiathèque… »
  porte une **coche** sur un rôle sous lequel la sortie est déjà rangée, et son clic la **retire**
  (confirmation ; seule la copie rangée part, jamais le résultat de l'app). L'état vient de la
  PROVENANCE de l'asset (`UserAsset.source_app` / `source_pk`), jamais de son nom.
- ⭐ **« Envoyer vers… » : UNE source, au serveur** (2026-09-14) : l'arbre de fichiers et la card
  interrogent le même résolveur (`common/services/send_to.py`). Une sortie de card reste en
  tout-ou-rien ; une sélection mêlée de l'arbre est en **partiel annoncé** (« Imager (1/2 fichiers) »).
- ⭐ **« Envoyer le lot vers… »** (2026-10-14, demande de Fabien : « envoyer un batch d'une app à une
  autre comme on le fait déjà pour une card fille ou unitaire »). La card mère n'avait que le partage,
  le transfert, la programmation et la référence. Rien de neuf côté serveur : le résolveur du lot
  (`common:api_send_batch_to`, `send_to.batch_outputs`) prend les éléments par `batch_elements`
  (ordre des lignes) et la sortie de chacun par `sorties_de`, l'accesseur de la card. L'envoi passe
  ensuite par `filemanager:api_import`, en UNE requête, et l'import range les fichiers **en lot chez
  la destination** (regroupement « par arrivée »). Le geste est en **partiel annoncé**, comme une
  sélection, parce qu'un lot peut mêler des formats. Les éléments sans résultat ne partent pas, et le
  sous-menu le dit (« 1 élément sans résultat — non envoyé »).
  Gardes : `BatchSendToContractTest` (générique, 11 surfaces à lot), `BatchSendToConverterTest`,
  `BatchSentArrivesAsABatchTest` (le geste entier, deux endpoints réels), `BatchSendToMenuUnderV8Test`,
  `BatchSendToEntriesUnderV8Test`.
  ✅ **Une card ou un lot REÇUS s'envoient aussi** (2026-10-16) : en mode lecture, le destinataire peut
  « envoyer vers une autre app » (`WAMA_COLLABORATION §3bis`). Le menu l'offrait sur une card reçue, le
  résolveur ne servait que les cards du compte — sous-menu « Indisponible ». Les deux portes suivent
  désormais la règle qui MONTRE la card : les résolveurs par `visible_or_404` (et, d'un lot, les seuls
  éléments que le compte voit), l'import par `media_paths.readable_by`, étendue à la sortie déclarée
  d'un élément partagé ; le fichier est COPIÉ chez le destinataire. Garde `ReceivedCardSendToTest`.
  ✅ **La réception regroupe partout** (2026-10-16, `REMOVAL_LEDGER R134`) : la liste écrite dans
  `api_import_to_app` (six apps — imager et synthesizer recevaient N cards) est remplacée par le
  regroupement que CHAQUE app déclare à sa fabrique de file (`queue_manipulation.consolidate_arrival`) :
  un lot par nature, un fichier seul dans son lot d'un. Garde `tests_arrival_consolidation`.
- ⚠ **Le « … » suit les cards insérées ou remplacées** (2026-09-15). Il n'était posé qu'au chargement de la
  page : une card redemandée au serveur (lot réduit à une card, `refreshCard` d'une app) arrivait sans lui,
  alors que le clic droit — délégué sur la file — la voyait. La brique observe désormais la file. **Il reste
  posé en JS, pas dans le HTML** (Fabien) : son contenu dépend de la page (partage, URLs de lot, sélection).
  ⚠ Précision : le COMPORTEMENT des boutons est commun (`queue-actions.js`, `wama-cycle-button.js`), ▶ et ⬇
  sont des briques de gabarit (`_cycle_button.html`, `download_button`), et la rangée de la card MÈRE est un
  partial commun (`_batch_card.html`) ; seul le HTML de ⚙ ⧉ 🗑 de la card d'ÉLÉMENT est écrit dans le gabarit
  de card de chaque app (mesuré 11 gabarits, 2026-09-15). Poser le « … » en HTML l'y ajouterait onze fois.
- ⚠ **Le message de sous-menu vide appartient à l'APPELANT** (`videLibelle`). Il était figé à
  « Aucune app ne prend ce format » — le vocabulaire d'« Envoyer vers… » dans la brique commune,
  qui devenait faux dès le 2ᵉ sous-menu.
- ⭐ **TROIS surfaces, UNE brique** (2026-09-12 ; surfaces relevées au 2026-09-18) : le geste
  médiathèque est le même depuis le menu « … » d'une card, depuis le même menu dans l'arbre de
  fichiers (sur un fichier de sortie) et depuis l'assistant (`add_item_to_media_library`) — la
  route d'app du composer, qui en était la 2ᵉ surface jusqu'au 18/09, est retirée (R65). Aucune
  n'est une variante — elles appellent
  toutes `media_library/services.py::export_item_to_library`, donc elles ont les **mêmes refus**
  (ownership, rôle non deviné). *Trois surfaces d'un geste ne sont une dette que si chacune a
  son propre chemin serveur.*
  Un **gardien AST** refuse qu'une vue d'app recopie la copie de fichier
  (`media_library/tests/tests_export_service.py`) — par AST et non par grep, parce qu'une 1ʳᵉ version
  par motif accusait la docstring qui explique la correction.
- ⭐ **Le geste RAG suit la même règle, sur un FICHIER aussi** (2026-10-14, demande de Fabien) :
  dans l'arbre, un fichier qui n'est la sortie de rien (dépôt temporaire, entrée d'app, dossier
  connecté) a « Ajouter au RAG » sur le fichier, et une sélection de N fichiers « Ajouter N
  fichiers au RAG » — entrées de la brique (`WamaCardMenu.entreesPourChemins`), MÊME endpoint que la
  card et l'outil `add_file_to_rag` de l'assistant (`WAMA_MEMORY §9quater`).
- ⚠ **Le bouton DÉDIÉ du composer est retiré** (2026-09-18, demande de Fabien). La card composer
  portait encore, dans sa rangée, un bouton « Exporter vers médiathèque » (`.export-btn`, plus une
  coche « Déjà exporté ») — la seule app du parc à le faire, mesuré : il **dupliquait** l'entrée
  du menu « … » sans en connaître l'état persisté ni le retrait, et faisait de la rangée composer
  la seule à six places. Retiré du gabarit, du JS (handler + `exportUrlTemplate`) et de la CSS ;
  la rangée revient à `[⚙][▶][⬇][⧉][🗑]`. **La fonctionnalité reste**, par le menu. La route
  `composer:export_to_library` — seconde porte du même geste — est **retirée le même jour**
  (`REMOVAL_LEDGER R65`, décision Fabien) : le seul savoir qu'elle portait, « musique ou
  bruitage », est désormais **déclaré au commun par l'app** (`result_role` du détail canonique,
  `INSPECTOR_DETAIL_FIELDS`) et le sous-menu « Ajouter à la médiathèque… » **filtre par rôle
  déclaré, pour toutes les apps** (`admissible_roles` : extension, puis rôle ; une déclaration
  non admise est ignorée, une app qui ne déclare rien laisse le choix).
  ⭐ **Le geste suit les DEUX archétypes de sortie** (`WAMA_APP_CONVENTIONS §6.4`, relevé de
  Fabien le 18/09 : « il y a les apps early et late binding et les conversions de sortie
  réutilisant le converter ») — **early-binding** : le fichier est déjà rendu
  (`apply_inline_conversion` l'a converti à la génération), le choix est le RÔLE ;
  **late-binding** (transcriber, describer, reader) : le master est un texte, le fichier n'existe
  qu'une fois rendu, le choix est le FORMAT — ceux du bouton ⬇ acceptés par la nature `document`
  (srt/vtt/json exclus), rendus par le **même builder que le téléchargement**, déclaré par l'app
  (`register_export_builder`, `export_formats.py`), l'asset est un `document`, la coche et le
  retrait sont par format. Mesuré avant : « rien à ranger » sur un transcript terminé — le geste
  était mort pour trois apps sur dix. Le sous-menu ne sait rien de l'archétype : le serveur décrit
  chaque clé (`choices` : `asset_type` + `format`) et le menu poste ce qu'il a lu. ⚠ La jumelle
  `composer_01` (bac à sable, non versionnée) garde sa copie du gabarit : elle se régénère, on ne
  la corrige pas (rituel du 30/08). Gardes : `BoutonDedieRetireTest`.
- ⭐ **L'ARBRE DE FICHIERS offre les mêmes gestes d'élément** (2026-09-18, demande de Fabien :
  « les options des "…" au filemanager, en réutilisant l'existant »). Partager, ranger en
  médiathèque et indexer au RAG sont définis sur un ÉLÉMENT `(surface, pk)`, jamais sur un
  chemin ; un fichier de l'arbre ne les obtient qu'en remontant à l'élément dont il est la
  **sortie déclarée** — inverse de « Envoyer vers » (`send_to.item_for_output_path`, candidats par
  requête puis **confirmation par l'adapter** ; une entrée d'élément n'est pas une sortie). Les
  entrées sont alors **celles de la card**, sorties de `wama-card-menu.js` en une fonction
  (`entreesPourElement`) que la card et l'arbre appellent — aucune entrée n'est écrite dans
  `filemanager.js`, et les endpoints sont les mêmes (partage, route commune de la médiathèque
  avec coche et retrait, RAG). Posées en **entrée différée à la racine du menu** (nouveau contrat
  `{chargement, charger}`, même idée que le sous-menu différé) : le menu s'ouvre tout de suite,
  « Recherche… » se remplace, et disparaît si le fichier n'est la sortie de rien. Dépôts
  temporaires et montages ne sont pas interrogés (ils ne sont la sortie de rien) ; un fichier
  seul, comme sur les cards. « Envoyer vers… » de l'arbre, qui existait déjà par chemin, n'a pas
  bougé. ⏳ **Frontière voulue, pas un trou** : un fichier qui n'est PAS une sortie d'app (dépôt
  temporaire, entrée) n'a ni élément à partager ni texte au RAG ; le ranger en médiathèque par
  chemin est possible mais sans état persisté (aucune provenance par chemin sur `UserAsset`) —
  ce serait un demi-vocabulaire (coche sur les sorties, rien sur les dépôts) : décision de Fabien
  si le besoin se présente. Gardes : `ElementPourCheminTest`, `MenuDeCardSousV8Test`,
  `GestesDElementDansLArbreTests`, scénario nocturne `common.tree_item_menu`.

## 3. Rendu : server-side (partial) + update en place — PAS de rebuild JS

- **Source de vérité = un partial Django** (`_card.html`, paramétré) — comme le converter et le transcriber.
- Le JS **met à jour les valeurs en place** (largeur de la barre, badge statut, ETA) — il ne **reconstruit
  pas** toute la card à chaque poll. (Le rebuild JS = anti-pattern enhancer, source de bugs : handlers
  multiples, double-fire.)
- **Délégation par `data-action`** (un seul handler `[data-action]` par file) plutôt que N handlers par
  classe → supprime la classe de bugs « double-fire ».
- **Supprimer une card, lot compris, ne recharge pas la page** (2026-09-15, demande de Fabien — un
  rechargement ramène l'utilisateur en haut de la file). La vue rend l'état du lot
  (`batch_common.batch_state`) ; `queue-actions.js` retire la card, met la card mère à jour (repères
  `data-batch-field` / `data-batch-show` de `_batch_card.html`) ou, lot réduit à une card, redemande
  la card au SERVEUR (`WamaApp.fetchCard` sur `data-card-url`, posé par `_queue_entry.html`) : la règle
  ci-dessus tient, le JS ne reconstruit jamais une card. Détail et trou fermé : `ROUTE §10.2`.

### 3bis-0. Chargement PROGRESSIF d'une longue file (✅ 2026-12-25, accord de Fabien)

Mesuré avant, sur le compte réel : la page du composer prenait 2,9 à 3,6 s et pesait 2,4 Mo pour 88 cards, dont
63 dans des lots REPLIÉS que personne ne voyait. Règle, la même pour toutes les files :

- **les premières cards partent entières, le reste en COQUILLES** (`queue_view.defer_cards`, 12 entières :
  `WHOLE_CARDS`) — d'abord les cards seules, dans l'ordre de la page, puis celles des lots. Une file plus courte
  n'est jamais différée. Une card EN COURS part toujours entière : les apps démarrent leur suivi au chargement ;
- **une coquille est la RACINE de la card, sans son contenu** (`_card_shell.html`) : son numéro, ses deux états, son
  domaine, l'adresse de son aperçu, à sa place. Ordre, comptes d'un lot, sélection, classeurs, glisser n'y voient
  pas de différence ;
- **la file se complète d'elle-même** (`wama-queue.js`) : par groupes de 12, une demande en vol, d'abord ce qu'un geste
  attend, puis ce qu'on voit, puis ce qui est déplié. Une seule route, celle qui existait : `card_html/<pk>/?also=…`
  (`item_views.make_card_view`), qui rend le groupe d'un coup ;
- **un geste qui a besoin de cards pas encore là les ATTEND** : clic, clic droit, ⚙ d'un lot (elle préremplit ses
  réglages de ce que ses filles partagent) sont retenus puis rejoués ; `WamaQueue.whole` / `afterWhole` pour une
  brique qui en a besoin. Une recherche tapée pendant le chargement se relit à chaque groupe ;
- **le volet attend aussi SES LISTES** (2026-12-26, `WamaParams.afterOptions`, le pendant d'`afterWhole`) : une card
  ouverte avant l'arrivée des modèles montrait « auto » au lieu du sien, et le premier réglage touché l'aurait
  enregistré ; refermée, elle laissait son modèle dans les réglages du compte. **Les réglages seuls attendent** : la card
  est choisie aussitôt (aperçu, détail, actions, clavier) ; la section des réglages, qui montre encore ceux d'avant,
  est inerte jusqu'à leur arrivée, et le dernier geste l'emporte (`wama-inspector.js::settings`, toutes apps) ;
- **un réglage qui vient d'être touché s'enregistre où il a été fait** (même jour) : l'envoi part un quart de seconde
  après le geste ; une card cliquée entre-temps le recevait à la place de la précédente (`flush`). Une card
  re-choisie avant la réponse attend celle-ci, si longue soit-elle (✅ 2026-12-27 ; 5 s au plus la veille) : elle remontrait
  sa valeur d'avant, que le réglage suivant réécrivait. De même un lot et ses cards ; une autre card n'attend pas
  (`wama-inspector.js`, `tied`). Les envois partent un par un, dans l'ordre des gestes ; ceux du COMPTE aussi, dans leur
  propre file (✅ 2026-12-27) : ils ne font pas attendre une card. **Quitter la page n'en perd aucun** (même jour) : un envoi
  survit à la page, le réglage à peine touché part, et de ceux qui attendent, le dernier à chaque adresse (`leave`). Derrière un
  serveur lent, le dernier réglage part au départ sans attendre celui déjà en route ; s'ils se croisent, **le plus récent
  reste** (✅ 2026-12-27) : chaque envoi porte son rang dans la page, le serveur écarte celui qu'un plus récent a dépassé
  (`utils/settings_order.in_order`). Une file d'envoi, écrite une fois (`WamaApp.sendLine`) : volet, disposition d'une page,
  densité des cards, page d'édition (chaque brique y envoie SES réglages : le rang ne vaut qu'entre envois des mêmes).
  Limites : un volet de plus de 20 Ko (un très long texte) ne survit pas à la page ; la
  page rouverte aussitôt peut montrer la valeur d'avant ; une card et le lot qui la contient ont deux adresses, donc deux
  rangs. **Un choix fait par un bouton du volet
  s'enregistre aussi** (`wama-params.js::tellChoice`, ou `wama:user-edit`) : la graine tirée par le 🎲, une voix prise
  ou retirée, un fichier de la médiathèque se montraient sans partir à la card ;
- **un menu sans sa liste garde la valeur enregistrée** (✅ 2026-12-27, demande de Fabien ; la limite écrite ici la
  veille) : tant qu'elle n'est pas là, ou si elle échoue (sans réponse en 30 s, elle a échoué, et la page le dit une
  fois), le menu porte lui-même la valeur de la card (« … — liste non chargée »), au volet comme dans la ⚙, et la
  renvoie telle quelle (`wama-params.js::holdValue`). Il montrait sa première option, que le premier réglage touché
  enregistrait. Une valeur que rien ne donne n'est pas envoyée (`unstated`). Un mode CHOISI par l'utilisateur qui
  retire son modèle enregistre aussi celui que le menu montre à la place ; gestes `<app>.panel_reflect`. La card
  refermée, le menu revient à l'inconnu du compte, jamais au modèle de la card. Une AUTRE card cliquée
  avant l'arrivée de la liste n'y change rien : le remplacement s'enregistre sur celle où le mode a été choisi, dont le
  volet montre encore les réglages (✅ 2026-12-27, `saveLaid`) ;
- **un lot choisi montre les réglages de ses CARDS** (✅ 2026-12-27) : la card mère porte la même classe et aucun réglage ;
  lue à leur place, elle laissait au volet ceux de la sélection d'avant (mesuré au Composer : durée 10 montrée, 30 dans
  les cards), que le réglage suivant écrivait sur tout le lot (`cardsOf`) ;
- **les boutons d'Actions du volet suivent la card rendue à neuf** (✅ 2026-12-27) : ils cliquent les siens, et la card
  retirée ne répondait plus — après un réglage, ⚙ ▶ 🗑 du volet ne faisaient rien. Seule la card posée À SA PLACE est
  suivie, jamais un homonyme (`actOn`). Un menu ouvert à cet instant dans le volet le reste, à la même hauteur, et le
  clavier garde sa place (`actAgain`) ; si le bouton a changé de rôle, ou si la card a gagné ou perdu un menu, il ne se
  rouvre pas ;
- **une étape périmée dit POURQUOI** (✅ 2026-12-27, idée de Fabien : *« un petit texte minimaliste au bon endroit »*) : sous
  son nom, le réglage et ses deux valeurs, « Durée : 30 → 45 (+1) » ; tout au survol, avec la date, et l'auteur quand
  quelqu'un d'autre que le propriétaire a réglé la card. La comparaison est celle qui a périmé l'étape : la photo de son
  lancement contre les réglages d'aujourd'hui (`AppPipeline.stale_reasons`) ; sans réglage changé, l'étape amont en cause
  (« à cause de « Partition » », refaite, ou retirée du pipeline). Un réglage sans effet sur cette card (la ⚙ le cache)
  n'est dit que s'il est seul en cause. Un changement antérieur à l'historique n'a ni
  date ni auteur. Remis à sa valeur, l'étape redevient à jour et le texte disparaît ;
- **un échec se dit** sur la coquille ; « Réessayer » reprend toutes celles qui ont échoué.

Décidé en UN endroit, à la fin du tri commun (`apply_queue_sort_filter`) : ni les dix apps, ni le générateur, ni les
jumelles n'ont changé. `?cards=all` rend la page entière, `?cards=<n>` n'en rend que n (mesure, scénarios).

| page (compte réel) | cards | avant | après | poids avant | après |
|---|---|---|---|---|---|
| composer | 88 | 2,9–3,6 s | 1,8–2,2 s | 2 367 Ko | 776 Ko |
| anonymizer | 54 | 1,6–1,8 s | 1,3–1,5 s | 1 266 Ko | 643 Ko |
| synthesizer | 94 | 0,6–0,8 s | 0,4 s | 1 015 Ko | 390 Ko |
| transcriber | 30 | 0,8–1,2 s | 0,7–0,8 s | 906 Ko | 575 Ko |

⏳ **Ce qui reste du temps du composer n'est plus le dessin des cards** : c'est la lecture de l'état de chacune
(étapes, durées, fichiers présents : environ 1,2 s pour 88), dont la bande d'étapes d'un lot a besoin pour toutes
ses filles. La réduire est un autre travail.

Gardes : `tests_queue_piece.LongQueueIsDeferredTest`, `tests_queue_page_bricks` (chaque surface : la page en
coquilles, complétée, est la page entière) ; au navigateur, `<app>.queue_search`.

## 3ter. Apparence des batchs : card EMPILÉE (style Solitaire) + désempilage au clic

- **Batch unitaire (1 élément)** = card simple. **Batch multi-éléments** = **pile de cards** (effet
  Solitaire) → signal visuel immédiat du batch ; **état + boutons d'action sur la card du dessus**.
  Uniformise « batch-1 » et « batch-N » (toutes deux des cards, l'une simple, l'autre empilée).
- **Interaction (Solution 1, retenue)** : clic sur la pile → **désempilage animé** des items.
  **Une seule pile ouverte à la fois** (cliquer une autre referme la précédente ; à l'arrivée sur la
  file, **toutes repliées** → lisible). Items désempilés = **concis** → clic item = **étendu** (§1ter).
  L'inspecteur suit par **contexte** (clic batch / item / file — cf. §22). Beaucoup d'items → **chevauchement
  partiel** (concis) + clic = étendu.
- *Écartée* — Solution 2 (contenu du batch uniquement dans modale/inspecteur, sans désempilage) : moins
  moderne, accès indirect au contenu/preview, diverge du modèle concis↔étendu.
- **Héritage des réglages batch→item** : règle « override + héritage » (conventions **§9.9**) — un item
  hérite des réglages du batch SAUF ceux modifiés au niveau item (y compris fichier de référence).
  Implémenté dans le Transcriber (`transcriber/views.py`) — **À CENTRALISER dans `common/`** (aujourd'hui per-app).
  🔄 *État au 2026-10-31 (mesuré)* : le réglage de lot est CENTRALISÉ — fabrique commune
  `make_batch_views` (`common/utils/batch_views.py` : `batch_update`, ↑ `batch_promote`,
  ↓ `batch_realign`, référence retenue par `common/services/batch_settings.py`), le transcriber la
  consomme (`transcriber/views.py`, plus de logique propre). ⚠ Mais la règle « override +
  héritage » n'est PAS celle du code : la ⚙ de lot écrit ses valeurs sur CHAQUE fille qui ne tourne
  pas (`_apply_to_elements`, l.635-656), réglages individuels compris — modèle décrit par
  `MODES_QUEUE_UX §5ter` (référence + ↑/↓).

## 3quater. Identité d'un lot : un TITRE, ce qui VARIE, un nom donné (✅ 2026-10-19)

> Demande de Fabien : *« seul le numéro identifie un batch, pas son contenu »*. L'en-tête disait
> « Batch #12 · 8 éléments ».

- **Le titre se LIT, rien n'est déclaré** (`common/services/batch_identity.py`) : dans l'ordre, le
  **nom donné** à la main ; le **titre lu** dans le contenu (spec `content_title`, 2026-11-08 — les
  pages photographiées d'une partition : le titre est écrit en haut de l'une d'elles, dans n'importe
  quel ordre ; le plus lu des éléments l'emporte, et chaque card de page le montre dans son bandeau
  d'identité, avec le numéro de page lu ; les cards du lot se RANGENT seules par ce numéro, spec
  `content_page`, décision de Fabien) ; l'**entrée commune** quand toutes les cards partagent la même (un fichier
  traité par plusieurs modèles) ; le **fichier de lot** (`batch_file`) ; le **dossier d'origine** de
  toutes les sources (provenance `InputProvenance.ref`, jamais une racine `users/<u>/temp` ou
  `mounts/<id>`) ; sinon la **plage des entrées** — leur début commun (« interview_0… »), ou « a +
  3 autres ». Le numéro reste affiché à côté, en petit.
- **L'entrée d'une card** est celle de sa fiche Infos (spec `source_file` / `source_text` /
  `source_type`, `INSPECTOR_DETAIL_FIELDS`) : son TEXTE s'il y en a un (prompt, texte à dire — ce que
  l'utilisateur a écrit), sinon le nom de son fichier, le **vrai** nom par la provenance
  (`original_name`) quand la copie de travail porte un suffixe.
- **Ce qui varie**, sous le compte : les réglages `chip=True` qui diffèrent d'une card à l'autre
  (« Modèle : whisper, voxtral », « Résumé : oui, non »), mis en forme comme les pastilles
  (`card_chips.varying_chips_for_items`, pendant de `common_chips_for_items`) ; et les natures
  quand le lot les mêle (« 8 audio · 4 vidéos »).
- **Nom donné** : entrée « Renommer le lot… » du menu « … » de la card mère (invite, comme
  « Renommer » du gestionnaire de fichiers) → `common:api_batch_label` (propriétaire ou
  collaborateur, `editable_or_404`) ; vide = le lot reprend son titre dérivé. Table `BatchLabel`,
  adressée comme `BatchSettings` ; le nom suit la duplication (« (copie) ») et part avec la
  suppression.
- **Une seule lecture, six surfaces** : en-tête de la card mère, volet (titre + bannière — la phrase
  « le batch #N (tous les éléments) » que huit apps et le générateur recopiaient vit dans
  `wama-inspector.js`), menu « Ajouter à un lot », calendrier, page des partages, notifications.
  Posée par `batch_common.attach_identities` dans les trois constructeurs de file ; deux requêtes
  par page.
- **Le numéro et la date restent lisibles** (2026-10-21, constat de Fabien sur le lot #489 : « ne
  pas perdre l'identifiant et la date du batch ») : au volet, « #N · créé le … » a sa propre ligne,
  hors du titre tronqué — un nom de fichier de 39 caractères poussait « #489 » sous les points de
  suspension, et la date n'était qu'en tête de la card mère (`data-batch-created`, posé par
  `_batch_card.html`). La bannière dit aussi le numéro (« le lot « … » (#N, tous les éléments) »).
  Garde : `common.volet.deselection` (lot synthétique à titre long ; rouge sur l'inspecteur d'avant).
- **Limites connues** : un dossier déposé depuis le poste directement sur une app n'a pas de
  provenance (le chemin relatif est ignoré par les apps, `wama-folder-import.js`), son nom n'est donc
  pas connu — par le gestionnaire de fichiers, il l'est. Le converter tient une partie de ses
  réglages hors du porteur que sa spec déclare (`cross_app_options`) : ceux-là n'entrent pas dans
  « ce qui varie ».
- ⏳ **Suite décidée** : l'indexation multimédia des éléments de file pour la recherche (« voiture »
  retrouve une image qui en contient une), en tâche différée de basse priorité — `WAMA_MEMORY`.

## 3bis. Manipulation directe de la file : réorganiser, batcher, filtrer/trier

> Expression la plus **intuitive du modèle batch unifié** (batch-of-1 ↔ batch-of-N) : glisser une card
> sur une autre → forme un batch ; la sortir → redevient autonome. Briques **déjà existantes** → surtout
> de l'UI + des endpoints fins.

> ✅ **LIVRÉ le 2026-09-04** — brique commune `wama/common/static/common/js/wama-queue-dnd.js`,
> montée globalement par `base.html`, auto-active sur toute file portant `{% queue_dnd_attrs %}`.
> **Les 12 apps en héritent sans écrire une ligne.** Ce qui suit décrit l'état RÉEL.

### Les quatre gestes, et la règle qui les sépare

> **Déposer SUR une card change l'APPARTENANCE ; déposer ENTRE deux cards change l'ORDRE.**
> Tout le reste (multi-sélection, lot d'origine, niveau) n'est que du contexte. C'est ce qui
> permet d'offrir quatre opérations sans un seul mode, bouton ou modificateur à retenir.
> Le seuil est le **tiers médian** de la card pour « sur », les tiers haut/bas pour « entre » —
> un demi/demi ne laisserait aucune zone au geste de fusion, le plus demandé des quatre.

| geste | endpoint | retour visuel |
|---|---|---|
| card(s) → **sur** une card de lot | `move_to_batch` | cadre cyan autour de la card |
| card(s) → **sur** une card unitaire | **`merge`** | cadre cyan |
| fille(s) → **entre** deux entrées de file | `remove_from_batch` | barre d'insertion pleine largeur |
| card(s) → **entre** deux cards | `reorder_queue` (file) / `reorder` (dans un lot) | barre, en retrait dans un lot |

- **Sélection multiple** : clic simple (inchangé — 1 card + inspecteur), **Ctrl** = ajout/retrait,
  **Maj** = plage dans l'ordre visible (lots repliés traversés), **Ctrl+A** = tout sélectionner,
  **Échap** = relâcher. ⚠ Ctrl+A est posé UNE fois sur le document et choisit UNE file (celle qui
  porte déjà une sélection, sinon la file VISIBLE) : un écouteur par file aurait sélectionné aussi
  dans l'onglet caché des apps à deux files. Il ne préempte rien dans un champ de saisie ni sur une
  file vide. *Lire `ev.key`, jamais `ev.code` : en AZERTY le A produit `code = KeyQ`.*
  **UNE seule sélection dans WAMA**
  (arbitrage Fabien, 04/09) : c'est celle de l'inspecteur, qui bascule en « N éléments
  sélectionnés » avec les actions de groupe. La brique **annonce** (`wama:selection-change`),
  l'inspecteur **rend** — deux briques qui décideraient chacune finiraient par diverger.

### 🔴 `merge` ≠ `consolidate` — deux opérations, deux noms

> Le piège de ce chantier, trouvé par une remarque de Fabien puis mesuré par un test le jour même.

- `consolidate` = **l'arrivée** : « range ces éléments arrivés ensemble ». PAR NATURE → 3 images
  + 2 vidéos donnent **deux lots**. C'est le bon comportement quand on vient de déposer un dossier
  mélangé. Depuis le 2026-10-16 c'est la vue de la FABRIQUE dans les dix apps
  (`queue_manipulation.consolidate_arrival`, `REMOVAL_LEDGER R134`) ; jusque-là cinq apps la
  redéfinissaient, la fabrique n'offrant que la fusion stricte.
- `merge` = **le drag&drop** : « fusionne ces éléments en UN lot ». On a visé une card précise ;
  si les natures ne cohabitent pas, la réponse est un **refus** (409 + motif au toast).
- Router le geste sur `consolidate` semblait gratuit — même signature, même effet apparent. Le
  résultat réel dans ces cinq apps : déposer une vidéo sur une image répondait
  `{"consolidated": true}` après avoir créé deux lots-de-1, **c'est-à-dire rien de visible, avec
  un accusé de succès**. `merge` vient donc de la fabrique commune et **aucune app ne le
  redéfinit** — c'est ce qui le garde strict partout. (Les cinq `consolidate` locaux d'alors ne
  partageaient même pas leur contrat d'entrée : le converter lisait `job_ids`.)

### La compatibilité de fusion est celle de l'ARRIVÉE — une déclaration, deux gestes

- La question « ces deux cards peuvent-elles fusionner ? » a la même réponse que « ces éléments
  arrivés ensemble vont-ils dans le même lot ? » : la NATURE que l'app déclare à sa fabrique de
  file (`group_key=`, converter, anonymizer, describer, enhancer, avatarizer, imager). La fabrique
  la lit pour ses deux gestes — l'arrivée (`consolidate_arrival`) et la fusion (`merge`) —, jamais
  une seconde règle. (Jusqu'au 2026-10-16 l'import la recevait à part en `nature_of=` ; une garde
  AST exigeait que ce soit la même fonction que le `group_key`.)
- Cela force à la **nommer** : une lambda inline ne se partage pas, et c'est sous cette forme
  qu'elle vivait dans 3 apps. Et une app qui FIGE une nature sur le lot (`batch_extra` : converter,
  imager) range par elle — sinon une arrivée mêlée forme un lot à la nature du premier élément
  (défaut de l'imager, 2026-10-16). Vérifié par **AST** (jamais grep) :
  `wama/common/tests/tests_queue_dnd.py::JumelageNatureGroupKeyTest`, qui interdit aussi tout
  regroupement écrit à côté de la fabrique. Le codegen émet la même paire, donc une app générée
  naît avec la garde.

### Ce qui n'existait pas et qu'il a fallu créer

- **`QueueOrderMixin.queue_index`** (13 modèles de batch, migration additive par app). `reorder`
  ne persistait que `row_index` **DANS** un lot ; au niveau supérieur, `apply_queue_sort_filter`
  n'offrait que cinq tris **calculés** — aucun ordre manuel n'existait. D'où un **6ᵉ tri
  « ✋ Manuel »**, sélectionné tout seul au premier glisser. `queue_index == 0` = « jamais
  ordonné » et passe **en tête par récence** : un import arrivé après un classement manuel
  apparaît en haut, au lieu de se noyer dans un ordre qu'il n'a pas connu.
- **`data-entry-batch-id`** sur la card unitaire (`_queue_entry.html`) : une entrée de file est
  un BATCH même quand elle s'affiche en card simple, mais le gabarit la rendait **sans** son
  enveloppe `.batch-group[data-batch-id]` — l'id du lot n'existait nulle part au DOM et le
  drag&drop aurait sauté toutes les entrées unitaires, en silence.
- **L'anonymizer** était la dernière app hors fabrique (11/12 avaient les routes) : adoptée.

### ⚠ SortableJS est ÉCARTÉ (révision du 2026-09-04)

La ligne d'origine prescrivait SortableJS. Elle date d'**avant** deux exigences qui la périment :
la **multi-sélection** (le plugin MultiDrag ne compose pas avec des listes imbriquées — et nos
lots en sont) et le **dépôt sur une card pour fusionner** (SortableJS modélise le déplacement
entre listes, pas la fusion sur un élément : il aurait fallu l'écrire par-dessus de toute façon).
S'ajoute la règle « pas de CDN » — ~~aucun asset tiers n'est vendorisé dans le dépôt, donc adopter
la lib ouvrait ce chantier-là aussi~~ *(corrigé le 2026-10-31, mesuré : `git ls-files` liste
`staticfiles/vendors/` — bootstrap, three, leaflet, gridstack, jstree… — et `wama/static/vendors/` ;
les assets tiers SONT vendorisés, adopter SortableJS aurait ajouté une vendorisation de plus)*. Le drag natif HTML5 fait les quatre gestes, sans dépendance.

- **Réordonner** (drag) : persiste `row_index` dans un lot, `queue_index` au niveau de la file.
- **Glisser DANS un batch** = `move_to_batch` ; **glisser HORS** = `remove_from_batch`.
  Endpoints fins : `reorder`, `reorder_queue`, `merge`, `move_to_batch`, `remove_from_batch`.
- **Filtrer / trier** : barre d'outils de file (statut / date / nom / type / durée), préférence persistée.
- **Pourquoi c'est IMPORTANT (pas optionnel)** : laisse l'utilisateur **corriger une erreur d'import**
  sans repartir de zéro (sortir une card d'un batch, la déplacer) et **isoler un élément** pour le
  traiter séparément. Phasable si trop complexe, mais à garder en ligne de mire dès le départ.
  - *Cas d'usage clé — duplication* : on **duplique** une card dans un batch → on peut la **relancer
    telle quelle dans le batch**, OU la **sortir du batch** pour l'isoler/la repérer sans tout
    réimporter. Le déplacement in/out est la réponse directe à ce besoin.
- **Vigilance** :
  - *Items en cours* : l'appartenance batch est **organisationnelle** (groupement pour démarrer/télécharger
    en lot) → déplacer un item `RUNNING` n'affecte pas sa tâche ; encadrer (pas de réordre destructif).
  - *Clavier / tactile* : le drag est souris-centré → **menu contextuel** + commandes clavier
    (« déplacer vers batch X ») en lien avec la nav clavier (§1quater).
    ✅ **Tactile tenu le 2026-10-16** (`ROADMAP §27` étape 3) : la brique commune
    `wama-gestures.js` traduit l'appui long puis le glisser d'un doigt en glisser HTML5 — les
    quatre gestes de la file marchent au doigt sans une ligne de plus dans `wama-queue-dnd.js` —,
    et un appui long relâché sur place ouvre ce menu contextuel. La sélection MULTIPLE passe
    par la case de chaque card (ci-dessous).
  - ✅ *Case de sélection* (2026-10-16, demande de Fabien — « comme dans Suno ») : une case en
    tête du bandeau « #id · date » de chaque card, posée par `wama-queue-dnd.js` (aucun gabarit
    d'app). C'est la MÊME sélection dessinée autrement (projection du jeu d'ids, `aria-checked`) :
    cliquer la card la sélectionne seule, comme avant ; cocher la case l'AJOUTE ou la retire,
    comme Ctrl+clic (Maj : la plage depuis l'ancre) — donc la sélection multiple à la souris
    sans clavier, et au doigt. Visible au survol (convention `.wama-reveal`), toujours quand la
    card est cochée ou qu'une sélection est en cours dans la file, toujours au doigt (24 px). La
    card mère d'un lot n'en a pas : elle n'entre pas dans la sélection. Gestes nocturnes :
    `<app>.queue_dnd` (« deux cases cochées → 2 », toutes les apps de file),
    `common.gestures.mouse` (survol, case au clic, à Espace, plage Maj, décocher) et
    `common.gestures.touch` (deux cases touchées).
  - ✅ *Survol d'une card* (même jour) : UNE règle pour toutes les cards de file
    (`wama-inspector.css`) — voile cyan très léger en surimpression et liseré intérieur, de la
    famille de l'aperçu (`.wama-card-preview`) en plus discret ; ni la card mère (elle a le
    sien), ni une card sélectionnée. Elle remplace une ombre noire invisible sur fond sombre
    (`.synthesis-card`, 8 apps) et deux bordures locales (converter, journal) ; le reader et le
    composer n'en avaient pas. Une règle locale de survol sur une card est refusée par
    `tests_queue_dnd`.
  - *Persistance / concurrence* : ordre + appartenance en DB, **UI optimiste**, ne pas écraser un drag en
    cours quand le polling re-render. ✅ Tenu : un **pur réordonnancement ne recharge pas** (l'écran
    est déjà juste) ; tout ce qui **change la composition** d'un lot recharge, parce que le serveur
    seul sait recomposer totaux, card mère et disparition d'un lot vidé.
  - *Séquentiel, jamais parallèle* : les endpoints se marchent dessus (`move_to_batch` recalcule le
    total et peut SUPPRIMER un lot qui se vide). Deux POST concurrents sur le même lot donnent un
    total faux, ou un 404 sur le lot que le premier vient d'effacer. Le coût — N allers-retours pour
    N cards — est celui d'un geste rare et délibéré.
- **Brique commune** (pas par app) : `wama-queue-dnd.js` + `wama-queue-dnd.css` + le templatetag
  `{% queue_dnd_attrs app [domain] %}` (les URLs passent par le **DOM**, comme les
  `data-batch-<action>-url` — pas par les `APP.urls`, qui portent un nom de global différent par
  app et forceraient le substrat à connaître 12 noms d'apps).

## 4. Disposition : mode d'affichage pile ↔ mosaïque (toggle, comme les apps média)

- **`UserProfile.card_layout`** = `list` (« Ligne » : 1 card fine **par ligne**, **défaut**) | `grid`
  (« Mosaïque » : grille de cards plus hautes, plusieurs par ligne). *(Valeurs corrigées le
  2026-10-31, mesuré : `wama/accounts/models.py:35-38` ; le texte ci-dessous dit encore
  « stack »/« mosaic » pour les deux géométries.)*
- **Géométrie, pas densité** : c'est l'**agencement** des cards sur la page qui change ; l'agencement
  INTERNE de la card se **reformate** (en `mosaic`, les éléments de l'en-tête + l'aperçu s'empilent dans
  la tuile ; en `stack`, ils s'étalent sur la ligne). **Même card, deux géométries** (responsive/reflow).
- Toggle dans la barre de file (boutons « liste / mosaïque ») + réglage par défaut sur la page profil
  (comme `ui_mode`/`preferred_language`).
- Orthogonal aux 2 états §1ter (concis/étendu) : on peut étendre une card en pile comme en mosaïque.
- ✅ **Le LOT en mosaïque — décision de Fabien, 2026-12-08** : *« les lots cassent le format
  mosaïque. C'est un reste à terminer. […] un lot devrait s'afficher en pile sur la largeur avec un
  défilement et les cards unitaires les unes à la suite des autres »*. En mosaïque, un lot occupe
  une bande de toute la largeur, où ses cards défilent à l'horizontale ; les cards seules suivent en
  tuiles. Remplace le parti v3.5 (« mère = tuile normale, filles à la suite dans le flux », et sa
  « bande pleine largeur — rejetée » de l'époque, qui ne défilait pas) et ses points ouverts
  (raccord mère ↔ filles, pile × mosaïque), plus bas. ~~⏳ À construire.~~ *Remplacé le
  2026-12-10, ci-dessous.*
- ✅ **Le LOT en mosaïque, DANS LA CONTINUITÉ — décision de Fabien, 2026-12-10** (remplace la bande
  du 08/12, jamais construite) : *« la mosaïque fonctionne très bien avec uniquement des cards
  unitaires. Le souci, c'est les lots […] lorsque la card mère se déplie, les cards apparaissent en
  dessous d'elle ce qui repousse de la taille de la file les cards suivant le lot. Je pense que le
  dépliement dans la continuité de gauche à droite est meilleur, sinon on se retrouve dans un mode
  mixte mosaïque/ligne. Le liseret et le décalage des cards fait le lien avec la card mère »*. C'est
  le parti v3.5, et la ligne de continuité répond à son point ouvert (raccord mère ↔ filles, mère en
  bout de rangée). Construit le même jour (`wama-inspector.css`, « Mosaïque × LOT ») : le lot n'a
  plus de boîte dans la grille (`display: contents` sur l'enveloppe, le conteneur des filles ouvert
  ou en cours d'animation, et la famille d'une fille) ; la mère est une tuile à sa place ; ouvert,
  ses cards suivent dans la MÊME grille, donc sur les colonnes de la file (la grille interne à
  260 px de la bande ne tombait pas sur celles de la file, à 290 px) ; chacune porte au-dessus d'elle
  la LIGNE DE CONTINUITÉ du lot — le rail de la ligne, couché —, prolongée sur l'écart de la grille
  pour courir de la mère à la dernière, qui les décale un peu vers le bas. Garde : scénario
  `common.lot.output_menu`, étape « mosaïque » (`mosaic_lot_checks` : cards du lot sur les colonnes
  de la file, la première suit sa mère, ligne sur chacune).
  ⏳ **Pile × mosaïque** (idée de Fabien le même jour) : un nombre de cards maximal dans la largeur,
  qui fixe le chevauchement des cards autour de la card en focus — la loi de la pile (§11.5), couchée.
  En attendant, la pile n'est pas réservée à la ligne par le code et s'applique mal en mosaïque.
  Ce reste et les autres de la file (jugement du rendu de la pile, Maj+M hors musique) sont SUIVIS
  avec l'interface d'agencement, `WAMA_VOLETS §3-ter` (rattachés le 2026-12-16, demande de Fabien).

## 4bis. Les cards de REGISTRE héritent des cards de FILE (Fabien, 2026-12-08)

*« On peut voir un registre un peu comme une file d'attente […] Peut-on faire hériter les cards de
registres des mécanismes des cards de file que l'on juge pertinent ? »* ; *« Le code de tout ce qui
est possible dans les registres est commun, les registres déclarent les mécanismes qu'ils
prennent. »* Domicile de la décision : `WAMA_COLLABORATION §4.8` (décisions du 2026-12-08).

**Hériter, pas recopier** : les mécanismes de la file tiennent déjà par des CONTRATS DE DOM
(attributs, classes) et des déclarations, pas par du code propre à une app. Une card de registre
qui porte le même contrat les reçoit ; un registre les déclare au registre (comme `gestures` et
`share_modes`, `registries.Registry`). Ce que les pages de registre partagent DÉJÀ (mesuré le
2026-12-08) : la tuile `.wama-cat-card` dans une grille `.wama-cat-grid` (19 gabarits), la barre
d'outils au profil `registre` (`common/toolbar.py`, `PROFILS['registre']`), le volet de détail
(`_inspector_registre.html`, `data-wama-inspecte`), les gestes d'auteur
(`_owned_row_gestures.html`) et « Partager… » (`wama-share.js`, D1).

| mécanisme de la file | où il vit | pour une card de registre |
|---|---|---|
| facettes, recherche, tri déclaré, compteur | barre d'outils commune | ✅ déjà |
| « Partager… » (modale, personne comprise) | `wama-share.js`, `[data-wama-share]` | ✅ déjà (familles à auteur) |
| détail au volet droit, sélection | `WamaInspector`, `_inspector_registre.html` | ✅ déjà ; ✅ **2026-12-08** les ACTIONS de la tuile en tête du volet, par le même clone + proxy qu'une card de file (`cloneActions`, appelé par `autoInitRegistres`) |
| actions principales + « … » + clic droit | `WamaCardMenu` (`wama-card-menu.js`) : lit le `.btn-group-actions` de la card et proxifie le clic | ✅ **2026-12-08** : `mountRegistry`, monté par la déclaration que la page porte DÉJÀ pour le volet (`data-wama-inspecte`) — aucun attribut de plus. Une tuile n'a que ses actions de rangée (les transverses sont celles d'une file) ; sans rangée, ou dans un champ de saisie, le clic droit reste celui du navigateur. La rangée d'une tuile est `.wama-cat-actions.btn-group-actions` (`wama-catalog.css`), qui remplace six copies de page (`sk-`, `pr-`, `th-`, `pl-`, `ds-gestes`, et `share-gestes` de « Mes partages », restée hors du portage et portée à la revérification du même jour — garde `tests_queue_dnd.RegistryRowContractTest` : aucune page de tuiles ne garde une rangée locale). Le menu nomme un bouton par son NOM : `aria-label`, sinon le texte qu'il montre, sinon `title` (« Actualiser » d'un registre a pour infobulle sa description ; « Adopter », « Partager… » ont des phrases pour infobulle ; une card de file ne montre qu'une icône). Les grilles « à moi » des skills et des prononciations déclarent `data-wama-inspecte` comme les autres. ⏳ La sélection multiple (aucune sélection de tuiles n'existe) |
| disposition ligne / mosaïque | outil `disposition` (`toolbar.py:66`), `wama-queue.js` (`initLayoutToggle`), préférences `card_layout` / `registry_layout` | ✅ **2026-12-08** (Fabien : *« la mosaïque reste l'affichage par défaut des registres et en liste pour les files d'attente […] on porte au commun. La seule distinction est l'affichage par défaut »*) : l'outil entre au profil `registre` ; il porte la préférence qu'il bascule (`data-layout-pref`), et pour un registre c'est une préférence de profil À PART, `UserProfile.registry_layout` (défaut `grid`, migration `accounts.0041`), posée sur le `<body>` par `base.html` (`data-registry-layout`) et lue par `wama-catalog.css` — aucune des pages de registre ne porte rien. L'outil naît caché dans une barre de registre et ne se montre qu'au-dessus de tuiles (`.wama-cat-grid`) : un registre en tableau garde son tableau, et une page de tuiles sans barre garde sa mosaïque (la règle de `wama-catalog.css` exige l'outil sur la page). Les boutons d'une même préférence forment UN jeu, toutes barres confondues : une page à deux files (enhancer, imager) a deux barres, et le bouton actif de l'une suit un clic dans l'autre. « Ligne » = une tuile par rangée, anatomie inchangée (l'esthétique viendra avec celle de la mosaïque et des piles). Gardes : `tests_queue_toolbar.RegistryLayoutTest` (dont deux sous V8 : deux barres de file, outil de registre au-dessus de tuiles). ⚠ L'ancien commentaire du profil (*« Pas de tri ni de disposition »*, 2026-09-08) est réécrit |
| densité, pile autour de la sélection | outils `densite`, `pile` | plus tard — esthétique (Fabien) |
| copier | ⧉ dupliquer (`duplicate_instance`) | le geste « copier » de la famille, avec la modale de renommage commune (`WAMA_COLLABORATION §4.8`) |
| lot, progression, statut, ▶ / ⬇, glisser vers un lot, aperçu « Pendant » | file | sans objet : un registre n'a pas de lot ni de traitement |

Une page de registre en TABLEAU (`li-table`) garde son tableau ; l'héritage vise les pages en
tuiles. ✅ Étape 2 de l'ordre du 2026-12-08 livrée le jour même (menu, volet, rangée commune,
disposition) ; ⏳ la sélection multiple, la densité et la pile, le « copier » renommé (étape 4).

💡 **Et le LOT dans un registre ? — question de Fabien, 2026-12-08, rien de décidé.** *« Un même
modèle proposé en plusieurs versions issues de plusieurs sources pourraient se réunir en lot. Une
brique UI imbriquée pourrait être un lot portant ses briques imbriquées, on pourrait imaginer
sélectionner des briques UI et avec un clic droit pouvoir les imbriquer dans un lot (à voir si
c'est une bonne idée). »* La ligne « sans objet » du tableau vaut pour le TRAITEMENT d'un lot
(progression, ▶), pas pour le regroupement. Le vocabulaire existe : un **lot** réunit des éléments
de même niveau, une **composition** est structurelle et enregistrée — les parties d'un élément
(`WAMA_CONCEPTS.md §4`, « La file ») ; un **classement** est une VUE qui groupe par un fait
déclaré, jamais des lots enregistrés (`WAMA_CONCEPTS.md §5`, `ROUTE §10.7.13 ⑪`). Lecture de la
session, reprise par Fabien le même jour :
- **un modèle sous plusieurs sources = un CLASSEMENT**, montré comme un lot (la bande, le repli),
  sans fusionner les lignes — chacune reste un choix. Le lien est déjà sur la ligne : `platform_ref`
  relie `albert:bge-m3`, `ollama:bge-m3` et un snapshot local du même modèle
  (`provenance.cloud_identity`, `provenance.py:170-175`) ; `AIModel.quantized_base` relie une
  quantification à son origine (`provenance.py:106-112`). Deux cas relevés par Fabien, mesurés en
  base le 2026-12-08 :
  - **Drama-3** : quatre propositions séparées pour un même modèle. Trois des reconditionnements
    portent `quantized_base = fishaudio/drama-3` (`Eng-Ahmd/Drama-3-Windows-GGUF`,
    `sakasegawa/drama-3-GGUF`, `pentacoxian-dev/drama3-small-GGUF`), `Jmica/Drama-3-GGUF` aucun.
    Elles datent du 2026-10-23, avant que la recherche ne remonte un reconditionnement à son
    original et ne regroupe les variantes d'un retenu (`cc97e5852`, 2026-11-11) : la recherche
    d'aujourd'hui les grouperait, mais la page ne regroupe pas ce qui est déjà proposé, et rien ne
    les a réécrites. ✅ Corrigé le même jour (accord de Fabien) : regroupées à la LECTURE, rien
    d'effacé — un reconditionnement d'un modèle proposé est l'une de ses options, pas une
    proposition à part (`prospector.repack_proposals`), et le trou d'ordre de la recherche est
    comblé. Détail : `PROSPECTION_PIPELINE.md`, « Session du 2026-12-08 » ;
  - **GLM 5.2 et GLM 5.2 (TEE)** sur OpenRouter : même `platform_ref`
    (`huggingface:zai-org/GLM-5.2`), deux OFFRES du même modèle (le TEE s'exécute dans une enclave
    de calcul confidentiel). Un classement les montre ensemble, elles restent deux choix ;
  - **un modèle FINETUNÉ n'est plus le même modèle** (autres poids) : il n'entre pas dans le
    classement par identité, il se lit par PARENTÉ (« dérivé de », la relation `finetune` que le
    Hub déclare à côté de `quantized`), comme une copie — et de même pour un modèle réentraîné
    dans WAMA (`WAMA_APPRENTISSAGE`, A2-A4). ⏳ Proposition, Fabien n'est pas sûr ;
- **une source et ses copies = un classement par PARENTÉ** (`copied_from`, §4.8 du
  `WAMA_COLLABORATION`) : un skill et ses copies se lisent en lot (*« ça pourrait avoir du sens »*,
  Fabien) — la forme registre du cycle variante, comme une card et ses variantes (marche 8b) ;
- **une brique COMPOSÉE = une COMPOSITION**, au registre des briques : une brique faite de briques,
  que le lot porte. ⚠ Corrigé à la relecture de Fabien : *« J'ai proposé de pouvoir créer une
  brique composée (ex : zone temporelle avec ligne de temps, pistes de segments et pistes de
  réglages). C'est de ça dont je parle. Pas de l'empilement sur les pages. »* La première brique
  composée est la ZONE TEMPORELLE de l'automation (`ROUTE §10.7.15`, étape 2, chantier de la
  session des images clés). Elle ajoute un barreau aux trois niveaux des surfaces (une brique est
  composée de MÉCANISMES, une page de briques — `surfaces.py:29`, `UIBrick.mechanisms`). Sélectionner
  des briques puis « Imbriquer » au clic droit serait l'entrée « former un lot » du menu commun
  (`wama-card-menu.js:19-23`) — à voir. **Deux choses à ne pas confondre, peut-être à réaligner** :
  cette composition, et l'EMPILEMENT de briques dans une page, « uniquement en affichage »
  (`surfaces._clean_stacks`, `surfaces.py:1175-1184`, 2026-10-26), gardé dans l'agencement.
⇒ La card de registre se construit avec une PLACE pour le lot (le même rendu que la file, la bande
en mosaïque du §4), sans encore rien grouper : c'est la consigne de Fabien, *« en tenir compte pour
ajuster tout ça proprement, sans rien oublier »*.

🔒 **Tranché le soir même pour les MODÈLES (Fabien, 2026-12-08) : pas de lot.** *« Ajouter des lots,
c'est désymétriser et rendre l'interface plus confuse. Si on peut éviter, on évite. Un lot n'a
d'intérêt que s'il améliore la lisibilité d'une liste de cards. Si le regroupement est déjà fait par
la modale d'installation, aucun intérêt d'y ajouter des lots. Le tri, le filtrage et la recherche
font le reste. »* La modale d'installation réunit déjà les sources d'un modèle et propose la
meilleure à installer (*« très pratique »*) : le premier point de la liste ci-dessus (un modèle sous
plusieurs sources) n'appelle donc aucun lot au registre des modèles. **Pour les autres registres,
rien n'est tranché, et la question ne se pose pas avant une CARTOGRAPHIE COMPLÈTE** des pages de
registre — ou assimilées — qui ont des cards ou devraient en avoir, accessibles depuis le menu du
profil (Mon espace, Mon atelier, WAMA, Admin) : tous les cas de figure, et l'organisation de chaque
page selon son usage. Une modale peut y valoir mieux qu'un lot, comme ici. *« On laisse tel quel
pour le moment. »* La place réservée au lot reste une place, rien n'est construit.

## 5. Cartographie des cards existantes → SOURCE VIVANTE, plus de table ici

> **Table supprimée le 2026-08-27** (geste déjà appliqué avec succès dans
> `INSPECTOR_DETAIL_FIELDS.md §État de rollout`, 2026-07-25 : *les tables figées par app
> dérivent*). La table du 2026-07-11 était intégralement périmée — les 6 boutons de card sont
> passés en briques communes en août (`_cycle_button.html` inclus par 11 gabarits, avatarizer
> dans l'ordre et les couleurs canoniques, imager sur UN partial serveur unique — vérifié au
> code le 27/08). **État mesuré = `/apps/` et `python manage.py check_app_conformity`**
> (critères F5 par app).

## 6. Plan d'adoption
1. **Extraire la brique commune** `_card.html` (+ helper update-en-place) **du converter** (référence).
2. Aligner les **couleurs de boutons** sur le schéma §2 partout (changement à faible risque, visuel).
3. Migrer les apps **JS-rebuild → server-partial + update-en-place** (enhancer en premier : tue le
   bug-class). 
4. Brancher le ⚙ sur l'**inspecteur volet droit** (cf. §22).
5. **Stack/mosaïque** : champ `UserProfile.card_layout` + CSS, quand le formalisme est stabilisé.
   *(✅ champ livré, valeurs `list`/`grid` — `accounts/models.py:35-38` ; bascule
   `wama-queue-list`/`wama-queue-grid` par `wama-queue.js` — vérifié le 2026-10-31.)*

## 7. Langue de design : thème « jeu de cartes » 🃏 (ludique, cohérent)

Fil rouge esthétique assumé : dans WAMA, **l'utilisateur « joue des cartes »**. Le batch empilé (style
Solitaire §3ter), le **dé** comme symbole de lancement (déjà utilisé dans l'anonymizer), et de petits
**clins d'œil ludiques** disséminés — **purement esthétiques**, jamais au détriment de la lisibilité ni
de la fonction. Donne une identité fraîche et cohérente à l'UI.

Lié : `WAMA_APP_CONVENTIONS.md` (§boutons, §22 inspecteur), `WAMA_APP_GENERATION_ROUTE.md` (consolide les ex-GENERALIZATION_PLAN et COMMON_REFACTORING, archivés `docs/construction/archive/`), `MODES_QUEUE_UX.md`.

---

## 8. Chantier file Solitaire — focus, card mère, animation (décidé 2026-06-29)

> Affinage de §3ter (pile Solitaire) + §3 (2 états). Objectif : naviguer/ajouter sans jamais
> « chercher » une card, et rendre la card mère du batch **homogène** avec les filles.

### 8.1 Focus à l'ajout et à la navigation — `WamaQueue.focusCard()`
- **Un seul mécanisme** de mise au point, partagé par l'ajout ET la nav clavier ↑↓←→ :
  `focusCard(id, { scroll:'center', select:true, pulse:true })` →
  `scrollIntoView({ block:'center', behavior:'smooth' })` + halo **pulse** bref + **sélection**
  (remplit l'inspecteur). Vaut pour une card unique **ou** la card mère d'un batch.
- **Ne PAS ouvrir de modale bloquante à l'ajout** (intrusif, et un batch de N n'ouvre pas N modales).
  La config se fait dans l'**inspecteur non bloquant** (surface universelle) ; la modale reste sur
  clic explicite. (Option `UserProfile` si un utilisateur préfère la modale.)
- **Tri par défaut = CHRONOLOGIQUE.** PAS « batchs d'abord » : ce tri existait **dans le reader**
  (app-spécifique) et n'a plus lieu d'être maintenant que la card mère est **homogène** (cf. 8.2) ; il
  devient une simple **option** de la barre de tri (§3bis), jamais le défaut.
- **Bug « card en bas de pile » = app-spécifique** (PAS dans le commun, confirmé 2026-06-29). Remède :
  **centraliser une insertion déterministe chronologique** dans la logique commune (en tête de file,
  sous la card « Nouveau ») → les apps qui l'adoptent perdent le bug. Le scroll-center reste un filet,
  pas le remède.
- **Bug header collant** : `scroll-margin-top` = hauteur du header sur les cards + `block:'nearest'`
  en nav → la card du haut n'est plus masquée.

### 8.2 Card mère = squelette des filles (brique commune `_batch_card.html`)
- La mère réutilise le **même squelette** que la card unitaire (briques `_card_progress.html` +
  `_card_state.html`) → **même forme** ligne/mosaïque automatiquement. Elle ne diffère que par :
  un **modificateur CSS `.is-batch`** (couleur), les **méta-infos du batch** et ses **actions propres**.
- **Tue la duplication** : le rendu de la card mère est aujourd'hui copié dans chaque template d'app
  → extraction unique dans `common/templates/common/_batch_card.html`.

### 8.3 Dépliage Solitaire « éventail » + animation (phasé)
- **P1** : mère `.is-batch` + dépliage propre (réutilise le collapse Solitaire existant de
  `wama-queue.js`, une pile ouverte à la fois). Faible risque, gain immédiat.
- **P2** : effet éventail — overlap `translateY` proportionnel à la **distance à la card sélectionnée**
  (la sélectionnée la moins chevauchée), animation **étagée** (stagger).
- **P3** : polish. **Durée de dépliage portée à ~0,35–0,45 s** avec easing (le collapse Bootstrap par
  défaut est trop rapide → on ne voit pas l'animation) + stagger des filles = sensation « Solitaire ».

### 8.5 PAS de card/zone de config-attente intermédiaire (« staging ») — décidé Q2, 2026-06-29
> Décision validée puis perdue une fois (cf. [[feedback-consignment-exhaustive]]) → consignée ici en entier.

- **Décision** : supprimer la card/zone de **config-attente intermédiaire** (le « staging » : un item ajouté
  attend dans une zone « à valider » avant d'être committé à la file).
- **Pourquoi** : doublon avec l'**inspecteur universel** (volet droit) + modale ; alourdit l'UI (la zone
  « à valider » s'empile sous la card d'entrée) sans valeur réelle. La valeur de guidage est déjà portée
  par l'inspecteur **métadonnée-driven** (WamaDetails) + des défauts sensés.
- **Comportement cible** : un fichier déposé/ajouté (ou un lot) devient **directement une/des card(s) de
  file en état BROUILLON (gris)** — pas de zone « à valider », pas d'étape « committer ».
- **Config** : via inspecteur (volet droit) / modale, comme toute card (par item ou par batch).
- **Lancement** : bouton **Lancer** de la card / **Démarrer tout** de la file. La fonction du staging
  « configurer N puis lancer tout » est **reprise sans perte** par batch-settings + start-all + inspecteur.
- **Feux tricolores** : gris=brouillon (configurable, bouton Lancer) · orange=en cours · vert=fini ·
  rouge=échec. **Pas d'état « config/staging » distinct.**
- **À l'ajout** : `focusCard` (scroll-center + pulse + sélection inspecteur), **PAS de modale bloquante**.
- **Supersede** : la note antérieure « card nouveau → devient orange pour config » (plus besoin).
- **Concrètement (Transcriber, ✅ fait le 2026-06-29 — `transcriber/views.py`,
  `transcriber/index.html` ; résidu : la clé `'staged': True` des réponses JSON d'upload,
  `views.py` — revérifié le 2026-12-26)** : retirer le sous-système **staging** — vues `stage_commit`/
  `stage_commit_all`/`stage_clear`/`stage_update_all` + URLs, `#stagingZone` + JS `stagePost`/`stageCommit`…,
  le flag `staged` (l'upload crée directement un **brouillon en file**). Vérifier que start-all / batch-settings
  / inspecteur couvrent l'usage « configurer N puis lancer ».

### 8.6 Card d'import homogène (DIFFÉRÉ — passe visuelle / globalisation, décidé 2026-06-29)
> Choix esthétique qui s'appliquera PARTOUT → à décider/implémenter **une seule fois** dans la brique
> commune `_new_item_card`, **après** la globalisation. Visuel → nécessite l'œil de Fabien + itération.

- **Problème** : la card d'import est aujourd'hui *différente* des autres cards ET *incorporée* dans la
  file → incohérent. À résoudre.
- **Décision (orientation)** : la rendre **card-like et la garder 1ʳᵉ card de la file** (pas au-dessus —
  remonter = surface séparée, contre `MODES_QUEUE_UX` « une seule surface = la file »).
- **Mécanique = accordéon (déjà prototypé Synthesizer)** : **replié** = card compacte « ＋ Nouvel
  élément » + modalité primaire, suit ligne/mosaïque (homogène) ; **déplié à la demande** (bouton
  d'élargissement) = toutes les modalités d'import (drop/URL/batch/Speak/texte) **avec de la place**.
- **Critique clé** : NE PAS miniaturiser les vrais champs de saisie (forme-sur-fonction, nuit à
  l'usage) → la clarté vit dans l'état **déplié** (divulgation progressive), pas dans le replié.
- **Détail lié** : si la card d'import est toujours 1ʳᵉ card, retirer la **répétition « File d'attente »**
  de l'en-tête (garder « File d'attente + nb » sur l'onglet). Polish.
- **Carte des zones de dépôt (anti-prolifération — migré de `CARD_CENTRIC_UI.md §4`)** :
  **1 source + 1 destination par app**, + la surface globale. Filemanager (arbre) = bibliothèque
  persistante = **source** (on glisse depuis) ; **card d'import (dans la file)** = **destination**
  unique par app (fichier de travail + référence) ; AI-assistant (accueil) = surface
  conversationnelle, concern distinct. La zone de dépôt du **volet droit est supprimée**
  (cohérent avec la décision 2026-07-25, cf. CONVENTIONS §19).

### 8.4 Lien Axe 3 (hors card, noté ici pour cohérence)
Prospection LLM → router un modèle vers une app existante (capacités vs `APP_CATALOG`) ou faire
**émerger** une app depuis un manifeste. Détail dans `PROJECT_STATUS.md §2`/`§18` et
`WAMA_APP_GENERATION_ROUTE.md` (horizon manifeste). **Phase B gatée** sur la maturité du runtime manifeste.

## 9. Couleurs par CATÉGORIE + homogénéisation des tuiles (consigné 2026-07-05 — §9.1 + surfaces 1 et 3 IMPLÉMENTÉS le jour même ; filemanager (§9.2-2) et tuiles (§9.3) différés)

> Proposition Fabien : code couleur par catégorie d'apps (APP_CATEGORIES) avec **dégradé/variation
> par app** dans la catégorie, appliqué aux icônes (menu, dossiers du filemanager, cards…).
> Décision : **on consigne d'abord, on discute avant d'implémenter**.

### 9.1 Cadre proposé (position Claude)
- **Identité ≠ état.** Le tricolore des cards (gris nouveau · orange en cours · vert fini · rouge
  échec) et les couleurs FONCTIONNELLES des boutons (▶ vert · ⧉ jaune · 🗑 rouge, §2) sont des codes
  d'ÉTAT/ACTION : la couleur d'identité (app/catégorie) ne doit JAMAIS entrer en concurrence avec
  eux. Zones sûres pour l'identité : icônes, liserés discrets (border-left de card), en-têtes de
  section, dossiers du filemanager. Zones interdites : barres de progression, badges de statut,
  boutons d'action.
- **Déclaratif et dérivé, pas 10 hex à la main** : déclarer UNE teinte de base par catégorie dans
  `APP_CATEGORIES` (`hue`), et DÉRIVER la couleur de chaque app par variation automatique
  (HSL : lightness/saturation étagées selon l'index dans la catégorie). `APP_CATALOG.color`
  devient alors un override optionnel. Zéro hardcode, évolutif (une 11ᵉ app hérite sa nuance).
- **Accessibilité/thème sombre** : variations sur la LUMINOSITÉ plutôt que la teinte pour rester
  distinguables (daltonisme) ; contraste ≥ 3:1 sur #212529 (feedback_text_contrast).
- Teintes candidates : Comprendre=cyan/bleu (analyse), Créer=violet/magenta (génération),
  Transformer=vert/teal (traitement), Données=ambre, Lab=orange, Transversal=gris-bleu.

### 9.2 Surfaces d'application (ordre suggéré si validé)
1. ✅ Icônes du menu Applications + page d'accueil + /apps/ — via la dérivation au chargement du registre (`_assign_derived_colors`), tous les consommateurs de `spec.color` héritent sans changement.
2. Dossiers d'apps du filemanager (tri par catégorie + icône teintée — PAS de changement disque,
   décision 2026-07-05 : l'arborescence physique est un contrat, la catégorie est de la présentation).
3. ✅ Liseré gauche des cards de travail — `--wama-app-color` posée par base.html (app courante via le catalogue), règle `.wama-card` dans wama-inspector.css.
4. ✅ *2026-11-09* — les TYPES DE MODÈLES (badge de la gestion des modèles, scène 3D des modèles) :
   même règle pour une famille sans catégorie, une teinte par membre dans l'ordre déclaré
   (`theme_generator.identity_colours`, détail `WAMA_SCENES_3D.md`). Ils étaient la dernière
   identité à onze couleurs écrites à la main.

### 9.3 Homogénéisation des « tuiles » (cards accueil / app manager / model manager / cards de travail)
Consigné : unifier l'apparence de TOUTES les surfaces en carte (fond, bordure, radius, hover,
densité) via des **tokens CSS communs** (`.wama-tile` ou variables `--wama-card-*` dans un CSS
global) — chaque surface les adopte sans se faire imposer sa structure interne. À traiter dans la
continuité de la brique card commune (le formalisme de CE document) ; **différé** tant que le
schéma-driven des apps n'est pas fini (priorité Fabien : fonctionnel d'abord, passe UI ensuite).
🔄 *2026-10-17* : les tokens existent — `common/css/wama-theme.css`, chantier des thèmes
(`ROADMAP §28`) — et la card de travail (`wama-card-v3.css`) est la première à les lire : plus
aucune couleur écrite en dur, libellés remontés à 6:1 (`--wama-text-label`). Les autres tuiles
(accueil, app manager, model manager) restent à porter.
> Bibliothèques externes pour cette passe (21st.dev écarté : React/Tailwind ; thèmes Bootstrap,
> web components) : verdict et voies alignées consignés dans `ROADMAP.md §Études / veille`
> (2026-09-07, rien d'engagé).

---

## 10. Card UNIVERSELLE v2 « synthétique » — chips + barre pleine largeur (proposé 2026-07-06, pilote = READER)

> Demande Fabien : les cards des apps non portées (reader, converter, anonymizer) ont un style
> plus ÉPURÉ (tags/chips, barre individuelle pleine largeur) qui sera PERDU à l'uniformisation si
> on ne le consigne pas ; proposer LA meilleure version en s'inspirant aussi des meilleures UI/UX
> équivalentes ; **tester dans Reader avant de porter dans la brique commune** ; garantir
> l'universalité (inspecter les capacités de toutes les apps). Non prioritaire sur le portage —
> on avance les deux ensemble (Reader = pilote port + design).

### 10.1 CONSIGNATION — les « petites différences » à CONSERVER (relevé du 2026-07-06)

| Différence | Où | Pourquoi la garder |
|---|---|---|
| **Chips/tags méta inline** (`.job-chip` : statut, moteur, mode, « X pages », préréglage) | converter `_job_card.html`, reader `_item_card.html` | 5 infos scannables en 1 ligne là où la grille T/D/C consomme 2 colonnes de petites lignes ; la couleur/bordure du chip porte du sens |
| **Chip « format cible → .mp3 »** | converter | déclare la SORTIE ATTENDUE avant traitement — info-forte qui manque aux cards portées (le « vers quoi » du flux entrée→sortie) |
| **Barre de progression PLEINE LARGEUR sous la ligne d'en-tête** | converter, reader | déjà la DOCTRINE (§1 !) — jamais appliquée aux ports T/D/C qui l'ont confinée dans une colonne `col-md-2` ; pleine largeur = lisibilité + geste visuel du flux |
| **Ligne unique flex** (icône + nom + chips + état + actions), PAS de grille `col-md-*` | converter, reader | densité : ~48 px de haut en concis vs ~90 px pour la grille ; c'est la géométrie « pile » du §4 |
| **Erreur inline compacte** (1 ligne rouge repliée sous la card) | reader | vs alert pleine boîte ; cohérent avec « la barre se transforme » |
| **Miniature du média en tête de ligne** (vignette cliquable) | anonymizer (JS legacy), converter (icône type) | pour les apps à sortie visuelle (imager/enhancer/anonymizer/avatarizer), la vignette EST l'aperçu concis |

### 10.2 Inspirations externes retenues (apps équivalentes, patterns éprouvés)

- **Vercel/Netlify (deployments)** : ligne unique, POINT de statut coloré + libellé court, durée
  relative (« il y a 2 min »), actions révélées au survol → notre tricolore existe déjà, on adopte
  le point coloré compact en concis (le badge plein reste en étendu).
- **GitHub Actions (runs)** : icône de statut animée pendant RUN, titre + chips contexte, durée à
  droite, ligne EXTENSIBLE → conforte nos 2 états concis/étendu (§1) et la nav clavier.
- **Linear (issues)** : chips à icône, densité, sélection = bordure discrète (pas de fond criard)
  → guide le style des chips et de l'état sélectionné (sync inspecteur).
- **Transmission/downloads managers** : barre pleine largeur fine SOUS le titre, % + débit + ETA
  dans la même ligne fine → notre WamaEta s'y insère tel quel.

### 10.3 SPEC card v2 (état CONCIS) — universelle, métadonnée-driven

```
┌───────────────────────────────────────────────────────────────────────────┐
│ [vignette|icône] Nom-ou-extrait-prompt      ⌄chips⌄        ● état  ⚙▶⬇⧉🗑 │  ligne 1 (flex, ~44px)
│    #id · il y a 12 min   [moteur][langue][option…][→ format]  ~2 min      │  chips + ETA (même ligne si place)
│ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░ 62 %                                     │  ligne 2 : barre PLEINE LARGEUR (se transforme, jamais absente)
│ « Aperçu de la sortie sur une ligne… »                        [♪ player]  │  ligne 3 : aperçu sortie SYSTÉMATIQUE (polymorphe)
└───────────────────────────────────────────────────────────────────────────┘
```

1. **Ligne 1 — identité + chips + état + actions** (flex, une seule ligne, wrap toléré en étroit) :
   - *Identité* : vignette (sortie/entrée visuelle) OU icône type média OU 💬 extrait de prompt
     (apps à entrée texte : composer/imager/synthesizer) ; sous-ligne `#id · date relative`.
   - *Chips méta* : **GÉNÉRÉS depuis params.py/PARAMS_JSON + capabilities — jamais écrits à la
     main par app** (règle metadata-driven). Un champ marqué `chip=True` dans le schéma produit
     son chip (valeur courte, icône du schéma). Chip spécial « → {format cible} » si
     export_binding='early'. Max ~4 chips en concis + chip « +N » qui déplie.
   - *État* : POINT coloré (tricolore §8/9 : gris/orange pulsé/vert/rouge) + libellé court ;
     ETA `wama-eta` à côté pendant RUN ; durée totale une fois fini.
   - *Actions* : ordre conventionnel ⚙ ▶(cycle) ⬇ ⧉ 🗑 inchangé (§2), compactes.
2. **Ligne 2 — barre PLEINE LARGEUR** (`wama-progress-track/fill` existants) : enfin conforme à la
   doctrine §1. Se TRANSFORME : pleine verte persistante en SUCCESS, rouge en FAILURE.
3. **Ligne 3 — aperçu sortie systématique, POLYMORPHE selon output_types** (universalité) :
   - texte (transcriber/describer/reader) : 1 ligne tronquée, clic = étendu ;
   - audio (composer/synthesizer) : mini-player waveform (brique existante) ;
   - image/vidéo (imager/enhancer/anonymizer/avatarizer/converter) : vignette (déjà en tête de
     ligne → la ligne 3 peut alors porter le nom de fichier de sortie/poids) ;
   - fichier (converter) : nom + poids + format.
4. **État ÉTENDU** (clic/Entrée) : inchangé — sections chronologiques Entrée→Réglages→Sortie→État
   →Actions (§1) ; les chips se déplient en liste complète des réglages.
5. **Invariants conservés** : partial serveur + card_html + update en place (§3), data-status +
   data-action, 2 états, tricolore, mosaïque = géométrie (§4), Solitaire batchs (§3ter), couleurs
   de catégorie + liseré d'app (§9), nav clavier. **AUCUNE information supprimée** : tout ce que
   la grille montrait passe en chips (concis) ou en étendu.

### 10.4 Universalité — le mapping par app vit dans les DÉCLARATIONS

> **Table supprimée le 2026-08-27** (même remède que §5 : une table par app recopie ce que le
> code déclare, et dérive). Le contenu de card par app se lit à la source : **chips** =
> `params.py` de l'app (`chip=True`, `section=`) rendus par `_card_chips.html` ; **identité et
> aperçu** = le partial `_<item>_card.html` de l'app + le mécanisme de préview unifiée (n°30,
> placeholder `data-card-preview`). Le principe qui reste vrai : chaque app exprime identité /
> réglages / sortie avec SES types (texte, vignette, player), dans la MÊME anatomie.

### 10.5 Plan (Reader = pilote)

1. Port Reader sur les briques (recette T/D/C) **avec la card v2 directement** (`reader/_item_card.html`
   réécrit au format v2 ; brique CSS `.wama-chip` + helper chips-depuis-schéma dans common dès le
   pilote, consommés par reader seul d'abord).
2. Validation navigateur Fabien sur Reader (esthétique = SA décision, cf. « apparence non figée »).
3. Si validé : remonter le layout v2 dans le formalisme (adapter `_batch_card.html` au même style,
   puis migrer T/D/C — mécanique, les données sont déjà serveur+schéma).

### 10.6 Divergences relevées pendant le pilote (à trancher à la passe UI unique)

Ces points sont **de l'apparence** (question UI 2) → NE PAS les régler app par app, ils se
tranchent une fois sur les briques communes et se propagent. Consignés au fil du pilote Reader :

- **Fond de card = décision COMMUNE, pas par app.** Aujourd'hui chaque app pose son fond dans son
  propre CSS (`composer/index.css:.generation-card{background:#1e2124}`, transcriber/describer/reader
  ailleurs) → rendus incohérents, dont un **fond quasi transparent** (contour seul) qui rend la file
  peu lisible et les **boutons discrets (hover à peine visible)**. Cible : porter le fond sur la
  classe commune `.wama-card` (wama-inspector.css) avec une **opacité choisie pour le contraste des
  boutons** ; retirer les fonds par app. (Signalé Fabien 2026-07-07.)
- **~~Temps de traitement affiché seulement par transcriber~~ ✅ **RÉSOLU pour les 5 apps portées**
  `ProcessingTimeMixin` (`wama/common/models.py`) : ✅ **10/10** (re-mesuré 2026-08-27 — les 6
  classes des 5 apps restantes de l'audit du 07/11 le portent : `Enhancement`+`AudioEnhancement`,
  `VoiceSynthesis`, `Media`, `ImageGeneration`, `AvatarJob`), affichage via
  `_processing_time.html`/`_card_progress.html` ; critère vivant = `processing_time` dans `/apps/`.

---

## 11. Card v3 « sections × chips » — décisions de maquette (2026-08-01, itérations Fabien×Claude)

> ⚠️ **La maquette est un OUTIL DE RÉFLEXION, PAS du code à porter.** Elle n'est pas
> représentative du fonctionnement réel (repli des lots inactif, dimensions/boutons simulés,
> icônes emoji, données factices). Ce qui se transfère : les DÉCISIONS de ce §11, les pistes de
> grille, les couleurs relevées du réel, l'anatomie des 5 sections, les comportements décrits.
> L'implémentation part des briques EXISTANTES (_batch_card, card_chips, _cycle_button,
> _card_progress, preview_utils, wama-queue…) — traduire, jamais recopier la maquette.
> Maquette de référence : [docs/card_designs/card_v3.5_maquette.html](../../card_designs/card_v3.5_maquette.html) — archivée dans le dépôt le 2026-08-21 (v3.5 ; les arbitrages du 2026-08-01 y sont intégrés). ⚠ v3.4 : l exemple de card en ÉCHEC (barre figée) manque encore dans la maquette — à ajouter. Fusion
> v1 Transcriber (sections nommées) × v2 chips (compacité). RIEN de nouveau côté mécanismes :
> déclaratif → briques → UI. Pilote de portage : **SYNTHESIZER** (décision 2026-08-01 —
> pas le Transcriber), puis composer.

### Décisions ACTÉES
- **Grille à pistes alignées** — ⚠ depuis le 2026-08-23, les pistes sont **MESURÉES par
  `wama-card-v3.js` et PROPRES à chaque app** (recalculées quand le contenu change) ; les valeurs
  CSS (232px · 1fr · 1,15fr · 118px · 186px) ne sont que des **replis avant le premier passage du
  JS** — les lire comme des largeurs est un piège vécu (`wama-card-v3.css:158-166`). Les 5 sections
  (Entrée · Réglages · Sortie · État · Actions) s'alignent verticalement dans la pile.
  Micro-étiquettes 0,55rem uppercase par section.
- **Entrée sur sous-lignes** : nom → propriétés réelles du média (mp3 · 44,1 kHz · stéréo ·
  durée) → #id · date. Miniature 48px pour les apps à entrée visuelle.
- **Section SORTIE temporelle** : chips « blueprint » (pointillés, ~estimations, dérivées des
  réglages + ETA apprise) AVANT → étape live + % PENDANT → chips solides (propriétés réelles,
  détail par étape façon Transcriber : « 8 742 mots · 3 locuteurs · cohérence 85/100 ») APRÈS ;
  l'erreur remplace la sortie au même endroit en échec. Chips = brique card_chips, attribut
  `section=` (input/settings/output) sur les Param `chip=True` — ✅ **livré** (converter/reader,
  `_card_chips.html`) ; reste le hook `predicted_output()` par app (prototype reader).
  ✅ *(2026-10-29, décision de Fabien)* **Pastille de REMARQUE** (variante `warning`, à côté des
  chips solides) : ce qu'un process a SIGNALÉ de son résultat — premier cas, « Lecture coupée »
  du reader, quand le moteur d'OCR tournait en boucle et que seule la première lecture est
  gardée (la coupe peut se tromper : la pastille dit de vérifier). Chaîne : la glu rend
  `notices` (contrat du squelette) → `output_summary['notices']` de sa ligne d'exécution →
  `process_pipeline.decorate` pose `notice_chips` (lignes réussies seules, lues avec la page) →
  le gabarit les inclut après la sortie. Une app qui veut dire autre chose de son résultat rend
  une remarque ; elle n'écrit ni champ ni pastille.
  ✅ *(2026-11-19, Fabien : « visualiser directement sur les cards les classes des objets
  détectés »)* **Ce qu'une étape de DÉTECTION a trouvé**, écrit à côté d'elle dans la bande des
  étapes (`_card_process_step.html`, `p.found`) : les trois libellés les plus nombreux, la liste
  entière au survol (« face 12 · plate 3 »). Calculé au COMMUN, pour toute étape dont la sortie
  DÉCLARÉE est un document `detections` (`task_skeleton._line_summary` →
  `process_runs.found_by_label` → `output_summary['found']`) : le nom d'une classe comme le concept
  d'une description, en OBJETS sur une vidéo (un visage suivi compte une fois,
  `detections.objects_by_label`). Aucune ligne d'app ; les lignes existantes ont été complétées une
  fois le 2026-11-19. Les classes s'y disent en
  français (`class_label`, 2026-12-03). ⏳ `classes2blur` est entré au schéma le 2026-12-03 ; le chip des
  classes DEMANDÉES reste écrit dans la vue (`_decorate_card`), parce qu'un chip du schéma ne suit pas
  la condition de son réglage (`show_if` : le mode Classes) — à porter avec cette règle.
- **Zone de PREVIEW PERMANENTE** (jamais retirée) : récapitulatif de sortie dès l'ajout (fond
  légèrement distinct, ex. « Transcription (texte) + diarisation · formats après traitement :
  TXT · SRT · PDF · DOCX ») → PENDANT : préviz de process si disponible → APRÈS : préviz réelle.
  **Orientation : réutiliser le système de faces de l'inspecteur** (`preview_utils`
  entrée / pendant `?side=during` / sortie, clic pour switcher) — un seul système de preview,
  la card en devient un consommateur compact. Étude des meilleures préviz par app = 2e temps.
  ✅ **Réalisé le 2026-11-18** (Fabien : « la preview est censée afficher entrée / during (selon
  le modèle) / sortie / etc. selon les sous-process que porte la card. À partir du moment où on
  a une entrée, on devrait avoir accès à la preview ») : chaque card — les dix réelles et la
  card générée — inclut UN hôte commun (`common/_card_preview.html`), monté par l'AFFICHEUR DE
  FACES du volet et de l'échange de l'assistant (`WamaMediaPreview.mountCardFaces`) : l'Entrée
  dès l'ajout (le récapitulatif de sortie écrit à la main disparaît : l'entrée réelle le
  remplace), la face Pendant suivie, la Sortie, et les onglets des faces (Entrée, process,
  Pendant, Comparer, Sortie) quand il y en a plusieurs. Les cards réelles ne posaient l'hôte
  qu'une fois la sortie produite. Gardes : `tests_card_pending_face` (gabarits et générateur),
  `tests_cap_from_js` (afficheur de la card, en V8), geste nocturne `common.preview_during`.
- **Barre de progression : VERTE (dégradé reader) sur tout le cycle** (décision Fabien —
  « trop de couleurs » sinon ; l'état est déjà porté par liseré + point + badge). Réversible.
- **ÉCHEC : la barre reste FIGÉE au % atteint** (comportement observé sur les batchs actuels,
  jugé PRÉCIEUX : on voit où le process est mort). Ne jamais vider/compléter la barre en échec.
- **Boutons : slot d'actions SPÉCIFIQUES d'app** entre ▶ et ⬇ (ex. ✏️ correction Transcriber).
  ⚠ Les actions doivent TENIR dans leur piste (wrap autorisé, jamais de débordement).
- **PILE (jeu de cartes) = MODIFICATEUR orthogonal, PAS un 3e mode** : un sélecteur on/off qui
  s'applique à la file ET à la mosaïque — compression progressive selon la distance au focus
  (46px → 28px → lamelles — *depuis le 2026-12-10 une part de la hauteur de chaque card, §11.5*),
  navigation clic + flèches (WamaQueue.focusCard). En mosaïque :
  atténuation/scale plutôt que reflow (éviter les sauts de grille).
  **La card d'entrée n'est JAMAIS compressée par la pile** (sinon remonter toute la pile pour
  ajouter).
- ~~**Mosaïque : le lot ne déforme pas la grille** (PAS de bande pleine largeur — rejetée)~~
  *(remplacé le 2026-12-08 par la bande qui défile, §4 ; RÉTABLI le 2026-12-10, avec la ligne de
  continuité au-dessus des filles, §4)* :
  mère = tuile normale, filles À LA SUITE dans le flux (liseré haut pointillé + fond #1e2124),
  cards hors lot ensuite sans marqueur.

### Points OUVERTS
- **TRANCHÉ 2026-08-01 (v3.5)** : famille de lot = CYAN du réel ( :
  fond #0d1a1a, bordure #0dcaf0) — mère bord cyan, filles fond teinté + liaison cyan (rail en
  ligne / liseré haut en mosaïque), survol-famille en trait PLEIN cyan (pointillés réservés à la
  card d'entrée). **Pile × mosaïque : OUVERT** (v3.4 atténuation/scale REJETÉE — à re-imaginer ;
  la pile ne s'applique qu'à la file pour l'instant).
- ~~**Raccord mère↔filles en mosaïque insuffisant** (surtout mère en bout de ligne). Pistes :
  survol/sélection de la mère → surbrillance des filles (cohérent « une pile ouverte à la
  fois ») ; chip 📦 lot-#id sur les filles ; couleur d'identité par lot (⚠ collision avec les
  codes d'état — prudence).~~ *Réglé le 2026-12-10 pour un lot PLAT : la ligne de continuité (§4,
  « Le LOT en mosaïque, DANS LA CONTINUITÉ »). Constat corrigé le 2026-12-23 : ce point resté
  ouvert a fait dire à tort que l'imbrication disparaît en mosaïque.*
  ✅ *(relevé du 2026-12-26 : livré le 24/12 (`166a2af3d`, `932220aa2`, entrer dans un lot au-delà de
  deux étages) ; les restes sont dits plus bas.)* **Reste mesuré le 2026-12-23 : la PROFONDEUR.** En
  ligne, un lot rangé sous une card
  (`.wama-derived`, `common/_queue_entry.html` l.104) est indenté par un liseret gauche, cumulatif
  à chaque niveau. En mosaïque, `.wama-queue-grid .wama-derived { display: contents; }`
  (`wama-inspector.css` l.48) efface ce liseret : chaque lot garde sa ligne de continuité, toutes
  au même niveau et de même couleur — ni la profondeur (lot rangé sous une fille d'un lot) ni le
  lien source → mère du lot rangé ne se dessinent. Ni `mosaic_lot_checks` (le premier lot ouvert
  seul) ni `ui_smoke_family` (affichage en ligne seul) ne le jouent. Soumis au concile le
  2026-12-23 ; décision de Fabien attendue.
  **Avis du concile du 2026-12-23** (six chapeaux, compte de Fabien ; quatre avis Albert/ILaaS et un
  local, arbitre ILaaS qwen-3.8-27b ; dossier commun aux quatre chantiers, Q1-Q3 consignées à
  `WAMA_QUALITE §10.12.1`) — la question où les avis divergent le plus : un numéro de lot (vert),
  décalage et couleur par niveau (blanc), couleur ou épaisseur et vue centrée (rouge), une petite
  marque en pseudo-élément (noir). L'arbitre retient le chapeau jaune : le niveau porté PAR la
  ligne de continuité (couleur ou épaisseur, sans boîte de plus — le DOM garde l'imbrication, un
  sélecteur la lit même sous `display: contents`), le lien source → mère du lot rangé (l'ajout jugé
  le plus utile), et une vue centrée avec fil d'Ariane au-delà de 2 niveaux (le blanc disait 3) ;
  tests : `mosaic_lot_checks` sur TOUS les lots ouverts, un scénario mosaïque des familles
  imbriquées qui vérifie le marqueur de niveau. ✅ *(relevé du 2026-12-26 : rendue le 23/12, construite
  le 24/12 (`166a2af3d`).)* Décision de Fabien attendue.
  **Card unique, même concile** : En-tête/Corps/Pied et les quatre densités (quatre états de repli
  d'UNE card, pas quatre gabarits) soutenus par quatre chapeaux ; le vert proposait de retirer le
  pied (le lot est une relation entre cards, pas une zone). Repli de la card et réduction de bande :
  DISTINCTS, à l'unanimité, avec une règle de précédence — l'agencement peut replier l'affichage,
  jamais effacer l'état choisi. Ordre : l'arbitre met les maquettes avant les briques (le blanc et le
  noir, les briques d'abord) ; l'ordre déjà fixé par Fabien à la session des briques (les trois
  préalables, le volet comme cible de dépôt, 4.3-4.5, puis la refonte en session dédiée) n'empêche
  pas des maquettes statiques en parallèle. Manque : la persistance de l'état de repli (par card ou
  par page) et le périmètre du Compact une ligne (file du volet seule ?). Classeur qui range / lot
  qui traite : le partage tient pour tous les chapeaux (une card dans un seul lot, le classeur en
  appartenance multiple, sans réglages ni étapes) — à traiter en dernier, comme Fabien l'a voulu.
  🧭 **La forme de la card unique, telle que Fabien l'a décrite le 2026-12-23** (13:20, avant le
  concile ; retrouvée le 2026-12-28 dans l'échange, elle n'était écrite ici que par ses trois noms) :
  - *« En-tête = zone haute à sections ; Corps = pipeline + briques empilées à onglets ; Pied = zone
    de lot »*. Le pied reçoit la card mère du lot, FONDUE dans la card source : *« n'avoir qu'une card
    qui s'adapterait, y compris la card d'entrée »*.
  - **En-tête** : les sections Entrée, Réglages, Sortie, État, Actions ; un bouton sur la card la passe
    d'une ligne (Compact) à la zone normale (Réduit).
  - **Corps** : le pipeline, puis les onglets **« Éléments d'entrée | Prévisualisation »**, chacun
    repliable. Le premier porte la card d'entrée actuelle (ajouter, retirer, remplacer les fichiers).
    Pas d'onglet Réglages : la modale ⚙ reste (précision du même jour, 16:35).
  - **Card d'entrée** = la même card en attente de fichiers : l'entrée sur toute la largeur, les autres
    sections réduites à leur titre en bande verticale, aucune zone basse ; toujours première, toujours
    visible en pile. Ses fichiers posés, elle devient « prête » et reprend la forme courante ; un clic ou
    un dépôt rouvre la zone d'entrée.
  - **Densités** = replis de cette card : Détaillé, Affiné (prévisualisation repliée), Réduit (tout
    replié, pipeline compris), Compact (une ligne) — ✅ construites, §11.6ter.
  - Contraintes du pied (session Data Analyzer, même jour) : garder l'identité du lot ; lire si ▶ et ⚙
    visent la card ou le lot ; une fille s'affiche sans sa source ; un lot sans source a la même forme.
  - ✅ **DÉCIDÉ par Fabien le 2026-12-29**, sur la proposition complète des trois points ci-dessous : *« Ok pour
    l'ensemble et cet ordre, ça m'a l'air très bien y compris la chaîne studio. […] on fait ça proprement et en
    profondeur sans rien casser, ne rien perdre, ne rien oublier, ne pas introduire de régression et pouvoir
    revenir en arrière si besoin en cas de problème (via git bien sûr). »* **Ordre** : (1) la chaîne sur la source, le pied du
    lot, l'amont et l'aval sur chaque card ; (2) les fichiers de la card ; (3) la piste ajoutée et sa refusion ; (4) la
    transformation des anciens lots « même fichier », chacun après son accord. ✅ (1) construit, gardé et joué dans un
    navigateur (`<app>.lot_on_source`, `<app>.family_gestures`) ; ✅ (2) construit, gardé et joué (`<app>.card_inputs`) ;
    ✅ (3) construite, gardée et jouée (`composer.stem_mixer`) ; ✅ (4) l'outil est écrit (`WAMA_QUALITE §10.12`, marche 3) :
    2 lots sur 53 sont prêts, chacun attend l'accord de Fabien.
  - ✅ **(2) construit le 2026-12-31 — les fichiers d'une card, dans la card** :
    - *Onglets* : « Éléments d'entrée » et « Prévisualisation » partagent une place (`.wcv3-view`, `_card_preview.html`). Ce
      sont deux parts de la card (`surfaces.py`, `card_layout.CARD_TABS`) : un agencement peut les séparer, l'un sous l'autre ou
      côte à côte ; un agencement d'avant garde ses fichiers avec son aperçu.
    - *Revoir* : un fichier, en grand ; plusieurs, une vignette et un nom chacun, agrandie au survol ou au clavier, la
      visionneuse au clic (`wama-input-slots.js::showFiles`). La zone de port est la même brique que dans la card d'entrée
      (`_port_pane.html`).
    - *Changer* : rien ne part avant « Mettre à jour » (« Ajouter » sur une card vide ; « … et relancer », « … et lancer »). Deux
      fichiers à une card d'un seul ne changent rien : elle le dit et offre « En faire de nouvelles cards », posées dans la
      première card de la file. Une adresse se télécharge en arrière-plan (`common.fetch_card_input`), la card garde son
      fichier jusque-là et la personne est prévenue. Card en cours : grisé, avec la raison.
    - *Effet* (`services/card_inputs.py`, route `common:api_card_inputs`, outils `get_item_files` et `change_item_files`) :
      les étapes qui lisent ce fichier se périment, le résultat reste lisible ; versions activées, il est gardé AVANT, avec
      le fichier qui l'a produit (la relance ne le réécrit pas avec le neuf) ; les faits du fichier se relisent, les
      variations et extraits suivent, l'ancien fichier est libéré. Un fichier d'une autre nature que le lot est refusé.
    - *Remplacer la SOURCE — la règle, pour toute app* (décision de Fabien, 2026-12-31 : *« le remplacement de la source doit
      périmer les sous-process et retirer les fichiers intermédiaires en les conservant bien pour les autres versions ou anciennes
      cards avant duplication »*) :
      · le geste ne crée pas de version et n'en propose pas ; versions activées, le résultat présent est gardé AVANT ;
      · ce que les étapes avaient tiré de l'ancien fichier (audio préparé, détections, partition extraite) quitte la card
        (`AppPipeline.release_intermediates`, lu des `outputs` déclarés) ; le résultat reste lisible, périmé ;
      · ce qui DÉCRIVAIT l'ancien fichier se détache et se dit : la référence de mesure, un résultat apporté
        (`result_evaluation.release_truths`), les réglages posés dans le temps (l'historique sait les rendre) ;
      · tout est libéré, rien n'est effacé ; la card dont on a fait un double garde tout, une version gardée tient son fichier
        source et sa référence (`revisions.hold_sources`) ;
      · une version faite d'un autre fichier se mesure contre SA référence ; la reprendre rend aussi son fichier, et la fenêtre
        d'accord le dit ;
      · tant que le résultat n'a pas été refait, `revisions.results_of_another_file` le dit de l'ancien fichier, même corrigé.
        Refait = une étape REQUISE a rendu depuis et aucune ne reste périmée d'avant (`AppPipeline.made_again`) ; un résumé
        en attente n'y change rien. Jusque-là, ce résultat ne se mesure pas contre la référence du fichier neuf, ne se compare
        pas à ceux du fichier neuf et n'entre pas dans une fusion (`result_evaluation._of_another_file`,
        `batch_plan.fusion_members`) ;
      Pour essayer un autre fichier avec les mêmes réglages sans toucher à la card : la dupliquer d'abord, l'onglet le rappelle.
    - *Card née d'une autre* : le fichier de sa source, à revoir, avec un lien.
    - *Lot sans source* (`services/lot_inputs.py`, route `common:api_lot_inputs`) : un bouton « Éléments d'entrée » sous la
      card mère, un fichier par card. En ajouter fait une card par le dépôt de l'app, qui entre dans le lot et prend les réglages
      que toutes ses sœurs partagent ; d'une autre nature, elle reste à côté et c'est dit. En retirer supprime sa card, après
      accord ; jamais une card en cours, ni la dernière. Un lot reçu se regarde seulement. L'assistant ajoute par la même
      route (`add_file_to_batch`) et retire par `delete_item`, qui demande l'accord.
  - ✅ **(1) construit le 2026-12-29** :
    - *Chaîne* : `AppPipeline.lot_steps` rend sur la source les étapes que ses variations jouent, encadrées, à leur place
      (« sur le lot, 2 cards sur 3 ») ; leur ▶ les relance sur les cards actives, la ⚙ de la source les règle. Une card
      du lot replie en pastilles « 1 en amont », « 3 en aval », avec un lien vers la source.
    - *Pied* : `_batch_foot.html`, dit par `batch_identity.foot_of` (nom des cards — `DerivedCardMixin.PART_NOUNS`, « pistes »
      au Composer —, ce qui varie ou la conclusion de l'évaluation, compte des cards ACTIVES), tenu à jour sans recharger
      par `queue-actions.js::syncFoot`, posé sous sa card par `wama-queue-depth.js::placeFeet`. Replié il ne montre que ▶ ;
      ses autres gestes viennent avec ses cards. En Compact, un repère « 2/3 » sur la ligne de la card.
    - *Lot sans source* (S1) : `_batch_card.html` rend les cinq sections de toute card ; densités, colonnes et agencement
      choisi (`utils/card_layout`) s'y appliquent. `wama_actions.lot_state` dit son état.
    - *Limites, connues* : une étape ajoutée au pipeline d'une source, sa coupe et ses pistes de réglage changées ensuite
      n'atteignent pas ses variations ; un amont commun périmé est rejoué par chaque variation ; sur une card de moins de
      430 px, les pastilles d'amont et d'aval n'apparaissent qu'une fois la bande dépliée.
    - *Relu à neuf le même soir, douze écarts, onze corrigés* : le cadre de la source ne compte que ses VARIATIONS, celles que le
      serveur nomme (`data-lot-cards`) — un extrait vit dans le même lot, ⧉ en fait un second — et son ▶ les relance toutes
      (`?of=<card>`) ; « aucune card active » se dit ; ce qui varie est repéré sur les étapes ; le pied dit « en cours » et
      « en échec » des cards actives, et sa conclusion ne juge qu'elles ; reprendre une version repose ses réglages sur les
      variations. *Trouvé en rejouant les gestes* : « Organiser les cards » prend une card de la file, jamais une card mère (elle
      n'a pas d'aperçu à placer) ; dépliées, les étapes de l'aval passent à la ligne dans la card (elles la débordaient) et ne se
      disent plus « sans objet » : la source les joue.
    - ⏳ *Non corrigé* : au-delà de TROIS lots sous une même source (il faut dupliquer le lot plusieurs fois), le bord et le
      Compact du quatrième pied ne suivent plus (sélecteurs de voisins, `wama-queue-depth.css`) ; la conclusion d'un pied et
      les noms de ses cards sont ceux du dernier rendu de la page ; une variation seule, sans lot, ne rafraîchit pas sa source ;
      le mot « Extrait » est ôté d'un titre par son texte (`batch_identity.py`), pas par une déclaration ; une étape unique
      n'a pas de bande, donc pas de cadre : le lot se lance alors par son pied ; un lot qui MÊLE variations et extraits garde ses
      étapes dans son pied ouvert (les extraits n'ont qu'elles), avec un ▶ sur tout le lot ; une card reçue dit le compte de
       toutes ses variations, même de celles qu'on ne lui a pas partagées (leur nombre et leur numéro, jamais leur nom ni
      leur contenu) ; à qui collabore sur la SEULE source, ses variations rangées ailleurs n'étant pas partagées, le ▶ du cadre
      s'offre et le serveur le refuse en disant pourquoi ; un geste de lot passe par `/common/api/…`, qu'aucun droit d'APP ne
      juge (seulement celui de la card), alors que l'outil de l'assistant vérifie aussi l'app — antérieur à ce chantier.
    - ✅ **L'évaluation et l'accord entre moteurs ne jugent que les cards ACTIVES** (2026-12-31, relecture à neuf), pour tout
      lot, rangé sous sa source ou non, sur la page, dans l'état lu par l'assistant et à la référence du lot : une règle,
      `batch_common.lot_measures`. Le pied dit la meilleure variante au taux que l'évaluation met en tête (« parole claire »
      compris), jamais à un taux choisi par lui.
  - 🧭 **La chaîne au format du Studio tient sur UNE ligne** (Fabien, 2026-12-29 : *« le format studio devra aussi
    permettre de faire tenir tout le pipeline sur une seule ligne sans retour à la ligne. On avait déjà discuté de ça
    et c'est consigné et décidé quelque part […] A voir s'il y a des choses à redéfinir avec la nouvelle forme »*).
    **Retrouvé** : décidé le 2026-12-10 (en tête de ce document, « Une seule ligne, toujours » : pastille et
    abréviation, défilement, étape en cours, en échec ou périmée entière, clic pour déplier), ✅ livré le 24/12 pour la
    BANDE ; le dessin « Studio » est un second affichage de la même brique (`WAMA_VOLETS`, 2026-12-14), ⏳ non construit : la
    même règle y vaudra. **À redéfinir avec la nouvelle forme, au moment de ce dessin** : (a) un cadre de lot se réduit
    d'un bloc, en un seul nœud « sur le lot, 2 cards sur 3 », jamais coupé au milieu ; (b) les bouts « n en amont » et « n
    en aval » sont déjà des nœuds repliés, les derniers à se réduire ; (c) les branches (deux étapes au même rang)
    s'empilent dans la hauteur d'un nœud, sans ajouter de ligne ; (d) défiler ou tout réduire pour tenir : la bande
    défile, le Studio sait adapter son zoom — à choisir sur maquette.
  - ✅ `decision:card-pied-de-lot` — décidé le 2026-12-29 (ci-dessus) : ce que le pied montre et où (ligne
    d'évaluation, meilleure version, actions du lot) ; la forme d'un lot SANS source. *(Le repli gardé par
    card ou par page n'est plus une question : par page, le temps de la session du navigateur, §11.6ter.)*
    - **Maquettes** (2026-12-29, feuilles de style réelles de WAMA) :
      `docs/card_designs/card_unique_pied_de_lot_maquette.html`. Pied A, en colonnes (tout se lit, lot fermé) ;
      pied B, une ligne (ce qui varie, ou la conclusion de l'évaluation ; le compte ; « Voir les N cards » ; ▶) qui
      s'ouvre sur les étapes, l'évaluation entière et les autres gestes ; une ligne par lot quand la card en porte
      plusieurs. Partout, les gestes du LOT sont dans une capsule à sa couleur, ceux de la card jamais. Lot sans
      source : S1, une card entière dont l'en-tête parle du lot ; S2, le pied seul.
    - **Mesuré** (base réelle ; ⚠ recompté le 2026-12-29 au soir : le premier relevé gardait le compte de SERVICE
      `wama_evaluation`, qui porte 554 des 602 transcriptions, d'où « 35 lots sur 36 »). Chez les personnes, toutes
      apps : 51 lots de plusieurs cards, 6 avec leur source (pistes du Composer), 20 de même fichier sans source (7 au
      Transcriber, 5 cards au plus), 18 de fichiers différents, 7 sans fichier. Hauteur, lot fermé, 1180 px : aujourd'hui 337 (deux cards), A 330, B 222 ; en tuile
      de 340 px, A 770, B 440 ; lot sans source, S1 156 (la card mère d'aujourd'hui : 157), S2 50.
    - **Avis du concile du 2026-12-29** (six chapeaux, compte de Fabien, 269 s ; arbitre Qwen 3.8 27B) : B à
      l'unanimité ; S1 par quatre avis sur cinq (le jaune pour S2) ; en Compact, le repère sur la ligne (C1) par trois
      contre deux (C2, une ligne de plus : blanc et noir), et par l'arbitre. Réserve commune : le ▶ du lot
      confondu avec celui de la card, surtout au doigt. ⚠ Portée limitée : quatre avis sur cinq viennent du même
      modèle (Gemma 4 31B, chez deux fournisseurs), le modèle local, muet, ayant été remplacé ; et l'argument contre
      S2 (« masque les réglages et l'état ») est inexact, sa ligne les montre — le dossier ne le disait pas.
    - **Proposé à Fabien le matin** : B ; S1, qui garde l'alignement des colonnes de la file et se plie sur une ligne en
      Compact par la règle existante ; C1, la card touchée se montrant de toute façon entière avec son pied.
    - **Repris le 2026-12-29 au soir** sur les remarques de Fabien, depuis la cartographie des lots ; maquettes refaites :
      1. *La source porte TOUTE la chaîne* (sa décision du 23/12) : les étapes que ses variations jouent y sont encadrées à
         la couleur des lots, à leur place, « sur le lot, 2 cards sur 3 » ; réglées par la ⚙ de la source ; leur ▶ les relance
         sur les cards actives. Le pied ne répète pas les étapes. **Jamais construit avant (1)** : la bande les montrait « en
         attente » sans rien dire, et leur ▶ était refusé (`AppPipeline.steps_to_run`, « joué par les variations de la card »).
      2. *Des pistes séparées n'encadrent rien* : la source garde ses propres étapes (19/11). « Séparation » porte « 4
         pistes », la refusion les rassemble.
      3. *Une card du lot dit son amont et son aval* : ses étapes entre deux pastilles repliées, « 1 en amont », « 3 en
         aval », en lecture seule, avec un lien vers la source. ✅ (1) ci-dessus. Les faits existaient (`output_summary['lent_by']`,
         `AppPipeline.from_fusion`) ; aujourd'hui l'aval est rangé sous « sans objet ».
      4. *Même graphe que la bande au format du Studio* (`WAMA_VOLETS`, 14/12) : le lot est un nœud qui en contient,
         l'amont et l'aval des nœuds repliés. La refonte change le trait, pas la structure.
      5. *Un lot « même fichier » n'est PAS un cas à part* (question de Fabien) : c'est une source et ses variations. Les
         anciens se transforment (décision (3) du 08/12, `WAMA_QUALITE §10.12`, script écrit le 2026-12-31). Il en naît encore :
         ⧉ range la copie dans le lot de l'originale (`batch_common.place_copy`). S1 ne sert qu'aux fichiers différents.
    - **Second avis du concile du 2026-12-29** (six chapeaux, compte de Fabien, sur les deux décisions et la piste ajoutée ;
      cinq avis, trois modèles : Gemma 4 31B trois fois, GPT-OSS 120B, Qwen 4 local pour le contradicteur ; arbitre Qwen
      3.8 27B) : l'option proposée à l'unanimité pour la chaîne sur la source, l'amont et l'aval, les vignettes, la
      transformation des lots « même fichier » et le refus de plusieurs fichiers sur une card à un seul ; quatre sur cinq
      pour la piste ajoutée, le contradicteur la voulant plus tard. **Retenu** : dire « 2 cards sur 3 », « 2 sur 3 »
      se lisant aussi comme des étapes ; chaque lot transformé après accord, avec retour possible ; les 7 lots sans
      fichier n'y entrent pas ; « Dupliquer » garde son geste (contre le vert, qui imposait une variation) ; vignettes
      chargées à l'affichage ; tout s'ouvre au clavier, jamais au seul survol. **Écarté après lecture du code** : « la
      piste ajoutée ne serait pas mélangée » (vrai aujourd'hui, la nouvelle règle fait partie du même livrable : le geste
      n'est offert qu'avec elle) ; « une nouvelle séparation la toucherait peut-être » (`derive_cards` ne réécrit que les
      cards de même rôle : le sien doit être distinct) ; « orpheline si la source part » (`derived_from` se vide, la card
      reste). **Préalable relevé** : les flèches du clavier entrent dans un lot et n'en sortent pas (24/12, ci-dessous),
      à réparer dans ce chantier.
    - **Proposé à Fabien, version complète** : le tout ci-dessus, B, S1 (fichiers différents seulement) et C1.
  - ✅ `decision:card-entree-imbriquee` — décidé le 2026-12-29, livrable (2) — **proposition de Fabien du même jour** : ne plus déployer la section
    Entrée de l'en-tête ; IMBRIQUER la card d'entrée actuelle, telle quelle, dans l'onglet « Éléments d'entrée » de
    la card. La 1ʳᵉ card de la file reste une simple card d'entrée ; ajoutée à la file, la card montre son second
    onglet. Remplace, si elle est retenue, la forme « entrée sur toute la largeur, autres sections en bande
    verticale » décrite plus haut (23/12) ; le reste de la forme (en-tête, corps, pied, densités) ne bouge pas.
    - ⏳ `decision:onglet-elements` — l'onglet « Éléments d'entrée » devient-il « Éléments », avec TOUT ce que porte la card (entrées, pistes,
      extraits, résultats) et ses gestes, l'aperçu restant à côté ? Idée de Fabien, 2026-12-31 (*« on pourra y revenir après »*).
    - **Noms, déjà décidés le 23/12** : « Éléments d'entrée » (l'onglet, ce qu'on modifie) et « Prévisualisation ».
      « Entrée » reste la section de l'en-tête et la face de l'aperçu (`preview_utils.INPUT_FACE`) ; à l'intérieur
      de l'onglet, les ports gardent leur nom (« Audio de travail »…).
    - **Maquettes** : première partie de `docs/card_designs/card_unique_pied_de_lot_maquette.html` (la vraie card
      d'entrée, rendue par son gabarit) : en attente, ajoutée, fichier changé, plusieurs ports, card née d'une autre.
    - ✅ **Construit le 2026-12-31**, voir « (2) construit » plus haut ; ce qui suit est l'état d'avant.
    - **Tension, levée par la décision du 29/12** : `INPUT_MODEL_MATCHING §6.13`, décision ① du 25/11 (la card d'entrée n'affiche jamais les
      entrées d'une card choisie : perturbant) visait la card UNIQUE du haut de page ; ici chaque card porte la sienne.
      Sa décision ③ (éditer dans la ⚙ ET le volet) serait à restreindre pour les fichiers : l'onglet, seul lieu.
    - **Déjà réglé** : remplacer seulement à l'arrêt, le résultat devient périmé et reste lisible (26/11), l'ancien
      fichier est libéré (`port_fields.store_port_inputs`).
    - **Mesuré dans le code — ce qui existe** : le gabarit se rend à la demande avec d'autres identifiants, un seul à
      la fois (`studio.views.api_entry_card`, `ENTRY_CARD_IDS` ; 37 à 71 ms, 8 à 13 Ko) ; sa brique JS se rebranche
      sur un fragment (`WamaInputSlots.wire`) et montre un fichier désigné par son chemin (`renderFiles`).
      **Ce qui manque** : (1) montrer dans la card d'entrée les fichiers que la card tient déjà (le Studio les liste
      à côté) ; (2) une route commune qui écrit les ports d'une card existante, et son outil d'assistant (seul
      `make_item_views(settings_file=…)` le fait, pour UN champ : la voix du synthesizer) ; (3) la péremption quand le fichier change, déclarée par une partie des étapes seulement (« Précisé »,
      ci-dessous) ; (4) les onglets dans une card : `utils/card_layout` lit un
      groupe d'onglets l'un sous l'autre.
    - **Répondu par Fabien le 2026-12-29** : l'imbrication ; la route d'écriture et son outil (2) ; les boutons, « Ajouter » /
      « Ajouter et lancer » sur une card vide, « Mettre à jour » / « Mettre à jour et relancer » sur une card remplie ;
      une card à un seul fichier n'en reçoit qu'un, « Une seule card » y est grisé (proposé : lâcher plusieurs
      fichiers dessus ne change rien, l'explique et offre « En faire de nouvelles cards ») ; l'onglet d'un lot sans source liste
      les fichiers du lot (ajouter = une card, retirer = supprimer la sienne, après confirmation).
    - **Précisé** — (3) ⚠ *corrigé le 2026-12-29, après lecture du code* : le mécanisme EXISTE. Une étape qui nomme son
      fichier dans `ProcessSpec.watched` (`watched=('input_file',)`, ou le port) garde son chemin dans sa photo et se périme
      quand il change (`process_runs.snapshot`, `port_fields.watched_value`) ; une clé ajoutée après coup ne périme rien
      (`_watched_changed` ne compare que ce qui est aux deux dates). Neuf applications sur dix le déclarent ; seul le
      TRANSCRIBER l'omet (nivellement, débruitage, transcription, locuteurs : `watched` à ajouter, avec la session qui tient
      cette app), et une garde générique reste à écrire, qui l'exige de toute étape lisant un fichier de la card. (4) La card est DÉCLARÉE en brique composée
      (`surfaces.py`, `CARD_BRICK`), mais son gabarit et son CSS la rendent, pas la brique qui sait faire des onglets
      (`WamaLayout.composed`) : il faut déclarer la part « Éléments d'entrée », la grouper en onglets avec l'aperçu, et
      apprendre ce groupe à `card_layout`, pour toutes les cards et leurs jumelles. La zone des fichiers a une hauteur
      fixe (96 px, `wama-input-slots.css`), à libérer.
    - **Revoir les fichiers, proposé** : un seul, son aperçu en grand et « Remplacer » (exigence 7) ; plusieurs, une vignette
      et un nom chacun, agrandie au survol ou au clavier ; clic ou doigt, la visionneuse. Briques : `WamaMediaPreview.tileHtml`.
    - **Card née d'une autre, proposé** : variation et extrait, le fichier de la source, à revoir, avec un lien ; piste
      séparée, le fichier d'un process, que la prochaine séparation réécrit : on la désactive et on AJOUTE une piste ;
      piste ajoutée, son fichier est à elle, donc remplaçable.
    - La card en attente ne change pas : N fichiers, N cards réunies en un lot, replié (déjà la règle, `wama-queue.js`).
  - ✅ `decision:composer-piste-ajoutee` — décidé le 2026-12-29, livrable (3), ✅ livré le 2026-12-31 (`common/services/added_parts`,
    `ProcessSpec.adds_parts` ; geste `composer.stem_mixer` joué, 13/13 avec un morceau coupé) — **une piste AJOUTÉE au lot d'un morceau** (Fabien, 2026-12-29). Proposé : résultat
    = original − pistes séparées désactivées + pistes ajoutées actives, chacune à son niveau et à son départ. L'original
    reste la base (soustraction du 02/12 inchangée ; sans piste ajoutée, même résultat qu'aujourd'hui) ; c'est le cas
    « son » de la composition des calques décidée le 01/12 (`ROUTE §10.7.6`). Manque : un lien piste ajoutée → source
    (une card étrangère fait sortir le lot de sous sa source, `nest_derived_lots`) ; le départ et le niveau ;
    `stem_files` qui ne lit que la séparation ; la même règle dans le mélange en direct (✅ tous les quatre). Les effets viennent après, et
    l'app de mixage se bâtirait sur ces mêmes briques.

  🧭 **Décisions de Fabien du 2026-12-23, après le concile** :
  - **Profondeur en mosaïque — DÉCIDÉ** : le niveau porté par la ligne de continuité, le lien
    source → mère du lot rangé, et un fil d'Ariane. **Pas de vue centrée** : *« La vue centrée n'est
    qu'une idée que j'avais proposée à un moment donné, pas une décision. […] c'était uniquement
    pour la pile en mosaïque, mais on laisse de côté. L'affichage actuel me va bien avec les
    précisions complémentaires pour l'imbrication et le fil d'Ariane. »* ✅ Construit le 2026-12-24
    (ci-dessous) ; gardes :
    `mosaic_lot_checks` sur tous les lots ouverts, et la mosaïque des familles imbriquées.
    ✅ **Construit le 2026-12-24** (`wama-queue-depth.js`, `wama-queue-depth.css`) : en mosaïque, la
    ligne de continuité porte l'étage (un trait, deux, trois) et un trait relie la card source à la
    mère du lot rangé ; en ligne, le retrait suffit. Deux étages s'ouvrent sur place ; ouvrir un lot
    plus profond y fait ENTRER (D9 de `ROUTE §10.7`, reconfirmée par Fabien le 2026-12-24, donc après
    la phrase ci-dessus — qui écarte la vue centrée de la PILE, pas ce geste) : la file ne montre que
    lui, à pleine taille, sous un fil d'Ariane qui ramène à chaque étage ; un rechargement y laisse.
    Dès le premier étage, le volet droit dit la lignée de la card choisie (« morceau › piano › »).
    Entré, Ctrl+A, Maj+clic, les flèches et la visionneuse ne prennent que ce qui se voit
    (`WamaQueue.masked`, qui vaut aussi pour le filtre d'un classeur), ni les gestes de sélection ; la
    BARRE porte toujours sur toute la file. Un lot entré qui se vide ou disparaît rend la file entière.
    ⏳ Relevé le 2026-12-24 : une file relue par le suivi peut faire SORTIR du lot entré. ✅ Relevés le même jour,
    corrigés le 2026-12-29 (joués par `<app>.family_gestures`) : les flèches sortent du lot où l'on est entré
    (`wama-inspector.js::beyondShown`), un clic du fil d'Ariane rend le clavier à la card où il ramène. Gardes navigateur : `<app>.family_gestures` (trois étages, ligne et mosaïque) et
    `common.lot.output_menu` (tous les lots ouverts).
  - **Densités — DÉCIDÉ** : *« le compact sert partout, pas de spécificité, et toujours la
    possibilité de revenir à un affichage plus complet avec un simple bouton sur la card. Ça
    permet de faire du global ou de l'individuel. »* (Le manque « Compact, file du volet seule ? »
    du concile est donc tranché : partout.)
    ✅ **Tranché par Fabien le 2026-12-26** (construit : §11.6ter) : la densité appliquée à la file
    PERSISTE tant que l'utilisateur ne l'a pas changée ; déplier une card replie celle qu'il avait
    dépliée avant — en naviguant, les cards prennent tour à tour la forme de la précédente ;
    combinable avec la pile. Distinct du repli d'une BRIQUE à son titre (triangle, choix gardé par
    compte — session des briques UI, 2026-12-23, non commité).
  - **Classeur qui range / lot qui traite — d'accord sur le principe**, mais plus complexe pour un
    film entier (scénario, séquences, plans) : l'imbrication des lots y sert AUSSI au classement,
    avec un empilement vertical (superposition) et horizontal (temps) des pistes, vidéo et audio
    comprises. ⏳ Vérifier la compatibilité avec l'Editor, le Movie Director, le Movie Maker, etc.
    (`ROUTE §10.7`, le temps et l'imbrication), avant d'écrire le partage. *(2026-12-31 : l'Editor né la veille monte les
    fichiers d'UNE card ; des plans qui seraient des cards ne sont pas écrits, `ROADMAP §34`.)*
- **Card d'entrée : NE PAS TOUCHER à l'existant** (elles vivent hors file volontairement ;
  réintégration en 1re card = chantier ultérieur). La maquette garde la proposition « card v3
  brouillon + mini-onglets de modalité » à titre d'étude ; en mosaïque elle devra avoir la MÊME
  forme que les autres tuiles (pas pleine largeur) + contour pointillé.
  - 🎯 **TERRAIN D'ESSAI DÉSIGNÉ : la jumelle de bac à sable `converter_01`** (rappelé par Fabien
    le 2026-08-30 ; **le lien n'était consigné nulle part** avant cette ligne, alors que la
    proposition l'est depuis le 21/08 — un chantier dont le lieu d'essai n'est pas écrit ne
    redémarre pas). **C'est ce qui lève l'interdit ci-dessus sans le contredire** : la jumelle est
    la seule app dont la card d'entrée ne peut mettre AUCUNE app réelle en risque (source jamais
    modifiée, cf. `WAMA_APP_GENERATION_ROUTE §S2bis`). L'existant reste intouché ; la v3 se juge
    à côté, sur une app régénérable à volonté.
  - **Ce qui existe déjà et sert de socle** : la card d'entrée est une **brique COMMUNE**
    (`common/_new_item_card.html`), fonctionnelle dans les 10 apps, et elle porte **déjà** les
    modalités que les mini-onglets doivent regrouper — dépôt/dossier, URL, médiathèque, lot
    (`show_batch_bar`), live (`show_live`), prompt, et un **slot de référence typé**
    (`reference_accept`). La v3 n'a donc pas à réinventer les modalités : **elle change leur
    PRÉSENTATION** (une visible à la fois, hauteur constante) — cf. `docs/card_designs/
    card_v3.5_maquette.html` (état brouillon, liseré cyan pointillé, `.card3.draft`).
  - ~~⚠ **Préalable mesuré côté générateur** : l'app générée reçoit un seul slot et aucun slot
    de référence~~ ✅ **LEVÉ le 2026-08-30** : les slots se déclarent par DOMAINE
    (`ROUTE §S2bis.6 (b)`), le générateur émet le slot de référence depuis le port. La jumelle
    est redevenue un terrain d'essai valable pour la v3 — cartographie des charges et exigences
    de Fabien : **§11.8 ci-dessous**.
- Choix barre verte vs barre couleur-d'état : tranché vert, à réévaluer après usage.

### 11.3 PORTAGE PILOTE — Reader (2026-08-01, session d'implémentation)

> **Le Reader était le pilote de la v2 (§10) : il est donc le pilote de la v3.** Choix de Fabien —
> porter là où la v2 vivait déjà, plutôt que sur une app en v1 : on remplace un formalisme obsolète
> au lieu d'en superposer un troisième, et **aucune app en v1 n'est mise en risque**.
> `reader/_item_card.html` n'est inclus que par `reader/index.html` (autonome + fille de lot) et
> l'endpoint `reader:card_html` — périmètre de casse strictement nul.

**Fait.** Les 5 sections à pistes fixes (alignement vérifié au navigateur : piste ÉTAT à la même
abscisse sur les 4 cards), section Sortie temporelle (blueprint pointillés → étape live → chips
solides), preview permanente, barre verte sur tout le cycle, échec figé au % atteint, famille de lot
cyan (mère `wcv3--batch-parent`, filles fond `#0d1a1a`).

**Où vit quoi** — CSS = brique commune `common/static/common/css/wama-card-v3.css` (chargée par
`base.html`) ; markup = `reader/_item_card.html` (pilote). Remontée du markup en gabarit commun
(cible : _card_v3 dans `common/templates/common/`, à créer) **après** validation d'usage, comme le prévoyait déjà §10.4 pour la v2 : on ne
fige pas une anatomie avant de l'avoir vue tourner. La brique `_card_chips.html` n'a PAS été touchée
(elle sert aussi l'avatarizer) — l'attribut `section=` du §11 reste à faire. *(⚠ dépassé : `section=`
livré, cf. plus bas « L'attribut `section=` … est LIVRÉ » ; `card_chips.chips_by_section` appelé par
les vues des apps, ex. `converter/views.py` — revérifié le 2026-12-26.)*

**Ce que la maquette ne pouvait pas révéler** (et qui a coûté 4 itérations mesurées) :

1. **Container queries, PAS media queries.** La largeur utile de la file ne découle pas de celle de
   la fenêtre : **fenêtre 1600 px → file 888 px** une fois l'explorateur et l'inspecteur ouverts. Un
   `@media (max-width:1400px)` ne se déclenche donc JAMAIS alors que les pistes débordent déjà. La
   card se déclare `container-type: inline-size` et se mesure à elle-même. **Les volets sont la
   norme dans WAMA, pas l'exception** — toute future brique de card doit partir de là.
2. **La piste ACTIONS est MESURÉE, jamais devinée** (`actionsWidth()` de `wama-card-v3.js` ; le
   `186px` du CSS est un repli, pas un plancher — piège vécu le 2026-08-23, les **six** boutons
   tiennent). La resserrer avec les autres faisait passer la corbeille à la ligne — le débordement
   que §11 interdit. Ce sont les pistes de CONTENU qui absorbent la contrainte, jamais celle des
   actions.
3. **Les seuils de repli se mesurent, ils ne se devinent pas.** Premier jet à 980 px : la file réelle
   (888 px) tombait toujours dans le repli, donc le formalisme canonique n'était JAMAIS visible dans
   la configuration la plus courante. Seuil ramené à 760 px après mesure.
4. **Ellipsis des chips** : `text-overflow` ne s'applique qu'en `inline-block` (le libellé est un
   nœud texte direct du chip, pas un élément). Scopé à `.wcv3-out` pour ne pas toucher la brique.
5. **En échec, la preview permanente ne doit plus annoncer les formats de sortie.** Elle reste
   (§11 : jamais retirée) mais promettre « TXT · MD · PDF · DOCX » après un échec est pire que se
   taire. Attrapé par une assertion, pas par l'œil.

> ⚠ **7e récidive du piège `{# … #}` multi-lignes.** Django ne gère pas les commentaires dièse
> multi-lignes : le texte est rendu tel quel. **Dans une grille c'est pire qu'ailleurs** — le texte
> crée une boîte anonyme de grille, donc une LIGNE FANTÔME (mesuré : +168 px de vide sur chaque
> card, invisible à la lecture du template). Toujours `{% comment %}`.

**Exemple d'échec** — le cas manquant de la maquette est désormais couvert et testé (barre figée à
43 %, verte, non animée ; erreur en piste SORTIE remplaçant le blueprint).

**Reste ouvert** : hook commun `predicted_output()` (prototypé dans `reader/views.py::_output_chips`) ;
miniature réelle au lieu de l'icône typée ; pile × mosaïque (toujours non tranché) ; remontée du
markup en brique commune. *(L'attribut `section=` sur les `Param chip=True` est LIVRÉ —
converter/reader, re-mesuré 2026-08-27.)*

### 11.4 TROIS DESIGNS COEXISTANTS — v1 · v2 · v3 (décision 2026-08-01, précisée le même jour)

**Décision** : on ne remplace pas un design par l'autre, on garde les DEUX, sélectionnables.
Le second n'est pas une variante esthétique du premier : c'est un **design MINIMALISTE**, dont
la règle de conception est explicite —

> **Tout ce qui est déjà accessible dans l'inspecteur sort de la card.**

Concrètement, la card minimaliste **retire** les informations et l'aperçu que le volet droit
donne déjà au clic, pour ne garder que ce qui sert à *identifier, situer et agir* sans ouvrir
quoi que ce soit. Elle est donc nettement plus courte — c'est le but : voir beaucoup d'éléments
d'un coup d'œil. Le design v1 (riche) reste pour qui veut tout lire sans cliquer.

**Ce que cela suppose, et qui n'est pas négociable** : les deux designs doivent être alimentés
par la MÊME source générée (schéma de params → `chips_by_section`), sinon ils divergeront et on
aura sanctuarisé du HTML écrit à la main sous le nom de « design v1 ».

> ⚠ Garde-fou : **aucun `{% if design == … %}` dans les templates.** Si une différence entre les
> deux designs réclame une condition côté serveur, c'est qu'elle n'est PAS esthétique — et il
> faut alors la traiter comme une capacité déclarée, pas comme un branchement. Un chip et une
> ligne de réglage portent la même donnée (icône + libellé + title) : la différence entre les
> deux designs est un `display`, donc une feuille de style.

**État du prérequis (audité 2026-08-01)** : le Transcriber a déjà un registre complet
(`transcriber/params.py` : backend, hotwords, preprocess_audio, enable_diarization,
generate_summary, summary_type, verify_coherence — avec labels, ordre, dom_id). Il lui manque
UNIQUEMENT les attributs déclaratifs `chip=True` / `section=` pour que sa card se génère au lieu
d'être écrite à la main. **Le portage n'est pas une réécriture, c'est une déclaration.**

### 11.5 MODE PILE — câblé (2026-08-01)

Conforme au comportement de la maquette v3.5, vérifié au navigateur. Modificateur **on/off**
orthogonal au layout (pas une 3e disposition) : `card_stacked` au profil, bouton dans le toolbar
commun, donc présent d'emblée dans les 10 apps.

- Compression par distance au focus : **0 = entière · 1 = 46 px · 2 = 28 px · 3+ = lamelle**.
- Card d'entrée JAMAIS compressée.
- **La navigation traverse les lots** : le lot s'ouvre quand on y entre, se replie quand on en
  sort, un seul ouvert à la fois (l'accordéon vient de `initOnePileOpen`, déjà existant).

Deux pièges, tous deux trouvés par la mesure et invisibles à la lecture du code :

1. **Ne pas filtrer la liste de navigation sur la visibilité.** Une première version excluait les
   cards masquées : les filles d'un lot replié sortaient de la liste, le lot entier était sauté
   et ses cards injoignables au clavier — la pile n'avait aucun usage. Deux listes, deux rôles :
   on NAVIGUE sur toutes les cards, on COMPRIME sur les seules visibles (sinon un lot replié de
   8 items compte 8 crans et la card suivante est déjà en lamelle).
2. **Le focus doit survivre au rendu serveur.** `upsertCard` remplace le nœud entier, la classe
   de focus part avec : à chaque tour de polling la pile se repliait sur sa première card. Le
   focus est donc mémorisé par `data-id` et rétabli après remplacement.

✅ **2026-12-09 — N voisines LISIBLES, la card de premier plan tient dans ce qu'on voit** (Fabien :
borner la card au premier plan par rapport à la hauteur visible, pour garder N voisines lisibles de
chaque côté ; son bas et son aperçu se replient). Le réglage est le NOMBRE de voisines lisibles,
**0 à 3 (2 par défaut)**, choisi dans le petit menu du bouton de pile (`_pile.html`, « Voisines
lisibles de chaque côté »), gardé comme réglage du compte sans migration
(`UserProfile.pile_neighbours` → `user_settings`, app `common` ; posé par `layout_update`).
- Les crans deviennent : **0 = entière · lisible tant que la distance ≤ N (38 px, puis 30 px — les
  hauteurs retaillées pour la card v3 le 2026-08-13, désormais déclarées une fois :
  `--wama-pile-near/far/thin`) · lamelle au-delà** (`stackLevel`). N = 0 : toutes les autres en
  lamelles. ⚠ Les « 46 px → 28 px » écrits plus haut (§11.5, §11 « PILE ») sont ceux de la card v2.
- La card de premier plan reçoit `--wama-pile-room` : la hauteur du conteneur où DÉFILE la file
  (`WamaGestures.scrollerOf`, la brique des gestes — l'en-tête et le pied de page de WAMA sont
  fixes : 470 px visibles d'une fenêtre de 560), moins ses voisines lisibles et une lamelle de
  chaque côté ; elle défile dedans au-delà (plancher 160 px). Recalculée au redimensionnement et au
  choix d'un autre N (`stackRoom`, `_pileFor().refit`).
- Ses voisines lisibles sont aussi ses MARGES DE DÉFILEMENT (`--wama-pile-above/below`, en haut
  l'en-tête collant compris, comme le veut le §8.1) : le centrage commun de `focusCard` centre le
  bloc entier, et la card en tête de file garde ses voisines du dessous à l'écran.
- Une lamelle montre le NOM de sa card : la ligne des process (`.wcv3-processes`, enfant direct
  de `.wcv3` sans être une section) la repoussait hors de la lamelle, et une card sans
  `.card-body` (le transcriber) gardait 15 px de retrait — les deux défauts d'avant, vus à l'écran.
- Gardes : `tests_queue_toolbar.PileNeighboursTest` (règle des crans, place du premier plan,
  réglage enregistré et refusé hors 0-3, menu rendu, verdict du navigateur) ; scénario nocturne
  `common.keyboard_owners` (étape « 1 bis » : crans, nom dans la lamelle, voisines dans la partie
  visible, choix 0 posté puis 2, écran bas de 420 px) — contre-épreuves rouges : sans la règle des
  lamelles (« le nom sort de la lamelle »), sans les marges de défilement (« hors de la partie
  visible »).

✅ **2026-12-10 — la LOI de la pile : un ratio de la hauteur de chaque card, aucun espace, à
l'infini** (Fabien, le lendemain : *« il faut appliquer un ratio sur la hauteur de chaque card en
fonction de sa distance à la card focus, jamais de valeur fixe. […] La card avec le focus est lisible
sur toute sa hauteur, l'éloignement et la règle fait le reste »* ; *« le mode pile, c'est les cards
qui se superposent à l'infini sans jamais d'espace entre elles […] la distance entre 2 lots est
presque la hauteur du lot lui-même. Donc l'effet jeux de carte ne fonctionne pas du tout »*). Mesuré
avant : 24 px entre deux lots repliés (la marge de l'éventail « Solitaire »), 8 px après un lot
(`mb-2` de son enveloppe), 2,4 px entre deux cards ; crans fixes 38/30/14 px. Remplace les crans
fixes et la lamelle construite du 2026-08-13 (et le point du 2026-12-09 ci-dessus sur le nom dans la
lamelle, devenu sans objet).
- **La part visible** d'une card à d cards du premier plan = **SA hauteur × share × decay^(d−1)**
  (`stackStrip` ; `--wama-pile-share` .35 et `--wama-pile-decay` .6, déclarés UNE fois par la
  feuille) : une suite qui décroît sans s'annuler. Une voisine LISIBLE (les N choisies) montre au
  moins son nom entier, mesuré sur la card (`.wcv3-in-name`, ou `.filename` d'une mère de lot) ; au-delà,
  seulement ce qui précède son nom.
- **Aucun espace** : en pile, aucune marge de card ni d'enveloppe de lot ; l'éventail d'un lot
  replié se retire (la pile EST le jeu de cartes) ; chaque card porte une ombre qui tombe sur la
  précédente. **La lamelle construite est retirée** : une card de la pile est la card elle-même,
  couverte par la suivante (elle était née des crans fixes, trop bas pour atteindre le nom d'une
  card v3).
- **À l'échelle de l'écran** (`stackPlan`) : la card de premier plan entière d'abord ; la loi garde
  ses proportions, réduites pour que les voisines lisibles et la suivante de chaque côté tiennent
  dans ce qu'on voit ; si elles n'y tiennent pas, la card de premier plan se borne (plancher
  160 px) ; si même leurs NOMS n'y tiennent pas (écran bas), la pile montre moins de voisines
  lisibles que le choix, et le dit (`data-pile-neighbours` sur la file).
- Gardes : `PileNeighboursTest` (la loi : part de SA hauteur, décroissante, jamais nulle, nom
  garanti ; le plan à l'échelle ; le verdict du navigateur) ; scénario `common.keyboard_owners`,
  qui monte désormais des LOTS (« 1 bis » : aucun espace entre deux cards, nom entier des voisines
  lisibles, voisines dans ce qu'on voit, à 900 et 420 px, et dans un lot ouvert).


### 11.6 TROIS DENSITÉS — implémentation (2026-08-01)

La décision §11.4 s'est précisée : **trois** designs coexistants, pas deux.

| | Design | Ce qu'il montre | Hauteur mesurée (reader) |
|---|---|---|---|
| **v1** | Détaillé | tout lisible sans cliquer ; réglages en liste verticale à icônes | 143 px |
| **v2** | Compact | *minimaliste* — sans étiquettes, bandeau d'identité, propriétés média ni aperçu | **62 px** |
| **v3** | Affiné | 5 sections alignées d'une card à l'autre (défaut) | 143 px |

**La v2 n'était pas perdue** : elle avait été écrasée dans `reader/_item_card.html` au premier
commit v3, mais git l'avait. Restaurée pour référence en `docs/card_designs/reader_card_v2_reference.html`
(129 l.) — c'est la card « §10.3 » : identité + chips sur une ligne, barre, aperçu.

**Mise en œuvre** : `card_design` au profil (migration 0014), diffusé par le context processor
existant donc disponible dans les 10 apps ; menu dans le toolbar commun ; attribut
`data-card-design` sur la file ; **trois blocs CSS**. Le markup ne change pas — ce sont les
5 sections nommées émises par le template d'app. Aucun `{% if design %}` : le garde-fou tient.

Deux pièges rencontrés, tous deux visibles seulement à l'écran :

1. **Ne pas replier deux sections dans la MÊME cellule de grille.** Une première version de la
   v2 mettait Réglages et Sortie en `grid-column: 2; grid-row: 1` pour gagner de la hauteur :
   elles ne se suivaient pas, elles se **superposaient** — les libellés se chevauchaient. En v2
   la compacité vient de ce qu'on RETIRE, pas d'un repli de colonnes. Les 5 pistes restent.
2. **Le toolbar commun est un espace fini.** Le sélecteur de densité en liste déroulante à
   libellés poussait « Démarrer tout / Télécharger tout / Tout effacer » à la ligne sur les
   10 apps. Remplacé par un bouton-icône à menu, qui tient dans la place d'un bouton.

> ⚠ **v1 et v3 font la même hauteur sur le reader** (143 px) : cette app n'a pas plus à montrer
> en détaillé. La distinction v1/v3 ne se voit que sur les apps riches (Transcriber : badges
> temps réel/prétraité, propriétés audio, métriques de sortie). Ne pas conclure de l'écart nul
> sur le reader que les deux designs se valent — le comparer sur le Transcriber.

### 11.6bis REFONTE DES DENSITÉS — Détaillé · Affiné · Compact (décision de Fabien, 2026-09-28)

> ⚠ Ce paragraphe **remplace** la table du §11.6 pour l'état présent. Les §11.6 et §11.7
> restent comme trace datée : ce qu'ils disent de la v1 (liste verticale, sortie sous les
> sections, placement explicite) décrit un design RETIRÉ.

| ordre du menu | libellé | valeur stockée | ce qu'il montre |
|---|---|---|---|
| 1 (défaut) | **Détaillé** | `v3` | l'ancien « Affiné » : 5 sections alignées, étiquettes, aperçu du résultat |
| 2 | **Affiné** | `v3np` | le même, **sans l'aperçu** (`.wcv3-preview`, `.wama-card-preview`) — il reste au volet droit, à un clic |
| 3 | **Compact** | `v2` | inchangé : une ligne, sans étiquettes ni bandeau ni propriétés ni aperçu |
| 4 (2026-12-26) | **Adaptatif** | `auto` | l'une des trois, selon la place de la file et l'étage de la card (§11.6ter) |

- **L'ancien « Détaillé » (`v1`) est retiré** (`REMOVAL_LEDGER` R78) avec ses deux blocs CSS et
  le skin `.wama-chips--list`, que plus aucun gabarit ni JS ne posait. Aucun profil ne le portait
  (mesuré : 14 profils, tous `v3`), donc aucune migration de données ; la migration `accounts
  0022` ne change que les choix (sans SQL).
- **Les valeurs stockées ne se renomment pas** (frontière des DONNÉES, `AGENTS.md`) : seul le
  libellé de `v3` change. `v3np` = « v3, no preview ».
- **La vignette d'ENTRÉE reste en Affiné** : elle identifie la card, elle ne prévisualise pas son
  résultat (la v2 la garde aussi).
- **La card d'ENTRÉE : repli, jamais masquage** (décision de Fabien, 2026-09-28) — en Affiné
  comme en Compact, elle se REPLIE et toute interaction l'ouvre (écrire dans le prompt, glisser
  un fichier, cliquer) : c'est le repli de `wama-new-item-card.js`, dont le corps contient déjà
  la zone de preview v4. La règle `[data-card-design="v2"] .wama-input-preview { display: none }`
  est RETIRÉE : elle masquait cette zone même card OUVERTE, et avec elle les tuiles d'import —
  en Compact, la card v4 ne savait plus rien recevoir. L'aperçu que ces densités retirent est
  celui du RÉSULTAT (cards de file), pas la surface d'alimentation. Garde :
  `test_no_design_hides_the_feeding_zone_of_the_input_card` (contre-épreuve : la règle
  réintroduite en `v3np` la fait rougir).
  ⚠ Ce point supplante §11.10-5 (« en Compact les slot-rows se condensent en chips »).
- **Mesuré au navigateur** (serveur éphémère, compte `ui_smoke_v3`, une card par app) — hauteur
  Détaillé → Affiné → Compact : reader 143 → 102 → 62 px, describer 195 → 154 → 116, converter
  351 → 276 → 168 ; les étiquettes restent en Affiné (5), l'aperçu sort (2 → 0 au converter) ;
  menu ordonné, case active, persistance au rechargement, 0 erreur console. Transcriber,
  synthesizer, imager : Détaillé = Affiné sur ces cards de test, qui n'ont pas d'aperçu.
- **Gardé par `wama/accounts/tests/tests_card_designs.py`**, sans nommer aucune densité : le menu offre
  exactement les choix déclarés dans leur ordre ; le défaut ouvre la liste ; tout sélecteur
  `[data-card-design="…"]` des feuilles servies vise une densité déclarée (CSS mort) ; toute
  densité autre que le défaut a ses règles ; tout repli (`|default:'…'`, `|| '…'`) égale le
  défaut ; la vue enregistre chaque densité et refuse `v1`. Contre-épreuve : 4 mutations, 4 rouges.

### 11.6ter LA RÈGLE DES DENSITÉS, et « Adaptatif » (décision de Fabien, 2026-12-26)

> *« Toutes les cards sont par défaut dans la densité de la file, celle que je touche est rendue complètement
> visible. En toucher ou naviguer sur une autre rend la nouvelle complètement visible en repliant la précédente.
> Le geste de garder ouvert serait le clic sur les futurs boutons de dépliage déjà prévus. »*

- ✅ **Une règle, toutes les densités.** Chaque densité est UN bloc de `wama-card-v3.css` : à qui elle s'applique, le
  bouton de dépliage de ses cards, ce qu'elle replie. Se replie toute card, SAUF celle qu'on a choisie (souris,
  flèches), la MÈRE du lot choisi (pas ses filles) et la card au premier plan de la pile. Aucun état neuf : la sélection et la pile existaient. La card
  touchée garde sa place à l'écran quand celle du dessus se replie (`wama-card-v3.js`).
- **Garder ouverte** : le bouton de dépliage de la card (`_card_unfold.html`), un cran — Compact → Affiné, Affiné →
  Détaillé. Retenu par page le temps de la session du navigateur, comme l'étage d'un lot entré. La mère d'un lot n'en
  a pas en Affiné : sans aperçu, elle n'y replie rien.
- **Compact est UNE ligne étroite** (32 à 40 px) : la bande des étapes en sort aussi, la card MÈRE d'un lot s'y met,
  et à l'étroit il reste le nom, l'état et ▶ (sous 760 px, les réglages et la sortie sortent ; sous 430, les
  autres gestes) — tout le reste est à un toucher. En mosaïque aussi, mère comprise. Un fichier distant qu'on
  télécharge ou qui a échoué prend sa ligne en plus : c'est le seul endroit où cela se voit.
- **« Adaptatif » (`auto`)**, quatrième entrée du menu, ne dessine rien à lui : il choisit entre les trois, card par
  card. D'abord la PLACE de la file (jusqu'à 760 px un cran de moins, jusqu'à 430 px Compact), puis l'ÉTAGE (card
  seule et mère : Détaillé ; fille d'un lot : Affiné ; plus profond : Compact ; dans un lot où l'on est entré,
  l'étage se compte depuis lui). Une densité choisie à la main n'est jamais changée par la place.
- **La pile suit** : ses cards ont leur densité, celle de devant est entière.
- **« Mon agencement » reste tel qu'on l'a rangé** : une part retirée le reste, card touchée comprise — la remettre
  est un geste d'agencement. L'assistant choisit la densité comme le menu (`set_card_density`).
- Gardes : `wama/accounts/tests/tests_card_designs.py` (la règle dite une fois, chaque card a son bouton, les largeurs
  déclarées une fois) ; navigateur : `<page>.card_density`, toutes les pages à cards (`ui_smoke_density.py`), joué le
  2026-12-26 sur cinq pages (converter, reader, transcriber, composer, anonymizer : tous les gestes) ; avec la feuille
  d'avant, 5 gestes sur 14. Les autres pages n'avaient aucune card au compte de test : pas jouées.
- ✅ **Relu à neuf le même jour, neuf écarts corrigés** : bouton mort sur la mère d'un lot (Affiné, Adaptatif) ou absent
  (Adaptatif à place moyenne), étage mal compté dans un lot entré à place moyenne, mère sur trois lignes en mosaïque,
  « Partagée » par-dessus les gestes, coquille trois fois plus haute que sa card en Compact, téléchargement distant
  caché, bouton sous la taille tactile. Le bouton vit maintenant dans le bloc de sa densité : il ne peut plus
  s'écarter de ce qu'elle replie. Le geste joue aussi Affiné, le lot choisi et la mosaïque.
- ⏳ L'étage 2 d'« Adaptatif » (Compact au plus profond) et le lot ENTRÉ ne sont tenus que par la feuille (garde
  textuelle) et une page d'essai : aucune file du compte de test n'en porte en permanence.
- ⏳ Petits restes : l'étage d'une card se lit à deux endroits (la feuille, et `levelOf` de `wama-queue-depth.js`) ; les
  densités qui gardent l'aperçu d'un seul tenant sont listées dans `wama-card-layout.js` (`UNSPLIT`), à côté de
  `card_layout.DENSITY_HIDES` ; le bouton change de place entre la card pliée (en tête) et ouverte (à droite).

### 11.7 TRANSCRIBER — émission des 5 sections (2026-08-01)

Le Transcriber émet désormais les 5 sections nommées : il peut donc basculer entre les trois
densités, ce qui était le dernier verrou. Portage **chirurgical** (remplacement des balises de
structure `row`/`col-md-*`, contenu intact) et non réécriture — aucun des ~19 éléments
d'information de la card n'a été retouché.

**Section SORTIE créée** : le contrat (« Transcription + diarisation · formats… ») et les
métriques réelles (mots, voix, résumé, cohérence) vivaient dans le bloc d'aperçu ; ils rejoignent
leur section, où les trois designs savent les placer. L'extrait de texte reste à l'aperçu : c'est
un CONTENU, pas une propriété de sortie.

Hauteurs mesurées (card réelle, un transcript SUCCESS complet) : **v1 301 px · v2 242 px · v3 332 px**.

Trois pièges, tous rencontrés :

1. **Le template ne doit JAMAIS imposer le style des chips.** Le transcriber portait
   `.wama-chips--list` en dur : ses chips restaient en liste verticale même en v2/v3, où ils
   doivent tenir sur une ligne. C'est le sélecteur `[data-card-design="v1"]` qui applique ce
   rendu — à toutes les apps d'un coup. Une classe de présentation dans un template d'app est
   le premier pas vers la divergence que §11.4 interdit.
2. **Placer explicitement les sections en v1.** Sans `grid-row`, la Sortie (`grid-column: 1/-1`)
   coupait la première ligne et repoussait État puis Actions sur des rangées suivantes : la card
   s'étirait au lieu de reproduire l'agencement d'origine. L'ordre DOM reste le même pour les
   trois designs ; seul le PLACEMENT change — c'est précisément ce qui permet un markup unique.
3. **Uniformiser ce qui doit disparaître en v2.** L'identité (`#id · date`) et l'aperçu du
   transcriber n'utilisaient pas les classes communes : ils survivaient en mode Compact alors
   qu'ils doivent en sortir. Portés sur `.wcv3-head` et `.wama-card-preview`.

> ⚠ **`speaker_count` est une `@property`, pas un champ.** Interroger `_meta.get_fields()` le
> déclare absent — faux négatif : « Diarisation (2 voix) » s'affiche bien. Vérifier une donnée de
> modèle par `hasattr()` sur une instance, jamais par la seule liste des champs.

### 11.8 CARD D'ENTRÉE v3.5 — cartographie des CHARGES + exigences (mesuré 2026-08-30)

> Demandé par Fabien avant d'attaquer la v3.5 sur `converter_01` : *« bien faire l'état des lieux
> avant d'attaquer pour ne pas se retrouver bloqué plus tard sur une des applications »*. Relevé
> exhaustif des 12 inclusions de `wama/common/templates/common/_new_item_card.html` + tout ce qui
> gravite (balayage dédié du 30/08, ancres vérifiées). **Ceci est LA checklist d'absorption de la
> v3.5** : chaque ligne doit avoir une place dans la nouvelle card — ou une exclusion motivée.

#### Exigences de Fabien (2026-08-30) — le cahier des charges v3.5

1. **Zones distinctes PAR RÔLE de fichier** (travail / référence / batch…), chacune cible de
   drag&drop depuis le filemanager ET l'explorateur Windows. Rôles **très explicites** — un dépôt
   ambigu « braque l'utilisateur à la 1ʳᵉ tentative ».
2. La séparation des rôles **résout l'ambivalence travail/batch** qui a motivé l'exception de
   catégorie `text` — cf. la position consignée à `WAMA_APP_GENERATION_ROUTE.md` §S2bis.6bis
   (le rôle `text` = texte brut, pas les documents).
3. **Le prompt a besoin d'espace** quand l'utilisateur veut être précis — à résoudre sans casser
   la règle v3.5 « les onglets de modalité ne changent jamais la hauteur de la cellule ».
4. **⚙ + bouton de cycle sur la card d'entrée** (état « attente fichier ») : ⚙ = paramètres de
   file par défaut. ⚠ La maquette `docs/card_designs/card_v3.5_maquette.html` ne les montre PAS
   sur la card brouillon (:207-241 — seul `▶ Transcrire`), alors qu'elle y affiche une section
   « Réglages » en chips que rien ne permet d'éditer sur place, et que tous les autres états ont
   ⚙ + cycle. **Mesuré : AUCUNE app n'a aujourd'hui de ⚙ ni de bouton de cycle sur sa card
   d'entrée** (la brique ne rend qu'un `primary_btn_id` ; `WamaCycleButton` n'est câblé que sur
   les conteneurs de FILE, 10 câblages relevés).
5. **L'import MÉDIATHÈQUE porte le rôle lui aussi** (2ᵉ message, 30/08) : l'idée initiale du
   bouton médiathèque visait plutôt les fichiers de RÉFÉRENCE — or le picker injecte aujourd'hui
   le fichier choisi dans l'input de TRAVAIL (`_new_item_card.html:117-121` : `MediaPicker` →
   `file_input_id`), au rôle donc implicite et parfois faux : *« l'utilisateur ne sait pas le
   rôle du fichier qu'il importe depuis la médiathèque »*. En v3.5 : un accès médiathèque **par
   ZONE de rôle** (filtré par l'accept du rôle — `media_library_type` existe déjà comme filtre,
   mais il est GLOBAL à la card), jamais un bouton unique au rôle implicite. Même contrat que le
   D&D par rôle de l'exigence 1 — la médiathèque est une modalité comme les autres.
6. **Le TEMPS RÉEL entre dans la card d'entrée — TRANCHÉ le 30/08, via la PREVIEW.** Question
   de Fabien (*« un champ temps réel au-dessus de la file ? directement dans la card
   d'entrée ? »*), réponse alignée sur ses deux décisions antérieures (`MODES_QUEUE_UX §5`
   25/07 : affordance de card, pas un mode ; maquette : 🎙 = modalité) et PRÉCISÉE par lui :
   **on active la modalité, on parle, et le résultat s'affiche dans la preview « during » de la
   card** — « quelques infos complémentaires pour expliciter le mode preview, quitte à ce que
   la zone soit un peu plus haute et sur plusieurs lignes ». Pas de mode temps réel, pas de
   surface live dédiée, pas de réécriture UI. (La 1ʳᵉ proposition Claude — la card brouillon
   devenant surface live — est ÉCARTÉE : elle réécrivait une UI que la brique `during` rend
   inutile.) ⭐ Convergence avec l'existant : le transcriber STREAME DÉJÀ son texte partiel par
   ce canal (`during_preview=True`, `publish_partial_text` → face `?side=during`, 2026-08-13) —
   Speak crée la card et la session live emprunte le même tuyau que la transcription de
   fichier. ✅ La **tension `MODES_QUEUE_UX §5bis` est CLOSE dans la foulée** : les modes
   `realtime` de synthesizer/transcriber (identiques à leurs jumeaux `normal`, jamais câblés —
   0 `WamaModes` dans les deux apps, mesuré) sont RETIRÉS d'`app_modes.py` le 30/08, leurs
   `inputs` remontés au domaine. Le drapeau déclaratif de la modalité 🎙 (remplaçant du
   littéral `show_live`) s'ajoutera AVEC son lecteur, à l'émission v3.5 — jamais une
   déclaration sans consommateur. *(✅ 2026-09-28 : `has_live_input`, lu par les cards v3 et v4 —
   §11.11 Étape 2 ; vérifié le 2026-10-31.)*
   ⏳ **ROUVERT le 2026-11-16 (Fabien) — le temps réel n'est pas terminé, et c'est une notion
   GLOBALE de WAMA** : transcriber, synthesizer, translator, et le Face Analyzer à son portage
   (sa page « Live » décidée le 29/10, `PROJECT_STATUS §PALIER 2026-10-29`). Déjà essayés et
   retirés : le switch live / file d'attente (mode `realtime`, §5bis de `MODES_QUEUE_UX`) ;
   aujourd'hui : le port « En direct » de la card d'entrée v4. Piste de Fabien, **non décidée** :
   un ONGLET temps réel AVANT la file d'attente, pour l'UI/UX — fonctionnement et apparence à
   préciser. Question ouverte qui en dépend : **garder ou non le résultat en card**. Le Speak
   crée la card à l'arrêt, sans demander (`transcriber.save_realtime`), alors que l'utilisateur
   peut ne vouloir qu'un essai, ou seulement copier le texte. L'ancien flux du §5 (« preview live
   → [Ajouter à la file] ») le prévoyait, mais il est SUPERSEDED avec le mode. Ordre retenu :
   finir ce qui est en cours, puis trancher ici, ou dans un chantier dédié.
   ✅ **TRANCHÉ le 2026-11-25 (Fabien) — une PAGE D'ARRIVÉE, premier onglet de toute app**, avant
   « File d'attente » (les onglets vivent une fois, `common/app_modern_base.html:141` : un onglet
   ajouté là sert toutes les apps, jumelles comprises). Ce qu'elle porte, en BRIQUES UI déclarées
   (le mécanisme des surfaces : grille déplaçable, disposition par compte — `WAMA_VOLETS §3-ter`),
   composée par le schéma et générée, aucun HTML par app :
   - la **card d'entrée v4**, la MÊME brique que dans la file, repliée comme elle (une seule façon
     d'entrer ; une version mieux dépliée se jugera plus tard) ;
   - le **temps réel** quand l'app le déclare (`has_live_input` : micro ; `instant_preview` :
     résultat pendant la frappe). **Le résultat ne devient une card QUE par « Ajouter à la file »**
     — c'était la décision d'origine (flux du §5), le Speak qui crée la card à l'arrêt
     (`transcriber.save_realtime`) est à ramener à ce bouton ;
   - l'**aperçu du traitement en cours**, celui de la card (faces dont « Pendant »), et l'accès
     direct à sa **page d'édition pendant le traitement** (au plan : `ROADMAP`, demandes du
     2026-11-25, « la page d'édition ouverte pendant le traitement ») ;
   - petit à petit, les **combinaisons d'apps** (transcrire + traduire, sous-titrer une vidéo) —
     par le PIPELINE commun (`ROUTE §10.6`), jamais codées dans la page : elle montre ce que le
     pipeline sait faire (`ROADMAP §8` phase 4). Inspiration de Fabien : les offres d'un service de
     traduction (texte · fichiers · voix · API · usage dans les applications d'IA) — chacune a déjà
     son équivalent (`instant_preview`, card d'entrée, `has_live_input`, API REST v1 et MCP tirés de
     `tool_api`).
   ✅ **Le NOM de l'onglet : « Direct »** (Fabien, 2026-11-25). « Accueil », « Live », « Établi »,
   « Paillasse », « Atelier » écartés par lui ; « Studio » est un monde. Concile du même jour (six
   agents, Albert et ILaaS) : « Direct » soutenu par quatre avis sur cinq (court, s'oppose à
   « File d'attente » ; risque relevé : restrictif quand les combinaisons d'apps seront la norme),
   puis « Instantané », « Express », « Scène », « Piste », « Pilotage », « Plan de travail ».
   ✅ **Question liée — UNE seule façon de créer une card : le geste explicite** (Fabien, même
   jour). Cartographie, avis du concile et ce que la décision change : plus bas, fin de la section
   « La FORME D'ENTRÉE se déduit des ports ».
   ✅ **Marche 1 codée le 2026-11-28** (Fabien : « la card d'entrée vit dans Direct ET dans la file
   d'attente, la file ne change pas » ; « on reste sur Direct » après un ajout) — en briques, rien de
   réinventé :
   - l'onglet « Direct » en tête du socle (`app_modern_base.html`), pour toute app et ses jumelles ;
   - ce que Direct REÇOIT est DÉCLARÉ, au domicile des briques d'une page d'app (`volet.py`,
     `DIRECT_BRICKS`, à côté de `PANEL_SLOTS` et `CENTRE_BRICKS`) : des briques du centre connues du
     registre, une case chacune rendue par le socle — aujourd'hui la card d'entrée ; en ajouter une
     est une clé (revérification du 2026-11-29 : la case et le sélecteur étaient écrits en dur) ;
   - la card d'entrée est la MÊME brique que dans la file : elle SUIT l'onglet montré
     (`wama-direct.js`, le geste de la disposition commune qui déplace ses briques sans les
     recopier) — ses identifiants, ses fichiers joints, sa consigne et son temps réel la suivent ;
     sur une app à domaines, la card du domaine montré seule ; une page que le compte a DISPOSÉE
     garde sa card dans la grille (Direct le dit et renvoie à la file) ;
   - l'onglet d'ARRIVÉE : l'adresse (`?tab=direct|queue`), sinon le réglage du compte
     (`navigation.landing_tab`, `UserAppSetting` commun, la règle du domaine de la page), sinon
     ~~Direct~~ → **la FILE depuis le 2026-12-13** (Fabien : « ramener par défaut sur la page de la
     file d'attente plutôt que la page Directe tant qu'elle n'est pas prête » ;
     `navigation.LANDING_TAB_DEFAULT`, le socle et son gabarit ouvrent la file faute de réglage) ;
     les comptes de test arrivent sur la file (`ui_smoke._test_session_key`), ce que
     mesure le banc nocturne ;
   - l'onglet de la SESSION est retenu : « Ajouter » depuis Direct y revient, et la card créée est
     SÉLECTIONNÉE — le volet la montre (aperçu, faces dont « Pendant », actions, crayon vers sa page
     d'édition) : `WamaApp.addToQueue` passe par la mise au point commune (`WamaQueue.markFocus`
     au rechargement, `focusCard` quand l'app insère la card sans recharger).
   Gardes : `tests_domain_page.TheServedPageCarriesTheDomainsTest` (Direct premier et ouvert ;
   adresse > compte > Direct ; contre-épreuves rouges) ; scénario nocturne **`common.direct_tab`**
   (9 gestes ; contre-épreuve : module bloqué → rouge).
   ⏳ Marches suivantes : d'autres briques dans Direct (le temps réel en premier plan, l'aperçu du
   traitement en cours dans la page plutôt que le volet, les combinaisons d'apps par le pipeline) ;
   le réglage de l'onglet d'arrivée dans le profil (lu, pas encore réglable à l'écran).
   ⏳ `decision:contenu-de-la-page-direct` **CE QUE PORTE DIRECT, À REPENSER — question de Fabien du 2026-12-13** : *« La page Direct sert
   à une card seule (unique). La preview n'y intervient que si on n'a pas de page d'édition dédiée à
   une app. Sinon, on y voit la page d'édition. […] si l'utilisateur arrive juste pour un job,
   pourquoi l'amener par défaut sur la file d'attente. […] que fait-on si l'utilisateur ajoute un lot
   de fichiers, on crée le lot ? Il reste sur la page Direct pour voir l'avancée du 1er job en direct
   et pouvoir commencer à l'éditer avec la page d'édition qui doit pouvoir se charger durant le
   process (si c'est techniquement bien réalisable, peut-être que ça dépend des applications et des
   modèles ?) […] Et pour les apps qui font du live, avoir un champ live. Ce qu'on a fait dans la card
   d'entrée n'est pas suffisant et ne me convient pas. Les 2 côtés de la card d'entrée sont à revoir.
   […] demande l'avis du Concile. »* En attendant, la page s'ouvre sur la FILE (ci-dessus, onglet
   d'arrivée, 2026-12-13).
   **Avis du concile du 2026-12-13** (six chapeaux, 513 s ; avis : Albert deepseek-v4-flash, gemma-4-31b,
   gpt-oss-120b ; ILaaS qwen-3.8-27b, gemma-4-31b ; arbitre local qwen3.8, qui n'a pas siégé ; cinq
   chapeaux sur cinq ont parlé ; dossier de dix faits vérifiés au code) :
   - **Q1 rôle** — unanime : **« une card seule »**, de son entrée à son résultat (aperçu, ou page
     d'édition quand l'app en a une) ; la file reste l'outil de masse, à un clic. Deux avis
     rattachent Direct à l'**app publiée** (`WAMA_VOLETS`, « L'app publiée », décision du 2026-12-05 :
     Direct est la forme dans WAMA de l'app finalisée).
   - **Q2 lot déposé dans Direct** — 3 contre 2 : **le lot est créé** comme dans la file (un seul
     geste), Direct suit un job, un repère **« 1 sur N »** renvoie à la file ; minorité : une bande de
     vignettes du lot (à dimensionner sur la taille réelle des lots). Refuser le lot dans Direct est
     écarté : « deux règles pour un même dépôt ».
   - **Q3 édition pendant le traitement** — une **capacité DÉCLARÉE** (par app, process ou modèle) ;
     sans elle, l'aperçu « Pendant » puis la page d'édition à la fin ; avec elle, la page d'édition
     s'ouvre d'emblée et se remplit au fil, ses gestes verrouillés tant que leur étape tourne. Le
     risque nommé : « un état par brique par étape », du code par app déguisé en déclaration.
     *Relu après le concile (2026-12-13)* : la forme existe déjà pour un MOTEUR — le transcriber
     montre son texte pendant la transcription quand le moteur déclare `supports_partial_text`
     (Whisper, FrWhisper ; `transcriber/workers.py:67-72`, `preview_utils.publish_partial_text`) ;
     le concile proposait l'anonymizer comme pilote, sur un fait du dossier qui ne parlait que d'un
     rejeu APRÈS traitement — le transcriber est le pilote naturel.
   - **Q4 champ live** — unanime : **UNE card d'entrée, deux formes** (repliée dans la file, pleine
     page dans Direct), une VARIANTE de la même brique, déduite des ports ; pas de seconde brique
     live (deux UI pour une entrée). Prérequis cité par trois avis : ce qui, précisément, ne convient
     pas dans les deux volets actuels — même en croquis.
   - **Q5 ordre** proposé : (1) acter le rôle + une maquette de Direct « une card en grand » ;
     (2) relevé des 8 surfaces d'édition (lesquelles peuvent se remplir au fil) ; (3) le repère
     « 1 sur N » ; (4) la capacité « éditable pendant » sur un pilote ; (5) la card d'entrée pleine
     page, après la critique de Fabien ; ne PAS commencer par le live.
   Questions ouvertes du concile, pour Fabien : Direct dans WAMA doit-il déjà tendre vers l'aspect de
   l'app publiée (sans menu ni volets) ? Dans un lot, le job suivant s'enchaîne-t-il seul dans Direct
   ou au choix ? Qu'est-ce qui ne convient pas dans les deux volets de la card d'entrée ?
   **Décision de Fabien attendue.**
   **Réponses de Fabien du 2026-12-13** : *« la page Directe garde le cadre de WAMA. On retire le
   cadre uniquement en publication. Sinon, la bascule vers la file d'attente, la console, etc. est
   à régler autrement (ce qui pourra être le cas des apps publiées si on veut toujours cet accès).
   Ça rejoint la question 2 : faut-il adapter la brique UI de file d'attente pour qu'elle puisse être
   utilisable dans le volet droit par exemple ? Je n'ai jamais testé de l'y mettre. Pour 3, dans
   l'exemple du Translator, on n'a aucune option (choix de langue, inversion du sens, etc.). Je veux
   une UI/UX intuitive et claire avec les options nécessaires. Si on laisse ça dans la card d'entrée,
   on va se retrouver avec une card d'entrée qui va devenir très complexe. »* — décidé : Direct garde
   le cadre de WAMA, seule la publication le retire.
   Mesuré ce jour : les réglages du Translator existent (langues source et cible, glossaire, OCR,
   modèle, qualité — `translator_01/params.py:18-120`, contextes `item`/`batch`/`panel`) et la
   traduction instantanée les lit au VOLET DROIT (`wama-instant.js:32-35`) ; aucun geste « inverser
   le sens » n'existe. La disposition fait déjà passer une brique du centre à la colonne du volet
   (`wama-brick-layout.js:161-193`, depuis le 2026-10-21) ; la file n'y a jamais été essayée.
   **Avis du concile du 2026-12-13, 2ᵉ tour** (six chapeaux, 282 s, mêmes couloirs Albert/ILaaS,
   arbitre local qwen3.8 qui n'a pas siégé, cinq chapeaux sur cinq ; la conclusion de l'arbitre
   s'arrête au milieu de Q4, la suite est lue dans les avis) :
   - **Options du live** — 4 contre 1 : une brique **« espace de travail en direct »** propre à
     Direct (entrée, BARRE D'OPTIONS, résultat, gestes, « Ajouter à la file » par la même route),
     générée du schéma par un nouveau CONTEXTE de réglage (`direct`, à côté d'`item`/`batch`/`panel`)
     ; la card d'entrée reste celle de la file (créer, déposer, lots). Le contradicteur (critique)
     tient pour la barre DANS la card dépliée : une brique à côté serait « une redondance cosmétique
     de la card d'entrée ». Point ouvert : combien de réglages à plat avant un « plus ».
   - **⇄ (unanime)** : une relation DÉCLARÉE entre deux réglages du schéma (`swaps_with`), le bouton
     généré ; « Auto » en source : bouton inactif, ou échange qui remet la source à Auto — non
     tranché. Copier, Écouter, Ré-essayer : des ACTIONS sur le résultat, déclarées, pas des réglages.
   - **File dans le volet (4 contre 1)** : adapter la brique `queue` (vue compacte à la largeur du
     volet), la même brique déplacée par la disposition ; l'avis minoritaire : d'abord MESURER le
     rendu à ~360 px, un repère « N en cours » en attendant. L'accès console d'une app publiée reste
     à régler autrement.
   - **Réglages « prochain travail » / « card sélectionnée »** : un titre qui nomme ce qu'on règle ;
     le contradicteur va plus loin — dans Direct, le volet reste sur le prochain travail tant qu'on
     n'a pas choisi une card à la main.
   - **Ordre** : mesurer la file à ~360 px ; maquetter la barre du Translator ; puis coder la brique
     et `swaps_with`.
   *Relu après le concile* : la « seconde brique » ne reste un seul chemin que si l'espace de travail
   et la card d'entrée partagent leurs PIÈCES (rendu des ports `input_slots`, zone de résultat,
   route de création) — c'est la réserve du contradicteur, et l'option D du dossier (la card de la
   file = l'assemblage compact des mêmes pièces). **Décision de Fabien attendue.**
   **Relevé des 8 pages d'édition pendant le traitement (2026-12-13, lecture du code)** — aucune ne
   se remplit au fil aujourd'hui : la valeur éditée est lue UNE fois au montage
   (`wama-surface.js:826-834`) ; le suivi des étapes (`track`, `:298-331`) ne démarre que sur un
   lancement fait DEPUIS la page (`:259`) et ne relit ni la valeur ni le contexte ; les résultats
   partiels publiés par les workers ne vont qu'au cache de la face « Pendant » de l'aperçu
   (`preview_utils.py:427-657`). Les champs d'une étape intermédiaire sont écrits en base dès sa fin
   (`task_skeleton.py:1486-1490`). La page s'ouvre pendant le traitement pour l'anonymizer (dès la
   détection écrite), le composer (dès les pistes ou une partition), le face_analyzer (lecture
   seule, séries vides jusqu'à la fin), le reader texte et le describer (dès leur texte écrit) ; la
   correction du transcriber est refusée avant le succès (`transcriber/surfaces.py:59`).
   | page | ce qui existe déjà en cours de route | verdict |
   |---|---|---|
   | anonymizer, image | rien (une image se détecte d'un bloc) | utile après la détection |
   | anonymizer, vidéo | détections par image, publiées toutes les ~2 s en aperçu | se remplirait si la détection AJOUTAIT ses images au fil |
   | composer, partition | chaque étape écrit son fichier ; rendu audio partiel en cache | se remplit étape par étape avec l'existant, s'il relit valeur et contexte ; risque : éditer une partition que son étape réécrit |
   | describer, texte | des lignes d'état, pas le texte | utile à la fin |
   | face_analyzer, analyse | rien d'écrit avant 92 % (`bulk_create`) | se remplirait si les images s'écrivaient par paquets |
   | reader, partition | rien (MusicXML d'un bloc) | utile à la fin |
   | reader, texte | texte OCR cumulé page par page, en cache | se remplirait avec l'existant ; risque : la mise en forme réécrit le texte |
   | transcriber, correction | texte brut ≤ 1/s ; Whisper a ses segments datés mais ne publie que le texte joint | se remplirait si le moteur publiait ses segments datés ; gestes à verrouiller par étape (locuteurs, cohérence) |
   Ce que la capacité « éditable pendant » demanderait, en briques existantes : démarrer le suivi
   au montage quand un process tourne, relire valeur et contexte à chaque étape finie, et le canal
   de résultats au fil déjà servi à deux briques (`playhead_follow.append_result` /
   `results_since`, `:149-158` — suivi d'objets de l'anonymizer, écriture pendant la lecture du
   transcriber). Aucune sauvegarde de page n'est bloquée par un traitement en cours (garde
   `edit_lock.stale_edit` seulement) : la capacité devra le dire.
   **Question de Fabien du 2026-12-13 (soir), après le 2ᵉ concile** : *« Je ne suis pas sûr. On a mis
   en place les briques UI composées. La carte d'entrée pourrait être une brique UI composée. Je veux
   des interfaces universelles, génériques et généralistes qui puissent se combiner pour offrir des
   briques UI plus complètes par combinaison. Pas plein des formes d'une même brique UI. […] Dans
   l'idée, je suis plutôt d'accord pour une brique UI à options (détaillée sur Direct, compacte sur
   file d'attente), mais comment on organise ça sur le principe des briques UI combinées et/ou
   imbriquées (empilées) ? »*
   Mesuré le soir même — ce qui existe déjà pour y répondre :
   - la COMPOSITION : `UIBrick.contains` (`surfaces.py:571-577`, 2026-12-08), parcourue par `walk` ;
     seuls l'aperçu et la visionneuse s'en servent (le transport, `:2067`, `:2117`) ; la card est
     déclarée « composition de briques » au §1 (décision du 2026-12-10, ⏳) ;
   - les DENSITÉS : Détaillé / Affiné / Compact sur UN SEUL DOM, seule la mise en page change, aucun
     `{% if design %}` (`wama-card-v3.css:357-365`, §11.6bis) — c'est déjà une « brique à options » ;
     mais la densité est un choix du COMPTE (profil, `accounts 0022`), pas de la place ;
   - la LARGEUR : la card se mesure à SON conteneur (`wama-card-v3.css:293`, paliers 760 / 640 /
     430 px) ; à la largeur du volet (≤ 430 px) ses cinq sections s'EMPILENT (`:348-355`) — une card
     plus haute, pas plus compacte ;
   - une card de file a cinq sections, Entrée · Réglages · Sortie · État · Actions (§11, « Décisions
     ACTÉES ») ; la card d'entrée, gabarit à part (`_new_item_card_v4.html`), en a déjà trois —
     Entrée (ports et modalités), Sortie (résultat en direct, `:385-427`), Actions (« Ajouter à la
     file » / « Lancer », `:438-452`) — et pas de Réglages : la phrase « Réglages : volet de droite »
     (`_settings_hint.html`, règle du 2026-09-28 : la card porte les entrées, le volet les réglages) ;
   - les réglages-clés d'une app sont DÉJÀ déclarés : `chip: True` (`param_schema.py:253`) — au
     Translator, langue source, langue cible, OCR, modèle (`translator_01/params.py`) : la barre « à
     la DeepL », sans contexte de réglage neuf ;
   - le centre et le volet d'une page d'app sont UNE disposition (`volet.py:49-53`) : la file peut
     déjà être glissée dans la colonne du volet (`wama-brick-layout.js:161-193`), jamais essayé ;
     Direct ne déplace rien sur une page disposée (`wama-direct.js:21-22`) ;
   - un AGENCEMENT (`PageLayout`, `common/models.py`) garde places, tailles, piles, briques
     retirées et ajoutées d'une page, et peut en devenir le défaut.
   **Proposition du 2026-12-13 (soir) — UNE brique composée « Card », pas une brique de plus :**
   1. *Une card, cinq parties-briques* : Entrée, Réglages, Sortie, État, Actions entrent au registre ;
      la card les CONTIENT, dans cet ordre. La card d'entrée n'est plus une brique à part : c'est la
      card d'un élément PAS ENCORE CRÉÉ (brouillon), chaque partie en saisie (ports, réglages,
      résultat en direct, « Ajouter » / « Lancer ») ; dans la file, la même card en lecture (nom,
      pastilles, aperçu, bande des étapes, ⚙ ▶ ⬇ ⧉ 🗑). Saisie ou lecture vient de la DONNÉE
      (l'élément existe ou non) : ce n'est pas une option.
   2. *Une seule option, la densité, donnée par la PLACE* : compacte dans la file et dans le volet,
      détaillée dans Direct (les parties côte à côte : Entrée | Sortie, Réglages au-dessus). Même DOM,
      mise en page seule — la règle du §11.6bis, étendue à la card d'entrée ; la densité choisie par
      le compte reste celle de la file.
   3. *La partie Réglages lit les `chip`* : pastilles en lecture dans la file (l'existant), pastilles
      MODIFIABLES dans Direct (un clic ouvre le choix), « Plus de réglages » ouvre le volet. ⇄ se
      déclare au schéma (`swaps_with`) et se rend partout où les deux réglages sont côte à côte
      (pastilles, volet, modale ⚙). Pas de contexte `direct` : ce qui distingue la barre, `chip` le
      déclare déjà — c'est l'écart avec l'avis du concile, qui en créait un.
   4. *Direct = un AGENCEMENT de la page, pas une page à part* : au centre UNE card (le brouillon par
      défaut, ou la card choisie), détaillée ; au volet l'assistant, les réglages complets et la FILE
      en compact (la brique `queue`, déplacée). Choisir une card de la file la montre au centre, avec
      sa page d'édition si l'app en déclare une, sinon son aperçu (règle de Fabien du 2026-12-13) ;
      « + Nouveau » revient au brouillon. Les réglages modifiés sont toujours ceux de la card montrée,
      que son titre nomme : la confusion « prochain travail / card choisie » disparaît. Publier =
      cet agencement sans le cadre de WAMA, la file au volet restant possible.
   5. *Composition ≠ empilement* (la distinction de Fabien, §4) : la card est une composition
      déclarée au registre ; l'agencement de Direct empile des briques dans la page, sans rien
      déclarer de neuf.
   Ce que cela demande, mesuré : (a) les parties en briques, et les deux gabarits de card qui les
   rendent — la card d'entrée garde ses identifiants (contrat, `_new_item_card_v4.html:15-20`) ;
   (b) une densité par PLACE : une option d'emplacement (`BrickSlot.options` existe sur une surface,
   `PanelSlot` n'en a pas), ou un palier de conteneur qui passe la card en ligne compacte sous
   ~430 px au lieu d'empiler ses sections (✅ 2026-12-26, pour les cards de file : « Adaptatif », §11.6ter —
   la place est mesurée, aucune option d'emplacement) ; (c) une partie Réglages dans la card d'entrée, contre la
   règle du 2026-09-28 — à trancher. Ordre proposé : mesurer la file glissée dans le volet, à sa
   largeur ; maquette de la card composée en trois places (file, volet, Direct) sur le Translator et
   le transcriber ; puis le code, en commençant par la partie Réglages. **Décision de Fabien
   attendue** : la card d'entrée = la card en brouillon ; pastilles modifiables dans la card (Direct)
   ou en lecture seule ; Direct comme agencement ; ⇄ quand la source est « Auto ».
   **Réponse de Fabien du 2026-12-13 (nuit)** : *« Sur le principe, je suis d'accord et c'était déjà
   l'objectif d'avoir un seul format de card avec des options d'affichage, de fonctionnement (lot,
   etc.). Je voulais même que la 1ère card de la file d'attente soit une card comme les autres […],
   mais qui soit dans son état d'attente de fichiers. […] Ok pour l'option de densité, mais elle
   existe déjà […]. Le choix se fait dans la file ou là où s'affichent les cards. […] La file compacte
   et la densité compacte des cards seraient complémentaires ? Ce que je proposerais, c'est selon le
   statut, l'état du cycle de la card (pending, lancée, arrêtée, en attente de ressources, etc.), la
   card prendrait la forme correspondante et ses options d'affichage. Attention à pending, je me
   demande s'il n'y a pas 2 sens concurrents : en attente de fichier (card d'entrée) et en attente de
   process. […] N'importe quelle page est une page qui se compose et s'agence avec le panneau des
   briques UI. […] Je me demande si on n'est pas en train de faire 2 pages pour la même chose : la
   page Direct et la page édition ont pratiquement le même usage. […] La page d'édition n'est pas
   forcément une page unique. Elle peut avoir plusieurs onglets, 1 onglet pour chaque sous-process
   […]. Est-ce qu'une brique UI composée peut être composée elle-même d'une brique UI composée ? […]
   Faut-il une distinction entre la page Direct et la page édition, ou est-ce qu'il vaut mieux que ce
   soit une même page ? »* — et : quand on aura fait le tour, l'avis du concile.
   Relu le même soir (ce qui était déjà consigné) : la card « nouveau » au bout de la file, contour
   gris en pointillés « en attente d'entrée », suivant ligne/mosaïque (`MODES_QUEUE_UX.md:11-16`,
   décision de juin) ; le dépôt fait une card BROUILLON, pas d'état de config distinct (§8.5,
   2026-06-29) ; la card d'import « différente des autres → incohérent », à rendre card-like en 1ʳᵉ
   card de la file (§8.6, orientation différée) ; ⚙ et bouton de cycle sur la card d'entrée en
   « attente fichier » (exigence du 2026-08-30) ; un onglet par process dans la page d'édition
   (`WAMA_VISION_COMPLET.md:439-441`, 2026-11-10) et l'édition légère dans les onglets de l'aperçu
   (`:450-457`, 2026-11-19). Aucune note ne disait PENDING ambigu, mais la doc lui donne trois sens
   (`ROUTE:6228` « pas encore lancé, ou son tour n'est pas venu », `:6665` « à composer », et le gris
   « En attente » du §1bis à côté du gris = brouillon du §8.5).
   Mesuré le même soir : la barre de la file porte TROIS réglages d'affichage, gardés au profil —
   disposition (ligne / mosaïque), densité de la card, pile (les cards s'écrasent autour de la
   choisie, 0 à 3 voisines lisibles, 0 = « lamelles seules ») (`common/toolbar.py:67-68`,
   `toolbar/_pile.html:12-29`) : la densité est l'anatomie d'UNE card, disposition et pile la forme
   de la FILE — complémentaires. États (`common/models.py:41-74`) : PENDING = « son tour n'est pas
   venu » ; AWAITING_RESOURCES distinct (2026-09-01) ; un arrêt pose FAILURE + « Interrompu par
   l'utilisateur » (`process_control.stop_instance`, `:233-235`) ; DRAFT « Brouillon » est un état
   d'AFFICHAGE seul, élément non soumis (`utils/state_presentation.py:14-24`). L'aperçu montre la
   card par FACES — Entrée, une par process, Sortie (`preview_utils._process_faces`) — et une surface
   pose ses briques EN ÉCRITURE dans la face d'une étape (`_brick_face`, `:968-989`) : la face lit
   l'élément par la route de données de la surface, rien n'est redéclaré. Une composée peut en
   contenir une autre (`surfaces.walk`, `:605-620`). Une surface par nature de fichier, sans onglet
   (`Surface.only`, 2026-11-15).
   **Avis du concile du 2026-12-13, 3ᵉ tour** (six chapeaux, 564 s, couloirs Albert deepseek-v4-flash
   / gemma-4-31b-it / gpt-oss-120b et ILaaS qwen-3.8-27b / gemma-4-31b, arbitre local qwen3.8 qui
   n'a pas siégé ; cinq chapeaux sur cinq ; la conclusion de l'arbitre s'arrête dans l'ordre de
   réalisation, au 2ᵉ point) :
   - **Une seule card (unanime)** : la card d'entrée = la card de la file en état Brouillon ; ses
     ports deviennent son Entrée en saisie, la densité de la barre s'y applique, sa forme suit son
     état. Risque : ne pas miniaturiser les vrais champs de saisie en Compact (§8.6) ; il manque une
     maquette de son repli en Affiné et Compact. L'intuition : le résultat en direct de l'actuel
     Direct doit être DÉPLACÉ, pas perdu.
   - **États (unanime)** : Brouillon (« il manque : … », geste humain attendu) ≠ En attente (son tour
     n'est pas venu) ≠ En attente de ressources ; pas d'état « arrêtée » stocké, un libellé dérivé
     de l'échec et de sa raison. Risque : deux gris trop proches — bordure ou icône distincte.
   - **File au volet (partagé, 2 contre 3)** : les faits et les idées veulent la même brique `queue`
     réglée (pile + Compact) ; l'intuition, les bénéfices et la critique une liste d'une ligne propre
     au volet. L'arbitre retient la même brique, prototype à ~360 px exigé, la réponse à un rendu
     illisible étant un RÉGLAGE de la brique, jamais une seconde.
   - **Direct et édition (unanime)** : UNE page « de la card » par faces (Entrée · un par process ·
     Sortie), ouverte sur l'Entrée pour un brouillon, sur la face du process édité par le ✎ ; la
     visionneuse = la même chose en modale, en lecture. Nom partagé : « Édition » (intuition),
     « Atelier » (bénéfices, critique), garder « Direct » pour l'instant (faits, retenu par
     l'arbitre). Risque : une face n'a porté qu'UN cas de briques de surface (le mixeur) — vérifier
     qu'une surface entière s'y attache sans perte.
   - **Composées imbriquées (unanime)** : oui ; il manque à une brique le contrat d'une surface
     (lecture, écriture, process périmé, routes) — un seul objet déclare, l'autre le référence ;
     l'intuition demande de régler d'abord la mise à jour au fil des pages d'édition.
   - **Ordre (arbitre)** : la card unique → les états → la page par faces → la file au volet → les
     composées.
   Défauts : le chapeau des idées n'a pas pu lire le code (un chemin refusé) et affirme à tort une
   card de largeur fixe (elle suit son conteneur), une densité gardée côté navigateur (elle est au
   profil), une URL `mode=` et un rafraîchissement par websocket que WAMA n'a pas.
   *Relu après le concile* : (1) la « liste d'une ligne » de la minorité EXISTE dans la même brique —
   la pile à 0 voisine, « lamelles seules » (`_pile.html:29`), réservée aujourd'hui à la disposition
   en ligne ; c'est elle qu'il faut essayer au volet avant toute vue propre ; (2) « qui déclare » est
   déjà tranché par le code : la SURFACE déclare, la face la référence par sa route de données
   (`_brick_face`) — la page de la card n'a pas à faire d'une surface une brique, elle monte les
   briques que la surface déclare pour chaque face ; (3) supprimer `_new_item_card_v4.html` veut dire
   en faire l'Entrée en saisie de la card, identifiants gardés (contrat, `:15-20`), pas le réécrire.
   **Décision de Fabien attendue.**
   ✅ **Le Speak ramené à « Ajouter à la file » — 2026-11-29** : l'arrêt de la capture REMPLIT le
   port « En direct » de la card (audio, texte entendu, phrases horodatées), il ne crée plus rien ;
   le bouton commun « Ajouter à la file » l'envoie à la route que la capture désigne
   (`save_realtime`). Une SOURCE à la place du fichier de travail, donc la même obligation :
   `input_slots` ajoute le port `live` au groupe du port de travail (`needs`), la brique des ports
   tient la capture (`WamaInputSlots.holdLive` / `heldLive`, `portFilled`), et
   `WamaApp.addToQueue` la poste avec les champs de l'envoi quand aucun fichier n'est joint — un
   fichier ET une capture sont refusés avant tout envoi. Une nouvelle prise remplace la
   précédente ; l'état se dit aussi sous Speak, dans la card, qui suit l'onglet « Direct ». Gardes :
   `tests_catalogues.LivePortComesFromAnAppCapabilityTest` (obligation), `tests_designation_js`
   (capture tenue puis vidée), `tests_card_lot_from_files.AddToQueueTest` (route de la capture,
   refus des deux sources) — quatre contre-épreuves rouges ; scénario `common.capture.ui` (rien
   d'envoyé à l'arrêt, « Ajouter » actif une fois enregistré, envoi au clic). ~~⏳ La zone du texte
   en direct (`#transcriberLive`) reste écrite par la page du transcriber, sous la file~~ → soldé
   le 2026-12-01, ci-dessous.
   ✅ **La card DÉPLIÉE d'une app temps réel — 2026-12-01** (Fabien : « que les applications qui ont
   du temps réel, comme le Synthesizer, le Transcriber, le Translator, aient une petite interface
   dédiée — pour le Translator, un équivalent de l'interface de DeepL » ; à la question « la card
   elle-même ou une brique à part ? », **la card dépliée**). Une seule façon d'entrer, donc pas de
   seconde saisie : dans « Direct », la card d'entrée v4 se DÉPLIE en deux volets — l'entrée à
   gauche (ses onglets de ports : texte, fichiers, voix), le RÉSULTAT EN DIRECT à droite ; dans la
   file, elle reste celle d'avant.
   - La zone du résultat (`[data-wama-live-result]`, `_new_item_card_v4.html`) est rendue par la
     card, lue des deux capacités d'app DÉCLARÉES, jamais d'un nom d'app : `instant_preview`
     (`instant_result_url` — la zone instantanée sous la consigne y est DÉPLACÉE, `wama-instant.js`
     inchangé) et `has_live_input` (le port « En direct » de `input_slots`, `ports_have_group`). Une
     app sans l'une ni l'autre garde sa card à l'octet de rendu près (un conteneur de plus, sans
     effet). « Copier » le résultat = le geste commun `WamaApp.copyText`.
   - Le transcriber y écrit ce qu'il entend, dans la zone de SA card trouvée depuis son bouton
     Speak (`WamaInputSlots.resultZone`, `[data-live-output]`, `[data-live-state]`) : la page ne
     passe aucun id, le texte d'attente nomme le bouton de la card (`live_label`) — revérification
     du 2026-12-01, la page passait deux ids et ce texte ; `#transcriberLive`, sous la file, est
     RETIRÉ. Dans la file, la zone du micro
     reste repliée tant que rien n'est capté (`is-idle`, `WamaInputSlots.wakeResult` au démarrage).
   - Le dépliage est le geste de Direct (`wama-direct.js`, `unfold` : classe `is-unfolded` posée
     à l'arrivée dans Direct, retirée au retour dans la file ou quand la disposition prend la card),
     la mise en page celle des ports (`wama-input-slots.css` : deux colonnes, une sous 768 px).
   Gardes : `tests_catalogues.LivePortComesFromAnAppCapabilityTest` (zone du micro, ids),
   `tests_instant_result.InstantResultCardTest` (le résultat instantané en seconde colonne),
   `tests_designation_js` (`wakeResult`) — trois contre-épreuves rouges ; scénario
   **`common.direct_tab`** étendu (11 gestes : la première app qui déclare un résultat en direct se
   déplie dans Direct, résultat MESURÉ à droite de l'entrée, puis reprend sa forme dans la file ;
   contre-épreuve : dépliage retiré de la copie servie → rouge).
   ⏳ Restent, dans cet ordre : (1) les **langues dans le volet du résultat** (« Français ⇄
   Anglais » de DeepL) — des réglages du volet, à monter dans l'en-tête de la zone SANS second
   champ pour la même valeur (la question est la lecture commune d'un sous-ensemble du schéma) ;
   (2) le **Synthesizer** : il ne déclare aucun temps réel — sa lecture EN FLUX (restée ouverte
   avec la voix de l'assistant) le ferait entrer par `instant_preview`, le résultat étant alors un
   lecteur audio (la zone lit la nature de SORTIE de l'app). *Rouvert par Fabien le 2026-12-01*
   (« le temps réel pour le Synthesizer a du sens », contre l'aperçu de voix qui l'avait remplacé) ;
   concile du jour (cinq agents, Albert et ILaaS, relecture croisée) : **unanime pour « Écouter » en
   flux** — le volet du résultat dit le texte ENTIER dès le premier son, par la voix en flux de
   l'assistant (`/tts/stream`, `TTSBackend.synthesize_stream`), et remplace l'aperçu de voix ; ni
   re-synthèse à chaque frappe (coût, cacophonie), ni « chaque phrase dite au fil de la frappe »
   (raffinement, plus tard). Conditions relevées : vitesse et hauteur DANS le flux (aujourd'hui
   appliquées au seul fichier fini — sans cela, retour de l'écart que le 2026-09-28 avait retiré),
   moteurs lourds dits tels quels (premier son après la première phrase), coût d'une écoute hors
   file. ⚠ L'arbitre tiré ce jour-là (un petit modèle) a inventé un outil et n'a rien tranché : les
   cinq avis seuls font foi. ✅ **Décidé par Fabien et codé le même jour** — le Synthesizer
   DÉCLARE `instant_preview` (`APP_CATALOG`, manifeste) ; la zone du résultat lit la NATURE de sortie
   déclarée (`output_types` → `ports.entry.result`, tag `input_slots` — aucun nom d'app) : un SON se
   demande au geste « Écouter » (`wama-instant.js`, mode `listen`, canal de parole commun
   `WamaApp.Speech` : `claim` coupe toute autre voix, `stream` joue au fil de l'eau ; un second clic
   arrête), un texte suit toujours la frappe. La route `synthesizer:instant` dit le texte ENTIER par
   la chaîne de la synthèse (`text_for_speech`, cascade des réglages, `resolve_tts_model`,
   `speaker_wav_for`, `speech_render.speech_options` — partagé avec le fichier) et la réponse en
   flux COMMUNE (`common/tts/streaming.speech_stream_response`, celle de la voix de l'assistant
   aussi). **Vitesse et hauteur dans le flux, sans calcul** : mesuré, `audio_processor._change_speed`
   et `_change_pitch` font la MÊME opération — relire les échantillons à `fréquence × facteur` puis
   rééchantillonner ; annoncer au lecteur `X-Sample-Rate = fréquence × vitesse × hauteur` rend donc
   exactement le son du fichier. ⚠ ⏳ `decision:vitesse-et-hauteur-du-son` Constat à trancher (Fabien) : la « vitesse » change aussi la
   HAUTEUR, contrairement à sa docstring (« sans changer le pitch ») — c'est vrai depuis toujours, du
   fichier comme du flux. L'aperçu de voix du volet est RETIRÉ (R266). **Revérification du même
   jour** (relecteur au contexte neuf) : le flux ne découpait qu'aux PAUSES — pauses à 0, tout le
   texte partait d'un bloc vers kokoro (tronque au-delà de 400 car.) — et ignorait le dialogue de
   Higgs, deux défauts que l'alignement du 2026-09-28 avait fermés pour l'aperçu. Ramené : le flux
   dit les SEGMENTS du fichier (`speech_render.speech_segments`, la limite par moteur) avec le même
   silence entre eux (`segment_gap`), un service appelé par segment
   (`streaming.speech_stream_response` accepte la liste) ; les options Higgs passent par le client
   du flux comme par celui du fichier (`tts_stream_via_service`), les champs du volet sont NOMMÉS
   pour que `WamaParams.read` les poste. Le contrat du flux se lit une fois au navigateur
   (`WamaApp.Speech.streamRate`, assistant et « Écouter ») ; la carte du Studio (`compose_only`)
   n'a pas de zone de résultat. ⏳ **Convergence** : la vue `synthesizer.views.instant` est écrite à
   la main (une app RÉELLE) ; le générateur, lui, appelle la glu `tasks.instant_result(item)` et
   laisse passer la réponse en flux qu'elle rendrait (`views_gen`, 2026-12-01) — la jumelle
   `synthesizer_01` a son trou de glu (marche B), à combler en y portant cette vue. ✅ **Aligné le
   2026-12-01/02** (Fabien : « il faut aligner ») : la vue réelle a la forme générée — réglages de la
   cascade sur un élément non enregistré, puis la glu `speech_render.listen_response(item)`, que la
   jumelle appelle depuis son `instant_result` (mesuré : même flux des deux côtés). ✅ *(relevé du
   2026-12-26 : soldé le 04/12 (`ac32ce5da`), le refus d'une valeur vaut partout où un réglage
   s'écrit.)* Reste un écart :
   le refus d'un nombre illisible (`schema_refusals`) n'existe que dans l'app réelle — le générateur
   ne l'émet dans AUCUNE de ses vues ; c'est là qu'il s'ajoutera, pour toutes à la fois. Mesuré au navigateur (serveur jetable, compte de test) : Direct déplié,
   « Écouter » → 200 `audio/L16`, « Arrêter » pendant, retour à « Écouter » à la fin ; à froid, un
   moteur LOURD tiré par « auto » (Coqui XTTS, ~40 s de chargement) dépasse le délai de 60 s et le
   refus se dit dans la zone. ⏳ (3) le Translator n'existe qu'en
   jumelle (`translator_01`) : il hérite de tout ceci sans une ligne, et sera la première app
   réelle « à la DeepL » quand il sera promu.
7. **Les fichiers injectés d'une card doivent pouvoir se REMPLACER** (4ᵉ message, 30/08) :
   aujourd'hui on ne peut remplacer ni le fichier de travail ni la référence d'une card
   existante — dupliquer permet « mêmes entrées, autres réglages » mais JAMAIS « autres
   entrées, mêmes réglages ». Position (Claude, à valider) : **tant que la card est PENDING,
   l'entrée est un paramètre du process comme les autres** — remplaçable par les mêmes zones de
   rôle que la card d'entrée (drop / médiathèque / filemanager sur la zone concernée) ; après
   exécution, « remplacer l'entrée » = une NOUVELLE passe → c'est la duplication (qui gagne
   donc ses deux directions) ou le manifeste de pipeline (ex-« de PROCESS », précisé le 2026-09-15,
   `WAMA_APP_GENERATION_ROUTE.md §10.6` ; `WAMA_MANIFEST_ARCHITECTURE`,
   proposition du même jour — la duplication PAR DESCRIPTION, où remplacer les entrées est
   l'usage nominal). Le domicile UI du remplacement est la section Entrée de l'exigence 8.
   🔄 *Revu le 2026-11-25* (remarque de Fabien : les entrées d'une card ne sont pas remplaçables) :
   la position « après exécution = dupliquer » est dépassée par le modèle de pipeline (`ROUTE §4.3`,
   STALE « son entrée a été remplacée ») ; proposé — et soutenu à l'unanimité par le concile —
   remplaçable à tout moment SAUF pendant l'exécution, le résultat devenant PÉRIMÉ et restant
   lisible. ✅ *(relevé du 2026-12-26 : confirmé par Fabien le 26/11 (`4f6b1b79e`).)* Confirmation de
   Fabien attendue ; plan et avis : `INPUT_MODEL_MATCHING §6.13`.
8. **Modale ⚙ et inspecteur : sections EXPLICITES Entrée / Réglages / Sortie** (même message),
   comme les cards v3 — avec accordéons, Entrée et Sortie REPLIÉS par défaut (la place aux
   réglages), mais rouvrables pour re-modifier. Position (Claude) : oui, et c'est UN geste de
   brique — la modale est GÉNÉRÉE (`WamaParams.settingsModal`) et le schéma de params déclare
   DÉJÀ la section champ par champ (`chips_by_section` s'en sert pour les chips de card) : les
   10 apps héritent d'un coup, aucune modale à réécrire par app. La section Entrée est aussi le
   domicile du remplacement de fichiers (exigence 7) — même anatomie partout : card, modale,
   inspecteur disent Entrée/Réglages/Sortie dans le même ordre.
   *Précisé le 2026-09-15 → `WAMA_APP_GENERATION_ROUTE.md §10.6` point 5.1* : la card porte une
   instance de pipeline — la zone Réglages devient **une ligne par process** (état, ▶ pour le lancer
   seul, ⚙ généré de son schéma, case s'il est optionnel), générée de la définition du pipeline.

#### Les charges à absorber — ce que les 12 cards portent DÉJÀ

| # | Charge | État mesuré | Ancres |
|---|---|---|---|
| 1 | **Modalités d'entrée** : dépôt/clic · dossier récursif (8/12) · URL (avec ou sans bouton) · médiathèque (`MediaPicker`) · lot · live/Speak (transcriber seul) · slot référence typé (3/12) · **manifeste de pipeline** (à venir — ex-« manifeste de PROCESS » ; précisé le 2026-09-15 : un pipeline de 0..N process, vide compris, `WAMA_APP_GENERATION_ROUTE.md §10.6` ; l'importeur est une modalité de la card, précision Fabien 30/08, `WAMA_MANIFEST_ARCHITECTURE.md §8` ; même geste que le fichier de lot : dépôt + détection structurelle + aperçu) | brique commune, la v3.5 change leur PRÉSENTATION (mini-onglets) | `wama/common/templates/common/_new_item_card.html` |
| 2 | **Prompt** primaire (5/12 : composer, synthesizer, avatarizer, imager ×2) + compteur de mots et zone droppable (avatarizer seul) + **prompt négatif** (imager, en zone d'extension) | doctrine écrite : « dans la CARD, pas dans le volet » | `_new_item_card.html:76-77` |
| 3 | **Réglages inline** : voix/vitesse/titre + **aperçu SSE de la voix** (synthesizer) ; **sélecteur de modèle avec Auto** + aide `WamaModelHelp` (imager ×2) | via `extra_zone_template`, sans contrat — 2 apps ont DÉJÀ des réglages dans la card, sans ⚙ | `wama/synthesizer/templates/synthesizer/_new_item_extra.html` ; le gabarit `_model_zone` de l'imager (retiré le 2026-09-28, R80) |
| 4 | **Sélection visuelle d'actif** : galerie d'avatars (grille cliquable) | seul cas du parc | la zone d'extension de l'avatarizer (retirée le 2026-09-29, R82) |

> ⚠ **État au 2026-09-28** (la table ci-dessus est le relevé du 30/08) : ligne 3 résorbée pour
> l'imager — `_model_zone.html` est RETIRÉ, modèle et prompt négatif au volet (§11.11 Étape 3 (c),
> REMOVAL_LEDGER R80) ; l'aperçu de voix du synthesizer est au volet et sur la chaîne commune
> (Étape 3 (b), R79), sa zone ne porte plus que le TITRE — une entrée. Restent 3 zones
> d'extension, mesurées : synthesizer (le titre), avatarizer (la galerie — Étape 3 (d)) et
> enhancer (`_audio_batch_bar.html`, qui n'est plus que la barre de lot COMMUNE avec un 2ᵉ jeu
> d'ids et sa couleur : absorbable par `show_batch_bar` + `batch_bid`, comme la card vidéo de
> l'imager — non fait, hors périmètre de l'étape 3).
> ⚠ **2026-09-29** : ligne 4 résorbée — la galerie de l'avatarizer est devenue l'onglet Avatar de
> la médiathèque, ouvert par la tuile de son port `work_image` en card v4 (Étape 3 (d),
> REMOVAL_LEDGER R82). Restent 2 zones : synthesizer (le titre) et enhancer.
> ⚠ **2026-09-30** : enhancer résorbé (R84, `enhancer/index.html:119-120`) — reste la seule zone
> du synthesizer (le titre). *(Ajouté le 2026-10-31.)*
| 5 | **Enrichissement ✨** : brique 2-états complète (champ `user`/`processed`, barre « voir mon prompt / revenir / ré-enrichir », endpoint générique, pipeline langue→traduction→enrichissement→réf→RAG, kill-switch + préférence user) | ⚠ **la brique n'émet AUCUN déclencheur** : le seul vrai bouton ✨ est FABRIQUÉ par l'imager ; composer et anonymizer attachent la brique **sans pouvoir la déclencher** | `wama/common/static/common/js/wama-prompt-enrich.js` ; `wama/common/utils/prompt_pipeline.py` ; `wama/imager/static/imager/js/input_card.js` |
| 6 | **Chips de mots-clés suggérés** : brique commune + modèle `PromptKeyword` (tronc commun `user=None` + perso, 7 catégories, accordéon, insertion/retrait dans le prompt, glossaire préservé verbatim à l'enrichissement) | **adoption 1/10** (imager) ; le point de montage est bricolé en JS par l'app — la brique card n'offre AUCUN slot chips | `wama/common/static/common/js/wama-prompt-chips.js` ; `wama/media_library/models.py` |
| 7 | **Appariement entrée⇄modèle** : modèles incompatibles désactivés avec raison, slots requis/suggérés surlignés, gate de lancement, chips retirables, slots non-fichier déclaratifs | 7/10 adoptent, mais **3 seulement rendent l'état DANS la card** (imager ×2, composer) — 4 l'affichent au volet, 2 fabriquent l'élément en JS ; **1 seul** (imager) pilote le bouton primaire via `onState` | `wama/common/static/common/js/wama-input-match.js` |
| 8 | **Détection batch** : extension (`txt/md/csv`) → garde MIME → **arbitrage serveur par le CONTENU** (`count=0` ⇒ fichier de travail) ; 1 seul fichier peut être descripteur ; refus ligne-à-ligne visible | ~~ids FIXES ⇒ **une seule barre par page** (d'où le clone `_audio_batch_bar.html` de l'enhancer, hors brique)~~ ✅ **résorbé le 2026-09-08** : `WamaBatchImport({idBase})` + `batch_detect_bar.html` paramétré (`bid`, `label`) — la voie audio de l'enhancer inclut la barre commune, le clone a disparu ; l'URL saisie passe par le MÊME pipeline (`ingestText`) dans les 10 apps | `wama/common/static/common/js/batch-import.js` ; `wama/common/templates/common/batch_detect_bar.html` |
| 9 | **`data-wama-depot`** : `cree` (défaut, 9/12) vs `attache` (imager ×2, avatarizer) — ce que FAIT un dépôt | décision à re-poser par rôle en v3.5 (un dépôt en zone batch ≠ zone travail) | `_new_item_card.html:59-68` |
| 10 | **Repli/dépli** : dépliage au clic en-tête, au focus/saisie du prompt (`data-nic-primary`), au survol drag ; `deployed=True` (imager seul) | le mécanisme qui répond à « l'espace du prompt » existe DÉJÀ ici | `wama/common/static/common/js/wama-new-item-card.js` |
| 11 | **RAG + fichiers de référence dans la pipeline de prompt** : hook RAG data-gaté (`rag=True`, « aucune app ne l'active à ce jour ») ; hook `reference_files` → compréhension de fichiers, no-op tant qu'aucune app ne déclare `reference_field` | les DEUX points d'accroche existent, 0 app branchée — le slot référence v3.5 a son hook serveur PRÊT | `wama/common/utils/prompt_pipeline.py` ; `wama/common/utils/app_metadata.py` |
| 12 | **Filemanager → card** : menu « Envoyer vers » (croise `input_extensions` × registre serveur des importeurs) + drag jstree (déplie la card repliée au survol) | **le payload n'a PAS de rôle** (`{path,name,mime}`) : le rôle est décidé côté serveur PAR EXTENSION (`import_to_imager` : txt⇒prompt_file, image⇒référence) ; avatarizer et composer n'ont AUCUN importeur (prompt-primaires) — ✅ depuis le 2026-12-26 « Envoyer vers » ouvre leur page, le fichier joint au port de sa nature (`send_to.attaching_apps` → `WamaImport.arrive`) ; le vocabulaire de rôle EXISTE et n'est pas branché (`_ports_for_category` de `wama/common/utils/intake.py` rend « quel PORT de quelle app ») | `wama/filemanager/static/filemanager/js/filemanager.js` ; `wama/filemanager/views.py` |

#### Positions de conception (Claude, 2026-08-30 — à valider avec la spec v3.5)

- **Les zones par rôle se GÉNÈRENT des ports déclarés** — depuis le 30/08 les slots sont déclarés
  (`inputs[]` de domaine, `ROUTE §S2bis.6 (b)`) : la v3.5 n'invente pas ses zones, elle rend les
  ports (travail/référence/prompt + lot). Une zone par port, libellé du port, accept dérivé.
- **Le D&D par rôle = ajouter le PORT au contrat d'import** : côté menu, « Envoyer vers ‹app› ›
  ‹port› » servi par `_ports_for_category` (déjà écrit, aucun consommateur UI) ; côté événements,
  un champ `role` dans les payloads. Ça résorbe du même geste les deux trous mesurés : avatarizer
  et composer sans importeur (leur fichier est une RÉFÉRENCE — le contrat actuel ne sait pas le
  dire), et le rôle deviné par extension côté serveur.
- **L'espace du prompt** : le prompt est la cellule PRIMAIRE de la card brouillon des apps
  génératives ; elle grandit au focus (mécanisme `data-nic-primary` DÉJÀ acquis) + autosize (déjà
  dans `wama-prompt-enrich.js`) avec max-height. La règle « hauteur constante » vaut pour les
  onglets de MODALITÉ, pas pour l'édition du prompt : c'est la card entière qui se déploie, comme
  aujourd'hui. En mosaïque : tuile normale repliée, dépliage = passage temporaire pleine largeur.
- **⚙ + cycle : OUI, et les mécanismes existent** — ⚙ ouvre `WamaParams.settingsModal` sur les
  défauts persistés (`user_settings`) : exactement ce que les chips « Réglages » de la maquette
  affichent sans permettre de l'éditer ; le bouton de cycle suit son contrat d'états, INACTIF
  tant que les entrées requises manquent — le gate existe déjà (`wama-input-match.js`, gate de
  lancement + `onState`, piloté par l'imager). ⚠ Nuance à spécifier : pour les apps
  `depot_cree='cree'` le dépôt crée immédiatement — le ▶ de la card brouillon n'a de sens qu'en
  mode « attache » (ou devient « créer + démarrer » ce qui est déjà dans la barre batch).
- **Absorber les extra-zones par la DÉCLARATION, pas par un hook** : les 4 `extra_zone_template`
  sont le symptôme (aucun contrat, 4 natures) ; la v3.5 doit offrir les cases que ces zones
  comblaient — réglages rapides (miroir de N params déclarés), sélecteur de modèle (option de
  card déclarée), galerie (slot « actif visuel » déclaratif) — sinon les 4 apps resteront
  imprortables vers la v3.5.

### 11.9 SPEC card d'entrée v3.5 (PROPOSITION dérivée des exigences §11.8 — à valider par Fabien)

> Écrite le 2026-08-30 pour que le chantier ait sa cible AVANT l'itération de maquette. Rien
> d'implémenté. Pilote : `converter_01` (généré), puis confrontation aux 4 apps à extra-zones.

**A. La clé structurante — RÔLES en zones, MODALITÉS par zone.** La maquette actuelle aligne
des mini-onglets de modalité (📄 📚 🔗 🎙 🗂) À PLAT : c'est un axe unique là où il y en a deux.
La v3.5 les sépare :
- **une ZONE par RÔLE déclaré** (générée des ports : travail / référence(s) / prompt — plus
  le lot, qui est un rôle de la card, pas un port). Libellé du port, accept dérivé, chips des
  fichiers attachés (retirables, `WamaInputMatch`) ;
- **les MODALITÉS sont les gestes d'alimentation d'UNE zone** : dépôt/clic, dossier,
  médiathèque (filtrée par l'accept DU RÔLE — exigence 5), URL, filemanager (D&D par rôle —
  exigence 1). Chaque zone les offre ; plus de bouton global au rôle implicite ;
- ~~3 modalités transverses « parce qu'elles créent »~~ ⚠ **RECTIFIÉ par Fabien (30/08, 5ᵉ
  message) — la bonne classification est remplir / créer, et RIEN ne lance** :
  · le **MANIFESTE DE PROCESS remplit la card** (toutes zones + réglages) — modalité de
    remplissage, à ceci près qu'elle remplit la card ENTIÈRE et non une zone ; il ne lance
    jamais (doctrine « jamais d'apply auto », déjà actée) ;
  · le **LIVE 🎙 remplit aussi** — en **2 TEMPS explicites (décision Fabien)** : le clic
    AMORCE (card créée/armée, la preview guide : *« effectuez vos réglages, ou réglages par
    défaut, puis lancez »*) ; c'est **▶ qui démarre réellement** l'enregistrement et la
    transcription — l'utilisateur peut régler AVANT. Léger coût d'usage, gain d'explicite ;
  · seul le **LOT crée** (N cards) — et le fichier batch DE MANIFESTES crée N cards remplies.
  ⇒ **Règle unifiée qui en sort : toute modalité REMPLIT ou CRÉE, aucune ne LANCE — le
  lancement est toujours le 2ᵉ temps (▶), pour toutes les modalités sans exception.**

**B. Anatomie** = les 5 sections de toute card v3 : **Entrée** (les zones de rôle du A) ·
**Réglages** (chips des défauts persistés `user_settings` ; miroirs rapides DÉCLARÉS —
l'absorption des extra-zones, D) · **Sortie** (format attendu, ~ETA apprise) · **État**
(Brouillon) · **Actions** : **⚙** (modale des défauts — exigence 4) + **▶ cycle** (inactif
tant que les entrées REQUISES manquent — gate `WamaInputMatch`/`onState`, déjà piloté par
l'imager ; sur les apps `depot_cree='cree'` le dépôt en zone travail crée immédiatement, le ▶
du brouillon ne vit que sur les apps « attache »).

**C. Le prompt** (apps génératives) : cellule primaire, dépliage au focus (`data-nic-primary`
acquis) + autosize, max-height — la règle « hauteur constante » vaut pour les bascules de
modalité, pas pour l'édition (exigence 3). Slots NATIFS sous le prompt : chips de mots-clés
(`wama-prompt-chips`, plus jamais montées par l'app) et **déclencheur ✨ porté par la brique**
(`wama-prompt-enrich` gagne son bouton — ferme le défaut « attaché sans déclencheur »).
*(🔄 2026-10-04 : option `trigger: true` de la brique, adoptée par composer et imager ;
l'anonymizer ne la passe pas encore — vérifié le 2026-10-31, cf. « Défauts SILENCIEUX » §11.10.)*
↳ *(relevé du 2026-12-26 : sa modale la passe depuis le 24/11 (`bd1ddbb29`, `settings_modal.js`) ; reste
son volet.)*

> ⚠ **D est DÉPASSÉ pour les réglages — décision de Fabien du 2026-09-28** (précédée du retrait
> des miroirs voix/vitesse du synthesizer le 27/09, `ffb7db6a`) : **la card porte les ENTRÉES, les
> RÉGLAGES vivent au volet et dans la modale ⚙** — un seul domicile, inter-mondes. Plus de
> `quick=True`, plus de sélecteur de modèle dans la card. Règle complète et sous-étapes :
> §11.11, « Étape 3 ». Ce qui reste vrai de D : la galerie d'avatars n'est pas un type de case
> spécial — c'est la modalité Médiathèque du port de TRAVAIL (`work_image`).

**D. Absorption des 4 extra-zones par la DÉCLARATION** (le risque de blocage mesuré §11.8) :
réglages rapides = liste de N params DÉCLARÉS `quick=True` (synthesizer voix/vitesse/titre) ;
sélecteur de modèle en card = option DÉCLARÉE (imager, avec Auto + `WamaModelHelp`) ; galerie
d'avatars = slot « actif visuel » déclaratif (modalité médiathèque spécialisée) ; aperçu voix
= affordance de preview de la zone référence. L'`extra_zone_template` reste le repli des
spécificités non déclarables — mais chacune de ces quatre a désormais une case.

**E. Génération** : `templates_gen` émet tout le A-D depuis ports + capabilities + params —
zéro littéral par app. Préalables DÉJÀ livrés le 30/08 : slots par domaine, émission du slot
référence, importeur filemanager des jumelles. Préalable RESTANT : le contrat d'import par
rôle (payload `role`, menu « Envoyer vers ‹app› › ‹port› » via `_ports_for_category`).

**F. Itération de maquette à faire AVANT le code** (skill frontend-design chargé à ce
moment-là) : zones de rôle + les 3 exemples manquants — card en ÉCHEC (due depuis §11), card
LIVE (REC pulsant + chrono dans la preview), card-modèle aux slots vides (file importée sans
fichiers, `ARCHITECTURE §8`).

### 11.10 CARD D'ENTRÉE v4 — la proposition (2026-08-30, demandée par Fabien : « une v4
prometteuse » ; les cards de FILE restent v1/v2/v3 — v4 ne nomme que la card d'entrée)

> Le problème posé : *« la difficulté n'est plus dans le fonctionnement mais dans la
> présentation avec toutes les modalités — rendre les choses limpides et explicites. »*
> La réponse v4 tient en une phrase : **une ligne par rôle, un seul geste, la détection fait
> le reste** — et on SUPPRIME les mini-onglets de modalité (l'étude v3.5-brouillon mélangeait
> les deux axes, cf. la rectification du A).

```
┌─ Nouvel élément ─────────────────────────────────────────────── ⌄ ─┐
│ [ Décrivez ce que vous voulez générer…                    ✨ ] 🏷   │  ← prompt (apps génér.)
│ Entrée                                                             │
│  🎞 Fichier de travail   ⟨glissez, cliquez… ou ✎⟩      📚 🔗 🗂 🎙  │  ← 1 LIGNE = 1 RÔLE
│  🎼 Mélodie (référence)  ⟨melodie_demo.mp3 ✕⟩          📚 🔗       │     = 1 vraie dropzone
│ Réglages  ⟨whisper l-v3⟩⟨fr⟩⟨diarisation⟩              Sortie ⟨.docx⟩⟨~ETA⟩ │
│ État  Brouillon — il manque : fichier de travail       [⚙] [▶ Lancer] │
└────────────────────────────────────────────────────────────────────┘
```

1. **Une SLOT-ROW par rôle déclaré** (générée du port) : la ligne EST la dropzone — libellé du
   port, chip du fichier attaché (✕ retirable) ou invite, et en bout de ligne les modalités DE
   CETTE zone en icônes discrètes : 📚 médiathèque (ouverte PRÉ-FILTRÉE par l'accept du rôle),
   🔗 URL, 🗂 dossier, 🎙 live (seulement sur la ligne travail des apps à capacité live). Le
   D&D filemanager a enfin une cible visuelle PAR PORT ; l'appariement teinte la ligne requise
   (ambre) / suggérée (cyan) — brique existante.
2. **Aucune affordance pour lot et manifeste** — c'est ça, la limpidité : on DÉPOSE sur la
   ligne travail, la détection structurelle reconnaît un fichier de lot ou un manifeste de
   process (mécanisme batch-detect existant, étendu) et ouvre le bandeau d'aperçu. Un geste
   unique, expliqué APRÈS coup par l'aperçu, plutôt que N boutons à comprendre AVANT.
   ⚠ *Dépassé le 2026-09-29 (rectifié le 2026-10-20)* : le **fichier de lot** a désormais son
   onglet (« Lot », §11.11, adoption du 29/09), pour qu'un fichier de lot ne se confonde jamais
   avec un fichier de travail TEXTE — la subtilité qui tient proprement les natures et formats
   d'entrée. Le LOT lui-même n'a pas changé de sens : une card mère et ses cards filles, qu'il
   vienne d'un fichier de lot ou de plusieurs fichiers de travail (détail : la règle du §11.11 G).
3. **Deux temps partout** (règle du A) : la card d'entrée ne lance jamais rien. La ligne
   d'État dit toujours OÙ on en est et CE QUI MANQUE (« il manque : fichier de travail » /
   « armé 🎙 — réglez puis lancez » / « prêt ») ; ▶ est le seul lanceur, inactif tant qu'un
   requis manque.
4. **Une seule grammaire visuelle partout** : la même slot-row sert la section Entrée de la
   MODALE ⚙ et de l'inspecteur (exigence 8) et donc le REMPLACEMENT des fichiers d'une card
   PENDING (exigence 7), et la card-MODÈLE d'une file importée sans fichiers (slots vides =
   les mêmes lignes, invites actives). L'utilisateur n'apprend qu'un objet.
   🔄 *Au 2026-10-20* : aucune modale ⚙ d'app ni inspecteur ne porte encore cette section Entrée
   (`wama-params.js` ne fait que LIRE les onglets d'une card, `filePorts`). ✅ Son PREMIER
   consommateur est livré le même jour : la modale des cards d'entrée du Studio, qui rend la v4 de
   l'app branchée avec le volet à côté (`STUDIO_VISION.md §Entrées du Studio`). Ce qu'elle a coûté à
   la v4 COMMUNE : la variable `compose_only` (la card désigne et retient sans rien créer : tout se
   joint, pas de barre de lot) et `WamaInputSlots.wire`, exposée pour une card rendue après le
   chargement. La même pièce servira la section Entrée des modales ⚙ des apps (§11.8, exigences 7
   et 8) — ⏳ ce geste-là reste à faire.
5. **Densités** : la card d'entrée suit v1/v2/v3 comme les autres (sections nommées) ; en
   Compact les slot-rows se condensent en chips sur une ligne.

⏳ ~~Prochain geste : l'itération de MAQUETTE (F ci-dessus)~~ — **FAITE le 2026-09-04**,
`docs/card_designs/card_v4_maquette.html` ; ce qu'elle ajoute au texte ci-dessus est en §11.11.

#### Défauts SILENCIEUX relevés par le balayage (à corriger indépendamment de la v3.5)

> **État au 2026-10-31 (revérifié au code)** : ✅ **1** soldé le 2026-09-05 — le canal de dépôt se
> DÉCLARE par `data-wama-depot` sur la card commune, `filemanager:filedrop` n'a plus de
> consommateur (`filemanager.js:1945-1958`). 🔄 **2** — la brique a gagné son déclencheur
> (option `trigger: true`, 2026-10-04, `wama-prompt-enrich.js:22,106-108`), adoptée par le composer
> (`composer/js/index.js:102`) et l'imager (`input_card.js:103`, `settings_modal.js:63`) ; ⚠
> **l'anonymizer attache encore sans `trigger`** (`anonymizer/js/queue.js`, `initInspector`,
> `settings_modal.js:108`) et aucun gabarit de l'anonymizer ne porte de ✨ — reste vrai pour lui.
> ✅ **3** soldé le 2026-09-08 — `idBase` (`batch-import.js:52-57`), cf. ligne 8 du tableau §11.8.

1. `wama/filemanager/static/filemanager/js/filemanager.js:1780` route l'imager vers l'événement
   `filemanager:filedrop`… **qu'aucun JS de l'imager n'écoute** (seuls avatarizer et
   cam_analyzer ont un listener) : glisser un fichier du filemanager vers la card imager ne fait
   RIEN, sans un mot.
2. `WamaPromptEnrich` attaché sans déclencheur chez composer et anonymizer (le ✨ n'existe que
   chez l'imager, fabriqué par l'app) — soit la brique gagne son bouton, soit ces attaches sont
   décoratives.
3. La barre batch commune est mono-instance par construction (ids fixes) — le clone audio de
   l'enhancer en découle ; une v3.5 par rôle devra la paramétrer par instance.

### 11.11 CARD D'ENTRÉE v4 — la ZONE DE PREVIEW (proposition Fabien du 2026-09-04, maquettée)

> Le trou que §11.10 laissait, relevé par Fabien : *« la card_v4 a son gabarit, mais pas de zone
> de preview »*. Toutes les cards de FILE en ont une ; la card d'entrée n'en avait aucune. Sa
> proposition : cette zone existe, et **les boutons de modalité y basculent leur champ d'import**
> au lieu de s'étaler. **Maquette : `docs/card_designs/card_v4_maquette.html`** (autonome, aucun
> CDN — c'est elle qui vaut validation, pas ce texte).

**A. La zone de preview de la card d'entrée est une 4ᵉ FACE, pas un composant neuf.**
`wama/common/utils/preview_utils.py:879-898` (aiguillage par `?side=` ; `RESERVED_SIDES` l.632 —
lignes recalées le 2026-10-31) sert déjà trois faces — `input` / `during` /
`output`. La card d'entrée est simplement l'état où aucune des trois n'a de contenu. La nommer
**`compose`** et lui donner ses pixels ferme le cycle : **compose → input → during → output, une
seule zone, quatre temps**, la même grammaire que les cards de file. Corollaire : la question
« où va le live ? » n'en est plus une — l'exigence 6 (§11.8) est servie sans surface dédiée, le
live ne change pas de zone, il change de face.

**A bis. 🔴 LA v4 EST LA v3.5 PLUS CETTE ZONE — pas une refonte** (rectification Fabien, 05/09).
La `.preview` **existe déjà** en v3.5 (`docs/card_designs/card_v3.5_maquette.html:112`) : pleine
largeur (`grid-column: 1 / -1`), variante `.recap`, trois faces « récap dès l'ajout → process
pendant → résultat après ». **Seule la card d'entrée ne l'avait pas.** La v4 la lui donne, et
n'invente rien d'autre : grille à 5 sections, liserés, densités, barre, ordre des boutons —
tout est conservé.
⚠ **Une 1ʳᵉ maquette (04/09) est partie d'une page neuve et a SUPPRIMÉ les mini-onglets.**
Double erreur : Fabien avait écrit « **en plus** des boutons de modalités » dès son premier
message, et la zone existait déjà. *Une v4 se DÉRIVE de la v3.5 ; on ne redessine pas ce qui
est déjà dessiné.*

**B. Les ONGLETS deviennent des PORTS, et la preview montre les MODALITÉS** (décision Fabien,
05/09 — la formulation retenue, après deux essais inférieurs) :

| geste | ce qu'il choisit | où il vit |
|---|---|---|
| **1ᵉʳ — l'onglet** | le **PORT** : travail · référence · en direct — plus, à droite, l'onglet du **fichier de lot** (depuis le 2026-09-29 : jamais un port, il remplit des cards entières) | les `.mtab` de la v3.5, cellule Entrée |
| **2ᵉ — la tuile** | la **MODALITÉ** : Importer · Médiathèque · URL | **toutes visibles d'un coup** dans la preview |
| **3ᵉ — la vue** | le contenu bascule sur l'import choisi | la même preview, hauteur constante |

🔴 **Pourquoi le PORT d'abord — l'argument qui tranche** : *la modalité utile n'est pas la même
selon le port*. Sur `travail` la modalité naturelle est le dépôt ; sur `référence`, c'est la
médiathèque ou l'URL. Une rangée unique de modalités imposerait le même ordre aux deux. Et
l'enchaînement **travail → référence est chronologique**, alors qu'un axe modalité ne l'est
pas. La maquette rend les deux ordres visibles côte à côte.

⚠ **ORDRE DES TUILES CONSTANT — décision de Fabien, 2026-10-01** (elle remplace l'ordre PAR PORT
ci-dessus ; le choix du port d'abord tient). Mesuré ce jour-là : le port de travail montrait
Importer · Médiathèque · URL, le port de référence Médiathèque · URL · Importer — vu sur le
Writer et le composer. *« À l'usage, ça embrouille que l'ordre change. »* Ordre retenu sur
**tous** les ports : **Importer · Médiathèque · URL** — de gauche à droite, du plus proche au
plus distant (le poste, puis WAMA, puis le web) et du plus courant au plus rare, ce qui réduit
le déplacement de la souris pour le geste le plus fréquent. Un port qui n'a pas une modalité
la saute, sans réordonner les autres. Domicile : `common/_new_item_card_v4.html`.

⚠ Ports déclarés (`studio_node_ports()`) : anonymizer · converter · describer · enhancer ·
reader · transcriber = **1** · avatarizer, synthesizer, composer = **2** · imager = **3**.
**Jamais plus de 2 ports FICHIER** — donc jamais plus de 3 onglets.
⚠ *Relevé du 2026-09-05, dépassé* (rectifié le 2026-10-20) : les onglets suivent l'union des
modèles et grandissent avec eux — l'avatarizer a gagné « Objet 3D » le 2026-09-30 (TalkingHead,
voir l'adoption plus bas), soit **3 ports fichier** (`work_audio`, `work_image`, `work_object3d`),
plus l'onglet du fichier de lot. La borne reste celle du §6.6 d'`INPUT_MODEL_MATCHING` (« seuil
d'onglets » : aucun, motif du « … » à reprendre).

**B bis. IMPORT = UN SEUL GESTE — `drop` et `folder` fusionnent** (décision Fabien, 05/09).
Qu'il s'agisse d'un fichier, de plusieurs, d'un dossier ou de plusieurs, **le geste utilisateur
est le même** : déposer (explorateur Windows ou filemanager), ou cliquer et choisir. La
distinction n'a jamais été qu'une **contrainte technique interne** — un `<input type="file">`
natif ne sait pas offrir « fichiers OU dossiers » dans le même sélecteur, il en faut deux — et
elle avait été transformée à tort en choix d'INTERFACE. Côté dépôt il n'y a même pas de
contrainte : `WamaFolderImport.collect()` (`wama-folder-import.js:59-73`) traverse **déjà** un
drop mêlant fichiers et dossiers, récursivement. Une seule tuile **Importer** ; les deux inputs
restent cachés derrière elle.

🔴 **Ce qui distingue un port d'une modalité, et la preuve** — un port a un **rôle fixe** ; une
modalité **traverse les rôles**. Mesuré dans les 12 inclusions actuelles : le même champ URL
alimente le **fichier de travail** chez le transcriber (`url_label='ou depuis une URL'`) et la
**référence** chez l'imager (`'ou image de référence par URL'`) et le composer (`'ou mélodie
depuis une URL'`). Un port ne peut pas changer de rôle selon l'app — donc **l'URL est une
modalité**. Idem pour le **lot** : ni port ni modalité, mais une **nature** du fichier déposé sur
le port travail, reconnue après coup par la détection structurelle (§11.10-2).
⚠ Et la **référence EST un port** (`reference_melody`, `reference_image`, group `reference`) —
pas une modalité : c'est ce qui donne son 2ᵉ onglet à composer, imager et synthesizer.

**C. Hauteur CONSTANTE, contenu qui s'y adapte** (accepté par Fabien le 04/09). La preview
garde la même hauteur quels que soient le port et la modalité ; ce qui déborde **défile à
l'intérieur** (médiathèque, liste de fichiers, aperçu de lot, texte live). **Mesuré sur la
maquette : 94 px pour les 4 vues, sans exception.** La card ne saute jamais. Le **prompt reste
le seul élément autorisé à grandir** (§11.9 C) — il est dans les sections, pas dans la preview.
*Un DOCUMENT déposé sur la cellule de saisie (2026-12-15, décision de Fabien, geste commun de
toute card — `wama-input-slots.js`, `wireDocumentDrop`)* : un port qui se verse (son onglet de
fichiers existe) reçoit le document tel quel ; une consigne, ou un contenu pris en saisie seule,
reçoit son TEXTE (`common:document_text` ; outil de l'assistant `read_document_text`). Jamais un
lot (`REMOVAL_LEDGER R300`, ex-geste de l'avatarizer seul).

**D. Le LIVE est un PORT, pas une modalité** (décision Fabien, 05/09). « En direct » n'est pas
une façon de fournir le fichier de travail — c'est une **source alternative** à ce fichier. Il
prend donc sa place parmi les onglets, et sa modalité unique **ARME** (le clic arme, ▶ démarre :
la règle des deux temps du §11.9 A, sans exception). ⚠ Il lui faut sa **déclaration** : il est
encore le littéral `show_live` (transcriber seul). Le lecteur existe désormais — la condition
« jamais une déclaration sans consommateur » est levée. *(✅ soldé le 2026-09-28 — Étape 2 plus
bas, capacité `has_live_input`, `app_registry.app_has_live_input` ; revérifié le 2026-12-26.)*

**D bis. Le RÉSULTAT INSTANTANÉ est une capacité, pas une modalité** (décision Fabien du
2026-10-16 : le Translator « à la DeepL », *« sinon, on perd le côté instantané »*). Sous la
consigne, la card montre ce que l'app rendrait — PENDANT la frappe, sans rien mettre en file. Même
patron que le live : une capacité d'app DÉCLARÉE (`instant_preview`, manifeste → catalogue →
`app_registry.app_instant_preview` → tag `instant_result_url`), jamais un littéral de page — le
nom que la spec du manifeste réservait depuis le 2026-06-17 (`WAMA_MANIFEST_SPEC`,
`WAMA_APP_CONVENTIONS §2bis.3`) sans l'avoir défini ; écrit d'abord `has_instant_result`, renommé
le jour même à la revérification (deux noms pour une chose). Une
seule source : la route `instant` du manifeste (le validateur exige l'une avec l'autre) ; en
dérivent la vue (`views_gen` — la glu joue sur un élément NON enregistré, réglages par la cascade
de l'ajout, saisie postée sous `instant_text`), sa route (`urls_gen`) et le trou de glu
`instant_result(item)` (`tasks_gen`). Brique : `wama-instant.js` (délai de saisie, seule la
DERNIÈRE réponse s'affiche, saisie vide = zone vide). Gardes : `tests_instant_result`.
Les réglages du volet ne sont postés que si la card nomme leur hôte (`data-instant-params`) ;
sinon la cascade lit les réglages enregistrés. ✅ 2026-10-19 : la card v4 le pose quand la page lui
passe `instant_params_id`, et le générateur le passe pour une app `instant_preview` (son hôte
`<app>PanelParams`).

**E. Preview ou liste — la règle qui tranche.** La preview d'un *média* n'a de sens qu'à **un
seul fichier** (miniature / onde / extrait, + `↻` qui **remplace** — exigence 7, jusqu'ici
impossible). À **N fichiers**, la sous-division rend une **liste de chips retirables** qui défile
— même cadre, même hauteur. Et le **lot** trouve enfin un domicile **par card** : la détection
ouvre son aperçu *dans la zone* (N lignes reconnues, M refusées) au lieu du bandeau
`batch_detect_bar.html` — qui n'est plus mono-instance depuis le 2026-09-08 (`bid`/`idBase`,
défaut n°8 résorbé) : la v4 peut le rendre par card sans le cloner.

**F. Ce que la maquette montre en plus** — les états que §11.10.F réclamait et qui n'existaient
nulle part : card en **ÉCHEC** (la preview n'annonce plus la sortie, elle **explique** la cause —
§11.4-6), port **LIVE armé** (deux temps), **card-MODÈLE aux ports vides** (file importée sans
fichiers, `WAMA_MANIFEST_ARCHITECTURE §8`) ; plus les 2 géométries (§4 — en mosaïque les tuiles
de modalité s'empilent) et le repli en v2 (§11.6, mécanisme **déjà écrit**,
`wama-new-item-card.js:55-59`).

#### G. MATRICE PORT × MODALITÉ — mesurée le 2026-09-05

> Demandée par Fabien (« pour être sûr, il faudrait faire la cartographie complète »). Croise
> ce que l'app **DÉCLARE** (`studio_node_ports`) et ce que son gabarit **ACTIVE** (les
> littéraux `show_*` des 16 inclusions réelles). C'est l'ÉCART entre les deux qui instruit.

| app | ports déclarés | import | médiath. | url | live | prompt | lot | extra |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| anonymizer · converter · describer | work | ✓ | ✓ | ✓ | · | · | ✓ | · |
| reader | work | ✓ | ✓ | · | · | · | ✓ | · |
| transcriber | work | ✓ | ✓ | ✓ | **✓** | · | ✓ | · |
| enhancer (image) | work | ✓ | ✓ | ✓ | · | · | ✓ | · |
| enhancer (audio) | *le même* | ✓ | ✓ | · | · | · | · | ✓ |
| avatarizer | work + prompt | ✓ | ✓ | ✓ | · | ✓ | ✓ | ✓ |
| composer | prompt + ref_melody | ✓ | ✓ | ✓ | · | ✓ | ✓ | · |
| synthesizer | prompt + ref_voice | ✓ | ✓ | · | · | ✓ | ✓ | ✓ |
| imager (image) | work + prompt + ref_image | ✓ | ✓ | ✓ | · | ✓ | ✓ | ✓ |
| imager (vidéo) | *les mêmes* | ✓ | ✓ | ✓ | · | ✓ | · | ✓ |

**Lecture de la matrice — RECTIFIÉE par Fabien le 05/09.** J'y avais lu « quatre écarts » ;
trois n'en étaient pas. La règle qui les dissout, et qu'il faut garder :

> 🔴 **Le LOT n'a PAS de port, et n'en aura jamais : c'est le GESTE qui le crée.** L'utilisateur
> dépose un ou plusieurs fichiers sur le port `travail` ; **plusieurs fichiers d'un coup = un
> lot**, un fichier de lot reconnu = un lot. C'est la reconnaissance du geste, automatique, qui
> instancie le lot (§11.10-2, mécanisme `batch-import.js` existant). Chercher un « domicile
> déclaré » au lot revenait à vouloir déclarer un effet.
>
> ⚠ **Précisé par Fabien le 2026-10-20 — LOT et FICHIER DE LOT ne sont pas la même chose.** Le
> **lot** est le RÉSULTAT : une card mère et ses cards filles. On l'obtient par DEUX voies, qui
> donnent la même chose — un **fichier de lot** (une ligne = une card, `BATCH_FORMAT.md`) ou
> **plusieurs fichiers de travail** déposés d'un coup (regroupés par `consolidateUrl`,
> `wama-import.js:418-433`). L'onglet que la card v4 a gagné le 2026-09-29 est celui du
> **fichier de lot** : il sert à ne jamais confondre un fichier de lot avec un fichier de travail
> TEXTE, la subtilité qui tient proprement les natures et formats d'entrée. Il ne retire rien à
> la règle ci-dessus. Le Studio suit la même règle (`STUDIO_VISION.md §Entrées du Studio`) : le
> pipeline tourne une fois par élément du lot, quelle que soit la voie.
>
> ✅ **Tenue aussi sur une card qui JOINT depuis le 2026-11-03** (signalé par Fabien sur le
> composer : de plusieurs fichiers glissés, seul le dernier restait). Le port principal (le seul
> `multiple`) garde TOUS les fichiers du dépôt, de l'arbre comme du poste (`WamaApp.inputEntries`) ;
> la face « fichiers » les liste, retirables, et annonce le lot ; « Ajouter à la file » crée un
> élément par fichier, consigne, réglages et autres ports communs, puis les regroupe
> (`addToQueue({consolidateUrl})`). Un réglage que l'entrée propose (`default_from`, la durée) n'est
> pas posté tant que le port tient un lot : chaque élément prend la valeur de SON fichier, sauf si
> l'utilisateur touche le réglage. ~~Un port de travail secondaire ou de référence tient un
> fichier~~ → ✅ **2026-11-18 (Fabien : « je dois pouvoir glisser plusieurs partitions, plusieurs
> fichiers MIDI »)** : un port prend plusieurs fichiers quand son JETON le déclare (`multi`,
> `app_modes.INPUT_TYPES` — tout fichier de travail, la partition comprise ; pas un résultat
> existant ni une référence), le secondaire comme le principal : `input multiple`, et le lot vient du
> port qui en tient plusieurs, l'autre port commun à chaque élément. Deux ports chargés chacun de
> plusieurs fichiers sont REFUSÉS avant tout envoi (rien ne dit comment les apparier). L'outil
> d'ajout de l'assistant lit la même déclaration (`generic_runner.work_arguments`) et refuse de même
> (`tool_api._arrival`). Un port à un fichier en tient UN, et NOMME ce qu'il écarte (`WamaApp.keptByPort`). Un nouveau dépôt REMPLACE le contenu du port : il
> n'accumule pas. Scénario `<app>.attach_lot` (chaque port multiple, 2026-11-18 ; un port dont le témoin ne remplit
> pas les attributs exigés — l'objet 3D riggé de l'avatarizer, `app_attribute_verdict` — est DIT non
> mesuré) ; garde `tests_card_lot_from_files`. Une app qui joint un port à la main (`extraFields`)
> le cache à la brique : l'avatarizer déclare donc ses ports d'avatar dans `ports` (2026-11-18).

1. ~~Aucun port pour le lot~~ → **normal**, cf. la règle ci-dessus. La colonne « lot » de la
   matrice mesure un littéral de gabarit (`show_batch_bar`), pas une déclaration manquante.
2. ~~Le composer sans port `travail`~~ → **normal** : le composer exige `prompt` + `référence`
   (mélodie), et sa dropzone sert les **fichiers de lot** — c'est-à-dire des lignes de
   prompts. Le rôle est explicite : c'est le port `prompt`, alimenté par lot.
3. ~~enhancer/imager à deux inclusions pour un jeu de ports~~ → **trou de PORTAGE**, pas de
   déclaration : ces deux apps ne sont pas terminées d'être portées (`PROJECT_STATUS` §portage).
   Le lot y est inclus dans la dropzone comme partout ; les différences entre leurs deux cards
   (pas de lot en vidéo, ni URL ni lot en audio) sont des restes de gabarits manuels, pas des
   intentions. **Normal tant que le portage n'est pas fini.**
4. **Le `live` est un littéral** (`show_live`), or la v4 en fait un **port** : il lui faut sa
   déclaration (cf. D). → **le seul vrai écart** de la matrice. *(✅ soldé le 2026-09-28 — Étape 2,
   `has_live_input` ; vérifié le 2026-10-31.)*

#### ✅ LIVRÉ le 2026-09-04 — la brique, et sur le bac à sable SEUL

| pièce | fichier |
|---|---|
| gabarit v4 | `wama/common/templates/common/_new_item_card_v4.html` |
| bascule de modalité | `wama/common/static/common/js/wama-input-slots.js` (`WamaInputSlots`) |
| hauteur constante + géométries | `wama/common/static/common/css/wama-input-slots.css` |
| slots dérivés des ports | tag `input_slots` — `wama/common/templatetags/wama_actions.py` |
| adoption | `wama/common/manifests/codegen/templates_gen.py` (émission des jumelles) |

🔴 **L'isolement est MESURÉ, pas supposé** : `templates_gen` est le seul consommateur de la
v4 ; les 10 apps en place gardent leur inclusion **littérale** de `_new_item_card.html` dans
leur propre `index.html`. Smoke du 04/09 : `/converter_01/` rend **1 slot, 4 modalités**,
`/converter` rend **0 slot** (inchangée), et la grille de conformité du converter **reste à
100 %**. Contrôle central : **hauteur du slot = 96 px pour les 4 modalités**, zéro erreur JS.

⚠ **Cette brique implémente le modèle du 04/09, pas celui de B/B bis/D ci-dessus** (les
onglets de port, les modalités toutes visibles, la fusion import). Elle est **à reprendre**
avant toute adoption plus large — ce qu'elle a déjà prouvé, et qui reste vrai, c'est
l'ISOLEMENT : on peut faire évoluer la card d'entrée sur les seules jumelles sans toucher aux
10 apps.

🔴 **DÉBRANCHÉE du générateur le 2026-09-05** : trois gestes nocturnes tombaient sur la
jumelle avec cette 1ʳᵉ v4 — `url_import` (champ URL dans un pane inactif), `folder_import`
(pas de lien `#<id>Btn`), `batch_import` (pas de `#batchTemplateLink`). **Une card d'entrée
qui ne passe pas les gestes de la v3 ne peut pas la remplacer, même en bac à sable.**

#### ✅ v4 REFAITE et REBRANCHÉE le 2026-09-06 — dérivée de la v3, selon B / B bis / D

Mêmes fichiers, réécrits : `_new_item_card_v4.html` (dérivé de `_new_item_card.html`, mêmes
ids, mêmes contrats), `wama-input-slots.js` (onglets de port → face modalités → face fichiers ;
**n'envoie rien et ne câble pas la dropzone** : `WamaImport` ou le JS d'app le font, comme en
v3), `wama-input-slots.css` (hauteur constante 96 px, tuiles empilées en mosaïque, repli en v2),
tag `input_slots` (une entrée par port fichier + le port `live` si déclaré ; `drop`+`folder`
fusionnés en `import`).

| ce qui se voit | mesuré |
|---|---|
| onglets = **ports** (« Entrée · requis », « Image de référence ») | `converter_01` 1 onglet · `imager_01` 2 onglets |
| modalités du port actif **toutes visibles** : Importer (= la dropzone, avec « ou un dossier » et « gabarit de lot »), Médiathèque, **URL = son champ** | `['import','library','url']` sur travail ; **`['library','url','import']` sur référence** — l'ordre inversé, l'argument de B rendu visible |
| bascule sur les fichiers attachés : chips retirables, compteur sur l'onglet, `‹ modalités` | 2 fichiers → face `files`, 2 chips, « · 2 » ; hauteur **96 px avant et après** |
| card « attache » : le fichier entre dans l'input du port, `WamaInputMatch` pose sa chip | `imager_01` : image du temp → port référence → chip + face fichiers, zéro erreur |
| **les 8 gestes nocturnes** de `converter_01` | **8/8** (ui, import, batch_import, url_import, folder_import, send_to, duplicate_delete, clear_all) |

⚠ Un choix de forme, fidèle à la décision ② : la modalité URL **est** son champ dans la tuile
(visible d'un coup, aucune bascule pour saisir) ; la bascule de la preview sert aux fichiers
attachés. C'est aussi ce qui garde le contrat des scénarios (`Page.fill('#…Url')` sans clic).
✅ *2026-11-23* — la modalité URL du port de travail principal n'est plus un littéral de page
(`url_input_id`) : elle se DÉRIVE de `WAMA_INGEST` du modèle du domaine de la card, à la nature du
port (`source_ingest.port_url_source`, slot `url` d'`input_slots`), et la card qui crée câble son
bouton elle-même (`wama-input-slots.js`, `data-url-lot`). Règle et cas : `WAMA_APP_CONVENTIONS §URL`.

⚠ `imager_01` n'a pas de gabarit généré (le codegen refuse ses vues : file à modèle de liaison,
trou déclaré) — la v4 y est branchée **à la main dans la copie jetable** de la jumelle, ce qui
est exactement son usage. Le `live` reste le littéral `show_live` (déclaration à venir avec son
lecteur — il existe désormais). *(✅ soldé le 2026-09-28 — Étape 2, `has_live_input` ; vérifié le
2026-10-31.)*

**Deux défauts que le bac à sable a révélés en chemin** (c'est son rôle) :
1. **`APP_MODES` est indexé par nom d'app** → une jumelle perdait SILENCIEUSEMENT les
   `inputs[]` de sa source (`composer_01` : 1 port au lieu de 2, `reference_melody` évaporé).
   Corrigé par `sandbox.twin_source()` + repli dans `get_app_modes()`, et `app_registry`
   lit désormais l'ACCESSEUR au lieu du dict. Les 3 autres lecteurs directs restent directs
   — la frontière est écrite dans le code : *un comportement dérivé suit la source, une
   déclaration lue reste littérale*.
2. 🔴 **`wama/imager/models.py:201` — `ForeignKey(User)` SANS `related_name`** : c'est la
   seule FK utilisateur du parc qui n'en a pas, et elle **interdit toute jumelle d'imager**
   (`fields.E304`, clash de `User.imagegeneration_set`) — donc l'app aux **3 ports**, la
   seule à pouvoir tester deux slots FICHIER côte à côte, est la seule intestable.
   ⚠ `manage.py check` tombe en erreur tant que la jumelle existe : `app_sandbox create
   imager` casse le boot. Coût de la correction mesuré : **0 consommateur** de
   `imagegeneration_set` dans tout le dépôt, donc 1 ligne + 1 migration sans SQL réel.
   **Décision de Fabien** — ~~non appliqué de ma propre initiative (modèle d'app en place)~~.
   ✅ **Appliqué le 2026-09-05** : `wama/imager/models.py`, `related_name='image_generations'`
   — la jumelle `imager_01` ne casse plus le boot (vérifié le 2026-10-31).

**G. Reste à trancher avant tout code** :
1. la hauteur de 96 px est un choix de maquette — à confronter à l'écran sur une vraie file ;
2. le **manifeste de process** remplit la card *entière*, pas un slot : il lui faut une place
   propre (bandeau au-dessus des slots ?) ;
3. les **4 `extra_zone_template`** (galerie d'avatars, sélecteur de modèle imager, réglages
   rapides synthesizer, aperçu de voix) doivent trouver leur case déclarative (§11.9 D) — sinon
   ces 4 apps ne seront pas portables vers la v4.
   ⚠ **Précision du 2026-09-28** : cette question est DÉJÀ tranchée par §11.9 D (`quick=True`,
   option de modèle déclarée, case « actif visuel », aperçu de voix au port de référence) — le
   travail est de l'IMPLÉMENTER (`quick` n'existe pas encore dans `param_schema.py`).
   ↳ *(relevé du 2026-12-26 : caduc, la décision du 28/09 (les réglages vivent au volet et dans la
   modale) a retiré les réglages de la card, donc `quick` ; il n'est à construire nulle part.)*

#### ✅ Étape 1 du plan du 2026-09-28 — les modalités DÉSIGNENT au lieu de recopier

Plan validé par Fabien le 2026-09-28 (0 → 5 : constats, pointage de la médiathèque, port `live`,
§11.9 D, mesure des 96 px, adoption app par app). L'étape 1 est livrée, côté serveur et navigateur :
- **une désignation** (`<champ>__designated`) arrive par la MÊME vue d'upload qu'un dépôt, avec
  l'état du volet, et se POINTE (`media_paths.received_inputs`) — 7 apps « crée », les ports des
  apps « attache » (imager, avatarizer, composer, synthesizer), les outils de l'assistant ;
- **la tuile Médiathèque** (v3 et v4) et **le glisser depuis l'arbre** désignent
  (`WamaApp.pickFromLibrary`, `WamaImport.handleDesignations`) ; en mode attache la désignation
  rejoint le port (`WamaApp.designateInto`), s'affiche dans la face « fichiers » de la v4 et dans la
  chip de `WamaInputMatch`, se retire par le même ✕ ;
- 🔴 **la tuile Médiathèque de la v4 n'avait JAMAIS rien ouvert** : elle testait
  `global.MediaPicker`, or `const MediaPicker` n'est pas une propriété de `window` — sortie
  silencieuse (même défaut dans `wama-modes.js`). Corrigé à la source (`media-picker.js` s'expose).
  *Une brique « globale » déclarée en `const` ne l'est pas pour qui la lit par `window`.*
- Détail, mesures et gardes : `MEDIA_STORAGE_TIERING §8.2` (note du 28/09) et les tests
  `tests_received_inputs`, `tests_import_contract`, `tests_port_designation`,
  `tests_tool_api_designation`, `tests_designation_js`.

#### ✅ Étape 2 (2026-09-28) — le port LIVE est une DÉCLARATION (D ci-dessus, « le seul vrai écart »)

Capacité d'app **`has_live_input`** au catalogue (transcriber), sur le patron des capacités du
RÉSULTAT (`INPUT_MODEL_MATCHING §6.7`) : déclarée seulement si vraie, exportée au manifeste et
relue (`DECLARED_ONLY_CAPABILITY_FIELDS`). Lue par les DEUX cards — v3 (`live_input_declared` +
`app_id`, le bouton Speak) et v4 (`input_slots`, l'onglet « En direct ») — et le littéral
`show_live` est retiré de la page du transcriber. **Pas un port du studio** : une capture en direct
n'a pas de sens dans un pipeline. Vérifié sur la page RÉELLE : transcriber rend Speak, converter
non. Garde `tests_catalogues.LivePortComesFromAnAppCapabilityTest`.

#### 🔒 Étape 3 — LA CARD PORTE LES ENTRÉES, LE VOLET PORTE LES RÉGLAGES (décision de Fabien, 2026-09-28)

> Question née de l'imager VIDÉO, où le prompt négatif et le choix du modèle vivaient à la fois
> dans la card d'entrée et dans l'inspecteur : *« il faut que ça sorte de la card d'entrée comme
> pour les autres apps […] être aligné et uniforme sur tout le fonctionnement de WAMA
> inter-mondes »*. Elle remplace le §11.9 D pour les réglages.

1. **La card d'entrée porte les ENTRÉES** : ports (travail · référence · en direct), leurs
   modalités (importer · médiathèque · URL · armer) et le prompt. **Les RÉGLAGES** — modèle,
   prompt négatif, voix, vitesse, formats… — **vivent au volet droit et dans la modale ⚙**, un
   seul domicile, générés du schéma dans tous les mondes. La card les MONTRE (section Réglages,
   étiquettes, lecture seule). Précédent : le retrait des miroirs voix/vitesse du synthesizer
   (27/09, `ffb7db6a`). Le prompt négatif est un RÉGLAGE (`INPUT_MODEL_MATCHING §6.1`).
2. **L'utilisateur est prévenu, explicitement** : « Réglages : volet de droite » est écrit dans la
   card d'entrée COMMUNE, jamais par app.
3. **On AJOUTE à la file ; on règle ; puis on lance.** La card créée est modifiable (modale,
   inspecteur) avant tout traitement — c'est la règle des deux temps (§11.9 A : toute modalité
   remplit ou crée, aucune ne lance). Le bouton de la card v4 dit « Ajouter à la file d'attente »,
   jamais « Générer ». ⚠ **Mesuré le 2026-09-28, à corriger au portage** : trois créations
   LANCENT encore le traitement — `composer:generate` (`compose_task.apply_async`),
   `avatarizer:create` (`_generate_avatar.delay`), l'outil `convert_file` (`auto_start`).
   ✅ **2026-09-29** : avatarizer et **composer** soldés — leur bouton dit « Ajouter à la file
   d'attente », la vue ne lance plus, le ▶ de la card lance ; le polling au chargement ne suit
   plus que RUNNING / AWAITING_RESOURCES (un PENDING n'a jamais été lancé). ⏳ **Reste
   `convert_file`**, et ce n'est pas un oubli : c'est un outil de l'ASSISTANT et du Studio, pas
   un bouton. Le Studio le déclare `auto_start` (il saute alors `start_converter`), et le relais
   `relay_next_step` — qui rappelle au modèle « l'ajout n'a rien lancé, appelle start_* » — ne
   reconnaît que les outils `add_to_*` (`_split_triad('convert_file')` rend `None`). Le cesser
   de lancer sans étendre le relais referait le défaut du 23/09 (tâche annoncée lancée qui dort) :
   à faire AVEC le relais, et éprouvé par l'assistant réel.
   ✅ **Soldé le 2026-11-26** (constat ajouté le 2026-12-15) : `convert_file` est retiré, l'outil
   `add_to_converter` est DÉRIVÉ du dépôt de la card (`tool_api._card_creator`, `REMOVAL_LEDGER R250`)
   et ne lance rien ; c'est un outil d'ajout de la triade, donc `relay_next_step` rappelle au
   modèle d'appeler `start_converter`, et le Studio enchaîne le ▶ lui-même (`auto_start` retiré).
4. **Une modalité n'est jamais un port** (précision de Fabien) : la galerie d'avatars est la
   modalité Médiathèque (filtrée sur les avatars) du port de TRAVAIL `work_image` de
   l'avatarizer — ce que sa déclaration dit depuis le 28/08 (`app_modes.py:308-324`, `work_image` l.314-316 — ligne recalée le 2026-10-31).

**Sous-étapes, dans l'ordre (GO de Fabien)** : (a) l'indication commune — ✅ **2026-09-28** :
`common/_settings_hint.html`, inclus par l'en-tête des DEUX cards communes (v3 et v4, donc les
10 apps d'un seul geste), à droite, sans hauteur ajoutée (en-tête mesuré à 21 px au navigateur
sur 6 apps) ; en mode simplifié, où le volet est masqué, la phrase devient « Réglages : ⚙ de
l'élément ajouté ». Garde `tests_catalogues.InputCardSaysWhereSettingsLiveTest` (les deux cards
la rendent, le mode simplifié la bascule, aucune app ne l'écrit à la main) ; (b) titre et aperçu de
voix du synthesizer au volet — 🔄 **2026-09-28, révisé à la mesure** : l'APERÇU est passé au volet
(sous vitesse/hauteur, hors du groupe voix que Higgs masque ; ids conservés, vérifié au navigateur),
la phrase « volet de droite » propre à l'app est retirée. Le TITRE **reste dans la card** : il nomme
l'ENTRÉE (le `.docx` créé du texte par `upload_text`), ce n'est pas un réglage — au volet il
deviendrait une valeur collante appliquée aux éléments suivants. ⚠ **Relevé au passage (Fabien) :
l'aperçu est une mécanique LOCALE**, alignement sur le commun à faire — cf. la note sous cette
liste ; (c) modèle et prompt négatif de l'imager hors de la card, appariement rebranché sur le
select du volet — ✅ **2026-09-28** : le volet portait DÉJÀ le select de modèle (`#model`,
`#panel_video_model`, mêmes options) ; le prompt négatif y gagne sa surface dans les deux domaines
(`params.py`, ids distincts : ce sont aussi les clés du réglage stocké). L'appariement se lie au
select du VOLET — `input_card.js` est donc inclus APRÈS `index.js`, qui le rend — et bloque le
bouton de la card avec sa raison (vérifié au navigateur sur qwen-image-edit et CogVideoX i2v) ; la
création et les deux lots postent le volet entier. **La card de l'imager n'a plus de zone
d'extension** (1 des 4 de §11.8 absorbée) : `_model_zone.html` retiré, et le repli « fichier de
prompts » qu'il portait aussi (REMOVAL_LEDGER R80). Au passage, la porte de grille
`_has_engine_select` lit tous les schémas éclatés — sans quoi les trois critères de l'imager
passaient N/A et son `model_caps_ui` rouge disparaissait ; (d) la galerie d'avatars, avec
l'adoption v4 de l'avatarizer — ✅ **2026-09-29**, en trois paliers :
  - **les ports** : CodeFormer, étape interne de la chaîne, n'ouvre plus de port « fichier de
    travail » (capacité `pipeline_stage`, lue par `app_input_ports`) — les ports de l'avatarizer
    sont `work_audio` et `work_image` ;
  - **la card v4 à plusieurs ports de TRAVAIL** : le premier est le port PRINCIPAL (ids
    historiques, URL, dossier, lot) ; les suivants ont des ids DÉRIVÉS de leur port
    (`<card>-<port>-drop/-input`) et une tuile Importer câblée par `wama-input-slots.js`
    (`data-port-import-self`, qui câble aussi la tuile du port de référence, reliée à rien
    jusque-là). Une app DÉCLARE l'onglet de médiathèque d'un port (`library_natures` du domaine,
    `app_modes.library_nature_for`) ; la tuile y ouvre la fenêtre commune et DÉSIGNE l'asset
    (`pickFromLibrary({designate})` — pointé, jamais téléchargé), comme le glisser depuis l'arbre ;
  - **l'avatarizer en v4** (1ʳᵉ app EN PLACE sur cette card) : la galerie, la zone
    `extra_zone_template` et le bloc avatar du volet droit sont retirés (R82) — l'avatar est un
    fichier joint ou DÉSIGNÉ (le sien, un partagé, un avatar système), posté sous `avatar_upload`.
    `WamaImport` route chaque fichier déposé vers le port dont l'`accept` l'admet : une image
    déposée sur la zone audio rejoint l'avatar et quitte l'audio. Le bouton dit « Ajouter à la
    file d'attente » et **ne lance plus** (point 3 ci-dessus — soldé pour l'avatarizer, puis le
    composer le même jour ; reste l'outil `convert_file`, raison au point 3). Grille 89/94, mêmes trois rouges qu'avant
    (`during_preview`, `backend_routes`, `task_skeleton`) ; les critères `new_item_card` et
    `media_library_slot` reconnaissent la v4. Gestes nocturnes de la card : verdicts identiques
    à ceux du matin. Le NOM d'un avatar reste reçu des lots, du Studio et de l'API de
    l'assistant ; il se RÉSOUT parmi les avatars que l'utilisateur voit et se DÉSIGNE comme depuis
    la card (`MEDIA_STORAGE_TIERING §8.6` D28) ;
  - **la fenêtre médiathèque MONTRE avant de choisir** (demande du 2026-09-29 : « sinon on ne
    sait pas de quoi il s'agit ») : un clic ouvre l'aperçu dans le volet de la fenêtre — le rendu
    INLINE commun (`WamaInspector.renderInlinePreview` : image, vidéo, lecteur audio commun,
    PDF, texte), avec provenance, durée et description ; « Choisir » confirme, un double-clic
    choisit directement. Les vignettes suivent la nature (1ʳᵉ image d'une vidéo, icône par
    famille) — tout ce qui n'était pas une image portait l'icône « fichier audio ». Le type
    d'aperçu est résolu par le serveur (`preview_mime` : le type stocké, sinon celui du
    fichier). Vérifié au navigateur (avatar système, voix de 5 min).

**Adoption v4 par les autres apps (à partir du 2026-09-29)** — relevé fait AVANT de choisir
l'ordre, sur les ports que `input_slots` rend pour chaque app :
- ✅ **2026-09-29, prérequis levé : l'`accept` d'un port = ce que l'app DÉCLARE pour ses
  natures.** Le tag ne traduisait que `image`/`video`/`audio` ; `document`, `archive`, `3d`…
  étaient PERDUS (le port du reader, `document` + `image`, rendait `image/*` : sa card v4 aurait
  refusé les PDF). ⚠ **Première correction FAUSSE, reprise le jour même** (question de Fabien :
  « est-ce aligné avec la philosophie de WAMA ? ») : elle prenait les extensions au REGISTRE,
  donc proposait des formats que la vue d'upload refuse (`accepts_file` vérifie
  `input_extensions`), et elle doublait une règle que le générateur avait déjà
  (`templates_gen.render_index`, 2026-08-30). Règle unique désormais :
  `app_registry.accept_for_types` / `port_accept` — déclaré ∩ natures du port, repli sur la
  nature quand l'app n'en énumère aucune (la mélodie du composer), lue par la card v4 ET le
  générateur (port de travail comme de référence). Un port du RÉSULTAT prend les formats de
  l'évaluation (`reference_extensions`). Gardes : `tests_catalogues.PortAcceptKeepsEveryNatureTest`
  — dont `test_no_v4_card_offers_a_format_missing_from_its_app_extensions`, mesuré sur les 10
  apps (contre-épreuve : 56 échecs si la déclaration est ignorée).
- ✅ **2026-09-29, anonymizer en v4** (2ᵉ app, 1ʳᵉ à un seul port) : un onglet « Fichier de
  travail » (`work_file`, images et vidéos), les littéraux `file_accept`/`show_media_library`/
  `show_url` retirés de la page, ids historiques conservés. Gestes de card rejoués sur 8011 :
  page, import, URL, dossier, lot — tous OK, aucun lancement ; tuile Médiathèque → fenêtre
  commune, 0 erreur JS. Grille inchangée (96 %). La DESCRIPTION des objets à flouter (port
  `prompt`) reste au volet : c'est le réglage du mode Description, pas une entrée de la card.
- ✅ **2026-09-29, onglet « LOT » (décision de Fabien)** — un fichier de lot n'est PAS un port :
  une ligne remplit une card ENTIÈRE (travail, prompt, référence, sortie, réglages,
  programmation — `BATCH_FORMAT.md`), alors qu'un port est l'entrée d'un nœud Studio (⚠ *précisé
  le 2026-10-20* : l'onglet est celui du FICHIER de lot ; le lot, lui, naît aussi de plusieurs
  fichiers de travail — règle du §11.11 G). D'où un
  onglet rendu comme les ports mais tenu À DROITE, dérivé de `has_batch` (tag `lot_slot`),
  jamais dans `studio_node_ports`. Il porte le fichier de lot (TXT·MD·CSV·PDF·DOCX,
  `SUPPORTED_BATCH_EXTENSIONS`) et le gabarit ; la barre de détection reste SOUS la zone (elle
  ne tient pas dans 96 px) et l'onglet bascule dessus quelle que soit la voie qui a apporté le
  lot (événements `wama:batch-shown`/`-hidden` de la brique). Le fichier va à
  `WamaBatchImport.previewFile` : intention DÉCLARÉE (règle 1 de `BATCH_FORMAT` §« Comment
  sait-on… »), donc un `.pdf` de lot passe et un refus se DIT — la voie implicite (fichier posé
  sur le port de travail) reste muette exprès, pour retomber sur l'upload direct. Chaque
  instance s'inscrit sous la base d'ids de sa barre (`WamaBatchImport.instances[bid]`) : la card
  la retrouve sans connaître l'app. Plusieurs fichiers ou un dossier restent au port de travail
  (N fichiers de travail, pas un lot). Le geste nocturne `<app>.batch_import` passe désormais
  par ce champ (`[data-lot-input]`). Gardes : `tests_lot_tab` (gabarit + V8).
  ⚠ *Rectifié le 2026-10-20* : « pas un lot » ci-dessus est faux. Plusieurs fichiers de travail ne
  sont pas un FICHIER de lot, mais ils forment bien un LOT (card mère et cards filles,
  `consolidateUrl`, `wama-import.js:418-433`) — la même chose qu'un fichier de lot, par l'autre voie.
- ✅ **2026-09-29, composer en v4** (3ᵉ app, 1ʳᵉ SANS port de travail) : le prompt au-dessus,
  onglets « Mélodie de référence » (importer, médiathèque filtrée audio, URL) et « Lot ». La
  zone v3 qui recevait lot ET mélodie (`composerBatchDrop`/`batchFileInput`) et son instance
  `WamaImport` sont retirées. Deux trous de la v4 COMMUNE bouchés au passage : le champ URL d'un
  port de référence n'avait PAS d'id (une URL de mélodie tapée là était ignorée — id déclarable
  `reference_url_id`) ; la tuile Importer d'un port prenait n'importe quel fichier DÉPOSÉ
  (`injectFiles` ne regarde pas `accept`) — elle refuse maintenant avec la règle de la voie
  d'import, extraite et exposée (`WamaImport.accepts`, qui lit enfin « tout type » `*/*`
  comme tout). Gestes : mêmes verdicts qu'avant le portage (page, lot OK ; import/URL/dossier
  SKIP déclarés) ; au navigateur, un `.txt` sur la mélodie est refusé avec un message, un `.mp3`
  y entre. Grille : `drag_drop` reconnaît la v4 (comme `media_library_slot`) ; `import_front`
  est NON APPLICABLE à une card v4 sans port de travail (repli, même forme que
  `recursive_import`) — composer 94 %, total 900/941 (un critère vert de moins : exemption
  déclarée, pas défaut).
- ✅ **2026-09-30, reader, describer et converter en v4** (un port de travail chacun ; plus de
  `file_accept`/`show_media_library`/`show_url` dans leur page). L'`accept` de chaque port égale
  EXACTEMENT sa déclaration (mesuré : 8/8, 39/39, 60/60 extensions ; le describer passe de familles
  `image/*`… à la liste déclarée, même couverture). Gestes rejoués sur 8011 (page, import, URL,
  dossier, lot) : mêmes verdicts que la référence prise sur HEAD ; médiathèque → fenêtre commune.
  Au passage : `.reader-drop-zone` (CSS mort, aucun élément) et le survol PROPRE du converter
  (vert + `scale(1.02)`, qui débordait de la zone fixe) retirés au profit du survol commun.
  ⚠ **Métadonnée corrigée à la source** : la v4 affiche la description du jeton, et celle de
  `work_file` disait « Le fichier TRANSFORMÉ… c'est lui qui devient le résultat » — faux pour le
  reader (il LIT) et le describer (il DÉCRIT) ; `work_audio` disait « TRANSFORMÉ (transcription…) ».
  Les deux disent désormais « …que l'app TRAITE : c'est de lui que part le résultat (…) »
  (`app_modes.INPUT_TYPES`), reportées mot pour mot dans les 6 manifestes d'apps concernés.
- ✅ **2026-09-30, REVÉRIFICATION de toutes les voies d'entrée** (demande de Fabien, avant le
  synthesizer) : trois défauts du glisser depuis l'arbre sur la card v4, dont un qui créait des
  éléments à partir d'un lot — corrigés, et le geste qui les voit est désormais au filet
  nocturne (`<app>.tree_drop`). La table voie × mesure vit dans `MEDIA_STORAGE_TIERING §8.6`
  (sous D29-D31) ; ne pas la recopier ici.
- ✅ **2026-09-30, synthesizer en v4** (7 apps sur 10). Décision de Fabien : *« si c'est un
  fichier texte, c'est un fichier de travail […] soit l'utilisateur prompt, soit il glisse un
  fichier de travail. Ça fait la même chose »* — et *« on garde bien aussi le batch. Très
  important »*. Aucun modèle TTS ne déclare de document (il reçoit du texte) : c'est l'APP qui le
  consomme (sa vue d'upload extrait le texte), d'où un port de CARD déclaré par une capacité
  d'app, forme d'`app_result_ports` : `has_text_file_input` → `app_own_input_ports` → onglet
  « Fichier de travail » (les formats déclarés, « requis · ou le texte saisi », champ `one_of` de
  l'autre instance). ⚠ **Pas au Studio** : l'outil `synthesize_text` ne lit que du texte, un port
  document y serait mensonger — ✅ *(relevé du 2026-12-26 : l'outil d'ajout de toute app lit un fichier
  depuis le 26/11 (`2fe4aa8a0`, dérivé du dépôt de la card).)* à ouvrir quand l'outil lira un fichier.
  Le lot reste sous ses
  DEUX formes : onglet Lot, et détection sur la tuile de travail (`batchScope:'each'` — mesuré :
  un lot déposé comme document ouvre la barre, la card bascule seule sur « Lot », rien de créé).
  ⚠ *Rectifié le 2026-12-15 (Fabien : « Un .txt fourni au synthesizer sur son port work […] doit
  être pris comme un texte, pas comme un lot ») : la détection sur la tuile ne vaut plus que pour un
  fichier qu'AUCUN port de la card ne prend (`wama-import.js`, `takenByAPort`) — un document posé
  sur le port de travail est le texte à dire ; le lot entre par l'onglet Lot (`BATCH_FORMAT`,
  « Comment sait-on… »).*
  **Voix de référence : pas d'onglet** (`ports_carried_elsewhere` → `app_ports_carried_elsewhere`) —
  elle se choisit dans `voice_preset` (volet, modale, inspecteur ; « Mes voix » = médiathèque,
  pointée). Un onglet passerait par `voice_reference`, qui PRIME en silence sur le volet : deux
  domiciles pour un réglage (question de Fabien : « vérifier que ça ne fait pas double emploi »).
  ⏳ Proposé, à décider : une source « depuis la médiathèque » dans la modale « Ajouter une voix »
  (aujourd'hui : fichier du poste ou micro seulement). Gestes rejoués : mêmes verdicts qu'en v3 +
  `tree_drop` OK ; prompt → 1 élément sans lancement ; médiathèque → élément qui POINTE.
- ✅ **2026-09-30, AUTO-AJUSTEMENT PAR LES MODÈLES revérifié** (question de Fabien) : les onglets
  viennent toujours d'`app_input_ports` (union des entrées déclarées par les modèles du
  catalogue) — preuve vivante le jour même, l'avatarizer a gagné l'onglet « Objet 3D » avec le
  modèle TalkingHead, sans toucher un gabarit. La SURCHARGE utilisateur (appariement
  `WamaInputMatch` : choisir un modèle ↔ joindre une entrée) mesurée au navigateur : composer,
  une mélodie grise 5 modèles sur 7, la retirer les rend ; reader et anonymizer suivent aussi.
  🔴 **Défaut trouvé et corrigé** : la LIGNE D'ÉTAT (« N modèle(s) désactivé(s) par … — ✕ pour
  les retrouver ») était invisible en v4 — rendue avec `d-none`, que la brique ne lève pas. Elle
  passe sous la zone, masquée par le style comme en v3, et seulement avec un port de référence
  (les apps à port de travail seul portent la leur au volet ; tag `ports_have_group`). Garde
  `tests_catalogues.MatchStatusLineOfTheV4CardTest`.
- 🔄 *(relevé du 2026-12-26 : port « Contexte » livré le 02/12, lu par le Describer (`9bb1b3e97`) ; reste
  le contexte porté par une conversation de l'assistant.)* **Décidé le 2026-09-30, à faire APRÈS le
  portage v4 (session dédiée)** : un onglet
  « Contexte (pour cette tâche) » — port dérivé des modèles qui lisent un contexte long, fichier
  jetable lu au lancement par la brique existante `comprehend_files`, geste « + Ajouter à mon
  RAG » par fichier ; 1er adopteur le describer, puis l'assistant. Domicile : `WAMA_LLM.md`
  (« CONTEXTE JETABLE ») ; geste RAG : `WAMA_MEMORY §9quater`.
- ✅ **2026-09-30, imager et enhancer en v4** (9 apps sur 10 ; reste le transcriber, 3 ports +
  le direct). Prérequis : **le DOMAINE d'une card** — `input_slots(app, card_domain)` →
  `app_registry.ports_for_domain` : les ports gardent les natures que l'`accepts` du domaine
  déclare, et un port GÉNÉRIQUE (`work_file`) cède à un port SPÉCIFIQUE qui couvre les mêmes
  natures (`work_audio`). Nécessaire parce que les tâches des modèles ne nomment pas toujours le
  domaine (enhancer : `upscale`, `audio-enhance`) — le filtre par tâche d'`app_input_ports` n'y
  voyait rien. Variable `card_domain` (pas `domain`, qu'un contexte de page aurait fait fuir).
  Imager : son JS résolvait DÉJÀ l'input d'image (référence si offerte, sinon port de travail) ;
  bouton « Ajouter à la file d'attente » (la création ne lançait déjà rien). Enhancer : la card
  audio garde sa voie de lot (`batch_bid='audioBatch'`) ; la zone `_audio_batch_bar.html` est
  retirée (R84, elle aurait doublé la barre), son accent vert passe par les variables CSS.
  Gestes : mêmes verdicts que la référence v3 ; appariement imager mesuré (une image grise 6
  modèles sur 10, ligne d'état visible). **Deux défauts PRÉEXISTANTS trouvés en mesurant** (le
  geste `tree_drop` couvre désormais TOUTES les cards d'une page et TOUS les modèles de l'app) :
  `enhancer.audio_upload` ignorait la désignation (D32) ; l'aperçu de lot de l'imager lisait une
  image comme du texte (D33) — `MEDIA_STORAGE_TIERING §8.6`. Écart assumé périmé retiré
  (`_ecarts_assumes['imager']`, la tuile v3 n'offrait que .txt/.csv).
  ⚠ Limite notée : sur les cards de l'enhancer, le port n'est pas marqué « requis » — l'obligation
  se calcule sur tous ses modèles, audio et image mêlés ; l'appariement, lui, juge par modèle.
- ✅ **2026-09-30, transcriber en v4 — les 10 apps sont en card v4.** Onglets « Audio de travail »
  (audio ET vidéo), « En direct » (Speak, `has_live_input` — mesuré au navigateur avec un micro
  simulé : le bouton garde son id, la zone de transcription s'ouvre, « Écoute en cours… », 0 erreur,
  aucun élément créé) et « Lot ». **Les ports du RÉSULTAT ne sont pas des onglets** :
  `work_result` / `reference_result` portent sur une card EXISTANTE (`INPUT_MODEL_MATCHING §6.7`),
  leur geste est le menu « … » ; sur une card d'entrée qui crée au dépôt, un onglet ne serait lu
  par rien (la v3 ne les montrait pas). Déclaration élargie : `setting_carried_ports` du matin
  devient **`ports_carried_elsewhere`** (`app_ports_carried_elsewhere`, `{port: porteur}`) — un
  RÉGLAGE (voix du synthesizer) ou un GESTE DE CARD (résultats du transcriber) ; le port reste au
  Studio. Médiathèque : le port prend audio et vidéo, donc la fenêtre ne se filtre pas sur une
  nature — elle s'OUVRE sur l'audio (`library_natures`), comme la v3 la filtrait ; la tuile du port
  principal dit désormais son onglet d'ouverture. Gestes : mêmes verdicts que la référence v3,
  `tree_drop` vert.
- ⏳ **Question ouverte (lots)** : les colonnes du lot nomment des RÔLES (`-i`, `-r`), pas des
  ports — l'avatar de l'avatarizer est `-r` au lot et `work_image` à la card. À terme : des
  colonnes au nom du port, `-i`/`-r` en alias.

#### ✅ La FORME D'ENTRÉE se déduit des ports (décision de Fabien « par port », 2026-10-18 ; câblé le 2026-10-19)

> Le trou transmis par la session Translator (`PROJECT_STATUS §PASSATION 2026-10-17`) : la page de
> `translator_01` n'avait NI saisie NI zone instantanée, parce que le générateur ne connaissait que
> deux formes (« attache = une consigne sans port de travail », sinon dépôt) et que les dix pages
> réelles écrivaient la leur à la main (`depot_cree=False`, `show_prompt=True`). Trois déclarations
> étaient soumises à Fabien ; il a retenu la première : **par port**.

**Ce que « par port » veut dire, sans rien inventer.** Chaque port porte DÉJÀ son obligation :
`required` (exigé par tous les modèles retenus) et `one_of` (« l'un OU l'autre »), calculés par
`app_input_ports` (l'union des modèles) et par les ports que l'app consomme elle-même
(`has_text_file_input`) — ce que l'onglet affiche « requis · ou … » depuis le 30/09. Un port
**SUFFIT À CRÉER** un élément quand il remplit seul toute l'obligation ; un port de référence ne
crée jamais (il guide). La forme s'en déduit, par UNE fonction, `app_registry.entry_form` :

| forme | règle | apps (mesuré sur le catalogue réel, 12 cards) |
|---|---|---|
| **dépôt** | le port de travail principal suffit ; la consigne non → c'est un RÉGLAGE (volet) | anonymizer, converter, describer, enhancer ×2, reader, transcriber |
| **attache** | le port de travail ne suffit pas : le fichier se JOINT, « Ajouter à la file » crée | imager ×2, composer (la consigne suffit), avatarizer (il faut une voix ET un avatar) |
| **mixte** | la consigne et le fichier de travail suffisent chacun | synthesizer, Translator |

Sans obligation déclarée (converter, base sans catalogue, app née d'un manifeste qui n'en dit
rien) : la première entrée est exigée, dans l'ordre des ports, qui suit la priorité
d'`input_types` (l'imager déclare la consigne d'abord).

**Lecteurs — une seule règle.** La card v4 (`input_slots` rend la forme avec ses onglets :
`data-wama-depot` et la consigne en dérivent ; les cinq littéraux des pages sont retirés, un test
refuse leur retour) ; le générateur (`views_gen.card_entry`, sur la facette `ports` du manifeste,
où l'obligation voyage désormais avec chaque port) ; l'entrée principale d'un nœud du Studio
(`app_registry.principal_entry`, lue par `generic_runner` et par `projection` — composer et
synthesizer sortent de `drift`, `INPUT_MODEL_MATCHING §6.10`) ; la grille (`recursive_import`) et
`tests_import_contract`, qui lisaient le littéral. La voie d'import d'une card qui joint lit la
card elle-même : `WamaImport({attach: 'card'})`, jumelle d'`addToQueue({ports: 'card'})` —
adoptée par le composer et l'avatarizer (leur relevé écrit à la main) et par le générateur, dont
une jumelle « attache » émettait jusque-là la voie qui CRÉE.
**Une seule lecture des onglets (revérification du 2026-10-20)** : les deux jumelles relevaient
chacune les panes de la card, et trois autres lecteurs aussi (le réglage lié à un port de
`wama-params`, les slots d'appariement du composer, les ports d'avatar de l'avatarizer). Tous lisent
désormais `WamaInputSlots.filePorts(node)` — `[{id, inputId, zoneId}]`, les onglets FICHIER de la
card, dans son ordre —, servi par la brique qui rend et câble ces onglets (`wama-input-slots.js`).
Et la card v3, qui ne sert plus que la médiathèque, ne prend plus de forme d'entrée de son appelant
(`depot_cree`, `show_prompt` : `REMOVAL_LEDGER` R155).
Gardes : `tests_catalogues.EntryFormComesFromThePortsTest`, `AlternativeRequirementsTest` (le nœud
porte l'obligation — garde du 30/09 INVERSÉE), `tests_codegen_templates.GeneratedEntryFormTest`
(et le test du cover, sorti d'`expectedFailure`), `tests_designation_js` (V8 : `attach: 'card'`
joint sur une card attache, envoie sur une card qui crée ; `filePorts` ; aucune autre lecture des
onglets dans `wama/`, `wama_lab/`, `wama_data/`).

✅ **UNE seule façon de créer une card : le GESTE EXPLICITE (question de Fabien, 2026-11-25 ;
TRANCHÉE le même jour, « Geste explicite »)** — le dossier qui a servi à décider suit, la décision
et ce qu'elle change sont à la fin du bloc. Question d'origine :
*« soit l'utilisateur complète l'entrée de l'app et la card se crée d'office, soit il doit cliquer
sur "Ajouter à la file" […] ça donne deux modes de fonctionnement selon l'app »*. Il envisage les
deux boutons PARTOUT — « Ajouter à la file » (crée, non lancée) et « Lancer » (crée et lance), qui
existaient avant —, la page d'arrivée en exigeant déjà le premier pour le temps réel (§11.8
exigence 6).
**Cartographie mesurée le 2026-11-25** (`input_slots(app, domaine).entry` sur le catalogue réel,
apps et jumelles) — la règle « par port » ci-dessus est UNE fonction, mais l'utilisateur en voit
deux effets :
| ce que fait un dépôt | cards d'entrée |
|---|---|
| CRÉE la card (brouillon non lancé ; un dossier de N fichiers = N cards) | anonymizer ×2 domaines, converter, describer, enhancer ×2, reader, transcriber ; synthesizer et translator (le texte saisi suffit aussi : forme mixte) |
| JOINT le fichier ; « Ajouter à la file » crée | imager ×2 (la consigne suffit, l'image guide), composer (la consigne suffit), avatarizer (il faut une voix ET un avatar), writer (consigne seule) |
Hors card d'entrée, toutes les voies CRÉENT sans ce choix : fichier de lot, URL, « Envoyer vers »,
outil `add_to_<app>` de l'assistant, nœud du Studio (aucune ne lance : `auto_start` du converter
retiré le 2026-11-26, `REMOVAL_LEDGER R250` — constat corrigé le 2026-12-15). Historique : la zone « À valider » (staging) supprimée le 2026-06-29 (§8.5), le
mode temps réel retiré le 2026-08-30.
**Avis du concile du 2026-11-25** (cinq agents, Albert et ILaaS, décideur `synthesis` ; dossier
transmis mot pour mot) — partagé :
- **deux avis pour UN geste explicite** (suppression de la création au dépôt) : un dépôt, même de
  200 fichiers, REMPLIT la card d'entrée, et « Ajouter à la file » crée les N cards d'un clic —
  cohérence (« est-ce déjà une card ? » ne se demande plus), réglage AVANT de créer, aucun
  brouillon parasite ;
- **un avis par NATURE d'entrée** : un événement discret et complet (dépôt, médiathèque, URL) crée
  si le port suffit ; une saisie CONTINUE (texte, micro) reste une ébauche jusqu'au clic — c'est
  presque la règle actuelle plus le temps réel ;
- **deux avis pour garder** la création au dépôt (zéro clic pour le cas simple et les dépôts en
  masse), dont un qui AJOUTE le bouton partout sans retirer le dépôt. Le décideur a retenu ce
  maintien, en proposant aussi les deux boutons partout et un rappel pour un fichier déposé mais
  non ajouté — une synthèse qui ne tranche pas entre les deux.
- **Point ouvert du concile** : la fréquence réelle d'un réglage avant le lancement et le taux
  d'abandon des brouillons ne sont pas mesurés — une card supprimée ne laisse pas de trace en base.
**Position proposée (Claude)** : le geste explicite des deux premiers avis — c'est l'homogénéité
que la philosophie place en premier, le bouton existe de toute façon pour le temps réel, et le
dépôt en masse n'y coûte qu'un clic. La règle « par port » ne disparaît pas : elle dit quand
« Ajouter » et « Lancer » deviennent ACTIFS, plus quand une card naît toute seule. Les autres voies
(lot, URL, Envoyer vers, assistant, Studio) restent des gestes explicites qui créent.
**✅ Décision de Fabien (2026-11-25) : cette position.** Ce qu'elle change :
- un dépôt (fichier, dossier, médiathèque) sur la card d'entrée REMPLIT ses ports, il ne crée plus
  rien — quelle que soit la forme (dépôt, attache, mixte) ;
- la card d'entrée porte partout « Ajouter à la file » (crée, non lancée) et « Lancer » (crée et
  lance) ; ils deviennent actifs quand l'obligation des ports est remplie (`entry_form` : la règle
  « par port » dit QUAND, plus QUOI) ; un dossier de N fichiers donne N cards au clic ;
- le temps réel de la page « Direct » (§11.8 exigence 6) emprunte les mêmes boutons ;
- les voies hors card d'entrée (lot, URL, « Envoyer vers », assistant, Studio) ne changent pas.
✅ **Codé le 2026-11-25, même jour**, sans une ligne de JS d'app :
- la card v4 rend partout `data-wama-depot="attache"`, « Ajouter à la file » (`[data-entry-add]`)
  et, quand l'app a une route ▶, « Lancer » (`[data-entry-launch]`, adresse `data-start-url` : la
  route `start` derrière le préfixe du domaine, `domain_route_prefix` — mesuré, les 24 cards la
  nomment ainsi) ; l'obligation voyage sur la card (`data-wama-needs`, `entry_form.needs`) ;
- `data-entry-add` dit QUI câble l'ajout : `page` (la page a nommé son bouton, `primary_btn_id`, et
  appelle `WamaApp.addToQueue` — imager, composer, avatarizer, synthesizer, jumelles « attache ») ou
  `import` : la voie d'import de la card (`WamaImport`, sans `attach` déclaré) joint le dépôt aux
  ports et câble les deux boutons sur `addToQueue` avec CE QU'ELLE ENVOYAIT au dépôt — sa vue
  d'upload, ses champs (`extraFields`), le champ du fichier, l'envoi en une requête du reader
  (`multiple` → `together`), le regroupement en lot et sa suite
  (`afterImport`). Les huit apps dont le dépôt créait n'ont donc rien changé, leurs jumelles
  générées non plus ;
- `WamaApp.addToQueue` gagne « Lancer » (`launchButton`, `startUrl`, `startCreated` : le ▶ de
  chaque élément créé, puis rechargement), `together`, `afterAdded`, la progression d'envoi et la
  lecture tolérante des identifiants, sorties de `WamaImport` (`postWithProgress`,
  `uploadProgress`, `responseIds`) ;
- `WamaInputSlots.checkReady` active ou grise les deux boutons selon l'obligation (le motif dans
  leur titre) ; une page qui juge son ajout (`page`) le garde, « Lancer » suit son état ;
- la forme MIXTE du synthesizer (le texte OU le fichier suffit) : son bouton de page postait le seul
  texte (`upload_text`) et son dépôt créait le fichier — joint désormais, le fichier n'arrivait plus
  nulle part (relevé à la revérification du 2026-11-26). Le bouton poste à `upload`, qui reçoit l'un
  OU l'autre, avec les ports de la card et le regroupement en lot ; garde
  `WiringTest.test_each_page_add_sends_the_ports_its_card_holds` (toute page qui câble son ajout) ;
- ce qu'aucun port n'admet est refusé et dit, jamais envoyé ; l'URL du port principal d'une card
  dont le port suffit garde son bouton propre (un lot d'une ligne, déjà un geste explicite).
Gardes : `tests_designation_js` (dépôt sans envoi, câblage, `multiple`, activation, contre-épreuve
`page`), `tests_card_lot_from_files.AddToQueueTest` (« Lancer » seul et en lot, `together`,
`afterAdded`, « Ajouter » ne lance rien), `tests_catalogues.EntryFormComesFromThePortsTest`
(`needs`, rendu de la card) ; contre-épreuve : cinq neutralisations, cinq rouges. Scénarios
nocturnes : `<app>.import` dépose PUIS clique « Ajouter » — celui de la voie d'import, ou celui de
la page quand le port déposé suffit seul (`data-wama-needs`) ; une card née au dépôt est rouge, une
requête de détection (`media-probe/`) ne l'est pas —, `.add` et
`.attach_lot` visent `[data-entry-add]`, les montages par dépôt cliquent après (`_add_after_deposit`).
**Restes, traités le 2026-11-28 (Fabien : « tu peux poursuivre ») :**
- ✅ « Lancer » joué au navigateur (converter, sans GPU) : grisé vide, actif rempli, aucune requête
  avant le clic, création puis ▶, élément SUCCESS.
- ✅ Jauge « dossier » (`recursive_import`) remesurée : la branche NON APPLICABLE des cards qui
  joignent est retirée (un dossier y remplit le port, un lot au clic), et le clic se cherche hors
  des commentaires (`find_code` : l'avatarizer était vert par son commentaire « Pas de
  `folder_input_id` »). Avant/après sur les 22 cards : imager, imager_01, avatarizer,
  avatarizer_01 → PARTIEL (le dépôt d'un dossier marche, aucun bouton ne l'offre au clic) ; composer
  et writer_01 → non applicables par leurs `input_types` ; rien d'autre ne bouge. ⏳ Le clic
  « dossier » de l'imager et de l'avatarizer (`folder_input_id` + `folderInputId`), avec le geste
  `<app>.folder_import` qui clique l'ajout de la page — fichiers en cours d'édition par une autre
  session ce jour-là.
- ✅ *(relevé du 2026-12-26 : terminé le 28/11 (`dc6e8791b`), plus aucun lecteur de l'ancien nom.)*
  `drop_creates` → `work_suffices` (le port de travail suffit seul) : lecteurs Python renommés ;
  l'ancien nom reste un ALIAS de `entry_form` tant que le gabarit de la card, relu à chaud par le
  serveur en service, le lit — il passe au nouveau nom après la relance, l'alias se retire alors.
- ⏳ L'URL du port principal d'une card dont le port suffit garde son bouton, qui crée tout de
  suite (un lot d'une ligne) : pour qu'elle REMPLISSE la card comme un fichier, la vue d'ajout doit
  recevoir l'URL comme tout port (`WAMA_INGEST`) — c'est le contrat « chaque port sous son id » que
  le chantier des entrées écrit (`fileField`, `received_work`, 2026-11-27) : la suite de ce
  chantier, pas une voie à part.
- ✅ La page « Direct » (§11.8 exigence 6, marche 1, 2026-11-28) ; le Speak ramené à « Ajouter à la
  file » (2026-11-29, même §).
- ✅ 2026-11-29 — deux gestes nocturnes rouges depuis la première nuit du geste explicite (sautés
  avant : le dépôt créait) : `enhancer.add` (la sonde ne remplissait que le port `is-required` ; un
  port requis « l'un OU l'autre » se remplit par son premier, `is-one-of-first`, la règle de
  `_fill_required_ports`) et `converter.attach_lot` (le lot lu par `batch_item`, que la clé
  directe du converter n'a pas : lu par `batch_common.batch_of`). Deux défauts d'INSTRUMENT, les
  apps faisaient le geste.

> **L'aperçu de voix du synthesizer ne passe par AUCUN chemin commun côté lecture, ni par le
> chemin de la synthèse côté serveur** (mesuré le 2026-09-28, `synthesizer/views.py::voice_preview`
> + `voice_preview_stream`, `index.js` « Preview text button ») — il n'entend donc pas ce que la
> synthèse produira :
> - texte NON passé par `text_for_speech` (la synthèse l'est, via `extract_text_from_file` —
>   `document_text.read_text` depuis le 2026-12-01, R262) ;
> - modèle « auto » envoyé tel quel au service, sans `resolve_model_choice` ni l'exigence
>   `supports_cloning` d'une voix clonée ;
> - `multi_speaker` / `scene_description` (Higgs) postés par le JS mais IGNORÉS par la vue ;
> - découpage par phrase maison, sans la limite PAR MOTEUR du worker (kokoro tronque > 400 car.) ;
> - WAV concaténés EN-TÊTES COMPRIS côté client (défaut connu, écrit dans le code) au lieu de
>   l'assemblage pydub + 200 ms du worker ;
> - lecture sur un `<audio>` nu : ni canal de parole `WamaApp.Speech` (jeton de tour, abandon de la
>   requête en vol au 2ᵉ clic, exclusivité inter-onglets), ni lecteur `WamaAudioPlayer`.
>
> ✅ **ALIGNÉ le 2026-09-28 (GO de Fabien)** : `synthesizer/utils/speech_render.py` porte LA chaîne
> (`resolve_tts_model`, `chunk_limit`, `split_text_into_chunks`, `render_speech`), appelée par le
> worker ET par la vue `voice_preview` sur les `PREVIEW_WORDS` (50) premiers mots nettoyés par
> `text_for_speech`. L'aperçu est un FICHIER (`output/partials/voice_preview.wav`, même rangement
> que les aperçus « pendant » de l'enhancer et de l'anonymizer) et la réponse a la forme d'un
> aperçu commun (`url`, `mime_type`, `name`, `peaks` de `waveform.compute_peaks`) ; la page réserve
> le canal (`WamaApp.Speech.claim`), rend par `WamaInspector.renderInlinePreview` et joue par
> `WamaAudioPlayer.play` — le patron du transcriber (lecture par URL, onde des pics serveur).
> Retirés : la vue et la route SSE `voice-preview-stream`, `assembleAndPlayAudio`, la barre et
> l'`<audio>` maison ; les trois copies de la liste des réglages du volet (bouton, aperçu, import)
> sont une seule fonction, `appendPanelSettings`.
> ⚠ **Deux défauts du lecteur COMMUN mesurés et corrigés au passage** (`wama-audio-player.js`,
> garde `common/tests_audio_player_js`) : un conteneur RECONSTRUIT sous le même id rejouait l'audio
> du précédent (inspecteur : un seul id `insp` pour toute card ; card rafraîchie), et `setPeaks`
> juste après `create` ne faisait rien — les pics serveur envoyés à l'inspecteur et aux cards
> n'étaient jamais dessinés. ⚠ Reste, non touché : `renderInlinePreview` reçoit l'`autoplay` de
> l'inspecteur (`WAMA_INSPECTOR_AUTOPLAY`) mais `WamaAudioPlayer.create` l'ignore — l'honorer
> changerait ce qui se passe à la simple sélection d'une card audio, décision à prendre.
> ⚠ L'avatarizer fait UN appel TTS sans découpage : même troncature possible, candidat à la même
> fonction (qui irait alors dans `common/tts/`).
