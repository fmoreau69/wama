"""Les vues COMMUNES des surfaces (`common/surfaces.py`) — une app DÉCLARE une surface, elle
n'écrit ni page, ni lecture, ni enregistrement (2026-10-10, chantier SURFACES).

  page    GET   /common/surface/<app>/<clé>/<pk>/        la page : grille des briques
  data    GET   …/data/                                  ce que les briques lisent (JSON)
                …/data/?only=rhythm&role=<rôle>[&source=<version>]
                                                         la grille des temps d'un audio lu — de l'une
                                                         de ses versions (`sources_of`)
                …/data/?only=chain&role=<rôle>&i=<image>&box=x1,y1,x2,y2[&gap=<n>]
                                                         l'OBJET d'un document de détections sur
                                                         toute la séquence (`detections.object_chain`)
                …/data/?only=peaks&role=<rôle>[&source=<process>][&poll=1]
                                                         les pics fins d'un média lu (état ou pics) —
                                                         de l'une de ses versions (`sources_of`)
  save    POST  …/save/                                  le champ édité, validé par la surface
  audio   POST  …/audio/                                 une partition (son MIDI) rendue en WAV par
                                                         FluidSynth (2026-11-08) — lecture seule
          data/save/revisions acceptent `field` (2026-10-22) : un champ des `Surface.also_edits`
          édité à la place du principal (la partition complète du composer)
  layout  POST  /common/surface/<app>/<clé>/layout/      la disposition de l'UTILISATEUR (places,
                                                         figée ou non) — un réglage par compte

Droits : LIRE = voir la card (la règle de l'aperçu, `PreviewRegistry.check_permission`, cards
partagées comprises) ; ÉCRIRE = l'éditer (`scoping.editable_or_404` : le propriétaire ou un
collaborateur nommé, dont le geste est tracé `corrige`).

CONFLIT (2026-10-13 — la règle de la page de correction du Transcriber, `WAMA_COLLABORATION
§2.4`, portée ici pour TOUTES les surfaces) : la page reçoit l'empreinte de l'état édité
(`edit_lock.state_token`) et la renvoie ; un enregistrement préparé sur un état PÉRIMÉ est refusé
(409), la ligne verrouillée le temps de comparer et d'écrire.
"""
from __future__ import annotations

import json
import logging
import os

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from wama.common.surfaces import arranging
from wama.common.surfaces import surface as find_surface
from wama.common.utils.settings_order import in_order, page_of

logger = logging.getLogger(__name__)


def page_scripts() -> frozenset:
    """Les scripts que la page de BASE charge déjà (`wama/templates/base.html`), lus dans le
    gabarit et jamais recopiés : une surface n'en recharge aucun — deux exécutions, deux écouteurs
    (`tests_item_lifecycle_contract`). Les briques gardent leurs `requires` (ce dont elles
    DÉPENDENT) ; depuis le 2026-11-05 l'axe de temps et le shuttle sont de la page de base, l'aperçu
    commun y posant ses vidéos."""
    import re
    from django.conf import settings
    path = os.path.join(settings.BASE_DIR, 'wama', 'templates', 'base.html')
    with open(path, encoding='utf-8') as f:
        return frozenset(re.findall(r"static_v '([^']+\.js)'", f.read()))


def _surface_or_404(app: str, key: str):
    found = find_surface(app, key)
    if found is None:
        raise Http404(f"surface inconnue : {app}.{key}")
    return found


def readable_item(found, user, pk):
    """L'élément `pk` de la surface `found` que `user` peut lire, ou None (une clé d'une autre forme
    que celle du modèle comprise) — la règle de la page d'édition, lue aussi par l'assistant
    (`navigation.element_pages`)."""
    from django.core.exceptions import ValidationError
    from wama.common.utils.scoping import listable_by
    try:
        return listable_by(found.model_class().objects.all(), user).filter(pk=pk).first()
    except (ValueError, TypeError, ValidationError):
        return None


def _readable_or_404(found, user, pk):
    item = readable_item(found, user, pk)
    if item is None:
        raise Http404("élément introuvable")
    return item


def _can_edit(user, item) -> bool:
    from wama.common.utils.scoping import can_edit
    return can_edit(user, item)


def _url(name: str, *args) -> str:
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return ''


def _home_of(app: str) -> str:
    """Le nom de la page d'accueil de l'app : celui que son identité déclare, sinon `<app>:index`."""
    from wama.common.app_registry import app_identity
    return app_identity(app).get('url_name') or f'{app}:index'


def _settings_url(app: str, pk: int) -> str:
    """La route des réglages d'UN élément que l'app sert (`update_settings` et ses orthographes
    admises — `urls_gen.served_route`, le résolveur unique), '' si elle n'en sert pas."""
    from wama.common.manifests.codegen.urls_gen import served_route
    name = served_route(app, 'update_settings', args=[pk])
    return _url(f'{app}:{name}', pk) if name else ''


def _settings_of(found, item) -> dict:
    """Les réglages que la page lit (`Surface.page_settings`) : leur schéma — celui de l'ÉLÉMENT
    (`app_modes.element_schema`, le domaine où il se range, la lecture de la ⚙), réduit aux noms
    déclarés — et leurs valeurs sur l'élément. Un réglage qui lit ses choix sur la sortie d'un
    process de l'élément (`Param.options_from`) les reçoit ici comme dans la ⚙
    (`item_schema_choices`, 2026-11-29 : « ce qu'on floute » sur la page de l'anonymizer)."""
    from wama.common.services.process_pipeline import item_schema_choices
    from wama.common.utils.app_modes import element_schema
    names = found.page_settings()
    schema = item_schema_choices(
        [p for p in element_schema(item) if p.get('name') in names], item)
    values = {}
    for name in names:
        value = getattr(item, name, None)
        values[name] = value.isoformat() if hasattr(value, 'isoformat') else value
    return {'schema': schema, 'values': values}


#: Le préfixe du réglage qui garde la disposition d'une surface (`_layout_setting`) — lu aussi par
#: qui dresse les pages qu'un compte a disposées (`volet.arranged_pages`).
LAYOUT_SETTING_PREFIX = 'surface_layout.'


def _layout_setting(found) -> str:
    """Le nom du réglage utilisateur (`UserAppSetting`, app de la surface) qui garde sa disposition."""
    return f'{LAYOUT_SETTING_PREFIX}{found.key}'


def _layout_of(found, user) -> dict:
    """La disposition que `user` a gardée pour la surface (`clean_layout`), `stored` à vrai ; à
    défaut la disposition PAR DÉFAUT (un agencement validé, sinon la déclarée), FIGÉE — pour tous
    depuis le 2026-10-21 (décision de Fabien : la mise en page d'origine verrouillée, le cadenas la
    rend modifiable) ; seul le mode Simplifié l'était jusque-là. Une disposition gardée qui ne
    change rien laisse passer l'agencement validé (`volet.kept_or_default`)."""
    from wama.common.surfaces import clean_layout, declared_layout
    from wama.common.utils.volet import default_layout, lets_arrange, read_layout_settings
    page = f'{found.app}.{found.key}'
    if not lets_arrange(found, 'resize'):           # personne ne la range : la même pour tous
        return default_layout(page, found)
    stored, choice = read_layout_settings(user, found.app, _layout_setting(found), page)
    if isinstance(stored, dict):
        # Relue par la validation commune : une disposition gardée sous une forme d'avant (les
        # bords `{id: bord}` du 2026-10-26) arrive à la page sous la forme d'aujourd'hui. Devenue
        # illisible (la surface a changé), elle est rendue telle quelle, sans épinglage.
        try:
            kept = dict(clean_layout(found, stored), stored=True)
        except ValueError:
            kept = None
        if kept is None:
            # … dans SON unité (2026-12-20 : des douzièmes si elle ne la dit pas ; 2026-12-21 : des
            # rangées de 46 px), que le moteur convertit (`WamaLayout.inColumns`, `inRows`).
            from wama.common.surfaces import LEGACY_GRID_COLUMNS, LEGACY_ROW_HEIGHT, _legacy_nests
            # Une ancienne pile (`stacks`) dans la forme de la brique composée (2026-12-21) : ses
            # poids sont relatifs, l'unité des rangées n'y change rien.
            try:
                legacy = _legacy_nests(stored.get('stacks'))
            except ValueError:
                legacy = {}
            return {**declared_layout(), 'slots': stored.get('slots') or None,
                    'columns': stored.get('columns') or LEGACY_GRID_COLUMNS,
                    'row_height': stored.get('row_height') or LEGACY_ROW_HEIGHT,
                    'frozen': stored.get('frozen') is True,
                    'nests': stored.get('nests') or legacy,
                    'tabs': stored.get('tabs') or {}, 'stored': True}
        # Une disposition qui ne change rien laisse passer un agencement validé.
        from wama.common.utils.volet import kept_or_default
        return kept_or_default(f'{found.app}.{found.key}', found, kept)
    # Rien de disposé : l'agencement qu'il a CHOISI (`volet.chosen_layout`, 2026-12-08), sinon la
    # disposition par défaut — un agencement validé, sinon la déclarée (`volet.default_layout`).
    from wama.common.utils.volet import chosen_layout
    return chosen_layout(user, page, found, choice) or default_layout(page, found)


