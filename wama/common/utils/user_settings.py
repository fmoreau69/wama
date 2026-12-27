"""
WAMA Common — Réglages UTILISATEUR par app, DURABLES en base (cache en lecture devant).

Généralise les clés artisanales ``user_{id}_transcriber_*`` (audit A5-22, 2026-07-06) :
UNE convention pour toutes les apps, avec défauts déclarés par l'app (schéma-driven : les
défauts viennent de params.py à terme).

⭐ DURABLE depuis le 2026-09-15 (décision de Fabien, `ROADMAP §23.3bis`) : la base
(`common.UserAppSetting`) fait foi ; le cache n'est plus qu'une lecture rapide devant elle. Avant,
les réglages vivaient dans le seul cache Redis — 30 jours glissants, et perdus à un redémarrage
sans instantané. Les SIGNATURES n'ont pas changé : aucune app n'a eu une ligne à modifier.

Usage :
    from wama.common.utils.user_settings import get_user_app_settings, save_user_app_settings

    DEFAULTS = {'backend': 'auto', 'hotwords': '', 'diarization': True}
    settings = get_user_app_settings(user, 'transcriber', DEFAULTS)   # dict complet
    save_user_app_settings(user, 'transcriber', {'backend': 'whisper'})

⚠ Une valeur doit être sérialisable en JSON pour être durable. Sinon elle reste en cache seul,
avec un avertissement au journal : l'appelant n'échoue jamais pour un réglage de confort.
⚠ Un utilisateur sans identifiant (anonyme non enregistré) garde le comportement historique :
cache seul.
"""
import contextvars
import json
import logging

from django.core.cache import cache

logger = logging.getLogger(__name__)

#: Durée de la copie en CACHE (lecture rapide). La donnée elle-même est durable en base.
DEFAULT_TIMEOUT = 30 * 24 * 3600

#: Enveloppe des valeurs en cache : distingue « réglage posé à None » de « absent du cache ».
_CACHED = 'v'


def _key(user, app, name):
    return f"user_{user.id}_{app}_{name}"


def _durable(user) -> bool:
    return bool(getattr(user, 'pk', None))


def _read(user, app, names) -> dict:
    """{nom: valeur} des réglages POSÉS parmi `names` — cache d'abord, puis la base."""
    keys = {_key(user, app, n): n for n in names}
    found = {}
    for key, wrapped in cache.get_many(list(keys)).items():
        if isinstance(wrapped, tuple) and len(wrapped) == 2 and wrapped[0] == _CACHED:
            found[keys[key]] = wrapped[1]
    missing = [n for n in names if n not in found]
    if missing and _durable(user):
        from wama.common.models import UserAppSetting
        rows = dict(UserAppSetting.objects.filter(user=user, app=app, name__in=missing)
                    .values_list('name', 'value'))
        if rows:
            cache.set_many({_key(user, app, n): (_CACHED, v) for n, v in rows.items()},
                           timeout=DEFAULT_TIMEOUT)
            found.update(rows)
    return found


def get_user_app_settings(user, app, defaults):
    """Retourne le dict complet des réglages de ``user`` pour ``app``.

    ``defaults`` : dict clé→valeur par défaut — définit AUSSI l'ensemble des clés lues.
    """
    stored = _read(user, app, list(defaults))
    return {name: stored.get(name, default) for name, default in defaults.items()}


def get_user_app_setting(user, app, name, default=None):
    """Lecture d'UN réglage."""
    return _read(user, app, [name]).get(name, default)


def remembered_setting(user, app, name, default=None, domain=None):
    """UN réglage retenu du volet, lu par son NOM — pour qui n'a pas le schéma en main (le curseur
    au lancement, `auto_model.quality_intent_of`). Le domaine nommé, sinon chaque domaine de l'app
    dont le schéma porte ce nom, dans l'ordre déclaré : le premier où l'utilisateur l'a posé."""
    from wama.common.utils import app_modes
    from wama.common.utils.param_schema import _pget, domain_key
    ids = [domain] if domain else [d.get('id') for d in app_modes.get_domains(app)]
    if not ids:
        return get_user_app_setting(user, app, name, default)
    keys = []
    for dom in ids:
        key = next((domain_key(dom)(p) for p in app_modes.domain_schema(app, dom)
                    if _pget(p, 'name') == name), None)
        if key:
            keys.append(key)
    posed = _read(user, app, keys)
    return next((posed[k] for k in keys if k in posed), default)


