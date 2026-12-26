"""
WAMA Common — les COUCHES d'une surcouche : ce qu'un lecteur dessine par-dessus un média pour le
regarder, jamais dans le résultat (`WAMA_VOLETS.md §3-ter`, « profil de surcouches », décidé le
2026-12-05 ; construit le 2026-12-19, demande de Fabien : « universel, uniforme, schéma-driven et
commun à tout WAMA, y compris le monde Data et le Lab — il ne sert pas seulement la vidéo »).

La recette écrite le 2026-12-05 (`WAMA_VOLETS.md`, « CE QU'UN LECTEUR MONTRE par-dessus l'image ») :
· une couche se DÉCLARE (`OverlayLayer`), une fois, au registre `LAYERS` — le commun déclare les
  siennes ici, une app ajoute les siennes depuis son module de briques (`register_layers`) ;
· une brique qui dessine DÉCLARE les couches qu'elle sait dessiner (`UIBrick.layers`), comme ses
  raccourcis ; une couche n'est proposée que si le document montré porte sa donnée (`needs`, jugé
  dans le navigateur par `WamaOverlayLayers.available`) ;
· le choix se résout comme les touches (`utils/user_keys.py`) : défaut de la couche, puis le
  réglage du COMPTE — une couche veut dire la même chose partout (« Libellés » éteint l'est sur
  toutes les surcouches de toutes les pages), d'où UN réglage `{couche: bool}`, pas un par brique.
  Depuis le 2026-12-26, une FAMILLE d'objets (`model_coverage.OBJECT_FAMILIES`) peut s'en écarter
  (`{famille: {couche: bool}}` : la distance des véhicules, pas celle des piétons).
  ⏳ Le préréglage d'une page et le profil nommé (`WAMA_COLLABORATION §4.8`) viendront s'intercaler.

Ce qui LIT le choix : tout dessin, par `WamaOverlayLayers` (`common/js/wama-overlay-layers.js`) —
l'aperçu (`WamaPreviewOverlay`), la page d'édition des détections, le lecteur des caméras du
cam_analyzer (vidéos ET vue de dessus) ; demain le face_analyzer, une courbe, une vue de monitoring.
"""
from dataclasses import asdict, dataclass

from wama.common.utils.user_settings import (clear_user_app_settings, get_user_app_setting,
                                             save_user_app_settings)

#: Où le choix est gardé : `UserAppSetting(app='common', name='overlay')`, `{couche: bool}` — seul ce
#: que le compte a POSÉ ; une couche absente prend son défaut.
SETTINGS_APP = 'common'
SETTING = 'overlay'
#: Le choix FAMILLE PAR FAMILLE d'objets (2026-12-26, `model_coverage.OBJECT_FAMILIES`) :
#: `{famille: {couche: bool}}`, gardé à part — seul ce qui S'ÉCARTE du choix de la couche ; une
#: famille qui ne dit rien d'une couche suit le choix de la couche.
FAMILY_SETTING = 'overlay_families'

#: Les familles d'une couche, dans l'ordre où elles se montrent : ce qui DÉSIGNE un objet, puis ce
#: qu'on MESURE de lui, puis ce que dit la vue (la zone choisie).
GROUPS = {'detection': 'Détection', 'measure': 'Mesures', 'view': 'Vue'}


@dataclass(frozen=True)
class OverlayLayer:
    key: str
    label: str
    #: Classe Font Awesome du bouton (`fa-tag`).
    icon: str
    description: str = ''
    #: Les champs d'une détection qui la portent : la couche n'est proposée que si le document montré
    #: en a au moins un (vide : toujours proposée — la zone vient des réglages, pas du document).
    needs: tuple = ()
    default: bool = True
    group: str = 'detection'

    def to_dict(self) -> dict:
        found = asdict(self)
        found['needs'] = list(self.needs)
        return found


#: Les couches COMMUNES — ce que le document de détection commun porte (`utils/detections.py` :
#: `box`, `polygons`, `label`, `conf`, `track`) et la zone des réglages (`Param.image_axis`).
COMMON_LAYERS = (
    OverlayLayer('boxes', 'Boîtes', 'fa-vector-square', 'Le rectangle de chaque détection.',
                 needs=('box', 'bbox')),
    OverlayLayer('contours', 'Contours', 'fa-draw-polygon',
                 'Le détourage (masque de segmentation) de chaque objet, quand le modèle le donne.',
                 needs=('polygons', 'polygon')),
    OverlayLayer('labels', 'Libellés', 'fa-tag', 'Le nom de la classe.', needs=('label', 'class_name')),
    OverlayLayer('confidence', 'Confiance', 'fa-percent', 'La confiance du modèle.',
                 needs=('conf', 'confidence')),
    # Éteinte par défaut : l'aperçu ne l'a jamais montrée (rien ne change pour qui n'y touche pas).
    OverlayLayer('track', 'N° de piste', 'fa-hashtag', "Le numéro de l'objet suivi d'une image à l'autre.",
                 needs=('track', 'track_id'), default=False),
    OverlayLayer('zone', 'Zone', 'fa-crop-simple',
                 "La zone de l'image que la card règle (hors d'elle, estompé).", group='view'),
)

LAYERS: dict = {}