@login_required
@require_POST
@in_order
def surface_layout(request, app: str, key: str):
    """Garde la disposition de l'utilisateur : une préférence de LECTURE, pas une édition — qui
    ouvre la page en lecture seule dispose et fige aussi la sienne. Rien ne touche l'élément."""
    from wama.common.utils.volet import keep_sent, layout_home
    found = _surface_or_404(app, key)
    try:
        # Une disposition qui ne change rien au défaut n'est pas gardée (`volet.keep_layout`).
        return JsonResponse(keep_sent(request.user, layout_home(found.id, request.user),
                                      json.loads(request.body or b'{}'), page_of(request)))
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)


@login_required
@require_GET
def surface_page(request, app: str, key: str, pk: int):
    found = _surface_or_404(app, key)
    item = _readable_or_404(found, request.user, pk)
    ok, reason = found.can_open(item)
    base = f'/common/surface/{app}/{key}/{pk}/'
    from wama.common.utils.user_keys import user_keymap
    from wama.common.utils.volet import is_arranged, left_slots, reset_to, served_layout, volet
    # La page telle que CE compte la compose : les briques qu'il a ajoutées depuis la palette
    # (`Surface.with_added`) — leurs scripts, leurs touches et leurs raccourcis suivent.
    # Dans une app PUBLIÉE, celle de la publication (`published_apps`).
    from wama.common.services.published_apps import current
    shown = current(request)
    layout = shown.layout(found.id, found) if shown else _layout_of(found, request.user)
    published = shown.page_config(found.id, found, layout) if shown else None
    from wama.common.services.revisions import versions_on
    # Une seconde liste se monte quand il y a une autre version, ou une référence, à montrer.
    compared = _compared_sources(item, request.user) if found.compares and ok else []
    composed = (found.with_added(layout.get('added')).for_versions(versions_on(app, item))
                .for_comparison(bool(compared)))
    return render(request, 'common/surface.html', {
        'surface': found,
        'item': item,
        'available': ok,
        'reason': reason,
        # Le volet d'une surface (2026-10-21) : l'assistant en tête, puis la COLONNE de briques de
        # la surface (`zone='panel'`) — plus les sections par défaut, qui n'y montraient rien
        # (« Sélectionnez un fichier pour l'aperçu », « Aucun paramètre disponible »). Sa colonne
        # a SA disposition (celle de la surface) : celle du volet des pages ne s'y monte pas.
        'volet': volet(tete=True, medias=False, parametres=False, actions=False,
                       arrangeable=False),
        'config': {
            # Les touches que CE compte a réglées, au-dessus du préréglage de la page.
            'surface': composed.to_dict(user_keymap(request.user)),
            'pk': pk,
            'title': f"{found.label} — #{pk}",
            'data_url': base + 'data/',
            # Le champ à éditer d'emblée (`?field=`, un `also_edits` : la visionneuse ouvre la page
            # sur la partition qu'elle montre, 2026-11-15) — validé par la surface, sinon celui qu'elle
            # ouvre d'abord (`edits_first`, 2026-11-17), sinon le principal.
            'field': (_requested_field(found, item, request.GET.get('field') or '')
                      or found.opening_field(item)),
            'save_url': base + 'save/',
            'run_url': _url(f'{app}:start_process', pk, found.reruns) if found.reruns else '',
            # Le libellé du process que le ▶ de la barre de la page rejoue (2026-12-21, ex-« Appliquer »).
            'reruns_label': _process_label(item, found.reruns),
            **gesture_config(found, item, request.user),
            # L'HISTORIQUE de la card (étape 3, 2026-12-10) : Ctrl+Z de la page, une fois ses gestes
            # enregistrés, défait le dernier geste de la card — d'ici ou d'ailleurs.
            'history_url': _history_url(found, item, request.user),
            'revisions_url': base + 'revisions/',
            'proposals_url': base + 'proposals/' if found.proposes else '',
            # Qui a écrit quoi, et le suivi en direct (`surface_authors`) — toute page qui édite.
            'authors_url': '' if found.read_only else base + 'authors/',
            # L'accord des versions sur les segments de la page — une card qui en a fusionné seulement.
            'agreement_url': base + 'agreement/' if found.lists_segments and _has_agreement(item) else '',
            # Les autres versions du texte, que chaque liste de la page peut montrer (`surface_compared`).
            'compared': {'url': base + 'compared/', 'sources': compared},
            # La page de l'app telle que son IDENTITÉ la déclare (2026-10-29) : `<app>:index` ne
            # se résout pas pour une app du Lab, montée sous `wama_lab:`.
            'back_url': _url(_home_of(app)),
            # La disposition se garde PAR COMPTE (`surface_layout`) ; la clé du navigateur ne sert
            # plus qu'à reprendre une disposition gardée avant le 2026-10-21, et en secours.
            'layout_key': f'wama.surface.{found.id}',
            # … avec ce que la page laisse faire de ses briques (`surfaces.arranging`, 2026-12-24).
            # L'empreinte est celle de la disposition GARDÉE ; les places, celles de cette card.
            'layout': found.layout_for_comparison(
                published['layout'] if published else served_layout(found, layout), bool(compared)),
            # Le volet gauche, que toute page porte : ses briques, à côté de celles que la surface déclare
            # (`surfaces.page_slots`, 2026-12-24).
            'left_slots': [s.to_dict() for s in left_slots()],
            'arranged': is_arranged(layout),
            'layout_url': reverse('common:surface_layout', args=[app, key]),
            # MAQUETTE (2026-12-14, `WAMA_VOLETS §3-ter`) : `?layout=dock` confie la disposition à
            # dockview (`wama-dock-layout.js`) au lieu de gridstack — même contrat, mêmes briques.
            'layout_engine': 'dock' if request.GET.get('layout') == 'dock' else '',
            'palette_url': reverse('common:brick_palette', args=[found.id]),
            # « Proposer » dans le bandeau du cadenas (2026-12-06) : l'agencement de CETTE page.
            'propose': {'url': reverse('common:page_layout_propose'), 'page': found.id},
            'reset_to': reset_to(found.id, found, layout),
            # Les routes de geste de l'app (`Surface.routes`).
            'routes': {gesture: _url(f'{app}:{name}', pk) for gesture, name in found.routes.items()},
            # Les banques de sons de la LECTURE MIDI d'une partition (2026-11-08) — pour une surface
            # qui grave une partition seulement (`wama-midi-player.js`, requis par `score_view`).
            **({'sound_banks': {**_sound_banks(), 'audio_url': base + 'audio/'}}
               if 'common/js/wama-midi-player.js' in found.scripts() else {}),
            **({'layout_url': published['url'], 'layout_key': published['key'], 'propose': None, 'reset_to': None}
               if published else {}),
        },
        'scripts': [s for s in composed.scripts() if s not in page_scripts()],
        'styles': composed.styles(),
    })


