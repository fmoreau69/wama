"""Ce qu'une écriture de manifeste PERDRAIT — la garde des DEUX sens (2026-11-08, Fabien).

Un manifeste s'écrit dans les deux sens : on l'ÉDITE pour appliquer une modification aux registres
et au code (`ingest.write_back`), et on le RÉGÉNÈRE depuis eux après une modification
(`manifest_export`). Quand les deux arrivent en même temps, celui qui écrit le second efface ce que
l'autre a posé, et rien ne le disait : la perte gagne le corpus, puis revient par la synchro.
Vécu le jour même : Albert a cessé d'annoncer la vision de ses modèles, la base a perdu la modalité
`image` de trois modèles qui voient, et l'export s'apprêtait à la retirer du corpus versionné.

La règle, une seule pour les deux portes : un FAIT présent avant et absent après est une PERTE,
et une perte ne s'écrit que sur acceptation explicite (`--accept-losses` / `accept_losses=True`).
Un fait REMPLACÉ (une description réécrite, une mesure de plus) n'en est pas une : le remplacement
se voit au diff ; ce qui disparaît sans remplaçant ne se voit qu'en le cherchant.

Ce qui compte pour un fait :
  • une clé dont la valeur n'est pas vide, absente après ;
  • un élément de liste absent après — listes de scalaires comparées comme ENSEMBLES (l'ordre
    n'est pas un fait), listes d'objets appariées par leur clé naturelle (`kind:key` d'un
    `requires`, `name` d'un réglage, `id` d'un nœud…), sinon par leur contenu ;
  • une valeur non vide devenue vide.

À côté de `ingest.diff_dicts`, l'écart SYMÉTRIQUE d'un manifeste et de l'état courant (`drift`,
projection, `app_regen_check`) — et pas à sa place : il apparie les listes d'objets par INDICE, si
bien qu'un élément inséré en tête fait « changer » tous les suivants (mesuré le 2026-11-08 sur le
corpus : 808 faux écarts). Filtré sur ses côtés vides, il aurait rendu autant de fausses pertes.
Lui faire apparier par `_keyer` changerait trois consommateurs : c'est un chantier, pas un geste de
la garde.
"""
from __future__ import annotations

import json
from typing import Any

#: Clés qui NOMMENT un objet dans une liste, dans l'ordre où on les cherche. Une clé ne nomme que
#: si elle est UNIQUE dans la liste : les trois bornes `cap_from` d'un réglage de température
#: portent toutes `field: model` (2026-11-08, faux positifs au premier export gardé) — elles se
#: nomment alors par l'ensemble de ces clés, et à défaut par leur contenu entier.
NATURAL_KEYS = ('key', 'name', 'id', 'value', 'field', 'path', 'capability', 'mode')

#: Combien de pertes un message montre par manifeste (toutes restent dans la liste rendue).
SHOWN = 8

#: Clés dont la valeur est UN fait, remplacé d'un bloc — seule sa disparition est une perte. La
#: PROVENANCE d'une description (`description_source` : origine, adresses, modèle, date) date la
#: description qu'elle accompagne : la description réécrite, ses anciennes adresses ne sont pas des
#: faits perdus (2026-11-09 : 68 « pertes » au premier export après la réécriture des 63 résumés
#: en anglais, toutes des adresses de la provenance remplacée).
WHOLE_FACTS = ('description_source',)


def _empty(value) -> bool:
    return value is None or value == '' or value == [] or value == {}


def _content(item) -> str:
    return json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)


def _naming(item, names) -> str:
    return ','.join(f'{n}={item.get(n)}' for n in names)


def _keyer(*lists):
    """La fonction qui nomme les objets de ces listes : la première clé naturelle portée par tous
    et unique dans chacune, sinon l'ensemble des clés naturelles s'il est unique, sinon le
    contenu. Un `requires` se nomme par `kind:key`."""
    items = [x for xs in lists for x in xs]
    if not items or not all(isinstance(x, dict) for x in items):
        return _content

    def unique(fn):
        return all(len({fn(x) for x in xs}) == len(xs) for xs in lists)

    if all('kind' in x and 'key' in x for x in items):
        return lambda x: f"{x['kind']}:{x['key']}"
    for name in NATURAL_KEYS:
        if all(isinstance(x.get(name), (str, int)) and not isinstance(x.get(name), bool)
               for x in items):
            fn = (lambda n: lambda x: f'{n}={x[n]}')(name)
            if unique(fn):
                return fn
    present = [n for n in NATURAL_KEYS if any(n in x for x in items)]
    if present and unique(lambda x: _naming(x, present)):
        return lambda x: _naming(x, present)
    return _content


