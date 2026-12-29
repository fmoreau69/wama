"""Scénario nocturne `ui` — la file « Propositions à valider » d'une page de registre
(`common/_proposals_queue.html` + `common/js/wama-proposals.js`), telle qu'un administrateur la VOIT.

Né le 2026-12-24 (Fabien : « J'ai validé onnx2torch, mais je n'ai rien eu à accepter ») : valider
une librairie lui faisait accepter une exigence non tenue (`unmet_requirements`) et une installation
sans dépendances, sans que la file le dise. Le plan du serveur porte désormais `accepts`
(`proposals.plan`, crochet `ManifestKind.accepts`) et la file l'affiche ; aucun test Python ne voit
ce rendu (ils lisent le plan, pas la page).

CE QU'IL MESURE, en geste d'administrateur sur le registre des librairies :
  1. une proposition qui fait accepter quelque chose montre « En validant, vous acceptez : » et
     chacune de ses phrases, échappées (une phrase porteuse de balises reste du texte) ;
  2. une proposition qui n'accepte rien ne montre aucun bloc ;
et zéro erreur JS, aucune décision envoyée (la page ne fait que LIRE).

La file est SERVIE par le scénario (`page.route` sur la liste, la décision interceptée) : rien
n'est écrit au magasin des propositions ni au registre, et le geste ne dépend pas de ce qui attend
une décision ce soir-là. Le niveau administrateur est PRÊTÉ au compte de test et rendu ensuite
(`ui_smoke_accounts._admin_session`).
"""
import json
import re

from .ui_smoke import BASE_URL, console_text, _drop_new_sessions, _exiger_la_page, _session_keys
from .ui_smoke_accounts import PAGE_TIMEOUT_MS, _admin_session
from .ui_smoke_matching import _cookie

#: Une phrase porteuse de balises : la file doit l'afficher comme TEXTE.
MARKUP_SENTENCE = "exigence non tenue : <b>onnx-weekly</b>"
PROBE = [
    {'id': 0, 'kind': 'library', 'key': 'wama-probe-accepts', 'origin': 'ui_smoke_proposals',
     'filled': ['body'], 'divergences': [], 'errors': [],
     'accepts': [MARKUP_SENTENCE, "installée sans ses dépendances (`no_deps`)"]},
    {'id': 0, 'kind': 'library', 'key': 'wama-probe-plain', 'origin': 'ui_smoke_proposals',
     'filled': ['body'], 'divergences': [], 'errors': [], 'accepts': []},
    # Rien à combler, une version REMPLACÉE (`ManifestKind.revise`, 2026-12-29) : elle se valide.
    {'id': 0, 'kind': 'library', 'key': 'wama-probe-revised', 'origin': 'ui_smoke_proposals', 'filled': [],
     'revised': [{'path': 'body.install.environments.probe', 'current': 'lib==1.0', 'proposed': 'lib==2.0'}],
     'divergences': [], 'errors': [], 'accepts': []},
]

JS_RENDERED = """() => [...document.querySelectorAll('[data-wama-proposals-list] > div')].map(item => {
    const block = [...item.querySelectorAll('div')].find(d => /En validant, vous acceptez/.test(d.textContent));
    return {
        key: (item.querySelector('code') || {}).textContent || '',
        block: !!block,
        lines: block ? [...block.querySelectorAll('li')].map(li => li.textContent) : [],
        markup: block ? block.querySelectorAll('li b').length : 0,
        text: item.textContent,
        offered: !!item.querySelector('[data-decision="apply"]:not([disabled])'),
    };
})"""


