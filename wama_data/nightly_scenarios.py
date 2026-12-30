"""
Les gestes nocturnes du monde Data (`nightly_tests.add_registrar`, inscrit par `apps.py:ready()`).

Le premier (2026-12-25) : la FENÊTRE d'un enregistrement sur le graphe commun (`timeseries_chart`). Aucune
page ne le porte encore — le Data Analyzer sera la première — : la brique est donc montée telle quelle, avec
l'axe réel et la route réelle, sur une page de WAMA qui n'a aucun graphe à elle.
"""
from __future__ import annotations

import json

#: Le témoin, au dossier Temp du compte de test ; retiré en sortie, par ce chemin-là seul.
WITNESS = 'wama_temoin_fenetre.wdat'
RATE, SECONDS, SPIKE = 100, 200, 12345

_MOUNT_JS = """async ([scripts, url, path, view]) => {
    let brick = null;
    const kept = window.WamaSurface;
    window.WamaSurface = {registerBrick: (k, d) => { brick = d; }};
    for (const src of scripts) await window.WamaApp.loadScript(src);
    window.WamaSurface = kept;
    const body = document.createElement('div');
    body.id = 'smoke-chart';
    body.style.cssText = 'position:fixed;left:40px;top:80px;width:1000px;height:420px;z-index:5000;background:#fff';
    document.body.appendChild(body);
    const axis = window.WamaAxis.create({duration: 300}), heard = {};
    window.__axis = axis;
    const mounted = brick.mount(body, {axis: () => axis, on: (k, fn) => { heard[k] = fn; },
        context: () => ({series: {window_url: url, path: path, view: view}})}, {});
    mounted.tools.style.cssText = 'position:fixed;left:40px;top:40px;z-index:5000';
    document.body.appendChild(mounted.tools);
}"""

#: La légende (`{libellé: valeur}`) et le milieu du tracé, en coordonnées d'écran.
_READ_JS = """() => { const root = document.querySelector('#smoke-chart .uplot'); if (!root) return null;
    const legend = {}; root.querySelectorAll('.u-legend .u-series').forEach(r => {
        legend[r.querySelector('.u-label').textContent] = r.querySelector('.u-value').textContent; });
    const o = root.querySelector('.u-over').getBoundingClientRect();
    return {legend, x: o.left, y: o.top + o.height / 2, w: o.width, time: window.__axis.time(),
            axes: root.querySelectorAll('.u-axis').length,
            busy: document.getElementById('smoke-chart').hasAttribute('aria-busy')}; }"""


def write_witness(path) -> None:
    """Deux flux de cadences et d'unités différentes, dont une pointe d'UN échantillon et une colonne de texte."""
    from wama.common.catalog.data_types import DataType

    from .containers import write
    from .core.temporal import Signal, SignalMeta, TemporalReferential
    speed = [{'timecode': i / RATE, 'value': 99.0 if i == SPIKE else float(i % 7), 'mode': 'auto'}
             for i in range(RATE * SECONDS)]
    heart = [{'timecode': i / 2, 'ecg': 0.5} for i in range(2 * SECONDS)]
    ref = TemporalReferential('temoin')
    for name, unit, rows in (('speed', {'value': 'm/s'}, speed), ('heart', {'ecg': 'mV'}, heart)):
        ref.add(Signal(SignalMeta(name=name, data_type=DataType.TIMESERIES, units=unit),
                       [r['timecode'] for r in rows], rows=lambda a, b, rows=rows: rows[a:b]))
    write(ref, path)


