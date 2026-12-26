"""
CE QUI ATTEND UNE DÉCISION — le registre DÉCLARATIF de la supervision (décision de Fabien,
2026-12-02, après le concile du jour ; `ROADMAP §29` 6c).

LE BESOIN. *« Chaque élément à valider vit uniquement sur la page de son domaine […] il faut que
j'aille sur chaque page indépendamment pour valider chaque élément. »* Treize voies de validation
existent, chacune avec son magasin, sa page et parfois son outil d'assistant. Rien ne les LISTAIT
ensemble.

LA FORME : UN REGISTRE, PAS UNE TABLE. Chaque domaine DÉCLARE une fois ce qui attend chez lui
(`PendingKind`) : comment le lire, à quelle VITESSE il se tranche, et par quel geste EXISTANT.
Le registre ne garde aucun état : il LIT les magasins des domaines à chaque appel et DÉLÈGUE la
décision au geste que le domaine a déjà. Une table commune aurait doublé ces états : deux vérités
à tenir d'accord.

CE MODULE NE CONNAÎT AUCUN DOMAINE (`AGENTS.md`, règle des mondes : le registre ne connaît pas ses
producteurs). Chacun pousse ses natures depuis son `ready()` : le substrat
(`supervision_builtin`), la gestion des modèles (`model_manager/supervision.py`), les comptes
(`accounts/supervision.py`).

TROIS LECTEURS, sans une ligne par domaine : la section « Supervision » de la page Exploitation
(`common/_supervision.html`), l'assistant (`tool_api.list_pending_decisions` / `decide_pending`)
et toute surface à venir.

LA VITESSE d'une décision (avis unanime du concile) — ce que le registre APPLIQUE :
  WORD     — réversible ou d'impact faible (un partage, une promotion, un accès à une app) ;
  INSPECT  — une écriture durable ou une cession (un manifeste, un backend, la propriété d'une
             card) : sa ligne porte son PLAN (`detail`) et son lien d'inspection, que la page
             montre à côté des boutons et que l'assistant doit montrer avant de demander l'accord ;
  PAGE     — se tranche sur sa page seulement (un souvenir : un geste personnel, avec sa portée) ;
  TERMINAL — ne se tranche PAS ici : la sortie d'un rôle qui ne déclare AUCUN geste (`decides`).
             On la VOIT, avec la commande à lancer. Une tâche de développement s'applique ici
             depuis le 2026-12-25, par un administrateur (`dev_tools.decide_task_output`).
             (Une glu du BAC À SABLE s'applique ici depuis le 2026-12-03, après inspection —
             décision de Fabien : elle n'écrit que dans une jumelle ; c'est une nature INSPECT.)
`decide` REFUSE mécaniquement PAGE et TERMINAL ; WORD et INSPECT s'y tranchent toutes deux — ce
qui les distingue est ce que la ligne DOIT porter (une nature INSPECT sans lien d'inspection est
refusée à la lecture, `waiting`), pas un contrôle de plus : rien ne peut vérifier qu'un humain a lu.

CE QUI N'Y EST PAS, et pourquoi : le droit d'installer une librairie (`Library.is_allowed`) —
personne n'y attend rien, c'est le bouton « Installer » d'un administrateur qui le pose ; une
librairie PROPOSÉE est un manifeste, donc déjà ici (mesuré le 2026-12-04).
"""
from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

WORD, INSPECT, PAGE, TERMINAL = 'word', 'inspect', 'page', 'terminal'
#: Ce que la vitesse veut dire, dit à l'écran et à l'assistant.
SPEEDS = {WORD: "se tranche d'un mot", INSPECT: 'se tranche après inspection',
          PAGE: 'se tranche sur sa page', TERMINAL: 'se tranche au terminal'}
#: Les vitesses qui se décident ICI (page de supervision, assistant).
DECIDABLE = (WORD, INSPECT)


@dataclass(frozen=True)
class PendingKind:
    """Une NATURE de décision en attente, déclarée par son domaine.

    `pending` : `'module:fonction'` — `(user) -> [ {id, label, detail?, since?, by?, inspect_url?,
    can_decide?, decided_by?, can_accept?} ]`, ce que CE compte voit attendre (la fonction porte la
    règle de lecture du domaine ; `decided_by` dit à qui la décision revient quand ce n'est pas à lui ;
    `can_accept` faux : la ligne se REFUSE mais ne s'accepte pas — son `detail` dit pourquoi, 2026-12-08,
    une mise à jour de librairie qui déplacerait des paquets s'ignore sans pouvoir s'appliquer) ; `decide` : `'module:fonction'` — `(user, item_id, accept) -> {done, reason?}`, le
    geste EXISTANT du domaine ; vide pour une vitesse qui ne se tranche pas ici ; `how` : ce qu'il
    faut faire alors (la commande, la page) ; `accept_label` : le mot du bouton qui accepte
    (« Valider » ; « Appliquer » pour une glu) ; `refuse_label` : celui qui refuse, VIDE quand le
    domaine n'a aucun geste de refus (un compte en attente) — pas de bouton, et `decide` le dit."""
    key: str
    label: str
    icon: str
    speed: str
    pending: str
    decide: str = ''
    how: str = ''
    accept_label: str = 'Valider'
    refuse_label: str = 'Refuser'


