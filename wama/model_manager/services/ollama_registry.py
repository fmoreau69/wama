"""
Client du registre Ollama PUBLIC — découverte déterministe, sans LLM.

Comble le trou (b) des « suites » de prospection (PROJECT_STATUS §2) : jusqu'ici les candidats
« nouveaux » venaient d'un seed codé en dur de 2 modèles, jamais rafraîchi — d'où des propositions
plus ANCIENNES que ce qui est déjà installé.

Trois surfaces, toutes vérifiées le 2026-08-04 :

  • `ollama.com/search?c=<capacité>` → liste de modèles par CAPACITÉ (`vision`, `embedding`,
    `tools`, `thinking`). C'est le levier qui permet d'élargir la prospection au-delà des LLM.
  • `ollama.com/library/<nom>`       → tags disponibles + résumé.
  • `registry.ollama.ai/v2/library/<nom>/manifests/<tag>` → 200/404 : EXISTENCE vérifiable.

Le troisième point est ce qui distingue ce module d'un scrapeur : on ne PROPOSE jamais un
`nom:tag` sans avoir vérifié qu'il est réellement tirable. (`/v2/.../tags/list` répond 404 sur ce
registre — la liste des tags vient donc de la page HTML, mais chaque tag retenu est re-validé
contre le manifeste.)

Sortie SORTANTE (Internet) : passe par `http_proxy.outbound_proxies()`, brique sœur de
`ollama_host` — celle-ci contourne le proxy pour l'hôte LOCAL, celle-là l'emprunte pour l'extérieur.
"""
from __future__ import annotations

import functools
import logging
import re
import time

logger = logging.getLogger(__name__)

#: Durée de vie d'une réponse de la bibliothèque gardée par le processus.
KEPT_S = 600


def _kept(fn):
    """Garde une RÉPONSE de la bibliothèque `KEPT_S` secondes, jamais un silence (`None`, `False`).

    `lru_cache` gardait tout, pour la vie du processus (corrigé le 2026-12-04) : une coupure du
    réseau rendait la source « injoignable » jusqu'à la relance de WAMA, et un modèle publié après
    la première recherche n'y paraissait jamais. Sans conséquence pour un balayage hebdomadaire ;
    la recherche par nom, elle, se tape dans un serveur qui vit des jours."""
    kept: dict = {}

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        key = (args, tuple(sorted(kwargs.items())))
        at, value = kept.get(key, (0.0, None))
        if value is None or time.monotonic() - at > KEPT_S:
            value = fn(*args, **kwargs)
            if value is None or value is False:
                kept.pop(key, None)
            else:
                now = time.monotonic()
                # Les clés sont des saisies libres : rien ne s'accumule. `list`/`pop` : gunicorn
                # sert à plusieurs fils, un autre peut purger en même temps.
                for old, (t, _value) in list(kept.items()):
                    if now - t > KEPT_S:
                        kept.pop(old, None)
                kept[key] = (now, value)
        return value

    wrapper.cache_clear = kept.clear
    return wrapper

#: Adresses déclarées au registre commun des sources externes (2026-09-01) — deux plateformes
#: DISTINCTES : le site publie les pages du catalogue (HTML), le registre d'images sert les
#: manifestes et les digests. Le parseur de chacune reste ici : seule l'adresse vient de là-bas.
from wama.common.external_sources import base_url as _base_url

BASE_SITE = _base_url('ollama_site')
BASE_REGISTRY = _base_url('ollama_registry')

#: Capacités exposées par le filtre `?c=` du site.
CAPACITES = ('vision', 'embedding', 'tools', 'thinking')

_RE_LIB = re.compile(r'href="/library/([^"?:]+)"')
_RE_TAG_TMPL = r'href="/library/{}:([^"]+)"'


def _get(url: str, timeout: int = 20) -> str | None:
    """GET texte, best-effort : une indisponibilité réseau ne doit jamais lever ici — l'appelant
    distingue « rien trouvé » de « échec » via `None`, ce qui conditionne la purge des candidats."""
    import requests
    from wama.common.utils.http_proxy import outbound_proxies
    try:
        r = requests.get(url, timeout=timeout, proxies=outbound_proxies(),
                         headers={'User-Agent': 'wama/model-prospection'})
        r.raise_for_status()
        return r.text
    except Exception as exc:
        logger.info("[ollama_registry] %s indisponible : %s", url, exc)
        return None