def check_timeseries_window(page_hook=None):
    """Zoomer, déplacer, placer la lecture sur la fenêtre d'un enregistrement — `(ok, détail)`."""
    from pathlib import Path

    from django.conf import settings
    from django.templatetags.static import static
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.services.ui_smoke import (BASE_URL, IGNORED_CONSOLE, _drop_new_sessions, _session_keys,
                                               _test_account_id, _test_session_key)
    from wama.common.services.ui_smoke_matching import _cookie

    token, uid = _test_session_key(), _test_account_id()
    if not (token and uid):
        raise SkipScenario('aucun compte de test disponible')
    before = _session_keys()
    rel = f'users/{uid}/temp/{WITNESS}'
    witness = Path(settings.MEDIA_ROOT) / rel
    witness.parent.mkdir(parents=True, exist_ok=True)
    witness.unlink(missing_ok=True)
    write_witness(witness)
    scripts = [static(s) for s in ('vendors/uplot-1.6.32/uPlot.iife.min.js', 'common/js/wama-axis.js',
                                   'common/js/surfaces/brick-timeseries-chart.js')]
    view = {'name': 'temoin', 'tracks': [{'stream': 'speed'}, {'stream': 'heart'}]}
    verdicts, asked, errors = [], [], []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 900})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                page.set_default_timeout(10000)
                page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                page.on('console', lambda m: errors.append(f'console: {m.text}') if m.type == 'error' else None)
                route = reverse('wama_data:window')

                def heard(response):
                    if route in response.url:
                        got = response.json() if response.status == 200 else {'error': f'HTTP {response.status}'}
                        asked.append(got)
                page.on('response', heard)
                if page_hook:
                    page_hook(page)
                page.goto(BASE_URL.rstrip('/') + '/common/journal/', wait_until='load', timeout=45000)
                page.add_style_tag(url=static('vendors/uplot-1.6.32/uPlot.min.css'))
                page.evaluate(_MOUNT_JS, [scripts, route, rel, view])

                def settle():
                    page.wait_for_timeout(500)
                    page.wait_for_function(
                        "() => !document.getElementById('smoke-chart').hasAttribute('aria-busy')")
                    page.wait_for_timeout(150)
                    return page.evaluate(_READ_JS), (asked[-1] if asked else {})

                def width(got):
                    w = got.get('window') or {}
                    return (w['t1'] - w['t0']) if w.get('t0') is not None else None

                state, got = settle()
                if not state:
                    return False, f"le graphe ne s'est pas dessiné — {json.dumps(got)[:200]} ; {errors[:2]}"
                bands = got['tracks']['speed']['meta']['bands']
                verdict(bands and not got['tracks']['heart']['meta']['bands'],
                        'le flux dense arrive en bande, le lent en échantillons')
                verdict(max(got['tracks']['speed']['columns']['value:max']) == 99.0, "la pointe d'un échantillon se voit")
                verdict(state['axes'] == 3, f"une échelle par unité ({state['axes']} axes)")
                verdict({'speed · value (m/s) max', 'heart · ecg (mV)'} <= set(state['legend']),
                        'la légende nomme le flux, la mesure et son unité')
                aside = page.evaluate('''() => { const e = document.querySelector('[data-chart="left-out"]');
                    return [e.hidden, e.textContent, e.title]; }''')
                verdict(not aside[0] and 'speed · mode' in aside[2], f'une colonne non tracée se dit ({aside[1]})')

                # Zoomer sur la pointe : l'instant sous le pointeur y reste, et la mesure devient brute.
                spike_t = SPIKE / RATE
                end = got['span'][1]
                x = state['x'] + state['w'] * spike_t / end
                page.mouse.move(x, state['y'])
                for _ in range(20):
                    page.mouse.wheel(0, -100)
                state, got = settle()
                seen = got['window']
                off = abs(seen['t0'] + (x - state['x']) / state['w'] * (width(got) or 0) - spike_t)
                pixel = end / state['w']                 # au départ, un pixel vaut 0,2 s : la visée ne fait pas mieux
                verdict(width(got) < 5 and off <= pixel,
                        f"la molette zoome sous le pointeur ({width(got):.2f} s, à {off:.2f} s près)")
                verdict(not got['tracks']['speed']['meta']['bands'] and 99.0 in got['tracks']['speed']['columns']['value'],
                        'de près, les échantillons réels')
                verdict(state['time'] == 0, "zoomer ne déplace pas la lecture")

                # Glisser : la fenêtre se déplace, la lecture ne bouge pas.
                held = seen['t0']
                page.mouse.down()
                page.mouse.move(x - 120, state['y'], steps=4)
                settle()                                 # la main s'arrête : le graphe est relu, donc reconstruit
                page.mouse.move(x - 200, state['y'], steps=4)
                page.mouse.up()
                state, got = settle()
                verdict(got['window']['t0'] > held and abs(width(got) - (seen['t1'] - seen['t0'])) < 1e-6,
                        'glisser déplace la fenêtre sans la retailler')
                verdict(state['time'] == 0, "la fin d'un glisser n'est pas un clic")

                # Un clic place la lecture ; hors du pointeur, la légende dit chaque flux à cet instant.
                here = got['window']
                page.mouse.click(state['x'] + state['w'] / 2, state['y'])
                page.mouse.move(5, 5)
                state, got = settle()
                middle = (here['t0'] + here['t1']) / 2
                verdict(abs(state['time'] - middle) < 0.05 * (here['t1'] - here['t0']),
                        f"un clic y amène la lecture ({state['time']:.2f} s)")
                empty = [k for k, v in state['legend'].items() if v in ('', '--')]
                verdict(not empty, f"à l'instant joué, chaque flux dit son échantillon le plus proche ({empty})")

                # La lecture sort de la fenêtre : la vue s'y recentre.
                page.evaluate('() => window.__axis.seek(20)')
                state, got = settle()
                verdict(got['window']['t0'] < 20 < got['window']['t1'], 'la vue suit la tête de lecture')
                empty = [k for k, v in state['legend'].items() if v in ('', '--')]
                verdict(not empty, f'une fenêtre relue garde sa légende ({empty})')

                # Une lecture qui avance plus vite que la fenêtre n'est large : la mesure arrive en route.
                heard_before = len(asked)
                page.evaluate('''async (step) => { for (let i = 0; i < 25; i++) {
                    window.__axis.seek(20 + i * step); await new Promise(r => setTimeout(r, 100)); } }''',
                              0.6 * (width(got) or 1))
                verdict(len(asked) - heard_before >= 2,
                        f'pendant la lecture, la fenêtre se relit sans attendre la pause ({len(asked) - heard_before})')
                settle()
                # Une lecture lente (une base de millions de lignes) : le geste ne les empile pas au serveur.
                at_once = page.evaluate('''async ([step, route]) => {
                    const real = window.fetch, wait = ms => new Promise(r => setTimeout(r, ms));
                    let now = 0, most = 0;
                    window.fetch = async (...a) => {
                        if (!String(a[0]).includes(route)) return real(...a);      // la page interroge aussi
                        most = Math.max(most, ++now); await wait(900);
                        try { return await real(...a); } finally { now--; } };
                    for (let i = 0; i < 20; i++) { window.__axis.seek(60 + i * step); await wait(100); }
                    window.fetch = real; return most; }''', [0.6 * (width(asked[-1]) or 1), route])
                verdict(at_once == 1, f'une seule lecture à la fois, même lente ({at_once})')
                settle()

                page.click('[data-chart="all"]')
                state, got = settle()
                verdict(abs(width(got) - (got['span'][1] - got['span'][0])) < 1e-6, "« tout voir » rend l'étendue")
                slices = len(got['tracks']['speed']['columns']['time'])
                page.evaluate("() => { document.getElementById('smoke-chart').style.width = '1400px'; }")
                state, got = settle()
                verdict(len(got['tracks']['speed']['columns']['time']) > slices,
                        f"un cadre agrandi relit la mesure à sa largeur ({slices} tranches, puis "
                        f"{len(got['tracks']['speed']['columns']['time'])})")
            finally:
                browser.close()
    finally:
        witness.unlink(missing_ok=True)
        _drop_new_sessions(before)
    kept = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdict(not kept, f'zéro erreur JS {kept[:2]}')
    missed = [text for ok, text in verdicts if not ok]
    return not missed, (f"{len(verdicts) - len(missed)}/{len(verdicts)} — " +
                        (' ; '.join(missed) if missed else ' ; '.join(text for _ok, text in verdicts)))[:1500]


