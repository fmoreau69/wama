"""
WAMA Common — CHIPS méta des cards (CARD_DESIGN §10.3, pilote Reader 2026-07-06).

Les chips de l'état CONCIS sont GÉNÉRÉS depuis le schéma params de l'app (champ ``chip=True``
dans params.py) — jamais écrits à la main par app (règle métadonnée-driven). Un select affiche
le LABEL de l'option courante ; un booléen True affiche le label du champ ; vide/False/None
n'affiche rien (un chip = une info POSÉE).

Usage template :
    {% include 'common/_card_chips.html' with chips=item_chips %}
avec, côté vue ou via un helper d'app :
    from wama.common.utils.card_chips import chips_for
    item_chips = chips_for(item, PARAMS_JSON)
"""


#: Mémo des inventaires de catalogue par DOMAINE (`options_query`), partagé entre appels.
#: Une file rend `chips_for` une fois PAR CARD : un cache local à l'appel donnait 20 requêtes
#: pour 20 cards (mesuré). TTL court — ce sont des libellés, pas une décision : au pire un
#: modèle fraîchement installé porte sa clé technique pendant quelques secondes.
_CATALOGUE_MEMO: dict = {}
_CATALOGUE_TTL = 30.0


def _inventaire_voix(user) -> list:
    """[(valeur, libellé)] des voix AFFICHABLES pour cet utilisateur — mémoïsé par user.

    2ᵉ source dynamique résolue par les chips après `catalog` (constat Fabien, card 65 :
    le chip affichait `cv_1` là où l'utilisateur devait lire « Voix Fab »). Les plaques du
    schéma ne portent que les presets STATIQUES du champ — les voix par utilisateur
    (`ua_<id>` ; l'héritage `cv_<id>` est retiré le 2026-09-30) n'y sont jamais. La connaissance vit dans
    `voice_options` (le module qui centralise les voix) ; ici on ne fait que mémoïser.
    """
    import time

    cle = ('voices', getattr(user, 'pk', None))
    entree = _CATALOGUE_MEMO.get(cle)
    if entree and (time.monotonic() - entree[0]) < _CATALOGUE_TTL:
        return entree[1]
    try:
        from wama.common.utils.voice_options import voice_display_options
        valeur = voice_display_options(user)
    except Exception:
        return []                      # même repli que `catalog` : valeur nue, jamais inventée
    _CATALOGUE_MEMO[cle] = (time.monotonic(), valeur)
    return valeur


def _style_options(user) -> list:
    """[(nom, libellé)] des styles que `user` peut choisir — mémoïsé par compte, comme les voix."""
    import time

    key = ('styles', getattr(user, 'pk', None))
    entry = _CATALOGUE_MEMO.get(key)
    if entry and (time.monotonic() - entry[0]) < _CATALOGUE_TTL:
        return entry[1]
    from wama.common.utils.prompt_skills import styles_for
    options = [(s['name'], s['label']) for s in styles_for(user)]
    _CATALOGUE_MEMO[key] = (time.monotonic(), options)
    return options


def _inventaire_catalogue(options_query: dict) -> list:
    """[(clé, libellé)] du domaine déclaré — mémoïsé, jamais fatal.

    La brique ne connaît aucune app : elle passe au catalogue EXACTEMENT ce que le schéma
    déclare (`options_query`), et rien d'autre.
    """
    import time

    cle = tuple(sorted((options_query or {}).items()))
    entree = _CATALOGUE_MEMO.get(cle)
    if entree and (time.monotonic() - entree[0]) < _CATALOGUE_TTL:
        return entree[1]
    try:
        from wama.model_manager.services import get_registry_models
        # ⚠ `source` se passe en POSITIONNEL, il ne peut pas rester dans les mots-clés
        # (2026-09-08) : `get_registry_models(None, source='reader', …)` lève
        # « got multiple values for argument 'source' » — et le `except` ci-dessous
        # l'AVALAIT, donc les chips seraient retombés sur la clé nue sans que rien ne le
        # dise. Aucun schéma ne déclarait de `source` avant les portages du jour : le
        # défaut attendait son premier appelant. Sans source déclarée, on garde le mode
        # PAR CAPACITÉ (source=None), qui est l'intention d'origine.
        domaine = dict(options_query or {})
        choix, _ = get_registry_models(domaine.pop('source', None), **domaine)
        valeur = list(choix)
    except Exception:
        # Catalogue indisponible : valeur NUE plutôt qu'un libellé inventé. Une clé technique
        # est laide ; un faux libellé est pire. Non mémoïsé — l'indisponibilité est transitoire.
        return []
    _CATALOGUE_MEMO[cle] = (time.monotonic(), valeur)
    return valeur


