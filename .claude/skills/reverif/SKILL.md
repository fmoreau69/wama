---
name: reverif
description: Revérification COMPLÈTE de ce qu'une session a livré, à la demande et sans la clore — aligné sur le fonctionnement inter-mondes et la route de génération, schéma-driven (déclaré, lu par le commun, porté par le générateur et la jumelle régénérée), rien réinventé, aucun chemin parallèle, tests nécessaires ajoutés et prouvés, rien cassé, doc confrontée au code, tout consigné, tout commité. Utiliser quand l'utilisateur demande « revérifie », « revérification complète », « rien réinventé ? », « c'est bien aligné ? », « on n'a rien cassé ? », « tout est consigné ? tout commité ? », « méticuleusement, en profondeur ». Pour la FIN de session (handoff, mémoire), c'est /cloture, qui inclut ce passage.
---

# /reverif — revérifier une session, en profondeur, sans la clore

> PROMU (n=2 : 2026-10-12, distillé d'une revérification demandée par Fabien — « je le demande
> très souvent » ; 2026-10-14, déroulé deux fois dans la session présentation + droits, où il a
> ramené quatre recopies — voir le « Vécu le 2026-10-14 » du §1).

**Posture, une fois pour toutes** : méticuleusement, en profondeur, en confrontant la doc au
CODE. Toute affirmation nomme la LIGNE (ou la sortie de commande, ou l'assertion de test) qui la
fonde — la règle « citer ne suffit pas » d'`AGENTS.md` (§ VÉRIFIER LA ROUTE, DURCISSEMENT).
Ce skill n'ajoute que ce qui manque ailleurs ; chaque étape RENVOIE à son domicile.

## 0. L'inventaire de ce qu'il faut revérifier

```bash
git log --format='%h %ad %s' --date=short -<n>        # les commits de la session (les miens)
git status --porcelain                                 # ce qui reste dans l'arbre : à moi ? à qui ?
```
Une ligne par LIVRABLE (fonction, critère, gabarit, doc, retrait) : c'est la table que remplissent
les étapes suivantes. Un fichier de l'arbre qui n'est pas à moi se laisse, se nomme (cf.
`/cloture §0` pour le départager par la date).

## 0 bis. Un relecteur au CONTEXTE NEUF — lancé avant ma propre relecture

> Ajouté le 2026-12-01 (accord de Fabien, `WAMA_HARNESS §7.5` c — repris de Superpowers,
> `requesting-code-review`, sans le plugin). Le cas qui le motive : le 29/11, ma revérification
> de midi n'avait pas vu que la page « Mes souvenirs » était FERMÉE à 8 comptes sur 18 — le
> navigateur l'a vu le soir. Une session qui se relit hérite de ses angles morts ; un relecteur
> qui n'a pas vu le raisonnement n'en hérite pas.

- **Le lancer DÈS l'inventaire (§0), en tâche de fond**, avant de lire soi-même : ce qu'il trouve
  ne doit pas être orienté par ce que j'ai déjà conclu, et je ne dois pas attendre son verdict
  pour faire le §1.
- **Un agent NEUF, jamais un `fork`** (le fork hérite de toute la conversation, donc de mes
  conclusions) : outil Agent, `subagent_type` `general-purpose`.
- **Il reçoit** : la liste des commits à relire (shas) et des fichiers, qu'il ouvre LUI-MÊME
  (`git show`, `git diff <base>..HEAD -- <fichiers>`) ; la demande de Fabien **dans ses mots** ;
  les règles à appliquer, par leur domicile — `AGENTS.md` (vérifier la route, centralisation,
  tests génériques, langue des identifiants, un monde n'est pas un sous-dossier), les quatre
  questions du §1 ci-dessous, `WAMA_MECANISMES.md`, `ROUTE §S` et `§10.5`.
- **Il ne reçoit PAS** : mes conclusions, mon résumé de session, les messages de commit (ils
  portent mes justifications), ni ce que je crois avoir vérifié.
- **Ses bornes** : lecture seule — ni édition, ni commit, ni test lancé (la base de test est
  partagée par les instances). Il rend une liste d'écarts classés (bloquant / à corriger /
  remarque), chacun avec `fichier:ligne` et ce qui le fonde.
- **Son rapport n'est pas une mesure** (`AGENTS.md`, « une mesure bat N citations ») : chaque
  écart se confronte au code — ouvrir la ligne — avant d'entrer dans la table du §5, comme
  confirmé, infirmé (avec la ligne qui l'infirme) ou à trancher par Fabien. Un écart infirmé se
  dit aussi : c'est ce qui permet de juger le relecteur au fil des passes.
- 🔴 **Un écart CONFIRMÉ se corrige dans la même passe** (`AGENTS.md` § UNE DEMANDE SE TERMINE, 2026-12-30) ; s'il attend
  une décision, c'est une QUESTION, écrite à son domicile (`⏳ decision:<nom>`, `/doc-sync §1 bis`) — pas seulement dans
  le message à Fabien (vécu le 2026-12-17, cam_analyzer : cinq remarques
  confirmées, deux consignées, trois dites dans le message seul ; retrouvées à la clôture
  suivante parce que le balayage les cherchait dans les docs et ne les y trouvait pas). Un
  message se lit une fois ; ce qui n'est écrit qu'en lui est perdu à la session suivante.
- 🔴 **La CORRECTION des écarts d'un relecteur se relit elle aussi à neuf** (vécu le 2026-12-24,
  question posée avant le ▶ d'une étape) : sept écarts ramenés et commités après la première
  relecture ; un SECOND relecteur neuf, sur ce seul commit, en a trouvé six de plus — dont un
  introduit par la correction elle-même (l'accord posé avant la question suivante, donc laissé
  derrière un geste abandonné). Une correction est un livrable comme un autre : quand elle touche
  une décision qui ne se voit pas à l'usage (accord, verrou, tirage), relancer le relecteur sur
  SON sha, avec la même consigne, avant de la dire close.
- 🔴 **La chaîne des relectures a une FIN, et deux lectures opposées sont une DÉCISION** (vécu le
  2026-12-24, cinq relecteurs sur quatre commits) : chaque correction a ramené des écarts au relecteur
  suivant, dont deux INTRODUITS par la correction précédente (« garder » étendu à tout un lot, puis
  ramené à la règle par fille ; une variation traversée partout, puis au départ seulement). ✅ Quand un
  relecteur défait ce que le précédent a fait écrire, ne pas tenter un troisième sens : retenir celui
  qui ne rend aucun résultat faux, écrire les DEUX lectures au domicile, et le porter à Fabien. Et
  arrêter la chaîne quand un tour ne rend plus que des cas de bord gardés par mutation — en DISANT quel
  commit n'a pas été relu à neuf.
- **Depuis l'assistant de WAMA** (Fabien, 2026-12-01 : « une belle amélioration y compris ici
  pour le développement de WAMA ») : le relecteur neuf est un SOUS-AGENT (`delegate`), qui reçoit
  la demande, les règles par domicile, les commits (shas) et la liste des fichiers ET DES
  SYMBOLES à relire — il lit les diffs par `dev_git` (`diff`, `show`, `log` ; lecture seule,
  administrateur), et, pour un travail NON commité dans un fichier que d'autres instances
  co-éditent, il ne distingue pas seul les lignes d'autrui : les lui nommer. Il lit le code
  avec les lectures de la surface de développement, ouvertes aux sous-agents d'un développeur
  (`WAMA_HARNESS §9` T3) — `dev_read_skill`, `dev_read_output`… ; `dev_read_code`,
  `dev_search_code` et `dev_git` pour un administrateur seulement, comme au tour principal. Un
  sous-agent ne lance rien (tests, rôles, Claude Code) : c'est déjà la borne de ce relecteur.

## 1. Aligné — la seule étape propre à ce skill

Pour CHAQUE livrable, quatre questions, chacune tranchée par une lecture :
1. **La route** — quelle section de `docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md`
   le porte (§10.x, §F…, palier) ? Le livrable la suit-il, ou en crée-t-il une variante ? Les
   quatre sources d'autorité d'`AGENTS.md` (mécanismes, ROUTE §S/§10.5, `registries.overview()`,
   règle des mondes) sont lues, pas citées de mémoire.
2. **Les mondes** — substrat / Médias / Data / Lab : le livrable cite-t-il un monde en dur dans le
   substrat, ou fait-il dépendre un monde d'un autre (`AGENTS.md` § UN MONDE N'EST PAS UN
   SOUS-DOSSIER) ?