def _simulated_computer(server, token, folder):
    """Un poste d'acquisition qui n'a pas l'heure (40 s de retard) et envoie une mesure à 50 Hz. Rend
    `(relais, couper)` : `couper` l'éteint sans prévenir, comme un câble débranché."""
    import math
    import threading
    import time

    from .relay import Progress, Relay
    clock, off, tell = (lambda: time.time() - 40), threading.Event(), Progress(server, token)
    relay = Relay(server, token, folder, name='simulateur', software='poste simulé', clock=clock)
    speed = relay.stream('vitesse', [('value', 'm/s')], rate=50)

    def measure():
        while not off.wait(0.02):
            speed.push(10 + math.sin(clock()), at=clock())

    def say():
        while not off.is_set():
            tell('listening', streams=[{'name': 'vitesse', 'computer': 'simulateur', 'count': speed._sequence}])
            off.wait(2)

    def cut():
        off.set()
        relay.failed = relay.failed or 'coupé'
    for work in (measure, say):
        threading.Thread(target=work, daemon=True).start()
    relay.start()
    return relay, cut


LSL_STREAM = 'EEG essai'


def _lsl_device():
    """Un vrai flux LSL sur cette machine, 4 voies à 100 Hz. Rend `(adresse, arrêter)`, ou `(None, None)` sans `pylsl`."""
    import socket
    import threading
    try:
        import pylsl
    except (ImportError, RuntimeError):
        return None, None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as way:
        way.connect(('192.0.2.1', 9))                   # rien n'est envoyé : le système dit seulement par quelle adresse il passerait
        address = way.getsockname()[0]
    outlet, off = pylsl.StreamOutlet(pylsl.StreamInfo(LSL_STREAM, 'EEG', 4, 100, 'float32', 'wama-essai')), threading.Event()

    def emit():
        rank = 0
        while not off.wait(0.01):
            rank += 1
            outlet.push_sample([rank, 0, 0, 0])
    threading.Thread(target=emit, daemon=True).start()
    return address, off.set