def check_proposals_accepts():
    """(ok, détail) — ce que valider fait accepter, rendu dans la file d'un registre."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    url = f"{BASE_URL.rstrip('/')}{reverse('model_manager:libraries_catalog')}"
    list_path = reverse('model_manager:api_manifest_proposals')
    decide_path = reverse('model_manager:api_manifest_proposal_decide')
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario("compte de test absent")
    user, previous_tier, session = granted
    faults, steps, js_errors, decisions = [], [], [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                page.on('console', lambda m: js_errors.append(f"console: {console_text(m)}"[:200])
                        if m.type == 'error' else None)
                page.route(lambda u: decide_path in u,
                           lambda route: (decisions.append(route.request.url), route.abort()))
                page.route(lambda u: list_path in u and decide_path not in u,
                           lambda route: route.fulfill(
                               status=200, content_type='application/json',
                               body=json.dumps({'proposals': PROBE, 'backends': [], 'can_decide': True})))
                resp = page.goto(url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, url)
                if wrong:
                    return wrong
                page.wait_for_selector('[data-wama-proposals]:not(.d-none)', timeout=15000)
                rendered = {r['key']: r for r in page.evaluate(JS_RENDERED)}

                said = rendered.get('wama-probe-accepts') or {}
                if not said.get('block'):
                    faults.append("la proposition qui fait accepter n'affiche pas « En validant, vous acceptez »")
                elif said.get('lines') != PROBE[0]['accepts']:
                    faults.append(f"phrases affichées {said.get('lines')} ≠ plan {PROBE[0]['accepts']}")
                elif said.get('markup'):
                    faults.append("une phrase du plan a été rendue en HTML, pas en texte")
                else:
                    steps.append(f"{len(said['lines'])} phrases acceptées, en texte")

                plain = rendered.get('wama-probe-plain') or {}
                if not plain:
                    faults.append("la proposition sans acceptation n'est pas dans la file")
                elif plain.get('block'):
                    faults.append("une proposition qui n'accepte rien affiche un bloc d'acceptation")
                else:
                    steps.append('aucun bloc sans acceptation')

                revised = rendered.get('wama-probe-revised') or {}
                if not revised.get('offered'):
                    faults.append("une version remplacée n'offre pas « Valider »")
                elif 'lib==1.0' not in revised['text'] or 'lib==2.0' not in revised['text']:
                    faults.append(f"le remplacement n'est pas montré : {revised['text'][:160]}")
                else:
                    steps.append('version remplacée montrée et validable')
            finally:
                browser.close()
    finally:
        from wama.accounts.permissions import set_account_tier
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if decisions:
        faults.append(f"décision envoyée sans geste : {decisions[:1]}")
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


#: Ce que le serveur rend pour une proposition de la bibliothèque Ollama (`prospector._library_options`,
#: relevé du 2026-12-24 sur `mistral-5-nano`), une étiquette porteuse de balises en plus.
INSTALL_OPTIONS = {
    'success': True, 'choice': True, 'recommended': 1, 'after_install': [], 'can_follow': False,
    'options': [
        {'kind': 'library_tag', 'ref': 'probe:95b-bf16', 'file': None, 'label': 'probe:95b-bf16 — <b>BF16</b>',
         'quantization': 'BF16', 'disk_gb': 55.78, 'downloads': None, 'runnable': True, 'reason': ''},
        {'kind': 'library_tag', 'ref': 'probe:latest', 'file': None, 'label': 'probe:latest (= 95b) — Q4_K_M',
         'quantization': 'Q4_K_M', 'disk_gb': 49.38, 'downloads': None, 'runnable': True, 'reason': ''},
        {'kind': 'library_tag', 'ref': 'probe:95b-nvfp4', 'file': None, 'label': 'probe:95b-nvfp4',
         'quantization': '', 'disk_gb': 50.11, 'downloads': None, 'runnable': False,
         'reason': "poids « safetensors » : moteur MLX absent"}]}
#: La card que le scénario sert : le geste ne dépend pas de ce que le catalogue propose ce soir-là.
PROPOSED_CARD = {'id': 'proposed:ollama:probe:latest', 'model_key': 'proposed:ollama:probe:latest',
                 'name': 'probe:latest', 'type': 'llm', 'source': 'ollama', 'description': 'sonde',
                 'format': 'gguf', 'is_proposed': True, 'proposal_kind': 'new', 'extra_info': {}}
REFUSAL = "« probe » n'a aucun fichier exécutable par Ollama"

JS_CHOICES = """() => [...document.querySelectorAll('#mmVariantModal label')].map(l => ({
    text: l.innerText, markup: l.querySelectorAll('b').length,
    checked: !!(l.querySelector('input:checked')), disabled: !!(l.querySelector('input:disabled'))}))"""


def check_install_choice():
    """(ok, détail) — « Installer » sur une proposition Ollama : ses quantifications se choisissent, et
    c'est celle qu'on a choisie qui part ; un dépôt sans rien d'installable le dit d'emblée."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    url = f"{BASE_URL.rstrip('/')}{reverse('model_manager:index')}"
    options_path = reverse('model_manager:api_prospect_install_options')
    install_path = reverse('model_manager:api_prospect_install')
    models_path = reverse('model_manager:api_models_db')
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario("compte de test absent")
    user, previous_tier, session = granted
    faults, steps, js_errors, posted, said = [], [], [], [], []
    answer = dict(INSTALL_OPTIONS)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                page.on('dialog', lambda d: (said.append(d.message), d.dismiss()))
                # Rien ne s'installe : la demande est interceptée, et l'échec simulé referme le geste.
                page.route(lambda u: u.split('?')[0].endswith(install_path), lambda route: (
                    posted.append(json.loads(route.request.post_data or '{}')),
                    route.fulfill(status=200, content_type='application/json',
                                  body=json.dumps({'success': False, 'error': 'sonde'}))))
                page.route(lambda u: options_path in u, lambda route: route.fulfill(
                    status=200, content_type='application/json', body=json.dumps(answer)))
                page.route(lambda u: u.split('?')[0].endswith(models_path), lambda route: route.fulfill(
                    status=200, content_type='application/json',
                    body=json.dumps({'success': True, 'models': [PROPOSED_CARD]})))
                resp = page.goto(url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, url)
                if wrong:
                    return wrong
                button = '.btn-prospect-install'
                page.wait_for_selector(button, state='attached', timeout=30000)

                page.eval_on_selector(button, 'b => b.click()')
                page.wait_for_selector('#mmVariantModal.show', timeout=15000)
                rows = page.evaluate(JS_CHOICES)
                if len(rows) != 3 or [r['checked'] for r in rows] != [False, True, False]:
                    faults.append(f"choix affichés : {rows}")
                elif rows[0]['markup'] or 'BF16' not in rows[0]['text']:
                    faults.append("une étiquette a été rendue en HTML, ou sa quantification manque")
                elif not rows[2]['disabled'] or 'MLX' not in rows[2]['text']:
                    faults.append("ce que cette machine ne lit pas n'est pas grisé avec sa raison")
                else:
                    steps.append('3 quantifications, la recommandée cochée, l\'illisible grisée')
                page.wait_for_timeout(500)          # fin de la transition d'ouverture de Bootstrap
                page.locator('#mmVariantModal input[value="0"]').check()
                page.locator('#mmVariantGo').click()
                page.wait_for_selector('#mmVariantModal', state='detached', timeout=15000)
                page.wait_for_timeout(500)
                if [d.get('variant_ref') for d in posted] != ['probe:95b-bf16']:
                    faults.append(f"demande envoyée : {posted}")
                else:
                    steps.append('la quantification choisie est celle demandée')

                answer.clear()
                answer.update(success=True, choice=False, options=[], recommended=None, refusal=REFUSAL)
                said.clear()
                page.eval_on_selector(button, 'b => b.click()')
                page.wait_for_timeout(1500)
                if said != [REFUSAL] or page.locator('#mmVariantModal').count() or len(posted) != 1:
                    faults.append(f"dépôt sans rien d'installable : {said}, {len(posted)} demande(s)")
                else:
                    steps.append('rien d\'installable : dit avant tout clic')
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