def _short(value) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= 120 else text[:117] + '…'


def lost_facts(before: Any, after: Any, path: str = '') -> list[dict]:
    """Les faits de `before` absents de `after` : `[{path, lost}]`, `lost` en texte court.

    `before`/`after` sont deux états du même manifeste (enveloppe entière, ou une facette)."""
    out: list[dict] = []
    if isinstance(before, dict) and isinstance(after, dict):
        for key, value in before.items():
            sub = f'{path}.{key}' if path else str(key)
            if key not in after:
                if not _empty(value):
                    out.append({'path': sub, 'lost': _short(value)})
            elif key in WHOLE_FACTS:
                if not _empty(value) and _empty(after[key]):
                    out.append({'path': sub, 'lost': _short(value)})
            else:
                out += lost_facts(value, after[key], sub)
        return out
    if isinstance(before, list) and isinstance(after, list):
        keyer = _keyer(before, after)
        kept = {keyer(x): x for x in after}
        for item in before:
            key = keyer(item)
            if key not in kept:
                out.append({'path': path, 'lost': _short(item)})
            elif isinstance(item, (dict, list)):
                out += lost_facts(item, kept[key], f'{path}[{key}]')
        return out
    if not _empty(before) and _empty(after):
        out.append({'path': path, 'lost': _short(before)})
    return out


def changed_facts(before: Any, after: Any, path: str = '') -> list[dict]:
    """TOUT ce qui diffère de `before` à `after` : `[{path, was, now}]`, en texte court, `''` du côté où le
    fait manque. Là où `lost_facts` ne garde que les disparitions, ceci sert à MONTRER un remplacement
    avant de l'écrire (D16, Fabien, 2026-12-24) ; mêmes appariements (`_keyer`), même idée du vide."""
    if _empty(before) and _empty(after):
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        out: list[dict] = []
        for key in list(before) + [k for k in after if k not in before]:
            out += changed_facts(before.get(key), after.get(key), f'{path}.{key}' if path else str(key))
        return out
    if isinstance(before, list) and isinstance(after, list):
        keyer = _keyer(before, after)
        was, now = ({keyer(x): x for x in items} for items in (before, after))
        out = []
        for key in list(was) + [k for k in now if k not in was]:
            if key in was and key in now:
                # Nommés pareil : leur contenu ; nommés PAR leur contenu, ils sont égaux.
                out += changed_facts(was[key], now[key], f'{path}[{key}]') if _content(was[key]) != key else []
            else:
                out.append({'path': path, 'was': _short(was[key]) if key in was else '',
                            'now': _short(now[key]) if key in now else ''})
        return out
    if _content(before) == _content(after):
        return []
    if isinstance(before, str) and isinstance(after, str) and before and after:
        # Deux longs textes : la coupe commune cacherait la différence, on montre à partir d'elle.
        at = next((i for i, (x, y) in enumerate(zip(before, after)) if x != y), min(len(before), len(after)))
        if at > 60:
            before, after = '…' + before[at - 20:], '…' + after[at - 20:]
    return [{'path': path, 'was': '' if _empty(before) else _short(before),
             'now': '' if _empty(after) else _short(after)}]


def describe_changes(changes: list[dict], shown: int = SHOWN) -> list[str]:
    """Les changements en lignes lisibles : ajouté, retiré, remplacé."""
    lines = [f"{c['path']} : " + (f"{c['was']} → {c['now']}" if c['was'] and c['now']
                                  else f"ajouté {c['now']}" if c['now'] else f"retiré {c['was']}")
             for c in changes[:shown]]
    if len(changes) > shown:
        lines.append(f'… et {len(changes) - shown} autre(s)')
    return lines


def describe(losses: list[dict], shown: int = SHOWN) -> list[str]:
    """Les pertes en lignes lisibles (les `shown` premières, puis le compte du reste)."""
    lines = [f"{x['path'] or '(racine)'} : {x['lost']}" for x in losses[:shown]]
    if len(losses) > shown:
        lines.append(f'… et {len(losses) - shown} autre(s)')
    return lines