def register_layers(*layers) -> None:
    """Inscrit des couches au registre. Une clé déjà prise par une AUTRE déclaration est refusée :
    une couche veut dire la même chose sur toutes les surcouches (son choix est commun)."""
    for layer in layers:
        known = LAYERS.get(layer.key)
        if known is not None and known != layer:
            raise ValueError(f"couche de surcouche « {layer.key} » déjà déclarée autrement")
        if layer.group not in GROUPS:
            raise ValueError(f"couche « {layer.key} » : famille inconnue « {layer.group} »")
        LAYERS[layer.key] = layer


register_layers(*COMMON_LAYERS)

#: Les clés des couches communes, dans leur ordre — ce que déclare une brique qui dessine le document
#: de détection commun (`UIBrick.layers`).
COMMON_KEYS = tuple(layer.key for layer in COMMON_LAYERS)


def all_layers() -> dict:
    """Le registre, les briques chargées (une app y inscrit ses couches avec ses briques)."""
    from wama.common.surfaces import load_all
    load_all()
    return LAYERS


def user_layers(user) -> dict:
    """`{couche: bool}` de ce que `user` a posé — {} pour un visiteur. Une couche que plus rien ne
    déclare est ignorée, jamais servie."""
    if not (user is not None and getattr(user, 'is_authenticated', False)):
        return {}
    stored = get_user_app_setting(user, SETTINGS_APP, SETTING)
    if not isinstance(stored, dict):
        return {}
    known = all_layers()
    return {key: bool(on) for key, on in stored.items() if key in known and isinstance(on, bool)}


def resolve(account=None) -> dict:
    """`{couche: bool}` de TOUTES les couches déclarées : défaut de la couche, puis le compte."""
    account = account or {}
    return {key: account.get(key, layer.default) for key, layer in all_layers().items()}


def _families() -> dict:
    from wama.common.services.model_coverage import OBJECT_FAMILIES
    return {family.key: family for family in OBJECT_FAMILIES}


def user_family_layers(user) -> dict:
    """`{famille: {couche: bool}}` de ce que `user` a posé famille par famille — {} pour un
    visiteur. Une famille ou une couche que plus rien ne déclare est ignorée."""
    if not (user is not None and getattr(user, 'is_authenticated', False)):
        return {}
    stored = get_user_app_setting(user, SETTINGS_APP, FAMILY_SETTING)
    if not isinstance(stored, dict):
        return {}
    known, families = all_layers(), _families()
    kept = {}
    for family, choices in stored.items():
        if family in families and isinstance(choices, dict):
            own = {key: on for key, on in choices.items() if key in known and isinstance(on, bool)}
            if own:
                kept[family] = own
    return kept


def save_user_layers(user, choices, family=None) -> list:
    """Garde ce que `user` montre ou cache (`{couche: bool}`, fondu dans ce qu'il avait posé ; une
    valeur `None` rend la couche à son défaut). Avec `family` (une famille d'objets), le choix ne
    vaut que pour elle, et `None` la rend au choix de la couche. Rend ce qui le rend inapplicable —
    [] quand c'est gardé."""
    if not isinstance(choices, dict):
        return ['un choix est un objet {couche: vrai/faux}']
    known = all_layers()
    problems = [f"couche inconnue : « {key} »" for key in choices if key not in known]
    problems += [f"« {key} » : vrai, faux ou rien" for key, on in choices.items()
                 if key in known and on is not None and not isinstance(on, bool)]
    if family is not None and family not in _families():
        problems.append(f"famille d'objets inconnue : « {family} »")
    if problems:
        return problems
    if family is not None:
        every = user_family_layers(user)
        own = every.get(family, {})
        for key, on in choices.items():
            if on is None:
                own.pop(key, None)
            else:
                own[key] = on
        if own:
            every[family] = own
        else:
            every.pop(family, None)
        if every:
            save_user_app_settings(user, SETTINGS_APP, {FAMILY_SETTING: every})
        else:
            clear_user_app_settings(user, SETTINGS_APP, [FAMILY_SETTING])
        return []
    kept = user_layers(user)
    for key, on in choices.items():
        if on is None or on == known[key].default:
            kept.pop(key, None)
        else:
            kept[key] = on
    if kept:
        save_user_app_settings(user, SETTINGS_APP, {SETTING: kept})
    else:
        clear_user_app_settings(user, SETTINGS_APP, [SETTING])
    return []


def overlay_config(user, save_url='') -> dict:
    """Ce que la page donne à `WamaOverlayLayers` (servi avec les contrôles de page, `base.html`) :
    les couches déclarées (dans l'ordre de leurs familles), le choix résolu pour ce compte, et où
    l'enregistrer (vide pour un visiteur : son choix ne dure que la page)."""
    from wama.common.surfaces import BRICKS
    layers = sorted(all_layers().values(), key=lambda layer: list(GROUPS).index(layer.group))
    # Ce que chaque brique sait dessiner : le dessin le LIT (`WamaOverlayLayers.forBrick`), il ne
    # recopie aucune liste.
    bricks = {brick.key: list(brick.layers) for brick in BRICKS.values() if brick.layers}
    # Les FAMILLES d'objets (2026-12-26) : déclarées une fois (`model_coverage`), la table qui range
    # un libellé sous la sienne, et ce que le compte a posé famille par famille.
    from wama.common.services.model_coverage import OBJECT_FAMILIES, object_family_forms
    return {'layers': [layer.to_dict() for layer in layers], 'groups': GROUPS, 'bricks': bricks,
            'on': resolve(user_layers(user)), 'save_url': save_url,
            'families': [family.to_dict() for family in OBJECT_FAMILIES],
            'class_family': object_family_forms(), 'family_set': user_family_layers(user)}
