"""
data-* du bouton ⚙ d'une card — GÉNÉRATION COMMUNE dérivée du schéma (extraite 2026-08-18).

Contrat consommé par `WamaInspector.initFromSchema` (cardSettings) : à la sélection d'une
card, le volet inspecteur REFLÈTE ses réglages en lisant les data-* du bouton ⚙. Jusqu'ici
chaque app les écrivait À LA MAIN dans son template de card (describer/synthesizer : 5
attributs chacun, booléens via |yesno) — hardcode remplacé par cette dérivation du SCHÉMA
(source unique : ajouter un Param en contexte 'item' suffit, le gear suit).

Usage (property de modèle) :
    @property
    def gear_data(self):
        from wama.common.utils.card_gear import gear_data
        from .params import PARAMS
        return gear_data(self, PARAMS)                                   # champs de modèle
        # ou, si les valeurs vivent dans un JSON :
        # return gear_data(self, PARAMS, values={**(self.options or {})})

Template de card :
    {% for k, v in obj.gear_data.items %}data-{{ k }}="{{ v }}" {% endfor %}

Règles :
- TOUS les params de contexte 'item' sont émis ('' si absents) — un changement de
  sélection ne laisse pas les valeurs de la card précédente dans le volet ;
- booléens aplatis en 'true'/'false' (le apply de la brique JS ne reconnaît pas le
  'True' de Python) ;
- la valeur vient de `values` (dict, ex. options JSON) puis de l'attribut de modèle
  HOMONYME (schémas derive_from_model : noms = champs) ; `extra` force/complète ;
- `params` accepte les objets `Param` ET les dicts (`schema_to_dicts` / manifeste), via
  l'accesseur commun `_pget`. ⚠ La version à `getattr` seul rendait `{}` SANS LEVER sur
  des dicts (chaque param sauté au filtre de contexte) : c'est le ⚙ nu de converter_01,
  donc le volet PARAMÈTRES vide, mesuré le 2026-08-31 — la brique sœur `card_chips`
  consommait déjà les dicts, deux contrats pour deux briques jumelles était le défaut ;
- clés émises À TIRETS (`output_format` → `data-output-format`) : le dataset les expose
  en camelCase, lu PAR LES DEUX consommateurs — le cardSettings dérivé (qui teste
  underscore PUIS camel) ET le JS existant des apps (préremplissage de modale :
  `btn.dataset.outputStyle`…). Une émission underscore casse le second — mesuré sur
  describer le 18/08.
"""
import json


def _flat(v):
    """Valeur d'attribut data-* : booléens JS-compatibles, None → '', une valeur COMPOSÉE (liste,
    table) en JSON — la forme que lisent les champs `multiselect`, `mapping` et `interval`. Rendue
    telle quelle, elle partait en écriture Python (`['face', 'plate']`), que le volet ne sait pas
    relire (2026-12-03, premier réglage en liste montré par le volet)."""
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, (list, tuple, dict)):
        return json.dumps(v, ensure_ascii=False)
    return '' if v is None else v


def gear_data(instance, params, values=None, extra=None) -> dict:
    """dict {nom-a-tirets: valeur aplatie} pour les data-* du bouton ⚙ (voir docstring)."""
    from wama.common.utils import param_schema
    _pget = param_schema._pget
    out = {}
    src = values or {}
    for p in params:
        if 'item' not in (_pget(p, 'contexts') or ()):
            continue
        name = _pget(p, 'name')
        key = name.replace('_', '-')
        if name in src:
            out[key] = _flat(src[name])
        else:
            out[key] = _flat(getattr(instance, name, None))
    for k, v in (extra or {}).items():
        out[k.replace('_', '-')] = _flat(v)
    # Les réglages SANS OBJET pour cette card (2026-11-17) : la ⚙ et le volet les retirent
    # (`wama-params.js`, `data-inapplicable` du conteneur). Lus sur les lignes de sa bande, que la
    # décoration de la card a déjà posées (`process_pipeline.decorate`) : aucune requête de plus ;
    # une card non décorée n'en déclare aucun.
    # ⚠ Lu par `getattr` sur le module : un service lancé avant cette fonction l'a en mémoire SANS
    # elle, et un import nommé y levait — 500 sur toute page de cards (vécu le 2026-11-17).
    rows = getattr(instance, 'processes', None)
    if rows is not None:
        from wama.common.services import process_pipeline
        idle_of = getattr(process_pipeline, 'inapplicable_settings', None)
        idle = idle_of(instance, rows) if idle_of else ()
        if idle:
            out['inapplicable'] = ' '.join(idle)
    # Les réglages que cet élément ne SERT pas (`Param.applies_if`, 2026-12-04) : grisés, leur raison
    # dite — même règle de lecture tolérante que ci-dessus.
    unserved_of = getattr(param_schema, 'unserved_settings', None)
    unserved = unserved_of(instance, params, src) if unserved_of else {}
    if unserved:
        out['unserved'] = json.dumps(unserved, ensure_ascii=False)
    return out
