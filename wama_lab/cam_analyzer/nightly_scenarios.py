"""Scénarios nocturnes du cam_analyzer — les gestes de SA page, joués dans un vrai navigateur.

Le premier (2026-12-26) : le panneau « Affichage » — le panneau COMMUN des couches de surcouche
(`WamaOverlayLayers.panel`, `common/utils/overlay_layers.py`) que la page monte à la place de sa barre
d'icônes et de son curseur de confiance. Les tests V8 (`tests_cap_from_js.PreviewOverlayTest`) tiennent
la règle (cases maîtresses dérivées, écarts d'une famille d'objets, envois un par un) ; ce geste tient le
câblage dans la page : le bouton ouvre le panneau, ses sections et son filtre sont là, une case posée
est gardée au compte et redessine, et tout revient comme avant. Il ouvre une SESSION témoin (une vidéo
de mire, une voiture, un piéton, un marquage au sol), retirée ensuite par son identifiant : les colonnes
de famille n'existent que pour ce qu'une session porte.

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
    // Une case par colonne ET par section : les familles, chacune une fois.
    const columns = Array.from(new Set(Array.from(host.querySelectorAll('input[data-column]'))
        .map(c => c.getAttribute('data-column'))));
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


#: Les familles que la session témoin porte, dans l'ordre des colonnes : celles de sa répartition par
#: classe, puis les marquages au sol, que cette répartition ne compte pas.
WITNESS_FAMILIES = ['four_wheel', 'person', 'road_marking']

#: Éteindre puis rallumer la colonne d'une famille, en relevant ce que le calque de la caméra avant porte
#: de dessiné (pixels non transparents) et le choix tenu pour elle, pour une autre et pour la couche.
JS_FAMILY_COLUMN = """async (family) => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const L = window.WamaOverlayLayers;
    const box = () => document.querySelector('#overlayDisplayPanel input[data-column="' + family + '"]');
    const look = () => {
        const c = document.getElementById('canvas-front');
        let ink = -1;
        if (c && c.width && c.height) {
            const data = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
            ink = 0;
            for (let k = 3; k < data.length; k += 4) if (data[k]) ink += 1;
        }
        return {ink: ink, own: L.on('labels', family), layer: L.on('labels'), checked: box() ? box().checked : null};
    };
    if (!box()) return {missing: family};
    const seen = {start: look()};
    // « N° de piste » est éteinte par défaut : le premier clic allume toute la colonne, le second l'éteint.
    if (!box().checked) { box().click(); await wait(400); }
    seen.full = look();
    box().click(); await wait(400);
    seen.off = look();
    box().click(); await wait(400);
    seen.back = look();
    return seen;
}"""


def family_column_fault(family, seen) -> str:
    """Une colonne éteinte retire du dessin les objets de SA famille, et d'elle seule ; '' quand tout y est."""
    if not seen or seen.get('missing'):
        return f"la colonne « {family} » manque au panneau (vu {seen})"
    full, off, back = seen['full'], seen['off'], seen['back']
    if not full['ink'] > 0:
        return f"rien n'est dessiné sur la caméra avant de la session témoin (vu {seen})"
    if off['own'] is not False or off['layer'] is not True:
        return f"la colonne « {family} » éteinte ne cache pas cette famille, ou en touche d'autres (vu {seen})"
    if not 0 < off['ink'] < full['ink']:
        return f"la colonne « {family} » éteinte, le dessin ne perd pas ses objets, ou les perd tous (vu {seen})"
    if back['own'] is not True or back['ink'] != full['ink']:
        return f"la colonne « {family} » rallumée, le dessin n'est pas celui d'avant (vu {seen})"
    return ''


