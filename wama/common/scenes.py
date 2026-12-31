"""Les SCÈNES DE PROXIMITÉ (constellations 3D) — déclarées par leur domaine, montées par UNE brique.

Demande de Fabien (2026-10-21) : *« une brique commune réutilisable pour différents registres »*,
après la constellation des utilisateurs. Une scène DÉCLARE ce qu'elle montre — ses couches, ses
facteurs de distance, ses sortes de groupes, ses mesures, ses textes — et la page commune
(`common/constellation.html`) la monte avec la brique JS (`common/js/wama-constellation.js`).
Grammaire et cartographie : `docs/construction/ui/WAMA_SCENES_3D.md`.

POURQUOI UN REGISTRE À PART, ET PAS UN CHAMP DE `Registry` (WAMA_SCENES_3D §7, question 2).
Les scènes ne projettent pas toutes un registre : la constellation des utilisateurs n'en a pas, les
mécanismes, la file des cards ou le journal non plus. Une scène NOMME le registre qu'elle projette
(`registry`) quand elle en projette un — c'est ce qui allume son bouton dans l'en-tête de la page
du registre (`wama_catalog.scene_button`) —, sans que `Registry` ait à connaître la 3D.

LE REGISTRE NE CONNAÎT JAMAIS SES PRODUCTEURS : chaque domaine déclare sa scène dans le `ready()` de
son app (`accounts`, `model_manager`, `common` pour les licences). Les DONNÉES se lisent d'une
fonction nommée par chemin (`data`, importée à la demande) : déclarer ne coûte rien au démarrage.

Le contrat des données (rendu par `data(user)`, ou mis en forme côté page par un adaptateur
`module` quand la source rend des faits) : `{nodes, groups, links, beams, colorings}` — détaillé en
tête de la brique JS.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from importlib import import_module
from typing import Dict, Optional, Tuple

#: Rôles d'une couche : ce que la puce montre ou cache.
#:   `groups`     — les sphères d'une sorte (`kind`) et leurs filets ;
#:   `links`      — les arcs et les faisceaux ;
#:   `satellites` — ce que chaque nœud porte ;
#:   `nodes`      — les nœuds qui déclarent cette couche (`node.layer`), cachés quand elle est éteinte ;
#:   `names`      — les noms en clair (éteinte : initiales seules, pour projeter devant un public).
LAYER_ROLES = ('groups', 'links', 'satellites', 'nodes', 'names')

#: Familles de facteurs de distance (WAMA_SCENES_3D §2) — calculés à l'écran, poids en curseur.
FACTOR_KINDS = ('relation', 'groups', 'hierarchy', 'jaccard', 'same', 'closeness')

#: Qui peut ouvrir une scène : tout compte connecté, ou l'administration seule.
PERMISSIONS = ('auth', 'admin')


@dataclass(frozen=True)
class Scene:
    key: str
    #: Titre de l'onglet du navigateur, et du HUD (`kicker` au-dessus, `heading` en grand).
    page_title: str
    kicker: str
    heading: str = 'Constellation'
    description: str = ''
    #: `'module:fonction'` — `fonction(user)` rend le contrat. Vide : la scène a sa propre route
    #: de données (`data_url_name`), qui rend des FAITS mis en forme par l'adaptateur `module`.
    data: str = ''
    permission: str = 'auth'
    #: La clé du registre que la scène projette (`registries.REGISTRIES`), s'il y en a un.
    registry: str = ''
    #: Elle montre TOUS les registres (`entries`, 2026-12-29) : la page de chacun y mène, sur sa famille (`?focus=`).
    every_registry: bool = False
    #: Adaptateur JS (chemin statique) : il met les faits au contrat et peut rendre son volet.
    module: str = ''
    #: Une scène peut garder ses propres adresses (celle des utilisateurs, ouverte depuis « Utilisateurs »).
    page_url_name: str = ''
    data_url_name: str = ''
    back_url_name: str = ''
    back_label: str = ''
    loading: str = 'Chargement…'
    search_placeholder: str = 'Trouver…'
    #: Le cœur : `{label, sub, at: [x, y, z]}` ; vide : « WAMA — le système », au centre.
    core: Dict[str, object] = field(default_factory=dict)
    layers: Tuple[dict, ...] = ()
    colorings: Tuple[dict, ...] = ()
    colorings_title: str = 'Couleur des étoiles'
    forces_title: str = 'Ce qui rapproche'
    forces_hint: str = ''
    factors: Tuple[dict, ...] = ()
    group_kinds: Dict[str, dict] = field(default_factory=dict)
    stats: Tuple[dict, ...] = ()
    legend: Dict[str, object] = field(default_factory=dict)
    #: Constantes de la mise en espace qu'une scène plus peuplée ajuste (défauts : la brique).
    layout: Dict[str, float] = field(default_factory=dict)
    #: Au-delà, seules les étiquettes des plus gros nœuds (et du choisi, de ses voisins) s'affichent.
    label_limit: int = 0
    nearest_title: str = 'Les plus proches'
    nearest_empty: str = 'Rien ne relie encore cet élément aux autres.'


SCENES: Dict[str, Scene] = {}


def register_scene(scene: Scene) -> Scene:
    """Déclare une scène. Les incohérences se voient À LA DÉCLARATION, pas dans le navigateur."""
    if scene.permission not in PERMISSIONS:
        raise ValueError(f"scène {scene.key} : permission {scene.permission!r} inconnue")
    keys = {l['key'] for l in scene.layers}
    for l in scene.layers:
        if l.get('role') not in LAYER_ROLES:
            raise ValueError(f"scène {scene.key} : couche {l['key']} au rôle {l.get('role')!r} inconnu")
    for f in scene.factors:
        if f.get('kind') not in FACTOR_KINDS:
            raise ValueError(f"scène {scene.key} : facteur {f['key']} de famille {f.get('kind')!r} inconnue")
    for k, kd in scene.group_kinds.items():
        if kd.get('layer') and kd['layer'] not in keys:
            raise ValueError(f"scène {scene.key} : la sorte {k} cite la couche {kd['layer']} absente")
    if not (scene.data or scene.data_url_name):
        raise ValueError(f"scène {scene.key} : ni `data`, ni route de données")
    SCENES[scene.key] = scene
    return scene


def get_scene(key: str) -> Optional[Scene]:
    return SCENES.get(key)


def scene_for_registry(registry_key: str) -> Optional[Scene]:
    """La scène qui projette ce registre, s'il y en a une (bouton de l'en-tête de sa page)."""
    return next((s for s in SCENES.values() if s.registry == registry_key), None)


def registry_scenes(registry_key: str) -> list:
    """`[(scène, adresse, nom du bouton)]` de la page d'un registre : la constellation de ses éléments, puis la vue
    d'ensemble ouverte sur lui. Sans registre (la page qui les liste tous) : la vue d'ensemble seule."""
    own = scene_for_registry(registry_key) if registry_key else None
    found = [(own, page_url(own), 'Constellation')] if own is not None else []
    for scene in SCENES.values():
        if scene.every_registry:
            found.append((scene, page_url(scene) + (f'?focus={registry_key}' if registry_key else ''), 'Partage 3D'))
    return found


def can_view(scene: Scene, user) -> bool:
    if not getattr(user, 'is_authenticated', False):
        return False
    if scene.permission == 'admin':
        from wama.accounts.permissions import is_admin_tier
        return is_admin_tier(user)
    return True


def page_url(scene: Scene) -> str:
    from django.urls import reverse
    if scene.page_url_name:
        return reverse(scene.page_url_name)
    return reverse('common:scene', args=[scene.key])


def openable_url(key: str, user) -> str:
    """L'adresse de la scène `key` si `user` peut l'OUVRIR, sinon '' — ce que lit une page qui
    INTÈGRE la scène (`?embed=1`, la présentation « Licences et dépôt », 2026-11-25).

    Les deux gardes de la requête réelle : celle que la scène déclare (`can_view`), et le droit
    sous lequel sa PAGE se lit (`permissions.can_open_page` — une scène de registre se lit sous le
    droit des Registres). `can_view` seule ne suffit pas à qui intègre : mesuré le 2026-11-25, un
    compte connecté sans ce droit recevait, dans le cadre, l'accueil vers lequel le refus redirige."""
    scene = get_scene(key)
    if scene is None or not can_view(scene, user):
        return ''
    from wama.accounts.permissions import can_open_page
    url = page_url(scene)
    return url if can_open_page(user, 'public', url) else ''