3. **Un seul chemin** — existe-t-il DÉJÀ, dans WAMA, une déclaration ou une lecture de la même
   NATURE ? Pas du même nom : de la même nature (un langage de champs, une lecture AST, une
   résolution de chemin, un lecteur de fichier).
4. **Schéma-driven** (philosophie d'`AGENTS.md`, points 3 et 4 : métadonnée-driven, spécificités
   DÉCLARÉES) — ce que le livrable fait varier d'une app à l'autre vient-il d'une DÉCLARATION
   (schéma `params.py`, `APP_CATALOG`, `ProcessSpec` du pipeline, `surfaces.py`,
   `element_declaration`, registres, manifeste) lue par une brique commune, ou est-il écrit à la
   main dans le gabarit, le JS ou la vue d'UNE app ? Un nom d'app en dur dans `common/` est un
   écart. Et **le générateur suit-il** : ce qui change dans une app réelle change aussi dans
   `common/manifests/codegen/*_gen.py`, la jumelle se RÉGÉNÈRE (`app_sandbox substitute <app>_NN
   <cible>`), et sa conformité se mesure APRÈS (tests générés, `run_nightly_tests --id <app>_NN.`).

🔴 **Vécu le 2026-11-13 — la question 4 manquait, et Fabien la posait à chaque fois** (« parfaitement
aligné sur le fonctionnement de wama, sans rien réinventer et parfaitement schéma-driven »). Deux
cas de la même session : les réglages remis à zéro d'une card PISTE d'abord passés en paramètre
d'appel, puis dans un registre neuf, avant d'être lus de la déclaration qui les portait déjà
(`batch_views.element_declaration`) ; et une coupe du nom des cards retirée des apps réelles et du
générateur, mais restée dans six jumelles générées avant le changement — vue par la garde
générique, réparée par leur régénération.

