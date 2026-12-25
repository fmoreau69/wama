"""Scénario nocturne `ui` — ajouter un serveur MCP depuis « Serveurs MCP », comme un administrateur.

Né le 2026-12-24 avec l'ajout par l'écran (décision de Fabien). Le formulaire, la liste des outils et la
case qui dispense d'accord ne se voient qu'au navigateur.

CE QU'IL MESURE, contre un vrai serveur MCP d'essai qu'il sert lui-même :
  1. la page s'ouvre filtrée sur les serveurs MCP ;
  2. le serveur ajouté montre ses outils, tous « demande l'accord », leur texte échappé, et celui qui dit
     écrire ne peut pas être coché ;
  3. un outil coché passe « sans accord », et le reste au rechargement ;
  4. « Retirer ce serveur » le retire, avec sa clé.
Il écrit donc UNE ligne en base, sous un nom réservé, retirée en fin de scénario quoi qu'il arrive. Le
niveau administrateur est PRÊTÉ au compte de test et rendu ensuite (`_admin_session`).
"""
import contextlib
import http.server
import json
import threading

from .ui_smoke import BASE_URL, _drop_new_sessions, _exiger_la_page, _session_keys, accept_dialogs
from .ui_smoke_accounts import PAGE_TIMEOUT_MS, _admin_session
from .ui_smoke_matching import _cookie

PROBE_LABEL, PROBE_KEY = 'Sonde nocturne MCP', 'sonde-nocturne-mcp'


