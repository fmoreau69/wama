"""Scénario nocturne `ui` — la CAPTURE caméra / micro / écran (`common/js/wama-capture.js`, 2026-10-26).

Pourquoi au navigateur : la brique n'agit que dans une page servie, sur un vrai périphérique. Ses
tests V8 (`tests_capture`) tiennent le contrat ; ce scénario tient les CONSOMMATEURS, avec la caméra
et le micro SIMULÉS de Chromium :
  1. la DICTÉE de l'assistant (accueil) ouvre UN micro, l'arrêt le rend ;
  2. le SPEAK du transcriber écoute et ENREGISTRE (même flux) ; l'arrêt remplit le port « En direct »
     de la card sans rien envoyer, « Ajouter à la file » envoie l'audio à `save_realtime` (geste
     explicite, 2026-11-29) — envoi intercepté et refusé : aucune card n'est créée ;
  3. le temps réel du FACE ANALYZER liste les caméras par leur nom, s'y connecte avec UN seul flux
     (la demande des noms ne reste plus ouverte) et le rend en quittant la page (`pagehide`) ;
  4. PLUSIEURS SOURCES à la fois (2026-12-28) : micro, caméra et partage d'écran RÉEL du navigateur, un
     fichier lisible par source, de même durée, et tout rendu à l'arrêt.
Les transcriptions sont rendues vides sans atteindre le service vocal. Zéro erreur JS.
L'enregistrement de la médiathèque est gardé par `synthesizer.voice_library_pick` (jusqu'au WAV) et
les mains par `common.scene.<clé>.ui` : ils ne se répètent pas ici.
⚠ Le compte de test reçoit le niveau administrateur le temps du passage (accès au Face Analyzer).
"""
from .ui_smoke import BASE_URL, console_text, _drop_new_sessions, _exiger_la_page, _session_keys
from .ui_smoke_accounts import GL_ARGS, PAGE_TIMEOUT_MS, _admin_session
from .ui_smoke_matching import _cookie
from .ui_smoke_scenes import FAKE_CAMERA_ARGS

#: Compte les flux ouverts par la page et leurs pistes encore vivantes, sans rien changer.
JS_COUNT_STREAMS = """(() => {
  const md = navigator.mediaDevices; if (!md || window.__wamaStreams) return;
  const streams = [], real = md.getUserMedia.bind(md);
  window.__wamaStreams = { calls: 0,
    live: () => streams.flatMap(s => s.getTracks()).filter(t => t.readyState === 'live').length };
  md.getUserMedia = c => { window.__wamaStreams.calls++; return real(c).then(s => { streams.push(s); return s; }); };
})()"""
#: Une session de trois sources ; chaque fichier est RELU par le navigateur (une image décodée, un son
#: décodé) : un fichier qui a une taille peut être illisible.
JS_SESSION = """async () => {
  const s = await WamaCapture.session([{kind: 'microphone'}, {kind: 'camera'}, {kind: 'screen'}]);
  const streams = s.sources().map(x => x.stream);
  s.start(); await new Promise(r => setTimeout(r, 2500));
  const files = await s.stop();
  const read = async f => {
    if (f.kind === 'microphone') {
      const audio = await new AudioContext().decodeAudioData(await f.blob.arrayBuffer());
      return audio.duration > 1;
    }
    const v = document.createElement('video'); v.muted = true; v.src = URL.createObjectURL(f.blob);
    await new Promise((ok, ko) => { v.onloadeddata = ok; v.onerror = () => ko(new Error(f.id + ' illisible')); });
    return v.videoWidth > 0;
  };
  const out = [];
  for (const f of files) out.push({id: f.id, label: f.label, seconds: f.seconds, lost: f.lost, readable: await read(f)});
  return {files: out, live: streams.flatMap(x => x.getTracks()).filter(t => t.readyState === 'live').length};
}"""
JS_STREAMS = "window.__wamaStreams ? {calls: window.__wamaStreams.calls, live: window.__wamaStreams.live()} : null"