def catalog_name(model_key: str) -> str:
    """Le NOM lisible d'un modèle du catalogue (`AIModel.name`) — '' s'il n'y est pas. Mémoïsé
    comme les inventaires ci-dessus : la bande des process d'une file le demande pour chaque étape
    de chaque card (2026-11-17, Fabien : « je devrais connaître le modèle utilisé par chaque
    sous-process qui porte un modèle »), une clé ne coûte qu'une requête par 30 s."""
    if not model_key:
        return ''
    return catalog_names([model_key]).get(model_key, '')


def catalog_names(model_keys) -> dict:
    """`{clé: nom}` de plusieurs modèles en UNE requête pour ceux que le mémo n'a pas — ce que lit
    une page de cards (`process_pipeline.preload`, la règle « une page, pas une requête par card »).
    Un modèle absent du catalogue vaut ''."""
    import time

    now = time.monotonic()
    out, missing = {}, []
    for model_key in {k for k in model_keys or () if k}:
        entry = _CATALOGUE_MEMO.get(('name', model_key))
        if entry and (now - entry[0]) < _CATALOGUE_TTL:
            out[model_key] = entry[1]
        else:
            missing.append(model_key)
    if missing:
        try:
            from wama.model_manager.models import AIModel
            found = dict(AIModel.objects.filter(model_key__in=missing).values_list('model_key', 'name'))
        except Exception:
            return out                 # catalogue indisponible : rien plutôt qu'un nom inventé
        for model_key in missing:
            out[model_key] = found.get(model_key) or ''
            _CATALOGUE_MEMO[('name', model_key)] = (now, out[model_key])
    return out


def field_unit(field) -> str:
    """L'UNITÉ d'un champ numérique : `unit` s'il est déclaré, sinon un `chip_label` COURT en
    minuscules — c'est une déclaration d'unité (idiome imager : « s », « fps », « steps » ;
    l'afficher en préfixe donnait « s 5 », mesuré absurde à l'audit 31/08)."""
    unit = field.get('unit') or ''
    cl = field.get('chip_label') or ''
    if not unit and cl and len(cl) <= 5 and cl == cl.lower():
        unit = cl
    return unit


def _shows_a_number(field) -> bool:
    """Un réglage dont la valeur se MONTRE comme un nombre (unité, format, libellé en regard) : les
    types numériques du SCHÉMA (`param_schema.NUMERIC_TYPES`), sauf le curseur d'intention. Deux
    listes écrites ici ne connaissaient que `number` et `range` : « 20 steps » s'est montré « 20 »
    dès que les pas de l'imager ont changé de type (2026-12-04)."""
    from wama.common.utils.param_schema import NUMERIC_TYPES
    return field.get('type') in NUMERIC_TYPES and field.get('type') != 'intent'


