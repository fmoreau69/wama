"""
Scénarios nocturnes du Converter : ce que les gestes communs (dépôt, réglages, traitement, joués sur la
première nature que l'app accepte) n'exercent pas. Imports lourds DANS le callable `run` uniquement.
"""
from wama.common.services.nightly_tests import SkipScenario, register

PAGE = '/converter/'
#: Les réglages de la modale ouverte, tels qu'on les VOIT.
JS_SHOWN = """() => [...[...document.querySelectorAll('.modal.show')].pop()
    .querySelectorAll('[name]')].filter(e => e.offsetParent).map(e => e.name)"""


def _open_settings(page, gear):
    """Ouvre les réglages de la card et déplie la section du process, comme on le ferait."""
    gear.click(timeout=15000)
    page.wait_for_selector('.modal.show [name="object_unit"]', state='attached', timeout=15000)
    section = page.locator('.modal.show details:not([open]):has([name="object_unit"]) > summary')
    if section.count():
        section.first.click()
    page.wait_for_selector('.modal.show [name="object_unit"]', timeout=5000)


def check_object3d(launch: bool = True, shot: str = ''):
    """Un STL déposé devient une card d'objet 3D : ses réglages sont ceux de sa nature, la forme de
    collision n'apparaît que pour une sortie FBX, l'unité choisie est gardée ; ▶ (`launch`) rend un GLB à
    la taille dite, dessiné dans la card. (ok, détail)."""
    import tempfile
    import time
    from pathlib import Path

    from django.conf import settings
    from playwright.sync_api import sync_playwright

    from wama.common.services.ui_smoke import (BASE_URL, IDS_CARDS_JS, _add_after_deposit, _cards_after_mount,
                                               _drop_new_sessions, _exiger_la_page, _session_keys, _test_account_id,
                                               _test_session_key, accept_dialogs, witness_geometry)
    from wama.common.services.ui_smoke_accounts import GL_ARGS
    from wama.common.services.ui_smoke_matching import _cookie
    from wama.common.utils.media_probe import probe_object3d
    from wama.common.utils.queue_duplication import release_card_files
    from wama.converter.models import ConversionJob

    token, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (token and uid):
        raise SkipScenario('aucun compte de test disponible')
    known = set(ConversionJob.objects.filter(user_id=uid).values_list('pk', flat=True))
    sessions, verdicts = _session_keys(), []

    def born():
        return ConversionJob.objects.filter(user_id=uid, media_type='3d').exclude(pk__in=known).first()

    folder = tempfile.TemporaryDirectory()
    witness = Path(folder.name) / 'wama_temoin_objet.stl'
    witness.write_bytes(witness_geometry('.stl'))
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=GL_ARGS)
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                context.add_cookies(_cookie(token))
                page, errors = context.new_page(), []
                page.on('pageerror', lambda e: errors.append(str(e)[:160]))
                accept_dialogs(page)
                response = page.goto(BASE_URL.rstrip('/') + PAGE, wait_until='networkidle', timeout=60000)
                refused = _exiger_la_page(page, response, PAGE)
                if refused:
                    return refused
                before = set(page.evaluate(IDS_CARDS_JS))
                field = page.query_selector('[data-wama-nic] input[type=file]:not([id*="atch"])')
                field.set_input_files(str(witness))
                _add_after_deposit(page, field)
                pk, deadline = None, time.monotonic() + 45
                while pk is None and time.monotonic() < deadline:
                    pk = next((i for i in _cards_after_mount(page, IDS_CARDS_JS, 1500) if i not in before), None)
                if not pk:
                    return False, "déposer un STL n'a créé aucune card"
                gear = page.locator(f'.wama-card[data-id="{pk}"] .settings-btn[data-id]:visible').first
                _open_settings(page, gear)
                shown = page.evaluate(JS_SHOWN)
                verdicts.append(({'object_unit', 'object_max_faces', 'object_ground', 'object_close', 'object_remake'}
                                 <= set(shown), f"les réglages d'un objet 3D ({shown})"))
                verdicts.append((not {'resize_w', 'fps', 'sample_rate', 'object_collision'} & set(shown),
                                 "aucun réglage d'une autre nature, pas de collision pour un GLB"))
                modal = page.locator('.modal.show').last
                modal.locator('[name="output_format"]').select_option('fbx')
                page.wait_for_timeout(300)
                verdicts.append(('object_collision' in page.evaluate(JS_SHOWN),
                                 'la forme de collision apparaît pour un FBX'))
                modal.locator('[name="output_format"]').select_option('glb')
                modal.locator('[name="object_unit"]').select_option('m')
                if shot:
                    page.screenshot(path=shot)
                modal.locator('.save-settings-btn').click()
                page.wait_for_selector('.modal.show', state='detached', timeout=15000)
                _open_settings(page, gear)
                kept = page.locator('.modal.show [name="object_unit"]').last.input_value()
                verdicts.append((kept == 'm', f"l'unité choisie est gardée ({kept})"))
                if launch:
                    page.locator('.modal.show .save-and-restart-btn').last.click()
                    # La fin du traitement d'abord : la card dessine déjà l'objet DÉPOSÉ, et la page fermée sur ce
                    # dessin-là emportait le lancement (2026-12-27).
                    over = "id => fetch(`/converter/${id}/status/`).then(r => r.json()).then(" \
                           "j => ['SUCCESS', 'FAILURE'].includes(j.status))"
                    end = time.monotonic() + 120
                    while time.monotonic() < end and not page.evaluate(over, pk):
                        page.wait_for_timeout(1000)
                    drawn = f'.wama-card[data-id="{pk}"][data-status="SUCCESS"] .wama-object3d img[src]'
                    try:
                        page.wait_for_selector(drawn, timeout=30000)
                        verdicts.append((True, 'le résultat est dessiné dans la card'))
                    except Exception:
                        verdicts.append((False, "le résultat n'est pas dessiné dans la card"))
                    if shot:
                        page.screenshot(path=shot.replace('.png', '_done.png'))
                verdicts.append((not errors, f"JS en erreur : {' | '.join(errors)}" if errors else 'aucune erreur JS'))
            finally:
                browser.close()
        job = born()
        if launch and job:
            deadline = time.monotonic() + 30
            while job.status not in ('SUCCESS', 'FAILURE') and time.monotonic() < deadline:
                time.sleep(1)
                job.refresh_from_db()
            path = Path(settings.MEDIA_ROOT) / job.output_file.name if job.output_file else None
            size = probe_object3d(str(path))['attributes'].get('size') if path and path.exists() else None
            verdicts.append((size == [1.0, 2.0, 3.0], f'un GLB à la taille dite ({job.status}, {size}, '
                                                      f'{job.error_message!r})'))
    finally:
        _drop_new_sessions(sessions)
        folder.cleanup()
        for job in ConversionJob.objects.filter(user_id=uid, media_type='3d').exclude(pk__in=known):
            if job.status not in ('RUNNING',):
                paths = [Path(settings.MEDIA_ROOT) / f.name for f in (job.input_file, job.output_file) if f]
                release_card_files(job)
                job.delete()
                for path in paths:
                    path.unlink(missing_ok=True)
    missed = [said for ok, said in verdicts if not ok]
    if missed:
        return False, ' ; '.join(missed)
    return True, f"{len(verdicts)}/{len(verdicts)} : " + ' ; '.join(said for _ok, said in verdicts)


def register_scenarios():
    register(
        id='converter.object3d', app='converter', stage='ui',
        description="Un objet 3D déposé : ses réglages propres, la collision pour un FBX seulement, "
                    "l'unité gardée, un GLB à la taille dite, dessiné dans la card",
        run=lambda ctx: check_object3d(),
        timeout_s=240,
    )
