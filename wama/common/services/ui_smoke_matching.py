"""Scénarios nocturnes `ui` — APPARIEMENT voix ↔ langue ↔ moteur, et médiathèque A′ + 3D.

Nés comme sondes de session (`sonde_double_sens*.py`, `sonde_3d.py`) les 12-13/09, versés ici
le 13/09 — une sonde qui reste dans un bloc-notes meurt avec la session ; le nocturne, lui, la
rejoue. Ce que ces gestes ont trouvé en une journée le justifie : le bloc d'appariement de
l'avatarizer était MORT (briques jamais chargées : `if (window.WamaModelCaps)` se taisait), une
voix clonée grisait « auto », et `three.core.js` manquait depuis trois semaines. Aucun test
Python ne peut voir ça : les briques s'exécutent SERVIES.

Module à part d'`ui_smoke.py` (5 300 lignes) ; il en réutilise les briques (compte de test,
verdict d'arrivée, témoins) et ne redéfinit rien.
"""
import os
from urllib.parse import urlparse

from django.conf import settings

from .ui_smoke import (BASE_URL, console_text, IGNORED_CONSOLE, _messages_a_l_ecran, _test_session_key,
                       _verdict_d_arrivee, _wav_silence, witness_glb)

# Les selects de modale (avatarizer) peuvent être hors écran : on pose `value` + `change` par
# JS, jamais `select_option` (qui exige la visibilité).
_JS_ETAT_MODELES = ("(mid) => Array.from(document.querySelectorAll('#' + mid + ' option'))"
                    ".filter(o => o.value).map(o => ({ v: o.value, disabled: o.disabled,"
                    " title: o.title || '', serveur: !!o.dataset.backendMissing }))")
_JS_OPTIONS = ("(id) => Array.from(document.querySelectorAll('#' + id + ' option'))"
               ".map(o => ({ v: o.value, hidden: o.hidden || o.disabled }))")
_JS_SET = ("([id, v]) => { const s = document.getElementById(id); if (!s) return null;"
           " s.value = v; s.dispatchEvent(new Event('change', {bubbles: true})); return s.value; }")


def _cookie(jeton):
    return [{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
             'domain': urlparse(BASE_URL).hostname, 'path': '/'}]


def _bilan(verdicts, unite='gestes'):
    echecs = [d for ok, d in verdicts if not ok]
    return (not echecs), (f'{len(verdicts) - len(echecs)}/{len(verdicts)} {unite}'
                          + (f' — ÉCHECS : {echecs}' if echecs else ''))


def _retirer(asset):
    """Fichier ET ligne — un `delete()` ORM ne retire pas le fichier (leçon du 02/09)."""
    try:
        chemin = asset.file.path
        type(asset).objects.filter(pk=asset.pk).delete()
        if os.path.isfile(chemin):
            os.remove(chemin)
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════════════════════════════
# VOIX ↔ LANGUE ↔ MOTEUR : le DOUBLE SENS
# ═══════════════════════════════════════════════════════════════════════════════════════

def check_voice_language_matching(app: str, url_path: str, ids: dict):
    """Le double sens voix/langue ↔ modèle sur la page SERVIE de `app`. (ok, detail).

    A. une langue qu'un moteur ne parle pas (ni natif ni repli) le GRISE avec une raison qui
       nomme « Langue », jamais ne le cache ; revenir en `fr` le réactive ;
    B. une voix clonée (`ua_`) grise les moteurs sans clonage — et JAMAIS « auto » (la
       contrainte est portée au tirage, décision Fabien 13/09) ; `default` réactive ;
    C. un moteur sans clonage MASQUE les voix clonées ;
    D. un moteur restreint le select de langue (`langFilter`).
    Une voix-témoin `ua_` est semée sur le compte de test (il n'en a pas) et retirée.
    Les deux apps ne servent pas la voix pareil (select serveur / modale WamaParams) : chacune
    DÉCLARE ses ids, le geste est le même.

    `ids['open_item']` (2026-09-24) : les selects vivent dans la modale ⚙ d'un ÉLÉMENT, générée
    à l'ouverture par le cycle commun (`WamaParams.settingsModal`) — ils n'existent pas au
    chargement. Le geste monte alors un élément témoin (fabrique déclarée, compte de test,
    retiré en sortie), ouvre son ⚙ par un vrai clic, et mesure DANS la modale ouverte. Avant le
    portage, l'avatarizer servait une modale STATIQUE cachée : le geste lisait ses selects sans
    l'ouvrir — il mesurait des champs que l'utilisateur ne voyait qu'après un clic.
    """
    from playwright.sync_api import sync_playwright
    from django.core.files.base import ContentFile
    from wama.common.services.nightly_tests import SkipScenario, get_test_user
    from wama.media_library.models import UserAsset

    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario('aucun compte de test disponible')
    M, V, L = ids['model'], ids['voice'], ids['language']
    temoin = UserAsset(user=get_test_user(), name='wama_temoin_voix_double_sens', asset_type='voice')
    temoin.file.save('wama_temoin_voix_double_sens.wav', ContentFile(_wav_silence()), save=True)
    # Élément témoin dont on ouvrira le ⚙ — créé HORS du contexte Playwright (ORM synchrone).
    element = ids['open_item'](get_test_user()) if ids.get('open_item') else None
    verdicts = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 1100})
                ctx.add_cookies(_cookie(jeton))
                page = ctx.new_page()
                erreurs = []
                page.on('console', lambda m: erreurs.append(console_text(m)) if m.type == 'error' else None)
                resp = page.goto(BASE_URL + url_path, wait_until='networkidle')
                v = _verdict_d_arrivee(page.url, _messages_a_l_ecran(page),
                                       resp.status if resp else None, url_path)
                if v is not None:
                    return v
                page.wait_for_timeout(1800)
                if element is not None:
                    # Le VRAI geste : clic sur le ⚙ de l'élément témoin, modale générée.
                    gear = f'.settings-btn[data-id="{element.pk}"]'
                    if not page.query_selector(gear):
                        return False, f'⚙ de l’élément témoin #{element.pk} absent de la file'
                    # Ouvrir, FERMER, rouvrir : la modale est détruite et recréée à chaque ouverture,
                    # et c'est sur la SECONDE instance qu'on mesure — le cas où des écouteurs d'une
                    # instance disparue viseraient les champs homonymes de la nouvelle.
                    for tour in (1, 2):
                        page.locator(gear).first.click(timeout=15000)
                        page.wait_for_selector('.modal.show', timeout=8000)
                        page.wait_for_timeout(1800)   # options du catalogue + capacités (asynchrones)
                        if tour == 1:
                            page.locator('.modal.show [data-bs-dismiss="modal"]').first.click()
                            page.wait_for_selector('.modal.show', state='detached', timeout=8000)
                            page.wait_for_timeout(500)
                if not page.evaluate("([m, v]) => !!document.getElementById(m) && !!document.getElementById(v)", [M, V]):
                    return False, f'selects {M}/{V} absents de la page'

                def etat():
                    return {m['v']: m for m in page.evaluate(_JS_ETAT_MODELES, M)}

                def set_(sid, val):
                    page.evaluate(_JS_SET, [sid, val])
                    page.wait_for_timeout(300)

                # A. langue → modèles
                set_(L, 'fr')
                libres = [k for k, m in etat().items() if not m['serveur'] and not m['disabled']]
                verdicts.append((bool(libres), f'A0 {len(libres)} moteur(s) actif(s) en fr'))
                meilleure, grises_max = None, []
                for lang in [o['v'] for o in page.evaluate(_JS_OPTIONS, L) if o['v'] and o['v'] != 'fr']:
                    set_(L, lang)
                    e = etat()
                    g = [k for k in libres if e[k]['disabled'] and 'Langue' in e[k]['title']]
                    if len(g) > len(grises_max):
                        meilleure, grises_max = lang, g
                verdicts.append((bool(grises_max), f'A1 langue {meilleure} grise {len(grises_max)} moteur(s) avec raison'))
                set_(L, 'fr')
                e = etat()
                verdicts.append((all(not e[k]['disabled'] for k in libres), 'A2 retour fr réactive'))
                # B. voix clonée → modèles (jamais « auto »)
                clonees = [o['v'] for o in page.evaluate(_JS_OPTIONS, V) if o['v'].startswith('ua_')]
                verdicts.append((bool(clonees), f'B0 voix clonée offerte : {clonees[:1]}'))
                if clonees:
                    set_(V, clonees[0])
                    e = etat()
                    g = [k for k in libres if e[k]['disabled']]
                    verdicts.append((bool(g), f'B1 voix {clonees[0]} grise {len(g)} moteur(s)'))
                    verdicts.append(('auto' not in g, 'B2 « auto » reste compatible'))
                    set_(V, 'default')
                    e = etat()
                    verdicts.append((all(not e[k]['disabled'] for k in libres), 'B3 retour default réactive'))
                # C/D. moteur sans clonage → voix clonées masquées, langues restreintes
                sans = [k for k in libres if 'bark' in k or 'kokoro' in k]
                if sans:
                    set_(M, sans[0])
                    page.wait_for_timeout(200)
                    voix = {o['v']: o for o in page.evaluate(_JS_OPTIONS, V)}
                    verdicts.append((all(voix[c]['hidden'] for c in clonees if c in voix),
                                     f'C {sans[0]} masque les voix clonées'))
                    masquees = [o['v'] for o in page.evaluate(_JS_OPTIONS, L) if o['hidden']]
                    verdicts.append((bool(masquees), f'D {sans[0]} masque {len(masquees)} langue(s)'))
                keep = [x for x in erreurs if not any(tok in x for tok in IGNORED_CONSOLE)]
                verdicts.append((not keep, f'console : {len(keep)} erreur(s) {keep[:1]}'))
            finally:
                browser.close()
    finally:
        _retirer(temoin)
        if element is not None:
            type(element).objects.filter(pk=element.pk).delete()
    return _bilan(verdicts)


def _avatarizer_pipeline_item(user):
    """Un job avatarizer PIPELINE en attente (texte à dire : les champs TTS de la modale ne
    s'affichent que pour lui, `show_if='text_content'`). Aucun fichier, rien ne démarre."""
    from wama.avatarizer.models import AvatarJob
    return AvatarJob.objects.create(user=user, mode='pipeline', status='PENDING',
                                    text_content='wama témoin appariement voix/langue')


def register_voice_language_scenarios():
    """Les deux apps TTS déclarent leurs ids ; le geste est commun."""
    from wama.common.services.nightly_tests import register
    for app, ids in (('synthesizer', {'model': 'tts_model', 'voice': 'voice_preset', 'language': 'language'}),
                     ('avatarizer', {'model': 'settingsTtsModel', 'voice': 'settingsVoicePreset',
                                     'language': 'settingsLanguage',
                                     # modale ⚙ GÉNÉRÉE à l'ouverture (cycle commun, 24/09)
                                     'open_item': _avatarizer_pipeline_item})):
        register(id=f'{app}.voice_language_matching', app=app, stage='ui',
                 description=f'{app} : voix ↔ langue ↔ moteur à DOUBLE SENS dans le navigateur '
                             '(grisé avec raison, jamais caché ; « auto » jamais grisé)',
                 run=lambda ctx, a=app, i=ids: check_voice_language_matching(a, f'/{a}/', i),
                 timeout_s=240)


# ═══════════════════════════════════════════════════════════════════════════════════════
# VOIX D'UN MORCEAU (composer) : « Chanson » grise les modèles qui ne CHANTENT pas
# ═══════════════════════════════════════════════════════════════════════════════════════

