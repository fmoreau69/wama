"""Scénarios nocturnes du cam_analyzer — les gestes de SA page, joués dans un vrai navigateur.

Le premier (2026-12-26) : le panneau « Affichage » — le panneau COMMUN des couches de surcouche
(`WamaOverlayLayers.panel`, `common/utils/overlay_layers.py`) que la page monte à la place de sa barre
d'icônes et de son curseur de confiance. Les tests V8 (`tests_cap_from_js.PreviewOverlayTest`) tiennent
la règle (cases maîtresses dérivées, écarts d'une famille d'objets, envois un par un) ; ce geste tient le
câblage dans la page : le bouton ouvre le panneau, ses sections et son filtre sont là, une case posée
est gardée au compte et redessine, et tout revient comme avant.

Le compte de test retrouve exactement ce qu'il avait posé (lu avant, rendu après, hors du contexte
Playwright : l'ORM n'y est pas permis).
"""
from __future__ import annotations

#: Ce que le geste lit et fait dans la page : ouvrir le panneau, le relever, éteindre puis rallumer
#: « Tous » d'une couche commune (les libellés), relire le choix du module commun après chaque clic.
JS_DISPLAY_PANEL = """async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const button = document.getElementById('overlayDisplayBtn');
    const host = document.getElementById('overlayDisplayPanel');
    if (!button || !host) return {missing: !button ? 'overlayDisplayBtn' : 'overlayDisplayPanel'};
    const hiddenBefore = host.classList.contains('d-none');
    button.click();
    await wait(200);
    const L = window.WamaOverlayLayers;
    const sections = Array.from(host.querySelectorAll('details > summary')).map(s => s.textContent.trim());
    const range = host.querySelector('input[data-filter="confidence"]');
    const all = host.querySelector('input[data-layer="labels"][data-family=""]');
    const columns = Array.from(host.querySelectorAll('input[data-column]'))
        .map(c => c.getAttribute('data-column'));
    const seen = {hiddenBefore: hiddenBefore, opened: !host.classList.contains('d-none'),
                  sections: sections, filter: range ? range.value : null, columns: columns,
                  start: L ? L.on('labels') : null, checked: all ? all.checked : null};
    if (!all || !L) return seen;
    all.click();
    await wait(400);
    seen.off = [L.on('labels'), all.checked];
    all.click();
    await wait(400);
    seen.back = [L.on('labels'), all.checked];
    return seen;
}"""


def display_panel_fault(seen) -> str:
    """Ce que le panneau « Affichage » doit montrer et faire ; '' quand tout y est."""
    if not seen or seen.get('missing'):
        return f"la page n'a pas le bouton ou le panneau « Affichage » (vu {seen})"
    if not (seen.get('hiddenBefore') and seen.get('opened')):
        return f"le bouton « Affichage » n'ouvre pas le panneau (vu {seen})"
    sections = ' '.join(seen.get('sections') or [])
    if not all(name in sections for name in ('Détection', 'Mesures', 'Vue', 'Filtre')):
        return f"le panneau n'a pas ses sections Détection, Mesures, Vue et Filtre (vu {seen})"
    if seen.get('filter') is None:
        return f"le filtre de confiance manque au panneau (vu {seen})"
    if seen.get('start') is not True or seen.get('checked') is not True:
        return f"les libellés ne sont pas montrés au départ, ou leur case ne le dit pas (vu {seen})"
    if list(seen.get('off') or []) != [False, False]:
        return f"« Tous » des libellés ne les cache pas (vu {seen})"
    if list(seen.get('back') or []) != [True, True]:
        return f"« Tous » des libellés ne les remontre pas (vu {seen})"
    return ''


def check_display_panel():
    """Le panneau « Affichage » de la page du cam_analyzer, de bout en bout — `(ok, détail)`."""
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.services.ui_smoke import BASE_URL, _test_account_id, _test_session_key
    from wama.common.services.ui_smoke_matching import _cookie
    from wama.common.utils.overlay_layers import save_user_layers, user_family_layers, user_layers

    token, uid = _test_session_key('cam_analyzer'), _test_account_id('cam_analyzer')
    if not (token and uid):
        raise SkipScenario('aucun compte de test disponible')
    user = get_user_model().objects.get(pk=uid)
    had, had_families = user_layers(user), user_family_layers(user)
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1600, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                page.on('pageerror', lambda e: errors.append(str(e)[:160]))
                page.goto(BASE_URL.rstrip('/') + '/lab/cam-analyzer/', wait_until='load', timeout=90000)
                page.wait_for_timeout(2500)
                seen = page.evaluate(JS_DISPLAY_PANEL)
            finally:
                browser.close()
    finally:
        # Le compte de test retrouve ce qu'il avait posé, couche par couche et famille par famille.
        now = user_layers(user)
        back = {key: had.get(key) for key in set(now) | set(had)}
        if back:
            save_user_layers(user, back)
        for family in set(user_family_layers(user)) | set(had_families):
            current = user_family_layers(user).get(family, {})
            wanted = had_families.get(family, {})
            reset = {key: wanted.get(key) for key in set(current) | set(wanted)}
            if reset:
                save_user_layers(user, reset, family=family)
    fault = display_panel_fault(seen)
    if fault:
        return False, fault
    if errors:
        return False, f"panneau juste mais JS en erreur : {' | '.join(errors)}"
    columns = seen.get('columns') or []
    return True, (f"panneau ouvert : {len(seen['sections'])} sections, filtre à {seen['filter']}, "
                  f"« Tous » des libellés éteint puis rallumé ; "
                  + (f"{len(columns)} colonne(s) de famille" if columns
                     else "aucune famille en colonne (aucune session ouverte)"))


def register_scenarios() -> None:
    from wama.common.services.nightly_tests import register
    register(
        id='cam_analyzer.display_panel', app='cam_analyzer', stage='ui',
        description=("Panneau « Affichage » de la page (2026-12-26) : le bouton l'ouvre, il porte ses "
                     "sections Détection, Mesures, Vue et le filtre de confiance ; « Tous » des libellés "
                     "les cache puis les remontre (gardé au compte, rendu tel quel ensuite) — aucun "
                     "traitement"),
        run=lambda ctx: check_display_panel(),
        timeout_s=180, vram_gb=0.0,
    )