def _listen_by_address(page, address, faults):
    """« Appareil » : une adresse refusée dit quoi faire ; la bonne montre ses flux, WAMA les enregistre, « Terminer » finit."""
    page.click('[data-device-open]')
    page.select_option('[data-device-way]', 'lsl')
    found = page.locator('[data-device-found]')
    page.fill('[data-device-address]', '127.0.0.1')
    page.click('[data-device-search]')
    found.get_by_text('Cette adresse ne désigne pas un ordinateur du réseau').wait_for(timeout=15000)
    hidden = page.evaluate("() => { const z = document.querySelector('[data-live-sources]').closest('.wama-input-preview'); return z.scrollHeight - z.clientHeight; }")
    if hidden > 2:
        faults.append(f"« Appareil » : {hidden} px de ce qu'il faut lire sont cachés")
    if not address:
        page.click('[data-device-open]')
        return
    page.fill('[data-device-address]', address)
    page.click('[data-device-search]')
    found.locator('label', has_text=LSL_STREAM).wait_for(timeout=20000)
    page.click('[data-device-listen]')
    line = page.locator('[data-computers] [data-computer]', has_text=address)
    line.get_by_text(f'écoute — {LSL_STREAM}').wait_for(timeout=40000)
    page.wait_for_timeout(4000)
    line.get_by_text('Terminer').click()
    line.wait_for(state='detached', timeout=40000)


def _earlier_take(user):
    """Une prise de données d'un AUTRE poste, déjà finie : la page l'offre dès l'ouverture. Rend son jeton."""
    import os
    import time
    from pathlib import Path

    from django.conf import settings

    from wama.common.services import live_takes

    from .core.live_log import line
    now = time.time()
    data = b''.join(line(fact) for fact in ({'wlive': 1}, {'stream': {'name': 'pupille', 'columns': [['taille', 'mm']]}},
                                            {'clock': [now, now, 0.001]}, [0, 1, now, [3.2]], [0, 2, now + 0.5, [3.3]]))
    take = live_takes.open_take(user, [{'kind': 'data', 'label': 'casque', 'extension': '.wlive'}])
    live_takes.write_packet(user, take['take'], 1, 0, data)
    path = Path(settings.MEDIA_ROOT) / take['files'][0]['path']
    os.utime(path, (now - 3600, now - 3600))
    return take['take']