def posed_settings(user, *, name=None, prefix=None) -> list:
    """Les réglages que ``user`` a POSÉS sous le nom ``name`` (ou dont le nom commence par
    ``prefix``), toutes apps confondues : ``[(app, nom, valeur)]``. Pour qui doit dire ce qu'un
    compte a réglé page par page (ses dispositions, `volet.arranged_pages`) ; la base seule, le
    cache n'en étant qu'une copie. [] pour un compte sans identifiant."""
    if not _durable(user) or not (name or prefix):
        return []
    from wama.common.models import UserAppSetting
    rows = UserAppSetting.objects.filter(user=user)
    rows = rows.filter(name=name) if name else rows.filter(name__startswith=prefix)
    return list(rows.order_by('app', 'name').values_list('app', 'name', 'value'))


def setting_holders(app, name) -> list:
    """Les comptes qui ont POSÉ le réglage ``name`` de ``app`` — l'inverse de `posed_settings` :
    pour qui doit prévenir ceux dont un réglage passe devant un nouveau défaut (la disposition
    d'une page devant son agencement validé, `volet.arrangers_of`, 2026-12-06). La base seule."""
    from django.contrib.auth import get_user_model

    from wama.common.models import UserAppSetting
    ids = UserAppSetting.objects.filter(app=app, name=name).values_list('user_id', flat=True)
    return list(get_user_model().objects.filter(pk__in=ids))


def clear_user_app_settings(user, app, names):
    """Retire les réglages `names` de ``user`` pour ``app`` : ils reprennent le défaut que
    l'app déclare. C'est la RÉINITIALISATION — écrire les défauts à la place les figerait, et
    un défaut changé plus tard dans le schéma n'atteindrait plus cet utilisateur."""
    names = list(names)
    if _durable(user):
        from wama.common.models import UserAppSetting
        UserAppSetting.objects.filter(user=user, app=app, name__in=names).delete()
    cache.delete_many([_key(user, app, n) for n in names])


# ── Les réglages du VOLET d'une app, dérivés de son schéma (2026-09-27) ────────────────────
# Le volet EST la surface des défauts de l'utilisateur. Lire, garder, remettre à zéro et faire
# naître un élément avec ces défauts s'écrivait dans chaque app (transcriber, anonymizer,
# imager) : c'est ici, une fois. L'app DÉCLARE seulement, dans son params.py :
#   • `params`  — son schéma (seuls les params du contexte `panel` sont gardés) ;
#   • RIEN pour la clé de stockage : c'est `<domaine>.<nom>` d'un réglage retenu, pour toutes les
#                 apps (`param_schema.setting_key`, bascule du 2026-11-12 — trois règles
#                 coexistaient). `domain=` nomme le domaine quand le schéma ne le dit pas seul ;
#                 `key=` reste le point d'extension d'une surface hors `app_modes` ;
#   • `extra`   — {nom: défaut} des réglages du volet HORS schéma (anonymizer : `classes2blur`),
#                 et `clean` — {nom: fonction} qui assainit une valeur postée avant de la garder.
# Toutes les fonctions acceptent la même déclaration (l'app la passe telle quelle, `**`).

#: Quand un `''` posté EST une valeur (un prompt vidé, un nombre sans défaut, une température
#: rendue au modèle) : la règle par TYPE de `param_schema.emptied_values` — la même que la ⚙ d'une
#: card ou d'un lot (2026-11-25 ; le volet tenait sa propre liste de types, `_EMPTY_IS_VALUE`, où un
#: choix vide était toujours une valeur — même un choix dynamique où rien n'était choisi).


def _storage(app, params, key, extra, domain):
    """`(règle de clé, {nom hors schéma: clé de stockage})` — LA règle commune quand l'appelant
    n'en impose aucune (`param_schema.setting_key`) ; un réglage hors schéma se range avec le
    domaine qui porte le schéma principal (`app_modes.home_domain`)."""
    names = list(extra or {})
    if key is not None:
        return key, {n: n for n in names}
    from wama.common.utils.app_modes import home_domain
    from wama.common.utils.param_schema import setting_key
    home = (domain or home_domain(app)) if names else None
    return setting_key(app, params, domain), {n: f'{home}.{n}' if home else n for n in names}