🔴 **Vécu le 2026-10-12 — le gardien n'a RIEN vu, la lecture a trouvé quatre écarts.**
`check_redundancy` filtré sur les fichiers de la session : une seule trouvaille, antérieure et
d'une autre session. La lecture des fonctions VOISINES et des briques du même domaine a trouvé :
une lecture AST des noms d'un module recopiée sans les blocs de tête (`sandbox.resolves` à côté
du juge d'imports d'`app_sandbox`) ; une lignée de classes recalculée à côté de
`backend_inventory._class_lineage` ; un lecteur de manifeste sans sa validation, à côté de celui
de `create --from-manifest` ; et un SECOND LANGAGE de champs (lignes de statut de la triade) à
côté de celui de la spec de détail (`common/utils/detail_registry.py`). ⇒ `/cloture §2a ter` le
dit déjà (« faux négatifs ») ; ici c'est l'étape, pas une note.

🔴 **Vécu le 2026-10-14 — une PREMIÈRE revérification ne suffit pas, la seconde a encore trouvé.**
Session présentation + droits : la revérification d'avant le commit avait ramené deux recopies
(libellés de mondes et d'outils écrits dans le JS de la scène, alors que `WORLD_SECTIONS` et
`calendar.app_identity` les portent). Celle d'après le commit, à la demande de Fabien, en a
trouvé deux de plus, de MA main : une table de secours de descriptions (`APP_DESCRIPTIONS_FALLBACK`)
que j'avais prolongée alors que chaque surface déclare la sienne, et une seconde table chemin →
outil à côté de `PATH_APP_MAP`. ✅ La question qui les a trouvées : **pour chaque DONNÉE que le
livrable déclare (un libellé, une description, un chemin, une couleur), qui la déclare DÉJÀ ?**
— pas « quelle fonction ressemble à la mienne ». Une donnée recopiée ne ressemble à aucun code.

🔴 **Vécu le 2026-10-16 — le symbole TROUVÉ n'était pas le DOMICILE.** Le paragraphe ci-dessus
citait `calendar.app_identity` comme celui qui « porte » le nom des apps ; une revérification l'a
reproposé comme accesseur à une brique neuve. Fabien : *« des infos des apps ne vivent pas dans le
calendrier »*. C'était une lecture née POUR le calendrier, empruntée ensuite, et six autres
lecteurs refaisaient la même chose (dont « Mon RAG », qui affichait la clé de toutes les apps).
Elle vit depuis dans `app_registry.app_identity`. ✅ Avant de recommander un symbole : **vit-il
là où la doc dit que vit sa donnée** (ici ROUTE §10.6 P1 : l'identité se déclare dans
`app_registry`), et **combien de jumeaux a-t-il** (greper la NATURE de la lecture, pas son nom) ?