def _record_beside_a_computer(url, session, token, server, folder, faults, js_errors, earlier, device):
    """La page : ce qu'envoie le poste s'y voit arriver, une caméra s'enregistre en même temps ; une prise reprise
    PENDANT l'enregistrement reste sur la card, celle du poste qui se tait s'y ajoute APRÈS. Rend le verdict d'arrivée quand la page n'est pas la bonne, sinon None."""
    from playwright.sync_api import sync_playwright

    from wama.common.services import live_takes
    from wama.common.services.ui_smoke import _deplier_autour, _exiger_la_page
    from wama.common.services.ui_smoke_accounts import GL_ARGS, PAGE_TIMEOUT_MS
    from wama.common.services.ui_smoke_capture import JS_HELD, SOURCES_TAB
    from wama.common.services.ui_smoke_matching import _cookie
    from wama.common.services.ui_smoke_scenes import FAKE_CAMERA_ARGS
    relay, cut = _simulated_computer(server, token, folder)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=GL_ARGS + FAKE_CAMERA_ARGS)
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950}, permissions=['camera', 'microphone'])
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f'pageerror: {e}'[:200]))
                response = page.goto(url, wait_until='load', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, response, url)
                if wrong:
                    return wrong
                page.wait_for_selector('[data-live-sources][data-sources-wired]', state='attached')
                _deplier_autour(page, SOURCES_TAB)
                page.locator(SOURCES_TAB).first.click()
                page.locator('[data-take-live]', has_text='simulateur').wait_for(timeout=20000)
                page.locator('[data-computers]').get_by_text('simulateur : écoute — vitesse').wait_for(timeout=15000)
                _listen_by_address(page, device, faults)
                page.click('[data-source-add="camera"]')
                page.locator('[data-sources-list] [data-source]').first.wait_for(timeout=15000)
                page.click('[data-take-record]')
                page.wait_for_function("() => / sur WAMA/.test(document.querySelector('[data-take-note]').textContent)", timeout=20000)
                page.locator(f'[data-takes-kept] [data-take="{earlier}"]').get_by_text('Reprendre').click()
                page.wait_for_function(f'() => ({JS_HELD})().length === 1', timeout=30000)
                page.wait_for_timeout(3000)
                page.click('[data-take-record]')
                page.wait_for_function(f'() => ({JS_HELD})().length === 2', timeout=30000)
                page.screenshot(path=str(folder / 'recu.png'))
                cut()
                line = page.locator('[data-takes-kept] [data-take]', has_text='simulateur')
                line.wait_for(timeout=1000 * (live_takes.STILL_WRITING_S + 15))
                page.screenshot(path=str(folder / 'silence.png'))
                line.get_by_text('Reprendre').click()
                page.wait_for_function(f'() => ({JS_HELD})().length === 3', timeout=30000)
                with page.expect_response(lambda r: r.request.method == 'POST' and 'multipart/form-data'
                                          in (r.request.headers.get('content-type') or ''), timeout=60000) as added:
                    page.locator('[data-entry-add]').first.click()
                if added.value.status != 200:
                    faults.append(f"« Ajouter à la file » refusé : {added.value.text()[:200]}")
                page.wait_for_timeout(1500)
            finally:
                browser.close()
    finally:
        cut()
        relay._thread.join(35)
        relay._file.close()
    return None


def _the_base_of(card, folder, faults):
    """Le `.wdat` que le ▶ de cette card écrit, et ce qu'il doit dire : la mesure et la vidéo sur le même axe, alors que
    le poste avait 40 s de retard."""
    from types import SimpleNamespace

    from wama.common.services.assembly_process import assembly_step

    from .sources import load, probe
    ctx = SimpleNamespace(console=lambda text: None,
                          output_place=lambda ext, *, source_name: (source_name, str(folder / f'essai.{ext}')))
    made = assembly_step('output_file')(card, ctx)
    if not made['output_ref'].endswith('.wdat'):
        faults.append(f"la card donne {made['output_ref']}")
        return
    said, found = probe(folder / 'essai.wdat'), load(folder / 'essai.wdat')
    if 'pupille' not in found.names:
        faults.append(f'flux du .wdat : {found.names}')
    signal = found.get('vitesse')
    first, last = (t + found.offset('vitesse') for t in signal.span)
    if len(said.media) != 1 or not first < said.media[0]['offset'] < last:
        faults.append(f'la mesure va de {first:.1f} à {last:.1f} s, la vidéo commence à {said.media}')
    if signal.meta.losses or len(signal) < 100:
        faults.append(f'{len(signal)} mesure(s) reçue(s), {signal.meta.losses} perdue(s)')


def _the_take_of_the_device(user, takes_before, faults):
    """Ce que WAMA a gardé de l'appareil LSL : ses échantillons, à la suite et à leurs instants."""
    from pathlib import Path

    from django.conf import settings

    from wama.common.services import live_takes

    from .core.live_log import read_log
    for take in live_takes.takes_of(user):
        for file in take['files'] if take['take'] not in takes_before else ():
            for stream in read_log(Path(settings.MEDIA_ROOT) / file['path']).streams:
                if stream.name == LSL_STREAM:
                    ranks, lasts = [row[0] for row in stream.values(0, len(stream.times))], stream.times[-1] - stream.times[0]
                    if len(ranks) < 200 or ranks != [ranks[0] + i for i in range(len(ranks))] or not 0.5 < len(ranks) / 100 / lasts < 1.5:
                        faults.append(f'appareil LSL : {len(ranks)} échantillon(s) en {lasts:.1f} s, à trous')
                    return
    faults.append('la prise de l’appareil LSL est introuvable')