def chips_for(instance, params_json, extra=None, values=None):
    """Construit la liste des chips d'une card depuis le schéma sérialisé (schema_to_dicts).

    Args:
        instance    : l'objet métier (les valeurs sont lues par getattr sur ``name``).
        params_json : liste de dicts (PARAMS_JSON de l'app).
        extra       : chips additionnels d'app, déjà formés [{'label','icon','title','variant'}]
                      — ex. « X pages » (reader), « → mp3 » (format cible, variant='target').
        values      : dict prioritaire sur getattr — pour les valeurs qui vivent dans un
                      conteneur JSON (``options``/``cross_app_options``) et non en colonnes.
                      MÊME contrat que ``card_gear.gear_data`` (brique jumelle) ; sans lui,
                      chipper un champ hors-colonne rendait silencieusement RIEN (getattr →
                      None → filtré) — mesuré le 2026-08-31 sur le converter réel.

    Returns: [{'label','icon','title','variant'}] (variant '' ou 'target').
    """
    chips = []
    src = values or {}
    unserved = _unserved(instance, params_json, src)
    for field in params_json or []:
        if not field.get('chip') or field.get('name') in unserved:
            continue
        name = field.get('name')
        value = src[name] if name in src else getattr(instance, name, None)
        # Normalisation AMONT : les valeurs arrivent aussi en CHAÎNES (conteneur JSON,
        # data-*) — 'false' passait le filtre booléen et la card affichait un chip « false »
        # (constat Fabien 31/08) ; 'true' doit suivre la voie du toggle coché.
        if isinstance(value, str):
            s = value.strip()
            if s.lower() == 'false':
                value = False
            elif s.lower() == 'true':
                value = True
            else:
                value = s
        if value in (None, '', False):
            continue
        # chip_label permet un libellé court : « Diarisation » plutôt que « Identifier les
        # locuteurs », qui tiendrait mal dans une piste. Le libellé complet reste au title.
        libelle = field.get('chip_label') or field.get('label') or name
        if value is True:
            # Une case cochée s'affiche par son NOM (le réglage est actif) ; décochée, elle ne
            # produit aucun chip (filtré plus haut) — une card ne liste pas ce qui est inactif.
            display = libelle
        else:
            display = display_value(field, value, instance)
            several = bool(field.get('several')) and isinstance(value, (list, tuple))
            if several and field.get('type') == 'toggle':
                # « avec et sans » ne dit rien seul : la case se nomme, comme cochée (2026-12-26).
                display = f"{libelle} : {display}"
            elif (display == value or several) and _shows_a_number(field) and not field_unit(field):
                # SEUL cas légitimement préfixé : « 85 » nu ne dit rien sur une card (constat de
                # Fabien, 31/08 — la card disait « 85 », l'inspecteur « Qualité 85 ») ; le volet,
                # lui, a le libellé en regard.
                display = f"{libelle} {display}"
        chips.append({
            'label': str(display),
            'icon': field.get('icon') or '',
            'title': field.get('label') or name,
            'variant': '',
            # Section de card v3 où ce chip doit atterrir (CARD_DESIGN §11). Déclaré à la
            # SOURCE, dans le schéma de params : un champ « format de sortie » décrit ce qui
            # va sortir, pas comment on traite — il appartient à la section SORTIE. Défaut
            # 'settings' : sans déclaration, un chip reste un réglage (comportement d'avant).
            'section': field.get('section') or 'settings',
        })
    if extra:
        for c in extra:
            c.setdefault('section', 'settings')
        chips.extend(extra)
    return chips


def _unserved(instance, params_json, values) -> dict:
    """Les réglages que l'élément ne sert pas (`param_schema.unserved_settings`) : une pastille dit ce
    qui s'applique. Lu par `getattr` sur le module, comme `card_gear` (service lancé avant elle)."""
    from wama.common.utils import param_schema
    unserved_of = getattr(param_schema, 'unserved_settings', None)
    return unserved_of(instance, params_json, values) if unserved_of and instance is not None else {}


def auto_choice_label(value) -> str:
    """Le libellé d'un choix « auto » de modèle, '' pour toute autre valeur : « Automatique »
    (`auto_model.AUTO_SHORT_LABEL`), et pour l'« auto » d'un GROUPE la tâche qu'il borne, par son
    libellé du catalogue (`ModelTask`) — « Automatique (Texte → musique) »."""
    from wama.common.utils.auto_model import AUTO_SHORT_LABEL, is_auto
    from wama.common.utils.model_keys import auto_task
    if not value or not is_auto(value):
        return ''
    task = auto_task(str(value))
    if not task:
        return AUTO_SHORT_LABEL
    try:
        from wama.model_manager.models import ModelTask
        task = dict(ModelTask.choices).get(task, task)
    except Exception:
        pass                           # catalogue illisible : la tâche par sa clé, jamais inventée
    return f"{AUTO_SHORT_LABEL} ({task})"


# Les deux états d'une case, quand un réglage les tient TOUS LES DEUX (`Param.several`, un plan
# d'essais « avec et sans ») — seule, une case cochée se dit par son nom et décochée ne se dit pas.
SWITCH_WORDS = {True: 'avec', False: 'sans'}