🔴 **Vécu le 2026-10-16 — un NOM peut être déjà réservé par une INTENTION que le code ignore.** La
capacité `has_instant_result` (résultat pendant la frappe) a été écrite, testée et commitée ; le
grep du CODE ne trouvait rien de voisin. La spec du manifeste et `WAMA_APP_CONVENTIONS §2bis.3`
réservaient pourtant `instant_preview` pour cette intention depuis le 17/06, jamais définie, et
deux listes de drapeaux « mesurés » le citaient sans qu'aucune grille le mesure. Renommé à la
revérification. ✅ Pour un NOM neuf (capacité, champ de manifeste, clé de vocabulaire) : greper
aussi `docs/construction/` (spec, conventions, route) — une intention réservée vit dans la doc,
pas dans le code.

🔴 **Vécu le 2026-10-22 — un DÉPLACEMENT de monde rend fautif le correctif de la veille.** Une
revérification avait remplacé un libellé recopié dans l'exécuteur du Studio par sa lecture au
registre… par la CLÉ du nœud (`builtin_node('dataset_input')`). Le même jour, le nœud est passé au
monde Data : la lecture « alignée » était devenue une citation d'un monde par le substrat, et
aucun test ne le disait (le libellé restait juste). ✅ Après avoir DÉPLACÉ une déclaration vers un
autre monde, greper le SUBSTRAT pour sa clé (code et JS, hors tests) : chaque occurrence se
remplace par une RÈGLE lue au registre (ici : les sources dont le port ne produit que des types
de donnée), jamais par le nom de ce qui a déménagé.

🔴 **Vécu le 2026-11-06 — une RÈGLE recopiée en variante ne ressemble à rien, elle non plus.** La
première revérification du suivi hors des files (installation, Studio) avait ramené trois recopies
de DONNÉES ; la seconde, demandée par Fabien, a trouvé quatre RÈGLES écrites en variante : la barre
d'un lot (« (réussis + échoués) / total » quand WAMA écrit trois fois « réussis / total »), la forme
d'une ligne de suivi (trois écritures), la lecture d'un avancement publié (cache brut à côté de
`task_progress.progression_en_cours`, qui refuse une tâche morte), le renoncement d'une boucle
(`maxFails` par défaut quand une barre « ne renonce jamais »). ✅ La question qui les a trouvées :
**pour chaque DÉCISION que le livrable prend (une formule, un seuil, un abandon, un « est-ce
vivant ? »), où WAMA la prend-il déjà ?** — greper le geste voisin (une autre barre, un autre lot,
un autre lecteur du même cache), puis le lire ; et comparer le neuf à ce qu'il REMPLACE
(l'ancien suivi avait un `onGiveUp` : le neuf n'en avait plus).

