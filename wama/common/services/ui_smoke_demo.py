"""
Scénarios nocturnes `ui` — les DÉMONSTRATIONS REJOUÉES (`services/demo_replay.py`, 2026-12-27).

Un scénario par démonstration déclarée (`<app>.demo.<id>`), sans une ligne par app ici. Il ouvre la page de la
démonstration comme un utilisateur connecté et laisse le LECTEUR la jouer, plus vite : ce qui est mesuré est donc
ce que l'on verra. Une étape dont la cible a disparu, un effet qui n'arrive plus, et la démonstration rougit au
matin au lieu d'être découverte fausse devant un public.

CE QU'IL EXIGE : chaque cible et chaque `shows` à l'écran, la fin atteinte, aucune erreur JS, et aucune requête qui
écrit partie de la page. Puis le retour au début, qui remet la page à son départ : elle se REJOUE en entier. Enfin les
commandes : le clavier du transport, une pause demandée pendant une attente, le bouton d'étape, Échap qui rend la
page ordinaire.

Filmé par `/video-gestes` sous le même id, à la vitesse que dit `WAMA_DEMO_SPEED` (1 pour une vidéo).
"""
import os

from .demo_replay import PARAM, READ_METHODS, DemoNotReady, all_demos, prepare
from .nightly_tests import SkipScenario, register
from .ui_smoke import BASE_URL, _exiger_la_page, _test_session_key
from .ui_smoke_matching import _cookie

SPEED_ENV = 'WAMA_DEMO_SPEED'
NIGHT_SPEED = 6.0


def check_demo(demo, speed: float = 0.0, shots: str = ''):
    """Joue `demo` jusqu'au bout. (ok, détail). `shots` : un dossier où garder une image par étape."""
    from playwright.sync_api import sync_playwright
    speed = speed or float(os.environ.get(SPEED_ENV) or NIGHT_SPEED)
    try:
        prepare(demo)
    except DemoNotReady as said:
        return False, f'préparation : {said}'
    token = _test_session_key(demo.app)
    if not token:
        raise SkipScenario('aucun compte de test disponible')
    errors, written = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1500, 'height': 1000})
            context.add_cookies(_cookie(token))
            page = context.new_page()
            # Après Échap, la page ordinaire écrit ce qu'elle veut : elle n'est plus la démonstration.
            replaying = lambda: f'{PARAM}={demo.id}' in page.url    # noqa: E731
            page.on('pageerror', lambda e: replaying() and errors.append(str(e)[:160]))
            page.on('request', lambda r: r.method not in READ_METHODS and replaying()
                    and written.append(f'{r.method} {r.url}'))
            response = page.goto(BASE_URL.rstrip('/') + demo.url, wait_until='load', timeout=60000)
            refused = _exiger_la_page(page, response, demo.url.partition('?')[0])
            if refused:
                return refused
            if not page.evaluate('() => !!window.WamaDemo'):
                return False, "la page n'a pas monté le lecteur"
            page.wait_for_function('() => WamaDemo.axis()', timeout=30000)
            page.evaluate('s => WamaDemo.axis().setSpeed(s)', speed)
            budget = demo.duration / speed + 2 * len(demo.steps) + 100   # l'attente d'un serveur froid
            state, seen, waited = {}, set(), 0.0
            # Une image par étape, prise quand son geste a eu son effet.
            starts = [sum(s.duration for s in demo.steps[:n]) for n in range(len(demo.steps))]
            while waited < budget:
                state = page.evaluate('() => WamaDemo.state()')
                step = state['step']
                if (shots and step and step not in seen and not state['busy']
                        and state['time'] >= starts[step - 1] + 0.6 * demo.steps[step - 1].duration):
                    seen.add(step)
                    page.screenshot(path=os.path.join(shots, f'step_{step:02d}.png'))
                if state['ended'] or not state['ready']:
                    break
                page.wait_for_timeout(100)
                waited += 0.1
            if shots:
                page.screenshot(path=os.path.join(shots, 'step_end.png'))
            verdicts = [
                (state.get('ready'), 'la page porte les cards préparées'),
                (state.get('ended'), f"jouée jusqu'au bout (étape {state.get('step')}/{len(demo.steps)})"),
                (not state.get('missing'), f"toutes les cibles à l'écran {state.get('missing') or ''}".strip()),
            ]
            if state.get('ended'):
                verdicts += [_back_to_start(page), _again(page, budget), _back_to_start(page),
                             _commands(page, len(demo.steps), demo.steps[0].duration)]
            verdicts += [(not written, f"aucune écriture partie de la page {written or ''}".strip()),
                         (not errors, f"aucune erreur JS {errors or ''}".strip())]
        finally:
            browser.close()
    missed = [said for ok, said in verdicts if not ok]
    if missed:
        return False, 'en défaut : ' + ' ; '.join(missed)
    return True, f'{len(verdicts)}/{len(verdicts)} : ' + ' ; '.join(said for _ok, said in verdicts)