def check_vocals_matching():
    """La valeur « Chanson » du réglage Voix grise, au volet ET dans la modale ⚙, les modèles qui
    ne déclarent pas `supports_vocals` — avec la raison, jamais cachés, « auto » jamais grisé ;
    « Instrumental » ne grise rien (2026-10-05, `WamaInputMatch.capabilitySlot`). La modale porte
    aussi le prompt à deux faces avec son ✨ et le champ Paroles. (ok, detail).
    Un élément témoin du compte de test est créé hors du contexte Playwright, et retiré."""
    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario, get_test_user
    from wama.composer.models import ComposerGeneration
    from wama.composer.utils.vocals import singing_models

    jeton = _test_session_key('composer')
    if not jeton:
        raise SkipScenario('aucun compte de test disponible')
    chanteurs = set(singing_models('text-to-music'))
    if not chanteurs:
        raise SkipScenario('aucun modèle ne déclare supports_vocals au catalogue')
    # Prompt VIDE : l'enrichissement à l'ingestion ne part pas (`prompt_ingest._on_created`) —
    # le témoin ne réveille aucun LLM, et sa modale montre le prompt de l'utilisateur (✨ offert).
    element = ComposerGeneration.objects.create(user=get_test_user(), prompt='',
                                                model='composer:musicgen-small')
    verdicts = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 1100})
                ctx.add_cookies(_cookie(jeton))
                page = ctx.new_page()
                erreurs = []
                page.on('console', lambda m: erreurs.append(console_text(m)) if m.type == 'error' else None)
                resp = page.goto(BASE_URL + '/composer/', wait_until='networkidle')
                v = _verdict_d_arrivee(page.url, _messages_a_l_ecran(page),
                                       resp.status if resp else None, '/composer/')
                if v is not None:
                    return v
                page.wait_for_timeout(1800)

                def mesurer(model_id, vocals_id, etape):
                    page.evaluate(_JS_SET, [vocals_id, 'song'])
                    page.wait_for_timeout(500)
                    e = {m['v']: m for m in page.evaluate(_JS_ETAT_MODELES, model_id)}
                    voix = [k for k, m in e.items() if m['disabled'] and 'Voix' in m['title']]
                    autos = [k for k in e if k.startswith('auto')]
                    verdicts.append((bool(voix) and not (set(voix) & chanteurs),
                                     f'{etape} « Chanson » grise {len(voix)} non-chanteur(s), '
                                     f'aucun chanteur'))
                    verdicts.append((not (set(voix) & set(autos)), f'{etape} « auto » jamais grisé'))
                    page.evaluate(_JS_SET, [vocals_id, 'instrumental'])
                    page.wait_for_timeout(400)
                    e = {m['v']: m for m in page.evaluate(_JS_ETAT_MODELES, model_id)}
                    verdicts.append((not [k for k, m in e.items() if 'Voix' in m['title']],
                                     f'{etape} « Instrumental » ne grise rien'))

                if not page.query_selector('#vocalsSelect'):
                    return False, 'réglage Voix (#vocalsSelect) absent du volet'
                mesurer('modelSelect', 'vocalsSelect', 'Volet :')
                gear = f'.settings-btn[data-id="{element.pk}"]'
                if not page.query_selector(gear):
                    return False, f'⚙ de l’élément témoin #{element.pk} absent de la file'
                for tour in (1, 2):          # la SECONDE modale (recréée) est celle qu'on mesure
                    page.locator(gear).first.click(timeout=15000)
                    page.wait_for_selector('.modal.show', timeout=8000)
                    page.wait_for_timeout(1800)
                    if tour == 1:
                        page.locator('.modal.show [data-bs-dismiss="modal"]').first.click()
                        page.wait_for_selector('.modal.show', state='detached', timeout=8000)
                        page.wait_for_timeout(500)
                verdicts.append((bool(page.query_selector('.modal.show #settingsLyrics')),
                                 'Modale : champ Paroles présent'))
                bar = page.evaluate("() => { const b = document.querySelector("
                                    "'.modal.show .wama-prompt-enrich'); return b ? b.textContent : ''; }")
                verdicts.append(('Traduire et enrichir' in bar, 'Modale : ✨ de la brique sous le prompt'))
                mesurer('settingsModel', 'settingsVocals', 'Modale :')
                keep = [x for x in erreurs if not any(tok in x for tok in IGNORED_CONSOLE)]
                verdicts.append((not keep, f'console : {len(keep)} erreur(s) {keep[:1]}'))
            finally:
                browser.close()
    finally:
        ComposerGeneration.objects.filter(pk=element.pk).delete()
    return _bilan(verdicts)


def _witness_png() -> bytes:
    import io
    from PIL import Image
    held = io.BytesIO()
    Image.new('RGB', (64, 48), 'navy').save(held, 'PNG')
    return held.getvalue()


def check_imager_enrich_trigger():
    """Le ✨ « Traduire et enrichir » de l'imager est celui de la BRIQUE (2026-10-05) : présent
    sous le prompt des deux cards (image, vidéo), et plus aucun bouton écrit dans l'app. Une vidéo
    qui part d'une image JOINTE ne s'enrichit pas ici (2027-01-01) : rien ne part, et c'est dit — la
    même consigne sans image part, elle (réponse simulée, aucun modèle appelé). (ok, detail)."""
    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario

    jeton = _test_session_key('imager')
    if not jeton:
        raise SkipScenario('aucun compte de test disponible')
    verdicts = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            ctx = browser.new_context(viewport={'width': 1500, 'height': 1100})
            ctx.add_cookies(_cookie(jeton))
            page = ctx.new_page()
            erreurs = []
            page.on('console', lambda m: erreurs.append(console_text(m)) if m.type == 'error' else None)
            resp = page.goto(BASE_URL + '/imager/', wait_until='networkidle')
            v = _verdict_d_arrivee(page.url, _messages_a_l_ecran(page),
                                   resp.status if resp else None, '/imager/')
            if v is not None:
                return v
            page.wait_for_timeout(1500)
            for prompt_id in ('imgPrompt', 'vidPrompt'):
                bar = page.evaluate(
                    "(id) => { const f = document.getElementById(id); if (!f) return null;"
                    " let n = f.nextElementSibling; while (n && !n.classList.contains('wama-prompt-enrich'))"
                    " n = n.nextElementSibling; return n ? n.textContent : ''; }", prompt_id)
                verdicts.append((bool(bar) and 'Traduire et enrichir' in bar,
                                 f'{prompt_id} : ✨ de la brique sous le prompt'))
            verdicts.append((not page.query_selector('.enhance-prompt-btn'),
                             'aucun bouton ✨ écrit dans l’app'))
            sent = []                                # ce que la page demande d'enrichir
            page.route('**/common/api/enrich-prompt/', lambda route: (
                sent.append(1), route.fulfill(status=200, content_type='application/json',
                                              body='{"enhanced": "the band plays"}')))
            click = ("(id) => { let n = document.getElementById(id).nextElementSibling;"
                     " while (n && !n.classList.contains('wama-prompt-enrich')) n = n.nextElementSibling;"
                     " n.querySelector('[data-act=\"redo\"]').click(); }")
            page.evaluate("() => { const f = document.getElementById('vidPrompt'); f.value = 'animate this image';"
                          " f.dispatchEvent(new Event('input', {bubbles: true})); }")
            # Le champ que la card REND (`input_card.js` : la référence si elle existe, sinon le port).
            port = '#vidRefInput' if page.query_selector('#vidRefInput') else '#vidFileInput'
            page.set_input_files(port, {'name': 'temoin.png', 'mimeType': 'image/png',
                                                  'buffer': _witness_png()})
            page.evaluate(click, 'vidPrompt')
            page.wait_for_timeout(800)
            said = page.evaluate("() => document.body.innerText.includes('Votre image n’est pas encore lue')")
            verdicts.append((said and not sent, 'vidéo, image jointe : rien d’inventé, et c’est dit'))
            page.evaluate("(port) => { const f = document.querySelector(port); f.value = '';"
                          " f.dispatchEvent(new Event('change', {bubbles: true})); }", port)
            page.evaluate(click, 'vidPrompt')
            page.wait_for_timeout(800)
            verdicts.append((len(sent) == 1, 'vidéo sans image : la consigne s’enrichit'))
            keep = [x for x in erreurs if not any(tok in x for tok in IGNORED_CONSOLE)]
            verdicts.append((not keep, f'console : {len(keep)} erreur(s) {keep[:1]}'))
        finally:
            browser.close()
    return _bilan(verdicts)


def check_imager_style_menu():
    """Le réglage « Style » d'une consigne (2026-12-25) : « Aucun » par défaut au volet des deux
    domaines, les styles de WAMA proposés avec leur description, et le style choisi dans la ⚙ d'une
    card est gardé, relu et nommé sur elle. Aucune génération n'est lancée. (ok, detail)."""
    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario, get_test_user
    from wama.common.utils.prompt_skills import file_skill_names, is_style, load_style
    from wama.imager.models import ImageGeneration

    token = _test_session_key('imager')
    if not token:
        raise SkipScenario('aucun compte de test disponible')
    style = load_style(next(n for n in file_skill_names() if is_style(n)))
    # Née sans consigne (l'enrichissement à l'ingestion ne part pas), puis munie d'une consigne sans
    # signal : la ⚙ de l'imager refuse d'enregistrer une génération qui n'en a pas.
    element = ImageGeneration.objects.create(user=get_test_user(), prompt='', status='PENDING')
    ImageGeneration.objects.filter(pk=element.pk).update(prompt='witness')
    menu = ("id => { const s = document.getElementById(id); return s && {value: s.value, "
            "options: [...s.options].map(o => [o.value, o.text, o.title])}; }")
    verdicts = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 1100})
                ctx.add_cookies(_cookie(token))
                page = ctx.new_page()
                errors = []
                # Un fichier média absent est celui d'une AUTRE card de la file : pas de ce geste.
                page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error'
                        and '/media/' not in (m.location or {}).get('url', '') else None)
                resp = page.goto(BASE_URL + '/imager/', wait_until='networkidle')
                v = _verdict_d_arrivee(page.url, _messages_a_l_ecran(page),
                                       resp.status if resp else None, '/imager/')
                if v is not None:
                    return v
                page.wait_for_timeout(1500)
                for select in ('style', 'panel_video_style'):
                    shown = page.evaluate(menu, select) or {'value': None, 'options': []}
                    verdicts.append((shown['value'] == '' and shown['options'][:1] == [['', 'Aucun', '']],
                                     f'{select} : « Aucun » par défaut'))
                    verdicts.append(([style['name'], style['label'], style['line']] in shown['options'],
                                     f'{select} : « {style["label"]} » proposé, décrit au survol'))

                def open_gear():
                    page.locator(f'.settings-btn[data-id="{element.pk}"]').first.click(timeout=15000)
                    page.wait_for_selector('.modal.show #settings_style', state='attached', timeout=8000)
                    page.wait_for_timeout(1500)
                    # Le style est un réglage de l'étape « Préparation de la consigne » : sa section
                    # est repliée à l'ouverture, on la déplie comme le ferait l'utilisateur.
                    page.locator('.modal.show details.wama-proc-section:not([open]):has(#settings_style)'
                                 ' > summary').click(timeout=5000)
                open_gear()
                page.select_option('.modal.show #settings_style', style['name'])
                with page.expect_response(lambda r: r.request.method == 'POST'
                                          and f'/{element.pk}/' in r.url, timeout=15000):
                    page.locator('.modal.show .save-settings-btn').first.click()
                page.wait_for_timeout(1500)
                page.reload(wait_until='networkidle')
                page.wait_for_timeout(1200)
                card = page.locator(f'.imager-card[data-id="{element.pk}"]').first.text_content()
                verdicts.append((style['label'] in card, 'la card nomme son style'))
                open_gear()
                verdicts.append((page.evaluate(menu, 'settings_style')['value'] == style['name'],
                                 '⚙ rouverte : le style tenu est sélectionné'))
                keep = [x for x in errors if not any(tok in x for tok in IGNORED_CONSOLE)]
                verdicts.append((not keep, f'console : {len(keep)} erreur(s) {keep[:1]}'))
            finally:
                browser.close()
        element.refresh_from_db()      # la base ne se lit pas pendant la session Playwright
        verdicts.append((element.style == style['name'], f'gardé en base ({element.style!r})'))
    finally:
        ImageGeneration.objects.filter(pk=element.pk).delete()
    return _bilan(verdicts)