def _process_label(item, key: str) -> str:
    """Le libellé court d'un process de la card (`ProcessSpec.label`), sa clé à défaut ; '' sans process."""
    if not key:
        return ''
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(item)
    try:
        return (pipeline.spec(key).label or key) if pipeline is not None else key
    except KeyError:
        return key


def _preview_key(found, item) -> str:
    """La clé d'aperçu du modèle de l'élément (`PreviewRegistry.key_of`), celle des routes communes
    d'une card ; l'app de la surface à défaut."""
    from wama.common.utils.preview_registry import PreviewRegistry
    return PreviewRegistry.key_of(type(item), prefer=found.app) or found.app


def _history_url(found, item, user) -> str:
    """La route de l'historique de la card (`common:api_card_history`), par la clé d'aperçu de son
    modèle — à qui peut la modifier, comme l'aperçu la donne (`preview_utils`) ; '' sinon."""
    from wama.common.utils.preview_registry import PreviewRegistry
    key = PreviewRegistry.key_of(type(item), prefer=found.app)
    if not key or found.read_only or not _can_edit(user, item):
        return ''
    return reverse('common:api_card_history', args=[key, item.pk])


#: L'étape dans la route du ▶ servie à la page (`process_url`) : la page la remplace par la sienne.
PROCESS_SLOT = '__process__'


def gesture_config(found, item, user) -> dict:
    """Ce dont les GESTES D'ÉCRITURE d'une brique ont besoin à côté de la valeur éditée (2026-11-19,
    extrait de `surface_page` pour l'onglet de l'aperçu qui monte une brique, `BrickSlot.face`) — la
    route des réglages de l'élément (`ctx.saveSettings`), la route du ▶ d'une étape avec l'étape en
    gabarit (`ctx.run`), la case qui ACTIVE chaque étape optionnelle, les étapes que l'élément exclut
    et la card d'origine d'une card dérivée, et le droit d'écrire. Le JS : `WamaSurface` `gestures`."""
    app, pk = found.app, item.pk
    from wama.common.services.process_pipeline import item_thresholds
    from wama.common.utils.detections import threshold_payload
    thresholds = item_thresholds(app, item)
    return {
        # La clé d'APERÇU du modèle de l'élément (celle de `_history_url`, pas le nom de l'app : un
        # modèle de domaine a la sienne) : avec sa clé, ce qui le désigne aux lectures communes
        # d'une card (la question d'avant le ▶ d'une étape, `gestures` → `askUpstreams`, 2026-12-24).
        'app': _preview_key(found, item),
        # Les SEUILS de floutage que la card déclare (2026-11-25) : une brique qui dessine des
        # détections montre ce qui est sous eux en pointillé (`WamaPreviewOverlay.belowThreshold`).
        'thresholds': threshold_payload(*thresholds) if thresholds is not None else None,
        'settings_url': _settings_url(app, pk) if found.page_settings() else '',
        # Lancer une AUTRE étape que celle qu'« Appliquer » rejoue (2026-11-17, « Rendre le
        # mixage ») : la route du ▶ d'une étape, l'étape en gabarit (`ctx.run`), et la case qui
        # ACTIVE chaque étape optionnelle (`ProcessSpec.toggle`), lue du pipeline de l'élément.
        'process_url': _url(f'{app}:start_process', pk, PROCESS_SLOT),
        'process_slot': PROCESS_SLOT,
        'toggles': _toggles_of(item),
        # Les étapes que l'ÉLÉMENT exclut, avec leur raison (2026-11-17 : une piste séparée n'a
        # ni séparation ni refusion) — une brique qui lance l'une d'elles le dit au lieu de
        # proposer de la lancer ; et la card d'ORIGINE d'une card dérivée, où ce geste a lieu.
        'excluded': _excluded_steps(item),
        'origin': _origin_of(app, found.key, item),
        'can_edit': not found.read_only and _can_edit(user, item),
        # Les RÉGLAGES DANS LE TEMPS de l'élément (2026-12-06, `ROUTE §10.7.15` ②) : où une brique
        # de réglages lit et pose leurs images clés — quand l'un d'eux peut varier sur cette card.
        'setting_tracks_url': _setting_tracks_url(app, item),
    }


def _setting_tracks_url(app: str, item) -> str:
    """La route des pistes de réglage de l'élément (`common:api_setting_tracks`), '' quand aucun de
    ses réglages ne s'offre à varier sur lui (`setting_tracks.offered_settings` : une image n'a pas d'axe)."""
    from wama.common.services.setting_tracks import offered_settings
    try:
        return reverse('common:api_setting_tracks', args=[app, item.pk]) if offered_settings(item) else ''
    except Exception:
        return ''


def _toggles_of(item) -> dict:
    """`{étape: case}` des étapes OPTIONNELLES du pipeline de l'élément (`ProcessSpec.toggle`) — ce
    qu'une page coche avant de lancer l'une d'elles (`ctx.run`), comme la bande de la card. `{}`
    sans pipeline."""
    try:
        from wama.common.services.process_pipeline import pipeline_of
        pipeline = pipeline_of(item)
    except Exception:
        return {}
    return {spec.key: spec.toggle for spec in (pipeline.specs if pipeline else ()) if spec.toggle}


def _excluded_steps(item) -> dict:
    """`{étape: raison}` des étapes que l'ÉLÉMENT exclut (`AppPipeline.step_state`, cause
    `element` — la règle qui retire leurs réglages de la ⚙, `inapplicable_settings`). `{}` sans
    pipeline."""
    from wama.common.services.process_pipeline import AppPipeline, pipeline_of
    pipeline = pipeline_of(item)
    if pipeline is None:
        return {}
    model = pipeline.requested_model(item)
    out = {}
    for spec in pipeline.specs:
        state, reason = pipeline.step_state(spec, item, model)
        if state == 'na' and AppPipeline.CAUSE_OF.get(reason) == 'element':
            out[spec.key] = reason
    return out


def _origin_of(app: str, key: str, item) -> dict:
    """La card d'ORIGINE d'une card dérivée (`derived_cards.origin_of` : une piste séparée, une
    refusion) — `{id, role, url}`, l'adresse étant la même page sur l'origine ; `{}` pour une card
    qui n'est pas dérivée."""
    if not getattr(item, 'derived_from_id', None):
        return {}
    from wama.common.utils.derived_cards import origin_of
    origin = origin_of(item)
    if origin is None or origin.pk == item.pk:
        return {}
    return {'id': origin.pk, 'role': getattr(item, 'derived_role', '') or '',
            'url': f'/common/surface/{app}/{key}/{origin.pk}/'}


def _requested_field(found, item, requested: str) -> str:
    """Le champ demandé par l'adresse s'il est l'un des `also_edits` de la surface, '' sinon —
    jamais un champ que la page nommerait (`Surface.target`)."""
    if not requested:
        return ''
    try:
        return found.target(item, requested)
    except ValueError:
        return ''


def _sound_banks() -> dict:
    from wama.common.utils.sound_banks import page_banks
    return page_banks()