def _panel_defaults(params, key, extra, stored_as):
    from wama.common.utils.param_schema import panel_defaults
    return {**panel_defaults(params, key=key),
            **{stored_as[name]: default for name, default in (extra or {}).items()}}


def remembered_values(user, app, params, *, key=None, extra=None, domain=None) -> dict:
    """{réglage: valeur} que ``user`` a POSÉS au volet de ``app`` — rien d'autre (aucun défaut)."""
    from wama.common.utils.param_schema import panel_values_by_name
    key, stored_as = _storage(app, params, key, extra, domain)
    posed = _read(user, app, list(_panel_defaults(params, key, extra, stored_as)))
    return panel_values_by_name(posed, params, key=key)


def check_posted(user, app, params, post, *, key=None, extra=None, domain=None, context=None,
                 inputs=None) -> None:
    """Lève `SettingsRefused` si ce qu'un volet ou un dépôt POSTE porte une valeur que le schéma ne
    peut pas appliquer (`param_schema.schema_refusals`) — elle naissait au défaut, sans le dire.

    On juge ce que l'auteur CHANGE : une préférence déjà retenue, ou ce que le fichier reçu propose
    (`inputs`, `input_proposals`), que le volet reposte telle quelle, passe. Un réglage hors de la
    nature de l'élément (`context`) n'est pas un de ses réglages : il n'est pas jugé.

    Lue par la mémoire du volet et par toute naissance ; une vue qui crée EN BOUCLE (un lot, un
    fichier copié) l'appelle d'abord, pour ne rien laisser à moitié fait."""
    if not post:
        return
    from wama.common.utils.param_schema import (_pget, refuse_unreadable, schema_refusals,
                                                settings_outside_nature)
    outside = settings_outside_nature(params, {**(context or {})})
    judged = [p for p in params if _pget(p, 'name') not in outside]
    if not schema_refusals(judged, post):
        return                        # le cas courant : ni préférence ni fichier à lire
    held = remembered_values(user, app, params, key=key, extra=extra, domain=domain)
    if inputs:
        held.update({name: p['value'] for name, p in input_proposals(params, inputs).items()})
    refuse_unreadable(judged, post, held)


def read_panel_settings(user, app, params, *, key=None, extra=None, clean=None,
                        domain=None) -> dict:
    """Les réglages du volet de ``user``, par NOM de param (ce que `WamaParams.render` attend),
    défauts du schéma sous ce que l'utilisateur a posé — réglages hors schéma compris.

    Entre les deux, ce que le MODÈLE retenu pose (`param_schema.model_presets`, 2026-12-01 — la
    taille) : la couche que la naissance applique (`new_element_settings`). Le volet rouvre sur ce
    qu'il montrait quand l'auteur a choisi ce modèle, dont la préférence n'est pas gardée
    (`save_panel_settings`), et ce qu'il postera est ce qui naîtrait sans lui."""
    from wama.common.utils.param_schema import model_presets, panel_values_by_name
    key, stored_as = _storage(app, params, key, extra, domain)
    defaults = _panel_defaults(params, key, extra, stored_as)
    posed = _read(user, app, list(defaults))
    stored = {name: posed.get(name, default) for name, default in defaults.items()}
    values = panel_values_by_name(stored, params, key=key)
    mine = panel_values_by_name(posed, params, key=key)
    values.update({name: value for name, value in model_presets(params, values).items()
                   if name not in mine})
    values.update({name: stored[stored_as[name]] for name in (extra or {})})
    return values


#: Un geste de card REJOUÉ par un outil (assistant, Studio, API — `tool_api._card_creator`) : la vue
#: de dépôt crée l'élément comme pour la card, mais ce que l'appel a posé n'est pas ce que
#: l'utilisateur a réglé à l'écran — le volet n'en garde rien (`save_panel_settings`). Un nœud du
#: Studio qui crée cent éléments ne réécrit pas cent fois le volet de son auteur.
_REPLAYED_GESTURE = contextvars.ContextVar('wama_replayed_gesture', default=False)


class replayed_gesture:
    """`with replayed_gesture(): …` — la vue appelée rejoue un geste pour un outil : le volet de
    l'auteur ne retient rien de ce qu'elle reçoit."""

    def __enter__(self):
        self._token = _REPLAYED_GESTURE.set(True)
        return self

    def __exit__(self, *exc):
        _REPLAYED_GESTURE.reset(self._token)
        return False