def data_url(scene: Scene) -> str:
    from django.urls import reverse
    if scene.data_url_name:
        return reverse(scene.data_url_name)
    return reverse('common:scene_data', args=[scene.key])


def scene_data(scene: Scene, user) -> dict:
    """Le contrat de la scène, lu de sa source (`data`)."""
    module, _, name = scene.data.partition(':')
    return getattr(import_module(module), name)(user)


def scene_spec(scene: Scene) -> dict:
    """La déclaration, telle que la page la sert à la brique (`<script type="application/json">`)."""
    spec = asdict(scene)
    for private in ('data', 'page_url_name', 'data_url_name', 'back_url_name', 'permission'):
        spec.pop(private)
    return spec


def layer_token(name) -> str:
    """Le jeton CSS de la pastille d'une couche (`dot`, `glow`) : un nom de la palette de la scène
    (`'share'` → `--wc-share`), ou un jeton du THÈME nommé entier (`'--wama-mm-type-vision'` — la
    couleur d'une donnée que le thème déclare, sans alias de scène à recopier) ; '' sans nom."""
    if not name:
        return ''
    return name if name.startswith('--') else f'--wc-{name}'


def page_context(scene: Scene, embed: bool) -> dict:
    """Le contexte du gabarit commun : la déclaration, et l'état de départ de chaque puce.

    La couche des NOMS s'éteint d'office quand une présentation intègre la page (`embed_on`) :
    elle se projette devant d'autres personnes. Le détail « Ce qui rapproche » s'y replie aussi."""
    from django.urls import reverse
    layers = [dict(l, on_now=(l['embed_on'] if embed and 'embed_on' in l else l.get('on', False)),
                   dot_token=layer_token(l.get('dot')), glow_token=layer_token(l.get('glow')))
              for l in scene.layers]
    return {
        'scene': scene,
        'scene_spec': scene_spec(scene),
        'scene_spec_id': f'wc-{scene.key}-spec',
        'scene_layers': layers,
        'scene_data_url': data_url(scene),
        'scene_back_url': reverse(scene.back_url_name) if scene.back_url_name and not embed else '',
        'embed': embed,
    }
