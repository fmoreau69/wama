# CLAUDE.md — harnais Claude Code (WAMA)

@AGENTS.md

> ⚠ **La doctrine WAMA n'est PAS dans ce fichier** — elle est dans `AGENTS.md`, importé
> par la ligne ci-dessus, et c'est là qu'elle se modifie. Ce fichier ne garde que ce qui
> n'a de sens que **dans Claude Code** : le matcher de permissions de
> `.claude/settings.local.json` et les hooks de `.claude/hooks/`. Donner ces règles à
> Codex ou Copilot leur imposerait des interdits sans objet.
>
> **Si l'import `@AGENTS.md` ne se voit pas dans une session, lire `AGENTS.md`
> directement** — c'est lui qui fait foi, ce fichier n'en est jamais un résumé.

## Ce que porte `AGENTS.md` (index, pas un résumé)

Philosophie en 6 points · une demande se TERMINE, pas de restes · vérifier la route avant de PROPOSER · discipline git
multi-instances · un test ne tourne que par le lanceur WAMA (`media/` ne s'efface jamais) ·
patches de venv · nommage des dossiers et langue des identifiants ·
un monde n'est pas un sous-dossier du substrat · pas de `.md` concurrent (+ table des
fichiers de référence par domaine) · centralisation dans `common/` · librairies et modèles
par la route d'installation, aucune dérive · ajout d'un modèle AI · conventions UI &
architecture · collaboration wama-dev-ai · modèles imager actifs.

---

## 🔴 TOUT DÉVELOPPEMENT SE DÉROULE DANS `/implementation`

> Demande de Fabien, 2026-12-18 : *« ce que je t'indique là, je dois sans arrêt le répéter »* —
> rien réinventer, ne pas deviner, confronter la doc au code, suivre la route, schéma-driven, ne
> rien casser ni perdre. Dès qu'une implémentation commence (correction, portage, retrait
> compris), charger le skill `implementation` ; les skills de domaine se déroulent dans son cadre,
> et sa revérification courte (§4) ferme chaque livrable. `/reverif` reste la passe à neuf.

---

## 🔴 RÈGLE OBLIGATOIRE : JAMAIS de `cd` EN PRÉFIXE DE COMMANDE SHELL

> Le répertoire de travail est **déjà** `D:\WAMA\web-app-for-media-automation`. Préfixer une
> commande par `cd` (ex. `cd /d/WAMA/... && cmd`) **déclenche une validation de permission à chaque
> appel** et **bloque la progression**. C'est inutile et coûteux.

- ❌ `cd /d/WAMA/web-app-for-media-automation && cp a b`
- ✅ `cp a b` (chemins relatifs au repo) ou chemins **absolus** si besoin d'un autre dossier.
- Pour exécuter dans WSL2 : `wsl.exe -e bash -lc '... && python ...'` (le `cd` est alors **dans** la
  chaîne WSL, pas un préfixe de la commande Bash hôte — c'est toléré).
- Appliqué par `.claude/hooks/block_cd_prefix.py`.

---

## 🔴 HOOKS BRANCHÉS (constat du 2026-10-31, mesuré : `.claude/settings.json:3-21`)

> Les hooks sont déclarés dans `.claude/settings.json` (versionné, qui porte aussi un socle de
> permissions `allow`/`ask`) ; les permissions propres au poste dans `.claude/settings.local.json`.
> Trois hooks `PreToolUse` sur `Bash|PowerShell` :

- `block_cd_prefix.py` — refuse un `cd` en tête de commande (règle ci-dessus) ;
- `block_shell_file_read.py` — refuse la LECTURE d'un fichier par one-liner shell (`sed -n`,
  `head`, `Get-Content … | ForEach-Object`…) quand l'outil Read/Grep a l'équivalent exact ; ce
  qui écrit, transforme ou agrège passe ;
- `block_composite_oneliner.py` — règle ci-dessous.

Un quatrième, depuis le 2026-12-29, sur tout outil qui ouvre un fichier (`Read`, `Grep`, `Glob`, `Edit`…, `Bash`,
`PowerShell`) : `protected_files.py` — un fichier de `media/` marqué « Données sensibles » dans WAMA est REFUSÉ, un
fichier verrouillé ou un dossier qui en contient demande l'accord (`ROADMAP §16.4bis`). Un refus ne se contourne pas
par un autre chemin : c'est la décision du propriétaire de la donnée.

---

## 🔴 RÈGLE OBLIGATOIRE : UNE COMMANDE COMMENCE PAR UN EXÉCUTABLE (sinon : encapsuler)

> Une règle de permission est un **préfixe**. Une commande qui commence par `$var = …`, `(`, `&`,
> `foreach`, `try` n'en offre aucun : elle **ne pourra JAMAIS être autorisée durablement**, coûtera
> une validation à chaque appel, et n'ajoutera qu'un littéral mort dans `settings.local.json`.
> Mesuré le 10/08 : **52 des 74 entrées** réaccumulées en 4 jours étaient de tels littéraux.

- ❌ `$pw = (Get-Content .env | Where-Object …); & "C:\…\psql.exe" -c "…"`
- ✅ `Write <scratchpad>/step.ps1` puis `pwsh -NoProfile -File <scratchpad>/step.ps1`
- ✅ Une commande à préfixe reste libre, **pipes compris** : `Get-ChildItem … | Where-Object …`,
  `wsl.exe -e bash -lc "… && …"`. Le pipe n'a jamais été le problème (vérifié : la surface Bash,
  truffée de pipes, était couverte à 100 %).
- Appliqué par `.claude/hooks/block_composite_oneliner.py` (n'agit que sur l'outil PowerShell).
- **Écrire toute règle sur LES DEUX outils** (`Bash(...)` ET `PowerShell(...)`) et dans la graphie
  réellement émise : c'est l'asymétrie entre les deux qui causait 100 % des sollicitations résiduelles.

---