def register_vocals_scenarios():
    from wama.common.services.nightly_tests import register
    register(id='composer.vocals_matching', app='composer', stage='ui',
             description='composer : « Chanson » grise les non-chanteurs (volet + modale ⚙), '
                         '« auto » jamais ; Paroles et ✨ dans la modale',
             run=lambda ctx: check_vocals_matching(), timeout_s=240)
    register(id='imager.prompt_enrich_trigger', app='imager', stage='ui',
             description='imager : le ✨ du prompt est celui de la brique WamaPromptEnrich',
             run=lambda ctx: check_imager_enrich_trigger(), timeout_s=180)
    register(id='imager.style_menu', app='imager', stage='ui',
             description='imager : le réglage « Style » propose les styles, « Aucun » par défaut ; '
                         'choisi dans la ⚙, il est gardé et nommé sur la card',
             run=lambda ctx: check_imager_style_menu(), timeout_s=180)


def check_voice_library_pick(app: str, url_path: str, ids: dict):
    """Un champ de VOIX ouvre la fenêtre commune de la médiathèque : AJOUTER (fichier nommé, puis
    micro) et CHOISIR, sans quitter l'app (2026-09-30). (ok, detail).

    Né d'une sonde de session le jour même. Ce qu'il garde : le bouton est posé par `WamaParams`
    sur tout champ `options_source: 'voices'` (aucun code d'app) ; la fenêtre n'offre que la
    nature Voix ; la card d'ajout y est celle de la page médiathèque ; « Enregistrer » produit un
    webm que le serveur range en WAV (`Nature.to_pivot`) ; la voix ajoutée devient la valeur du
    champ (`ua_<id>`). Le micro est le périphérique SIMULÉ de Chromium. Tout ce qui est créé l'est
    sous le compte de test, et retiré.
    """
    import tempfile

    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario, get_test_user
    from wama.media_library.models import UserAsset

    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario('aucun compte de test disponible')
    user = get_test_user()
    before = set(UserAsset.objects.filter(user=user, asset_type='voice').values_list('pk', flat=True))
    element = ids['open_item'](user) if ids.get('open_item') else None
    voice = ids['voice']
    wav = os.path.join(tempfile.gettempdir(), 'wama_probe_voice.wav')
    with open(wav, 'wb') as fh:
        fh.write(_wav_silence(1.0, 16000))
    verdicts = []
    choose_ready = "() => !document.getElementById('mp-choose').disabled"

    def open_window(page):
        page.click(f'[data-library-pick="{voice}"]')
        page.wait_for_selector('#wama-mediapicker-modal.show', timeout=10000)
        page.wait_for_selector('#mp-tabs [data-mp-tab]', timeout=10000)
        page.click('#mp-add-toggle')
        page.wait_for_selector('#mp-add [data-library-add="mp"]', timeout=5000)

    def confirm_proposal(page):
        """La voix est d'abord ÉCOUTÉE (langue, genre proposés) : on attend la proposition, puis
        on valide « Ajouter » — le geste réel (2026-09-30)."""
        page.wait_for_selector('#mp-add [data-library-pending]:not([hidden])', timeout=15000)
        page.wait_for_function("() => { const b = document.querySelector('#mp-add [data-library-confirm]');"
                               " return b && !b.disabled; }", timeout=90000)
        said = page.inner_text('#mp-add [data-library-pending-text]')
        page.click('#mp-add [data-library-confirm]')
        return said

    def choose(page):
        page.click('#mp-choose')
        page.wait_for_selector('#wama-mediapicker-modal', state='hidden', timeout=5000)
        return page.eval_on_selector(f'#{voice}', 's => [s.value, s.options[s.selectedIndex].text]')

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--use-fake-ui-for-media-stream',
                                              '--use-fake-device-for-media-stream'])
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 1100},
                                          permissions=['microphone'])
                ctx.add_cookies(_cookie(jeton))
                page = ctx.new_page()
                errors = []
                page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
                resp = page.goto(BASE_URL + url_path, wait_until='networkidle')
                v = _verdict_d_arrivee(page.url, _messages_a_l_ecran(page),
                                       resp.status if resp else None, url_path)
                if v is not None:
                    return v
                if element is not None:
                    gear = f'.settings-btn[data-id="{element.pk}"]'
                    page.locator(gear).first.click(timeout=15000)
                    page.wait_for_selector('.modal.show', timeout=8000)
                    page.wait_for_timeout(1500)
                verdicts.append((page.locator(f'[data-library-pick="{voice}"]').count() == 1,
                                 'bouton médiathèque posé sur le champ voix'))
                if not verdicts[-1][0]:
                    return _bilan(verdicts)
                open_window(page)
                tabs = page.eval_on_selector_all('#mp-tabs [data-mp-tab]', 'els => els.map(e => e.dataset.mpTab)')
                verdicts.append((tabs == ['voice'], f'fenêtre limitée à la nature Voix ({tabs})'))
                verdicts.append((page.is_visible('#mp-add [data-library-record]'),
                                 '« Enregistrer » offert (voix déclarée recordable)'))
                # 1. un FICHIER nommé, dont on DIT la langue (`Attr.on_add`)
                page.fill('#mp-add [data-library-name]', 'wama_probe_named_voice')
                verdicts.append((page.locator('#mp-add [data-attr="language"]').count() == 1,
                                 'la langue de la voix est demandée à l’ajout'))
                page.select_option('#mp-add [data-attr="language"]', 'fr')
                page.set_input_files('#mpFileInput', wav)
                said = confirm_proposal(page)
                verdicts.append(('Écoute' not in said, f'proposition affichée : « {said[:80]} »'))
                page.wait_for_function(choose_ready, timeout=20000)
                value, label = choose(page)
                verdicts.append((value.startswith('ua_') and label.endswith('wama_probe_named_voice'),
                                 f'fichier ajouté puis choisi : {value} « {label} »'))
                # 2. le MICRO
                open_window(page)
                page.fill('#mp-add [data-library-name]', 'wama_probe_recorded_voice')
                page.click('#mp-add [data-library-record-btn]')
                page.wait_for_timeout(2500)
                page.click('#mp-add [data-library-record-btn]')
                confirm_proposal(page)
                page.wait_for_function(choose_ready, timeout=30000)
                value, label = choose(page)
                verdicts.append((value.startswith('ua_') and label.endswith('wama_probe_recorded_voice'),
                                 f'enregistrement ajouté puis choisi : {value}'))
                keep = [x for x in errors if not any(tok in x for tok in IGNORED_CONSOLE)]
                verdicts.append((not keep, f'console : {len(keep)} erreur(s) {keep[:1]}'))
            finally:
                browser.close()
        recorded = UserAsset.objects.filter(user=user, name='wama_probe_recorded_voice').first()
        verdicts.append((recorded is not None and recorded.file.name.endswith('.wav'),
                         f'enregistrement rangé en WAV ({recorded and recorded.file.name})'))
        named = UserAsset.objects.filter(user=user, name='wama_probe_named_voice').first()
        verdicts.append((named is not None and (named.attributes or {}).get('language') == 'fr',
                         f'langue dite à l’ajout enregistrée ({named and named.attributes})'))
    finally:
        for asset in UserAsset.objects.filter(user=user, asset_type='voice').exclude(pk__in=before):
            _retirer(asset)
        if element is not None:
            type(element).objects.filter(pk=element.pk).delete()
    return _bilan(verdicts)


def check_share_consent(nature: str = 'voice'):
    """Partager un asset qui porte une PERSONNE demande le consentement ; le retrait n'en demande
    pas ; les deux sont tracés (`common.ShareConsent`) — 2026-09-30, décision de Fabien. (ok, detail).

    Le geste RÉEL : la modale commune de partage (`WamaShare`) ouverte sur un asset témoin de la
    page médiathèque. Sans case cochée, rien ne doit changer ; cochée, le partage s'applique ;
    revenir au privé se fait sans condition.
    """
    from django.core.files.base import ContentFile
    from playwright.sync_api import sync_playwright
    from wama.common.models import ShareConsent
    from wama.common.services.nightly_tests import SkipScenario, get_test_user
    from wama.media_library.models import UserAsset

    jeton = _test_session_key('media_library')
    if not jeton:
        raise SkipScenario('aucun compte de test disponible')
    asset = UserAsset(user=get_test_user(), name='wama_probe_consent', asset_type=nature)
    asset.file.save('wama_probe_consent.wav', ContentFile(_wav_silence()), save=True)
    trace = ShareConsent.objects.filter(object_type='media_library.UserAsset', object_id=asset.pk)
    modal = '.wama-share-modal'
    verdicts = []

    # Lue DEPUIS LE NAVIGATEUR, par la route du partage (2026-10-07) : une lecture en base pendant
    # que Playwright tourne lève `SynchronousOnlyOperation` — ce geste était rouge chaque nuit
    # (rapports du 05 et du 06/10) pour cette seule raison. Les traces se comptent après.
    state_url = f'/common/api/partage/media_library/element/{asset.pk}/'

    def visibility(page):
        return page.evaluate(
            "(u) => fetch(u, {credentials: 'same-origin'}).then(r => r.json())"
            ".then(d => d.etat.visibility)", state_url)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context()
                ctx.add_cookies(_cookie(jeton))
                page = ctx.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(BASE_URL + f'/media-library/?tab={nature}', wait_until='networkidle')

                def open_share():
                    page.evaluate("([pk, n]) => WamaShare.ouvrir('media_library', pk, n, 'element')",
                                  [asset.pk, asset.name])
                    page.wait_for_selector(f'{modal}.show', timeout=8000)
                    page.wait_for_timeout(400)

                open_share()
                verdicts.append((page.locator(f'{modal} [data-consent]').is_hidden(),
                                 'consentement caché tant que la portée est « Privé »'))
                page.check(f'{modal} input[name="wama-share-portee"][value="public"]')
                verdicts.append((page.is_visible(f'{modal} [data-consent]'),
                                 'consentement montré pour « Public »'))
                page.click(f'{modal} .wama-share-ok')
                page.wait_for_timeout(800)
                verdicts.append((visibility(page) == 'private',
                                 'sans validation : rien n’est partagé'))
                page.check(f'{modal} [data-consent-check]')
                page.click(f'{modal} .wama-share-ok')
                page.wait_for_selector(modal, state='hidden', timeout=8000)
                verdicts.append((visibility(page) == 'public', 'validé : partagé'))
                page.wait_for_timeout(600)
                open_share()
                page.check(f'{modal} input[name="wama-share-portee"][value="private"]')
                page.click(f'{modal} .wama-share-ok')
                page.wait_for_selector(modal, state='hidden', timeout=8000)
                verdicts.append((visibility(page) == 'private', 'retrait sans condition'))
                verdicts.append((not errors, f'erreurs JS : {errors[:1]}'))
            finally:
                browser.close()
        kinds = ['retrait' if not t.statement else 'consentement'
                 for t in trace.order_by('created_at')]
        verdicts.append((kinds == ['consentement', 'retrait'],
                         f'tracés : le consentement validé puis le retrait ({kinds})'))
    finally:
        trace.delete()
        _retirer(asset)
    return _bilan(verdicts)


def mark_used(person, *objects) -> None:
    """`person` SE SERT de chaque élément (un téléchargement, écrit par la brique du journal des faits,
    `run_outcome.record`) : c'est ce qui fait DEMANDER son accord avant de le lui reprendre
    (2026-12-24, `share_removal.used_by`) ; sans usage, le partage se retire aussitôt."""
    from wama.common.services import run_outcome
    for obj in objects:
        run_outcome.record(obj._meta.app_label, obj, 'telecharge', user=person)


def drop_usage(person, *objects) -> None:
    """Au ménage : les usages que `mark_used` a écrits pour `person` sur ces éléments."""
    from wama.common.models import RunOutcome
    for obj in objects:
        RunOutcome.objects.filter(user=person, object_type=type(obj).__name__,
                                  object_id=obj.pk).delete()


