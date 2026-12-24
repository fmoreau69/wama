"""Scénario nocturne `ui` — « Mes connexions », comme un utilisateur (2026-12-24).

La fiche d'une connexion, sa mise à jour sur place et l'ouverture de la fenêtre de l'explorateur
naissent dans la page : aucun test Python ne les voit.

CE QU'IL MESURE, sur le compte de test :
  1. une card par connexion du compte ; le filtre « Famille » ne garde que la sienne ;
  2. une clé posée sur la fiche passe la card à « Connecté » sans recharger, le champ se vide, et l'état
     reste au rechargement ; la clé retirée rend la card « À connecter » ;
  3. « Connecter un dossier » ouvre la fenêtre de l'explorateur ;
  4. le lien d'appariement (`?link_code=`) ouvre la card d'un canal, code prérempli — et n'envoie RIEN.
La clé d'essai porte sur une banque de médias (aucune requête sortante) dont le compte n'a pas de clé ;
elle est retirée en fin de scénario quoi qu'il arrive.
"""
from .ui_smoke import (BASE_URL, _drop_new_sessions, _exiger_la_page, _session_keys, accept_dialogs,
                       open_session)
from .ui_smoke_accounts import ACCOUNT, PAGE_TIMEOUT_MS
from .ui_smoke_matching import _cookie

PROBE_KEY, PROBE_CODE = 'cle-de-la-sonde-nocturne', 'sonde234'

JS_SHOWN = """() => [...document.querySelectorAll('#connectionsGrid .wama-cat-card')]
    .filter(c => c.offsetParent).map(c => c.dataset.id)"""


def check_connections():
    """(ok, détail) — filtrer, poser et retirer une clé, ouvrir la fenêtre des dossiers, le lien du QR."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.accounts.connections import connections
    from wama.accounts.models import UserApiKey
    from wama.common.services.nightly_tests import SkipScenario

    user = get_user_model().objects.filter(username=ACCOUNT, is_active=True).first()
    if user is None:
        raise SkipScenario(f"compte de test `{ACCOUNT}` absent")
    rows = {r['id']: r for r in connections(user)[0]}
    bank = next((r for r in rows.values() if r['family'] == 'key' and r['state'] == 'available'
                 and r['kind'] == 'Banque de médias'), None)
    if bank is None:
        raise SkipScenario("aucune banque de médias sans clé pour le compte de test")
    url = f"{BASE_URL.rstrip('/')}{reverse('accounts:connections')}"
    sessions_before = _session_keys()
    session = open_session(user)
    faults, steps, js_errors, posts = [], [], [], []

    def verdict(ok, step, fault):
        (steps if ok else faults).append(step if ok else fault)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                page.on('request', lambda r: posts.append(r.url) if r.method == 'POST' else None)
                accept_dialogs(page)
                wrong = _exiger_la_page(page, page.goto(url, wait_until='domcontentloaded',
                                                        timeout=PAGE_TIMEOUT_MS), url)
                if wrong:
                    return wrong
                page.wait_for_function(f"({JS_SHOWN})().length > 0", timeout=15000)
                shown = page.evaluate(JS_SHOWN)
                verdict(sorted(shown) == sorted(rows), f"{len(shown)} connexions, une card chacune",
                        f"cards {sorted(set(shown) ^ set(rows))} en trop ou absentes")

                page.goto(f'{url}?family=channel', wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                page.wait_for_function(f"({JS_SHOWN})().length < {len(rows)}", timeout=15000)
                kept = page.evaluate(JS_SHOWN)
                verdict(kept and all(i.startswith('channel:') for i in kept), 'filtre par famille',
                        f"filtre « canaux » : {kept}")

                page.goto(url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                card = f'.wama-cat-card[data-id="{bank["id"]}"]'
                state = f"""w => document.querySelector('{card}').dataset.fEtat === w"""
                page.locator(card).click()
                page.fill('#key-connection', PROBE_KEY)
                page.locator('#inspectorActions [data-key-action="save"]').click()
                page.wait_for_function(state, arg='connected', timeout=20000)
                badge = page.locator(f'{card} [data-state-badge]').inner_text()
                verdict('connect' in badge.lower() and page.input_value('#key-connection') == ''
                        and PROBE_KEY not in page.content(),
                        'clé posée : « Connecté » sur place, champ vidé', f"après l'enregistrement : « {badge} »")
                page.goto(f"{url}?open={bank['id']}", wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                page.wait_for_selector('#inspectorActions [data-key-action="delete"]', timeout=15000)
                page.locator('#inspectorActions [data-key-action="delete"]').click()
                page.wait_for_function(state, arg='available', timeout=20000)
                steps.append('gardée au rechargement, puis retirée')

                page.locator('.wama-cat-card[data-id="folder:new"]').click()
                page.locator('#inspectorActions [data-connect-folder]').click()
                page.wait_for_selector('#mountModal.show', timeout=15000)
                steps.append("« Connecter un dossier » ouvre la fenêtre de l'explorateur")

                posts.clear()
                page.goto(f'{url}?link_code={PROBE_CODE}', wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
                code = page.input_value('#channelCodeInput', timeout=15000)
                sent = [u for u in posts if '/channel' in u]
                verdict(code == PROBE_CODE.upper() and not sent, 'lien du QR : code prérempli, rien envoyé',
                        f"code « {code} », envois {sent}")
            finally:
                browser.close()
    finally:
        UserApiKey.objects.filter(user=user, source=bank['name']).delete()
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


def register_connection_scenarios():
    """Enregistre `accounts.connections.ui`."""
    from wama.common.services.nightly_tests import register
    register(
        id="accounts.connections.ui", app="accounts", stage="ui",
        description=("« Mes connexions » : une card par service, filtre par famille, clé posée puis "
                     "retirée sur place, fenêtre des dossiers, lien d'appariement prérempli et jamais "
                     "envoyé — zéro erreur JS, rien ne reste en base"),
        run=lambda ctx: check_connections(),
        timeout_s=150, vram_gb=0.0,
    )