@login_required
@require_POST
def surface_score_audio(request, app: str, key: str, pk: int):
    """L'EXPORT AUDIO d'une partition, rendu par le serveur (FluidSynth, 2026-11-08) : la page envoie
    le MIDI de la partition MONTRÉE (`midi`, fichier) et la banque (`bank`) ; la réponse est le WAV.
    Le même son que la lecture dans la page (mêmes banques, `sound_banks`). Lecture seule : rien
    n'est écrit sur la card."""
    from wama.common.utils.midi_render import FluidSynthMissing, render_wav
    found = _surface_or_404(app, key)
    _readable_or_404(found, request.user, pk)
    upload = request.FILES.get('midi')
    if upload is None or upload.size > 5 * 1024 * 1024:
        return JsonResponse({'error': 'MIDI absent ou trop gros (5 Mo au plus)'}, status=400)
    try:
        wav = render_wav(upload.read(), request.POST.get('bank') or 'generaluser_gs')
    except FluidSynthMissing as e:
        return JsonResponse({'error': str(e)}, status=503)
    except ValueError as e:
        return JsonResponse({'error': str(e)}, status=400)
    except (RuntimeError, OSError) as e:
        logger.warning('[surface] rendu audio de %s/%s #%s : %s', app, key, pk, e)
        return JsonResponse({'error': str(e)}, status=500)
    response = HttpResponse(wav, content_type='audio/wav')
    response['Content-Disposition'] = f'attachment; filename="{app}-{pk}-partition.wav"'
    return response


@login_required
@require_GET
def surface_data(request, app: str, key: str, pk: int):
    found = _surface_or_404(app, key)
    item = _readable_or_404(found, request.user, pk)
    ok, reason = found.can_open(item)
    # Un onglet de l'aperçu qui monte une brique de la page (`only=face`, 2026-11-19 —
    # `BrickSlot.face`) et le suivi d'une étape qu'il lance (`only=state`) ne lisent que l'élément,
    # jamais la valeur éditée : ils n'attendent pas que la PAGE puisse s'ouvrir.
    if not ok and request.GET.get('only') not in ('face', 'state'):
        return JsonResponse({'error': reason}, status=409)
    if request.GET.get('only') == 'pulse':
        # Le SUIVI de ceux qui travaillent sur la même chose (`edit_authors.mark`) : quelque chose a-t-il bougé,
        # et qui est là. Rien d'autre n'est lu — la page demande toutes les quelques secondes.
        from wama.common.services import edit_authors, edit_lock
        return JsonResponse({'mark': edit_authors.mark(item), 'people': edit_lock.others(item, request.user)})
    if request.GET.get('only') == 'rhythm':
        return JsonResponse({'rhythm': _rhythm_of(_version_name(
            found, item, request.GET.get('role') or '', request.GET.get('source') or '',
            viewer=request.user))})
    if request.GET.get('only') == 'chain':
        try:
            return JsonResponse({'chain': _chain_of(found, item, request.GET)})
        except (TypeError, ValueError) as error:
            return JsonResponse({'error': f"objet illisible : {error}"}, status=400)
    if request.GET.get('only') == 'peaks':
        # Les PICS FINS d'un média lu (service commun `waveform.dense_peaks`) : mis en file s'ils
        # manquent ; un échec se retente à la 1ʳᵉ demande d'une page, pas pendant qu'elle interroge.
        from wama.common.utils.waveform import dense_peaks
        name = _version_name(found, item, request.GET.get('role') or '', request.GET.get('source') or '',
                             viewer=request.user)
        return JsonResponse(dense_peaks(name, retry_failed=not request.GET.get('poll')))
    from wama.common.services.card_history import counts as card_counts
    from wama.common.services.edit_lock import state_token
    reads, media, sources = {}, {}, {}
    for role, field_name in found.reads.items():
        value = getattr(item, field_name, None)
        if role in found.documents:
            reads[role] = _document(value)
        elif role in found.texts:
            from wama.common.surfaces import MAX_TEXT_CHARS
            reads[role] = _text(value, MAX_TEXT_CHARS)
        else:
            reads[role] = _media_url(getattr(value, 'name', '') or '') if value else ''
            peaks = _server_peaks(reads[role])
            if peaks:
                media[role] = peaks
            if value and request.GET.get('only') != 'state':
                # Une vidéo que le navigateur ne lit pas, sans copie de lecture : la page le DIT
                # (`video_compat.playback_state` remet la copie en file) — pas à chaque relecture.
                from wama.common.utils.video_compat import playback_state
                said = playback_state(getattr(value, 'name', '') or '')
                if said:
                    media[role] = {**(media.get(role) or {}), **said}
            versions = _sources(found, item, role, viewer=request.user)
            if versions:
                sources[role] = versions
    if request.GET.get('only') == 'state':
        # Le SUIVI d'un process rejoué (« Appliquer ») : ce que les briques relisent, sans la
        # valeur éditée — que la page tient déjà, et qui peut peser un document entier.
        return JsonResponse({'reads': reads, 'media': media, 'sources': sources,
                             'processes': _process_states(item)})
    if request.GET.get('only') == 'face':
        # L'onglet de l'aperçu (`preview_utils._brick_face`) : ce que ses briques LISENT de
        # l'élément — médias, versions, contexte, réglages —, sans la valeur éditée ; et ce dont
        # leurs gestes d'écriture ont besoin (`gesture_config`, les mêmes que la page).
        return JsonResponse({'reads': reads, 'media': media, 'sources': sources,
                             'processes': _process_states(item),
                             'context': _page_context(found, item),
                             'settings': _settings_of(found, item) if found.page_settings() else None,
                             'config': gesture_config(found, item, request.user)})
    try:
        field = found.target(item, request.GET.get('field') or '')
        # Une partition fournie illisible se dit ici (`_edited_text`), à l'ouverture de la page.
        value = _value_of(found, item, field)
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)
    return JsonResponse({
        'processes': _process_states(item),
        'reads': reads,
        'media': media,
        'sources': sources,
        'value': value,
        'context': _page_context(found, item),
        'settings': _settings_of(found, item) if found.page_settings() else None,
        'can_edit': not found.read_only and _can_edit(request.user, item),
        'token': state_token(value),
        'field': field,
        'main': _main_field(found, item),
        # Ce que la CARD peut défaire et rétablir, cible par cible (`card_history.counts`).
        'history': card_counts(item),
    })


def _page_context(found, item) -> dict:
    """Le contexte que la surface déclare et, pour une card qui a le réglage `fidelity`, ce que vaut
    « Selon l'usage » pour elle (`usage_fidelity`) : le réglage se change sur la page sans la recharger
    (`WamaAgreement.fidelity`)."""
    context = found.context_of(item)
    if hasattr(item, 'fidelity'):
        from wama.common.manifests.builtin.dataset import usage_fidelity
        context['usage_fidelity'] = usage_fidelity(getattr(item, 'usage', ''))
    return context


def _main_field(found, item) -> str:
    """Le champ PRINCIPAL que l'élément remplit, '' quand il n'en remplit aucun (2026-11-19, deux
    vues « Partition » d'une même page) : une vue sait ainsi ce qu'est la partition principale
    (importée, composée, réduite de l'audio source) et ne la montre pas deux fois."""
    name = found.edited(item)
    if not name:
        return ''
    value = getattr(item, name, None)
    filled = getattr(value, 'name', '') if found.text_value else value not in (None, '', [], {})
    return name if filled else ''


@login_required
@require_GET
def surface_revisions(request, app: str, key: str, pk: int):
    """Les VERSIONS de la card (`revisions.versions_of` : celles que l'utilisateur a gardées), la plus
    récente d'abord, et pour chacune si elle garde le champ ÉDITÉ (`revisions.kept_file`, ou sa valeur
    dans la version) — ce que la brique « Versions » liste. Un enregistrement de la page n'en est plus
    une (2026-12-13) : c'est un geste de l'historique de la card. Rien quand les versions de la card ne
    sont pas activées (`revisions.versions_on`) : la brique se tait, les versions restent."""
    from wama.common.services.revisions import (kept_file, keeps_value, revision_rows, versions_of,
                                                versions_on)
    found = _surface_or_404(app, key)
    item = _readable_or_404(found, request.user, pk)
    try:
        edited = found.target(item, request.GET.get('field') or '')
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)
    if not found.keeps_revisions() or not versions_on(app, item):
        return JsonResponse({'revisions': [], 'keeps': False})
    listed = versions_of(app, item)[:200]
    held = [bool(kept_file(app, item, revision.number, edited)) if found.text_value
            else keeps_value(revision, edited) for revision in listed]
    return JsonResponse({'revisions': [dict(row, kept=kept) for row, kept in zip(revision_rows(listed), held)],
                         'keeps': True})