def _drop_request_notices(obj) -> None:
    """Au ménage d'un scénario de partage : les notifications que ses demandes ont envoyées — aux
    comptes de test, ET aux ADMINISTRATEURS réels appelés à arbitrer —, retrouvées par l'adresse de la
    page de chaque demande (`request_page_url`), avant que les lignes ne partent ; et celles du
    retrait qui parlent de l'élément (`object_type`/`object_id`, convention de `notify_in_app`)."""
    from wama.common.models import Notification, ObjectGrant
    from wama.common.services.access_requests import request_page_url
    urls = [request_page_url(g) for g in ObjectGrant.objects.filter(object_type=obj._meta.label,
                                                                     object_id=obj.pk)]
    Notification.objects.filter(url__in=[u for u in urls if u]).delete()
    Notification.objects.filter(kind__startswith='removal_', object_type=type(obj).__name__,
                                object_id=str(obj.pk)).delete()


def check_relinquish_shared_card():
    """SE DESSAISIR d'une card partagée (2026-12-23, marche M1 de `WAMA_COLLABORATION §4.8`).
    (ok, detail)

    Le geste RÉEL, à deux comptes de test déclarés : le propriétaire clique 🗑 sur une card qu'il a
    partagée — elle quitte SA file, la page dit qu'il s'en dessaisit, rien n'est retiré ; celui
    qui l'a reçue ouvre la proposition (la page de la notification) et clique « Accepter » — la
    card est à lui. Contre-épreuve : une card NON partagée du même propriétaire part vraiment.
    """
    from playwright.sync_api import sync_playwright
    from wama.common.models import ObjectGrant
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user, get_test_user
    from wama.common.services.sharing import share_with_person
    from wama.converter.models import ConversionBatch, ConversionJob

    from .ui_smoke import DEL_SEL, PAGE_ROOT_JS, _in_plain_thread, accept_dialogs, open_session

    owner, heir = get_test_user(), get_test_dev_user()
    if owner is None or heir is None or owner.pk == heir.pk:
        raise SkipScenario('il faut deux comptes de test distincts')
    cards = []
    for name in ('wama_probe_relinquish.png', 'wama_probe_plain.png'):
        lot = ConversionBatch.objects.create(user=owner, total=1)
        cards.append(ConversionJob.objects.create(user=owner, batch=lot, input_filename=name))
    shared, plain = cards
    share_with_person(owner, shared, ConversionJob, heir, 'read', surface='converter')
    sessions = [open_session(owner), open_session(heir)]
    verdicts = []

    def offer_of(card):
        """L'offre de reprise posée sur le lot de la card — None si la card est partie."""
        job = ConversionJob.objects.filter(pk=card.pk).select_related('batch').first()
        if job is None or job.batch is None:
            return None
        return ObjectGrant.objects.filter(object_type=job.batch._meta.label, object_id=job.batch.pk,
                                          level=ObjectGrant.LEVEL_OWN, beneficiary=heir).first()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 1000})
                ctx.add_cookies(_cookie(sessions[0].session_key))
                page = ctx.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                accept_dialogs(page, delete_files=False)
                # Pas `networkidle` : la file interroge sa progression sans fin.
                page.goto(BASE_URL + '/converter/', wait_until='domcontentloaded')
                page.wait_for_selector(f'.wama-card[data-id="{plain.pk}"]', state='attached',
                                       timeout=30000)
                for card in (shared, plain):
                    gone = '!' + PAGE_ROOT_JS + f""".querySelector('.wama-card[data-id="{card.pk}"]')"""
                    page.locator(f'.wama-card[data-id="{card.pk}"] :is({DEL_SEL})').first.click(
                        timeout=15000)
                    page.wait_for_function(f'() => {gone}', timeout=30000)
                    if card is shared:     # le toast se lit avant qu'il ne s'efface
                        toast = page.locator('.wama-toast').all_inner_texts()
                        verdicts.append((any('dessaisi' in t for t in toast),
                                         f'la page dit le dessaisissement ({toast[:1]})'))
                verdicts.append((not errors, f'erreurs JS (propriétaire) : {errors[:1]}'))
                offer = _in_plain_thread(offer_of, shared)
                verdicts.append((offer is not None and offer.state == ObjectGrant.STATE_OFFERED,
                                 'la reprise est proposée à qui l’a reçue'))
                if offer is not None:
                    heir_ctx = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    heir_ctx.add_cookies(_cookie(sessions[1].session_key))
                    heir_page = heir_ctx.new_page()
                    heir_page.on('pageerror', lambda e: errors.append(str(e)))
                    heir_page.goto(BASE_URL + f'/common/requests/{offer.pk}/',
                                   wait_until='domcontentloaded')
                    with heir_page.expect_navigation(timeout=15000):
                        heir_page.click('[data-request-answer="1"]')
                    verdicts.append((not errors, f'erreurs JS (héritier) : {errors[:1]}'))
            finally:
                browser.close()
        kept = _in_plain_thread(lambda: ConversionJob.objects.filter(pk=shared.pk)
                                .values_list('user_id', flat=True).first())
        verdicts.append((kept == heir.pk, f'acceptée : la card est à l’héritier ({kept})'))
        left = _in_plain_thread(lambda: ConversionJob.objects.filter(pk=plain.pk).exists())
        verdicts.append((not left, 'contre-épreuve : une card non partagée part vraiment'))
    finally:
        def cleanup():
            # Les témoins du geste, et leurs lignes de partage — celles de CES deux objets seuls.
            for card in cards:
                job = ConversionJob.objects.filter(pk=card.pk).first()
                lot = job.batch if job is not None else None
                for obj in (job, lot):
                    if obj is not None:
                        _drop_request_notices(obj)
                        ObjectGrant.objects.filter(object_type=obj._meta.label,
                                                   object_id=obj.pk).delete()
                        type(obj).objects.filter(pk=obj.pk).delete()
            for s in sessions:
                s.delete()
        _in_plain_thread(cleanup)
    return _bilan(verdicts)


def check_remove_shared_for_all():
    """SUPPRIMER POUR TOUS une card partagée (2026-12-23, marche M2 de `WAMA_COLLABORATION §4.8`).
    (ok, detail)

    Le geste RÉEL, à deux comptes de test déclarés : le propriétaire clique « Supprimer pour tous… »
    sur la page « Partages », confirme — la tuile part, la page dit que la demande est envoyée, rien
    n'est encore retiré ; celui qui l'a reçue ouvre la demande et clique « Accepter » — chaque
    partage a consenti, la card est supprimée. Contre-épreuve : une seconde card, dont la demande est
    REFUSÉE par qui l'a reçue, reste (elle passe à un administrateur)."""
    from playwright.sync_api import sync_playwright
    from wama.common.models import ObjectGrant
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user, get_test_user
    from wama.common.services.sharing import share_with_person
    from wama.converter.models import ConversionBatch, ConversionJob

    from .ui_smoke import _in_plain_thread, accept_dialogs, open_session

    owner, heir = get_test_user(), get_test_dev_user()
    if owner is None or heir is None or owner.pk == heir.pk:
        raise SkipScenario('il faut deux comptes de test distincts')
    cards = []
    for name in ('wama_probe_remove_all.png', 'wama_probe_remove_kept.png'):
        lot = ConversionBatch.objects.create(user=owner, total=1)
        job = ConversionJob.objects.create(user=owner, batch=lot, input_filename=name)
        share_with_person(owner, job, ConversionJob, heir, 'read', surface='converter')
        # Qui l'a reçue s'en est SERVIE : son accord est demandé (2026-12-24, `share_removal.used_by`).
        mark_used(heir, job)
        cards.append(job)
    sessions = [open_session(owner), open_session(heir)]
    verdicts = []

    def request_of(card):
        """La demande de retrait posée sur l'entrée de la card (son lot, ou elle) — None sinon."""
        job = ConversionJob.objects.filter(pk=card.pk).select_related('batch').first()
        if job is None:
            return None
        entries = [o for o in (job.batch, job) if o is not None]
        for o in entries:
            row = ObjectGrant.objects.filter(object_type=o._meta.label, object_id=o.pk,
                                             level=ObjectGrant.LEVEL_REMOVE, beneficiary=heir).first()
            if row is not None:
                return row
        return None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 1000})
                ctx.add_cookies(_cookie(sessions[0].session_key))
                page = ctx.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                accept_dialogs(page, delete_files=False)
                page.goto(BASE_URL + '/common/shares/', wait_until='domcontentloaded')
                for card in cards:
                    lot_pk = card.batch_id
                    button = (f'[data-remove-for-all][data-surface="converter"]'
                              f':is([data-nature="lot"][data-pk="{lot_pk}"],'
                              f'[data-nature="element"][data-pk="{card.pk}"])')
                    page.wait_for_selector(button, state='attached', timeout=30000)
                    page.locator(button).first.click(timeout=15000)
                    page.wait_for_selector(button, state='detached', timeout=30000)
                    if card is cards[0]:   # le toast se lit avant qu'il ne s'efface
                        toast = page.locator('.wama-toast').all_inner_texts()
                        verdicts.append((any('Demande de retrait' in t for t in toast),
                                         f'la page dit la demande ({toast[:1]})'))
                verdicts.append((not errors, f'erreurs JS (propriétaire) : {errors[:1]}'))
                rows = [_in_plain_thread(request_of, c) for c in cards]
                verdicts.append((all(r is not None and r.state == ObjectGrant.STATE_OFFERED for r in rows),
                                 'une demande de retrait attend la réponse de qui l’a reçue'))
                still = _in_plain_thread(lambda: ConversionJob.objects.filter(pk=cards[0].pk).exists())
                verdicts.append((still, 'rien n’est retiré avant son accord'))
                if all(rows):
                    heir_ctx = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    heir_ctx.add_cookies(_cookie(sessions[1].session_key))
                    heir_page = heir_ctx.new_page()
                    heir_page.on('pageerror', lambda e: errors.append(str(e)))
                    for row, answer in zip(rows, ('1', '0')):
                        heir_page.goto(BASE_URL + f'/common/requests/{row.pk}/',
                                       wait_until='domcontentloaded')
                        with heir_page.expect_navigation(timeout=15000):
                            heir_page.click(f'[data-request-answer="{answer}"]')
                    verdicts.append((not errors, f'erreurs JS (destinataire) : {errors[:1]}'))
            finally:
                browser.close()
        gone = _in_plain_thread(lambda: not ConversionJob.objects.filter(pk=cards[0].pk).exists())
        verdicts.append((gone, 'accepté par chaque partage : la card est supprimée'))
        kept = _in_plain_thread(request_of, cards[1])
        verdicts.append((kept is not None and kept.state == ObjectGrant.STATE_REQUESTED
                         and _in_plain_thread(lambda: ConversionJob.objects.filter(pk=cards[1].pk).exists()),
                         'contre-épreuve : refusée, la card reste et passe à un administrateur'))
    finally:
        def cleanup():
            from wama.common.models import Notification
            for card in cards:
                drop_usage(heir, card)
                # Une card retirée pour tous n'est plus là : ses notifications, par leur élément.
                for name, pk in (('ConversionJob', card.pk), ('ConversionBatch', card.batch_id)):
                    Notification.objects.filter(kind__startswith='removal_', object_type=name,
                                                object_id=str(pk)).delete()
                job = ConversionJob.objects.filter(pk=card.pk).first()
                for obj in (job, job.batch if job is not None else None,
                            ConversionBatch.objects.filter(pk=card.batch_id).first()):
                    if obj is not None:
                        _drop_request_notices(obj)
                        ObjectGrant.objects.filter(object_type=obj._meta.label,
                                                   object_id=obj.pk).delete()
                        type(obj).objects.filter(pk=obj.pk).delete()
            for s in sessions:
                s.delete()
        _in_plain_thread(cleanup)
    return _bilan(verdicts)


