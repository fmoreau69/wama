#!/bin/sh
# Lance `closes_reminder.py` avec le Python du poste, sans jamais faire échouer l'appelant.
# Appelé par les hooks `post-commit` et `reference-transaction` avec la plage « <ancien>..<nouveau> ».
script="$(git rev-parse --show-toplevel)/scripts/closes_reminder.py"
[ -f "$script" ] && [ -z "$WAMA_NO_DOC_REMINDER" ] || exit 0
for python in python python3; do
    if "$python" -c '' 2>/dev/null; then
        PYTHONUTF8=1 timeout 30 "$python" "$script" "$1" >&2 2>/dev/null
        break
    fi
done
exit 0