@login_required
@require_GET
def surface_revision_value(request, app: str, key: str, pk: int, number: int):
    """Le texte du fichier édité tel que la révision `number` l'a laissé (sa copie gardée) —
    « Reprendre » le charge dans la page, qui l'enregistre comme une correction de plus."""
    from django.conf import settings

    from wama.common.services.revisions import kept_file, kept_value
    from wama.common.surfaces import validate_text
    found = _surface_or_404(app, key)
    item = _readable_or_404(found, request.user, pk)
    try:
        edited = found.target(item, request.GET.get('field') or '')
    except ValueError:
        raise Http404("champ non édité ici")
    if not found.text_value and not found.read_only:
        # Un champ de DONNÉE : sa valeur gardée dans la révision, relue par la validation de la
        # surface — la page ne reçoit jamais une valeur qu'elle ne pourrait pas enregistrer.
        kept, value = kept_value(app, item, number, edited)
        if not kept:
            raise Http404("aucune version gardée pour cette révision")
        try:
            return JsonResponse({'number': number, 'value': found.clean(value)})
        except ValueError:
            raise Http404("version illisible")
    rel = kept_file(app, item, number, edited) if found.text_value else ''
    if not rel:
        raise Http404("aucune version gardée pour cette révision")
    try:
        # Le titre vient du fichier vivant : une copie gardée se nomme `<nom>.r3.mid`.
        title = os.path.splitext(os.path.basename(getattr(item, edited).name or ''))[0]
        value = validate_text(_file_text(os.path.join(settings.MEDIA_ROOT, rel), title=title))
    except (OSError, ValueError):
        raise Http404("version illisible")
    return JsonResponse({'number': number, 'value': value})


def _has_agreement(item) -> bool:
    from wama.common.services.fusion_process import fusion_analysis
    return bool(fusion_analysis(item).get('passages'))


def _compared_sources(item, viewer) -> list:
    from wama.common.services.result_evaluation import compared_sources
    return compared_sources(item, viewer)


@login_required
@require_GET
def surface_compared(request, app: str, key: str, pk: int):
    """Les segments d'une AUTRE VERSION du texte de la page (`source`, une clé de `compared.sources`) —
    `result_evaluation.compared_segments`. Une lecture : la page n'édite que son propre texte."""
    from wama.common.services.result_evaluation import compared_segments
    found = _surface_or_404(app, key)
    if not found.compares:
        raise Http404("cette page ne compare pas de versions")
    item = _readable_or_404(found, request.user, pk)
    try:
        return JsonResponse({'segments': compared_segments(item, request.GET.get('source') or '', request.user)})
    except LookupError as error:
        raise Http404(str(error))
    except (OSError, ValueError) as error:
        return JsonResponse({'error': f"Version illisible : {error}"}, status=409)


@login_required
@require_POST
def surface_agreement(request, app: str, key: str, pk: int):
    """L'ACCORD DES VERSIONS sur les segments que la page montre EN CE MOMENT (`segments` : `{start_time,
    end_time, text}`, corrections non enregistrées comprises) : pour chacun, dans son ordre, `{level, exact,
    places}` (`fusion_process.agreement_passages`), et la `fidelity` que la card demande. `version` : ces
    segments sont ceux d'une autre version (`surface_compared`). Une lecture : rien n'est écrit."""
    from wama.common.manifests.builtin.dataset import fidelity_of
    from wama.common.services.fusion_process import agreement_passages
    found = _surface_or_404(app, key)
    if not found.lists_segments:
        raise Http404("cette page ne liste pas de segments")
    item = _readable_or_404(found, request.user, pk)
    try:
        sent = json.loads(request.body or b'{}')
        shown = [{'start_time': float(s.get('start_time') or 0), 'end_time': float(s.get('end_time') or 0),
                  'text': str(s.get('text') or '')} for s in sent.get('segments') or []]
        if not found.read_only:
            found.clean(shown)                   # le plafond de la page, celui de l'enregistrement
    except (ValueError, TypeError, AttributeError) as error:
        return JsonResponse({'error': str(error)}, status=400)
    out = [None] * len(shown)
    for entry in agreement_passages(item, shown, version=bool(sent.get('version'))) if shown else ():
        if entry.get('segment') is not None:
            out[entry['segment']] = {key: entry[key] for key in ('level', 'exact', 'places')}
    return JsonResponse({'segments': out, 'fidelity': fidelity_of(item)})


@login_required
@require_http_methods(['GET', 'POST'])
def surface_proposals(request, app: str, key: str, pk: int):
    """Les PROPOSITIONS faites sur le texte édité (`text_proposals`) : les lire (avec l'état d'une
    demande en cours), en ÉCARTER ou les remettre (`reject` / `reopen`, `ids`), ou en DEMANDER par
    une consigne (`ask` : `instruction`, et la plage `start`/`end` de la section choisie). Les
    accepter n'a pas de route : c'est un geste d'édition, que l'enregistrement constate."""
    from wama.common.services import text_proposals
    from wama.common.utils.scoping import editable_or_404
    found = _surface_or_404(app, key)
    if not found.proposes:
        raise Http404("cette page ne montre pas de propositions")
    if request.method == 'GET':
        item = _readable_or_404(found, request.user, pk)
        return JsonResponse({'proposals': text_proposals.rows(item),
                             'request': text_proposals.request_state(item)})
    item = editable_or_404(found.model_class(), request.user, trace='corrige', pk=pk)
    try:
        payload = json.loads(request.body or b'{}')
        action = payload.get('action')
        if action == 'ask':
            field = found.target(item, payload.get('field') or '')
            bounds = [None if payload.get(k) is None else float(payload[k]) for k in ('start', 'end')]
            return JsonResponse({'request': text_proposals.ask(
                item, found.id, field, str(payload.get('instruction') or ''),
                start=bounds[0], end=bounds[1])})
        ids = [int(pk) for pk in payload.get('ids') or []]
        if action == 'reject':
            return JsonResponse({'changed': text_proposals.reject(item, ids, request.user)})
        if action == 'reopen':
            return JsonResponse({'changed': text_proposals.reopen(item, ids)})
        raise ValueError("geste inconnu")
    except (ValueError, TypeError, AttributeError) as error:
        return JsonResponse({'error': str(error)}, status=400)


def _process_states(item) -> dict:
    """`{process: état}` des lignes d'exécution de l'élément (`STALE` compris : le moteur l'a
    posé à l'enregistrement) — ce qu'une brique lit pour dire qu'un rendu est périmé, en cours ou
    refait. `{}` sans pipeline."""
    try:
        from wama.common.services.process_pipeline import pipeline_of
        pipeline = pipeline_of(item)
        if pipeline is None:
            return {}
        return {key: row.status for key, row in pipeline.rows(item).items()}
    except Exception:
        return {}