KINDS: dict = {}


def register(kind: PendingKind) -> PendingKind:
    """Déclare une nature. Refuse une clé déjà prise, une vitesse inconnue, une nature décidable
    sans geste, et une nature non décidable qui en nommerait un (elle se trancherait ici)."""
    if kind.key in KINDS and KINDS[kind.key] != kind:
        raise ValueError(f"nature de décision déjà déclarée : {kind.key}")
    if kind.speed not in SPEEDS:
        raise ValueError(f"vitesse inconnue pour {kind.key} : {kind.speed!r}")
    if (kind.speed in DECIDABLE) != bool(kind.decide):
        raise ValueError(f"{kind.key} : une nature « {kind.speed} » "
                         + ('exige' if kind.speed in DECIDABLE else 'ne nomme pas') + ' de geste')
    KINDS[kind.key] = kind
    return kind


def _resolve(path: str):
    module, _, name = path.partition(':')
    return getattr(importlib.import_module(module), name)


def waiting(user, kind: str = '') -> list:
    """Tout ce qui attend une décision et que `user` VOIT, nature par nature, dans l'ordre des
    déclarations : `[{kind, kind_label, icon, speed, speed_label, decidable, id, label, …}]`.
    `kind` : une seule nature (une décision n'en relit pas huit). Une nature illisible se
    journalise et n'arrête pas les autres. Une ligne à INSPECTER sans lien d'inspection n'est pas
    décidable : sa vitesse promet de quoi lire avant de trancher."""
    if not getattr(user, 'is_authenticated', False):
        return []
    rows = []
    for found_kind in ([KINDS[kind]] if kind in KINDS else [] if kind else list(KINDS.values())):
        try:
            found = list(_resolve(found_kind.pending)(user) or [])
        except Exception:
            logger.warning('[supervision] nature %s illisible', found_kind.key, exc_info=True)
            continue
        for row in found:
            readable = found_kind.speed != INSPECT or bool(row.get('inspect_url'))
            rows.append({
                'detail': '', 'since': None, 'by': '', 'inspect_url': '', 'can_accept': True, **row,
                'id': str(row.get('id', '')), 'kind': found_kind.key,
                'kind_label': found_kind.label, 'icon': found_kind.icon,
                'speed': found_kind.speed, 'speed_label': SPEEDS[found_kind.speed],
                'how': found_kind.how, 'accept_label': found_kind.accept_label,
                'refuse_label': found_kind.refuse_label,
                'decidable': (found_kind.speed in DECIDABLE and readable
                              and bool(row.get('can_decide', True)))})
    return rows


def decidable_row(user, kind_key: str, item_id, accept: bool) -> tuple:
    """`(la ligne que `user` peut trancher, '')` ou `(None, pourquoi il ne le peut pas)` — sans rien
    trancher : on ne demande pas un accord pour un geste qui sera refusé (`tool_api.decide_pending`).
    Pas de ligne : une nature inconnue, une nature qui ne se tranche pas ici (sa page, le terminal), et
    un élément que la lecture de `user` ne porte pas comme décidable : la file dit ce qu'on peut trancher
    (la règle de `memory.store.review_queue`)."""
    kind = KINDS.get(kind_key)
    if kind is None:
        return None, f"nature inconnue : {kind_key!r} ({', '.join(KINDS)})"
    how = f" : {kind.how}" if kind.how else ''
    if kind.speed not in DECIDABLE:
        return None, f"« {kind.label} » {SPEEDS[kind.speed]}{how}"
    if not accept and not kind.refuse_label:
        return None, f"« {kind.label} » ne se refuse pas d'ici{how}"
    row = next((r for r in waiting(user, kind_key) if r['id'] == str(item_id)), None)
    if row is not None and not row.get('can_decide', True) and row.get('decided_by'):
        return None, f"« {kind.label} » : décision réservée à {row['decided_by']}"
    if row is None or not row['decidable']:
        return None, "rien de tel n'attend votre décision"
    if accept and not row.get('can_accept', True):
        return None, f"« {kind.label} » ne s'accepte pas en l'état : {row.get('detail') or kind.how}"
    return row, ''


def decide(user, kind_key: str, item_id, accept: bool) -> dict:
    """TRANCHE un élément en attente par le geste que son domaine déclare ; refuse, en le disant, ce que
    `decidable_row` refuse."""
    row, why = decidable_row(user, kind_key, item_id, accept)
    if row is None:
        return {'done': False, 'reason': why}
    try:
        report = dict(_resolve(KINDS[kind_key].decide)(user, row['id'], bool(accept)) or {})
    except Exception as exc:
        logger.warning('[supervision] décision %s #%s impossible', kind_key, item_id, exc_info=True)
        return {'done': False, 'reason': f'{type(exc).__name__}: {exc}'}
    return {'done': bool(report.pop('done', False)), **report}