🔴 **Vécu le 2026-11-25 — une aide « identique » dans trois scripts ne l'était pas, à un caractère
INVISIBLE près.** Trois générateurs de rapports portaient chacun `nb()` (les milliers séparés) ; en
les ramenant à une aide commune, l'un s'est révélé utiliser une espace fine insécable (U+202F) là
où les deux autres écrivent une espace — vu parce que l'édition « du même texte » échouait, pas à
la lecture. ✅ Une recopie ramenée à son domicile se prouve par la SORTIE, avant et après, sur les
entrées réelles (ici : chaque générateur rejoué sans écrire, version de HEAD contre version portée,
pages comparées à l'octet) — jamais par la ressemblance du code. Ce qui diffère se garde là où il
est, avec sa raison.

## 2. Testé — lancer, garder, prouver

🔴 **AUCUNE RÉGRESSION ADMISE — ON NE PERD RIEN, ON NE CASSE RIEN** (Fabien, 2026-11-25, à
chaque passe). Ce n'est pas un souhait, c'est un critère qui se PROUVE, sur trois plans :
1. **Le code** : la liste NOMINATIVE des rouges avant/après (tests du périmètre, gardes
   transverses, tests des jumelles régénérées, gestes nocturnes `run_nightly_tests --app`) — pas
   des totaux. Un rouge NOUVEAU est bloquant tant qu'il n'est pas établi passager (rejoué seul) ou
   étranger (liste filtrée sur ses fichiers). Un relevé pris pendant une relance du serveur
   (`ERR_CONNECTION_REFUSED`) ne mesure rien : il se jette et se refait.
2. **Les données** : une migration qui DÉPLACE une valeur se compte avant/après sur la base
   réelle (lecture seule) — autant de valeurs à l'arrivée qu'au départ, aucun fichier orphelin ni
   effacé ; l'ancienne place reste LISIBLE (repli du lecteur) jusqu'à la relance qui joue la
   migration, et rien de destructif ne s'applique à la main (`feedback_migration_additive…`).
3. **Le comportement** : ce qui était vert pour l'utilisateur le reste — même photo d'un rendu
   (rien ne passe « périmé » à tort), même fichier annoncé au retrait, même entrée reçue par la
   card. Une décision partagée qui change se mesure AVANT/APRÈS sur toutes ses entrées réelles
   (ci-dessous).

- Lancer : `/cloture §2a` (périmètre ciblé, puis la suite si le substrat a bougé ; lire les NOMS
  des rouges ; « à qui il appartient » s'ÉTABLIT, ses cinq gestes y sont).
- 🔴 **Et les gardes TRANSVERSES, que tout fichier neuf peut faire rougir sans toucher leur
  domaine** (vécu le 2026-10-21, constellation des utilisateurs) : `tests_theme` (couleurs écrites
  en dur — budget `.css` à ZÉRO : une feuille neuve à hexadécimaux le fait rougir),
  `tests_identifier_language` (un identifiant français), `tests_test_layout` (un fichier de test de
  trop à la racine d'une app), `tests_install_route`, `tests_hf_cache_routing`, et
  `tests_tool_api_coverage` (une app ou un geste sans son outil d'assistant — `/api-outils`,
  2026-11-02), et `tests_marks.DatabaseDoesNotDriftTest` (la base n'EMPIRE pas, ci-dessous). Les tests du
  périmètre passaient ; ces gardes-là ont trouvé TROIS écarts de ma main (2026-10-21). Un rouge préexistant y
  reste à son propriétaire, mais s'il est AGGRAVÉ par la session, il est à elle.
  🔴 **« Préexistant » se PROUVE par la liste nominative filtrée sur SES fichiers, avant d'être
  écrit** (vécu le 2026-10-28, deuxième fois en deux jours) : `tests_identifier_language` rouge
  (1292 > 1291) a été déclaré « d'autres sessions » dans un message de commit, sur la foi des
  lignes de `tests_tts_service.py` que `--detail` affichait en tête — le dépassement était MON nom
  de test (`…_declares_…`, racine « déclar »), trouvé à la clôture. ✅
  `check_identifier_language --detail --test-names | grep -E "<mes fichiers>"` doit être VIDE
  pour attribuer le rouge à autrui ; sinon renommer, relancer, et le budget redevient vert.
  🔴 **Et AVANT de commiter un test neuf, pas après le rouge** (récidive le 2026-11-10 : `…_refuses_…`
  puis `…_declares_…`, deux noms neufs le même jour, chacun vu une fois la garde rouge). Les racines
  « refus » et « déclar » sont comptées même dans une phrase anglaise : la liste filtrée sur ses
  fichiers se lit au moment d'écrire le nom.
- 🔴 **LA BASE N'EMPIRE PAS** (Fabien, 2026-12-06 : *« j'aimerais que l'alignement de la bdd
  n'empire pas pour ne pas complexifier ce réalignement »*). La base n'est pas alignée sur le temps
  et l'imbrication communs (`ROUTE §10.7.11` : le temps en colonnes sous trois graphies, la
  composition par des liens d'un modèle vers lui-même) et sa cible n'est pas construite (D12). Pour
  CHAQUE modèle ou champ touché par la session (`git diff <premier sha>..HEAD -- '*models.py'
  '*models_gen.py'`), une ligne à la table : *une marque dans le temps ?* elle se dit en piste
  (`catalog/marks.register_tracks`), jamais en deux colonnes de plus ; *une partie d'une card ?*
  elle attend le lien de composition commun, jamais un `ForeignKey('self')` de plus ; *un champ qui
  désigne une donnée qui vit AILLEURS* (un fichier, un `.wdat`, un jeu) : la base n'en garde que
  l'index (§10.7.11, « ce qui reste hors de PostgreSQL »). La mesure :
  `tests_marks.DatabaseDoesNotDriftTest` — ses listes À RÉALIGNER ne peuvent que BAISSER ; les
  rallonger, ou ranger un lien parmi ceux « d'une autre nature », est une DÉCISION de Fabien, jamais
  le moyen de faire passer un commit. Elle lit les modèles INSTALLÉS : une app née au bac à sable de
  la machine y entre, un worktree ne la voit pas. ⚠ Elle ne voit PAS trois formes, à lire à la main
  sur chaque modèle touché : une clé vers un AUTRE modèle de card qui en fait la partie (la
  composition entre apps, celle que le lien commun portera), des bornes de temps écrites dans un
  JSON (`ROUTE §10.7.11`, « marques en documents »), et deux bornes dont les noms diffèrent par
  autre chose qu'une unité connue (`start_frame` / `end_ms` ; `start_time` / `duration_seconds`,
  elle les voit).
- Garder : `/cloture §2a bis` — une ligne par livrable : son symbole → le test qui le nomme.
- 🔴 **Et OÙ vit chaque garde neuve** (règle d'`AGENTS.md`, « un test est générique par défaut »,
  2026-11-10) : pour chacune, une ligne de plus à la table — *contrat ou spécifique ?* Un contrat
  testé dans une app, ou un nom d'app dans un test de contrat, se ramène au commun sur les
  déclarations ; une garde qui recouvre une garde EXISTANTE du même symbole (greper le symbole
  dans `tests*.py`) s'y fusionne. Compter : les fichiers de tests NEUFS de la session
  (`git diff --name-only --diff-filter=A <premier sha>..HEAD -- '*tests*'`) — chacun se justifie
  (aucun module existant ne garde ce contrat), sinon il rejoint son voisin.
- Prouver : `/contre-epreuve` sur chaque garde neuve (brique neutralisée → ROUGE exigé). Vécu le
  2026-10-12 : sept gardes, toutes rouges — mais c'est la seule façon de le SAVOIR.
- 🔴 **Un ESSAI réel ne voit que ce qu'il EXERCE — relire ce qui le réussit** (vécu le 2026-11-10,
  backend d'ACE-Step proposé par le rôle `backend`) : le module générait 10 s d'audio, essai vert ;
  relu, il ignorait mélodie et partition et passait au moteur le rappel de progression du composer,
  qu'il appelle avec deux arguments — l'essai ne passait aucun rappel. Le passage suivant, vert lui
  aussi, envoyait 0 % jusqu'au 100 final. ✅ Un vert d'essai se RELIT en se demandant quel
  paramètre du contrat l'essai n'a pas exercé ; chaque trouvaille devient une vérification de
  l'essai ou du contrôle (ici `MUST_READ`, le rappel du composer), pas une remarque.
- 🔴 **Un livrable VISIBLE se vérifie sur la PAGE servie, pas sur sa route** (vécu le 2026-10-17).
  La zone de saisie instantanée avait ses tests (déclaration, vue, tag, V8) et sa route traduisait
  au smoke ; la page `/translator_01/` ne l'affichait pas — le gabarit généré ne rendait aucune
  saisie (forme d'entrée non dérivée). Le geste qui l'a vu : client connecté, `GET` de la page,
  présence de l'attribut de la zone et de son script — plus la contre-épreuve sur une app qui ne
  déclare rien.
- 🔴 **Un témoin ne voit pas ce qu'il ne porte pas** (vécu le 2026-11-09, lecture MIDI). Sur le
  témoin de la page (une voix, sans instrument déclaré), lectures et exports étaient justes : son
  présent, durée juste, aucune erreur. La première vraie partition à cinq voix a montré que tous
  les instruments partaient sur le canal 0. ✅ Une fois le geste vert sur le témoin, le rejouer
  EN LECTURE SEULE sur la donnée réelle la plus riche, et comparer au réel ce qui doit y arriver
  (ici : programme et notes par canal).
- 🔴 **Une DÉCISION partagée qui change se mesure AVANT/APRÈS sur toutes ses entrées réelles**
  (vécu le 2026-11-10, règle « un étage classe s'il compare » du sélecteur). Les tests disaient
  le cas visé ; seule la comparaison disait ce qui bougeait AILLEURS. ✅ Charger la version de HEAD
  du module à côté de celle de l'arbre, sans stash : `git show HEAD:<module>` dans le scratchpad,
  puis `importlib.util.spec_from_file_location('<paquet>.<module>_old', <copie>)` (le nom garde le
  paquet, donc les imports relatifs) ; jouer les deux sur chaque entrée réelle du catalogue, en
  lecture seule, et ne lister que les différences. Mesuré : 1 395 tirages, 24 différences, toutes
  celles visées — c'est ce chiffre qui permet d'écrire « rien d'autre ne bouge ».

## 3. Consigné — la doc confrontée au code

- `python manage.py doc_facts --check` et `check_docs` (cibles distinctes, pas références —
  `/cloture §2c`). ⚠ Vécu le 2026-10-12 : un RETRAIT raccourcit un fichier et périme les
  renvois `fichier:ligne` des traces datées (`PROJECT_STATUS`) — `check_docs` les nomme.
- Chaque livrable a sa ligne dans son doc-domicile (table des domaines d'`AGENTS.md`) ; un retrait
  a son `R<n>` au `REMOVAL_LEDGER` (numéro UNIQUE : relire la dernière ligne au moment d'écrire,
  une autre session a pu le prendre) ; un registre qui a bougé a son corpus régénéré (`/cloture §2b`).
- Une doc générée régénérée porte aussi le travail d'autrui : n'en commiter que sa part
  (`/commit-partiel §4`).
- **Les lignes OUVERTES que la session a soldées** : `python manage.py check_docs --closes
  <mes shas> --limit 10` (les shas du §0, pas une plage : elle prendrait les commits des sessions
  sœurs) — pour chaque commit, ouvrir les énoncés du même sujet et les
  refermer SUR leur ligne (`/doc-sync §1`, question 4 ; une aide à la lecture, pas un verdict).
- 🔴 **La passe courte `/doc-sync §1` sur CHAQUE livrable revérifié** (2026-10-26, Fabien : « la doc
  semble très en retard […] notamment roadmap et vision ») : le STATUT de la section de `ROADMAP`
  qui le planifiait et la MARQUE de la section de vision qui en porte l'intention se confrontent ici,
  pas seulement le doc du domaine — `check_docs` ne voit ni un ⏳ devenu ✅ ni un compte périmé.
  Et si la passe montre un décrochage d'ensemble (en-tête vieux de semaines, centaines de commits
  depuis), le DIRE et proposer `/doc-sync §2`.

## 4. Commité — et rien d'autre

- `/commit-partiel` CHARGÉ dès qu'un fichier est co-édité (jamais refait de mémoire : 3ᵉ récidive
  du patch `-U0` le 2026-10-12, `/palier §3` le prescrivait encore).
- Après chaque commit : `git show --stat HEAD` = mes seuls fichiers ; le diff de l'arbre contre
  le nouveau HEAD ne montre plus MES lignes ; aucune ligne `Co-Authored-By`.
- `git status` final : ce qui reste est nommé, avec son propriétaire.

## 5. Sortie — une table, des preuves

| étape | verdict | preuve (une donnée, jamais « oui ») |
|---|---|---|
| 0 bis relu à neuf | ✓/✗ | écarts du relecteur : confirmés / infirmés (ligne) / à trancher |
| 1 aligné | ✓/✗ par livrable | la section de ROUTE ; l'écart trouvé et son sort (corrigé / question posée) |
| 2 testé | ✓/✗ | chiffre MESURÉ, noms des rouges et à qui ; gardes → tests ; contre-épreuves |
| 3 consigné | ✓/✗ | `doc_facts --check`, `check_docs`, docs touchées, `R<n>` |
| 4 commité | ✓/✗ | shas ; ce qui reste dans l'arbre et à qui |

Un écart trouvé se corrige dans la session, petit ou grand (`AGENTS.md` § UNE DEMANDE SE TERMINE). Celui d'une autre
session vivante lui est transmis ; celui qui demande une décision devient une question à Fabien. Il n'y a pas de
troisième issue.
