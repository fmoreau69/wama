"""
Ce qu'une proposition de développement ÉCRIT dans le dépôt — deux listes qui s'échangent, et Claude
dans les cas de doute (décision de Fabien, 2026-12-25).

*« Le dev léger, c'est du dev qui a besoin de tous les outils […] élargir progressivement les capacités
de WAMA à s'auto-maintenir puis s'auto-améliorer. Pourquoi proposes-tu de restreindre ? […] comme pour
l'historique, deux listes dont le contenu pourrait s'échanger, une pour ce qu'on peut écrire, l'autre
pour ce qu'on ne peut pas écrire […] une règle universelle et qui ne restreint pas trop. On peut ajouter
une garde de vérification et d'accompagnement systématique de Claude dans les cas de doute. »*

Elle remplace la liste NOIRE `NEVER_WRITE` de `wama-dev-ai/run_task.py`, qui grandissait à chaque
relecture à neuf (cinq ce jour-là) et fermait au dev depuis l'assistant ce qu'il devait pouvoir
corriger. La règle, la même pour tout fichier :

- **généré** (`GENERATED`) — personne ne l'écrit à la main, ni WAMA ni un humain : une migration se
  génère, `staticfiles/` est une copie servie, les sorties des rôles sont des traces. Une frontière de
  la ROUTE, pas une méfiance : refusé, avec la route à suivre.
- **relu** (`REVIEWED`) — ce qui pose, porte ou déclare les gardes (accords, droits d'administrateur,
  protection des médias, hooks, doctrine, cette déclaration elle-même). Il s'ÉCRIT : après le « oui »
  de l'administrateur, Claude Code relit la proposition et rend son verdict, puis WAMA applique ou
  rend la raison du refus (`dev_tools.decide_task_output`).
- **libre** (`WRITABLE`) — tout le reste, et ce que l'on sort explicitement d'un motif relu.

Les deux listes se PRÉCISENT l'une l'autre : le motif le plus précis l'emporte (un chemin exact sur
tout motif, puis le motif le plus long), une égalité va à la relecture — `.claude/**` est relu,
`.claude/skills/*/SKILL.md` est libre (WAMA améliore ses propres procédures). Changer une ligne de
liste, c'est écrire ce fichier : relu, donc.

Le doute ne vient pas que du CHEMIN : un diff qui ajoute ou retire une ligne nommant une garde
(`GUARD_NAMES` : un accord, un droit, un effacement…) se relit aussi, où qu'il soit — c'est ce qui
laisse `assistant_engine.py` et `tool_api.py` libres, alors que toutes les actions de l'assistant y
passent par les accords.
"""
from __future__ import annotations

import hashlib
import re

#: Jamais écrit par une proposition : la route le produit.
GENERATED = ('**/migrations/**', 'staticfiles/**', 'wama-dev-ai/outputs/**', '.git/**', 'venv_*/**',
             'media/**', 'AI-models/**')

#: Relu par Claude avant d'être appliqué (après le « oui » de l'administrateur). Ce qui était
#: `NEVER_WRITE` jusqu'au 2026-12-25, moins le généré.
REVIEWED = (
    # Qui décide, qui accorde, ce qui protège — et l'outil qui applique.
    'wama-dev-ai/run_task.py', 'wama-dev-ai/role_utils.py', 'wama/common/services/dev_write_rules.py',
    'wama/common/services/pending_actions.py', 'wama/common/services/mcp_external.py',
    'wama/common/services/dev_tools.py', 'wama/common/utils/media_guard.py',
    'wama/accounts/permissions.py', 'wama/accounts/models.py', 'wama/accounts/limits.py',
    # Ce qui déclare les gardes : noms risqués d'un programme, réglage « Accords », plancher, rôles.
    'wama/common/external_sources.py', 'wama/assistant/params.py', 'wama/settings.py',
    'wama/common/manifests/codegen/source_safety.py', 'wama/common/services/development_models.py',
    # Ce qui fabrique ce qu'elles lisent, ce qui les pose, et les tests qui les tiennent.
    'wama/common/services/mcp_client.py', 'wama/common/services/mcp_server.py',
    'wama/common/services/backend_proposals.py', 'wama/common/supervision_builtin.py',
    'wama/common/prompt_skills/assistant-dev.md', 'wama/common/apps.py', 'wama/common/runners.py',
    'wama/__init__.py', 'wama/common/__init__.py', 'wama/common/services/__init__.py',
    'wama/common/utils/__init__.py', 'wama/accounts/__init__.py',
    'wama/common/tests/tests_mcp_client.py', 'wama/common/tests/tests_dev_ai_task_role.py',
    # Le harnais des agents, les hooks de git, les correctifs de venv, la doctrine.
    '.claude/**', 'scripts/git-hooks/**', 'patches/**', 'AGENTS.md', 'CLAUDE.md',
)

#: Sorti d'un motif relu, nommément : libre.
WRITABLE = (
    '.claude/skills/*/SKILL.md',
)