def check_erase_shared():
    """EFFACER PARTOUT (RGPD) une card partagée (2026-12-24, décisions de Fabien : « le propriétaire
    efface partout », « un administrateur » valide). (ok, detail)

    Le geste RÉEL, à deux comptes de test déclarés : le propriétaire clique « Effacer partout
    (RGPD)… » sur la page « Partages » et confirme. Une card que celui qui l'a reçue n'a jamais
    utilisée est effacée AUSSITÔT ; une card qu'il a utilisée — et DUPLIQUÉE : la modale propose la
    case des copies, cochée — attend la validation d'un administrateur, rien n'est effacé avant ; le
    second compte, le niveau administrateur prêté le temps du geste, ouvre la demande et clique
    « Accepter » : elle est effacée partout, sa copie avec elle. Une troisième, REFUSÉE : sans motif
    le refus ne passe pas ; motivé, la card revient et son propriétaire reçoit le motif (RGPD art.
    12.4). Le propriétaire a TIRÉ un double de la première et un de la seconde : la modale propose
    « Effacer aussi ce que vous en avez tiré » (2026-12-27) — laissée, le double reste ; cochée, il part
    avec la validation ; la troisième, dont rien n'est tiré, ne propose rien.
    Aucune personne réelle n'est prévenue : les arbitres d'un compte de test sont des comptes
    de test (`administrators(like=…)`, 2026-12-24)."""
    from django.core.files.base import ContentFile
    from playwright.sync_api import sync_playwright
    from wama.accounts.permissions import account_kind, set_account_tier, user_tier
    from wama.common.models import Notification, ObjectGrant
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user, get_test_user
    from wama.common.services.sharing import share_with_person
    from wama.common.utils.queue_duplication import duplicate_instance
    from wama.converter.models import ConversionBatch, ConversionJob

    from .ui_smoke import (_in_plain_thread, accept_dialogs, open_session, set_confirm_extra,
                           set_delete_files)

    owner, admin = get_test_user(), get_test_dev_user()
    if owner is None or admin is None or owner.pk == admin.pk:
        raise SkipScenario('il faut deux comptes de test distincts')
    cards, copies, sessions, verdicts, rows = [], [], [], [], []
    mine = []                       # les doubles du propriétaire : de la première, de la seconde
    previous_tier = user_tier(admin)

    def exists(card):
        return ConversionJob.objects.filter(pk=card.pk).exists()

    def request_of(card):
        return ObjectGrant.objects.filter(object_type=ConversionBatch._meta.label,
                                          object_id=card.batch_id,
                                          level=ObjectGrant.LEVEL_ERASE).first()

    try:
        # La mise en place est DANS le `try` (relecture du 2026-12-24) : une exception y passe par le
        # ménage, qui rend aussi le niveau prêté — jamais un compte de test laissé administrateur.
        for name in ('wama_probe_erase_now.png', 'wama_probe_erase_validated.png',
                     'wama_probe_erase_refused.png'):
            lot = ConversionBatch.objects.create(user=owner, total=1)
            job = ConversionJob.objects.create(user=owner, batch=lot, input_filename=name)
            cards.append(job)
            share_with_person(owner, job, ConversionJob, admin, 'read', surface='converter')
        # La seconde a servi, et celui qui l'a reçue l'a DUPLIQUÉE (son fichier recopié chez lui,
        # avec sa provenance) : un administrateur valide, et la case des copies est proposée.
        cards[1].input_file.save(cards[1].input_filename, ContentFile(b'wama probe'), save=True)
        mark_used(admin, cards[1])
        copies.append(duplicate_instance(cards[1], reset_fields={'status': 'PENDING'}, for_user=admin))
        mark_used(admin, cards[2])
        # Le propriétaire a DUPLIQUÉ les deux premières : la modale propose d'effacer aussi ce double
        # (la filiation, `ROUTE §10.7.17`, 2026-12-27) ; la troisième n'en dit rien.
        for card in cards[:2]:
            mine.append(duplicate_instance(card, reset_fields={
                'status': 'PENDING', 'batch': ConversionBatch.objects.create(user=owner, total=1)}))
        # Le niveau administrateur est prêté AVANT le geste : les arbitres d'un compte de test sont
        # des comptes de test, la demande le prévient lui.
        set_account_tier(admin, 'admin')
        sessions.extend([open_session(owner), open_session(admin)])
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 1000})
                ctx.add_cookies(_cookie(sessions[0].session_key))
                page = ctx.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                accept_dialogs(page, delete_files=False)
                page.goto(BASE_URL + '/common/shares/', wait_until='domcontentloaded')
                for card, said in zip(cards, ('Effacé partout', "Demande d'effacement",
                                              "Demande d'effacement")):
                    button = (f'[data-erase][data-surface="converter"]'
                              f':is([data-nature="lot"][data-pk="{card.batch_id}"],'
                              f'[data-nature="element"][data-pk="{card.pk}"])')
                    # La case des copies, COCHÉE : la seule card copiée est la seconde.
                    set_delete_files(page, True)
                    set_confirm_extra(page, 'drawn', card.pk == cards[1].pk)
                    page.wait_for_selector(button, state='attached', timeout=30000)
                    page.locator(button).first.click(timeout=15000)
                    page.wait_for_selector(button, state='detached', timeout=30000)
                    toast = page.locator('.wama-toast').all_inner_texts()
                    verdicts.append((any(said in t for t in toast), f'la page dit « {said} » ({toast[:1]})'))
                    page.locator('.wama-toast').evaluate_all('(ts) => ts.forEach((t) => t.remove())')
                asked = [seen.get('extras') or [] for seen
                         in page.evaluate('() => window.__wamaConfirmSeen || []')]
                verdicts.append((asked == [['drawn'], ['drawn'], []],
                                 f'la modale propose d’effacer ce qui en est tiré, où il y en a ({asked})'))
                verdicts.append((_in_plain_thread(exists, mine[0]),
                                 'case laissée : le double du propriétaire reste'))
                verdicts.append((not errors, f'erreurs JS (propriétaire) : {errors[:1]}'))
                verdicts.append((not _in_plain_thread(exists, cards[0]),
                                 'jamais utilisée par qui l’a reçue : effacée aussitôt'))
                row = _in_plain_thread(request_of, cards[1])
                verdicts.append((row is not None and row.state == ObjectGrant.STATE_REQUESTED
                                 and _in_plain_thread(exists, cards[1]),
                                 'utilisée : la demande attend un administrateur, rien n’est effacé'))
                verdicts.append((row is not None and row.with_drawn and _in_plain_thread(exists, mine[1]),
                                 'case cochée, gardée sur la demande : le double attend lui aussi'))
                verdicts.append((row is not None and row.with_copies,
                                 'la case des copies, cochée, est gardée sur la demande'))
                refused = _in_plain_thread(request_of, cards[2])

                def persons_told():
                    return [n.recipient.username for n in Notification.objects.filter(
                        kind__startswith='erasure_', object_type='ConversionBatch',
                        object_id__in=[str(c.batch_id) for c in cards]).select_related('recipient')
                        if account_kind(n.recipient) == 'person']
                told = _in_plain_thread(persons_told)
                verdicts.append((not told, f'aucune personne réelle prévenue ({told[:3]})'))
                if row is not None:
                    admin_ctx = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    admin_ctx.add_cookies(_cookie(sessions[1].session_key))
                    admin_page = admin_ctx.new_page()
                    admin_page.on('pageerror', lambda e: errors.append(str(e)))
                    admin_page.goto(BASE_URL + f'/common/requests/{row.pk}/',
                                    wait_until='domcontentloaded')
                    shown = admin_page.locator('dl').first.inner_text()
                    verdicts.append(('RGPD' in shown, 'la page de la demande dit l’effacement'))
                    verdicts.append((admin_page.locator('[data-request-drawn]').count() == 1,
                                     'et ce qui part avec : ce que son auteur en a tiré'))
                    with admin_page.expect_navigation(timeout=15000):
                        admin_page.click('[data-request-answer="1"]')
                    if refused is not None:
                        # REFUSER : sans motif, le refus ne passe pas ; motivé, il passe.
                        admin_page.goto(BASE_URL + f'/common/requests/{refused.pk}/',
                                        wait_until='domcontentloaded')
                        admin_page.click('[data-request-answer="0"]')
                        admin_page.wait_for_function(
                            "document.querySelector('[data-request-message]').textContent.length > 0",
                            timeout=15000)
                        said = admin_page.locator('[data-request-message]').inner_text()
                        verdicts.append(('motif' in said, f'un refus sans motif ne passe pas ({said[:60]})'))
                        admin_page.fill('[data-request-reason]', 'Pièce d’une enquête en cours')
                        with admin_page.expect_navigation(timeout=15000):
                            admin_page.click('[data-request-answer="0"]')
                        shown = admin_page.locator('[data-request-reason-said]').inner_text()
                        verdicts.append(('enquête' in shown, 'la page de la demande garde le motif'))
                    verdicts.append((not errors, f'erreurs JS (administrateur) : {errors[:1]}'))
            finally:
                browser.close()
        verdicts.append((not _in_plain_thread(exists, cards[1]),
                         'validée par un administrateur : effacée partout'))
        verdicts.append((not _in_plain_thread(lambda: ConversionJob.objects.filter(
                             pk=copies[0].pk).exists()), 'sa copie, faite par qui l’a reçue, avec elle'))
        verdicts.append((not _in_plain_thread(exists, mine[1]) and _in_plain_thread(exists, mine[0]),
                         'le double du propriétaire part avec elle, celui de l’autre card reste'))
        verdicts.append((_in_plain_thread(exists, cards[2]) and _in_plain_thread(
                             lambda: Notification.objects.filter(
                                 recipient=owner, kind='erasure_refused',
                                 body__contains='enquête').exists()),
                         'refusée : elle revient, son propriétaire reçoit le motif'))
    finally:
        def cleanup():
            from django.db.models import Q
            from wama.common.models import Notification
            set_account_tier(admin, previous_tier)
            # Les fichiers des témoins qui restent (un geste interrompu) : la card de test et sa copie.
            for double in mine:
                ConversionJob.objects.filter(pk=double.pk).delete()
                ConversionBatch.objects.filter(pk=double.batch_id).delete()
            for job in ConversionJob.objects.filter(pk__in=[c.pk for c in cards + copies]):
                if job.input_file:
                    job.input_file.delete(save=False)
                if job.pk in [c.pk for c in copies]:
                    Notification.objects.filter(app='converter', object_type='ConversionJob',
                                                object_id=str(job.pk)).delete()
                    job.delete()
            for card in cards:
                drop_usage(admin, card)
                for name, pk in (('ConversionJob', card.pk), ('ConversionBatch', card.batch_id)):
                    Notification.objects.filter(Q(kind__startswith='erasure_') | Q(kind='access_revoked')
                                                | Q(kind__startswith='share_'),
                                                object_type=name, object_id=str(pk)).delete()
                Notification.objects.filter(recipient__in=(owner, admin),
                                            kind__in=('erasure_done', 'access_revoked'),
                                            title__contains=card.input_filename).delete()
                job = ConversionJob.objects.filter(pk=card.pk).first()
                for obj in (job, ConversionBatch.objects.filter(pk=card.batch_id).first()):
                    if obj is not None:
                        _drop_request_notices(obj)
                        type(obj).objects.filter(pk=obj.pk).delete()
                for label, pk in ((ConversionJob._meta.label, card.pk),
                                  (ConversionBatch._meta.label, card.batch_id)):
                    ObjectGrant.objects.filter(object_type=label, object_id=pk).delete()
            for s in sessions:
                s.delete()
        _in_plain_thread(cleanup)
    return _bilan(verdicts)