@_kept
def search(requete: str = '', capacite: str = '') -> tuple[str, ...] | None:
    """
    Noms de modèles de la bibliothèque, par requête libre et/ou capacité.

    L'ordre du site (popularité/actualité) est PRÉSERVÉ : c'est un signal de pertinence gratuit.
    Retourne `None` si la source est injoignable — à ne pas confondre avec un tuple vide.
    """
    from urllib.parse import urlencode
    params = {k: v for k, v in (('q', requete), ('c', capacite)) if v}
    html = _get(f"{BASE_SITE}/search?{urlencode(params)}")
    if html is None:
        return None
    vus, ordonnes = set(), []
    for nom in _RE_LIB.findall(html):
        if nom not in vus:
            vus.add(nom)
            ordonnes.append(nom)
    return tuple(ordonnes)


def capabilities(name: str) -> set | None:
    """Les capacités (`CAPACITES`) sous lesquelles la bibliothèque range `name`, avant tout
    téléchargement — le même fait que `/api/show` rend une fois le modèle installé. None dès
    qu'UNE requête reste sans réponse : un silence sur `embedding` ferait d'un plongement un LLM. Un
    ensemble vide, lui, dit « modèle de complétion, rien de plus »."""
    out = set()
    for capability in CAPACITES:
        listed = search(requete=name, capacite=capability)
        if listed is None:
            return None
        if name in listed:
            out.add(capability)
    return out


@_kept
def tags(nom: str) -> tuple[str, ...] | None:
    """Tags publiés pour un modèle de la bibliothèque (ordre du site préservé)."""
    html = _get(f"{BASE_SITE}/library/{nom}")
    if html is None:
        return None
    motif = re.compile(_RE_TAG_TMPL.format(re.escape(nom)))
    vus, ordonnes = set(), []
    for t in motif.findall(html):
        if t not in vus:
            vus.add(t)
            ordonnes.append(t)
    return tuple(ordonnes)


@_kept
def every_tag(name: str) -> tuple[str, ...] | None:
    """TOUTES les étiquettes d'un modèle (page `/tags`), quantifications comprises.

    `tags()` lit la page du modèle, qui n'en montre que les principales (mesuré le 2026-12-24 :
    13 des 51 de `gemma4`, aucune `q8_0`). Elle reste à part : `tag_equivalent` choisit un
    successeur dans la liste courte, que celle-ci déplacerait."""
    html = _get(f"{BASE_SITE}/library/{name}/tags")
    if html is None:
        return None
    return tuple(dict.fromkeys(re.findall(_RE_TAG_TMPL.format(re.escape(name)), html)))


@_kept
def tag_facts(name: str, tag: str = 'latest') -> dict | None:
    """Ce que le registre PUBLIE d'une étiquette, avant tout téléchargement :
    `{tag, digest, gb, format, quantization, parameters}` — None quand elle ne se tire pas ou n'a
    pas de poids (une étiquette `cloud` n'a aucune couche).

    `format` (`gguf`, `safetensors`), `quantization` (`Q4_K_M`, `BF16`…) et `parameters` viennent de la
    couche de configuration : les faits que `/api/show` rend une fois le modèle installé. Une
    configuration illisible les laisse vides — l'inconnu ne condamne rien."""
    import hashlib
    import json

    import requests
    from wama.common.utils.http_proxy import outbound_proxies
    raw = _raw_manifest(name, tag)
    if not raw:
        return None
    try:
        manifest = json.loads(raw)
        total = sum(int(layer.get('size') or 0) for layer in manifest.get('layers') or [])
    except (ValueError, TypeError, AttributeError):
        return None
    if not total:
        return None
    config = {}
    try:
        answer = requests.get(f"{BASE_REGISTRY}/v2/library/{name}/blobs/{manifest['config']['digest']}",
                              timeout=15, proxies=outbound_proxies())
        if answer.ok:
            config = answer.json()
    except Exception as exc:
        logger.info("[ollama_registry] configuration de %s:%s illisible : %s", name, tag, exc)
    config = config if isinstance(config, dict) else {}
    return {'tag': tag, 'digest': hashlib.sha256(raw).hexdigest(), 'gb': round(total / 1024 ** 3, 2),
            'format': str(config.get('model_format') or ''),
            'quantization': str(config.get('file_type') or ''),
            'parameters': str(config.get('model_type') or '')}


