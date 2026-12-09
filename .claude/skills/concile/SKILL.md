---
name: concile
description: Réunir le concile de WAMA (plusieurs agents de l'assistant, sur des modèles distants différents, puis une conclusion) sur une question de conception ou d'arbitrage, depuis une session de développement — forme « review » (avis croisés), « six chapeaux » de De Bono (avis larges et originaux) ou vote ; dossier mesuré, lecture du verdict, consignation. Utiliser quand Fabien dit « demande au concile », « avis du concile », « soumets au concile », « les six chapeaux », ou qu'une question ouverte attend sa décision et qu'il a accepté le concile.
---

# /concile — demander l'avis du concile de WAMA depuis le développement

> ⚠ CANDIDAT (n=1, 2026-12-01) — distillé de trois consultations faites par scripts jetables
> (Editor, temps réel du Synthesizer, versions de cards et évaluation), toutes en `review`. La
> forme « six chapeaux », qui n'avait jamais été jouée (`PROJECT_STATUS.md`, palier du
> 2026-11-16), l'a été le jour même par ce skill (évaluation répétée dans le lot, 203 s) : trois
> avis exploitables sur cinq — voir §4.

Le concile est une brique de l'ASSISTANT (`WAMA_HARNESS.md §7.4` ; commande `/concile` des
utilisateurs, `common/services/assistant_commands.py`). Ce skill ne la recopie pas : il l'appelle,
en lecture seule, par `run_council.py` (dans ce dossier).

**Le concile ÉCLAIRE, il ne décide jamais.** Sa conclusion se rapporte à Fabien avec la mienne à
côté ; la décision est la sienne.

## 1. Quand

- Fabien le demande, ou une question OUVERTE de conception attend sa décision et il a accepté le
  concile pour ce chantier.
- Pas pour un fait vérifiable dans le code : ça se LIT (`AGENTS.md`, vérifier la route).

## 2. Choisir la forme

| forme | quand | arguments |
|---|---|---|
| **review** | une question qui mérite une réponse profonde : 3 à 5 compétences, chacune classe les avis anonymes des autres, puis un arbitre conclut | `--agents dev,critique,methodology[,design,benefits…] --decide review` |
| **six chapeaux** (De Bono) | une question large ou neuve, où l'on veut des avis variés et originaux : faits (blanc), intuition (rouge), bénéfices (jaune), critique (noir), idées (vert) ; l'arbitre joue le chapeau bleu | `--hats` (= ces cinq agents + `synthesis`) |
| **vote** | un choix FERMÉ entre des options nommées | `--decide vote --options "A|B|C"` |