def display_value(field, value, instance=None):
    """La valeur d'un réglage telle que WAMA la MONTRE — UNE écriture pour les chips de la card et
    la section INFOS du volet (`detail_registry.settings_from_schema`, 2026-11-19, décision de
    Fabien : « régler les écarts entre les chips de la card et celles de la section INFOS […] un
    alignement parfait »). Le LIBELLÉ de l'option choisie (plaques du schéma, catalogue, voix de
    l'utilisateur) ; un nombre dans son FORMAT déclaré (`display_format` : « 3:30 ») ou avec son
    unité ; la valeur telle quelle sinon (jamais préfixée : c'est à l'appelant de nommer).
    `field` : un réglage du schéma SÉRIALISÉ (`Param.to_dict`)."""
    if field.get('several') and isinstance(value, (list, tuple)):
        if field.get('type') == 'toggle':
            # Une case essayée dans ses DEUX états (2026-12-26) : « avec et sans », dans l'ordre tenu.
            return ' et '.join(dict.fromkeys(SWITCH_WORDS[bool(v)] for v in value))
        # PLUSIEURS valeurs d'un choix unique (2026-12-21, `WAMA_QUALITE §10.12.1`) : chacune par
        # son libellé, comme si elle était seule — « Whisper large v3 + Automatique ».
        return ' + '.join(str(display_value(field, v, instance)) for v in value if v not in (None, ''))
    # choices Django = [(value, label), …] (schema_to_dicts) ; options = [{value,label}]
    # (fallback) ; option_groups = [(groupe, [(v, l), …]), …] — l'enhancer ne déclare
    # QUE par groupes : les ignorer rendait son format « non résolu » (audit 31/08).
    _plates = list(field.get('choices') or []) + list(field.get('options') or [])
    for _g in field.get('option_groups') or []:
        _plates += list((_g[1] if isinstance(_g, (list, tuple)) else _g.get('options')) or [])
    # Options tirées du CATALOGUE (`options_source: 'catalog'`, route F4b) : le schéma
    # ne porte plus AUCUNE plaque — c'est tout l'intérêt du portage. Sans résolution
    # ici, le chip retombait sur la valeur NUE et la card affichait la clé technique
    # `synthesizer:coqui-xtts` au lieu de « Coqui XTTS v2 » (constat Fabien, cards
    # 307/309/310). C'est exactement le geste que le commentaire ci-dessous prescrit
    # depuis l'audit du 31/08 : RÉSOUDRE, jamais préfixer.
    # Générique par construction : on n'interroge que ce que le SCHÉMA déclare
    # (`options_query`), la brique ne connaît ni le TTS ni aucune app. Le résultat est
    # mémoïsé par domaine — une file de 50 cards ne fait pas 50 requêtes.
    # ⚠ JOINT SANS CONDITION depuis le 2026-09-08, comme les voix ci-dessous. La
    # garde `not _plates` supposait qu'un champ porte SOIT des plaques statiques,
    # SOIT le catalogue. Les portages F4b du jour (reader, enhancer) font les deux :
    # les `choices` du modèle restent le REPLI rendu avant la réponse de la requête,
    # et le catalogue est la liste servie. Avec la garde, un modèle installé APRÈS
    # coup — le cas même que la route F4b existe pour rendre choisissable — se serait
    # affiché en clé technique sur la card, jamais par son nom. Les plaques statiques
    # gardent la PRIORITÉ (premier match) : aucun libellé existant ne change.
    if field.get('options_source') == 'catalog':
        _plates += _inventaire_catalogue(field.get('options_query') or {})
        # « auto » n'est pas au catalogue : c'est l'option que le SELECT ajoute en tête
        # (`options_auto`), et l'« auto » d'un groupe porte sa TÂCHE (`auto:text-to-music`). Sans
        # cette résolution la card et le volet écrivaient la valeur technique (2026-11-23, Fabien :
        # « auto:text-to-music, ce qui n'est pas le modèle mais la tâche »). Après les plaques :
        # un « auto » que le schéma libelle lui-même garde son libellé.
        _auto = auto_choice_label(value)
        if _auto:
            _plates.append((value, _auto))
    # Voix par utilisateur (`options_source: 'voices'`) : les valeurs `ua_` ne
    # sont dans AUCUNE plaque statique — sans cette résolution le chip affichait
    # l'identifiant brut. Joint APRÈS les plaques du champ (un preset statique garde
    # son libellé d'origine) et sans condition `not _plates` : le champ voix PORTE
    # des plaques statiques, elles sont juste incomplètes. Coût : une résolution par
    # utilisateur et par 30 s (mémo), quelle que soit la taille de la file.
    if field.get('options_source') == 'voices':
        _plates += _inventaire_voix(getattr(instance, 'user', None))
    if field.get('options_source') == 'styles':
        _plates += _style_options(getattr(instance, 'user', None))
    for opt in _plates:
        ov, ol = (opt if isinstance(opt, (list, tuple)) else (opt.get('value'), opt.get('label')))
        if str(ov) == str(value):
            return ol or value
    # Une valeur COMPOSÉE se lit en clair (2026-11-23) : une liste par ses éléments, une table par
    # ses couples (« Voix 0.5, Basse 1.2 », les niveaux d'un mixage) — jamais `['a']` ni `{…}`.
    if isinstance(value, dict):
        return ', '.join(f"{k} {v}" for k, v in value.items())
    if isinstance(value, (list, tuple)):
        # Les classes d'un détecteur par leur nom affiché, comme le champ les montre (2026-12-03).
        if field.get('options_source') == 'detection_classes':
            from wama.common.services.model_coverage import class_label
            value = [class_label(v) for v in value]
        return ', '.join(str(v) for v in value if v not in (None, ''))
    if _shows_a_number(field):
        # FORMAT DÉCLARÉ (`display_format`, 2026-10-04) : « 3:30 » plutôt que « 210 s » — le
        # même formateur que le curseur (jumeau Python) ; sinon l'unité.
        if field.get('display_format'):
            from wama.common.utils.param_schema import format_display
            formatted = format_display(value, field['display_format'])
            if formatted:
                return formatted
        unit = field_unit(field)
        if unit:
            return f"{value} {unit}"
    # ⚠ Un select/text NON résolu reste NU : le préfixer produisait « Format de sortie mp4 » sur
    # la SORTIE du converter et « Moteur de transcription faster-whisper-large-v3 » chez
    # transcriber (régressions R1/R3 de l'audit 31/08). Le geste juste est de RÉSOUDRE
    # (options_source côté vue), pas de préfixer — le libellé complet reste au title du chip.
    return value