def save_panel_settings(user, app, params, data, *, key=None, extra=None, clean=None,
                        domain=None, context=None, inputs=None) -> dict:
    """Garde comme préférences les réglages du volet présents dans `data` (par NOM), coercés par
    le schéma. Une clé absente n'écrase rien ; un nombre ou un interrupteur vide non plus.
    Rien n'est gardé pendant un geste REJOUÉ par un outil (`replayed_gesture`).

    Ce qu'un CURSEUR a écrit n'est pas un geste (`Param.effect_source`, 2026-11-26) : un réglage
    égal à ce que pose la position postée compte comme reposté à son défaut — sa préférence est
    RETIRÉE, sinon une naissance sans volet (outil, import) la reprendrait au-dessus du curseur à
    une autre position. `context` : les porteurs de l'élément dont l'effet dépend (sa nature),
    comme pour `new_element_settings`. Même règle pour ce que le MODÈLE posté pose
    (`param_schema.model_presets`, 2026-12-01 — la taille de l'imager).

    Une valeur ÉGALE au défaut déclaré n'est pas gardée : sa préférence est RETIRÉE. Le volet
    poste toutes ses valeurs à chaque geste ; garder les défauts les figerait, et un défaut
    changé plus tard dans le schéma n'atteindrait plus personne (la base ne porte que ce que
    l'utilisateur a POSÉ — même règle que `param_schema.effective_settings`).
    Une valeur ILLISIBLE lève `SettingsRefused` et rien n'est gardé (`check_posted`, 2026-12-04) ;
    `inputs` : les fichiers du dépôt, dont ce qu'ils proposent n'est pas rejugé.
    Rend ce qui a été gardé, par clé de stockage."""
    if _REPLAYED_GESTURE.get():
        return {}
    check_posted(user, app, params, data, key=key, extra=extra, domain=domain, context=context,
                 inputs=inputs)
    from wama.common.utils.param_schema import (_pget, coerce_schema_values, emptied_values,
                                                panel_prefs_from_post)
    key, stored_as = _storage(app, params, key, extra, domain)
    # Un formulaire posté (`request.POST`) se déplie en LISTES (`{**QueryDict}`) : un texte laissé
    # vide se gardait `['']` (mesuré le 2026-11-12 sur `language`, `hotwords`, `output_format`).
    # Une seule valeur postée est cette valeur ; plusieurs restent une liste.
    if hasattr(data, 'getlist'):
        data = {name: (values[0] if len(values) == 1 else values)
                for name in data if (values := data.getlist(name)) is not None}
    from wama.common.utils.effect_sources import schema_effects
    from wama.common.utils.param_schema import model_presets
    # Ce que le MODÈLE posté pose non plus (2026-12-01, `model_presets` : la taille) : l'écran l'écrit
    # au choix du modèle ; gardé, il reprendrait sous un AUTRE modèle (outil, import), au-dessus de
    # ce que celui-là pose.
    written = {**model_presets(params, data), **schema_effects(params, data, context)}
    # Un réglage posté AUTRE que ce que le curseur ou le modèle pose est un choix de l'auteur, et il
    # se GARDE même égal au défaut du schéma : retiré, la naissance sans volet reprendrait ce que le
    # modèle pose (512×512 choisi sous un modèle qui pose sa native, revérification du 2026-12-01).
    held = set()
    if written:
        # Comparé TYPÉ par le schéma (un interrupteur posté `'true'` est `True`), sinon en texte.
        defaults = {_pget(p, 'name'): _pget(p, 'default') for p in params}
        posted = {**data, **coerce_schema_values(params, data)}
        same_as_written = {name for name, value in written.items()
                           if name in data and (posted[name] == value or str(data[name]) == str(value))}
        held = {name for name in written if name in data} - same_as_written
        data = {**data, **{name: ('' if defaults.get(name) is None else defaults[name])
                           for name in same_as_written}}
    emptied = emptied_values(params, data)
    typed = {**data, **coerce_schema_values(params, data), **emptied}
    textual = set(emptied)
    prefs, held_keys = {}, set()
    for p in params:
        for k, v in panel_prefs_from_post(typed, [p], key=key).items():
            if v not in (None, '') or _pget(p, 'name') in textual:
                prefs[k] = v
                if _pget(p, 'name') in held:
                    held_keys.add(k)
    for name in (extra or {}):
        if name in data:
            fix = (clean or {}).get(name)
            prefs[stored_as[name]] = fix(data[name]) if fix else data[name]
    defaults = _panel_defaults(params, key, extra, stored_as)
    # Vide et `None` disent la même chose pour un texte (défaut `None`, formulaire rend '').
    same = [k for k, v in prefs.items() if k in defaults and k not in held_keys and (
        v == defaults[k] or (v in ('', None) and defaults[k] in ('', None)))]
    if same:
        clear_user_app_settings(user, app, same)
    prefs = {k: v for k, v in prefs.items() if k not in same}
    if prefs:
        save_user_app_settings(user, app, prefs)
    return prefs