def check_unshare_person():
    """RETIRER LE PARTAGE fait à une personne (2026-12-23 au soir, Fabien : « l'accord aussi pour
    Retirer le partage »). (ok, detail)

    Le geste RÉEL, à deux comptes de test déclarés : le propriétaire clique « retirer » sur la pastille
    de la personne, page « Partages » — la pastille dit « retrait demandé », rien n'est retiré ; celle
    qui l'a reçue ouvre la demande et clique « Accepter » — le partage est retiré, la card reste à son
    propriétaire. Contre-épreuve : une seconde card, dont la demande est REFUSÉE, reste partagée (la
    demande passe à un administrateur)."""
    from playwright.sync_api import sync_playwright
    from wama.common.models import Notification, ObjectGrant
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user, get_test_user
    from wama.common.services.sharing import share_with_person
    from wama.converter.models import ConversionBatch, ConversionJob

    from .ui_smoke import _in_plain_thread, open_session

    owner, heir = get_test_user(), get_test_dev_user()
    if owner is None or heir is None or owner.pk == heir.pk:
        raise SkipScenario('il faut deux comptes de test distincts')
    cards = []
    for name in ('wama_probe_unshare.png', 'wama_probe_unshare_kept.png', 'wama_probe_unshare_unused.png'):
        lot = ConversionBatch.objects.create(user=owner, total=1)
        job = ConversionJob.objects.create(user=owner, batch=lot, input_filename=name)
        share_with_person(owner, job, ConversionJob, heir, 'read', surface='converter')
        cards.append(job)
    # Les deux premières ont SERVI à qui les a reçues (son accord est demandé) ; la troisième jamais :
    # son partage se retire aussitôt, elle en est prévenue (2026-12-24, `share_removal.used_by`).
    used, unused = cards[:2], cards[2]
    mark_used(heir, *used)
    sessions = [open_session(owner), open_session(heir)]
    verdicts = []

    def objects_of(card):
        job = ConversionJob.objects.filter(pk=card.pk).select_related('batch').first()
        return [o for o in ((job.batch, job) if job is not None else ()) if o is not None]

    def request_of(card):
        """La demande de retrait du partage posée à `heir` sur la card ou son lot — None sinon."""
        for o in objects_of(card):
            row = ObjectGrant.objects.filter(object_type=o._meta.label, object_id=o.pk,
                                             level=ObjectGrant.LEVEL_UNSHARE, beneficiary=heir).first()
            if row is not None:
                return row
        return None

    def shared_with_heir(card):
        return any(ObjectGrant.in_force().filter(object_type=o._meta.label, object_id=o.pk,
                                                 beneficiary=heir,
                                                 level__in=ObjectGrant.VISIBLE_LEVELS).exists()
                   for o in objects_of(card))

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 1000})
                ctx.add_cookies(_cookie(sessions[0].session_key))
                page = ctx.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(BASE_URL + '/common/shares/', wait_until='domcontentloaded')
                for card in cards:
                    tile = ('.wama-cat-card:has([data-unshare][data-surface="converter"]'
                            f':is([data-nature="lot"][data-pk="{card.batch_id}"],'
                            f'[data-nature="element"][data-pk="{card.pk}"]))')
                    page.wait_for_selector(f'{tile} [data-revoke]', state='attached', timeout=30000)
                    page.locator(f'{tile} [data-revoke]').first.click(timeout=15000)
                    if card is unused:
                        # Jamais servie : retirée à l'instant, la pastille part.
                        page.wait_for_selector(f'{tile} [data-person]', state='detached', timeout=30000)
                    else:
                        page.wait_for_selector(f'{tile} [data-unshare-pending]', state='attached',
                                               timeout=30000)
                verdicts.append((not errors, f'erreurs JS (propriétaire) : {errors[:1]}'))
                verdicts.append((not _in_plain_thread(shared_with_heir, unused)
                                 and _in_plain_thread(request_of, unused) is None
                                 and _in_plain_thread(lambda: Notification.objects.filter(
                                     recipient=heir, kind='access_revoked',
                                     object_id__in=[str(unused.pk), str(unused.batch_id)]).exists()),
                                 'jamais servie : retirée aussitôt, sans demande, la personne prévenue'))
                rows = [_in_plain_thread(request_of, c) for c in used]
                verdicts.append((all(r is not None and r.state == ObjectGrant.STATE_OFFERED for r in rows),
                                 'une demande de retrait attend la réponse de qui l’a reçue'))
                verdicts.append((_in_plain_thread(shared_with_heir, cards[0]),
                                 'rien n’est retiré avant son accord'))
                if all(rows):
                    heir_ctx = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    heir_ctx.add_cookies(_cookie(sessions[1].session_key))
                    heir_page = heir_ctx.new_page()
                    heir_page.on('pageerror', lambda e: errors.append(str(e)))
                    for row, answer in zip(rows, ('1', '0')):
                        heir_page.goto(BASE_URL + f'/common/requests/{row.pk}/',
                                       wait_until='domcontentloaded')
                        with heir_page.expect_navigation(timeout=15000):
                            heir_page.click(f'[data-request-answer="{answer}"]')
                    verdicts.append((not errors, f'erreurs JS (destinataire) : {errors[:1]}'))
            finally:
                browser.close()
        verdicts.append((not _in_plain_thread(shared_with_heir, cards[0])
                         and _in_plain_thread(lambda: ConversionJob.objects.filter(
                             pk=cards[0].pk, user=owner).exists()),
                         'accepté : le partage est retiré, la card reste à son propriétaire'))
        kept = _in_plain_thread(request_of, cards[1])
        verdicts.append((kept is not None and kept.state == ObjectGrant.STATE_REQUESTED
                         and _in_plain_thread(shared_with_heir, cards[1]),
                         'contre-épreuve : refusé, le partage reste et passe à un administrateur'))
    finally:
        def cleanup():
            for card in cards:
                drop_usage(heir, card)
                job = ConversionJob.objects.filter(pk=card.pk).first()
                for obj in (job, ConversionBatch.objects.filter(pk=card.batch_id).first()):
                    if obj is not None:
                        _drop_request_notices(obj)
                        Notification.objects.filter(recipient=heir, kind='access_revoked',
                                                    object_type=type(obj).__name__,
                                                    object_id=str(obj.pk)).delete()
                        ObjectGrant.objects.filter(object_type=obj._meta.label,
                                                   object_id=obj.pk).delete()
                        type(obj).objects.filter(pk=obj.pk).delete()
            for s in sessions:
                s.delete()
        _in_plain_thread(cleanup)
    return _bilan(verdicts)


def check_library_filter_bar():
    """La BARRE COMMUNE de la médiathèque (2026-10-01, demande de Fabien) : recherche, origine,
    filtres d'attributs de l'onglet, tri — en mode `remote`, la page recharge sa grille. (ok, detail)

    Joué sur les voix SYSTÈME (présentes sur toute installation) : rien n'est créé.
    """
    import json as _json

    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario
    from wama.media_library.models import SystemAsset

    session_token = _test_session_key('media_library')
    if not session_token:
        raise SkipScenario('aucun compte de test disponible')
    if SystemAsset.objects.filter(is_active=True, asset_type='voice').count() < 2:
        raise SkipScenario('moins de deux voix système : rien à filtrer ni à trier')
    host = '.wama-cat-wrap'
    names_js = "els => els.map(e => e.textContent.trim())"
    verdicts = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            ctx = browser.new_context(viewport={'width': 1500, 'height': 1000})
            ctx.add_cookies(_cookie(session_token))
            page = ctx.new_page()
            errors, asked = [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: asked.append(r.url)
                    if '/media-library/api/' in r.url and r.method == 'GET' else None)
            meant = {'also': []}               # la traduction du mot tapé, posée par le test : aucun modèle appelé
            page.route('**/common/api/search-terms/', lambda route: route.fulfill(
                status=200, content_type='application/json', body=_json.dumps(meant)))
            page.goto(BASE_URL + '/media-library/?tab=voice', wait_until='networkidle')
            verdicts.append((page.locator(f'{host} [data-wama-filter-bar][data-mode="remote"]').count() == 1,
                             'barre commune montée (mode remote)'))
            verdicts.append((page.locator(f'{host} [data-f-nature="voice"]:visible').count() >= 1,
                             'filtres d’attributs de la voix montrés avec elle'))

            asked.clear()
            page.select_option(f'{host} select[data-f-facette="origin"]', 'system')
            page.wait_for_timeout(1500)
            total = page.locator('#assetGrid .asset-card').count()
            system = page.locator('#assetGrid .asset-card.system-asset').count()
            verdicts.append((any('origin=system' in u for u in asked) and total and total == system,
                             f'« Origine : Système » : {system}/{total} cards système'))

            asked.clear()
            page.select_option(f'{host} select[data-f-role="sort"]', 'name')
            page.wait_for_timeout(1500)
            names = page.eval_on_selector_all('#assetGrid .asset-card .asset-name', names_js)
            verdicts.append((any('sort=name' in u for u in asked) and len(names) >= 2
                             and names[0].casefold() <= names[-1].casefold(),
                             f'tri par nom transmis ({names[:1]} … {names[-1:]})'))
            verdicts.append((bool(page.inner_text(f'{host} .wama-filter-count').strip()),
                             'compteur rempli par la page'))

            wanted = names[0] if names else ''
            page.fill(f'{host} [data-f-role="recherche"]', wanted)
            page.wait_for_timeout(1800)
            found = page.eval_on_selector_all('#assetGrid .asset-card .asset-name', names_js)
            verdicts.append((bool(found) and wanted in found,
                             f'recherche « {wanted} » : {len(found)} résultat(s)'))

            # Le moteur commun : un mot que rien ne porte trouve par sa traduction, qui se DIT.
            meant['also'] = [wanted]
            page.fill(f'{host} [data-f-role="recherche"]', 'zzqqunbekannt')
            page.wait_for_timeout(2500)
            found = page.eval_on_selector_all('#assetGrid .asset-card .asset-name', names_js)
            said = page.locator(f'{host} .wama-content-note').all_inner_texts()
            verdicts.append((wanted in found and any(f'aussi : {wanted}' in s for s in said),
                             f'par la traduction : {len(found)} résultat(s), dit « {said[:1]} »'))
            page.fill(f'{host} [data-f-role="recherche"]', '')
            page.wait_for_timeout(1500)

            # L'aperçu RAPIDE : le son se joue DANS sa card, sans la visionneuse, un seul à la fois.
            quick = '#assetGrid .asset-card .wama-quick-open'
            offered = page.locator(quick).count()
            page.locator(quick).nth(0).click()
            page.wait_for_selector('#assetGrid .is-quick .wama-quick-stage canvas, '
                                   '#assetGrid .is-quick .wama-play-btn', timeout=10000)
            page.wait_for_timeout(800)
            opened = page.locator('#assetGrid .is-quick').count()
            modal = page.locator('#wamaMediaPreviewModal.show').count()
            page.locator(quick).nth(0).click()
            page.wait_for_timeout(600)
            second = page.locator('#assetGrid .is-quick').count()
            page.click('#assetGrid .wama-quick-close')
            verdicts.append((offered >= 2 and opened == 1 and not modal and second == 1
                             and page.locator('#assetGrid .is-quick').count() == 0
                             and page.locator(quick).count() == offered,
                             f'{offered} cards se jouent sur place : {opened} ouverte, visionneuse {modal}, '
                             f'la suivante ferme la précédente ({second}), ✕ rend la vignette'))

            page.select_option(f'{host} select[data-f-facette="type"]', 'avatar')
            page.wait_for_timeout(1500)
            verdicts.append((page.locator(f'{host} [data-f-nature="voice"]:visible').count() == 0,
                             'nature Avatar : les filtres de la voix disparaissent'))
            verdicts.append((not errors, f'erreurs JS : {errors[:1]}'))
        finally:
            browser.close()
    return _bilan(verdicts)