def _sources(found, item, role: str, viewer=None) -> list:
    """Les versions du média lu sous `role` (`Surface.sources_of`), servies : `[{key, label, url,
    peaks?, axis_of?}]` — les pics serveur d'un long audio, comme ceux du rôle (`media`) ;
    `axis_of` : la version dont celle-ci partage l'axe de temps (la card d'origine d'une piste).
    `viewer` : le compte qui lit — sans lui, aucune version d'une AUTRE card n'est servie."""
    out = []
    for version in found.sources_of(item, role, viewer=viewer):
        url = _media_url(version['name'])
        entry = {'key': version['key'], 'label': version['label'], 'url': url}
        if 'axis_of' in version:
            entry['axis_of'] = version['axis_of']
        peaks = _server_peaks(url)
        if peaks:
            entry['peaks'] = peaks
        out.append(entry)
    return out


def _media_url(name: str) -> str:
    """L'adresse d'un fichier que la page LIT (son chemin relatif à MEDIA_ROOT) — celle de sa COPIE
    DE LECTURE quand il en a une à jour (`video_compat.playback_copy_for`) : une vidéo que le
    navigateur ne lit pas (un AVI sous une extension `.mp4`, un profil 4:4:4…) reçoit dès son
    import une copie de même résolution et de même cadence, que l'aperçu sert déjà
    (`preview_utils.with_playback_copy`). Une page d'édition lisait l'original brut : zones
    visibles, vidéo absente (relevé par Fabien le 2026-11-16). Un audio que le navigateur ne
    POSITIONNE pas juste (un MP3) a la sienne depuis le 2026-11-18. L'original n'est ni lu ni
    touché ; sans copie, rien ne change. La règle vit dans `video_compat.playback_url`."""
    from wama.common.utils.video_compat import playback_url
    return playback_url(name)


def _server_peaks(url: str):
    """`{peaks, duration}` d'un AUDIO trop lourd pour être décodé par le navigateur — la brique de
    l'aperçu (`preview_utils.server_peaks`, calcul ffmpeg mis en cache) ; None sinon."""
    if not url:
        return None
    try:
        from wama.common.utils.preview_utils import server_peaks
        return server_peaks(url)
    except Exception:
        return None


def _chain_of(found, item, query) -> list:
    """L'objet que la page désigne (`i`, `box`) dans le DOCUMENT de détections lu sous `role`, sur
    toute la séquence — `detections.object_chain`, demandé à part (`?only=chain`) par une brique
    dont un geste vaut pour l'objet entier. `gap` : le trou franchi d'une détection à la suivante
    (le réglage d'interpolation de l'élément, que la surface donne à la page par son contexte).
    `[]` pour un rôle qui n'est pas un document de détections."""
    from wama.common.utils import detections
    role = query.get('role') or ''
    if role not in found.documents:
        return []
    doc = _document(getattr(item, found.reads.get(role, ''), None))
    if not isinstance(doc, dict) or doc.get('kind') != detections.KIND:
        return []
    box = [float(v) for v in (query.get('box') or '').split(',')]
    if len(box) != 4:
        raise ValueError('quatre coordonnées attendues')
    return detections.object_chain(doc, int(query.get('i') or 0), box,
                                   max_gap=int(query.get('gap') or 0))


def _version_name(found, item, role: str, source: str = '', viewer=None) -> str:
    """Le fichier (chemin relatif à MEDIA_ROOT) que la page LIT sous `role` : le champ du rôle, ou
    l'une de ses VERSIONS (`Surface.sources_of`, clé `source` — une sortie de process, l'entrée) —
    seulement l'une de celles que la surface propose, jamais un champ nommé par la page. '' pour un
    rôle inconnu, un document, un texte, ou un champ vide. Lu par les pics fins et la grille des
    temps (2026-11-18 : la grille ne lisait que le champ du rôle)."""
    field_name = found.reads.get(role)
    if not field_name or role in found.documents or role in found.texts:
        return ''
    if source:
        return next((s['name'] for s in found.sources_of(item, role, viewer=viewer)
                     if s['key'] == source), '')
    return getattr(getattr(item, field_name, None), 'name', '') or ''


def _rhythm_of(name: str):
    """La grille des temps (`audio_rhythm.beat_grid`) de l'AUDIO `name` (`_version_name`) —
    demandée à part (`?only=rhythm`) par une brique qui cale une partition dessus : quelques
    secondes au premier appel, la page ne l'attend pas. None sans fichier ou pour un non-audio.

    2026-11-18 (Fabien : « la synchro en preview n'est pas du tout gérée ») : la grille était celle
    du champ du rôle SEUL — le Rendu du composer. Une card de reprise sans rendu (Plus d'eau, #1632)
    n'avait aucune attaque à suivre, page comme visionneuse : « Tempo écrit (pas d'audio à
    suivre) », alors que la partition suit l'Entrée. Elle est désormais celle de la version ÉCOUTÉE."""
    if not name:
        return None
    from wama.common.utils.mime_utils import guess_mime_type
    if not guess_mime_type(name).startswith('audio/'):
        return None
    from wama.common.services.light_inputs import read_path
    from wama.common.utils.audio_rhythm import beat_grid
    try:
        return beat_grid(read_path(name))
    except Exception:
        return None


def _value_of(found, item, field: str = ''):
    """La valeur ÉDITÉE telle que la page la reçoit : celle que la surface déclare (`value`), sinon
    le texte du fichier, ou le champ de donnée. `field` : un champ des `also_edits` (son texte)."""
    if field and field in found.also_edits:
        return _edited_text(getattr(item, field, None))
    if found.value is not None:
        return found.value(item)
    if found.read_only:
        return None
    edited = found.edited(item)
    if found.text_value:
        return _edited_text(getattr(item, edited, None))
    return getattr(item, edited, None) or {}


def edited_value(found, item, field: str = ''):
    """La valeur éditée telle qu'elle est ENREGISTRÉE, pour un appelant sans page (une tâche, un
    outil de l'assistant). `field` : celui qu'a résolu `Surface.target`."""
    return _value_of(found, item, field if field in found.also_edits else '')


def _write_text(item, field_name: str, text: str) -> bool:
    """Écrit le texte édité dans le fichier du champ ; rend `False` si rien n'a changé.

    EN PLACE quand le fichier est à la card et à elle seule (`owns_file`, `is_shared_elsewhere` —
    les deux règles de `safe_delete_file`) : le chemin ne bouge pas, la ligne d'exécution du
    process qui l'a produit le désigne toujours, et son empreinte change — l'aval passe périmé.
    Écrit à côté puis remplacé (`os.replace`, même dossier : jamais à travers deux systèmes de
    fichiers), une coupure ne laisse pas un fichier à moitié écrit.
    Sinon (un fichier qu'elle ne fait que désigner, ou qu'une autre ligne désigne aussi) : jamais
    réécrit — un NOUVEAU fichier chez l'app de la card, que ses lignes d'exécution désignent
    désormais à la place de l'ancien, qui reste intact pour ses autres porteurs.
    Une partition fournie en MIDI ou MusicXML (`shown_as_abc`, 2026-11-10) n'est jamais réécrite :
    la page en montre la vue ABC, et la correction va dans un `.abc` que le champ désigne ensuite ;
    le fichier fourni reste où il est (défaire le geste rend sa vue, `card_history`)."""
    from django.core.files.base import ContentFile

    from wama.common.services import process_runs
    from wama.common.utils.queue_duplication import is_shared_elsewhere, owns_file
    from wama.common.utils.score_source import shown_as_abc
    field = getattr(item, field_name)
    old = field.name
    data = text.encode('utf-8')
    converted = shown_as_abc(old)
    if converted and text == _edited_text(field):
        return False
    if old and not converted and owns_file(item, old) and not is_shared_elsewhere(item, field_name, old):
        path = field.path
        try:
            with open(path, 'rb') as current:
                if current.read() == data:
                    return False
        except OSError:
            pass
        partial = path + '.part'
        with open(partial, 'wb') as out:
            out.write(data)
        os.replace(partial, path)
        return True
    name = os.path.basename(old) if old else f'{field_name}.md'
    field.save(f'{os.path.splitext(name)[0]}.abc' if converted else name, ContentFile(data), save=False)
    item.save(update_fields=[field_name])
    if old:
        process_runs.lines(item).filter(output_ref=old).update(output_ref=field.name)
    return True


