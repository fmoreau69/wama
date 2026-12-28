---
name: contre-epreuve
description: Prouver qu'une garde neuve MESURE vraiment — en neutralisant la brique qu'elle surveille et en exigeant du ROUGE. Utiliser après avoir écrit un test ou un contrat (« à blanc », « contre-épreuve », « est-ce que ce test verrait le défaut ? », « le test est-il aveugle ? »), et avant de déclarer une garde livrée.
---

# /contre-epreuve — un test vert ne prouve rien s'il ne peut pas rougir

> PROMU (n=2 : 2026-09-27, distillé de 7 déroulés en deux sessions — 22/09 : confirmation de
> suppression, suivi des liens, enregistrement de provenance ; 27/09 : partage entre apps,
> pointage, copie hors de l'arbre, repointage vers la médiathèque — où il a attrapé **deux tests
> aveugles de ma main** ; 2026-10-21→22, déroulé GUIDÉ par ce skill sur onze gardes d'une même
> session — rôle du compte, lecture des dossiers connectés, déplacement d'un nœud de monde,
> portes de l'exécuteur du Studio —, toutes rouges, et le piège du §4 « fonction liée à
> l'import » rencontré et résolu).

La doctrine l'exige déjà partout (« une garde se mesure À BLANC », `AGENTS.md` ; « la SONDE est
suspecte avant le code ») sans dire COMMENT. Ce skill est la recette, et elle tient en une phrase :
**on casse exprès ce que la garde surveille, et on exige que la garde tombe.**

## 0. Quand — et quand c'est inutile

- OUI : un test NEUF sur un comportement neuf ; un contrat générique sur tout le parc ; une garde
  de FORME (AST) ; tout test dont l'échec serait coûteux à ne pas voir (perte de fichier, droit,
  argent).
- OUI aussi : un test ANCIEN qu'on vient de faire passer du rouge au vert — a-t-il vu la
  correction, ou a-t-il cessé de mesurer ?
- NON : un test qui décrit une valeur littérale (`assertEqual(2, 1 + 1)`), ou dont on vient de
  voir l'échec pour de vrai (le rouge observé EST la contre-épreuve).

## 1. Choisir ce qu'on neutralise — c'est tout le geste

Neutraliser **la brique que la garde surveille**, pas le test. Trois formes, par ordre de
préférence :

| forme | quand | exemple mesuré |
|---|---|---|
| **rendre la brique inerte** (`lambda *a, **k: False` / `{}` / `0`) | la garde dépend d'une RÉPONSE | `is_referenced_elsewhere` → `False` : les contrats de partage rougissent |
| **aveugler une décision** | la brique CHOISIT entre deux chemins | `in_user_home` → `False` : la brique recopie au lieu de pointer, les trois contrats de pointage rougissent |
| **déposer un cas fautif JETABLE** | garde de FORME (AST, balayage du parc) | un `…_backend.py` temporaire avec `find_spec('a.b')` : la garde le NOMME, puis on le supprime |

⚠ **Ne jamais neutraliser l'ASSERTION** (commenter la ligne, forcer l'attendu) : ça prouve que le
test peut échouer, pas qu'il VOIT le défaut.

⚠ **Une garde de LANGUE ou de MOTIF se contre-éprouve avec le cas le plus PAUVRE, pas le plus
évident** (vécu le 2026-11-10). La garde « les libellés insérés par les gabarits sont en anglais »
rougissait sur « Classement français de transcription » (accent, mot-outil) et restait VERTE sur
« Traduction (translator) » : un mot sans accent ni mot-outil passe le motif. ✅ Deux mutations
au moins — l'une que le motif attrape à coup sûr, l'autre sans aucun de ses signaux — et la garde
lit aussi le détecteur commun (`check_identifier_language.is_french`), dont la liste noire
s'étend du mot trouvé.