#: Le modèle absent que le scénario sert à tout menu de catalogue : choisir le poserait, donc rien de
#: réel ne s'installe ni ne s'enregistre (les trois routes sont servies, l'enregistrement intercepté).
ABSENT_KEY = 'imager:wama-probe-absent'
ABSENT_LABEL = 'Zz sonde'
JS_PICK_STATE = """(id) => { const s = document.getElementById(id); return {
    value: s.value, hidden: s.hidden, asked: !!document.querySelector('.wama-confirm.show'),
    bar: !!document.querySelector('[data-install-for="%s"] .wama-progress-fill') }; }""" % ABSENT_KEY


def _absent_options(installed):
    """La réponse de la route des options : « auto », un modèle présent, le modèle absent (ou installé)."""
    absent = ([ABSENT_KEY, ABSENT_LABEL] if installed else
              {'value': ABSENT_KEY, 'label': f'{ABSENT_LABEL} (à télécharger)',
               'install': {'key': ABSENT_KEY, 'name': ABSENT_LABEL, 'size_gb': 1.6, 'can_install': True}})
    return {'success': True, 'groups': [{'options': [['auto', 'Auto'], ['imager:probe', 'Présent'], absent]}]}


def _serve_absent_model(page, state):
    """Les routes du modèle absent, servies à cette page : la liste, le relevé, la demande, le suivi.
    `state` : `installed`, `rows` (les lignes de suivi), `posted` (les demandes reçues)."""
    from django.urls import reverse
    options_path = reverse('model_manager:api_model_options')
    paths = {name: reverse(f'model_manager:api_prospect_install{name}') for name in ('', '_options', '_progress')}

    def serve(route, payload):
        route.fulfill(status=200, content_type='application/json', body=json.dumps(payload))

    def install(route):
        state['posted'].append(json.loads(route.request.post_data or '{}'))
        state['rows'] = [{'id': 0, 'model_key': ABSENT_KEY, 'label': ABSENT_LABEL, 'terminal': False,
                          'status': 'RUNNING', 'progress': 40, 'step': 'Téléchargement'}]
        serve(route, {'success': True, 'started': True, 'task_id': 'probe'})

    page.route(lambda u: u.split('?')[0].endswith(options_path),
               lambda route: serve(route, _absent_options(state['installed'])))
    page.route(lambda u: u.split('?')[0].endswith(paths['_options']), lambda route: serve(
        route, {'success': True, 'choice': False, 'options': [], 'can_follow': False,
                'after_install': [], 'pulls': {'disk_gb': 1.6}}))
    page.route(lambda u: u.split('?')[0].endswith(paths['_progress']), lambda route: serve(
        route, {'success': True, 'now': '2026-01-01T00:00:00+00:00', 'installs': state['rows']}))
    page.route(lambda u: u.split('?')[0].endswith(paths['']), install)