def _text(value, limit: int = -1) -> str:
    """Le texte du fichier d'un champ — l'édité entier (`_value_of`), un rôle lu en lecture seule
    plafonné (`Surface.texts`, `MAX_TEXT_CHARS`) ; '' sans fichier ou illisible."""
    try:
        return _edited_text(value, limit)
    except ValueError:
        return ''


def _edited_text(value, limit: int = -1) -> str:
    """Le texte du fichier d'un champ, '' sans fichier. Une partition fournie illisible lève
    `ValueError` en disant pourquoi : la page l'affiche au lieu d'une partition vide."""
    if not getattr(value, 'name', ''):
        return ''
    from wama.common.services.light_inputs import read_path
    try:
        return _file_text(read_path(value.name), limit)
    except OSError:
        return ''


def _file_text(path: str, limit: int = -1, title: str = '') -> str:
    """Le texte d'un fichier tel que la page le lit : son contenu, ou la VUE ABC d'une partition
    MIDI ou MusicXML (`score_source`, `title` pour le fichier qui n'en écrit aucun)."""
    from wama.common.utils.score_source import abc_view, shown_as_abc
    if shown_as_abc(path):
        return abc_view(path, title)[:limit if limit >= 0 else None]
    with open(path, encoding='utf-8', errors='replace') as source:
        return source.read(limit)


def _document(value):
    """Un document JSON porté par un champ fichier (`detections_file`), lu tel quel — ou par un
    champ JSON (`segments_json`, 2026-10-21), rendu tel quel : la nature se DÉDUIT de la valeur."""
    if not value:
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        with open(value.path, encoding='utf-8') as source:
            return json.load(source)
    except (OSError, ValueError):
        return None


@login_required
@require_POST
def surface_save(request, app: str, key: str, pk: int):
    from django.db import transaction

    from wama.common.services import edit_authors, edit_lock
    from wama.common.utils.scoping import editable_or_404
    found = _surface_or_404(app, key)
    if found.read_only:
        return JsonResponse({'error': f"surface {found.id} : en lecture seule"}, status=405)
    item = editable_or_404(found.model_class(), request.user, trace='corrige', pk=pk)
    try:
        payload = json.loads(request.body or b'{}')
        value = found.clean(payload.get('value'))
        # Un champ des `also_edits` (la partition complète du composer) : seulement s'il existe
        # déjà — un fichier vide ne se crée pas d'ici, il est le résultat de son process.
        field = found.target(item, payload.get('field') or '')
        if field in found.also_edits and not getattr(getattr(item, field, None), 'name', ''):
            raise ValueError(f"« {field} » : rien à éditer, son process ne l'a pas encore écrit")
    except (ValueError, KeyError, TypeError) as error:
        return JsonResponse({'error': str(error)}, status=400)
    # « Terminer » (`Surface.finish`) : le même enregistrement, marqué fini.
    finished = bool(found.finish and payload.get('finished') is True)
    merged = {}

    def join(current):
        """Les deux écritures réunies, et l'état auquel cela vaut. La page dit d'où elle partait (`base_value`)."""
        from wama.common.services.edit_authors import field_names_of
        from wama.common.services.edit_merge import merge
        choices = payload.get('choices')
        return edit_lock.state_token(current), merge(payload['base_value'], value, current,
                                                     choices if isinstance(choices, dict) else None, field_names_of(item))
    # Réunies AVANT de tenir la card, sur l'état lu à l'instant ; refait sous le verrou s'il a encore bougé.
    current = _value_of(found, item, field)
    joined = (join(current) if 'base_value' in payload
              and edit_lock.stale_edit(request.user, item, payload.get('base'), current) else ('', {}))
    with transaction.atomic():
        locked = type(item).objects.select_for_update().get(pk=item.pk)
        conflict = edit_lock.stale_edit(request.user, locked, payload.get('base'),
                                        _value_of(found, locked, field), field)
        if conflict:
            # Un enregistrement de cette page a pu être écrit sans qu'elle l'apprenne : elle repart de lui.
            lost = payload.get('unanswered')
            lost = [str(one) for one in lost][:50] if isinstance(lost, list) else []
            written = lost and edit_authors.already_written(locked, field, request.user, lost)
            if written:
                return JsonResponse({**conflict, 'written': written[0], 'written_token': written[1]}, status=409)
            # Les deux se réunissent, ce qui se touche se MONTRE.
            if 'base_value' not in payload:
                return JsonResponse(conflict, status=409)
            told = joined[1] if joined[0] == conflict['token'] else join(_value_of(found, locked, field))[1]
            if 'conflicts' in told:
                return JsonResponse({**conflict, 'conflicts': told['conflicts']}, status=409)
            try:
                value = found.clean(told['value'])
            except (ValueError, KeyError, TypeError) as error:
                return JsonResponse({'error': str(error)}, status=400)
            merged = {'merged': True, 'by': conflict['by']}
        answer = write_edited(found, locked, field, value, request.user, finished=finished,
                              place=getattr(request, 'gesture_place', 'edit'), save=str(payload.get('save') or '')[:40])
        answer['mark'] = edit_authors.mark(locked)      # la page reconnaît son propre mouvement
    return JsonResponse({'ok': True, **answer, **merged})


@login_required
def surface_authors(request, app: str, key: str, pk: int):
    """QUI A ÉCRIT QUOI dans la valeur éditée (`edit_authors`, `WAMA_COLLABORATION §6.1`).
    GET (`field`, `visit=1` à l'ouverture de la page) : les personnes, leurs changements et leur place dans la
    valeur, à la même empreinte (`token`) que `data/`.
    POST `{action, ids?, field?}` — à qui peut corriger : `accept` (les changements `ids`),
    `reopen`, ou `put_back` (`id`) : le passage retrouve ce qu'il remplaçait, une correction de plus."""
    from django.db import transaction

    from wama.common.services import edit_authors, edit_lock
    from wama.common.utils.scoping import editable_or_404
    found = _surface_or_404(app, key)
    if found.read_only:
        raise Http404("cette page n'édite rien")
    if request.method == 'GET':
        item = _readable_or_404(found, request.user, pk)
        try:
            field = found.target(item, request.GET.get('field') or '')
            mark = edit_authors.mark(item)              # lue AVANT la valeur : jamais une marque neuve sur un état ancien
            item = type(item)._base_manager.get(pk=item.pk)
            value = _value_of(found, item, field)
        except ValueError as error:
            return JsonResponse({'error': str(error)}, status=400)
        since = edit_authors.visited(item, request.user, found.id) if request.GET.get('visit') else None
        return JsonResponse({**edit_authors.told(item, field, value, request.user, since,
                                                    removed=_can_edit(request.user, item)), 'field': field,
                             'token': edit_lock.state_token(value), 'mark': mark})
    if request.method != 'POST':
        return JsonResponse({'error': 'GET ou POST'}, status=405)
    item = editable_or_404(found.model_class(), request.user, trace='corrige', pk=pk)
    try:
        payload = json.loads(request.body or b'{}')
        action = payload.get('action')
        field = found.target(item, payload.get('field') or '')
        with transaction.atomic():
            locked = type(item).objects.select_for_update().get(pk=item.pk)
            value = _value_of(found, locked, field)
            if action in ('accept', 'reopen'):
                ids = payload.get('ids')
                if not ids or not isinstance(ids, list):
                    raise ValueError("ids : une liste est attendue")
                changed, missed = edit_authors.decide(locked, field, value, ids, request.user, accept=action == 'accept')
                return JsonResponse({'ok': True, 'changed': changed, 'missed': missed})
            if action != 'put_back':
                raise ValueError("geste inconnu")
            back, span = edit_authors.put_back(locked, field, value, str(payload.get('id') or ''))
            answer = write_edited(found, locked, field, found.clean(back), request.user, back=span,
                                  place=getattr(request, 'gesture_place', 'edit'))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return JsonResponse({'error': str(error)}, status=400)
    return JsonResponse({'ok': True, 'changed': 1, **answer})