⚠ **Une valeur de test se prend chez son ÉCRIVAIN réel** (vécu le 2026-12-27). Onze contre-épreuves rouges sur « le
menu garde la valeur enregistrée », toutes avec une valeur simple ; une card à plusieurs modèles la perdait, parce que
le serveur écrit `["a", "b"]` avec une espace et le menu `["a","b"]` — vu par un relecteur neuf. ✅ La garde appelle la
fonction qui écrit la valeur (`card_gear._flat`), et essaie chaque FORME que le champ admet (simple, liste, vide).

⚠ **Une garde qui tient UNE règle écrite en N LIEUX se contre-éprouve en chacun des N** (vécu le
2026-12-25, banc de traduction, `ae44a60ae` → `ab41782fe`). Le nom d'une paire était construit en
quatre endroits (échantillon, paires déclarées, contrôle d'inconnu du filtre, filtre) ; la garde
n'en exerçait qu'un, et le message du commit annonçait « contre-épreuve rouge » sur ce seul lieu —
un relecteur neuf a vu les trois autres. Étendue, la garde restait VERTE sur la mutation du filtre :
le passage enregistré mesurait toutes les paires quoi qu'il arrive, seule une passe ÉCHANTILLONNÉE
la rendait visible. ✅ Lister les lieux (`grep` de la règle), une mutation par lieu
(`mutate_in_process.py`, une spécification chacune), et chacune ROUGE — un lieu resté vert dit quel
chemin du code la garde n'emprunte pas.

## 2. La recette, sans toucher au dépôt

```python
"""Contre-épreuve : <ce qui est neutralisé> → <les tests qui doivent rougir>. JETABLE."""
import os
import sys
from unittest import mock

# AVANT tout chargement des réglages : c'est la ligne de commande qui isole le cache et Celery
# (`runtime_side.running_tests`) — ce processus EST un `manage.py test`.
sys.argv = ['manage.py', 'test', '--keepdb', '<chemin.du.Test.la_methode>', ...]
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django
django.setup()
from django.core.management import execute_from_command_line

with mock.patch('wama.common.utils.<brique>.<fonction>', lambda *a, **k: <valeur inerte>):
    try:
        execute_from_command_line(sys.argv)
        failures = 0
    except SystemExit as stop:          # `manage.py test` sort par `sys.exit(<échecs>)`
        failures = stop.code
print('COUNTERPROOF <nom>: failures =', failures,
      '->', 'RED as expected' if failures else 'STILL GREEN (tests aveugles !)')
```
Éprouvée le 2026-10-27 (`output_lost` rendu inerte → 1 rouge, cache en mémoire, garde satisfaite).

- 🔴 **Un test de Django ne tourne QUE par `manage.py test` — la recette ci-dessus en est un.
  JAMAIS `unittest.TextTestRunner`, `suite.run()`, `TestCase(...).run()`, ni même
  `get_runner(settings)` dans un script** (perte TOTALE des médias le 2026-10-27). Le lanceur WAMA
  redirige `MEDIA_ROOT` vers `media_tests/` et monte une base de TEST ; et seul un processus
  `manage.py test` garde son cache et son broker Celery en mémoire (`runtime_side`, décidé au
  chargement des réglages) — `get_runner` dans un script isolait les médias et la base, PAS eux.
  Un `setUp` qui programmait `rmtree(settings.MEDIA_ROOT)`, lancé par `TextTestRunner`, a effacé
  les médias de tous les utilisateurs (restaurés depuis le NAS). Depuis :
  `common/utils/media_guard.py` refuse tout `rmtree` de `media/` ET tout test de Django hors de
  `manage.py test` (`PermissionError` avant le premier test), et `tests_media_tests_hygiene`
  interdit le motif. ⚠ Vécu le soir même : la règle seule n'a pas tenu trois heures — une autre
  session a refait un `TextTestRunner` ; c'est la garde qui tient, pas la mémoire.
- Le script vit dans le **scratchpad de session**, se lance depuis la racine, et se **supprime
  après** (il ne se commite jamais — et on ne l'écrit pas par son chemin dans une doc, cf. le
  piège `check_docs` du `/cloture §3`).
- ⚠ **« Depuis la racine » ne suffit pas** (vécu le 2026-10-19) : Python met en tête de
  `sys.path` le dossier du SCRIPT, pas le dossier courant — un script du scratchpad lancé par
  `python <scratchpad>/x.py` sort en `ModuleNotFoundError: No module named 'wama'`. Le lancer
  avec `PYTHONPATH=.` (depuis la racine), ou par `manage.py shell -c "exec(open(...).read())"`.
- `--keepdb` : la base de test est partagée entre instances, on ne la recrée pas.
- ⚠ **Patcher l'ATTRIBUT DE MODULE, pas l'appelant** : les vues du dépôt importent leurs briques
  DANS la fonction (`from … import usage`), donc la résolution se fait à l'appel — c'est
  précisément ce qui rend `mock.patch('module.fonction')` efficace ici.
- 🔴 **Et le TEST qui importe la brique en tête (`from m import f`) l'importe pendant le patch**
  (vécu le 2026-10-20). `run_tests` charge le module de test DANS le `with mock.patch(...)` : il
  lie la FAUSSE fonction, compare le faux au faux, et reste vert — puis la garde le reste dans
  `sys.modules` et contamine la contre-épreuve suivante du même processus. ✅ Importer le module
  de test AVANT le patch (`import wama.….tests_x as t ; assert t.f is m.f`), et une
  contre-épreuve par processus. *Un vert après un patch accuse d'abord l'ordre des imports.*
- ✅ **Muter une LIGNE (une condition, un argument, un appel retiré), sans écrire sur le disque :
  `mutate_in_process.py`, à côté de ce skill** (2026-11-06). `mock.patch` remplace une fonction
  entière ; quand la garde porte sur une ligne À L'INTÉRIEUR, le module se charge, dans le seul
  processus de la contre-épreuve, depuis son texte muté (chercheur d'import en tête de
  `sys.meta_path`), et le TEXTE du fichier se mute toujours à sa lecture (`Path.read_text`) — le
  `.js` servi d'un banc V8, la source qu'une garde inspecte (vécu le jour même : muter le seul
  import laissait verte une garde qui relit la source) — et un GABARIT à sa lecture par le chargeur
  de Django (`Loader.get_contents`, 2026-12-06 : il lit par `open()`, et une mutation de
  `memories.html` restait verte sans rien prouver). Une mutation par processus, décrite en JSON (`path`, `old` à une occurrence, `new`,
  `labels`, `args`) ; ROUGE = code de sortie non nul. Un module chargé PAR CHEMIN
  (`spec_from_file_location`, les modules de `wama-dev-ai` dans leurs tests) est muté lui aussi
  depuis le 2026-12-15 (`SourceFileLoader.get_code`) — avant, la mutation n'y était pas posée et la
  garde restait verte sans rien prouver. Après le passage, vérifier que l'empreinte
  des fichiers visés n'a pas bougé (un autre auteur peut, lui, les avoir changés : le dire).
- ✅ **Variante à N mutations en UN processus, quand chaque ligne mutée vit dans une FONCTION ou une
  MÉTHODE atteinte par attribut à l'appel** (2026-12-23, 17 mutations, une suite de 82 s au lieu de
  17 démarrages). Un module de test TEMPORAIRE : la source de la fonction (`inspect.getsource`,
  `textwrap.dedent`, `old` à une occurrence), compilée par `exec` avec pour globales le `__dict__`
  de SON module (les patchs des tests sur ce module l'atteignent), puis posée par `mock.patch.object`
  dans le `setUp` d'une SOUS-CLASSE du test gardien ; on lance la seule méthode visée de chaque
  sous-classe, avec les gardiens SANS mutation dans la même série (vert exigé). ⚠ Elle ne voit pas
  un nom lié à l'import (`from x import f` en tête d'un module : patcher aussi ce nom-là), ni le
  corps d'une fonction déjà ENVELOPPÉE à la définition d'une classe (l'enveloppe des backends :
  passer par l'attribut que l'enveloppe lit à l'appel, ici le paquet `wama.common.utils`). Une
  ligne au niveau du module reste à `mutate_in_process.py`. ⚠ Indentation : après `dedent`, une
  méthode perd ses 4 espaces de classe — un `old` recopié du fichier ne s'y trouve plus.
  ⚠ **Les globales sont le `__dict__` LUI-MÊME, pas une copie** (vécu le 2026-12-23, seconde
  passe) : un `exec` dans `dict(module.__dict__)` donne une fonction qui ne voit plus les patchs des
  tests — deux « rouges » n'étaient que la mutation coupée de son module (`ServiceNotReady` au lieu
  du transport simulé, `call_args` à `None`). Et un `exec` DANS `module.__dict__` remplacerait la
  fonction du module pour toute la suite. ✅ `exec` dans une copie, puis reconstruire la fonction sur
  les vraies globales : `types.FunctionType(f.__code__, module.__dict__, f.__name__, f.__defaults__,
  f.__closure__)` (+ `__kwdefaults__`). Une fonction DÉCORÉE (`@contextmanager`) : sa source porte
  le décorateur, `exec` rend l'objet décoré — reconstruire sur son `__wrapped__`, puis redécorer UNE
  fois. Une enveloppe posée à la définition d'une classe (`_wrap_unload`) se mute en reconstruisant
  l'enveloppe et en la reposant sur la méthode brute (`Classe.methode.__wrapped__`).
  ✅ **Un ROUGE se lit par sa CAUSE** : `ERROR` (une exception) plutôt que `FAIL` (une assertion)
  désigne souvent l'échafaudage de la mutation, pas la garde — n'accepter que l'assertion attendue,
  ou une exception qui EST le défaut muté (`KeyError: 'relay_loads'` quand l'argument manque).

## 3. Lire le résultat, et ce qu'il dit quand il est VERT

- **Rouge attendu** : la garde mesure. Reporter le fait dans le commit (« contre-épreuve à blanc :
  brique neutralisée → rouge »), jamais seulement dans la tête.
  🔴 **Un rouge ne prouve rien si le test est DÉJÀ rouge sur le code sain** (vécu le 2026-11-10,
  conversion ABC → MIDI : quatre mutations toutes rouges, et l'une des gardes échouait sans
  mutation, sur un vrai défaut). ✅ Lancer les gardes SANS mutation dans la même série, d'abord, et
  exiger leur vert ; un rouge de mutation dont le message est le même que celui du code sain ne
  compte pas.
- **Vert** = le test est AVEUGLE, et c'est une découverte, pas un contretemps. Deux causes vues :
  1. le test **exclut le cas** qu'il devrait mesurer — vécu le 27/09 : il écartait « le chemin rendu
     est celui de la source », qui venait justement de devenir le cas NORMAL. *Un test qui exclut le
     nouveau comportement le déclare conforme en silence* ;
  2. le test mesure **le décor et non le geste** — vécu le même jour : un budget de temps qui
     chronométrait le `django.setup()` du sous-processus (46 s) au lieu de la sonde (0,04 s) ;
  3. la brique **modifie son entrée EN PLACE** et le test prend sa référence APRÈS l'appel — vécu le
     2026-10-29 (`blur_box_inside`) : le rapport « détail restant / détail d'origine » divisait par
     l'image déjà floutée, donc valait 1 quel que soit le flou ; la mutation est restée verte deux
     fois. ✅ Mesurer la référence AVANT l'appel, et passer une COPIE à la brique.
  4. le **faux échoue de LUI-MÊME, pour une autre raison** — vécu le 2026-11-10 (essai musical) :
     la garde « le rappel du moteur à deux arguments casse le rappel du composer » exigeait une
     `TypeError` ; la mutation retirait le rappel de l'essai, et le faux backend appelait alors
     `None(…)` — `TypeError` aussi, garde verte. ✅ Une garde d'échec vérifie le MESSAGE propre au
     défaut (ici la forme d'appel enregistrée, `args=(0.5, 'Generating')`), jamais le seul type
     d'exception ; et le faux n'exerce que ce qu'on lui donne (`if progress_callback:`).
  5. le test FABRIQUE la déclaration au lieu de lire la vraie — vécu le 2026-12-28 : la garde de la « Sortie » d'une version
     construisait une étape avec `outputs=[…]` ; la vraie (`output_spec`) n'en déclare aucun, et le geste échouait à chaque fois,
     test vert. Vu par un relecteur neuf. ✅ Prendre la déclaration là où l'app la lit (`PIPELINE.spec('output')`).

## 4. Pièges VÉCUS du harnais de contre-épreuve

- **2026-09-22 — un harnais faux accuse le code.** Trois scénarios JS lancés en PARALLÈLE dans le
  même contexte V8 partageaient leurs variables : les résultats se mélangeaient et le code semblait
  fautif. *Chaîner* (promesses en série) au lieu de lancer tout de front.
- **2026-09-27 — l'ORM hors du contexte Playwright.** Toute lecture de base faite DANS
  `sync_playwright()` lève `SynchronousOnlyOperation` : lire les jetons AVANT d'ouvrir le
  navigateur. (Écrit dans l'en-tête du module de smoke ; je l'ai lu après être tombé dedans.)
- **Neutraliser trop haut ne prouve rien** : patcher la fonction que le test appelle lui-même fait
  échouer le test pour la mauvaise raison. Viser la brique **sous** le comportement mesuré.
- **2026-10-13 — dans V8, une PROMESSE ne se règle qu'ENTRE deux `eval`** (`py_mini_racer`). Deux
  fois le même jour, une contre-épreuve écrite en UN seul `eval` (geste, réponse, minuterie,
  lecture) a rendu le même résultat pour le code sain et le code muté : la réponse était encore
  « en vol » au moment de lire. ✅ Découper comme le test qu'on éprouve : un `eval` par étape, et un
  tour de minuterie par `eval` quand une réponse doit se régler avant le suivant. *Deux résultats
  identiques sain / muté accusent d'abord le harnais.*
- **2026-10-13 — une garde qui BOUCLE sur un ensemble peut boucler sur RIEN.** « Le demandeur ne
  reçoit aucun bouton » parcourait les notifications du demandeur — qui ne reçoit jamais ce type :
  vert avec la garde retirée. ✅ Exiger l'élément qu'on vérifie (`(item,) = [...]` plutôt qu'un
  `for`) : le dépaquetage échoue si l'ensemble est vide. Seule la mutation l'a montré.
- 🔴 **2026-10-18 — une mutation par ÉDITION se restaure PAR POSITION, jamais en recherchant le
  texte muté.** Quand le patch d'attribut ne suffit pas (un appel retiré d'une vue, une ligne de
  JS), on mute le fichier. Ma restauration faisait `replace(muté, original, 1)` : le texte muté
  (« `    step` », quatre espaces et un mot) existait PLUS HAUT dans le fichier — l'original s'est
  réinséré au mauvais endroit, au milieu d'une autre fonction de `gateway/core.py`. Ce qui l'a
  vu : l'assertion de fin `octets restaurés == octets d'avant`, qui a arrêté le script ; réparé à
  la main, revérifié par `git diff --numstat` avant tout commit.
  ✅ Le geste : exiger que l'original apparaisse UNE fois (`count == 1`), noter sa POSITION, muter
  à cette position, restaurer à cette même position (`cur[at:at+len(muté)] == muté` vérifié
  d'abord), puis comparer les octets à ceux d'avant. *Une restauration qui cherche ce qu'elle a
  écrit trouve aussi ce que d'autres ont écrit.* (Et jamais par copie d'un fichier co-édité.)

- 🔴 **2026-10-29 — une mutation par ÉDITION est vue par les AUTRES instances.** Huit sondes
  `sed` dans l'arbre partagé (`document_text.py`, `reader/tasks.py`), chacune restaurée quelques
  secondes plus tard, octets vérifiés : la suite de Portage Apps, lancée dans la même fenêtre, a
  vu `reader.tests_pipeline` ROUGE et l'a signalé comme un défaut du commit. ✅ Préférer le patch
  d'attribut (`mock.patch`, local au processus) ; quand seule une édition atteint la brique, la
  faire dans une COPIE isolée (`git worktree add` de HEAD, harnais de `AGENTS.md` : `.env` et
  migrations recopiés), jamais dans l'arbre où d'autres lancent leurs tests.
  🔴 **Récidive le 2026-11-06, règle lue et pourtant contournée** : un pilote de 21 mutations
  ÉCRIVAIT chaque mutation dans l'arbre (copie, remplacement, restauration à l'octet) — dont une
  sur le `.js` SERVI. `ps` a montré trois suites d'autres instances en cours : arrêté pendant la
  première (SIGINT, le `finally` a restauré), empreintes revérifiées. Ce qui manquait n'était pas
  la règle mais l'OUTIL qui la rend facile : `mutate_in_process.py` (§2), qui mute une ligne sans
  toucher au disque. ✅ Avant tout passage : `ps -eo pid,etime,args | grep "manage.py test"`.
- **2026-10-21 — une fonction LIÉE À L'IMPORT échappe au patch d'attribut.** La garde de
  l'écrivain du niveau d'un compte importait `set_account_tier` en tête de module
  (`from wama.accounts.permissions import set_account_tier`) : neutraliser l'attribut du module
  n'atteignait pas l'objet déjà lié, et la mutation par ÉDITION du fichier non plus tant que le
  module de test gardait l'ancienne fonction. ✅ Après la mutation : `importlib.reload(<brique>)`
  PUIS `sys.modules.pop('<module de test>')` avant de lancer le runner (il réimporte), et la même
  restauration à la fin. *Le patch atteint ce qui se résout à l'appel, pas ce qui l'a déjà été.*

- **2026-10-27 — en bash, une fonction de restauration PARTAGE la variable de la boucle.** Une
  contre-épreuve par brique (« remettre chaque JS servi à HEAD, un par un ») appelait `restore()`
  en tête de boucle ; `restore` bouclait elle-même avec `for f in …` : à son retour, `$f` valait
  le DERNIER fichier de sa liste. Les trois passes ont muté la même brique — trois fois le même
  rouge, attribué à trois briques différentes par l'en-tête affiché. Vu en lisant les NOMS des
  rouges (tous ceux du chat), pas leur nombre. ✅ `local g` dans toute fonction appelée depuis une
  boucle ; et une passe par mutation doit afficher des rouges DIFFÉRENTS — *trois sorties
  identiques pour trois mutations accusent d'abord le harnais.*

- **2026-12-26 — une garde qui lit son fichier par `open()` n'est PAS mutée** : `mutate_in_process.py`
  mute `Path.read_text` (et l'import d'un `.py`, et un gabarit) — une garde de feuille de style lue
  par `with open(…)` serait restée verte sans rien prouver. ✅ Lire par `Path(…).read_text` dans la
  garde. Et le même jour : un correctif de DEUX lignes dont la garde n'exerçait qu'une — la mutation
  de l'autre est restée verte (une card sans enveloppe dont le compte retombe à zéro) ; chaque ligne
  d'un correctif se mute, et un vert se solde par un cas de plus dans la garde, pas par le retrait
  de la mutation.
- **2026-10-27 — muter le fichier que la garde LIT, pas son jumeau.** Une garde du noyau des
  surfaces lisait la SOURCE (`wama/common/static/…`) ; ma mutation visait la copie SERVIE
  (`staticfiles/…`) : vert, que j'aurais pu lire comme « garde aveugle ». ✅ Avant de muter, lire
  dans le test quel chemin il ouvre (`STATIC = …`, `_js()`, `staticfiles`) ; un fichier synchronisé
  en deux copies se mute à celle-là.
- 🔴 **2026-10-27 — contre le LIVE, la mutation se fait DANS LE NAVIGATEUR du scénario, jamais
  sur le disque.** Les scénarios nocturnes visent le gunicorn en service : réécrire un `.js` ou un
  `.css` servi l'enverrait à tous les comptes. ✅ Le scénario accepte un `page_hook(page)` ; la
  contre-épreuve y pose `page.route(<motif>, handler)` qui fait `route.fetch()`, remplace le
  texte et `route.fulfill(...)` — le serveur et les autres utilisateurs ne voient rien. Relever
  le nombre d'occurrences remplacées : ⚠ un motif GLOB (`'**/wama-surface.js'`) ne prend PAS une
  URL statique qui porte `?v=…` — trois contre-épreuves « vertes » sans mutation posée (`[]`) ;
  un motif `re.compile(r'/js/…\.js')` les a posées (`[1, 1, 1]`) et rendues rouges. *Une
  contre-épreuve verte dont la mutation n'a pas été posée ne prouve rien — compter la pose.*
  ⚠ **Et un rouge ne prouve rien sans TÉMOIN** (2026-12-24, classeurs) : trois rouges, tous à la même ligne, AVANT la
  brique neutralisée — le détour `page.route` bloquait lui-même un `POST` de la page. ⚠ Deux pièges vécus le 2026-12-24 : sous WSL, `curl` passe par le PROXY,
  dont la réponse 503 fait croire le serveur prêt (`curl --noproxy '*' -sf`, `no_proxy='*'`) ; et deux
  `run_nightly_tests` en même temps s'effacent leurs témoins (balayage de sortie) — des 404 et un ZIP vide sans
  défaut de code : une série à la fois, et lire l'heure des autres rapports. Toujours jouer d'abord le même
  montage sans mutation (VERT exigé). Sortie de secours sur un serveur JETABLE : y remplacer
  `staticfiles.handlers.serve` pour servir le fichier modifié, sans détour dans la page.

- 🔴 **2026-12-26 — un rouge en `errors=` de TOUS les sous-cas dénonce le test, pas la mutation.** Onze erreurs sur onze,
  cas non visés compris : le test remplaçait `celery.result.AsyncResult` avant que l'app Celery ait fini de se charger ; joué
  SEUL il échouait déjà, et la suite complète, qui la charge plus tôt, le masquait. ✅ Une garde neuve se joue aussi seule,
  sans mutation, avant sa contre-épreuve ; et un objet de Celery se remplace après `patch.object(<tâche>, …)`, qui la charge.

- 🔴 **2026-12-26 — un scénario qui décide « rien à mesurer ici » D'APRÈS la chose mesurée est aveugle.** Le geste
  du volet retient les listes de modèles, choisit une card, et exigeait que le volet soit inerte ; quand il ne
  l'était pas, il concluait « cette page n'attend pas de liste » et passait. Attente neutralisée : VERT. ✅ Le
  « non applicable » se lit sur une AUTRE donnée que la règle gardée (ici : un menu du volet attend encore sa
  liste), et l'absence de l'effet devient alors une faute. Une phase ajoutée à un scénario se neutralise comme
  une garde : son silence ressemble à un succès.
- ⚠ **Même jour — `page.route` retenu : relâcher chaque réponse AVANT `page.unroute`.** `unroute` les relâche
  lui-même : `continue_()` ensuite lève « Route is already handled », selon la charge (vert huit fois à la main,
  rouge sur six apps en campagne). Et ce qui doit arriver « pendant un rechargement » se déclenche à
  `framenavigated`, pas avant `reload()` : si le serveur tarde, l'ancienne page, encore vivante, le traite.

## 5. Ce que la contre-épreuve ne remplace pas

Le GESTE RÉEL. Une garde peut mesurer exactement ce qu'on croit et le geste rester cassé à l'écran :
un statut HTTP 409 « prévu » écrivait une erreur dans la console du navigateur — trouvé par le
scénario nocturne, invisible pour 23 contrats Python verts et leurs contre-épreuves. Contre-épreuve
ET smoke : elles ne répondent pas à la même question.