@_kept
def existe(nom: str, tag: str = 'latest') -> bool:
    """Le couple `nom:tag` est-il RÉELLEMENT tirable ? (manifeste du registre, 200 vs 404)."""
    import requests
    from wama.common.utils.http_proxy import outbound_proxies
    try:
        r = requests.get(f"{BASE_REGISTRY}/v2/library/{nom}/manifests/{tag}",
                         timeout=15, proxies=outbound_proxies(),
                         headers={'Accept': 'application/vnd.docker.distribution.manifest.v2+json'})
        return r.status_code == 200
    except Exception:
        return False


def _raw_manifest(nom: str, tag: str = 'latest') -> bytes | None:
    """
    Octets BRUTS du manifeste d'un `nom:tag` distant, ou None. Point d'accès unique :
    `size_gb` (somme des couches) et `remote_digest` (sha256 du corps) en dérivent.

    ⚠ VOLONTAIREMENT SANS `_kept` — contrairement à `size_gb`, qui garde le sien
    (une taille ne bouge pas). Mettre le manifeste en cache figerait le DIGEST (pour la
    vie du process, au temps de `lru_cache`) : un tag republié en amont ne serait alors JAMAIS détecté avant un
    redémarrage, c'est-à-dire l'inverse exact de ce que `remote_digest` sert à voir
    (défaut introduit puis corrigé le 2026-08-19, avant toute mise en service).
    """
    import requests
    from wama.common.utils.http_proxy import outbound_proxies
    try:
        r = requests.get(f"{BASE_REGISTRY}/v2/library/{nom}/manifests/{tag}",
                         timeout=15, proxies=outbound_proxies(),
                         headers={'Accept': 'application/vnd.docker.distribution.manifest.v2+json'})
        return r.content if r.status_code == 200 else None
    except Exception as exc:
        logger.info("[ollama_registry] manifeste %s:%s indisponible : %s", nom, tag, exc)
        return None


def remote_digest(nom: str, tag: str = 'latest') -> str | None:
    """
    Digest Ollama du tag DISTANT = sha256 du manifeste — l'identité de version d'un tag.

    Vérifié le 2026-08-19 : c'est exactement ce que le démon local publie dans `/api/tags`
    (`digest`), donc les deux se comparent directement. Sert à distinguer « tag ancien mais
    IDENTIQUE au distant » (re-tirer ne changerait rien) de « nouvelle version publiée sous
    le même tag » — la prospection proposait les deux indistinctement, sur le seul critère
    de l'âge d'installation.

    None si indéterminable : l'appelant doit alors garder son comportement d'avant plutôt
    que de conclure à une égalité qu'il n'a pas mesurée.
    """
    import hashlib
    brut = _raw_manifest(nom, tag)
    return hashlib.sha256(brut).hexdigest() if brut else None


@_kept
def size_gb(nom: str, tag: str = 'latest') -> float | None:
    """
    Poids sur disque d'un `nom:tag` AVANT téléchargement — somme des couches du manifeste.

    Comble le seul trou de la mesure de stockage : `MemoryManager.estimate_model_size(path)`
    exige un chemin LOCAL et `AIModel.disk_gb` n'est rempli qu'après synchronisation. Aucun des
    deux ne peut répondre pour un candidat pas encore installé — d'où ce complément, qui
    réutilise le manifeste déjà interrogé par `existe()`.

    Retourne None si indéterminable : l'appelant doit alors REFUSER d'installer plutôt que de
    supposer une taille (sur un volume à 96 %, une supposition optimiste remplit le disque).
    """
    import json
    brut = _raw_manifest(nom, tag)
    if not brut:
        return None
    try:
        couches = json.loads(brut).get('layers') or []
        total = sum(int(c.get('size') or 0) for c in couches)
        return round(total / (1024 ** 3), 2) if total else None
    except Exception as exc:
        logger.info("[ollama_registry] taille de %s:%s indéterminable : %s", nom, tag, exc)
        return None


# ── Successeur de famille — le cœur du « qwen3.5 → qwen3.6 » ────────────────────

_RE_FAMILLE = re.compile(r'^([a-z][a-z\-]*?)(\d+(?:\.\d+)*)$')