def check_capture():
    """(ok, détail) des trois consommateurs de la capture."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario("compte de test absent")
    user, previous_tier, session = granted
    base = BASE_URL.rstrip('/')
    urls = {'home': reverse('home'), 'transcriber': reverse('transcriber:index'),
            'face': reverse('wama_lab:face_analyzer:realtime')}
    save_realtime = reverse('transcriber:save_realtime')
    faults, steps, js_errors, saved = [], [], [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=GL_ARGS + FAKE_CAMERA_ARGS)
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950},
                                          permissions=['camera', 'microphone'])
                ctx.add_cookies(_cookie(session.session_key))
                ctx.add_init_script(JS_COUNT_STREAMS)
                ctx.route('**/api/stt/**', lambda r: r.fulfill(json={'text': '', 'engine': 'local'}))
                # L'avis de fin de tour (2026-10-28), demandé dès le préchauffage : simulé comme la
                # transcription — le geste ne dépend pas du service vocal.
                ctx.route('**/api/end-of-turn/**', lambda r: r.fulfill(
                    json={'available': False, 'complete': None, 'probability': None}))
                ctx.route('**' + save_realtime,
                          lambda r: (saved.append(len(r.request.post_data_buffer or b'')),
                                     r.fulfill(json={'ok': False})))

                def open_page(key):
                    page = ctx.new_page()
                    page.on('pageerror', lambda e: js_errors.append(f"{key} pageerror: {e}"[:200]))
                    page.on('console', lambda m: js_errors.append(f"{key} console: {console_text(m)}"[:200])
                            if m.type == 'error' else None)
                    url = base + urls[key]
                    resp = page.goto(url, wait_until='load', timeout=PAGE_TIMEOUT_MS)
                    wrong = _exiger_la_page(page, resp, url)
                    page.wait_for_timeout(2500)
                    return page, wrong

                # 1. La dictée de l'assistant.
                page, wrong = open_page('home')
                if wrong:
                    return wrong
                page.click('[data-assistant-mic]')
                page.wait_for_timeout(1500)
                state, during = page.evaluate('WamaAssistantListen.state()'), page.evaluate(JS_STREAMS)
                page.evaluate('WamaAssistantListen.stop()')
                page.wait_for_timeout(500)
                after = page.evaluate(JS_STREAMS)
                if state['mode'] != 'dictation' or during != {'calls': 1, 'live': 1} or after['live']:
                    faults.append(f"dictée : état {state}, flux {during} puis {after}")
                else:
                    steps.append('dictée : un micro ouvert puis rendu')

                # 4. Plusieurs sources à la fois, sur la même page.
                took = page.evaluate(JS_SESSION)
                files = took['files']
                spread = max(f['seconds'] for f in files) - min(f['seconds'] for f in files)
                if [f['id'] for f in files] != ['microphone-1', 'camera-2', 'screen-3'] or took['live'] \
                        or spread > 0.25 or any(f['lost'] or not f['readable'] or not f['label'] for f in files):
                    faults.append(f"plusieurs sources : {took}")
                else:
                    steps.append(f"trois sources à la fois ({', '.join(f['label'] for f in files)}), "
                                 f"un fichier lisible chacune, {round(spread * 1000)} ms d'écart de durée")
                page.close()

                # 2. Le Speak du transcriber : écouter, enregistrer — l'arrêt REMPLIT le port « En
                # direct » sans rien envoyer (le geste explicite, 2026-11-29) ; « Ajouter à la file »
                # de la card envoie l'enregistrement.
                page, wrong = open_page('transcriber')
                if wrong:
                    return wrong
                add = ("document.getElementById('transcriber-speak-btn')"
                       ".closest('[data-wama-ports]').querySelector('[data-entry-add]')")
                empty_add = page.evaluate(f"({add}).disabled")
                page.evaluate("document.getElementById('transcriber-speak-btn').click()")
                page.wait_for_timeout(2500)
                during = page.evaluate(JS_STREAMS)
                page.evaluate("document.getElementById('transcriber-speak-btn').click()")
                page.wait_for_timeout(3000)
                after = page.evaluate(JS_STREAMS)
                sent_at_stop = list(saved)
                held_add = page.evaluate(f"({add}).disabled")
                page.evaluate(f"({add}).click()")
                page.wait_for_timeout(2000)
                if during != {'calls': 1, 'live': 1} or after['live'] or sent_at_stop \
                        or not empty_add or held_add or not (saved and saved[-1] > 1000):
                    faults.append(f"Speak : flux {during} puis {after}, envoi à l'arrêt {sent_at_stop}, "
                                  f"« Ajouter » grisé vide {empty_add} / rempli {held_add}, "
                                  f"envoi au clic {saved[len(sent_at_stop):]}")
                else:
                    steps.append(f"Speak : rien d'envoyé à l'arrêt, « Ajouter » actif une fois "
                                 f"enregistré, envoi au clic ({saved[-1]} octets), micro rendu")
                # La réponse simulée refuse l'ajout : la card dit son échec en toast (une erreur
                # « console » n'en vient pas), aucune card n'est créée.
                page.close()

                # 3. Le temps réel du Face Analyzer.
                page, wrong = open_page('face')
                if wrong:
                    return wrong
                page.wait_for_timeout(2500)
                cameras = page.evaluate("[...document.querySelectorAll('#cameraSelect option')]"
                                        ".map(o => o.textContent.trim())")
                status = page.evaluate("document.getElementById('connectionStatus').textContent.trim()")
                during = page.evaluate(JS_STREAMS)
                page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted: true}))")
                page.wait_for_timeout(300)
                after = page.evaluate(JS_STREAMS)
                if not cameras or status != 'Connecté' or during['live'] != 1 or after['live']:
                    faults.append(f"Face Analyzer : caméras {cameras}, statut « {status} », flux {during} "
                                  f"puis {after} après pagehide")
                else:
                    steps.append(f"Face Analyzer : {len(cameras)} caméra(s) nommée(s), un flux, rendu au pagehide")
                page.close()
            finally:
                browser.close()
    finally:
        from wama.accounts.permissions import set_account_tier
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


SOURCES_TAB = '[data-port-tab="sources"]'
#: Les fichiers que tient le port de travail désigné par l'onglet « En direct ».
JS_HELD = """() => WamaApp.inputEntries(document.getElementById(
  document.querySelector('[data-live-sources]').dataset.liveTarget)).map(e => e.name)"""


def _record_twice(url, session, kinds, names, faults, js_errors):
    """Le parcours navigateur de `check_live_sources` : une prise ajoutée à la file, puis une prise dont la page
    se ferme et que l'on reprend. Rend le verdict d'arrivée quand la page n'est pas la bonne, sinon None."""
    from playwright.sync_api import sync_playwright

    from wama.common.services import live_takes

    from .ui_smoke import _deplier_autour
    with sync_playwright() as p:
        browser = p.chromium.launch(args=GL_ARGS + FAKE_CAMERA_ARGS)
        try:
            ctx = browser.new_context(viewport={'width': 1500, 'height': 950}, permissions=['camera', 'microphone'])
            ctx.add_cookies(_cookie(session.session_key))
            ctx.add_init_script(JS_COUNT_STREAMS)

            def open_page():
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f'pageerror: {e}'[:200]))
                response = page.goto(url, wait_until='load', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, response, url)
                if not wrong:
                    page.wait_for_selector('[data-live-sources][data-sources-wired]', state='attached')
                return page, wrong

            def sources_tab(page):
                _deplier_autour(page, SOURCES_TAB)
                page.locator(SOURCES_TAB).first.click()

            def recording(page):
                sources_tab(page)
                for kind, name in zip(kinds, names):
                    held = page.locator('[data-sources-list] [data-source]').count()
                    page.click(f'[data-source-add="{kind}"]')
                    page.locator('[data-sources-list] [data-source]').nth(held).wait_for(timeout=15000)
                    page.locator('[data-source-name]').nth(held).fill(name)
                page.click('[data-take-record]')
                page.wait_for_function("() => document.querySelector('.wama-source.is-recording') && "
                                       "/ sur WAMA/.test(document.querySelector('[data-take-note]').textContent)",
                                       timeout=20000)
                page.wait_for_timeout(2500)

            page, wrong = open_page()
            if wrong:
                return wrong
            recording(page)
            page.click('[data-take-record]')
            page.wait_for_function(f'() => ({JS_HELD})().length === {len(kinds)}', timeout=30000)
            with page.expect_response(lambda r: r.request.method == 'POST' and 'multipart/form-data'
                                      in (r.request.headers.get('content-type') or ''), timeout=60000) as added:
                page.locator('[data-entry-add]').first.click()
            if added.value.status != 200:
                faults.append(f"« Ajouter à la file » refusé : {added.value.text()[:200]}")
            page.wait_for_timeout(1500)
            # La page se ferme en pleine prise : ce que WAMA a reçu se retrouve à la réouverture.
            page, _wrong = open_page()
            recording(page)
            page.close(run_before_unload=False)
            page, _wrong = open_page()
            sources_tab(page)
            line = page.locator('[data-takes-kept] [data-take]')
            if line.count():
                faults.append('une prise encore écrite il y a un instant est proposée')
            page.wait_for_timeout(1000 * (live_takes.STILL_WRITING_S + 1))
            page.reload(wait_until='load')
            sources_tab(page)
            line.first.wait_for(timeout=15000)
            line.first.get_by_text('Reprendre').click()
            page.wait_for_function(f'() => ({JS_HELD})().length === {len(kinds)}', timeout=30000)
        finally:
            browser.close()
    return None