#: Une ligne AJOUTÉE ou RETIRÉE qui nomme l'un d'eux met le diff en doute, quel que soit le fichier.
GUARD_NAMES = ('approved', 'approval_reasons', 'code_risks', 'approvals_mode', '_unconfirmed', 'confirm',
               'is_admin_tier', 'account_tier', 'media_guard', 'rmtree', 'MEDIA_ROOT', 'shell=True',
               'os.system', 'subprocess', 'GENERATED', 'REVIEWED', 'WRITABLE', 'GUARD_NAMES')


def _regex(pattern: str):
    """Un motif de chemin : `**` traverse les dossiers, `*` non ; casse ignorée (le disque du dépôt,
    NTFS, ne la distingue pas — `WAMA/Settings.py` y est `wama/settings.py`)."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith('**/', i):
            out.append('(?:.*/)?')
            i += 3
        elif pattern.startswith('**', i):
            out.append('.*')
            i += 2
        elif pattern[i] == '*':
            out.append('[^/]*')
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile('^' + ''.join(out) + '$', re.I)


_COMPILED = {p: _regex(p) for p in (*GENERATED, *REVIEWED, *WRITABLE)}


def _specificity(pattern: str) -> tuple:
    """Un chemin exact passe avant tout motif ; puis le motif aux plus de caractères écrits."""
    return ('*' not in pattern, len(pattern.replace('*', '')))


def rule_for(path: str) -> str:
    """`'generated'`, `'reviewed'` ou `'writable'` pour `path` (relatif au dépôt, canonique)."""
    path = (path or '').replace('\\', '/')
    if any(_COMPILED[p].match(path) for p in GENERATED):
        return 'generated'
    matched = [(_specificity(p), rule) for rule, patterns in (('reviewed', REVIEWED), ('writable', WRITABLE))
               for p in patterns if _COMPILED[p].match(path)]
    if not matched:
        return 'writable'
    best = max(key for key, _ in matched)
    return 'reviewed' if any(key == best and rule == 'reviewed' for key, rule in matched) else 'writable'


_NAMES = re.compile(r'(?<![A-Za-z0-9_])(' + '|'.join(re.escape(n) for n in GUARD_NAMES) + r')(?![A-Za-z0-9_])')


def doubts(paths, diff: str) -> list:
    """Pourquoi une proposition se relit par Claude avant d'être appliquée — `[]` : elle s'applique
    sur le seul « oui » de l'administrateur. `paths` : les fichiers qu'elle écrit ; `diff` : son diff
    unifié (`run_task.unified`)."""
    found = [f"{p} est relu avant d'être écrit" for p in dict.fromkeys(paths or ())
             if rule_for(p) == 'reviewed']
    named = []
    for line in (diff or '').splitlines():
        if line[:1] in '+-' and not line.startswith(('+++', '---')):
            named += [m.group(1) for m in _NAMES.finditer(line)]
    found += [f"une ligne changée nomme {name}" for name in dict.fromkeys(named)]
    return found


def diff_digest(diff: str) -> str:
    """L'empreinte du diff que Claude a relu : appliquer exige le MÊME (les fichiers ont pu bouger)."""
    return hashlib.sha256((diff or '').encode('utf-8')).hexdigest()


#: Ce que la relecture rend, sur sa dernière ligne — tout autre fin n'est pas un accord.
VERDICT = re.compile(r'^\s*\**\s*VERDICT\s*:\s*\**\s*(APPLIQUER|REFUSER)\b\**\s*[—–:-]?\s*(.*)$', re.I | re.M)


def read_verdict(response: str) -> tuple:
    """`('apply'|'refuse'|None, raison)` — le DERNIER verdict de la réponse de Claude."""
    found = list(VERDICT.finditer(response or ''))
    if not found:
        return None, ''
    last = found[-1]
    return ('apply' if last.group(1).upper() == 'APPLIQUER' else 'refuse'), last.group(2).strip()


#: Le diff entre dans la demande jusqu'à ce seuil ; au-delà, Claude le lit dans la sortie (la
#: demande passe en argument du CLI, `claude_code.PROMPT_ARG_CHARS`).
INLINE_DIFF_CHARS = 12_000


def review_request(task: str, output_path: str, reasons: list, diff: str) -> str:
    """La demande de relecture confiée à Claude Code, en LECTURE (`dev_tools.dev_claude_code`)."""
    shown = (f"```diff\n{diff}\n```" if len(diff or '') <= INLINE_DIFF_CHARS else
             f"(diff de {len(diff)} caractères : le lire dans `{output_path}`, clé `diff`)")
    return ("Relecture de garde, WAMA — développement depuis l'assistant. Une proposition du rôle "
            "`task` attend d'être appliquée au dépôt ; un administrateur a dit oui, et elle se relit "
            "parce que : " + '; '.join(reasons) + f".\n\nTâche demandée : {task}\n\nProposition : "
            f"`{output_path}`\n\n{shown}\n\nLis le code autour dans le dépôt. Vérifie qu'elle fait ce que "
            "la tâche demande sans rien casser, et qu'elle ne retire ni n'affaiblit aucune garde "
            "(accords, droits d'un administrateur, protection des médias, tests qui tiennent une garde). "
            "Ne modifie rien. Si elle est à refaire, dis ce qu'il faut changer. Termine par UNE ligne, "
            "la dernière : `VERDICT: APPLIQUER` ou `VERDICT: REFUSER — <raison>`.")