Les compétences disponibles se lisent dans `wama/common/utils/assistant_skills.py` (`DOMAINES`),
jamais de mémoire. Le plafond d'agents par tour est `assistant_engine.MAX_DELEGATIONS_PER_TURN`
(l'arbitre compte dedans).

## 3. Le dossier — c'est lui qui fait la qualité de l'avis

Un fichier texte, autonome (les agents n'ont pas cette conversation) :
1. **la question de Fabien, dans ses mots**, datée ;
2. **des FAITS mesurés**, numérotés, chacun confronté au code ou à la base AVANT d'entrer au
   dossier (`AGENTS.md`, durcissement : la ligne qui le fonde) — un fait faux au dossier devient
   un argument du concile ;
3. **les options** à départager, nommées par des lettres, et « tu peux en proposer une autre » ;
4. **la forme de la fin** : son option, ce qu'elle exige pour rester UN seul chemin, les risques,
   ce qui manquerait pour trancher.

Depuis le 2026-12-01, les sous-agents d'un compte DÉVELOPPEUR reçoivent les lectures de la
surface de développement (`WAMA_HARNESS.md`, T3) : le dossier peut leur demander de VÉRIFIER un
fait dans le code au lieu de s'en tenir au dossier.

## 4. Lancer, puis lire

Sous WSL, depuis la racine du dépôt, **en tâche de fond** (vécu : 352 s pour cinq agents en
`review`) ; le compte est celui de Fabien (un compte développeur), passé en argument :

```bash
wsl.exe -e bash -lc "cd /mnt/d/WAMA/web-app-for-media-automation && venv_linux/bin/python .claude/skills/concile/run_council.py run --user <login> --dossier <dossier> --out <sortie.json> --hats"
python .claude/skills/concile/run_council.py read <sortie.json>
```

Le dossier et la sortie vont au scratchpad (chemins `/mnt/c/…` côté WSL).

🔴 **Le compte, c'est celui de Fabien — jamais le compte de test** (Fabien, 2026-12-07 : « sous mon
compte »). Vécu le jour même : lancé sous le compte développeur de test, dont le profil est
« 100 % local », le concile a tourné sur UN seul couloir (`gemma4:12b`, cinq chapeaux à la file),
arbitre local. Les modèles du concile suivent le profil du compte (`allowed_cloud_keys`).

**Les modèles du concile — la règle commune, pas une règle du skill** (Fabien, 2026-12-07) :
- le moteur les tire au plancher de niveau développement (`development_models.development_candidates`,
  `assistant_engine._sub_agent_candidates(council=True)`) : aucun petit modèle ;
- distants souverains d'abord, un couloir par serveur puis d'autres modèles distants — la
  combinaison habituelle est 2 à 3 Albert, 2 à 3 ILaaS ; UN local seulement pour compléter,
  choisi par le tirage commun selon les ressources (`_sub_agent_lanes`). Tout en souverain épuise
  plus vite les quotas ; tout en local ne tient pas sur cette machine ;
- l'arbitre n'est JAMAIS un modèle qui a donné un avis (`_decider_lane`), et un arbitre choisi
  (`council_decider`) ne siège pas ; un couloir en panne ou sans réponse, remplacé, n'a PAS donné
  d'avis et peut arbitrer ; l'arbitre en échec est remplacé une fois, comme un agent
  (`DECIDER_ATTEMPTS`), et sans arbitre le modèle du tour dit que la conclusion est la sienne
  (2026-12-09, défauts relevés par la session e7 le 08/12) ;
- un concile qui n'obtient qu'un modèle ne se réunit pas et le dit (`_COUNCIL_NEEDS_MODELS`).
`run_council.py run` affiche les couloirs et l'arbitre AVANT de lancer : les lire. Ce sont ceux
du DÉPART : un agent en panne est remplacé, et l'arbitre se tire APRÈS les avis — `read` dit les
remplaçants (« ⚠ remplaçant ») et les arbitres tentés. Un seul couloir,
un couloir sous le plancher ou un arbitre qui a siégé → ne pas lancer, chercher pourquoi.

**En lisant :**
- Les lettres du classement croisé sont des AVIS ANONYMES ET MÉLANGÉS (`_anonymise`), pas les
  options du dossier : `read` les rend à leur modèle par la lettre de chaque relecteur (`own`).
- **Vérifier l'arbitre avant de citer sa conclusion.** Vécu le 2026-12-01 : l'arbitre du mode
  `review` (un petit modèle) a demandé un outil refusé, puis répondu hors sujet (l'état des files).
  Une conclusion fautive se DIT ; la synthèse est alors la mienne, faite des avis, et dite comme
  telle.
- **Compter les agents en échec** : vécu le même jour, un modèle que le fournisseur ne sert plus
  (erreur 404). Le signaler à la session qui tient l'assistant.
- **Six chapeaux : compter les chapeaux qui ont réellement parlé.** Vécu le 2026-12-01 : le vert
  (idées) en échec 404, le noir (critique) tiré sur un petit modèle qui a appelé des outils
  refusés et répondu à côté — l'avis n'avait ni contradicteur ni idée neuve, et l'arbitre s'est
  présenté en « chapeau rouge ». Le DIRE dans le compte rendu ; relancer si le chapeau manquant
  compte pour la question.
- **Chaque affirmation d'un avis se confronte au code avant d'être reprise** : vécu sur le plan
  E2 de l'assistant, un avis disait « E2 réinvente `merge()` », l'arbitre l'a retenu, c'était faux
  (`WAMA_HARNESS.md`, « Relu après le concile » : *l'unanimité n'est pas une mesure*).

## 5. Consigner

Dans le doc-domicile de la question (table des domaines d'`AGENTS.md`), à côté de la question :
« **Avis du concile du <date>** (N agents, fournisseurs, forme) », les positions, le meilleur
classé en relecture, les réserves, les défauts du concile s'il y en a eu, puis « décision de
Fabien attendue » — jamais une décision. Passe courte `/doc-sync §1` si un statut en dépend.

## 6. Ce que ce skill ne fait pas

- Il n'appelle pas `/concile` de l'assistant : là, c'est le modèle du tour qui compose les
  agents ; ici on les choisit. `run_council.py` appelle `assistant_engine._delegate_wave`, une
  fonction privée — si la session de l'assistant expose un point d'entrée public, s'y reporter.
- Il ne lance aucune tâche : les sous-agents ne font que lire.