def check_live_data(app):
    """(ok, détail) — une expérimentation (2026-12-29) : un poste envoie ses mesures à WAMA par sa clé pendant que la
    page enregistre une caméra ; le poste se tait ; les deux prises font UNE card, et son ▶ un `.wdat`. Avant, un appareil LSL
    dont on donne l'adresse : WAMA l'écoute lui-même (2026-12-30)."""
    import shutil
    import tempfile
    from pathlib import Path

    from django.urls import reverse
    from wama.common.services import live_takes, sending_computers
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.services.ui_smoke import BASE_URL, _born_since, _drop_new_sessions, _garde_de_montage, _session_keys
    from wama.common.services.ui_smoke_accounts import _admin_session
    from wama.common.utils.port_fields import card_inputs
    from wama.common.utils.preview_registry import PreviewRegistry
    sessions_before, granted = _session_keys(), _admin_session()
    if granted is None:
        raise SkipScenario('compte de test absent')
    user, previous_tier, session = granted
    model, server = PreviewRegistry.get_model(app), BASE_URL.rstrip('/')
    known, faults, js_errors = set(model.objects.values_list('id', flat=True)), [], []
    takes_before = {t['take'] for t in live_takes.takes_of(user)}
    computers_before = set(user.sending_computers.values_list('pk', flat=True))
    _computer, key = sending_computers.issue(user, 'simulateur', 'poste simulé')
    device, silence = _lsl_device()
    folder, finished = Path(tempfile.mkdtemp(prefix='wama_live_data_')), False
    try:
        earlier = _earlier_take(user)
        with _garde_de_montage(app, 'live_data', model=model):
            wrong = _record_beside_a_computer(server + reverse(f'{app}:index'), session, key, server, folder, faults,
                                              js_errors, earlier, device)
            if wrong:
                return wrong
            if device:
                _the_take_of_the_device(user, takes_before, faults)
            born = list(model.objects.filter(id__in=_born_since(model, known)))
            if len(born) == 1 and len(card_inputs(born[0])) == 3:
                _the_base_of(born[0], folder, faults)
            else:
                faults.append(f'une prise en trois sources → {[len(card_inputs(card)) for card in born]} fichier(s) par card')
        finished = True
    finally:
        from wama.accounts.permissions import set_account_tier
        for take in live_takes.takes_of(user):
            if take['take'] not in takes_before:
                live_takes.discard_take(user, take['take'])
        if silence:
            silence()
        user.sending_computers.exclude(pk__in=computers_before).delete()
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
        if finished and not faults:             # un passage interrompu garde ses images : elles disent où
            shutil.rmtree(folder, ignore_errors=True)
    if js_errors:
        faults.append(f'erreurs JS : {js_errors[:4]}')
    return (not faults), ' · '.join([*faults, f'images : {folder}'] if faults else [
        ('un appareil LSL trouvé par son adresse, enregistré et terminé depuis la page' if device else '`pylsl` absent : appareil LSL non joué'),
        'mesures reçues sous les yeux de la page, caméra enregistrée en même temps, une prise reprise pendant, une après → une card, un '
        '.wdat où les deux sont à leur heure'])


def register_scenarios() -> None:
    from django.urls import reverse

    from wama.common.services.nightly_tests import register
    from wama.common.services.ui_smoke import check_app_page
    register(id='data.formats.ui', app='common', stage='ui', timeout_s=120, vram_gb=0.0,
             description='Page des formats de données : HTTP 200, zéro erreur console JS, une fiche rendue',
             run=lambda ctx: check_app_page('common', reverse('wama_data:formats_catalog'),
                                            selector='#dataFormatsGrid .wama-cat-card', page='data.formats'))
    from wama.common.app_registry import APP_CATALOG, app_live_sources
    for app in APP_CATALOG:
        if app_live_sources(app) and 'dataset' in (APP_CATALOG[app].get('input_types') or ()):
            register(id=f'{app}.live_data', app=app, stage='ui', timeout_s=240, vram_gb=0.0,
                     description=("Expérimentation : un appareil LSL trouvé par son adresse, enregistré, terminé ; "
                                  "un poste envoie ses mesures pendant que la page filme, puis se tait ; "
                                  "une seule card, un .wdat où mesures et vidéo sont à leur heure"),
                     run=lambda ctx, app=app: check_live_data(app))
    register(
        id='wama_data.timeseries_window', app='wama_data', stage='ui',
        description=("Courbes d'un enregistrement (WAMA Data) : deux flux de cadences différentes sur un graphe, "
                     "une échelle par unité ; la molette zoome sous le pointeur jusqu'aux échantillons réels, "
                     "glisser déplace, un clic place la lecture, la vue suit la tête de lecture"),
        run=lambda ctx: check_timeseries_window(),
        timeout_s=120, vram_gb=0.0,
    )