def check_live_sources(app):
    """(ok, détail) — une app qui ENREGISTRE des sources (`app_registry.app_live_sources`, 2026-12-28), du
    premier clic à la card : deux sources ajoutées et nommées, enregistrées ensemble, désignées sur le port de
    travail, « Ajouter à la file » → UNE card qui porte les deux fichiers ; puis la page FERMÉE en pleine prise,
    et la prise retrouvée à la réouverture (« Reprendre »)."""
    from pathlib import Path

    from django.urls import reverse

    from wama.common.app_registry import app_live_sources
    from wama.common.services import live_takes
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.port_fields import card_inputs
    from wama.common.utils.preview_registry import PreviewRegistry

    from .ui_smoke import _born_since, _garde_de_montage

    sessions_before, granted = _session_keys(), _admin_session()
    if granted is None:
        raise SkipScenario('compte de test absent')
    user, previous_tier, session = granted
    model, url = PreviewRegistry.get_model(app), BASE_URL.rstrip('/') + reverse(f'{app}:index')
    known = set(model.objects.values_list('id', flat=True))
    takes_before = {t['take'] for t in live_takes.takes_of(user)}
    kinds = [k for k in app_live_sources(app) if k != 'screen'][:2]       # l'écran se choisit au navigateur
    names, faults, js_errors = [f'Témoin {k}' for k in kinds], [], []
    try:
        with _garde_de_montage(app, 'live_sources', model=model):
            wrong = _record_twice(url, session, kinds, names, faults, js_errors)
            if wrong:
                return wrong
            # La card se lit une fois Playwright refermé (l'ORM refuse de tourner dans sa boucle).
            born = list(model.objects.filter(id__in=_born_since(model, known)))
            files = [[Path(v.name).stem for _port, v in card_inputs(card) if hasattr(v, 'path')] for card in born]
            if len(files) != 1 or len(files[0]) != len(kinds) or not all(
                    any(kind in name for name in files[0]) for kind in kinds):
                faults.append(f'une prise de {len(kinds)} sources → {files}')
    finally:
        from wama.accounts.permissions import set_account_tier
        for take in live_takes.takes_of(user):
            if take['take'] not in takes_before:
                live_takes.discard_take(user, take['take'])
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f'erreurs JS : {js_errors[:4]}')
    return (not faults), ' · '.join(faults or [
        f'{len(kinds)} sources enregistrées ensemble → une card de {len(kinds)} fichiers ; page fermée en pleine '
        'prise, prise reprise'])


def register_capture_scenarios():
    """Enregistre `common.capture.ui`, et `<app>.live_sources` pour chaque app qui enregistre des sources."""
    from wama.common.app_registry import APP_CATALOG, app_live_sources
    from wama.common.services.nightly_tests import register
    for app in APP_CATALOG:
        if app_live_sources(app):
            register(
                id=f'{app}.live_sources', app=app, stage='ui',
                description=("Sources enregistrées en direct : ajoutées, nommées, enregistrées ensemble, une seule "
                             "card qui porte un fichier par source ; page fermée en pleine prise, prise retrouvée"),
                run=lambda ctx, app=app: check_live_sources(app),
                timeout_s=240, vram_gb=0.0,
            )
    register(
        id='common.capture.ui', app='common', stage='ui',
        description=("Capture caméra / micro / écran (brique commune) : trois sources à la fois, un fichier "
                     "lisible chacune ; la dictée de l'assistant, le Speak du "
                     "transcriber (l'arrêt remplit la card, « Ajouter à la file » envoie) et le Face "
                     "Analyzer ouvrent leur "
                     "périphérique simulé et le rendent — un seul flux chacun, zéro erreur JS"),
        run=lambda ctx: check_capture(),
        timeout_s=240, vram_gb=0.0,
    )
