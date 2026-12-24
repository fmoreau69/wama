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

from .ui_smoke import BASE_URL, _drop_new_sessions, _exiger_la_page, _session_keys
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
]

JS_RENDERED = """() => [...document.querySelectorAll('[data-wama-proposals-list] > div')].map(item => {
    const block = [...item.querySelectorAll('div')].find(d => /En validant, vous acceptez/.test(d.textContent));
    return {
        key: (item.querySelector('code') || {}).textContent || '',
        block: !!block,
        lines: block ? [...block.querySelectorAll('li')].map(li => li.textContent) : [],
        markup: block ? block.querySelectorAll('li b').length : 0,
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
                page.on('console', lambda m: js_errors.append(f"console: {m.text}"[:200])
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


def register_proposals_scenarios():
    """Enregistre `model_manager.proposals_accepts.ui` et `model_manager.install_choice.ui`."""
    from wama.common.services.nightly_tests import register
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
