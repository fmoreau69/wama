"""Numéros (ligne ANCIENNE) des hunks -U0 d'un fichier dont une ligne +/- porte un de mes marqueurs.
Échoue si le total ajouts/suppressions des hunks retenus n'est pas celui que j'ai écrit."""
import re, subprocess, sys
path, expected, markers = sys.argv[1], sys.argv[2], [re.compile(m) for m in sys.argv[3:]]
diff = subprocess.run(['git', 'diff', '-U0', 'HEAD', '--', path], capture_output=True, check=True).stdout.decode('utf-8', 'replace')
hunks, cur = [], None
for line in diff.split('\n'):
    m = re.match(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@', line)
    if m:
        cur = {'old': int(m.group(1)), 'del': int(m.group(2) or 1), 'add': int(m.group(4) or 1), 'lines': []}
        hunks.append(cur)
    elif cur is not None and line[:1] in '+-' and not line.startswith(('+++', '---')):
        cur['lines'].append(line)
mine = [h for h in hunks if any(k.search(l) for l in h['lines'] for k in markers)]
got = f"{sum(h['add'] for h in mine)}/{sum(h['del'] for h in mine)}"
if got != expected:
    sys.exit(f"{path} : hunks retenus {[h['old'] for h in mine]} = {got}, attendu {expected}")
print(' '.join(str(h['old']) for h in mine))