def input_props_for(instance, file_field='input_file', name=''):
    """Sous-ligne « propriétés RÉELLES du média » de la section ENTRÉE (CARD_DESIGN §11).

    Extraite du pilote reader (`_input_props`, candidat brique mesuré au balayage du
    31/08 — constat Fabien : « les propriétés du fichier d'entrée ne sont pas affichées
    dans la section Entrée des cards » de la jumelle). Relevées sur le FICHIER déposé,
    jamais dérivées des réglages : extension, poids ; les axes propres à une app (pages,
    durée…) restent chez elle, en tête de liste via le retour.
    """
    import os
    props = []
    ext = os.path.splitext(name or '')[1].lstrip('.').lower()
    if ext:
        props.append(ext)
    f = getattr(instance, file_field, None)
    try:
        size = f.size if f else 0
    except (OSError, ValueError):
        size = 0          # fichier absent du disque (purge, tiering) — la card reste lisible
    if size >= 1048576:
        props.append(f"{size / 1048576:.1f} Mo")
    elif size >= 1024:
        props.append(f"{size // 1024} Ko")
    elif size:
        props.append(f"{size} o")      # sinon un fichier <1 Ko s'affichait « 0 Ko »
    return props


def notice_chips(rows) -> list:
    """Les pastilles des REMARQUES qu'ont rendues les process d'une card sur leur résultat — une
    lecture d'OCR coupée au premier passage, par exemple (`output_summary['notices']`, contrat du
    squelette, 2026-10-29). Variante `warning` : un fait à vérifier, pas une erreur. Une même
    remarque rendue par deux process ne s'affiche qu'une fois. Seules les lignes RÉUSSIES
    comptent : une ligne en échec ou relancée ne dit plus rien de son ancien résultat."""
    from wama.common.models import JOB_SUCCESS
    chips, seen = [], set()
    for row in rows or ():
        if getattr(row, 'status', None) != JOB_SUCCESS:
            continue
        for notice in (getattr(row, 'output_summary', None) or {}).get('notices') or ():
            key = notice.get('key') or notice.get('label')
            if not key or key in seen:
                continue
            seen.add(key)
            chips.append({'label': notice.get('label') or key, 'icon': notice.get('icon') or '',
                          'title': notice.get('title') or '', 'variant': 'warning'})
    return chips


def common_chips_for_items(items, params_json, values_of=None):
    """Chips des réglages COMMUNS aux filles d'un lot — pour la card MÈRE (slot
    `meta_template` de `_batch_card.html`).

    Généralisation du pilote transcriber (`views.py::_extra` : « valeur si partagée par
    toutes les filles, sinon rien ») : au lieu d'une liste d'attributs écrite à la main
    par app, la règle s'applique à TOUT champ `chip=True` du schéma. Portée au commun le
    31/08 (audit : mécanisme présent chez 2 apps sur 10, calcul recopiable à l'identique).

    Args:
        items     : les éléments MÉTIER du lot (déjà décorés/aplatis si les réglages
                    vivent en JSON — sinon passer `values_of`).
        values_of : callable(item)->dict optionnel — assiette de valeurs par fille quand
                    elles vivent dans un conteneur (ex. converter :
                    `lambda j: {**(j.options or {}), **(j.cross_app_options or {})}`).

    Returns: {'settings': […], 'output': […]} (mêmes sections que `chips_by_section`) —
    vide si rien n'est partagé. La divergence est OMISE (pas de « Mixte ») : une card
    mère liste ce qui est posé PARTOUT, le détail vit sur les filles.
    """
    communs = {}
    for n, vals in _chip_values(items, params_json, values_of).items():
        if len(vals) == 1:
            v = vals[0][0]
            if v not in (None, ''):
                communs[n] = v
    return chips_by_section(None, params_json, values=communs) if communs else {}


