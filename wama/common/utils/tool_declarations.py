"""DÉCLARER un outil de l'assistant — son EFFET, sur sa fonction, et la voie par laquelle un MONDE en
apporte un.

Le registre des outils reste `wama/tool_api.py::TOOL_REGISTRY` ; ce module ne porte que ce qu'un monde
doit importer pour y entrer, sans charger `tool_api` (qui, lui, charge les outils déclarés).

`WAMA_DATA_WORLD §13.20` : l'outil qui décrit des bases connectées ne pouvait pas s'écrire. Le substrat
ne cite pas un monde (`AGENTS.md`, « le registre ne connaît JAMAIS ses producteurs »), et un monde
n'avait aucune voie pour déclarer un outil. C'est celle des relevés, des sondes et des fonctions : le
monde POUSSE sa déclaration depuis son `apps.py:ready()`.

    # wama_data/assistant_tools.py             # wama_data/apps.py:ready()
    @tool_effect(READ)                         register_tool('wama_data.assistant_tools:describe_databases')
    def describe_databases(user, …): …
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

# ---------------------------------------------------------------------------
# EFFET d'un outil — DÉCLARÉ SUR SA FONCTION (`WAMA_HARNESS §9` chantier 2, sa moitié déclarative,
# 2026-10-28). ⚠ Surtout pas une table à côté du registre : un outil ne peut pas exister sans dire
# ce qu'il fait — `tests_tool_effects` refuse un outil non marqué. Trois effets, ceux que Codex
# calcule hors de l'outil et que MCP publie (`readOnlyHint` / `destructiveHint`) :
#   READ    — rien ne change pour l'utilisateur (une lecture, une recherche, une traduction) ;
#   WRITE   — crée, lance, range ou propose : défaire est possible, ou rien n'est perdu ;
#   DESTROY — retire ce que l'utilisateur possède, sans retour.
# L'effet dit la NATURE de l'outil, pas sa garde : les droits restent ceux du registre et des
# corps (`tool_accessible`, `_refus_app`). Ce qu'il porte : la liste des outils d'un sous-agent
# (`sub_agent_tools`), les annotations MCP, et l'approbation de la boucle.
# ---------------------------------------------------------------------------
READ, WRITE, DESTROY = 'read', 'write', 'destroy'
TOOL_EFFECTS = (READ, WRITE, DESTROY)


def tool_effect(effect: str, *, sub_agent: bool = True, reason: str = '', approval=None, when=None):
    """Marque l'EFFET d'un outil sur sa fonction. `sub_agent=False` retire une LECTURE de ce qu'un
    sous-agent peut appeler, et `reason` le justifie (obligatoire) ; une écriture n'y entre de
    toute façon jamais (sous-agents en lecture seule, décision de Fabien du 28/10).

    `approval` : la boucle de l'assistant n'exécute pas l'outil sans l'ACCORD de l'utilisateur
    (`common/services/pending_actions`, chantier 2 — décision de Fabien du 2026-12-01 : « les
    destructions et les écritures durables »). Toute DESTRUCTION par défaut ; une écriture durable
    le déclare ; une lecture jamais. Sa valeur est le GESTE montré à l'utilisateur (« Installer la
    librairie ») — obligatoire pour un outil sans `confirm`, que la boucle garde avant l'appel ;
    `True` suffit à un outil qui nomme lui-même son geste dans son refus (`_unconfirmed`).
    `when(args, user)` : l'accord dépend de l'APPEL — simuler une installation n'en demande pas, ranger
    un document dans son propre RAG non plus, le partager si. Il rend faux, vrai, ou les arguments
    qu'un DÉFAUT DU COMPTE remplirait : ils sont alors montrés, et exécutés tels que montrés."""
    if effect not in TOOL_EFFECTS:
        raise ValueError(f"effet d'outil inconnu : {effect!r} (connus : {', '.join(TOOL_EFFECTS)})")
    if not sub_agent and not reason:
        raise ValueError("un outil retiré aux sous-agents dit pourquoi (`reason`)")
    if approval is None:
        approval = effect == DESTROY
    if approval and effect == READ:
        raise ValueError("une lecture ne demande pas d'accord (`approval`)")

    def mark(fn):
        fn.wama_effect = {'effect': effect, 'sub_agent': sub_agent, 'reason': reason,
                          'approval': bool(approval), 'when': when,
                          'gesture': approval if isinstance(approval, str) else ''}
        return fn
    return mark


def reserved_to(who: str):
    """Décorateur : cet outil refuse, dès sa première ligne, tout compte qui n'est pas `who` (une clé de
    `accounts.permissions.RESERVED_TO`). La marque le dit à ce qui ANNONCE et ouvre les outils (`tool_accessible`,
    2026-12-30) : l'assistant proposait à chacun des outils qu'il aurait refusés. Le refus du corps reste."""
    def mark(tool):
        tool.wama_reserved_to = who
        return tool
    return mark


def goes_outside(tool):
    """Décorateur : cet outil envoie HORS DE WAMA ce que le modèle écrit (une recherche sur le web, une tâche
    pour Claude Code). Un travail
    qui a lu du protégé ne l'emploie pas librement (`services/protected_reading`)."""
    tool.goes_outside = True
    return tool


@dataclass(frozen=True)
class DeclaredTool:
    """Un outil apporté par un monde : `ref` (`module:fonction`, résolue à la construction du registre)
    et l'app qui le garde — None pour un outil transverse, qui refuse alors lui-même les visiteurs."""
    ref: str
    app: Optional[str] = None

    @property
    def name(self) -> str:
        return self.ref.partition(':')[2]


_DECLARED: Dict[str, DeclaredTool] = {}


def register_tool(ref: str, *, app: str = None) -> DeclaredTool:
    """Inscrit un outil d'un monde (idempotent). Son NOM est celui de la fonction ; deux fonctions du
    même nom sont refusées ici, un nom déjà tenu par le substrat l'est par `tool_api`."""
    declared = DeclaredTool(ref, app)
    if not declared.name.isidentifier():
        raise ValueError(f"outil « {ref} » : attendu 'module:fonction'")
    held = _DECLARED.get(declared.name)
    if held is not None and held.ref != ref:
        raise ValueError(f"outil « {declared.name} » déjà déclaré par {held.ref}")
    _DECLARED[declared.name] = declared
    return declared


def declared_tools() -> List[DeclaredTool]:
    return list(_DECLARED.values())