def _history_text(value) -> str:
    """La valeur éditée telle que l'historique en range la DIFFÉRENCE : un texte tel quel, une donnée
    en JSON aux clés triées (la base ne garde pas l'ordre des clés : relue, elle doit se retrouver)."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)


def stepped_value(item, field: str, gestures: list, *, undo: bool):
    """L'état du champ `field` une fois DÉFAITS (`undo`) ou REFAITS les gestes `gestures` de la page
    d'édition, dans leur ordre, depuis l'état PRÉSENT (`card_history.step`). Rend `(surface, champ,
    valeur)` pour `write_edited` ; lève `EditRefused` en le disant quand l'état présent n'est pas celui
    que le geste attend — un process relancé a réécrit le champ : rien ne s'abîme."""
    from wama.common.services.card_history import patch_text
    from wama.common.utils.media_marks import EditRefused
    app, key = (gestures[0].get('surface') or ['', ''])[:2]
    found = find_surface(app, key)
    if found is None:
        raise EditRefused(f"La page qui a écrit « {field} » n'existe plus : rien ne s'y défait.")
    current = _value_of(found, item, field)
    text = _history_text(current)
    for gesture in gestures:
        text = patch_text(text, gesture.get('patch') or {}, undo=undo)
        if text is None:
            raise EditRefused(
                f"« {field} » a été réécrit depuis ce geste (un process relancé, une autre écriture) : "
                f"il ne se {'défait' if undo else 'rétablit'} plus sans abîmer ce qui a changé.")
    value = text if gestures[0].get('kind') == 'text' else json.loads(text)
    return found, field, found.clean(value)


def write_edited(found, item, field: str, value, user, *, finished: bool = False, record: bool = True,
                 place: str = 'edit', back: list = None, save: str = '') -> dict:
    """ÉCRIT la valeur éditée d'une page (`surface_save`), ou l'état qu'un pas de l'historique rend
    (`card_history.step`, `record=False`) — une seule écriture, donc les mêmes conséquences : fichier
    réécrit en place, version d'un champ de donnée, conséquences de l'app (`Surface.saved`), propositions
    réconciliées, process périmés. `record` : l'enregistrement est un GESTE de l'historique de la card
    (`edit:<champ>`, sa différence), et ses corrections se proposent ailleurs. `back` : les plages qu'un
    « remettre l'ancien » rend d'un bloc (`edit_authors.put_back`) ; `save` : le nom que la page donne à cet
    enregistrement (`edit_authors.already_written`). À appeler dans une
    transaction, la card verrouillée. Rend ce que la page relit."""
    from wama.common.services import card_history, edit_lock
    app = found.app
    edited = field
    item = type(item).objects.select_for_update().get(pk=item.pk)
    before = _value_of(found, item, field)
    if found.text_value:
        # L'état d'avant n'a plus de copie à part : le geste rangé ci-dessous porte la différence, et
        # défaire le rend (l'ancienne fenêtre « Versions » en gardait une, `REMOVAL_LEDGER`, 2026-12-13).
        changed = _write_text(item, edited, value)
    else:
        previous = getattr(item, edited, None)
        changed = value != (previous if previous is not None else {})
        setattr(item, edited, value)
        item.save(update_fields=[edited])
    if record and changed and card_history.ready():
        # Le GESTE de la page dans l'historique de la card (étape 3, 2026-12-10) : sa différence,
        # entre l'état d'avant et l'état RELU (une donnée relue de la base, un texte assaini).
        after = _value_of(found, item, field)
        told = _history_text(before), _history_text(after)
        patch = card_history.text_patch(*told)
        if patch['old'] != patch['new']:
            from wama.common.services.edit_authors import lays_back, sentence, field_names_of
            kind = 'text' if isinstance(after, str) else 'json'
            target = card_history.edit_target(field)
            card_history.record(item, target, {'gesture': 'write', 'surface': [app, found.key],
                                               'kind': kind, 'patch': patch, 'said': sentence(*told, kind, field_names_of(item)),
                                               'token': edit_lock.state_token(after), **({'save': save} if save else {}),
                                               **({'back': back} if back and lays_back(*told, back) else {})},
                                user=user, place=place)
            card_history.freeze_oldest(item, target)
    if found.saved is not None and field not in found.also_edits:
        # Les conséquences propres à l'app, sur la valeur ÉCRITE (`Surface.saved`) — celle du
        # champ principal : un champ des `also_edits` n'en déclare aucune.
        found.saved(item, value, user, finished)
    propagated = 0
    if found.proposes and field not in found.also_edits:
        from wama.common.services import process_runs, text_proposals
        process_runs.safely(text_proposals.reconcile, item, value, user)
        if changed and record:
            # Un pas de l'historique ne propose rien ailleurs : il défait, il ne corrige pas.
            propagated = process_runs.safely(_propagate_corrections, found, item, before, value,
                                             user) or 0
    stale = []
    if found.reruns:
        # La péremption suit le champ SURVEILLÉ — on la recalcule ici pour la dire à la page.
        try:
            from wama.common.services import process_runs
            from wama.common.services.process_pipeline import pipeline_of
            pipeline = pipeline_of(item)
            if pipeline is not None:
                # Un fichier d'ENTRÉE surveillé (la partition importée), réécrit en place, garde
                # son chemin : la photo du process ne voit rien changer (2026-11-10).
                rewritten = (changed and found.text_value
                             and field in pipeline.watched_of(pipeline.spec(found.reruns))
                             and process_runs.mark_stale(item, [found.reruns]))
                stale = sorted(({found.reruns} if rewritten else set()) | pipeline.refresh(item))
        except Exception:
            stale = []
    if changed or finished:             # « Terminer » refait les lignes de l'app sans que le texte ait bougé
        from wama.common.services import fork_follow
        fork_follow.changed(item)
    # L'empreinte est celle de l'état RELU : une app range parfois autrement ce qu'on lui a donné (« 1 » → « SPEAKER_01 »),
    # et la page se croirait en retard sur elle-même. Elle garde ce qu'elle a tapé, et sait d'où elle repart.
    kept = _value_of(found, item, field)
    return {'value': value, 'stale': stale, 'finished': finished,
            **({'kept': kept} if edit_lock.state_token(kept) != edit_lock.state_token(value) else {}),
            'token': edit_lock.state_token(kept), 'field': field, 'propagated': propagated,
            'history': card_history.counts(item)}


def _propagate_corrections(found, item, before, value, user) -> int:
    """Les mots que cet enregistrement a corrigés, PROPOSÉS là où ils reviennent : plus loin dans
    le texte et dans les autres cards du même lot (`text_proposals.propagate`, 2026-12-05 — décision
    de Fabien, idée du concile : une abréviation résolue une fois l'est pour tout le carnet). Un texte
    seulement ; rien n'est écrit, ce sont des propositions — et seulement sur les cards que `user`
    peut corriger (`scoping.can_edit`) : un collaborateur d'une seule card n'écrit rien sur les autres."""
    from wama.common.services import text_proposals
    from wama.common.utils.batch_common import batch_elements, batch_of
    from wama.common.utils.scoping import can_edit
    if not isinstance(before, str) or not isinstance(value, str):
        return 0
    fixes = text_proposals.corrections(before, value)
    if not fixes:
        return 0
    targets = [(item, value)]
    for other in batch_elements(batch_of(item), type(item)):
        if other.pk != item.pk and found.concerns(other) and can_edit(user, other):
            targets.append((other, _value_of(found, other)))
    return text_proposals.propagate(targets, fixes)