def reset_panel_settings(user, app, params, *, key=None, extra=None, clean=None,
                         domain=None) -> dict:
    """Remet le volet de ``user`` sur les défauts : ses préférences sont RETIRÉES (jamais
    réécrites avec les défauts du jour). Rend les réglages tels qu'ils sont alors lus."""
    rule, stored_as = _storage(app, params, key, extra, domain)
    clear_user_app_settings(user, app, _panel_defaults(params, rule, extra, stored_as))
    return read_panel_settings(user, app, params, key=key, extra=extra, domain=domain)


def input_proposals(params, inputs) -> dict:
    """`{réglage: {'value', 'note'}}` que les ENTRÉES proposent (`Param.default_from`, 2026-10-29) :
    pour chaque réglage qui déclare `{"port", "property"}`, la propriété lue sur le fichier reçu
    sous ce port (`media_probe.INPUT_PROPERTIES`). `inputs` : `{port: fichier}` — un
    `ReceivedInput` (sondé par `readable_path`, téléversement compris), un fichier téléversé, ou
    un chemin. Une entrée absente, illisible, ou une propriété sans réponse ne propose rien."""
    from wama.common.utils.media_paths import ReceivedInput
    from wama.common.utils.media_probe import input_property, probe_media
    from wama.common.utils.param_schema import _pget
    wanted = {}
    for p in params or ():
        source = _pget(p, 'default_from') or {}
        if isinstance(source, dict) and source.get('port') in (inputs or {}) and source.get('property'):
            wanted.setdefault(source['port'], []).append((_pget(p, 'name'), source['property']))
    out = {}
    for port, names in wanted.items():
        received = inputs[port]
        if received is None:
            continue
        if not isinstance(received, (ReceivedInput, str)):
            received = ReceivedInput(getattr(received, 'name', ''), received)
        # Les propriétés se lisent PENDANT que le fichier est lisible : une propriété que la sonde
        # ne porte pas lit le fichier lui-même (`has_staves`, 2026-11-08).
        try:
            if isinstance(received, str):
                info = probe_media(received)
                proposals = [(name, input_property(info, prop, received)) for name, prop in names]
            else:
                with received.readable_path() as path:
                    info = probe_media(path)
                    proposals = [(name, input_property(info, prop, path)) for name, prop in names]
        except Exception:
            continue
        for name, proposal in proposals:
            if proposal is not None:
                out[name] = proposal
    return out


def inputs_by_port(app_id, *received) -> dict:
    """`{port: fichier}` des fichiers qu'un geste TIENT (dépôt, « Envoyer vers… », outil), chacun
    sous le port de travail de l'app dont les natures contiennent la sienne (`category_of_path`) —
    la lecture de l'intake (`app_registry.file_ports_for`) : l'image déposée dans l'enhancer va à
    `work_file`, l'audio à `work_audio`. C'est l'argument `inputs` d'une naissance
    (`new_element_settings`), que les naissances GÉNÉRÉES reçoivent aussi (2026-10-29).
    Un fichier : un `ReceivedInput`, un fichier téléversé ou un chemin ; `None` est ignoré.
    {} quand l'app ne déclare aucun `default_from` : les ports ne sont alors pas lus du tout (leur
    première lecture, à froid, coûte plusieurs secondes)."""
    from wama.common.utils.param_schema import _pget, declared_param_schemas
    declared = (declared_param_schemas(app_id) or {}).get('schemas') or {}
    if not any(_pget(p, 'default_from') for schema in declared.values() for p in schema):
        return {}
    from wama.common.app_registry import category_of_path, file_ports_for
    out = {}
    for item in received:
        if item is None:
            continue
        nature = category_of_path(item if isinstance(item, str) else getattr(item, 'name', '') or '')
        port = next((p['id'] for p in file_ports_for(app_id, nature)
                     if p.get('group') == 'travail' and p['id'] not in out), None)
        if port:
            out[port] = item
    return out


