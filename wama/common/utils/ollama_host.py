"""Adressage de l'hôte Ollama — brique commune.

Brique SŒUR de `http_proxy.py`, et de sens inverse : celui-ci sert à joindre l'extérieur
*à travers* le proxy UGE ; celui-ci sert à joindre un service **local** en le *contournant*.

Extraite de `wama-dev-ai/run_librarian.py` (2026-08-02), seule implémentation correcte du repo :
les ~11 autres points d'appel lisent `settings.OLLAMA_HOST` brut et tombent dans l'un des deux
pièges ci-dessous. Le besoin n'a rien de spécifique à un consommateur — toute app parlant à
Ollama le partage (describer, reader, model_manager, llm_utils, assistant…).

DEUX PIÈGES, tous deux vérifiés sur cette machine :

1. **WSL2 → hôte Windows.** Ollama tourne sur Windows ; depuis WSL2, `127.0.0.1` désigne la VM
   Linux, PAS l'hôte. Il faut l'IP de la passerelle par défaut. `start_wama_prod.sh` l'exporte
   déjà dans `OLLAMA_HOST` — mais tout process lancé hors de ce script (shell, cron, test,
   commande manuelle) hérite du défaut `127.0.0.1` et échoue silencieusement.

2. **Le proxy avale la passerelle.** Avec `http_proxy` positionné (cas courant sur le réseau UGE),
   `requests` route AUSSI `http://172.x.x.x:11434` vers le proxy, qui ne peut évidemment pas
   l'atteindre → `ReadTimeout` après le délai, pas une erreur de connexion franche. Symptôme
   trompeur : « Ollama ne répond pas » alors qu'il tourne parfaitement.

Le piège n°2 a une conséquence qui dépasse la connectivité : `prospect_ollama()` purge ses
candidats quand la liste des modèles revient vide. Un simple proxy mal contourné effaçait donc
des propositions valides.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

#: Adresse et réglage viennent du registre commun des sources externes (2026-09-01) : le défaut
#: ne vit plus qu'à un endroit. Ce module garde ce que le registre ne saurait faire — la
#: réécriture WSL2 → passerelle Windows ci-dessous.
_LOCAL = ('127.0.0.1', 'localhost')


def _sous_wsl() -> bool:
    try:
        return 'microsoft' in Path('/proc/version').read_text().lower()
    except OSError:
        return False


def _passerelle() -> str | None:
    """IP de la passerelle par défaut (= l'hôte Windows vu depuis WSL2)."""
    import subprocess
    try:
        out = subprocess.run(['sh', '-c', "ip route | awk '/default/ {print $3; exit}'"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        return out or None
    except (OSError, subprocess.SubprocessError):
        return None


def ollama_base() -> str:
    """
    URL de base d'Ollama, réécrite vers la passerelle quand on tourne sous WSL2 et que le
    réglage pointe encore sur la boucle locale. Sans réécriture possible, retourne le réglage
    tel quel (échouer visiblement vaut mieux qu'inventer une adresse).
    """
    from wama.common.external_sources import base_url
    base = base_url('ollama')

    if any(h in base for h in _LOCAL) and _sous_wsl():
        gw = _passerelle()
        if gw:
            base = re.sub(r'127\.0\.0\.1|localhost', gw, base)
        else:
            logger.warning("[ollama_host] WSL2 détecté mais passerelle introuvable — "
                           "les appels vers %s échoueront probablement", base)
    return base


def full_tag(name: str) -> str:
    """Le tag COMPLET d'un modèle Ollama : `bge-m3` et `bge-m3:latest` désignent le même modèle, et
    Ollama rend toujours la seconde forme (`/api/tags`, `/api/ps`). La règle ne s'écrit qu'ici
    (2026-10-20) : elle vivait en quatre copies — le contrôle des déclarations, le dernier relevé
    des capacités, la présence d'un modèle de vecteurs, la mesure d'un chargement."""
    return name if ':' in name else f'{name}:latest'


def measured_load(name: str, call, *, keep_alive=None):
    """`call()` — un appel à l'Ollama hôte qui peut CHARGER le modèle `name` —, sous la mesure de
    son chargement (`ModelRegistry.measure_ollama_load`) : l'écart de la carte, rendu au catalogue
    comme l'empreinte de ce modèle. `keep_alive` est celui que l'appel envoie (None = le défaut
    d'Ollama, le modèle reste) ; à '0' rien ne se mesure.

    Le point d'entrée des appelants du substrat (2026-10-20) : les espaces de vecteurs,
    `llm_utils.ollama_chat`, le tour de l'assistant, le client de vision (`vision_probe`, que le
    Describer emprunte) et la chauffe du banc. Hors Django (service
    de vectorisation, catalogue absent), l'appel nu — la mesure vit au model_manager.

    La ligne de résidence au gouverneur est ANNONCÉE avant l'appel et RÉCONCILIÉE après, même en
    échec (2026-12-22) : le modèle se charge dans la requête même, et un premier appel long le
    laissait invisible jusqu'à sa réponse — l'écart avec le contrat d'un backend in-process, qui
    annonce avant de charger."""
    try:
        from wama.model_manager.services.model_registry import ModelRegistry
    except Exception:
        return call()
    announced = ModelRegistry.announce_ollama_load(name)
    try:
        return ModelRegistry.measure_ollama_load(name, call, keep_alive=keep_alive)
    finally:
        ModelRegistry.publish_ollama_load(name, keep_alive=keep_alive, announced=announced)


def learn_load(name: str, reply) -> None:
    """Apprend la durée de chargement que rapporte Ollama dans sa réponse (`load_duration`, en
    nanosecondes — le dernier fragment d'un flux, ou la réponse entière) sous la clé de catalogue de
    `name` (`eta_estimator.record_load`, 2026-12-13). Ollama mesure lui-même son chargement : rien
    à chronométrer au mur, qui y ajouterait la génération. Le plancher de `record_load` écarte un
    modèle déjà résident (quelques ms). Hors Django, ou sans durée : rien. Ne lève jamais."""
    try:
        nanoseconds = (reply or {}).get('load_duration') if isinstance(reply, dict) else None
        if not name or not nanoseconds:
            return
        from wama.model_manager.services.eta_estimator import record_load
        record_load(f'ollama:{full_tag(name)}', float(nanoseconds) / 1e9)
        # Ni dans la durée max de l'étape en cours (2026-12-22) : crédité à la FIN de la réponse,
        # seul moment où Ollama dit combien son chargement a pris.
        from wama.common.utils.task_skeleton import note_model_load
        note_model_load(float(nanoseconds) / 1e9)
    except Exception:
        pass


def ollama_proxies() -> dict:
    """
    `proxies` à passer à `requests` pour NE PAS proxifier l'hôte Ollama.

    `requests` fusionne les proxies d'environnement par `setdefault` : une clé présente à `None`
    n'est donc pas remplacée par `http_proxy`, ce qui neutralise le proxy pour cet appel — sans
    toucher aux variables d'environnement du process (les autres appels sortants continuent de
    passer par le proxy, cf. `http_proxy.outbound_proxies`).

    Corps DÉPORTÉ dans la brique commune le 2026-08-31 (`http_proxy.local_proxies`) : le geste
    valait pour tout service LOCAL, pas pour le seul Ollama — le service TTS (:8001) l'a payé
    d'un repli en-process de 90 s le jour où `.env` a gagné `HTTP_PROXY`. Nom conservé : les
    appelants Ollama ne changent pas.
    """
    from wama.common.utils.http_proxy import local_proxies
    return local_proxies()


def ollama_kwargs(**extra) -> dict:
    """Raccourci pour `requests` :
    `requests.get(f'{ollama_base()}/api/tags', **ollama_kwargs(timeout=5))`.

    ⚠ Réservé à `requests`. Avec **httpx**, le contournement du proxy s'obtient par
    `httpx.Client(trust_env=False)` (déjà en place dans `llm_utils.ollama_chat`) : `proxies=`
    n'y a pas la même sémantique. Un appelant httpx n'a donc besoin que de `ollama_base()`.
    """
    return {'proxies': ollama_proxies(), **extra}


# ── Le DÉMON comme MOTEUR (2026-09-06) ───────────────────────────────────────────────────
#
# 29 modèles Ollama ne déclaraient AUCUN moteur : ils échappaient donc entièrement au verdict
# d'exécutabilité, alors que leur mode de panne le plus courant — le démon éteint — est
# précisément mesurable. Le « moteur » d'un modèle Ollama n'est pas une librairie Python : c'est
# le démon. `missing_packages()` répond donc « qu'est-ce qui manque pour que ça tourne ? », ce
# qui est la vraie question posée par `known_engines()`, pas « quel paquet pip installer ».
#
# ⚠ FAIL-SAFE, et c'est la doctrine du dépôt : on ne condamne QUE le positivement inlançable.
# Un refus de connexion propre = démon éteint (verdict). Toute autre erreur (proxy, DNS, pile
# réseau) = on ne sait pas, donc on n'accuse pas. Sans cette distinction, un hoquet réseau
# griserait 29 modèles d'un coup.
#
# Le coût réseau est borné par le cache d'importabilité de `backends.manager` (60 s par classe).

class _MoteurOllama:
    """Porteur d'inventaire pour le moteur `ollama` — pas un `BaseModelBackend`."""

    __slots__ = ()

    #: Comme `BaseModelBackend.SERVED_BY` : un modèle d'Ollama se charge dans l'Ollama hôte (la
    #: source `ollama` du registre des sources), dont les lignes de résidence sont celles du
    #: gouverneur (`resource_governor.ollama_host_owner`).
    SERVED_BY = 'ollama'

    @classmethod
    def missing_packages(cls):
        import requests
        try:
            r = requests.get(f"{ollama_base()}/api/tags", **ollama_kwargs(timeout=2))
            return [] if r.ok else []          # une réponse, même laide, prouve que ça répond
        except requests.exceptions.ConnectionError:
            return ['démon Ollama injoignable']
        except Exception:
            return []                          # mesure impossible ≠ moteur absent

    def __repr__(self):
        return '<moteur ollama>'


def ollama_engine_inventory() -> dict:
    """{'ollama': porteur} — enregistré au `ready()` du substrat commun."""
    return {'ollama': _MoteurOllama}