def _witness_session(user):
    """La session témoin du geste : une caméra avant, une mire de quelques secondes, et sur chaque image
    une voiture, un piéton et un marquage au sol nommé par une consigne libre."""
    from django.core.files.base import ContentFile

    from wama.common.services.ui_smoke import (WITNESS_VIDEO_RATE, WITNESS_VIDEO_SECONDS, WITNESS_VIDEO_SIZE,
                                               _witness_video)
    from wama_lab.cam_analyzer.models import AnalysisSession, CameraView, DetectionFrame
    width, height = WITNESS_VIDEO_SIZE
    session = AnalysisSession.objects.create(
        user=user, name='Témoin du panneau Affichage', status=AnalysisSession.Status.COMPLETED,
        results_summary={'by_class': {'car': 1, 'person': 1}})
    try:
        camera = CameraView(session=session, position='front', duration=WITNESS_VIDEO_SECONDS,
                            fps=WITNESS_VIDEO_RATE, width=width, height=height)
        camera.video_file.save('temoin_affichage.mp4', ContentFile(_witness_video()), save=True)

        def box(x0, y0, x1, y1):
            return [round(x0 * width), round(y0 * height), round(x1 * width), round(y1 * height)]
        left, top, right, bottom = box(0.1, 0.75, 0.5, 0.95)
        found = [{'class_name': 'car', 'confidence': 0.9, 'track_id': 1, 'bbox': box(0.1, 0.2, 0.4, 0.5)},
                 {'class_name': 'person', 'confidence': 0.8, 'track_id': 2, 'bbox': box(0.65, 0.2, 0.8, 0.6)},
                 {'type': 'sam3_marking', 'label': 'marquage témoin', 'confidence': 0.7,
                  'bbox': [left, top, right, bottom],
                  'polygon': [[left, top], [right, top], [right, bottom], [left, bottom]]}]
        DetectionFrame.objects.bulk_create(
            DetectionFrame(camera=camera, frame_number=n, timestamp=n / WITNESS_VIDEO_RATE, detections=found)
            for n in range(int(WITNESS_VIDEO_SECONDS * WITNESS_VIDEO_RATE)))
    except Exception:
        _drop_witness_session(session)
        raise
    return session


def _drop_witness_session(session) -> None:
    """Retire la session témoin, ELLE SEULE : sa vidéo, ses lignes d'exécution, puis elle."""
    from wama.common.services import process_runs
    for camera in session.cameras.all():
        if camera.video_file:
            camera.video_file.delete(save=False)
    process_runs.safely(process_runs.forget, session)
    session.delete()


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
    errors, columns_seen = [], {}
    # Le geste part des défauts : ce que le compte avait posé lui est rendu à la fin.
    for family, choices in had_families.items():
        save_user_layers(user, {key: None for key in choices}, family=family)
    session = None
    try:
        session = _witness_session(user)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1600, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                page.on('pageerror', lambda e: errors.append(str(e)[:160]))
                page.goto(BASE_URL.rstrip('/') + '/lab/cam-analyzer/', wait_until='load', timeout=90000)
                page.wait_for_timeout(2500)
                page.select_option('#sessionSelect', str(session.id))
                try:
                    page.wait_for_selector('#overlayDisplayPanel input[data-column="road_marking"]',
                                           state='attached', timeout=15000)
                except Exception:
                    pass   # dit plus bas : la colonne qui manque est le défaut cherché
                page.wait_for_timeout(800)
                seen = page.evaluate(JS_DISPLAY_PANEL)
                for family in WITNESS_FAMILIES:
                    columns_seen[family] = page.evaluate(JS_FAMILY_COLUMN, family)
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
        if session is not None:
            _drop_witness_session(session)
    fault = display_panel_fault(seen)
    if not fault and seen.get('columns') != WITNESS_FAMILIES:
        fault = f"les colonnes ne sont pas les familles que la session porte (vu {seen.get('columns')})"
    fault = fault or next(filter(None, (family_column_fault(f, columns_seen.get(f)) for f in WITNESS_FAMILIES)), '')
    if fault:
        return False, fault
    if errors:
        return False, f"panneau juste mais JS en erreur : {' | '.join(errors)}"
    return True, (f"panneau ouvert : {len(seen['sections'])} sections, filtre à {seen['filter']}, "
                  f"« Tous » des libellés éteint puis rallumé ; colonnes {', '.join(WITNESS_FAMILIES)} éteintes "
                  "puis rallumées une à une, le dessin de la caméra avant les suit")


def register_scenarios() -> None:
    from wama.common.services.nightly_tests import register
    register(
        id='cam_analyzer.display_panel', app='cam_analyzer', stage='ui',
        description=("Panneau « Affichage » de la page (2026-12-26) : le bouton l'ouvre, il porte ses "
                     "sections Détection, Mesures, Vue et le filtre de confiance ; « Tous » des libellés "
                     "les cache puis les remontre (gardé au compte, rendu tel quel ensuite) ; sur une "
                     "session témoin, la colonne de chaque famille d'objets (véhicules, personnes, "
                     "marquages au sol) retire puis rend son dessin — aucun traitement"),
        run=lambda ctx: check_display_panel(),
        timeout_s=180, vram_gb=0.0,
    )