def decompose(nom: str) -> tuple[str, tuple[int, ...]] | None:
    """
    'qwen3.5' → ('qwen', (3, 5)) · 'gemma4' → ('gemma', (4,)) · 'translategemma' → None.

    Le suffixe numérique terminal est la convention de versionnage de la bibliothèque Ollama.
    Un nom sans suffixe n'a pas de notion de successeur : on retourne None plutôt que de deviner.
    """
    m = _RE_FAMILLE.match(nom.split(':')[0])
    if not m:
        return None
    return m.group(1), tuple(int(x) for x in m.group(2).split('.'))


def successeurs(nom_installe: str, catalogue: tuple[str, ...]) -> list[str]:
    """
    Modèles du `catalogue` qui sont une version SUPÉRIEURE de la même famille que `nom_installe`.

    Comparaison par tuple de version — `(3, 6) > (3, 5)`, et `(3, 10) > (3, 9)` là où une
    comparaison textuelle se tromperait.
    """
    ref = decompose(nom_installe)
    if ref is None:
        return []
    prefixe, version = ref
    out = []
    for cand in catalogue:
        d = decompose(cand)
        if d and d[0] == prefixe and d[1] > version:
            out.append((d[1], cand))
    return [c for _, c in sorted(out, reverse=True)]


#: Facteur de taille maximal toléré entre un modèle installé et son successeur proposé.
#: Sans ce garde-fou, `qwen3.5:4b` se voyait proposer `qwen3.6:27b` (seul tag publié le plus
#: proche) — soit ~7× la taille, intenable sur les 24 Go de la machine et contraire au choix
#: initial de l'utilisateur, qui avait retenu un petit modèle pour une raison.
FACTEUR_TAILLE_MAX = 2.0

#: Plancher symétrique — un successeur nettement PLUS PETIT est une régression de qualité, pas
#: une mise à jour. Le garde-fou n'existait que vers le haut : `tag_equivalent` prenant « la
#: taille la plus proche », un `qwen3.5:35b-a3b` dont la famille suivante ne publierait qu'un
#: `7b` se voyait proposer ce 7b — l'utilisateur aurait perdu 5× la capacité en croyant mettre
#: à jour. Le nombre de paramètres est le proxy de qualité ici (cf. `services/model_quality.py`
#: pour l'indice complet, qui exige des métadonnées dont on ne dispose pas AVANT installation).
FACTEUR_TAILLE_MIN = 0.5


def _milliards(tag: str):
    """'35b-a3b' → 35.0 · 'latest' → None. Le nombre de paramètres est le proxy de VRAM ici."""
    m = re.match(r'^(\d+(?:\.\d+)?)b', (tag or '').lower())
    return float(m.group(1)) if m else None


def tag_equivalent(nom_cible: str, tag_source: str) -> str | None:
    """
    Tag de `nom_cible` correspondant le mieux à `tag_source` — VÉRIFIÉ existant et de taille
    comparable.

    Priorité : tag identique (`9b`→`9b`), sinon la taille publiée la plus proche DANS la limite
    de `FACTEUR_TAILLE_MAX`, sinon `latest` (uniquement si la source n'a pas de taille connue).
    Retourne None si rien de tirable ET de raisonnable — « null plutôt que plausible » : mieux
    vaut ne rien proposer qu'une montée en gamme non désirée.
    """
    dispo = tags(nom_cible)
    src = _milliards(tag_source or '')

    if not dispo:
        # Sans liste de tags, on ne peut pas garantir la comparabilité de `latest` : on ne
        # l'accepte que si la source n'exprimait aucune taille.
        return 'latest' if (src is None and existe(nom_cible, 'latest')) else None

    if tag_source in dispo and existe(nom_cible, tag_source):
        return tag_source

    if src is not None:
        proches = sorted(
            ((abs(_milliards(t) - src), t) for t in dispo if _milliards(t) is not None),
            key=lambda x: x[0])
        for _, t in proches:
            taille = _milliards(t)
            # Fenêtre SYMÉTRIQUE : ni montée en gamme non désirée (plafond), ni régression
            # déguisée en mise à jour (plancher).
            if (src * FACTEUR_TAILLE_MIN <= taille <= src * FACTEUR_TAILLE_MAX
                    and existe(nom_cible, t)):
                return t
        return None      # une famille supérieure existe, mais aucune taille comparable
    return 'latest' if existe(nom_cible, 'latest') else None