def register_voice_library_scenarios():
    """Les apps qui DÉCLARENT un champ de voix ; le geste est commun (le bouton aussi)."""
    from wama.common.services.nightly_tests import register
    for app, ids in (('synthesizer', {'voice': 'voice_preset'}),
                     ('avatarizer', {'voice': 'settingsVoicePreset',
                                     'open_item': _avatarizer_pipeline_item})):
        register(id=f'{app}.voice_library_pick', app=app, stage='ui',
                 description=f'{app} : le champ voix ouvre la médiathèque — ajouter (fichier, '
                             'micro) puis choisir, sans quitter l’app',
                 run=lambda ctx, a=app, i=ids: check_voice_library_pick(a, f'/{a}/', i),
                 timeout_s=240)
    register(id='media_library.share_consent', app='media_library', stage='ui',
             description='partager une voix demande le consentement ; le retrait non ; tout est tracé',
             run=lambda ctx: check_share_consent('voice'), timeout_s=180)
    register(id='converter.relinquish_shared_card', app='converter', stage='ui',
             description='supprimer une card partagée : son propriétaire s’en dessaisit, celui qui '
                         'l’a reçue accepte de la reprendre ; une card non partagée part',
             run=lambda ctx: check_relinquish_shared_card(), timeout_s=180)
    register(id='converter.remove_shared_for_all', app='converter', stage='ui',
             description='« Supprimer pour tous… » une card partagée : chaque partage y consent, '
                         'elle est supprimée ; refusée, elle reste et passe à un administrateur',
             run=lambda ctx: check_remove_shared_for_all(), timeout_s=180)
    register(id='converter.erase_shared', app='converter', stage='ui',
             description='« Effacer partout (RGPD)… » une card partagée : jamais utilisée, effacée '
                         'aussitôt ; utilisée, un administrateur valide, puis effacée partout',
             run=lambda ctx: check_erase_shared(), timeout_s=180)
    register(id='converter.unshare_person', app='converter', stage='ui',
             description='« retirer » le partage fait à une personne : la demande attend son accord ; '
                         'acceptée, le partage part et la card reste ; refusée, il reste (arbitrage)',
             run=lambda ctx: check_unshare_person(), timeout_s=180)
    register(id='media_library.filter_bar', app='media_library', stage='ui',
             description='la barre commune de la médiathèque : origine, filtres de l’onglet, tri, '
                         'recherche, compteur — la grille se recharge',
             run=lambda ctx: check_library_filter_bar(), timeout_s=180)


# ═══════════════════════════════════════════════════════════════════════════════════════
# MÉDIATHÈQUE : les natures DÉRIVENT (A′) et un objet 3D se REND (§17ter trou 2)
# ═══════════════════════════════════════════════════════════════════════════════════════

def check_media_library_natures_3d(url_path: str = '/media-library/'):
    """La page médiathèque SERVIE dérive ses tables de `NATURES` (A′) et rend un GLB. (ok, detail).

    Un cube GLB est semé chez le compte de test (attributs LUS du fichier par la sonde), l'onglet
    « Objet 3D » le montre (icône dérivée), l'aperçu monte un <canvas> WebGL par la visionneuse
    commune, et le canvas est retiré à la fermeture. 0 erreur console — et un 404 se NOMME.
    """
    from playwright.sync_api import sync_playwright
    from django.core.files.base import ContentFile
    from wama.common.services.nightly_tests import SkipScenario, get_test_user
    from wama.media_library.models import UserAsset
    from wama.media_library.services import enrich_asset_from_file

    jeton = _test_session_key('media_library')
    if not jeton:
        raise SkipScenario('aucun compte de test disponible')
    user = get_test_user()
    for vieux in UserAsset.objects.filter(user=user, name='wama_temoin_cube_3d'):
        _retirer(vieux)
    a = UserAsset(user=user, name='wama_temoin_cube_3d', asset_type='object3d')
    a.file.save('wama_temoin_cube_3d.glb', ContentFile(witness_glb()), save=False)
    enrich_asset_from_file(a)
    a.save()
    for old in UserAsset.objects.filter(user=user, name='wama_temoin_matiere'):
        _retirer(old)
    verdicts = [(a.attributes.get('polygons') == 12 and a.attributes.get('rigged') is True,
                 f'sonde : attributs lus du fichier {a.attributes}')]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'])
            try:
                ctx = browser.new_context(viewport={'width': 1400, 'height': 1000})
                ctx.add_cookies(_cookie(jeton))
                page = ctx.new_page()
                erreurs = []
                page.on('console', lambda m: erreurs.append(console_text(m)) if m.type == 'error' else None)
                page.on('response', lambda r: erreurs.append(f'404 {r.url}') if r.status == 404 else None)
                resp = page.goto(BASE_URL + url_path + '?tab=object3d', wait_until='networkidle')
                v = _verdict_d_arrivee(page.url, _messages_a_l_ecran(page),
                                       resp.status if resp else None, url_path)
                if v is not None:
                    return v
                page.wait_for_timeout(1500)
                natures = page.evaluate("() => (typeof NATURES === 'object') ? Object.keys(NATURES) : null")
                verdicts.append((bool(natures) and 'object3d' in natures and 'voice' in natures,
                                 f'NATURES servie : {natures}'))
                verdicts.append((page.evaluate("() => { const im = document.querySelector('script[type=\"importmap\"]');"
                                               " return !!im && im.textContent.includes('wama/3d-viewer'); }"),
                                 'importmap three déclarant la visionneuse'))
                card = page.query_selector(f'.asset-card[data-id="{a.pk}"]')
                verdicts.append((card is not None, 'card du cube parmi les objets 3D'))
                if card:
                    verdicts.append((card.query_selector('h4 .fa-cube') is not None, 'icône dérivée de NATURES'))
                    card.hover()
                    card.query_selector('.preview-btn').click()
                    page.wait_for_selector('#wamaMediaPreviewModal.show', timeout=8000)
                    try:
                        page.wait_for_selector('#wamaMediaPreviewModal [data-wama-3d] canvas', timeout=15000)
                        monte = True
                    except Exception:
                        monte = False
                    statut = page.evaluate("() => { const s = document.querySelector('#wamaMediaPreviewModal [data-wama-3d]');"
                                           " return s ? s.textContent.trim().slice(0, 100) : ''; }")
                    verdicts.append((monte, f'canvas WebGL monté (statut « {statut} »)'))
                    page.click('#wamaMediaPreviewModal [data-bs-dismiss="modal"]')
                    page.wait_for_timeout(900)
                    verdicts.append((page.evaluate("() => !document.querySelector('#wamaMediaPreviewModal [data-wama-3d] canvas')"),
                                     'canvas retiré à la fermeture'))
                verdicts += _add_a_material_on_the_page(page, url_path, a.pk)
                keep = [x for x in erreurs if not any(tok in x for tok in IGNORED_CONSOLE)]
                verdicts.append((not keep, f'console : {len(keep)} erreur(s) {keep[:1]}'))
            finally:
                browser.close()
    finally:
        _retirer(a)
        for made in UserAsset.objects.filter(user=user, name='wama_temoin_matiere'):
            _retirer(made)
    return _bilan(verdicts, 'constats')


def _add_a_material_on_the_page(page, url_path, object_pk) -> list:
    """Une matière s'ajoute comme une personne le fait (2026-12-28) : son onglet, une archive d'images déposée,
    sa largeur réelle dite, sa card, ses cartes nommées, la sphère qui la montre — et l'objet voisin, lui,
    n'est pas dans cet onglet."""
    import io
    import zipfile

    from PIL import Image
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as out:
        for name, color in (('Temoin_Color.png', (170, 90, 50)), ('Temoin_NormalGL.png', (128, 128, 255)),
                            ('Temoin_Roughness.png', (90, 90, 90))):
            data = io.BytesIO()
            Image.new('RGB', (64, 64), color).save(data, 'PNG')
            out.writestr(name, data.getvalue())
    page.goto(BASE_URL + url_path + '?tab=material', wait_until='networkidle')
    page.wait_for_timeout(1200)
    said = [(page.query_selector(f'.asset-card[data-id="{object_pk}"]') is None, "l'objet n'est pas une matière")]
    page.click('#mlAddition > summary')
    width = page.query_selector('[data-attr="tile_size"]')
    if width is None or page.query_selector('input[type="file"][accept*=".zip"]') is None:
        return said + [(False, "onglet Matière : ni archive acceptée ni largeur demandée")]
    width.fill('2,5')
    page.set_input_files('input[type="file"][accept*=".zip"]',
                         {'name': 'wama_temoin_matiere.zip', 'mimeType': 'application/zip',
                          'buffer': archive.getvalue()})
    try:
        page.wait_for_selector('.asset-card:has-text("wama_temoin_matiere")', timeout=15000)
    except Exception:
        return said + [(False, 'la matière déposée ne donne aucune card')]
    card = page.query_selector('.asset-card:has-text("wama_temoin_matiere")')
    read = ' '.join(e.text_content().strip() for e in card.query_selector_all('.wama-cat-chip'))
    said.append(('couleur, normales, rugosité' in read and '64 × 64' in read and '2.5' in read,
                 f'ses attributs, en clair : « {read} »'))
    card.hover()
    card.query_selector('.preview-btn').click()
    try:
        page.wait_for_selector('#wamaMediaPreviewModal [data-wama-3d] canvas', timeout=15000)
        shown = True
    except Exception:
        shown = False
    said.append((shown, 'la sphère qui la porte se montre'))
    page.click('#wamaMediaPreviewModal [data-bs-dismiss="modal"]')
    page.wait_for_timeout(600)
    return said


def _png_sample() -> bytes:
    """Un PNG 1×1 VALIDE, fabriqué octet par octet — aucune dépendance."""
    import struct
    import zlib

    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b'\x00\x99\x66\xcc')) + chunk(b'IEND', b''))


def check_media_library_thumbnails(url_path: str = '/media-library/'):
    """La VIGNETTE d'un asset est la brique commune, décidée par le TYPE du fichier (2026-10-28,
    `WamaMediaPreview.tileHtml`, R183). (ok, detail).

    Deux assets semés chez le compte de test : une image PNG, et un AVATAR qui est un objet glTF —
    le cas que la page ratait quand elle décidait par l'onglet (une image cassée). La médiathèque
    montre l'image et l'icône ; l'aperçu de l'image ouvre la visionneuse sur une image ; la fenêtre
    de sélection montre la même vignette. 0 erreur console — et un 404 se NOMME.
    """
    from playwright.sync_api import sync_playwright
    from django.core.files.base import ContentFile
    from wama.common.services.nightly_tests import SkipScenario, get_test_user
    from wama.media_library.models import UserAsset

    token = _test_session_key('media_library')
    if not token:
        raise SkipScenario('aucun compte de test disponible')
    user = get_test_user()
    names = {'image': 'wama_temoin_vignette_image', 'avatar': 'wama_temoin_vignette_avatar_3d'}
    for old in UserAsset.objects.filter(user=user, name__in=names.values()):
        _retirer(old)
    image = UserAsset(user=user, name=names['image'], asset_type='image', mime_type='')
    image.file.save('wama_temoin_vignette.png', ContentFile(_png_sample()), save=False)
    image.save()
    avatar = UserAsset(user=user, name=names['avatar'], asset_type='avatar', mime_type='')
    avatar.file.save('wama_temoin_vignette_avatar.glb', ContentFile(witness_glb(animated=False)),
                     save=False)
    avatar.save()
    verdicts = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1400, 'height': 1000})
                ctx.add_cookies(_cookie(token))
                page = ctx.new_page()
                errors = []
                page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
                page.on('response', lambda r: errors.append(f'404 {r.url}') if r.status == 404 else None)
                resp = page.goto(BASE_URL + url_path + '?tab=image', wait_until='networkidle')
                v = _verdict_d_arrivee(page.url, _messages_a_l_ecran(page),
                                       resp.status if resp else None, url_path)
                if v is not None:
                    return v
                verdicts.append((page.evaluate("() => !!(window.WamaMediaPreview && WamaMediaPreview.tileHtml)"),
                                 'brique de vignette servie (`WamaMediaPreview.tileHtml`)'))
                card = page.wait_for_selector(f'.asset-card[data-id="{image.pk}"]', timeout=10000)
                picture = card.query_selector('.wama-cat-media img')
                src = picture.get_attribute('src') if picture else ''
                verdicts.append((src.endswith('.png'), f'la card de l’image montre l’image ({src or "rien"})'))
                card.hover()
                card.query_selector('.preview-btn').click()
                page.wait_for_selector('#wamaMediaPreviewModal.show', timeout=8000)
                shown = page.evaluate("() => { const m = document.querySelector('#wamaMediaPreviewModal');"
                                      " const im = m && m.querySelector('img'); return im ? im.src : ''; }")
                verdicts.append((shown.endswith('.png'), 'la visionneuse ouvre l’image'))
                page.click('#wamaMediaPreviewModal [data-bs-dismiss="modal"]')
                page.wait_for_timeout(500)

                page.goto(BASE_URL + url_path + '?tab=avatar', wait_until='networkidle')
                card = page.wait_for_selector(f'.asset-card[data-id="{avatar.pk}"]', timeout=10000)
                verdicts.append((card.query_selector('.wama-cat-media img') is None
                                 and card.query_selector('.wama-cat-media > i.fas') is not None,
                                 'un avatar glTF a son icône, pas une image cassée'))

                page.evaluate("() => MediaPicker.open({type: 'image'})")
                tile = page.wait_for_selector(f'#mp-grid img.card-img-top[src$="wama_temoin_vignette.png"], '
                                              f'#mp-grid img.card-img-top[src*="wama_temoin_vignette"]',
                                              timeout=10000)
                verdicts.append((tile is not None, 'la fenêtre de sélection montre la même vignette'))
                keep = [x for x in errors if not any(tok in x for tok in IGNORED_CONSOLE)]
                verdicts.append((not keep, f'console : {len(keep)} erreur(s) {keep[:1]}'))
            finally:
                browser.close()
    finally:
        _retirer(image)
        _retirer(avatar)
    return _bilan(verdicts, 'constats')