def new_element_settings(user, app, params, model, *, post=None, context=None, key=None,
                         extra=None, clean=None, options_field=None, preset=None,
                         inputs=None, domain=None) -> dict:
    """Les colonnes de réglage d'un élément NAISSANT — il naît complet (`ROADMAP §23.2quater`),
    et sa tâche ne lit plus que ses colonnes.

    La cascade est LA cascade commune, `param_schema.effective_settings` : défauts du schéma
    applicables à `context` (la nature détectée, p. ex. `{'media_type': 'image'}`) ← réglages
    du volet de l'auteur ← ce que le dépôt POSTE. Restreint aux champs concrets de `model`.

    `options_field` : le conteneur JSON d'un modèle dont des réglages DU SCHÉMA ne sont pas des
    colonnes (idiome `params_storage` — même mot-clé, même sens que `batch_views.apply_item_settings`,
    2026-10-18) ; ces réglages y sont rangés au lieu d'être perdus. Sans lui, ils sont écartés.

    `preset` : la couche PRÉRÉGLAGE de la cascade (`effective_settings` : défauts ← préréglage ←
    posé) — ce qu'un appelant arbitre, qui prime sur les défauts du schéma sans écraser un choix
    de l'auteur. Un curseur qui ÉCRIT des réglages (`Param.effect_source`) y verse ce que pose sa
    position de naissance (`effect_sources`, 2026-11-26) ; le MODÈLE choisi, ce qu'il pose
    dans les réglages liés à lui (`param_schema.model_presets`, 2026-12-01 — la taille de l'imager ;
    la vue le calculait elle-même, par identifiant nu). Une plage laissée au modèle (`model_range`)
    naît VIDE : elle se lit au lancement (`param_schema.model_owned_values`).
    Une valeur postée VIDE que le TYPE du réglage fait valeur (`param_schema.emptied_values` : un
    texte vidé, un nombre sans défaut, une graine rendue au hasard) l'emporte sur la
    préférence retenue, comme tout choix posté — la règle de la ⚙ (2026-11-25 ; une liste par app,
    `empty_is_value`, la tenait jusque-là).
    `inputs` : `{port: fichier reçu}` (2026-10-29) — la couche PROPOSÉE D'APRÈS L'ENTRÉE
    (`input_proposals`, `Param.default_from`), entre les préférences du volet et ce qui est posté :
    un PDF sans texte coche l'OCR même si le volet le gardait décoché ; un choix POSTÉ l'emporte,
    comme côté client (une valeur changée par l'utilisateur reste la sienne).
    Une valeur postée ILLISIBLE lève `SettingsRefused` (`check_posted`, 2026-12-04) : l'élément ne
    naît pas avec le défaut à la place de ce qu'on a écrit."""
    from wama.common.utils.param_schema import (_pget, coerce_schema_values, effective_settings,
                                                emptied_values, invalid_choice_values,
                                                panel_values_by_name)
    # Ce que l'auteur a POSÉ, rien d'autre (2026-10-18) : `read_panel_settings` complète par les
    # défauts du volet, que la cascade prenait pour des choix — un préréglage ne pouvait alors
    # jamais jouer, ni un `show_if` écarter un défaut. Les défauts viennent d'`effective_settings`.
    key, stored_as = _storage(app, params, key, extra, domain)
    posed = _read(user, app, list(_panel_defaults(params, key, extra, stored_as)))
    prefs = panel_values_by_name(posed, params, key=key)
    check_posted(user, app, params, post, key=key, extra=extra, domain=domain, context=context,
                 inputs=inputs)
    posted = ({**coerce_schema_values(params, post), **emptied_values(params, post)}
              if post is not None else {})
    proposed = {name: p['value'] for name, p in input_proposals(params, inputs).items()} if inputs else {}
    given = {**prefs, **proposed, **posted}
    # Une PRÉFÉRENCE hors des choix déclarés n'est jamais écrite — gardée avant qu'un choix ne soit
    # retiré (le style « meeting » du describer, devenu un type de résumé) : le défaut joue
    # (2026-10-18). Ce que l'auteur POSTE de nouveau, lui, est refusé plus haut.
    for name in invalid_choice_values(params, given):
        given.pop(name)
    values = effective_settings(params, posees=given, preset=preset, contexte=context)
    # Un CURSEUR qui ÉCRIT des réglages (`Param.effect_source`, 2026-11-26) : sa position de
    # naissance s'étale dans la couche préréglage — sous ce que l'auteur pose ou retient (le geste
    # fin prime), sous un préréglage passé par l'appelant.
    from wama.common.utils.effect_sources import schema_effects
    spread = schema_effects(params, values, context)
    # Ce que le MODÈLE choisi pose (`cap_from` de mode `sizes`, 2026-12-01) : la même valeur que l'écran écrit quand on choisit ce modèle, au plus bas de la couche
    # préréglage — sous le curseur qui écrit, sous un préréglage passé par l'appelant, et sous ce
    # que l'auteur retient ou pose.
    from wama.common.utils.param_schema import model_presets
    from_model = model_presets(params, values)
    if spread or from_model:
        values = effective_settings(params, posees=given,
                                    preset={**from_model, **spread, **(preset or {})},
                                    contexte=context)
    # Réglages HORS schéma : ceux de l'auteur, leur défaut déclaré sinon (aucun dépôt ne les poste).
    values.update({name: posed.get(stored_as[name], default)
                   for name, default in (extra or {}).items()})
    columns = element_columns(values, model)
    if options_field:
        declared = {_pget(p, 'name') for p in params}
        outside = {k: v for k, v in values.items() if k in declared and k not in columns}
        if outside:
            columns[options_field] = outside
    return columns


