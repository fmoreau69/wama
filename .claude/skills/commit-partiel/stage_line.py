"""Pose dans l'index (GIT_INDEX_FILE de l'appelant) le blob de HEAD où les lignes repérées par leurs
PRÉFIXES (un ou plusieurs : `stage_line.py <fichier> <préfixe> [<préfixe>…]`) prennent la valeur de
l'arbre de travail — pour une doc générée qui porte aussi le travail d'autrui dans d'autres lignes
(et parfois dans la ligne voisine du même hunk). Échoue si un préfixe n'est pas unique des deux
côtés, ou si sa ligne n'a pas changé.

⚠ TOUTES les lignes d'un fichier en UN appel (2026-12-23) : chaque appel repart du blob de HEAD, un
second appel effaçait donc la ligne posée par le premier (vu par la garde du `numstat`, avant le
commit)."""
import subprocess
import sys

path, prefixes = sys.argv[1], [a.encode('utf-8') for a in sys.argv[2:]]
assert prefixes, 'au moins un préfixe'
head = subprocess.run(['git', 'show', 'HEAD:' + path], capture_output=True, check=True).stdout
tree = open(path, 'rb').read()


def lines(b):
    return b.split(b'\n')


h, t = lines(head), lines(tree)
posed = []
for prefix in prefixes:
    hi = [i for i, l in enumerate(h) if l.startswith(prefix)]
    ti = [l for l in t if l.startswith(prefix)]
    assert len(hi) == 1 and len(ti) == 1, (path, prefix, len(hi), len(ti))
    new = ti[0]
    # La fin de ligne est celle de HEAD, dans les DEUX sens : une copie de travail en CRLF (Windows)
    # ne doit pas faire entrer un `\r` dans un blob LF — git cesse alors de normaliser le fichier,
    # et tout diff le montre entièrement changé (vécu le 2026-10-31, `docs/dev/briques.md`).
    if h[hi[0]].endswith(b'\r') and not new.endswith(b'\r'):
        new += b'\r'
    elif not h[hi[0]].endswith(b'\r') and new.endswith(b'\r'):
        new = new[:-1]
    assert h[hi[0]].rstrip(b'\r') != new.rstrip(b'\r'), ('ligne inchangée', prefix)
    h[hi[0]] = new
    posed.append(hi[0] + 1)
blob = subprocess.run(['git', 'hash-object', '-w', '--stdin'], input=b'\n'.join(h),
                      capture_output=True, check=True).stdout.decode().strip()
mode = subprocess.run(['git', 'ls-files', '-s', '--', path], capture_output=True,
                      check=True).stdout.decode().split()[0]
subprocess.run(['git', 'update-index', '--cacheinfo', f'{mode},{blob},{path}'], check=True)
print(f'{path} : ligne(s) {posed} posée(s) -> blob {blob[:12]}')