def varying_chips_for_items(items, params_json, values_of=None):
    """Le PENDANT de `common_chips_for_items` : les réglages `chip=True` qui DIFFÈRENT d'une fille
    à l'autre — ce qui distingue les cards d'un lot (2026-10-19, identité du lot :
    `common/services/batch_identity.py`). La card mère ne les affiche pas en « Mixte » : elle dit
    « varie : Modèle (whisper, voxtral) », le détail restant sur les filles.

    Returns: [{'name', 'title', 'values': [libellés DISTINCTS, ordre des filles]}] — vide si tout
    est commun. Un libellé est celui d'un chip (`chips_for` : option résolue, unité, case cochée
    nommée) ; une valeur non posée se dit « — ». Chaque valeur se met en forme sur une fille qui
    la porte (les voix d'un compte se résolvent par son propriétaire)."""
    fields = {f.get('name'): f for f in (params_json or []) if f.get('chip') and f.get('name')}
    out = []
    for n, vals in _chip_values(items, params_json, values_of).items():
        if len(vals) < 2:
            continue
        field = fields[n]
        flags = all(_as_flag(v) is not None for v, _ in vals)
        labels = []
        for v, owner in vals:
            if flags:
                # Une case cochée sur certaines filles seulement : « oui, non » — son chip
                # (le nom du réglage, ou rien) ne dirait pas laquelle.
                label = 'oui' if _as_flag(v) else 'non'
            else:
                chip = chips_for(owner, [field], values={n: v})
                # « Nom — description » (libellés du catalogue) : le nom suffit dans une liste.
                label = chip[0]['label'].split(' — ')[0] if chip else '—'
            if label not in labels:
                labels.append(label)
        if len(labels) > 1:
            # Le libellé COURT du réglage (`chip_label`), sauf quand c'est une unité (« s »).
            short = field.get('chip_label') if not field_unit(field) else ''
            out.append({'name': n, 'title': short or field.get('label') or n, 'values': labels})
    return out


def _as_flag(value):
    """True / False pour une valeur de case à cocher (booléen, 'true'/'false', non posée), None
    pour toute autre valeur."""
    if isinstance(value, bool) or value in (None, ''):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ('true', 'false'):
        return value.strip().lower() == 'true'
    return None


def _chip_values(items, params_json, values_of=None):
    """{nom: [(valeur DISTINCTE, première fille qui la porte)]} des champs `chip=True`, dans
    l'ordre des filles — la lecture commune aux réglages communs et à ce qui varie (une valeur
    qui vit dans un conteneur JSON se lit par `values_of`). Une liste et non un ensemble : une
    valeur JSON (liste, dict) n'est pas hachable."""
    items = list(items or [])
    unserved = [_unserved(it, params_json, values_of(it) if values_of else {}) for it in items]
    out = {}
    for f in params_json or []:
        n = f.get('name')
        if not (f.get('chip') and n) or not items:
            continue
        seen = []
        for it, idle in zip(items, unserved):
            src = values_of(it) if values_of else {}
            v = None if n in idle else src[n] if n in src else getattr(it, n, None)
            if all(v != s for s, _ in seen):
                seen.append((v, it))
        out[n] = seen
    return out


def chips_by_section(instance, params_json, extra=None, values=None):
    """Mêmes chips que `chips_for`, mais GROUPÉS par section de card v3 (CARD_DESIGN §11).

    Renvoie {'settings': [...], 'output': [...], …} — une clé par section rencontrée.
    Permet à une card de remplir ses sections depuis la SEULE déclaration du schéma, sans
    qu'aucune app ne réparte ses chips à la main (métadonnée-driven, philosophie WAMA §3).
    """
    grouped = {}
    for chip in chips_for(instance, params_json, extra=extra, values=values):
        grouped.setdefault(chip.get('section') or 'settings', []).append(chip)
    return grouped