class ProbeMcpServer(http.server.BaseHTTPRequestHandler):
    """A streamable-HTTP MCP server in a few lines : it wants a key, and one can change its tools."""
    key, seen, read_description, redirect = 'k-123', [], 'Reads a page.', ''

    def log_message(self, *args):
        pass

    def _answer(self, status, body=None, **headers):
        data = json.dumps(body).encode() if body is not None else b''
        self.send_response(status)
        for name, value in {'Content-Type': 'application/json', 'Content-Length': str(len(data)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._answer(405)

    do_DELETE = do_GET

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        type(self).seen.append(self.headers.get('Authorization'))
        if self.redirect:
            return self._answer(307, Location=self.redirect)
        if self.headers.get('Authorization') != f'Bearer {self.key}':
            return self._answer(401)
        if 'id' not in message:
            return self._answer(202)
        if message['method'] == 'initialize':
            result = {'protocolVersion': message['params']['protocolVersion'], 'capabilities': {'tools': {}},
                      'serverInfo': {'name': 'fake', 'version': '1'}}
        elif message['method'] == 'tools/call':
            result = {'content': [{'type': 'text', 'text': 'done'}]}
        else:
            schema = {'type': 'object', 'properties': {'url': {'type': 'string'}}}
            result = {'tools': [
                {'name': 'read_page', 'description': self.read_description, 'inputSchema': schema,
                 'annotations': {'readOnlyHint': True}},
                {'name': 'silent', 'inputSchema': schema},
                {'name': 'wipe', 'inputSchema': schema, 'annotations': {'readOnlyHint': False}}]}
        self._answer(200, {'jsonrpc': '2.0', 'id': message['id'], 'result': result})


@contextlib.contextmanager
def served(handler):
    """Sert `handler` sur cette machine, port libre ; rend son adresse."""
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/mcp'
    finally:
        server.shutdown()
        server.server_close()


JS_TOOLS = """() => [...document.querySelectorAll('[data-mcp-tool]')].map(t => ({
    name: t.dataset.mcpTool, asks: /demande l.accord/.test(t.textContent), markup: t.querySelectorAll('b').length,
    text: t.textContent, locked: !!t.querySelector('[data-mcp-read]:disabled')}))"""
JS_KINDS = """() => [...document.querySelectorAll('.wama-cat-card')].filter(c => c.offsetParent)
    .map(c => c.dataset.id)"""


def check_mcp_server_added():
    """(ok, détail) — ajouter, valider une lecture, retirer un serveur MCP depuis la page."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common import external_sources
    from wama.common.services import mcp_external
    from wama.common.services.nightly_tests import SkipScenario

    url = f"{BASE_URL.rstrip('/')}{reverse('common:mcp_servers')}"
    handler = type('Probe', (ProbeMcpServer,), {'seen': [], 'read_description': 'Lit <b>une page</b>.'})
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario("compte de test absent")
    user, previous_tier, session = granted
    faults, steps, js_errors = [], [], []

    def verdict(ok, step, fault):
        (steps if ok else faults).append(step if ok else fault)

    try:
        mcp_external.remove_server(PROBE_KEY)      # le reste d'une nuit interrompue
        with served(handler) as address, sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                accept_dialogs(page)
                resp = page.goto(url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, url)
                if wrong:
                    return wrong
                page.wait_for_function(f"({JS_KINDS})().length > 0", timeout=15000)
                shown = page.evaluate(JS_KINDS)
                declared = [s.key for s in external_sources.all_sources() if s.kind == 'mcp']
                verdict(sorted(shown) == sorted(declared), 'page filtrée sur les serveurs MCP',
                        f"cards affichées {shown}, serveurs MCP {declared}")

                page.locator('#mcpAdd summary').click()
                page.fill('#mcpAddLabel', PROBE_LABEL)
                page.fill('#mcpAddUrl', address)
                page.fill('#mcpAddKey', handler.key)
                page.locator('#mcpAddForm button').click()
                panel = f'[data-mcp-panel="{PROBE_KEY}"]'
                page.wait_for_selector(f'{panel} [data-mcp-tool]', timeout=45000)
                tools = {t['name']: t for t in page.evaluate(JS_TOOLS)}
                verdict(set(tools) == {'read_page', 'silent', 'wipe'} and all(t['asks'] for t in tools.values()),
                        'ajouté : 3 outils, tous sur accord', f"outils affichés : {tools}")
                read = tools.get('read_page') or {}
                verdict(not read.get('markup') and '<b>une page</b>' in read.get('text', ''),
                        'texte du serveur échappé', "le texte d'un outil a été rendu en HTML")
                verdict((tools.get('wipe') or {}).get('locked') and not read.get('locked'),
                        "l'outil qui écrit ne se coche pas", 'case à cocher mal gardée')

                page.locator(f'{panel} [data-mcp-read="read_page"]').check()
                page.wait_for_function(f"({JS_TOOLS})().some(t => !t.asks)", timeout=15000)
                page.reload(wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                page.wait_for_selector(f'{panel} [data-mcp-tool]', timeout=15000)
                free = [t['name'] for t in page.evaluate(JS_TOOLS) if not t['asks']]
                verdict(free == ['read_page'], 'la lecture validée part sans accord, au rechargement aussi',
                        f"sans accord après rechargement : {free}")

                page.locator(f'[data-mcp-remove="{PROBE_KEY}"]').click()
                page.wait_for_selector(f'.wama-cat-card[data-id="{PROBE_KEY}"]', state='detached', timeout=20000)
                verdict(external_sources.find(PROBE_KEY) is None, 'retiré',
                        'la card est partie, pas le serveur')
            finally:
                browser.close()
    finally:
        from wama.accounts.permissions import set_account_tier
        mcp_external.remove_server(PROBE_KEY)
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


JS_APPROVALS = """(id) => { const s = document.getElementById(id);
    return s ? {value: s.value, options: [...s.options].map(o => o.value)} : null; }"""


def check_assistant_approvals_setting():
    """(ok, détail) — le réglage « Accords » de l'assistant (2026-12-25, mode auto des accords) : rendu
    au volet de l'accueil par la brique commune, choisi, enregistré, relu après rechargement et par la
    modale ⚙, puis LU par la règle qui décide de l'accord (`mcp_external.approvals_mode`). La valeur
    d'avant est remise en fin de scénario, quoi qu'il arrive."""
    import time

    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.assistant.params import APPROVALS_ALWAYS, APPROVALS_AUTO
    from wama.common.services import mcp_external
    from wama.common.services.assistant_engine import assistant_settings
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.user_settings import clear_user_app_settings, posed_settings, save_user_app_settings

    url = f"{BASE_URL.rstrip('/')}{reverse('home')}"
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario("compte de test absent")
    user, previous_tier, session = granted
    before = {name: value for app, name, value in posed_settings(user, name='approvals') if app == 'assistant'}
    faults, steps, js_errors = [], [], []

    def verdict(ok, step, fault):
        (steps if ok else faults).append(step if ok else fault)

    def server_reads(value, wait_s=15):
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            if assistant_settings(user).get('approvals') == value:
                return True
            time.sleep(0.5)
        return False

    try:
        clear_user_app_settings(user, 'assistant', ['approvals'])
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                accept_dialogs(page)
                resp = page.goto(url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, url)
                if wrong:
                    return wrong
                page.wait_for_selector('#ai-approvals', state='attached', timeout=20000)
                shown = page.evaluate(JS_APPROVALS, 'ai-approvals')
                verdict(shown == {'value': APPROVALS_AUTO, 'options': [APPROVALS_AUTO, APPROVALS_ALWAYS]},
                        'volet : « Accords » rendu, « Auto » par défaut',
                        f"volet : réglage rendu {shown}")
                verdict(mcp_external.approvals_mode(user) == 'auto', 'la règle lit « auto »',
                        f"la règle lit {mcp_external.approvals_mode(user)!r} sans réglage posé")

                page.select_option('#ai-approvals', APPROVALS_ALWAYS)
                verdict(server_reads(APPROVALS_ALWAYS) and mcp_external.approvals_mode(user) == APPROVALS_ALWAYS,
                        '« Toujours demander » choisi au volet : enregistré, lu par la règle',
                        f"après le choix, le serveur lit {assistant_settings(user).get('approvals')!r}")

                page.reload(wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                page.wait_for_selector('#ai-approvals', state='attached', timeout=20000)
                kept = (page.evaluate(JS_APPROVALS, 'ai-approvals') or {}).get('value')
                verdict(kept == APPROVALS_ALWAYS, 'gardé au rechargement', f"au rechargement : {kept!r}")

                page.locator('#ai-settings-open').click()
                page.wait_for_selector('#ai-approvals-modal', state='attached', timeout=20000)
                modal = (page.evaluate(JS_APPROVALS, 'ai-approvals-modal') or {}).get('value')
                verdict(modal == APPROVALS_ALWAYS, 'la modale ⚙ montre la même valeur', f"modale ⚙ : {modal!r}")
            finally:
                browser.close()
    finally:
        from wama.accounts.permissions import set_account_tier
        if 'approvals' in before:
            save_user_app_settings(user, 'assistant', {'approvals': before['approvals']})
        else:
            clear_user_app_settings(user, 'assistant', ['approvals'])
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


def register_mcp_scenarios():
    """Enregistre `common.mcp_server_added.ui` et `common.assistant_approvals.ui`."""
    from wama.common.services.nightly_tests import register
    register(
        id="common.assistant_approvals.ui", app="common", stage="ui",
        description=("Réglage « Accords » de l'assistant (mode auto, 2026-12-25) : rendu au volet de "
                     "l'accueil, « Toujours demander » choisi, enregistré, gardé au rechargement, montré "
                     "par la modale ⚙ et lu par la règle de l'accord — valeur d'avant remise, zéro erreur JS"),
        run=lambda ctx: check_assistant_approvals_setting(),
        timeout_s=120, vram_gb=0.0,
    )
    register(
        id="common.mcp_server_added.ui", app="common", stage="ui",
        description=("« Serveurs MCP » : un administrateur ajoute un serveur par son adresse, ses outils "
                     "demandent tous l'accord, il en valide un comme lecture, puis retire le serveur — "
                     "serveur d'essai servi par le scénario, rien ne reste en base, zéro erreur JS"),
        run=lambda ctx: check_mcp_server_added(),
        timeout_s=180, vram_gb=0.0,
    )