def _back_to_start(page):
    """Revenir au début remet la page à son départ : rien d'ouvert, la première étape."""
    page.evaluate('() => { WamaDemo.axis().pause(); WamaDemo.axis().seek(0); }')
    try:
        page.wait_for_function("""() => { const s = WamaDemo.state();
            return !s.busy && s.step === 1 && !s.ended && !document.querySelector('.modal.show'); }""", timeout=20000)
    except Exception:
        return False, f"le retour au début ne remet pas la page ({page.evaluate('() => WamaDemo.state()')})"
    return True, 'le retour au début remet la page à son départ'


def _again(page, budget):
    """Rejouée depuis ce retour : une section restée ouverte, un champ non remis s'y verraient."""
    page.evaluate('() => WamaDemo.axis().play()')
    try:
        page.wait_for_function('() => WamaDemo.state().ended', timeout=budget * 1000)
    except Exception:
        return False, f"rejouée, elle n'atteint pas la fin ({page.evaluate('() => WamaDemo.state()')})"
    missing = page.evaluate('() => WamaDemo.state().missing')
    return not missing, f"rejouée, mêmes cibles à l'écran {missing or ''}".strip()


def _commands(page, steps, second):
    """De vraies frappes, sur la page remise au départ et en pause. `second` : l'instant de la deuxième étape."""
    def reaches(test):
        try:
            page.wait_for_function('() => { const s = window.WamaDemo && WamaDemo.state(); return %s; }' % test,
                                   timeout=20000)
            return True
        except Exception:
            return False
    page.evaluate('() => WamaDemo.axis().setSpeed(1)')
    page.keyboard.press('Space')
    missed = [] if reaches('s.time > 0.3') else ['Espace ne lance pas la lecture']
    page.keyboard.press('Space')
    page.wait_for_timeout(300)
    held = page.evaluate('() => WamaDemo.state().time')
    page.wait_for_timeout(600)
    if page.evaluate('() => WamaDemo.state().time') != held:
        missed.append('Espace ne met pas en pause')
    if steps > 1:
        # Revenir en arrière de la deuxième étape ouvre une attente ; une pause demandée là doit tenir.
        page.evaluate('n => WamaDemo.axis().seek(n)', second)
        reaches('s.step === 2 && !s.busy')
        waiting = page.evaluate("""() => { const a = WamaDemo.axis(); a.play(); a.seek(0);
            const busy = WamaDemo.state().busy; a.toggle(); return busy; }""")
        page.wait_for_timeout(1500)
        if not waiting or page.evaluate('() => WamaDemo.state().time') > 0.05:
            missed.append(f'une pause demandée pendant une attente ne tient pas (attente : {waiting})')
        page.click('.wama-demo [data-transport="step-fwd"]')
        if not reaches('s.step === 2 && !s.busy'):
            missed.append("le bouton d'étape n'avance pas d'une étape")
    page.keyboard.press('Escape')
    if not reaches("!s && !location.search && document.readyState === 'complete' && !document.body.inert"):
        missed.append('Échap ne rend pas la page ordinaire')
    said = "clavier et boutons (lecture, pause, étape suivante, quitter)"
    return not missed, f"{said} : {' ; '.join(missed)}" if missed else said


def register_demo_scenarios():
    for demo in all_demos():
        register(id=f'{demo.app}.demo.{demo.id}', app=demo.app, stage='ui',
                 description=f'Démonstration « {demo.title} » rejouée en entier par le lecteur de la page',
                 run=lambda ctx, demo=demo: check_demo(demo), timeout_s=240)