def check_media_library_connected_add(url_path: str = '/media-library/'):
    """Ranger en médiathèque un fichier d'un DOSSIER CONNECTÉ (2026-12-23, Fabien : « tâche de fond
    pour la médiathèque »). (ok, detail).

    Le compte de test glisse, depuis l'arbre, une image d'un dossier connecté jetable sur la card
    d'ajout de la page : la page dit que la copie est EN COURS (rien n'est encore rangé), le worker
    copie (`media_library.add_connected_file`), le compte est PRÉVENU, l'asset est là, et le fichier
    du dossier connecté reste en place. 0 erreur console.
    """
    import shutil
    import tempfile
    import time
    from pathlib import Path

    from django.utils import timezone
    from playwright.sync_api import sync_playwright

    from wama.common.models import Notification
    from wama.common.services.nightly_tests import SkipScenario, get_test_user
    from wama.filemanager.models import MountedFolder
    from wama.media_library.models import UserAsset

    from .ui_smoke import _TREE_DROP, _deplier_autour, _in_plain_thread

    token = _test_session_key('media_library')
    if not token:
        raise SkipScenario('aucun compte de test disponible')
    user = get_test_user()
    name = 'wama_temoin_ajout_dossier_connecte'
    for old in UserAsset.objects.filter(user=user, name=name):
        _retirer(old)
    outside = Path(tempfile.mkdtemp(prefix='wama_smoke_library_mount_'))
    source = outside / 'temoin_connecte.png'
    source.write_bytes(_png_sample())
    mount = MountedFolder.objects.create(user=user, name='Témoin médiathèque', local_path=str(outside))
    started, verdicts = timezone.now(), []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1400, 'height': 1000})
                ctx.add_cookies(_cookie(token))
                page = ctx.new_page()
                errors = []
                page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
                resp = page.goto(BASE_URL + url_path + '?tab=image', wait_until='networkidle')
                v = _verdict_d_arrivee(page.url, _messages_a_l_ecran(page),
                                       resp.status if resp else None, url_path)
                if v is not None:
                    return v
                _deplier_autour(page, '#mlDropZone')
                page.fill('[data-library-add="ml"] [data-library-name]', name)
                problem = page.evaluate(_TREE_DROP, {'sel': '#mlDropZone', 'files': [{
                    'path': f'mounts/{mount.pk}/{source.name}', 'name': source.name, 'mime': 'image/png'}]})
                verdicts.append((not problem, problem or 'glissé depuis l’arbre sur la card d’ajout'))
                confirm = page.locator('[data-library-add="ml"] [data-library-confirm]:visible')
                try:
                    # Le message, OU la demande de confirmer ce que la nature a fait estimer : attendre la seconde
                    # d'abord laissait le message s'effacer (2026-12-30).
                    copying = page.get_by_text('dans votre médiathèque en cours').first
                    confirm.or_(copying).first.wait_for(state='visible', timeout=15000)
                    if confirm.is_visible():
                        confirm.click()
                    copying.wait_for(state='visible', timeout=15000)
                    said = True
                except Exception:
                    said = False
                verdicts.append((said, 'la page dit que la copie est en cours'))
                keep = [x for x in errors if not any(tok in x for tok in IGNORED_CONSOLE)]
                verdicts.append((not keep, f'console : {len(keep)} erreur(s) {keep[:1]}'))
            finally:
                browser.close()
        # La copie se fait par le WORKER : on l'attend, le compte en est prévenu.
        deadline = time.monotonic() + 90
        asset = None
        while asset is None and time.monotonic() < deadline:
            asset = _in_plain_thread(lambda: UserAsset.objects.filter(user=user, name=name).first())
            if asset is None:
                time.sleep(1)
        verdicts.append((asset is not None, 'l’asset est rangé par le worker'))
        told = _in_plain_thread(lambda: Notification.objects.filter(
            recipient=user, kind='connected_copy_done', created_at__gte=started).exists())
        verdicts.append((told, 'le compte est prévenu de la fin de la copie'))
        verdicts.append((source.is_file(), 'le fichier du dossier connecté reste en place'))
    finally:
        for made in UserAsset.objects.filter(user=user, name=name):
            _retirer(made)
        Notification.objects.filter(recipient=user, created_at__gte=started,
                                    kind__in=['connected_copy_done', 'connected_copy_failed']).delete()
        mount.delete()
        shutil.rmtree(outside, True)
    return _bilan(verdicts, 'constats')


def check_media_library_bank_picture(url_path: str = '/media-library/'):
    """L'objet 3D d'une médiathèque connectée se MONTRE avant d'être importé (2026-12-29). (ok, detail).

    La recherche de la page reçoit deux objets d'une source, l'un avec son image, l'autre sans : le premier la porte
    sur sa card et l'ouvre dans la visionneuse, le second garde l'icône. Le mot tapé est cherché, puis sa
    traduction, dont les résultats s'ajoutent sans doublon. Les réponses sont posées par le test : aucune
    source n'est interrogée. 0 erreur console.
    """
    import base64
    import json as _json

    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    token = _test_session_key('media_library')
    if not token:
        raise SkipScenario('aucun compte de test disponible')
    picture = 'data:image/png;base64,' + base64.b64encode(_png_sample()).decode()

    def found(title, preview):
        return {'provider_id': title, 'title': title, 'preview_url': preview, 'asset_type': 'object3d',
                '_download_url': f'https://library.test/{title}.zip', 'license': 'CC0', 'author': 'Atelier'}
    answers = {'**/media-library/api/providers/**': {'providers': [{
        'slug': 'witness', 'name': 'Témoin', 'description': '', 'supported_types': ['object3d'],
        'requires_api_key': False, 'has_key': True}]},
        '**/media-library/api/search/?**': {'results': [found('banc', picture), found('lampe', '')],
                                            'total': 2, 'has_more': False},
        '**/media-library/api/search/?**q=bench*': {'results': [found('lampe', ''), found('bench', picture)],
                                                    'total': 2, 'has_more': False},
        '**/common/api/search-terms/': {'also': ['bench']}}
    verdicts = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            ctx = browser.new_context(viewport={'width': 1400, 'height': 1000})
            ctx.add_cookies(_cookie(token))
            page = ctx.new_page()
            errors = []
            page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
            for address, answer in answers.items():
                page.route(address, lambda route, _r, answer=answer: route.fulfill(
                    status=200, content_type='application/json', body=_json.dumps(answer)))
            resp = page.goto(BASE_URL + url_path + '?tab=search', wait_until='networkidle')
            v = _verdict_d_arrivee(page.url, _messages_a_l_ecran(page), resp.status if resp else None, url_path)
            if v is not None:
                return v
            page.select_option('[data-f-facette="bank_type"]', 'object3d')
            page.wait_for_selector('[data-f-facette="provider"] option[value="witness"]', state='attached', timeout=10000)
            asked = []
            page.on('request', lambda r: asked.append(r.url) if '/media-library/api/search/?' in r.url else None)
            # Une banque est un tiers : les mots à moitié tapés ne lui sont pas envoyés (2026-12-31).
            page.fill('.wama-cat-wrap [data-f-role="recherche"]', 'ban')
            page.wait_for_selector('#assetGrid [data-bank-ask]', timeout=10000)
            page.wait_for_timeout(800)
            verdicts.append((not asked, f'rien ne part avant qu’on le demande ({asked})'))
            # Une majuscule corrigée est le même mot pour la barre : Entrée le cherche quand même.
            page.fill('.wama-cat-wrap [data-f-role="recherche"]', 'Banc')
            page.wait_for_timeout(800)
            page.fill('.wama-cat-wrap [data-f-role="recherche"]', 'banc')
            page.press('.wama-cat-wrap [data-f-role="recherche"]', 'Enter')
            page.wait_for_selector('#assetGrid .sr-card >> nth=2', timeout=10000)
            cards = page.query_selector_all('#assetGrid .sr-card')
            titles = [c.query_selector('h4 > span').inner_text().strip() for c in cards]
            counted = page.inner_text('.wama-cat-wrap .wama-filter-count')
            verdicts.append((titles == ['banc', 'lampe', 'bench'] and 'banc : 2' in counted and 'bench : 2' in counted,
                             f'le mot tapé puis sa traduction, sans doublon : {titles}, « {counted} »'))
            sent = len(asked)
            page.fill('.wama-cat-wrap [data-f-role="recherche"]', '')
            page.wait_for_function("() => !document.querySelector('#assetGrid .sr-card')", timeout=10000)
            page.fill('.wama-cat-wrap [data-f-role="recherche"]', 'banc')
            page.wait_for_selector('#assetGrid [data-bank-ask]', timeout=10000)
            verdicts.append((len(asked) == sent, 'le mot effacé puis retapé attend qu’on le demande de nouveau'))
            page.click('#assetGrid [data-bank-ask]')
            page.wait_for_selector('#assetGrid .sr-card >> nth=2', timeout=10000)
            cards = page.query_selector_all('#assetGrid .sr-card')
            verdicts.append((cards[0].query_selector('.wama-cat-media img') is not None, 'l’objet montre son image'))
            verdicts.append((cards[1].query_selector('img') is None
                             and cards[1].query_selector('.wama-cat-media > i.fas') is not None,
                             'sans image, il garde son icône'))
            cards[0].query_selector('.wama-cat-media').click()
            page.wait_for_selector('#wamaMediaPreviewModal.show', timeout=8000)
            shown = page.evaluate("() => { const im = document.querySelector('#wamaMediaPreviewModal img');"
                                  " return im ? im.src : ''; }")
            verdicts.append((shown == picture, 'la visionneuse ouvre l’image'))
            keep = [x for x in errors if not any(tok in x for tok in IGNORED_CONSOLE)]
            verdicts.append((not keep, f'console : {len(keep)} erreur(s) {keep[:1]}'))
        finally:
            browser.close()
    return _bilan(verdicts, 'constats')


def register_media_library_scenarios():
    from wama.common.services.nightly_tests import register
    register(id='media_library.bank_picture', app='media_library', stage='ui',
             description='Médiathèque : un objet 3D trouvé dans une médiathèque connectée montre son image '
                         'sur sa card et dans la visionneuse, avant tout import',
             run=lambda ctx: check_media_library_bank_picture(), timeout_s=120)
    register(id='media_library.connected_add', app='media_library', stage='ui',
             description='Médiathèque : un fichier de dossier connecté glissé sur la card d’ajout se '
                         'COPIE en tâche de fond (« en cours », puis rangé et dit), le fichier reste',
             run=lambda ctx: check_media_library_connected_add(), timeout_s=240)
    register(id='media_library.natures_3d', app='media_library', stage='ui',
             description='Médiathèque : les natures DÉRIVENT (A′) et un objet 3D se rend '
                         '(sonde glTF, visionneuse three, canvas libéré)',
             run=lambda ctx: check_media_library_natures_3d(), timeout_s=180)
    register(id='media_library.thumbnails', app='media_library', stage='ui',
             description='Médiathèque : la vignette est la brique commune, décidée par le TYPE '
                         'du fichier (une image, un avatar glTF), la même dans la fenêtre de sélection',
             run=lambda ctx: check_media_library_thumbnails(), timeout_s=180)
