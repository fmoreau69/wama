---
name: supervision
description: Lire l'ÉTAT DES LIEUX des process de WAMA — échecs récents avec leur cause et leur classe (passagère, défaut de route, indéterminée), ce qui tourne, les services qui servent un code plus ancien que le dépôt, les décisions en attente — puis proposer le geste de chaque classe (retenter, corriger la route, relancer puis poursuivre). Utiliser quand l'utilisateur dit « supervision », « où en est-on ? », « qu'est-ce qui a échoué ? », « pourquoi ça bloque ? », « faut-il relancer ? », ou après une relance de WAMA pour vérifier ce qui sert le code neuf.
---

# /supervision — l'état des lieux, puis le geste de chaque classe

> ⚠ CANDIDAT (n=1, 2026-12-10) — écrit avec le palier S1 de `WAMA_APP_GENERATION_ROUTE §10.8`,
> pas encore éprouvé sur une seconde session.

Domicile : `docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.8` (plan, table des
classes au 10.8.5, paliers au 10.8.8). Brique : `wama/common/services/process_supervision.py`.

## 1. Lire — la même lecture que la page et l'assistant

```
wsl.exe -e bash -lc "cd /mnt/d/WAMA/web-app-for-media-automation && venv_linux/bin/python manage.py shell < <scratchpad>/state.py"
```
avec `state.py` :
```python
from wama.accounts.permissions import administrators
from wama.common.services.process_supervision import overview
state = overview(administrators()[0])      # lecture seule (rien n'est écrit) ; jamais une session forgée
for key in ('failures', 'running', 'served'):
    print(key, len(state[key]))
    for row in state[key][:15]:
        print('  ', {k: row.get(k) for k in ('overtaken', 'changed_since', 'class', 'title', 'cause', 'key', 'label',
                                             'status', 'stale', 'changed')})
print('decisions', len(state['decisions']))
```
Côté interface : page Exploitation, section « Supervision » ; côté assistant :
`get_supervision_state`. Les trois lisent `overview` — une divergence entre eux est un défaut.

## 2. Le geste de chaque classe (§10.8.5)

| classe | ce qu'on fait |
|---|---|
| `overtaken` rempli (2026-12-26) | rien : la suite l'a dépassé, la raison est dite — à lire AVANT la classe |
| `changed_since` rempli | lire la ligne telle qu'elle est (`code_now`) avant de parler d'un défaut : il est peut-être corrigé |
| passagère | retenter le MÊME geste (bouton de la card, « Mener jusqu'à l'usage », rôle relancé) |
| défaut de route | lire la cause, corriger la ROUTE — pour un modèle, `/route-modele §3` ; jamais la sortie à la main |
| indéterminée | lire le journal de la tâche (`logs/dev_jobs/<id>.log`, la card, le worker) ; une signature nouvelle et récurrente entre dans `ROUTE_GAP_SIGNATURES` ou la règle de `network_retry`, avec sa garde |
| service `stale` | le dire à Fabien, avec sa `key` (celle de `control_service`) : relancer est SON geste (jamais l'agent), puis poursuivre |
| décision | elle reste dans la file ; « Valider » est un geste d'administrateur |

## 3. Pièges

- Un service démarré AVANT le palier S1 (2026-12-10) n'a pas noté son démarrage : la colonne
  « code servi » se remplit à la relance suivante. Seul un SERVICE déclaré par
  `scripts/wama_services.sh` se note (`service_key`) : un `manage.py shell` ou une commande, non.
- `stale` liste les fichiers `.py` (hors tests, migrations, `wama-dev-ai`) modifiés SUR LE DISQUE
  depuis le démarrage — commités ou non. Un fichier que CE service ne charge pas compte quand
  même (relancer reste sans risque). Le relevé est mis en cache une minute.
- Les échecs viennent des notifications `job_failed` : une famille qui n'écrit pas encore sa fin
  par `notify_job_end` (actions de librairie, Lab, nocturne — reste de S1) n'y apparaît pas.