def _finish_install(state):
    state['installed'] = True
    state['rows'] = [{**state['rows'][0], 'terminal': True, 'ok': True, 'status': 'SUCCESS', 'progress': 100}]


JS_HAS_OPTION = "([id, k]) => [...(document.getElementById(id) || {options: []}).options].some(o => o.value === k)"
JS_BAR = f'[data-install-for="{ABSENT_KEY}"] .wama-progress-fill'


def check_absent_model_reload(neutralize=False):
    """(ok, détail) — le choix d'un modèle absent SURVIT au rechargement de la page : l'accueil rechargé
    pendant l'installation, puis une card du Composer dont l'installation finit pendant le rechargement.
    `neutralize` : contre-épreuve, la brique servie sans sa reprise (dans ce navigateur seul)."""
    from django.urls import reverse
    from playwright.sync_api import TimeoutError as Timeout
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.composer.models import ComposerGeneration

    settings_path = reverse('ai_chat_settings')
    composer = reverse('composer:index')
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario("compte de test absent")
    user, previous_tier, session = granted
    card = ComposerGeneration.objects.create(user=user, prompt='wama-probe', model='imager:probe', duration=17)
    faults, steps, js_errors, saved = [], [], [], []
    state = {'installed': False, 'rows': [], 'posted': []}

    def write(route):
        if route.request.method != 'POST':
            return route.fallback()
        saved.append(route.request.post_data or '')
        route.fulfill(status=200, content_type='application/json', body='{"success": true}')

    def install_from(menu):
        page.wait_for_function(JS_HAS_OPTION, arg=[menu, ABSENT_KEY], timeout=30000)
        page.wait_for_timeout(1000)                # les autres menus se remplissent
        page.eval_on_selector(f'#{menu}', 's => s.focus()')
        page.keyboard.type('Zz')
        page.wait_for_selector('.wama-confirm.show', timeout=10000)
        page.wait_for_timeout(500)
        page.click('.wama-confirm [data-confirm-ok]')
        page.wait_for_selector('#mmVariantModal.show', timeout=15000)
        page.wait_for_timeout(500)
        page.click('#mmVariantGo')
        page.wait_for_selector(JS_BAR, state='attached', timeout=15000)

    def chosen(menu, words):
        try:
            page.wait_for_function("([id, k]) => document.getElementById(id).value === k",
                                   arg=[menu, ABSENT_KEY], timeout=15000)
        except Timeout:
            return faults.append(f"{words} : le choix est perdu "
                                 f"({page.evaluate(JS_PICK_STATE, menu)['value']})")
        for _ in range(40):                        # le volet enregistre 250 ms après, plus sur une page qui charge
            if saved and ABSENT_KEY in saved[-1]:
                return steps.append(words)
            page.wait_for_timeout(250)
        faults.append(f"{words} : choisi, mais pas enregistré ({len(saved)} envois)")

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                _serve_absent_model(page, state)
                page.route(lambda u: u.split('?')[0].endswith(settings_path) or composer in u, write)
                if neutralize:
                    def blind(route):
                        served = route.fetch()
                        text = served.text()
                        steps.append(f"reprise retirée ×{text.count('    resume();')}")
                        route.fulfill(response=served, body=text.replace('    resume();', ''))
                    page.route(lambda u: '/js/wama-model-install.js' in u, blind)

                url = f"{BASE_URL.rstrip('/')}/"
                wrong = _exiger_la_page(page, page.goto(url, wait_until='domcontentloaded',
                                                        timeout=PAGE_TIMEOUT_MS), url)
                if wrong:
                    return wrong
                install_from('ai-model')
                page.reload(wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                try:
                    page.wait_for_selector(f'#ai-model + {JS_BAR.split()[0]} .wama-progress-fill',
                                           state='attached', timeout=15000)
                except Timeout:
                    faults.append("accueil rechargé : la barre n'est pas revenue sous le réglage")
                if saved or page.evaluate(JS_PICK_STATE, 'ai-model')['value'] == ABSENT_KEY:
                    faults.append("accueil rechargé : posé ou enregistré avant la fin")
                _finish_install(state)
                chosen('ai-model', "accueil rechargé pendant l'installation : la barre revient, le modèle est choisi")

                state.update(installed=False, rows=[])
                saved.clear()
                url = f"{BASE_URL.rstrip('/')}{composer}"
                wrong = _exiger_la_page(page, page.goto(url, wait_until='domcontentloaded',
                                                        timeout=PAGE_TIMEOUT_MS), url)
                if wrong:
                    return wrong
                page.wait_for_function(JS_HAS_OPTION, arg=['modelSelect', ABSENT_KEY], timeout=30000)
                account = page.evaluate(JS_PICK_STATE, 'modelSelect')['value']
                page.evaluate("(id) => WamaQueue.focusCard('.wama-card[data-id=\"' + id + '\"]', {select: true})",
                              str(card.pk))
                page.wait_for_function("() => document.getElementById('modelSelect').value === 'imager:probe'",
                                       timeout=15000)
                install_from('modelSelect')
                # Finie pendant que la page se recharge : dès que la neuve est engagée. Avant, l'ancienne,
                # encore vivante si le serveur tarde, lirait la fin et poserait le modèle elle-même.
                page.once('framenavigated', lambda _: _finish_install(state))
                page.reload(wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                chosen('modelSelect', "card rechargée, installation finie entre-temps : elle se rouvre, "
                                      "son modèle est posé")
                shown = page.evaluate("() => WamaInspector.shown(document.getElementById('modelSelect'))")
                if not shown.endswith(f':item:{card.pk}'):
                    faults.append(f"la card n'est pas rouverte ({shown!r})")
                elif saved and not re.search(r'name="duration"\s+17\b', saved[-1]):
                    faults.append("la card a perdu ses autres réglages à l'enregistrement")
                page.keyboard.press('Escape')
                page.wait_for_timeout(500)
                if page.evaluate(JS_PICK_STATE, 'modelSelect')['value'] != account:
                    faults.append("card refermée : le volet garde son modèle au lieu de celui du compte")
                else:
                    steps.append('refermée, le réglage du compte revient')
            finally:
                browser.close()
    finally:
        ComposerGeneration.objects.filter(pk=card.pk, user=user).delete()
        from wama.accounts.permissions import set_account_tier
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


def check_absent_model_question(neutralize=False):
    """(ok, détail) — choisir un modèle NON INSTALLÉ : la question, ses deux sorties, la modale du model
    manager, la barre sous le réglage, puis le modèle choisi une fois installé — menu simple (assistant)
    et menu à cases (Transcriber). `neutralize` : contre-épreuve, la brique servie sans son interception
    (dans ce navigateur seul) — le scénario doit alors échouer."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    settings_path = reverse('ai_chat_settings')
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario("compte de test absent")
    user, previous_tier, session = granted
    faults, steps, js_errors, saved, posted = [], [], [], [], []
    state = {'installed': False, 'rows': [], 'posted': posted}

    def settings(route):
        if route.request.method != 'POST':
            return route.continue_()
        saved.append(json.loads(route.request.post_data or '{}'))
        route.fulfill(status=200, content_type='application/json', body='{"success": true}')

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                _serve_absent_model(page, state)
                page.route(lambda u: u.split('?')[0].endswith(settings_path), settings)
                if neutralize:
                    guard = 'if (!control || !e.isTrusted) return false;'

                    def blind(route):
                        served = route.fetch()
                        text = served.text()
                        steps.append(f"interception retirée ×{text.count(guard)}")
                        route.fulfill(response=served, body=text.replace(guard, 'return false;'))
                    page.route(lambda u: '/js/wama-model-install.js' in u, blind)

                # 1. Menu simple : le modèle de conversation de l'assistant, au volet de l'accueil.
                url = f"{BASE_URL.rstrip('/')}/"
                resp = page.goto(url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, url)
                if wrong:
                    return wrong
                page.wait_for_function("(k) => [...(document.getElementById('ai-model') || {options: []}).options]"
                                       ".some(o => o.value === k)", arg=ABSENT_KEY, timeout=30000)
                held = page.evaluate(JS_PICK_STATE, 'ai-model')['value']
                page.wait_for_timeout(1500)            # les autres menus se remplissent
                if saved:
                    faults.append(f"la page enregistre au chargement, sans geste ({len(saved)} envois)")
                    saved.clear()

                def pick_absent():
                    page.eval_on_selector('#ai-model', 's => s.focus()')
                    page.keyboard.type('Zz')           # un vrai geste : `select_option` n'est pas « trusted »
                    page.wait_for_selector('.wama-confirm.show', timeout=10000)
                    page.wait_for_timeout(500)
                    if page.locator('.wama-confirm').count() != 1:
                        faults.append('deux lettres tapées posent deux questions')

                pick_absent()
                seen = page.evaluate(JS_PICK_STATE, 'ai-model')
                if seen['value'] != held or saved:
                    faults.append(f"le modèle absent a été posé ou enregistré : {seen['value']}, {saved}")
                words = page.inner_text('.wama-confirm')
                if "n'est pas installé (1,6 Go" not in words or 'Choisir un autre modèle' not in words:
                    faults.append(f"question affichée : {words!r}")
                page.click('.wama-confirm [data-confirm-cancel]')
                page.wait_for_selector('.wama-confirm', state='detached', timeout=10000)
                if posted:
                    faults.append('« Choisir un autre modèle » a lancé une installation')
                else:
                    steps.append('la question se pose, le modèle précédent reste')

                pick_absent()
                page.click('.wama-confirm [data-confirm-ok]')
                page.wait_for_selector('#mmVariantModal.show', timeout=15000)
                page.wait_for_timeout(500)
                if '1,6 Go' not in page.inner_text('#mmVariantModal'):
                    faults.append("la modale ne dit pas la taille à télécharger")
                page.click('#mmVariantGo')
                page.wait_for_selector(f'[data-install-for="{ABSENT_KEY}"] .wama-progress-fill', state='attached',
                                       timeout=15000)
                during = page.evaluate(JS_PICK_STATE, 'ai-model')
                if [d.get('model_id') for d in posted] != [ABSENT_KEY] or during['value'] != held or saved:
                    faults.append(f"pendant l'installation : {posted}, {during['value']}, {saved}")
                else:
                    steps.append("« Installer » ouvre la modale du model manager, la barre suit")
                _finish_install(state)
                page.wait_for_function("(k) => document.getElementById('ai-model').value === k",
                                       arg=ABSENT_KEY, timeout=15000)
                page.wait_for_timeout(500)
                if [d.get('model') for d in saved][-1:] != [ABSENT_KEY]:
                    faults.append(f"installé, le choix n'est pas enregistré : {saved}")
                elif page.evaluate("(k) => [...document.getElementById('ai-model').options]"
                                   ".some(o => o.value === k && o.hasAttribute('data-install'))", ABSENT_KEY):
                    faults.append("installé, le menu le dit encore absent")
                else:
                    steps.append('installé : choisi, enregistré, le menu à jour')

                # 2. Menu à CASES : les modèles qu'on coche.
                state.update(installed=False, rows=[])
                url = f"{BASE_URL.rstrip('/')}{reverse('transcriber:index')}"
                resp = page.goto(url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, url)
                if wrong:
                    return wrong
                box = f'[data-several-for] input[data-multiselect-value="{ABSENT_KEY}"]'
                page.wait_for_selector(box, state='attached', timeout=30000)
                writes = []
                page.on('request', lambda r: writes.append(r.url) if r.method == 'POST' else None)
                has_absent = page.locator(f'input[data-multiselect-value="{ABSENT_KEY}"]')
                folded = page.locator('details:not([open])').filter(has=has_absent)
                if folded.count():                     # l'étape repliée du volet : on la déplie
                    folded.first.locator('summary').first.click(timeout=10000)
                menu = page.locator('[data-several-for]').filter(has=has_absent).locator('visible=true').first
                menu.locator('[data-multiselect-all]').click(timeout=10000)
                menu.locator(f'input[data-multiselect-value="{ABSENT_KEY}"]').click(timeout=10000)
                page.wait_for_selector('.wama-confirm.show', timeout=10000)
                page.wait_for_timeout(700)             # l'enregistrement du volet part à 250 ms
                ticked = page.evaluate("(q) => document.querySelector(q).checked", box)
                if ticked or [u for u in writes if 'settings' in u]:
                    faults.append(f"case d'un modèle absent : cochée={ticked}, envois {writes[:2]}")
                else:
                    steps.append('menu à cases : même question, rien de coché ni envoyé')
                page.click('.wama-confirm [data-confirm-cancel]')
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


def register_proposals_scenarios():
    """Enregistre `model_manager.proposals_accepts.ui`, `model_manager.install_choice.ui`,
    `common.absent_model.ui` et `common.absent_model_reload.ui`."""
    from wama.common.services.nightly_tests import register
    register(
        id="common.absent_model_reload.ui", app="common", stage="ui",
        description=("Recharger la page pendant l'installation d'un modèle choisi (accueil, puis une card "
                     "du Composer) : la barre et la card reviennent, le modèle est posé et enregistré à la "
                     "fin, même finie pendant le rechargement — routes servies par le scénario, rien n'est "
                     "installé, card témoin retirée, zéro erreur JS"),
        run=lambda ctx: check_absent_model_reload(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="common.absent_model.ui", app="common", stage="ui",
        description=("Choisir un modèle non installé (assistant, menu à cases du Transcriber) : la question "
                     "« Installer » ou « Choisir un autre modèle », le précédent gardé, la modale du model "
                     "manager, la barre sous le réglage, puis le modèle choisi et enregistré — routes "
                     "servies par le scénario, rien n'est installé, zéro erreur JS"),
        run=lambda ctx: check_absent_model_question(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="model_manager.install_choice.ui", app="model_manager", stage="ui",
        description=("« Installer » sur une proposition Ollama : ses quantifications se choisissent "
                     "(recommandée cochée, illisible grisée avec sa raison), la choisie est celle "
                     "demandée ; un dépôt sans rien d'installable le dit d'emblée — réponses servies par "
                     "le scénario, rien n'est installé, zéro erreur JS"),
        run=lambda ctx: check_install_choice(),
        timeout_s=150, vram_gb=0.0,
    )
    register(
        id="model_manager.proposals_accepts.ui", app="model_manager", stage="ui",
        description=("File « Propositions à valider » du registre des librairies : ce que valider fait "
                     "accepter est affiché, phrase par phrase et en texte ; rien pour une proposition "
                     "qui n'accepte rien — file servie par le scénario, aucune décision envoyée, "
                     "zéro erreur JS"),
        run=lambda ctx: check_proposals_accepts(),
        timeout_s=120, vram_gb=0.0,
    )