def element_columns(values, model) -> dict:
    """`values` restreint aux colonnes concrètes de `model` — ce qu'un `objects.create(**…)`
    accepte. Sert aussi l'import d'une JUMELLE de bac à sable : son modèle généré peut ne pas
    porter toutes les colonnes de sa source (« Envoyer vers », 2026-10-13)."""
    concrete = {f.name for f in model._meta.concrete_fields}
    return {k: v for k, v in values.items() if k in concrete}


def make_panel_settings_views(app, params, *, key=None, extra=None, clean=None, domain=None):
    """Les deux vues JSON du volet — lecture (GET) et enregistrement (POST, JSON par NOM, clés
    absentes inchangées) —, identiques d'une app à l'autre. Rend `(get_view, save_view)`,
    à router sur `user_settings/` et `user_settings/save/`."""
    import json as _json

    from django.http import JsonResponse
    from django.views.decorators.http import require_POST

    from wama.common.utils.settings_order import in_order

    def _user(request):
        if request.user.is_authenticated:
            return request.user
        from wama.accounts.views import get_or_create_anonymous_user
        return get_or_create_anonymous_user()

    def get_view(request):
        return JsonResponse(read_panel_settings(_user(request), app, params,
                                                key=key, extra=extra, domain=domain))

    @require_POST
    @in_order
    def save_view(request):
        from wama.common.utils.param_schema import SettingsRefused
        user = _user(request)
        try:
            data = _json.loads(request.body.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            data = {}
        try:
            save_panel_settings(user, app, params, data if isinstance(data, dict) else {},
                                key=key, extra=extra, clean=clean, domain=domain)
        except SettingsRefused as refusal:
            return JsonResponse({'error': str(refusal)}, status=400)
        return JsonResponse(read_panel_settings(user, app, params, key=key, extra=extra,
                                                domain=domain))

    return get_view, save_view


def save_user_app_settings(user, app, values, *, timeout=DEFAULT_TIMEOUT):
    """Persiste chaque réglage fourni (en base, et en cache pour la lecture).

    Ignore les clés à valeur None si l'app veut « ne pas toucher » un réglage : filtrer AVANT
    l'appel (ici on écrit tel quel, None compris — c'est une valeur légitime). `timeout` ne
    règle plus que la copie en cache.
    """
    if not values:
        return
    durable = _durable(user)
    if durable:
        from wama.common.models import UserAppSetting
    for name, value in values.items():
        if durable:
            try:
                json.dumps(value)
            except (TypeError, ValueError):
                logger.warning("[user_settings] %s.%s non sérialisable en JSON : cache seul",
                               app, name)
            else:
                UserAppSetting.objects.update_or_create(
                    user=user, app=app, name=name, defaults={'value': value})
        cache.set(_key(user, app, name), (_CACHED, value), timeout=timeout)
