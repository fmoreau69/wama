"""Scénarios nocturnes `ui` — les MENUS : contextuel (cascade, clavier), « Envoyer vers » de l'arbre,
état de la médiathèque dans le menu d'une card, clavier du sous-menu « Bac à sable ».

Versés le 2026-09-14 de la sonde de session `sonde_menus_v4.py`, à la question de Fabien : « tu as
ajouté tous les tests nécessaires, y compris pour les menus contextuels ? ». Non : le COMPORTEMENT
n'était attesté que par une sonde de bloc-notes — qui meurt avec la session. Ce qu'elle a trouvé en
une soirée le justifie : un menu refermé 7 ms après son ouverture par un `scroll` programmatique,
deux apps offertes pour un dossier sans rien déclarer, et ↓ détourné par Bootstrap dans
« Bac à sable ». Aucun test Python ne voit ça : les briques s'exécutent SERVIES.

Module à part d'`ui_smoke.py` (même raison qu'`ui_smoke_matching`) ; il en réutilise les briques et
ne redéfinit rien. ⚠ Tout l'ORM est HORS du contexte Playwright (`SynchronousOnlyOperation`).
"""
import json
import re
import time
import uuid
from contextlib import nullcontext
from pathlib import Path

from django.conf import settings

from .ui_smoke import (BASE_URL, console_text, IGNORED_CONSOLE, TEMP_READY, _drop_new_sessions, _exiger_la_page,
                       _fichier_temoin, _forget_file, _in_plain_thread, _session_keys, _test_account_id,
                       _test_session_key, accept_dialogs, open_session, set_confirm_extra, set_delete_files)
from .ui_smoke_matching import _bilan, _cookie, _retirer

ARBRE = '#filemanager-tree'
#: L'arbre est un volet de `base.html` : n'importe quelle page d'app le porte. Le converter ne
#: mobilise aucun modèle — rien de lourd ne se charge pour atteindre le volet.
PAGE = '/converter/'

JS_ACTIF = """() => { const a = document.activeElement;
    return {texte: (a.textContent || '').trim().slice(0, 40), menu: a.classList.contains('wama-card-menu'),
            dans_sous: !!a.closest('.wama-cm-sous'), id: a.id || ''}; }"""
JS_SOUS = """() => [...document.querySelectorAll('.wama-cm-sous .wama-cm-item')]
    .map(b => [b.textContent.trim(), (b.querySelector('i') || {}).className || ''])"""


def _temoin(folder: Path, nom: str, ext: str) -> Path:
    """Un fichier témoin VALIDE pour `ext` (brique `_fichier_temoin`), déposé sous `nom`."""
    source = _fichier_temoin(ext)
    cible = folder / nom
    cible.write_bytes(source.read_bytes())
    source.unlink(missing_ok=True)
    return cible


def _ouvrir(p, jeton, accept=True):
    """Navigateur + page authentifiée, avec le relevé d'erreurs. Rend `(navigateur, page, erreurs)`.
    Les confirmations (`window.confirm`) sont ACCEPTÉES : le retrait de la médiathèque en demande une — sauf
    `accept=False`, pour le geste qui éprouve la fenêtre elle-même."""
    nav = p.chromium.launch()
    ctx = nav.new_context(viewport={'width': 1500, 'height': 1000})
    ctx.add_cookies(_cookie(jeton))
    page = ctx.new_page()
    errors = []
    page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
    page.on('pageerror', lambda e: errors.append(f'PAGEERROR {e}'))
    if accept:
        accept_dialogs(page)
    return nav, page, errors


def _console(errors):
    garde = [x for x in errors if not any(tok in x for tok in IGNORED_CONSOLE)]
    return (not garde, f'console : {len(garde)} erreur(s) {garde[:1]}')


def _attendre_sous(page):
    """Le sous-menu est résolu au serveur : on attend la FIN du chargement, jamais un délai fixe."""
    page.wait_for_selector('.wama-cm-sous', timeout=5000)
    page.wait_for_function("() => !document.querySelector('.wama-cm-sous .fa-spinner')", timeout=15000)


def _arbre_pret(page, noms):
    page.wait_for_selector(f'{ARBRE} .jstree-anchor', timeout=30000)
    page.wait_for_function(TEMP_READY, timeout=30000)
    page.evaluate("() => FileManager.tree.open_node('section_user')")
    for nom in noms:
        page.wait_for_selector(f'{ARBRE} .jstree-anchor:text-is("{nom}")', timeout=40000)
    page.wait_for_timeout(600)          # fin de l'animation d'ouverture du dossier


def _section_verdicts(page, name) -> list:
    """Les SECTIONS de l'explorateur, un arbre chacune (`[data-fm-section]`), répondent comme un seul : chaque
    racine du serveur a la sienne ; choisir dans l'une lâche l'autre, sauf avec Ctrl ; chercher `name` ne
    laisse que la section qui le porte ; un fichier temporaire glissé sur Applications n'y va pas."""
    out, tree = [], '[data-fm-section="{}"]'.format
    picked = "() => FileManager.tree.get_selected(true).map(n => n.text)"
    roots = page.evaluate("""async () => {
        const said = await (await fetch(FILEMANAGER_CONFIG.apiTreeUrl)).json();
        return [said.map(n => n.id), [...document.querySelectorAll('[data-fm-section]')]
            .map(e => (e.querySelector('li.jstree-node') || {}).id || '')]; }""")
    out.append((roots[0] == roots[1], f"une section par racine du serveur ({roots[0]}, à l'écran {roots[1]})"))
    page.evaluate("() => FileManager.tree.open_node('section_apps')")
    page.wait_for_timeout(500)
    app = f"{tree('section_apps')} li[id=\"section_apps\"] > ul > li > .jstree-anchor"
    file = f"{tree('section_user')} .jstree-anchor:text-is(\"{name}\")"
    label = page.locator(app).first.inner_text().strip()
    page.click(file)
    page.locator(app).first.click()
    alone = page.evaluate(picked)
    page.click(file, modifiers=['Control'])
    both = page.evaluate(picked)
    out.append((alone == [label] and sorted(both) == sorted([label, name]),
                f"une seule sélection d'une section à l'autre ({alone}), Ctrl en garde deux ({both})"))
    where = "() => FileManager.tree.get_node(FileManager.tree.get_selected()[0]).parent"
    page.click(file)
    home = page.evaluate(where)
    page.locator(file).drag_to(page.locator(app).first)
    page.wait_for_timeout(400)
    kept = page.locator(file).count()
    page.click(file)
    out.append((kept == 1 and page.evaluate(where) == home,
                f"glissé sur « {label} », le fichier temporaire reste chez lui ({kept})"))
    page.fill('#filemanager-tree-filter', name)
    page.wait_for_timeout(700)
    shown = [s for s in roots[0] if page.locator(tree(s)).is_visible()]
    page.fill('#filemanager-tree-filter', '')
    page.wait_for_timeout(700)
    back = [s for s in roots[0] if page.locator(tree(s)).is_visible()]
    out.append((shown == ['section_user'] and back == roots[0],
                f"chercher « {name} » ne laisse que sa section ({shown}), vider la recherche les rend ({back})"))
    page.evaluate("() => FileManager.tree.deselect_all()")
    return out


def _open_app_verdicts(page) -> list:
    """Chaque ligne d'Applications OUVRE son app (2026-12-29) : un lien au bout de la ligne, au-delà du nom ; une app à
    plusieurs domaines les offre par sa flèche, comme son clic droit ; la ligne, elle, se déplie toujours."""
    page.goto(BASE_URL + PAGE, wait_until='load', timeout=60000)
    page.wait_for_selector('li[id="section_apps"]', timeout=40000)
    page.evaluate("() => FileManager.tree.open_node('section_apps')")
    page.wait_for_selector('li[id="section_apps"] > ul > li [data-fm-open]', timeout=15000)
    page.wait_for_timeout(500)
    menu = '.wama-card-menu .wama-cm-item'
    found = page.evaluate("""() => [...document.querySelectorAll('li[id="section_apps"] > ul > li')].map(li => {
        const node = FileManager.tree.get_node(li.id).original, a = li.querySelector(':scope > .jstree-anchor').getBoundingClientRect();
        const link = li.querySelector(':scope > .wama-title-actions [data-fm-open]'), more = li.querySelector(':scope > .wama-title-actions [data-fm-domains]');
        const at = (more || link || li).getBoundingClientRect();
        return { app: !!node.app_node, id: li.id, href: link && link.getAttribute('href'), said: node.opens && node.opens.url,
                 domains: node.opens ? node.opens.domains.map(d => d.label) : [], more: !!more, clear: a.right <= at.left + 1,
                 tab: [...li.querySelectorAll(':scope > .wama-title-actions > *')].every(e => e.tabIndex === -1) }; })""")
    rows = [r for r in found if r['app']]
    wrong = [r for r in rows if not r['href'] or r['href'] != r['said'] or r['more'] != bool(r['domains']) or not r['clear'] or not r['tab']]
    out = [(len(rows) > 5 and not wrong, f"chaque app a son lien, à droite de son nom ({len(rows)} lignes ; en défaut : {wrong[:2]})")]
    several = next((r for r in rows if r['domains']), None)
    if several:
        line = f'li[id="{several["id"]}"]'
        page.click(f'{line} > .wama-title-actions [data-fm-domains]')
        page.wait_for_selector(menu, timeout=5000)
        offered = [t.strip() for t in page.locator(menu).all_inner_texts()]
        page.keyboard.press('Escape')
        page.click(f'{line} > .jstree-anchor', button='right')
        page.wait_for_selector(menu, timeout=5000)
        right = [t.strip() for t in page.locator(menu).all_inner_texts()]
        page.keyboard.press('Escape')
        out.append((offered == several['domains'] and right[1:1 + len(offered)] == offered and right[0].startswith('Ouvrir'),
                    f"la flèche liste ses domaines, le clic droit aussi ({offered} ; {right[:4]})"))
    target = next(r for r in rows if r['href'] != page.evaluate('() => location.pathname'))
    with page.expect_navigation(wait_until='load', timeout=60000):
        page.click(f'li[id="{target["id"]}"] > .wama-title-actions [data-fm-open]')
    landed = page.evaluate('() => location.pathname')
    out.append((landed == target['href'], f"un clic sur le lien ouvre l'app ({target['href']} → {landed})"))
    return out


def _folded_folder_verdict(page, temp):
    """Un dossier replié le RESTE, un dossier ouvert aussi, au rechargement et à deux actualisations rapprochées de
    l'arbre — « Temporaires », que le serveur ouvre à la première visite, et un sous-dossier (2026-12-26 : le
    premier se rouvrait à chaque page, le second se repliait toujours). `temp` : le dossier temporaire du compte."""
    inner, seen = temp / 'wama_temoin_dossier', []
    inner.mkdir(exist_ok=True)
    (inner / 'temoin.txt').write_text('temoin', encoding='utf-8')
    ids = ['section_user', '_'.join(('folder', *inner.parts[-4:]))]
    state = lambda: page.evaluate("ids => ids.map(id => FileManager.tree.is_open(id))", ids)        # noqa: E731

    def reload():
        page.reload(wait_until='networkidle', timeout=60000)
        page.wait_for_function(TEMP_READY, timeout=30000)
        page.wait_for_timeout(1000)
    try:
        reload()
        for on in (False, True):
            for one in (ids if on else reversed(ids)):      # le parent d'abord : replié, il n'a pas lu ses enfants
                page.wait_for_function("id => !!FileManager.tree.get_node(id)", arg=one, timeout=15000)
                page.evaluate("([id, on]) => FileManager.tree[on ? 'open_node' : 'close_node'](id)", [one, on])
            page.wait_for_timeout(700)               # l'animation, puis la garde de jsTree (100 ms)
            reload()
            seen.append(state())
            page.evaluate("() => { FileManager.tree.refresh(); FileManager.tree.refresh(); }")
            page.wait_for_timeout(1500)
            _until(lambda: state() == [on, on], page)        # une machine chargée relit plus lentement que ça
            seen.append(state())
    finally:
        (inner / 'temoin.txt').unlink(missing_ok=True)
        inner.rmdir()
    return (seen == [[False, False]] * 2 + [[True, True]] * 2,
            f"replié puis ouvert, « Temporaires » et son sous-dossier gardent leur état ({seen})")


#: Le début du nom de ce que les gestes de dépôt créent, au dossier temporaire comme à la médiathèque.
DROPPED = 'wama_temoin_depot'

#: Lâche un fichier du POSTE (`name`, son contenu en base 64) sur l'élément : ce que le navigateur envoie à un vrai dépôt.
_OS_DROP_JS = """([where, name, mime, b64]) => {
    const el = document.querySelector(where), data = new DataTransfer();
    data.items.add(new File([Uint8Array.from(atob(b64), c => c.charCodeAt(0))], name, {type: mime}));
    const fire = type => el.dispatchEvent(new DragEvent(type, {bubbles: true, cancelable: true, dataTransfer: data}));
    fire('dragenter'); fire('dragover');
    const lit = el.classList.contains('drag-over');
    fire('drop');
    return [lit, el.classList.contains('drag-over')]; }"""


def _witness_b64(suffix) -> str:
    import base64
    source = _fichier_temoin(suffix)
    try:
        return base64.b64encode(source.read_bytes()).decode()
    finally:
        source.unlink(missing_ok=True)


def _deposit_verdicts(page, folder) -> list:
    """« Temporaires » reçoit (2026-12-28, demande de Fabien) : un fichier du poste lâché sur la section s'y dépose ; son
    « + » ouvre la fenêtre qui porte la zone de dépôt et l'adresse, et ce qu'on y choisit arrive, la fenêtre refermée."""
    out, section = [], '[data-wama-brick="my_files"]'
    line = lambda name: page.locator(f'[data-fm-section="section_user"] .jstree-anchor:text-is("{name}")')   # noqa: E731

    def arrives(name):
        try:
            line(name).first.wait_for(state='visible', timeout=15000)
        except Exception:
            return False
        return (folder / name).is_file()
    name, body = f'{DROPPED}_a.png', _witness_b64('.png')
    lit = page.evaluate(_OS_DROP_JS, [section, name, 'image/png', body])
    out.append((lit == [True, False] and arrives(name),
                f'un fichier du poste lâché sur la section « Temporaires » y arrive ({lit})'))
    page.click(f'{section} .wama-title-actions button')
    page.wait_for_selector('#fmDepositModal.show #filemanager-dropzone', state='visible', timeout=5000)
    page.wait_for_timeout(400)
    offered = page.locator('#fmDepositModal #fmFetchUrlInput').is_visible()
    name = f'{DROPPED}_b.png'
    with page.expect_file_chooser(timeout=5000) as chooser:
        page.click('#fmDepositModal #filemanager-dropzone')
    import base64
    chooser.value.set_files({'name': name, 'mimeType': 'image/png', 'buffer': base64.b64decode(body)})
    came = arrives(name)
    page.wait_for_timeout(500)
    shut = not page.locator('#fmDepositModal').is_visible()
    out.append((offered and came and shut, f"son « + » ouvre le dépôt, l'adresse à côté ({offered}) ; le fichier choisi arrive "
                                           f"({came}), la fenêtre se referme ({shut})"))
    return out


def _library_verdicts(page, temp_name, card_wanted) -> list:
    """La MÉDIATHÈQUE dans l'explorateur (2026-12-28) : son « + » ouvre la fenêtre commune sur sa card d'ajout, rien à y
    choisir ; un fichier du poste lâché sur la section, ou un fichier temporaire, s'y ajoute sous la nature qu'on dit ou
    que son format impose, et se montre aussitôt dans l'arbre ; la recherche le trouve ; son menu l'envoie sans le
    renommer ni le retirer ; glissé sur la card d'entrée, il fait une card. `card_wanted()` : combien la file en porte."""
    out, section = [], '[data-wama-brick="media_files"]'
    shown = lambda name: page.locator(f'[data-fm-section="section_library"] .jstree-anchor:text-is("{name}")')   # noqa: E731
    modal = '#wama-mediapicker-modal'
    page.click(f'{section} .wama-title-actions button')
    page.wait_for_selector(f'{modal} [data-library-add]', state='visible', timeout=15000)
    page.wait_for_selector(f'{modal} [data-mp-tab]', timeout=15000)
    choosing = page.evaluate("() => ['mp-choose'].filter(id => document.getElementById(id).offsetHeight).length"
                             " + [...document.querySelectorAll('[data-mp-choosing]')].filter(e => e.offsetHeight).length")
    path = page.evaluate('() => location.pathname')
    page.click(f'{modal} #mp-close')
    page.wait_for_selector(modal, state='hidden', timeout=5000)
    out.append((choosing == 0 and path == PAGE, f"le « + » de la médiathèque ouvre sa card d'ajout sur place, rien à choisir ({choosing}, {path})"))

    def added(stem, nature=None):
        """La fenêtre a pris le fichier : la nature dite si elle la demande, l'ajout vu, la fenêtre refermée."""
        page.wait_for_selector(f'{modal} [data-mp-tab]', timeout=15000)
        asked = None
        if nature:
            page.wait_for_selector(f'{modal} [data-mp-nature]', state='visible', timeout=10000)
            asked = page.locator(f'{modal} [data-mp-nature]').count()
            page.click(f'{modal} [data-mp-nature="{nature}"]')
        page.wait_for_selector(f'{modal} .mp-asset-card:has-text("{stem}")', timeout=30000)
        page.click(f'{modal} #mp-close')
        page.wait_for_selector(modal, state='hidden', timeout=5000)
        return asked
    sound, image = f'{DROPPED}_son', temp_name.rsplit('.', 1)[0]
    page.evaluate(_OS_DROP_JS, [section, f'{sound}.wav', 'audio/wav', _witness_b64('.wav')])
    asked = added(sound, 'audio_sfx')
    page.evaluate("() => FileManager.tree.open_node('section_user')")
    page.locator(f'[data-fm-section="section_user"] .jstree-anchor:text-is("{temp_name}")').drag_to(page.locator(section))
    try:
        many = page.locator(f'{modal} [data-mp-nature]')
        page.wait_for_function("() => document.querySelector('#wama-mediapicker-modal [data-mp-tab]')", timeout=15000)
        page.wait_for_timeout(500)
        added(image, 'image' if many.count() else None)
        taken = True
    except Exception as error:
        taken = str(error)[:160]
    out.append((asked and asked > 1 and taken is True, "lâchés sur la section, un son du poste demande sa nature "
                f"({asked} possibles), un fichier temporaire s'ajoute ({taken})"))

    # Dans l'arbre, sans recharger la page ; et la recherche n'en laisse que la section.
    page.evaluate("() => FileManager.tree.open_node('section_library')")
    page.wait_for_function("() => !!FileManager.tree.get_node('library_image')", timeout=15000)
    for _turn in range(15):                              # l'arbre se relit encore après l'ajout : on rouvre, comme à la main
        page.evaluate("() => FileManager.tree.open_node('library_image')")
        page.wait_for_timeout(700)
        if shown(image).count() and shown(image).first.is_visible():
            break
    shown(image).first.wait_for(state='visible', timeout=5000)
    page.evaluate("() => FileManager.tree.close_node('library_audio_sfx')")
    page.fill('#filemanager-tree-filter', sound)
    page.wait_for_timeout(1500)
    found = shown(sound).count() and shown(sound).first.is_visible()
    alone = [s for s in page.evaluate("() => [...document.querySelectorAll('[data-fm-section]')].filter(e => e.offsetHeight).map(e => e.dataset.fmSection)")]
    page.fill('#filemanager-tree-filter', '')
    page.wait_for_timeout(900)
    out.append((bool(found) and alone == ['section_library'], f"la recherche trouve un fichier de la médiathèque dans sa section ({found}, {alone})"))
    shown(image).first.click(button='right')
    page.wait_for_timeout(400)
    menu = [t.strip() for t in page.locator('.wama-card-menu .wama-cm-item').all_inner_texts()]
    _fermer_menus(page)
    says = lambda word: any(word in t for t in menu)                                            # noqa: E731
    out.append((says('Envoyer') and not says('Renommer') and not says('Supprimer'),
                f'son menu l\'envoie, il ne se renomme ni ne se retire ici ({menu})'))
    before = card_wanted()
    entry = page.locator('[data-wama-brick="entry_card"]:visible').first
    shown(image).first.drag_to(entry)
    page.wait_for_timeout(1200)
    held = entry.inner_text()
    entry.get_by_text('Ajouter à la file').first.click()
    for _turn in range(20):
        if card_wanted() > before:
            break
        page.wait_for_timeout(500)
    out.append(('pointé, non copié' in held and card_wanted() == before + 1,
                f'glissé sur la card d\'entrée, il y est désigné sans copie et fait une card ({before} → {card_wanted()})'))
    return out


def _fermer_menus(page):
    for _ in range(3):
        page.keyboard.press('Escape')
    page.wait_for_timeout(150)


def _sortie_converter(uid, nom):
    """Un job converter TERMINÉ dont la sortie est un VRAI fichier sous le dossier de sortie de
    l'app — la forme que l'arbre liste et que l'adapter déclare. Rend `(job, chemin_absolu)`.
    Partagé par les scénarios C et E (2026-09-18) : deux semis divergents auraient mesuré deux
    formes de sortie. ⚠ ORM : à appeler HORS du contexte Playwright."""
    from wama.common.models import JOB_STATUS_CHOICES
    from wama.common.utils.media_paths import app_media_dir
    from wama.converter.models import ConversionJob

    # `JOB_STATUS_CHOICES` ne porte que `SUCCESS` : les deux autres branches étaient une
    # défensive sans objet, et `DONE` a été retiré du vocabulaire le 2026-09-18.
    fini = next(c for c, _ in JOB_STATUS_CHOICES if c == 'SUCCESS')
    rel = f"{app_media_dir('converter', uid, 'output')}/{nom}"
    sortie = Path(settings.MEDIA_ROOT) / rel
    sortie.parent.mkdir(parents=True, exist_ok=True)
    source = _fichier_temoin(sortie.suffix)
    sortie.write_bytes(source.read_bytes())
    source.unlink(missing_ok=True)
    job = ConversionJob.objects.create(user_id=uid, input_filename=nom, media_type='image',
                                       output_format=sortie.suffix.lstrip('.'), status=fini,
                                       progress=100)
    job.output_file.name = rel
    job.save(update_fields=['output_file'])
    return job, sortie


# ═══════════════════════════════════════════════════════════════════════════════════════════
# A. CLAVIER dans le menu contextuel (brique commune, surface : l'arbre de fichiers)
# ═══════════════════════════════════════════════════════════════════════════════════════════

def check_tree_menu_keyboard():
    """Le menu de l'arbre se parcourt au clavier. (ok, detail)"""
    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario

    jeton, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (jeton and uid):
        raise SkipScenario('aucun compte de test disponible')
    folder = Path(settings.MEDIA_ROOT) / f'users/{uid}/temp'
    folder.mkdir(parents=True, exist_ok=True)
    temoin = _temoin(folder, 'wama_temoin_menu_clavier.png', '.png')
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, jeton)
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                arrivee = _exiger_la_page(page, resp, PAGE)
                if arrivee:
                    return arrivee
                _arbre_pret(page, [temoin.name])
                page.click(f'{ARBRE} .jstree-anchor:text-is("{temoin.name}")', button='right')
                page.wait_for_timeout(300)
                verdicts.append((page.evaluate(JS_ACTIF)['menu'], "le menu prend le focus à l'ouverture"))

                vus = []
                for _ in range(12):
                    page.keyboard.press('ArrowDown')
                    vus.append(page.evaluate(JS_ACTIF)['texte'])
                    if vus[-1].startswith('Envoyer vers'):
                        break
                verdicts.append((vus[-1].startswith('Envoyer vers'), f'↓ parcourt les entrées : {vus}'))

                page.keyboard.press('ArrowRight')
                # Le GESTE mesuré : un → qui n'ouvre rien doit rendre un VERDICT nommé, pas une
                # exception de délai (contre-épreuve du 14/09 sur l'ancien code : « Timeout »).
                try:
                    _attendre_sous(page)
                except Exception:
                    verdicts.append((False, '→ n\'ouvre AUCUN sous-menu (navigation au clavier absente)'))
                    verdicts.append(_console(errors))
                    return _bilan(verdicts)
                page.wait_for_timeout(200)
                a = page.evaluate(JS_ACTIF)
                verdicts.append((a['dans_sous'], f"→ ouvre le sous-menu ET y entre (focus « {a['texte']} »)"))

                page.keyboard.press('ArrowLeft')
                page.wait_for_timeout(150)
                n_sous = page.evaluate("document.querySelectorAll('.wama-cm-sous').length")
                a = page.evaluate(JS_ACTIF)
                verdicts.append((n_sous == 0 and a['texte'].startswith('Envoyer vers'),
                                 f"← remonte (sous-menus {n_sous}, focus « {a['texte']} »)"))

                # Entrée sur une entrée à sous-menu : le clic qu'elle produit (`detail` 0) ouvre le
                # sous-menu ET y fait entrer le focus, comme → (clavier commun, 2026-10-29 : une
                # entrée qui a le focus garde Entrée, le clic est natif).
                page.keyboard.press('Enter')
                try:
                    _attendre_sous(page)
                    page.wait_for_timeout(200)
                    a = page.evaluate(JS_ACTIF)
                    verdicts.append((a['dans_sous'], f"Entrée ouvre le sous-menu ET y entre (focus « {a['texte']} »)"))
                except Exception:
                    verdicts.append((False, "Entrée n'ouvre AUCUN sous-menu"))
                page.keyboard.press('ArrowLeft')
                page.wait_for_timeout(150)

                page.keyboard.press('Escape')
                page.wait_for_timeout(150)
                n_menus = page.evaluate("document.querySelectorAll('.wama-card-menu').length")
                a = page.evaluate(JS_ACTIF)
                verdicts.append((n_menus == 0 and a['id'].endswith('_anchor'),
                                 f"Échap ferme et rend le focus au fichier (menus {n_menus}, focus #{a['id']})"))
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        temoin.unlink(missing_ok=True)
    return _bilan(verdicts)


# ═══════════════════════════════════════════════════════════════════════════════════════════
# B. « ENVOYER VERS » de l'arbre = le résolveur SERVEUR (fichier, sélection, dossier)
# ═══════════════════════════════════════════════════════════════════════════════════════════

def check_tree_send_to_menus():
    """Les sous-menus « Envoyer vers » de l'arbre montrent EXACTEMENT ce que rend le serveur. (ok, detail)

    L'attendu est calculé AVANT le navigateur par `send_to` lui-même : le scénario ne compare pas
    le menu à une liste recopiée — il vérifie que l'arbre n'a plus de dérivation à lui.
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.services.send_to import destinations, destinations_dossier

    jeton, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (jeton and uid):
        raise SkipScenario('aucun compte de test disponible')
    user = get_user_model().objects.get(pk=uid)
    folder = Path(settings.MEDIA_ROOT) / f'users/{uid}/temp'
    folder.mkdir(parents=True, exist_ok=True)
    t_png = _temoin(folder, 'wama_temoin_envoi_a.png', '.png')
    t_wav = _temoin(folder, 'wama_temoin_envoi_b.wav', '.wav')
    rel = lambda f: f'users/{uid}/temp/{f.name}'
    attendu_fichier = [d['libelle'] for d in destinations(user, [rel(t_png)])]
    attendu_selection = [f"{d['libelle']} ({len(d['acceptes'])}/2 fichiers)"
                         for d in destinations(user, [rel(t_png), rel(t_wav)], partiel=True)]
    attendu_dossier = [d['libelle'] for d in destinations_dossier(user, f'users/{uid}/temp')]
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, jeton)
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                arrivee = _exiger_la_page(page, resp, PAGE)
                if arrivee:
                    return arrivee
                _arbre_pret(page, [t_png.name, t_wav.name])
                a_png = f'{ARBRE} .jstree-anchor:text-is("{t_png.name}")'

                page.click(a_png, button='right')
                page.hover('.wama-card-menu .wama-cm-item:has-text("Envoyer vers")')
                _attendre_sous(page)
                vu = [e[0] for e in page.evaluate(JS_SOUS)]
                verdicts.append((bool(attendu_fichier) and vu == attendu_fichier,
                                 f'fichier .png : menu {vu} / serveur {attendu_fichier}'))
                _fermer_menus(page)

                page.evaluate("""([a, b]) => { const t = FileManager.tree;
                    const id = n => [...document.querySelectorAll('#filemanager-tree .jstree-anchor')]
                        .find(x => x.textContent.trim() === n).closest('.jstree-node').id;
                    t.deselect_all(); [a, b].forEach(n => t.select_node(id(n))); }""", [t_png.name, t_wav.name])
                page.click(a_png, button='right')
                page.wait_for_timeout(200)
                entree = page.evaluate("""() => [...document.querySelectorAll('.wama-card-menu .wama-cm-item')]
                    .map(b => b.textContent.trim()).find(t => t.startsWith('Envoyer'))""")
                titre = page.evaluate("() => (document.querySelector('.wama-cm-titre') || {}).textContent || ''")
                verdicts.append((entree == 'Envoyer 2 fichier(s) vers…' and titre.startswith('2 '),
                                 f'sélection de 2 : entrée « {entree} », titre « {titre} »'))
                page.hover('.wama-card-menu .wama-cm-item:has-text("Envoyer 2")')
                _attendre_sous(page)
                vu = [e[0] for e in page.evaluate(JS_SOUS)]
                verdicts.append((bool(attendu_selection) and vu == attendu_selection,
                                 f'sélection png+wav (partiel ANNONCÉ) : menu {vu} / serveur {attendu_selection}'))
                _fermer_menus(page)

                verdicts += _section_verdicts(page, t_png.name)
                page.click(f'{ARBRE} .jstree-anchor:text-is("Temporaires")', button='right')
                page.hover('.wama-card-menu .wama-cm-item:has-text("Envoyer dossier vers")')
                _attendre_sous(page)
                vu = [e[0] for e in page.evaluate(JS_SOUS)]
                verdicts.append((bool(attendu_dossier) and vu == attendu_dossier,
                                 f'dossier : menu {vu} / serveur {attendu_dossier}'))
                _fermer_menus(page)
                verdicts.append(_folded_folder_verdict(page, folder))
                verdicts += _deposit_verdicts(page, folder)
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        t_png.unlink(missing_ok=True)
        t_wav.unlink(missing_ok=True)
        for left in folder.glob(f'{DROPPED}*'):
            left.unlink()
    return _bilan(verdicts)


#: Les deux « + » qui font entrer une APPLICATION (`wama-access.js`).
_ASKS_ACCESS, _CREATES_APP = '[data-wama-adds="access"]', '[data-wama-adds="sandbox_app"]'


def _window_choice(page, opener) -> tuple:
    """La fenêtre qu'ouvre `opener` : ce qu'on y choisit (valeurs, familles) et son bouton."""
    opener.click()
    box = page.locator('.wama-confirm.show')
    box.wait_for(state='visible', timeout=10000)
    return box, box.locator('select option').evaluate_all('all => all.map(o => o.value)'), \
        box.locator('select optgroup').evaluate_all('all => all.map(o => o.label)')


def check_access_windows():
    """Les « + » de « Applications » et du « Bac à sable » (2026-12-28), vus par un compte qui n'a rien à demander ni à
    créer, puis par un développeur à qui on retire, le temps du geste, l'accès à une app du bac à sable (il les a
    toutes : `get_test_dev_user`). (ok, detail) — l'envoi est RETENU par le test : une vraie demande préviendrait les
    administrateurs, une vraie création toucherait le dépôt."""
    from playwright.sync_api import sync_playwright

    from django.contrib.auth import get_user_model

    from wama.accounts.access_options import access_options, may_ask
    from wama.accounts.app_access import KIND_APP
    from wama.accounts.models import AccessGrant
    from wama.common.sandbox import creation_choices
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user

    plain, uid, developer = _test_session_key('converter'), _test_account_id('converter'), get_test_dev_user()
    if not (plain and uid):
        raise SkipScenario('aucun compte de test disponible')
    before, verdicts = _session_keys(), []
    asks = may_ask(get_user_model().objects.get(pk=uid))
    births = {f"app:{a['app']}" for a in creation_choices()['apps']} | {f"manifest:{m['path']}" for m in creation_choices()['manifests']}
    lent = AccessGrant.in_force().filter(subject_type=AccessGrant.SUBJECT_USER, subject_id=developer.pk, kind=KIND_APP).first()
    if lent is None:
        raise SkipScenario('aucune app au bac à sable : rien à demander, la fenêtre ne se mesure pas')
    session = open_session(developer).session_key
    try:
        AccessGrant.objects.filter(pk=lent.pk).update(state=AccessGrant.STATE_REVOKED)
        options = access_options(developer)
        left = {f"role:{r['key']}" for r in options['roles'] if not r['pending']} | {
            f"app:{a['app']}" for a in options['apps'] if not a['pending']}
        if not left:
            raise SkipScenario('rien à demander pour le compte développeur de test : la fenêtre ne se mesure pas')
        with sync_playwright() as p:
            for token, who in ((plain, 'plain'), (session, 'developer')):
                nav, page, errors = _ouvrir(p, token, accept=False)
                try:
                    resp = page.goto(BASE_URL + PAGE, wait_until='load', timeout=60000)
                    refused = _exiger_la_page(page, resp, PAGE)
                    if refused:
                        return refused
                    page.wait_for_function(TEMP_READY, timeout=30000)
                    page.evaluate("() => window.FileManager.tree.open_node('section_apps')")
                    level = page.locator('#world_sandbox')
                    if who == 'plain':
                        seen = [page.locator(sel).count() for sel in (f'#filemanager-sidebar {_ASKS_ACCESS}', _CREATES_APP)]
                        verdicts.append((seen == [1 if asks else 0, 0] and not level.count(),
                                         f'sans rien à demander ni droit de créer, aucun « + » ne le propose ({seen})'))
                        verdicts.append(_console(errors))
                        continue
                    sent = []

                    def held(route):
                        if route.request.method != 'POST':
                            route.continue_()
                            return
                        sent.append(route.request.post_data or '')
                        route.fulfill(status=200, content_type='application/json', body='{"done": true, "id": 0, "job_id": "test"}')
                    page.route(lambda url: '/app-access/request/' in url or '/role-request/' in url or '/api/sandbox/create/' in url, held)
                    box, values, kinds = _window_choice(page, page.locator(f'#filemanager-sidebar {_ASKS_ACCESS}'))
                    verdicts.append((set(values) == left and len(values) == len(left) and kinds,
                                     f'le « + » d\'« Applications » offre ce qui reste à demander, et rien d\'autre ({len(values)} sur {len(left)}, {kinds})'))
                    box.locator('[data-confirm-cancel]').click()
                    box.wait_for(state='detached', timeout=5000)
                    verdicts.append((not sent, 'annuler ne demande rien'))
                    box, values, _kinds = _window_choice(page, page.locator(f'#filemanager-sidebar {_ASKS_ACCESS}'))
                    box.locator('select').select_option(values[-1])
                    box.locator('[data-confirm-ok]').click()
                    asked = _until(lambda: len(sent) == 1, page)
                    kind, _, what = values[-1].partition(':')
                    verdicts.append((asked and f'name="{kind}"' in sent[0] and what in sent[0],
                                     f'la demande choisie part seule ({values[-1]})'))
                    box.wait_for(state='detached', timeout=5000)
                    level.wait_for(state='visible', timeout=10000)
                    openers = [('du niveau « Bac à sable »', level.locator(f':scope > .wama-title-actions {_CREATES_APP}'))]
                    menu = page.locator(f'.wama-nav-sous-menu {_CREATES_APP}')
                    verdicts.append((menu.count() == 1, 'le menu des applications offre la même création, sous « Bac à sable »'))
                    for name, opener in openers:
                        box, values, kinds = _window_choice(page, opener)
                        verdicts.append((set(values) == births, f'le « + » {name} offre d\'où une app peut naître ({len(values)} sur {len(births)}, {kinds})'))
                        folded = level.get_attribute('class') or ''
                        box.locator('select').select_option(values[-1])
                        box.locator('[data-confirm-ok]').click()
                        made = _until(lambda: len(sent) == 2, page)
                        verdicts.append((made and values[-1].partition(':')[2] in sent[-1] and level.get_attribute('class') == folded,
                                         f'la création part, sans ouvrir ni fermer le niveau ({values[-1]})'))
                        box.wait_for(state='detached', timeout=5000)
                    page.locator(f'.dropdown:has({_CREATES_APP}) > [data-bs-toggle="dropdown"]').click()
                    page.locator(f'.wama-nav-sous:has({_CREATES_APP}) > a').hover()
                    box, values, _kinds = _window_choice(page, menu)
                    verdicts.append((set(values) == births, f'depuis le menu, la même fenêtre ({len(values)})'))
                    box.locator('[data-confirm-cancel]').click()
                    verdicts.append(_console(errors))
                finally:
                    nav.close()
    finally:
        AccessGrant.objects.filter(pk=lent.pk).update(state=AccessGrant.STATE_GRANTED)
        _drop_new_sessions(before)
    return _bilan(verdicts)


#: Le nom d'un média gardé est du texte libre, parfois celui que lui donne une banque : celui-ci en ferait une balise.
HOSTILE_NAME = '<img src=x onerror="window.wamaInjected = 1"> témoin'


def _library_names_verdicts(page, held) -> list:
    """Ce que l'arbre fait du NOM d'un média gardé (2026-12-28, relecture) : il l'écrit, sans jamais l'exécuter ; la
    recherche le trouve aussi par son FICHIER ; son aperçu se parcourt avec ses voisins, même sans extension au nom."""
    line = f'#asset_{held.pk}_anchor'
    page.evaluate("() => FileManager.tree.open_node('section_library')")
    page.wait_for_function("() => !!FileManager.tree.get_node('library_image')", timeout=15000)
    page.evaluate("() => FileManager.tree.open_node('library_image')")
    page.wait_for_selector(line, state='visible', timeout=15000)
    page.wait_for_timeout(500)
    said = page.evaluate("s => { const a = document.querySelector(s);"
                         " return [a.textContent.trim(), a.querySelectorAll('img').length, !!window.wamaInjected]; }", line)
    out = [(said == [HOSTILE_NAME, 0, False], f"un nom de média s'écrit tel quel, sans devenir du HTML ({said})")]
    stem = Path(held.file.name).stem
    page.fill('#filemanager-tree-filter', stem)
    page.wait_for_timeout(1500)
    found = [page.locator(line).is_visible(), page.locator('#filemanager-search-said').inner_text().strip()]
    page.fill('#filemanager-tree-filter', '')
    page.wait_for_timeout(900)
    out.append((found == [True, ''], f'cherché par le nom de son fichier, il est trouvé ({found})'))
    page.evaluate("id => FileManager.tree.open_node(id)", 'library_image')
    page.locator(line).dblclick(position={'x': 30, 'y': 10})         # le nom long dépasse du volet
    counter = page.locator('.wama-preview-counter:visible').first
    try:
        counter.wait_for(state='visible', timeout=10000)
        walk = counter.inner_text().strip()
    except Exception:
        walk = ''
    for _turn in range(10):                              # une fenêtre qui s'ouvre encore ignore Échap
        page.wait_for_timeout(500)
        if not page.locator('.modal.show, .modal-backdrop').count():
            break
        page.keyboard.press('Escape')
    out.append((bool(re.fullmatch(r'\d+ / (?!1$)\d+', walk)), f'son aperçu se parcourt avec ses voisins (« {walk} »)'))
    return out


def check_explorer_library():
    """La médiathèque dans l'explorateur, geste par geste (`_library_verdicts`). (ok, detail) — ce qu'il crée (quatre
    assets, une card) est retiré, les fichiers du compte d'avant intacts."""
    from django.core.files.base import ContentFile
    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario
    from wama.converter.models import ConversionJob
    from wama.media_library.models import UserAsset

    token, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (token and uid):
        raise SkipScenario('aucun compte de test disponible')
    folder = Path(settings.MEDIA_ROOT) / f'users/{uid}/temp'
    folder.mkdir(parents=True, exist_ok=True)
    witness = _temoin(folder, f'{DROPPED}_image.png', '.png')
    for left in UserAsset.objects.filter(user_id=uid, file__contains=f'/{DROPPED}_'):      # un passage coupé : ses témoins
        _retirer(left)
    assets = set(UserAsset.objects.filter(user_id=uid).values_list('id', flat=True))
    jobs = set(ConversionJob.objects.filter(user_id=uid).values_list('id', flat=True))
    before, verdicts = _session_keys(), []
    try:
        held = [UserAsset.objects.create(user_id=uid, asset_type='image', name=name,
                                         file=ContentFile(witness.read_bytes() + stem.encode(), name=f'{DROPPED}_{stem}.png'))   # autres octets : aucun doublon
                for name, stem in ((HOSTILE_NAME, 'rec0412'), ('voisin', 'rec0413'))]
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                refused = _exiger_la_page(page, resp, PAGE)
                if refused:
                    return refused
                _arbre_pret(page, [witness.name])
                verdicts += _library_names_verdicts(page, held[0])
                cards = lambda: page.locator('.wama-card[data-id]:not(.is-batch)').count()      # noqa: E731
                verdicts += _library_verdicts(page, witness.name, cards)
                verdicts += _open_app_verdicts(page)
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        ConversionJob.objects.filter(user_id=uid).exclude(id__in=jobs).delete()
        for asset in UserAsset.objects.filter(user_id=uid).exclude(id__in=assets):
            _retirer(asset)
        witness.unlink(missing_ok=True)
    return _bilan(verdicts)


# ═══════════════════════════════════════════════════════════════════════════════════════════
# C. MÉDIATHÈQUE dans le menu d'une CARD : + → rangé → ✓ → retrait
# ═══════════════════════════════════════════════════════════════════════════════════════════

def check_card_menu_library_state():
    """Le sous-menu médiathèque d'une card DIT l'état persisté et permet le retrait. (ok, detail)

    Sème un job converter TERMINÉ avec une sortie, range, vérifie la coche, retire, puis contrôle
    en base que la copie a disparu et que la sortie de l'app est intacte. Nettoie tout.
    """
    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario
    from wama.converter.models import ConversionJob
    from wama.media_library.models import UserAsset

    jeton, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (jeton and uid):
        raise SkipScenario('aucun compte de test disponible')
    job, sortie = _sortie_converter(uid, 'wama_temoin_menu_mediatheque.png')
    assets_avant = set(UserAsset.objects.filter(user_id=uid).values_list('id', flat=True))
    carte = f'.wama-card[data-id="{job.id}"]:not(.is-batch)'
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, jeton)
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                arrivee = _exiger_la_page(page, resp, PAGE)
                if arrivee:
                    return arrivee
                verdicts += _cycle_mediatheque(page, carte, attendus=None)
                verdicts.append(_console(errors))
            finally:
                nav.close()
        # En base, HORS du navigateur : la copie a disparu, la sortie de l'app est intacte.
        restants = UserAsset.objects.filter(source_app='converter', source_pk=job.pk).count()
        verdicts.append((restants == 0, f'base : {restants} asset(s) encore rangé(s) depuis le job'))
        verdicts.append((sortie.exists(), "la sortie de l'app n'a pas été touchée par le retrait"))
    finally:
        _drop_new_sessions(before)
        for asset in UserAsset.objects.filter(user_id=uid).exclude(id__in=assets_avant):
            _retirer(asset)
        ConversionJob.objects.filter(pk=job.pk).delete()
        sortie.unlink(missing_ok=True)
    return _bilan(verdicts)


def check_card_menu_versions(shot: str = '', mutations: dict = None):
    """Le menu « … » d'une card réussie range ses gestes de version sous UNE entrée « Versions »
    (Fabien, 2026-12-08, `CARD_DESIGN` : deux gestes sur la même chose ne se suivent pas dans un menu).
    Désactivées (une card neuve, 2026-12-13), le sous-menu n'offre que « Activer les versions » ; le
    geste joué, il offre « Garder cette version » (et « … et relancer ») puis « Désactiver les
    versions », que le scénario rejoue pour rendre la card comme il l'a trouvée. Puis la corbeille d'UNE
    version, au volet (2026-12-28) : elle seule part, avec son fichier ; l'autre et la card restent. Enfin la card change
    de FICHIER (2026-12-31) : reprendre la version faite de l'ancien le dit, et le rend. (ok, detail) —
    `mutations` `{script: (old, new)}` : une contre-épreuve jouée dans la page seule ; `shot` : une
    capture du sous-menu ouvert, versions activées."""
    import re

    from playwright.sync_api import sync_playwright
    from wama.common.services import revisions
    from wama.common.services.nightly_tests import SkipScenario
    from wama.converter.models import ConversionJob

    jeton, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (jeton and uid):
        raise SkipScenario('aucun compte de test disponible')
    job, output = _sortie_converter(uid, 'wama_temoin_menu_versions.png')
    second = output.with_name('wama_temoin_menu_versions_2.png')
    source = output.with_name('wama_temoin_menu_versions_entree.png')
    replaced = []

    def keep_two():
        """Deux versions, chacune son fichier : la première gardée, le résultat remplacé, puis gardé."""
        card = ConversionJob.objects.get(pk=job.pk)
        source.write_bytes(output.read_bytes())
        card.input_file.name = source.relative_to(settings.MEDIA_ROOT).as_posix()
        card.save(update_fields=['input_file'])
        first = revisions.keep_version('converter', card).number
        second.write_bytes(output.read_bytes() + b'2')
        card.refresh_from_db()
        card.output_file.name = second.relative_to(settings.MEDIA_ROOT).as_posix()
        card.save(update_fields=['output_file'])
        return first, revisions.keep_version('converter', card).number

    def change_file():
        from django.core.files.uploadedfile import SimpleUploadedFile
        from wama.common.services import card_inputs
        from wama.common.utils.media_paths import ReceivedInput
        name = 'wama_temoin_menu_versions_neuf.png'
        card = ConversionJob.objects.get(pk=job.pk)
        card_inputs.change(card, 'work', [ReceivedInput(name, SimpleUploadedFile(name, second.read_bytes()))], user=card.user)
        replaced.append(card.input_file.path)

    def card_state():
        card = ConversionJob.objects.filter(pk=job.pk).first()
        return card and (Path(card.output_file.path).name, card.status)
    carte = f'.wama-card[data-id="{job.id}"]:not(.is-batch)'
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, jeton)
            try:
                for script, (old, new) in (mutations or {}).items():
                    def swap(route, _request=None, old=old, new=new):
                        body = route.fetch().text()
                        route.fulfill(body=body.replace(old, new), content_type='application/javascript')
                    page.route(re.compile(re.escape(script) + r'(\?|$)'), swap)
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                arrivee = _exiger_la_page(page, resp, PAGE)
                if arrivee:
                    return arrivee
                page.wait_for_selector(carte, timeout=20000)
                relance = page.evaluate(f"""() => !!document.querySelector('{carte} .wama-cycle-btn[data-cycle-action="restart"]:not([data-process])')""")
                page.click(carte, button='right')
                page.wait_for_selector('.wama-card-menu .wama-cm-item', timeout=5000)
                racine = page.evaluate(JS_RACINE)
                verdicts.append(('Garder cette version' not in racine,
                                 f"la racine du menu n'offre pas les gestes de version à plat ({racine})"))
                verdicts.append((sum(1 for t in racine if t.startswith('Versions')) == 1,
                                 f"une entrée « Versions » unique à la racine ({racine})"))

                def submenu():
                    page.hover('.wama-card-menu .wama-cm-item:has-text("Versions")')
                    page.wait_for_selector('.wama-cm-sous .wama-cm-item', timeout=5000)
                    return [t for t, _ic in page.evaluate(JS_SOUS)]

                def play(label):
                    with page.expect_response(lambda r: '/versions/switch/' in r.url
                                              and r.request.method == 'POST', timeout=10000):
                        page.click(f'.wama-cm-sous .wama-cm-item:has-text("{label}")')
                    page.keyboard.press('Escape')
                    page.click(carte, button='right')
                    page.wait_for_selector('.wama-card-menu .wama-cm-item', timeout=5000)

                if any(t.startswith('Versions') for t in racine):
                    off = submenu()
                    verdicts.append((off == ['Activer les versions'],
                                     f'désactivées, le sous-menu n’offre que de les activer ({off})'))
                    if off == ['Activer les versions']:
                        play('Activer les versions')
                        on = submenu()
                        wanted = ['Garder cette version'] + (['Garder cette version et relancer'] if relance
                                                             else []) + ['Désactiver les versions']
                        verdicts.append((on == wanted, f'activées, le sous-menu offre {wanted} ({on})'))
                        if shot:
                            page.screenshot(path=shot)
                        if 'Désactiver les versions' in on:
                            play('Désactiver les versions')
                            verdicts.append((submenu() == ['Activer les versions'],
                                             'désactivées de nouveau : seulement « Activer »'))
                gone, stays = _in_plain_thread(keep_two)
                page.reload(wait_until='networkidle')
                page.locator(f'{carte} .wcv3-head').first.click()
                bin_of = '.wama-version-delete[data-version="%s"]'
                page.wait_for_selector(bin_of % gone, timeout=15000)
                before_click = _in_plain_thread(card_state)
                page.evaluate("() => { window.__wamaConfirmSeen = []; }")
                with page.expect_response(lambda r: '/versions/' in r.url and r.request.method == 'POST',
                                          timeout=10000) as answered:
                    page.click(bin_of % gone)
                page.wait_for_timeout(1500)
                asked = [s['text'] for s in page.evaluate("() => window.__wamaConfirmSeen")]
                verdicts.append((len(asked) == 1 and f'Supprimer la version {gone} ?' in asked[0],
                                 f'la corbeille de la version {gone} demande avant d’effacer ({asked})'))
                left = [page.locator(bin_of % n).count() for n in (gone, stays)]
                verdicts.append((answered.value.ok and left == [0, 1],
                                 f'version {gone} supprimée : elle seule quitte la liste ({left})'))
                verdicts.append((not output.exists() and second.exists()
                                 and _in_plain_thread(card_state) == before_click,
                                 'son fichier part ; celui de l’autre version et la card ne bougent pas'))
                _in_plain_thread(change_file)
                page.reload(wait_until='networkidle')
                page.locator(f'{carte} .wcv3-head').first.click()
                take = f'.wama-version-restore[data-version="{stays}"]'
                page.wait_for_selector(take, timeout=15000)
                page.evaluate("() => { window.__wamaConfirmSeen = []; }")
                with page.expect_response(lambda r: '/restore/' in r.url, timeout=15000) as answered:
                    page.click(take)
                asked = [s['text'] for s in page.evaluate("() => window.__wamaConfirmSeen")]
                verdicts.append((len(asked) == 1 and source.name in asked[0], f'la reprise dit de quel fichier elle vient ({asked})'))
                back = _in_plain_thread(lambda: ConversionJob.objects.get(pk=job.pk).input_file.path)
                verdicts.append((answered.value.ok and Path(back) == source, f'la card reprend le fichier de cette version ({Path(back).name})'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        ConversionJob.objects.filter(pk=job.pk).delete()
        output.unlink(missing_ok=True)
        second.unlink(missing_ok=True)
        for path in (source, *replaced):
            _in_plain_thread(lambda path=path: _forget_file(path))
    return _bilan(verdicts)


def check_card_protection(neutralize: str = ''):
    """« Protection ▸ » du menu « … » (2026-12-29, `ROADMAP §16.4bis`). (ok, detail)

    Une card : « Données sensibles » posé, la pastille paraît sans recharger la page, le niveau est coché, un
    rechargement le garde, le volet droit le dit ; « Aucune » la retire. Un LOT : ses cards prennent sa pastille et leur
    menu dit d'où elle vient. Une DISCUSSION : le bouton de sa tuile. `neutralize` ('chip' : la page ne peint
    plus) : la contre-épreuve, qui doit échouer."""
    import re

    from playwright.sync_api import sync_playwright
    from wama.common.models import Conversation, ElementProtection
    from wama.common.services.nightly_tests import SkipScenario
    from wama.converter.models import ConversionBatch, ConversionJob

    token, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (token and uid):
        raise SkipScenario('aucun compte de test disponible')
    job, output = _sortie_converter(uid, 'wama_temoin_protection.png')
    lot = ConversionBatch.objects.create(user_id=uid, total=2)
    parts = [ConversionJob.objects.create(user_id=uid, input_filename=f'temoin_protection_{n}.png', batch=lot)
             for n in (1, 2)]
    talk = Conversation.objects.create(user_id=uid, surface='web', thread_key='wama-smoke-protection',
                                       title='Témoin de la protection')
    card = f'.wama-card[data-id="{job.id}"]:not(.is-batch)'
    chip = ' .wama-protection-chip'
    before, verdicts = _session_keys(), []

    def shown(page, selector, wanted):
        """La pastille de `selector` devient `wanted` ('' : aucune) dans le délai d'un geste."""
        try:
            page.wait_for_function("""([sel, wanted]) => {
                const found = document.querySelector(sel);
                return ((found && found.dataset.level) || '') === wanted; }""", arg=[selector, wanted], timeout=8000)
            return True
        except Exception:                                      # le délai passé : l'écart est le verdict
            return False

    def submenu(page):
        page.hover('.wama-card-menu:not(.wama-cm-sous) .wama-cm-item:has-text("Protection")')
        page.wait_for_selector('.wama-cm-sous .wama-cm-item:has-text("Aucune")', timeout=8000)
        return page.evaluate("() => document.querySelector('.wama-cm-sous').innerText")

    def choose(page, label):
        with page.expect_response(lambda r: '/protection/set/' in r.url, timeout=10000) as answer:
            page.click(f'.wama-card-menu .wama-cm-item:has-text("{label}")')
        page.keyboard.press('Escape')
        return answer.value.ok

    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                if neutralize == 'chip':
                    def swap(route, _request=None):
                        route.fulfill(body=route.fetch().text().replace("if (!state) return;", "return;"),
                                      content_type='application/javascript')
                    page.route(re.compile(r'wama-protection\.js(\?|$)'), swap)
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                missing = _exiger_la_page(page, resp, PAGE)
                if missing:
                    return missing
                page.wait_for_selector(card, timeout=20000)
                page.click(card, button='right')
                text = submenu(page)
                verdicts.append(('Verrouillée' in text and 'Données sensibles' in text, 'les deux niveaux sont offerts'))
                verdicts.append((choose(page, 'Données sensibles'), 'le niveau est posé'))
                verdicts.append((shown(page, card + chip, 'sensitive'), 'la pastille paraît sans recharger la page'))
                page.reload(wait_until='networkidle')
                verdicts.append((shown(page, card + chip, 'sensitive'), 'elle est là après un rechargement'))
                page.click(card, position={'x': 6, 'y': 6})                  # le bord : le centre est l'aperçu
                page.wait_for_selector('.wama-detail-protection', timeout=8000)
                verdicts.append(('Données sensibles' in page.inner_text('.wama-detail-protection'), 'le volet droit le dit'))
                page.click(card, button='right')
                submenu(page)
                held = page.evaluate("""() => [...document.querySelectorAll('.wama-cm-sous .wama-cm-item')]
                    .filter(b => b.querySelector('.wama-cm-coche')).map(b => b.textContent.trim())""")
                verdicts.append((held == ['Données sensibles'], f'le niveau en vigueur est coché ({held})'))
                verdicts.append((choose(page, 'Aucune') and shown(page, card + chip, ''), '« Aucune » la retire'))

                page.locator(f'.batch-group[data-batch-id="{lot.id}"] .wama-card.is-batch').first.click(
                    button='right', position={'x': 6, 'y': 6})
                submenu(page)
                verdicts.append((choose(page, 'Verrouillée'), 'un lot se verrouille'))
                part = f'.wama-card[data-id="{parts[0].id}"]:not(.is-batch)'
                verdicts.append((shown(page, part + chip, 'locked'), 'ses cards prennent sa pastille'))
                page.evaluate("""(sel) => { const c = document.querySelector(sel), b = c.getBoundingClientRect();
                    c.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true,
                        clientX: Math.max(5, b.left + 5), clientY: Math.max(5, b.top + 5)})); }""", part)
                verdicts.append(('se lève là' in submenu(page), 'le menu d\'une card du lot dit d\'où elle vient'))
                page.keyboard.press('Escape')

                path = '/common/discussions/'
                resp = page.goto(BASE_URL + path, wait_until='networkidle', timeout=60000)
                missing = _exiger_la_page(page, resp, path)
                if missing:
                    return missing
                button = f'[data-protection="discussions"][data-pk="{talk.pk}"]'
                page.click(button)
                page.wait_for_selector('.wama-card-menu .wama-cm-item:has-text("Verrouillée")', timeout=8000)
                choose(page, 'Verrouillée')
                page.wait_for_function("(sel) => document.querySelector(sel).textContent.includes('Verrouillée')",
                                       arg=button, timeout=8000)
                verdicts.append((True, 'une discussion se protège depuis sa tuile'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        kept = set(ElementProtection.objects.exclude(level='').filter(
            object_id__in=[str(job.pk), str(lot.pk), str(talk.pk)], set_by_id=uid).values_list('object_id', 'level'))
        verdicts.append((kept == {(str(lot.pk), 'locked'), (str(talk.pk), 'locked')}, f'en base : {sorted(kept)}'))
    finally:
        _drop_new_sessions(before)
        ElementProtection.objects.filter(
            object_id__in=[str(row.pk) for row in (job, lot, talk, *parts)], set_by_id=uid).delete()
        ConversionJob.objects.filter(pk__in=[job.pk, *(row.pk for row in parts)]).delete()
        ConversionBatch.objects.filter(pk=lot.pk).delete()
        talk.delete()
        output.unlink(missing_ok=True)
    return _bilan(verdicts)


def check_protection_request(neutralize: str = ''):
    """Lever la protection qu'un AUTRE tient (2026-12-29, `protection_requests`). (ok, detail)

    Le compte de test a une card tirée d'une card protégée du compte développeur : son menu le dit et propose « Demander
    à la lever » ; demandée, l'entrée devient « en attente ». L'autre la trouve sur « Mes partages », ouvre la demande,
    lit ce qu'elle lève, accepte ; la pastille quitte la card, et reste sur la source. `neutralize` ('ask' : la page
    ne reçoit plus ce qui est à demander) : la contre-épreuve, qui doit échouer."""
    import json
    import re

    from playwright.sync_api import sync_playwright
    from wama.common.models import ElementProtection, LineageLink, Notification, ObjectGrant
    from wama.common.services import lineage, protection
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.converter.models import ConversionJob

    token, uid = _test_session_key('converter'), _test_account_id('converter')
    holder_token, holder = _test_session_key('describer_01'), get_test_dev_user()      # le compte DÉVELOPPEUR
    if not (token and holder_token and uid and holder) or holder.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    source = ConversionJob.objects.create(user=holder, input_filename='temoin_protection_source.png')
    drawn = ConversionJob.objects.create(user_id=uid, input_filename='temoin_protection_tiree.png')
    lineage.record(drawn, relation=LineageLink.RELATION_COPY, source=source, user=drawn.user)
    protection.set_level(holder, source, protection.SENSITIVE)
    card = f'.wama-card[data-id="{drawn.id}"]:not(.is-batch)'
    before, verdicts, line = _session_keys(), [], None

    def submenu(page):
        page.click(card, button='right', position={'x': 6, 'y': 6})
        page.hover('.wama-card-menu:not(.wama-cm-sous) .wama-cm-item:has-text("Protection")')
        page.wait_for_selector('.wama-cm-sous .wama-cm-item:has-text("Aucune")', timeout=8000)
        return page.inner_text('.wama-cm-sous')

    def on_the_queue(p, wanted):
        """Ouvre la file du demandeur ; la card porte, ou non, sa pastille."""
        nav, page, errors = _ouvrir(p, token)
        if neutralize == 'ask':
            def swap(route, _request=None):
                answer = route.fetch()
                route.fulfill(response=answer, body=json.dumps({**answer.json(), 'ask': None}))
            page.route(re.compile(r'/protection/read/'), swap)
        resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
        missing = _exiger_la_page(page, resp, PAGE)
        if not missing:
            page.wait_for_selector(card, timeout=20000)
            page.wait_for_timeout(1500)
            verdicts.append((page.locator(f'{card} .wama-protection-chip').count() == wanted,
                             'la card porte la protection de sa source' if wanted else 'la pastille a quitté la card'))
        return nav, page, errors, missing

    try:
        with sync_playwright() as p:
            nav, page, errors, missing = on_the_queue(p, 1)
            try:
                if missing:
                    return missing
                text = submenu(page)
                offered = 'Demander à la lever' in text
                verdicts.append((offered and 'dont il est tiré' in text, 'le menu dit d\'où elle vient et propose de la demander'))
                if offered:
                    with page.expect_response(lambda r: '/protection/ask/' in r.url, timeout=10000) as answer:
                        page.click('.wama-cm-sous .wama-cm-item:has-text("Demander à la lever")')
                    verdicts.append((answer.value.ok, 'la demande part'))
                    page.keyboard.press('Escape')
                    page.wait_for_timeout(500)
                    verdicts.append(('Demande de levée en attente' in submenu(page), 'le menu la dit en attente'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        line = ObjectGrant.objects.filter(level='unprotect', object_id=drawn.pk, granted_by_id=uid).first()
        verdicts.append((line is not None and line.beneficiary_id == holder.pk, 'elle est adressée à qui tient la source'))
        if line is not None:
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, holder_token)
                try:
                    page.goto(BASE_URL + '/common/shares/', wait_until='networkidle', timeout=60000)
                    page.click(f'[data-incoming="{line.pk}"] a:has-text("Répondre")')
                    page.wait_for_selector('[data-request-answer="1"]', timeout=15000)
                    said = page.inner_text('[data-request-protection]')
                    verdicts.append(('Données sensibles' in said and source.input_filename in said,
                                     f'la page dit ce qu\'elle lève ({said})'))
                    page.click('[data-request-answer="1"]')
                    page.wait_for_selector('[data-request-answer]', state='detached', timeout=20000)
                    verdicts.append(('Accordé' in page.inner_text('[data-request-state]'), 'elle est accordée'))
                    verdicts.append(_console(errors))
                finally:
                    nav.close()
            with sync_playwright() as p:
                nav, page, errors, missing = on_the_queue(p, 0)
                nav.close()
            verdicts.append((protection.level_of(source) == protection.SENSITIVE, 'la source reste protégée'))
    finally:
        _drop_new_sessions(before)
        ObjectGrant.objects.filter(level='unprotect', object_id=drawn.pk, granted_by_id=uid).delete()
        Notification.objects.filter(recipient_id__in=[uid, holder.pk], kind__startswith='protection_',
                                    title__contains=drawn.input_filename).delete()
        ids = [str(source.pk), str(drawn.pk)]
        for row in (drawn, source):
            row.delete()
        ElementProtection.objects.filter(app='converter', object_type='ConversionJob', object_id__in=ids).delete()
    return _bilan(verdicts)


def _cycle_mediatheque(page, carte, attendus=None):
    """Le CYCLE du sous-menu « Ajouter à la médiathèque… » d'une card : + → rangé → ✓ → retrait.
    Partagé par le scénario C (converter, rôles) et F (transcriber, formats — 2026-09-18) : le
    menu ne sait rien de l'archétype, le cycle non plus. `attendus` : libellés que le sous-menu
    doit montrer AVANT tout rangement (None = seulement « au moins un + »). Rend des verdicts."""
    verdicts = []
    page.wait_for_selector(carte, timeout=20000)

    def sous_menu():
        page.click(carte, button='right')
        page.hover('.wama-card-menu .wama-cm-item:has-text("Ajouter à la médiathèque")')
        _attendre_sous(page)
        return page.evaluate(JS_SOUS)

    e1 = sous_menu()
    plus = [lib for lib, ic in e1 if 'fa-plus' in ic]
    verdicts.append((bool(plus) and not any('fa-check' in ic for _, ic in e1),
                     f'avant : aucune entrée cochée {e1}'))
    if attendus is not None:
        verdicts.append((plus == list(attendus), f'entrées offertes {plus} / attendu {list(attendus)}'))
    if plus:
        page.click(f'.wama-cm-sous .wama-cm-item:has-text("{plus[0]}")')
        page.wait_for_timeout(1500)
        e2 = sous_menu()
        coche = page.query_selector('.wama-cm-sous .wama-cm-item:has(i.fa-check)')
        verdicts.append((coche is not None and any(lib == plus[0] and 'fa-check' in ic
                                                  for lib, ic in e2),
                         f'après rangement : « {plus[0]} » est COCHÉ {e2}'))
        # Sans coche, pas de retrait à cliquer : on le DIT au lieu d'attendre 30 s un
        # sélecteur absent (la contre-épreuve sur un serveur ancien finissait en délai).
        if coche is not None:
            coche.click()
            page.wait_for_timeout(1500)
            e3 = sous_menu()
            verdicts.append((not any('fa-check' in ic for _, ic in e3),
                             f'après retrait (confirmé) : plus de coche {e3}'))
        else:
            verdicts.append((False, 'retrait non jouable : aucune coche à cliquer'))
        _fermer_menus(page)
    return verdicts


# ═══════════════════════════════════════════════════════════════════════════════════════════
# F. MÉDIATHÈQUE d'une app LATE-BINDING (transcriber) : les FORMATS du ⬇, rendus à la demande
# ═══════════════════════════════════════════════════════════════════════════════════════════

def check_card_menu_library_late_binding():
    """Sur une card transcriber, le sous-menu médiathèque offre les FORMATS du bouton ⬇ (document),
    range un rendu, coche, retire — et l'asset rangé est bien le rendu du builder. (ok, detail)

    2026-09-18 (relevé de Fabien : « il y a les apps early et late binding »). Avant : « Rien à
    ranger » sur un transcript terminé. L'attendu vient d'`export_choices`, pas d'une liste.
    """
    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario
    from wama.media_library.models import UserAsset
    from wama.media_library.services import export_choices
    from wama.transcriber.models import Transcript

    page_app = '/transcriber/'
    jeton, uid = _test_session_key('transcriber'), _test_account_id('transcriber')
    if not (jeton and uid):
        raise SkipScenario('aucun compte de test disponible')
    t = Transcript.objects.create(user_id=uid, text='Témoin de menu médiathèque late-binding.',
                                  status='SUCCESS')
    attendus = [c['label'] for c in export_choices('transcriber', {'result_text': t.text})]
    assets_avant = set(UserAsset.objects.filter(user_id=uid).values_list('id', flat=True))
    carte = f'.wama-card[data-id="{t.id}"]:not(.is-batch)'
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, jeton)
            try:
                resp = page.goto(BASE_URL + page_app, wait_until='networkidle', timeout=60000)
                arrivee = _exiger_la_page(page, resp, page_app)
                if arrivee:
                    return arrivee
                verdicts += _cycle_mediatheque(page, carte, attendus=attendus)
                verdicts.append(_console(errors))
            finally:
                nav.close()
        restants = UserAsset.objects.filter(source_app='transcriber', source_pk=t.pk).count()
        verdicts.append((restants == 0, f'base : {restants} asset(s) encore rangé(s) depuis le transcript'))
    finally:
        _drop_new_sessions(before)
        for asset in UserAsset.objects.filter(user_id=uid).exclude(id__in=assets_avant):
            _retirer(asset)
        Transcript.objects.filter(pk=t.pk).delete()
    return _bilan(verdicts)


# ═══════════════════════════════════════════════════════════════════════════════════════════
# E. GESTES D'ÉLÉMENT dans l'ARBRE : sur un fichier de SORTIE, les mêmes que sur la card
# ═══════════════════════════════════════════════════════════════════════════════════════════

JS_RACINE = """() => [...document.querySelectorAll('.wama-card-menu:not(.wama-cm-sous) .wama-cm-item')]
    .map(b => b.textContent.trim())"""
JS_ATTENTE = "() => !!document.querySelector('.wama-card-menu:not(.wama-cm-sous) .wama-cm-attente')"
GESTES_D_ELEMENT = ('Partager…', 'Ajouter à la médiathèque…', 'Ajouter au RAG')


def check_tree_item_menu():
    """L'arbre offre, sur un fichier de SORTIE, les gestes d'élément du menu « … » — et sur un
    dépôt temporaire le seul geste du FICHIER, « Ajouter au RAG ». (ok, detail)

    2026-09-18 (demande de Fabien). L'attendu n'est pas recopié : il est RELEVÉ sur la card du
    même job, sur la même page — l'arbre doit montrer la même liste (moins « Envoyer vers… »,
    qu'il possède déjà par chemin), résolue au serveur APRÈS l'ouverture du menu.
    2026-10-14 (Fabien : « ajouter des fichiers au RAG depuis le filemanager ») : un fichier qui
    n'est la sortie de rien a « Ajouter au RAG » — et le geste est JOUÉ sur un texte témoin,
    le fragment constaté en base après la fermeture du navigateur (l'ORM ne s'appelle pas dans
    le contexte Playwright).
    """
    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario
    from wama.converter.models import ConversionJob
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.media_library.models import ASSET_TYPES
    from wama.media_library.services import admissible_roles

    jeton, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (jeton and uid):
        raise SkipScenario('aucun compte de test disponible')
    job, sortie = _sortie_converter(uid, 'wama_temoin_menu_element.png')
    dossier_temp = Path(settings.MEDIA_ROOT) / f'users/{uid}/temp'
    dossier_temp.mkdir(parents=True, exist_ok=True)
    temoin_temp = _temoin(dossier_temp, 'wama_temoin_menu_temp.png', '.png')
    rag_witness = dossier_temp / 'wama_temoin_menu_rag.txt'
    rag_witness.write_text('Témoin nocturne : le protocole des essais sur le consentement.',
                           encoding='utf-8')
    rag_ref = f'users/{uid}/temp/{rag_witness.name}'
    carte = f'.wama-card[data-id="{job.id}"]:not(.is-batch)'
    libelles = dict(ASSET_TYPES)
    # Extension PUIS rôle déclaré par l'app (converter déclare « image ») — la MÊME fonction
    # que la route, pas une liste recopiée.
    detail = DetailRegistry.get('converter')['adapter'](job)
    roles_attendus = [libelles.get(t, t) for t in admissible_roles(detail, sortie.name)]
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, jeton)
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                arrivee = _exiger_la_page(page, resp, PAGE)
                if arrivee:
                    return arrivee

                # ① L'attendu, relevé sur la CARD du même job (même page, même brique).
                page.wait_for_selector(carte, timeout=20000)
                page.click(carte, button='right')
                page.wait_for_timeout(300)
                sur_card = page.evaluate(JS_RACINE)
                _fermer_menus(page)
                attendu = [e for e in sur_card if e in GESTES_D_ELEMENT]
                verdicts.append((attendu == list(GESTES_D_ELEMENT),
                                 f'la card offre les 3 gestes d’élément : {sur_card}'))

                # ② L'arbre : le fichier de sortie, dans Converter › Output (chargé à la demande).
                _arbre_pret(page, [temoin_temp.name, rag_witness.name])
                page.evaluate("""() => { const t = FileManager.tree;
                    t.open_node('converter', () => t.open_node('converter_output')); }""")
                ancre = f'{ARBRE} .jstree-anchor:text-is("{sortie.name}")'
                page.wait_for_selector(ancre, timeout=20000)
                page.wait_for_timeout(400)
                page.click(ancre, button='right')
                page.wait_for_selector('.wama-card-menu', timeout=5000)
                verdicts.append((page.evaluate(JS_ATTENTE),
                                 'le menu s’ouvre TOUT DE SUITE, sur « Recherche… » pour les gestes d’élément'))
                page.wait_for_function(
                    "() => !document.querySelector('.wama-card-menu:not(.wama-cm-sous) .fa-spinner')",
                    timeout=15000)
                page.wait_for_timeout(200)
                sur_arbre = page.evaluate(JS_RACINE)
                verdicts.append(([e for e in sur_arbre if e in GESTES_D_ELEMENT] == attendu,
                                 f'arbre (sortie) : {sur_arbre} — mêmes gestes que la card {attendu}'))
                i_envoi = next((i for i, e in enumerate(sur_arbre) if e.startswith('Envoyer vers')), -1)
                i_part = sur_arbre.index('Partager…') if 'Partager…' in sur_arbre else -1
                verdicts.append((0 <= i_envoi < i_part,
                                 f'« Envoyer vers… » (déjà là) garde sa place, les gestes d’élément suivent ({i_envoi} < {i_part})'))

                # ③ Le sous-menu médiathèque de l'arbre = les rôles que le serveur admet pour CE fichier.
                page.hover('.wama-card-menu .wama-cm-item:has-text("Ajouter à la médiathèque")')
                _attendre_sous(page)
                roles = [lib for lib, _ in page.evaluate(JS_SOUS)]
                verdicts.append((roles == roles_attendus,
                                 f'rôles du sous-menu {roles} / serveur {roles_attendus}'))
                _fermer_menus(page)

                # ④ Contre-épreuve : un dépôt TEMPORAIRE n'a aucun geste d'ÉLÉMENT (Partager,
                #    médiathèque) — seulement celui du fichier, « Ajouter au RAG », sans attente.
                page.click(f'{ARBRE} .jstree-anchor:text-is("{temoin_temp.name}")', button='right')
                page.wait_for_timeout(500)
                sur_temp = page.evaluate(JS_RACINE)
                verdicts.append((not page.evaluate(JS_ATTENTE)
                                 and [e for e in sur_temp if e in GESTES_D_ELEMENT] == ['Ajouter au RAG'],
                                 f'temp : le seul geste du fichier, « Ajouter au RAG » {sur_temp}'))
                _fermer_menus(page)

                # ⑤ Le geste JOUÉ sur un texte témoin du dépôt temporaire (constaté en base après) —
                #    par son sous-menu de NIVEAUX (2026-12-08) : le compte de test n'a que « Privé »
                #    en premier, le niveau qui ne partage rien.
                page.click(f'{ARBRE} .jstree-anchor:text-is("{rag_witness.name}")', button='right')
                page.wait_for_timeout(500)
                page.click('.wama-card-menu:not(.wama-cm-sous) .wama-cm-item:has-text("Ajouter au RAG")')
                _attendre_sous(page)
                levels = [lib for lib, _ in page.evaluate(JS_SOUS)]
                verdicts.append((bool(levels) and levels[0] == 'Privé',
                                 f'« Ajouter au RAG ▸ » : les niveaux du compte, « Privé » en tête {levels}'))
                page.click('.wama-cm-sous .wama-cm-item:has-text("Privé")')
                page.wait_for_timeout(1500)
                verdicts.append(_console(errors))
            finally:
                nav.close()
        from wama.common.models import RagChunk
        verdicts.append((RagChunk.objects.filter(user_id=uid, source_ref=rag_ref).exists(),
                         f'« Ajouter au RAG » sur {rag_ref} : fragment écrit pour le compte de test'))
    finally:
        _drop_new_sessions(before)
        ConversionJob.objects.filter(pk=job.pk).delete()
        sortie.unlink(missing_ok=True)
        temoin_temp.unlink(missing_ok=True)
        # Le retrait par le geste du RAG : fragments ET ancre (`RagDocument`) partent ensemble.
        from django.contrib.auth import get_user_model
        from wama.common.memory.index import remove_from_rag
        from wama.common.models import RagChunk
        tester = get_user_model().objects.filter(pk=uid).first()
        for source_id in set(RagChunk.objects.filter(user_id=uid, source_ref=rag_ref)
                             .values_list('source_id', flat=True)):
            remove_from_rag(tester, source_id)
        rag_witness.unlink(missing_ok=True)
    return _bilan(verdicts)


# ═══════════════════════════════════════════════════════════════════════════════════════════
# D. CLAVIER du sous-menu « Bac à sable » (menu « Applications », compte développeur)
# ═══════════════════════════════════════════════════════════════════════════════════════════

def check_nav_sandbox_keyboard():
    """Le sous-menu « Bac à sable » se parcourt au clavier SANS que Bootstrap le détourne. (ok, detail)

    Le sous-menu ouvert se lit par sa classe, pas par sa place : ouvert, il est déplacé en fin de page, et le
    premier du document est celui d'une autre app (domaines en sous-menus, 2026-11-12)."""
    from playwright.sync_api import sync_playwright
    from wama.common.app_registry import APP_CATALOG
    from wama.common.services.nightly_tests import SkipScenario

    if 'converter_01' not in APP_CATALOG:
        raise SkipScenario("aucune jumelle de bac à sable installée : le sous-menu n'existe pas")
    jeton = _test_session_key('converter_01')          # routé vers le compte DÉVELOPPEUR
    if not jeton:
        raise SkipScenario('aucun compte de test développeur disponible')
    etat_js = """() => { const a = document.activeElement, s = document.querySelector('.wama-nav-sous-menu.show');
        return {texte: (a.textContent || '').trim().slice(0, 40), dans_sous: !!a.closest('.wama-nav-sous-menu'),
                sous_visible: !!s,
                apps_ouvert: document.querySelector('.wama-apps-menu').classList.contains('show')}; }"""
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, jeton)
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                arrivee = _exiger_la_page(page, resp, PAGE)
                if arrivee:
                    return arrivee
                if not page.query_selector('[data-wama-nav-sous]'):
                    raise SkipScenario("le compte développeur ne voit aucun groupe « Bac à sable »")
                page.click('#appsDropdown')
                page.wait_for_timeout(300)
                page.focus('[data-wama-nav-sous] > .dropdown-item')
                page.keyboard.press('ArrowRight')
                page.wait_for_timeout(200)
                e = page.evaluate(etat_js)
                verdicts.append((e['dans_sous'] and e['sous_visible'], f'→ ouvre et entre : {e}'))
                premier = e['texte']
                page.keyboard.press('ArrowDown')
                e = page.evaluate(etat_js)
                verdicts.append((e['dans_sous'] and e['texte'] != premier,
                                 f'↓ reste DANS le sous-menu (Bootstrap ne le détourne pas) : {e}'))
                page.keyboard.press('ArrowLeft')
                page.wait_for_timeout(200)
                e = page.evaluate(etat_js)
                verdicts.append((not e['dans_sous'] and not e['sous_visible'] and e['apps_ouvert'],
                                 f'← referme et revient au déclencheur, « Applications » ouvert : {e}'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
    return _bilan(verdicts)


def check_nav_search():
    """Taper le nom d'une page dans les menus de l'en-tête la trouve et l'ouvre (2026-12-29). (ok, detail)

    Les deux menus portent le même champ : la page trouvée n'est pas forcément du menu où l'on cherche. Au clavier
    comme à la souris, sans que Bootstrap détourne les flèches ; la traduction est posée par le test (aucun modèle
    n'est appelé), et n'est demandée que pour un mot auquel rien ne répond.
    """
    import json as _json

    from playwright.sync_api import sync_playwright
    from wama.common.services.nightly_tests import SkipScenario

    token = _test_session_key('converter')
    if not token:
        raise SkipScenario('aucun compte de test disponible')
    state_js = """(menu) => { const m = document.querySelector(menu), seen = e => e.offsetParent !== null;
        return { found: [...m.querySelectorAll('[data-nav-results] a')].map(a => a.textContent.trim()),
                 groups: [...m.querySelectorAll('[data-nav-group]')].map(g => g.textContent),
                 place: (m.querySelector('[data-nav-results] a [data-nav-place]') || {}).textContent || '',
                 others: [...m.children].filter(li => !li.matches('.wama-nav-search') && seen(li)).length,
                 inField: document.activeElement === m.querySelector('.wama-nav-search input'),
                 inResults: !!document.activeElement.closest('[data-nav-results]') }; }"""
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                asked = []

                def translated(route):
                    word = _json.loads(route.request.post_data)['q']
                    asked.append(word)
                    route.fulfill(status=200, content_type='application/json',
                                  body=_json.dumps({'also': ['converter'] if word == 'umwandler' else []}))
                page.route('**/common/api/search-terms/', translated)
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                arrival = _exiger_la_page(page, resp, PAGE)
                if arrival:
                    return arrival
                for button, menu, typed, wanted, place, own in (
                        ('#appsDropdown', '.wama-apps-menu', 'mon journ', 'journal', 'Profil', 'convert'),
                        ('#userDropdown', 'ul[aria-labelledby="userDropdown"]', 'convert', 'converter', 'Applications',
                         'mon journ')):
                    page.click(button)
                    page.wait_for_timeout(300)
                    e = page.evaluate(state_js, menu)
                    whole = e['others']
                    verdicts.append((e['inField'] and whole > 1 and not e['found'],
                                     f'{button} : le champ a le focus, le menu est entier ({whole} entrées)'))
                    page.keyboard.type(typed)
                    page.wait_for_selector(f'{menu} [data-nav-results] a', timeout=8000)
                    e = page.evaluate(state_js, menu)
                    verdicts.append((e['others'] == 0 and wanted in e['found'][0].lower(),
                                     f'« {typed} » : {e["found"][:3]}, le reste du menu est masqué'))
                    verdicts.append((e['groups'][:1] == ['Ailleurs dans WAMA'] and e['place'] == place,
                                     f'une page de l’autre menu le dit : {e["groups"][:2]}, « {e["place"]} »'))
                    page.keyboard.press('ArrowDown')
                    down = page.evaluate(state_js, menu)
                    page.keyboard.press('ArrowUp')
                    up = page.evaluate(state_js, menu)
                    verdicts.append((down['inResults'] and up['inField'], '↓ entre dans les réponses, ↑ en revient'))
                    page.keyboard.press('Escape')
                    e = page.evaluate(state_js, menu)
                    verdicts.append((e['inField'] and e['others'] == whole and not e['found'],
                                     'Échap vide le champ et rend le menu'))
                    page.keyboard.type(own)
                    page.wait_for_selector(f'{menu} [data-nav-results] a', timeout=8000)
                    first = page.evaluate("""(m) => { const a = document.querySelector(m + ' [data-nav-results]').firstElementChild;
                        return { row: a.matches('a'), place: !!a.querySelector('[data-nav-place]'), text: a.textContent }; }""", menu)
                    verdicts.append((first['row'] and not first['place'],
                                     f'« {own} », une page de ce menu, vient d’abord et sans mention : {first["text"]}'))
                    page.keyboard.press('Escape')
                    page.keyboard.press('Escape')
                    page.wait_for_timeout(200)
                    verdicts.append((page.evaluate("(m) => !document.querySelector(m).classList.contains('show')", menu),
                                     'un second Échap ferme le menu'))
                verdicts.append((asked == [], f'un mot trouvé ne part pas à la traduction : {asked}'))
                page.click('#appsDropdown')
                page.keyboard.type('umwandler')
                page.wait_for_selector('.wama-apps-menu [data-nav-results] a', timeout=8000)
                e = page.evaluate(state_js, '.wama-apps-menu')
                verdicts.append((asked == ['umwandler'] and e['found'][0].lower().startswith('converter'),
                                 f'« umwandler », par sa traduction : {e["found"][:2]}'))
                target = page.get_attribute('.wama-apps-menu [data-nav-results] a', 'href')
                page.keyboard.press('Enter')
                page.wait_for_url(f'**{target}', timeout=20000)
                verdicts.append((page.url.endswith(target), f'Entrée ouvre {target}'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
    return _bilan(verdicts)


def check_tree_delete_in_use():
    """Supprimer un fichier qu'une card UTILISE : WAMA le DIT, demande confirmation, détache. (ok, detail)

    Le geste posé par D20 (décision de Fabien du 2026-09-23 : *« il faut le prévenir que son fichier
    est utilisé par une ou des cards et lui demander s'il est sûr »*). Les contrats Python
    l'attestent côté serveur ; ici on le JOUE — deux boîtes de dialogue, dont la seconde NOMME le
    nombre de cards, et un refus qui laisse le fichier en place.

    ⚠ Ce scénario a sa propre politique de dialogue : `_ouvrir` accepte TOUT, ce qui rendrait le
    refus inobservable. Il enregistre les messages et décide selon leur contenu.
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    jeton, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (jeton and uid):
        raise SkipScenario('aucun compte de test disponible')
    user = get_user_model().objects.get(pk=uid)
    folder = Path(settings.MEDIA_ROOT) / f'users/{uid}/temp'
    folder.mkdir(parents=True, exist_ok=True)
    temoin = _temoin(folder, 'wama_temoin_suppr_utilise.mp4', '.mp4')
    rel = f'users/{uid}/temp/{temoin.name}'

    # ORM HORS du contexte Playwright : une card qui DÉSIGNE le témoin (elle ne le possède pas).
    from wama.converter.models import ConversionJob
    job = ConversionJob.objects.create(user=user, input_filename=temoin.name, media_type='video',
                                       output_format='', status='PENDING')
    job.input_file.name = rel
    job.save(update_fields=['input_file'])

    before, verdicts, dialogues = _session_keys(), [], []

    def _dialogue(d, refuser_le_second):
        dialogues.append(d.message)
        utilise = 'utilisent ce fichier' in d.message
        d.dismiss() if (utilise and refuser_le_second) else d.accept()

    def _settled(page, done):
        """Attend la réponse du serveur, pas un délai : une machine chargée la rend plus tard."""
        for _ in range(60):
            page.wait_for_timeout(250)
            if done():
                break
        page.wait_for_timeout(500)

    try:
        with sync_playwright() as p:
            nav = p.chromium.launch()
            ctx = nav.new_context(viewport={'width': 1500, 'height': 1000})
            ctx.add_cookies(_cookie(jeton))
            page = ctx.new_page()
            errors = []
            page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
            page.on('pageerror', lambda e: errors.append(f'PAGEERROR {e}'))
            refusal = {'actif': True}
            page.on('dialog', lambda d: _dialogue(d, refusal['actif']))
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                arrivee = _exiger_la_page(page, resp, PAGE)
                if arrivee:
                    return arrivee
                _arbre_pret(page, [temoin.name])
                ancre = f'{ARBRE} .jstree-anchor:text-is("{temoin.name}")'

                # ① REFUS : deux dialogues, le second dit combien de cards, et rien ne part.
                page.click(ancre, button='right')
                page.click('.wama-card-menu .wama-cm-item:has-text("Supprimer")')
                _settled(page, lambda: len(dialogues) > 1)
                prevenu = [m for m in dialogues if 'utilisent ce fichier' in m]
                verdicts.append((bool(prevenu), f'prévenu : {prevenu[:1] or dialogues}'))
                verdicts.append((temoin.exists(), 'refus : le fichier reste sur le disque'))

                # ② ACCEPTATION : le fichier part, la card reste (détachée).
                refusal['actif'] = False
                dialogues.clear()
                page.click(ancre, button='right')
                page.click('.wama-card-menu .wama-cm-item:has-text("Supprimer")')
                # Le nœud quitte l'arbre quand le serveur a FINI : fichier effacé ET cards détachées.
                _settled(page, lambda: page.locator(ancre).count() == 0)
                verdicts.append((not temoin.exists(), 'confirmé : le fichier est supprimé'))
                verdicts.append((len(dialogues) >= 2,
                                 f'{len(dialogues)} dialogue(s) à la confirmation'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        # Après le navigateur (ORM) : la card a SURVÉCU, et son entrée est vide.
        job.refresh_from_db()
        verdicts.append((bool(ConversionJob.objects.filter(pk=job.pk).exists()),
                         'la card survit à la suppression de son fichier'))
        verdicts.append((not job.input_file.name,
                         f'la card est DÉTACHÉE (entrée « {job.input_file.name} »)'))
    finally:
        _drop_new_sessions(before)
        temoin.unlink(missing_ok=True)
        # Ménage DANS le `finally` (2026-12-22) : une page refusée (retour anticipé) ou une erreur
        # le sautait, et la card témoin restait. `_retirer` vise un asset (`.file`) — ici l'entrée
        # est justement VIDE, et le fichier est déjà parti ; la ligne témoin suffit.
        ConversionJob.objects.filter(pk=job.pk).delete()
    return _bilan(verdicts)


def check_released_files():
    """Retirer la DERNIÈRE card d'un fichier demande s'il faut le supprimer aussi (case décochée) ;
    gardé, il est dit en rouge dans ses informations ; un retrait hors confirmation l'annonce. (ok, detail)

    Décisions de Fabien du 2026-09-30 (`MEDIA_STORAGE_TIERING` D34) puis du 2026-10-01 (la question
    posée DANS la confirmation, case décochée par défaut). Les contrats Python attestent la règle
    sur les 10 apps ; ici on JOUE la chaîne servie, quatre témoins du converter :
      ① card qui POSSÈDE son fichier, case COCHÉE → fichier supprimé, rien d'annoncé ensuite ;
      ② idem, case laissée DÉCOCHÉE → fichier gardé, pas ré-annoncé, informations EN ROUGE ;
      ③ card qui ne fait que DÉSIGNER un fichier du temp → aucune case proposée, fichier intact ;
      ④ retrait HORS confirmation (POST direct, comme l'assistant) → annonce → « Supprimer » ;
      ⑤ card dont le fichier est AU RAG (décision de Fabien du 2026-12-25 : la confirmation le dit et
        demande, seconde case décochée), case RAG COCHÉE → le document sort du RAG ;
      ⑥ idem, case RAG laissée → le document RESTE au RAG (un retrait seul n'y touche pas) ;
      ⑦ ce fichier supprimé dans le GESTIONNAIRE DE FICHIERS → la même question (Q2 de
        `WAMA_MEMORY §7ter`, 2026-12-25), case laissée : le document reste ;
      ⑧ « Mon RAG » le marque « source disparue », « Retirer » à côté (Q3) — et « Retirer » le sort ;
      ⑨ card qui DÉSIGNE le fichier d'une autre, sans filiation ni partage → la question simple, rien à
        cocher, le fichier et l'autre card intacts (l'exemple de Fabien, 2026-12-27) ;
      ⑩ card dont un double a été tiré → case « supprimer aussi ce que vous en avez tiré », laissée :
        le double reste ; ⑪ idem, cochée : il part avec elle, et quitte la page sans la recharger ;
      ⑫ card PARTAGÉE → la fenêtre dit qu'elle n'est pas supprimée mais cédée, ne propose pas son
        fichier ; elle vit chez qui l'a reçue ;
      ⑬ LOT dont une seule card est partagée → la fenêtre dit les deux ; l'autre card est supprimée,
        jamais donnée avec elle.
    Les cards sans document au RAG (① à ③) ne proposent pas la seconde case.
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    from wama.common.memory.index import add_file_to_rag, remove_from_rag
    from wama.common.models import Notification, ObjectGrant, RagDocument, ReleasedFile
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import share_with_person
    from wama.common.utils.media_paths import app_media_dir
    from wama.common.utils.queue_duplication import duplicate_instance
    from wama.common.utils.video_compat import derived_rel, drop_playback_copy
    from wama.converter.models import ConversionBatch, ConversionJob

    session_token, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (session_token and uid):
        raise SkipScenario('aucun compte de test disponible')
    user = get_user_model().objects.get(pk=uid)
    home = app_media_dir('converter', uid, 'input')
    folder = Path(settings.MEDIA_ROOT) / home
    folder.mkdir(parents=True, exist_ok=True)

    temp = Path(settings.MEDIA_ROOT) / f'users/{uid}/temp'
    temp.mkdir(parents=True, exist_ok=True)

    # ORM HORS du contexte Playwright : trois cards qui POSSÈDENT leur entrée (domicile de l'app),
    # une qui DÉSIGNE un fichier du temp de l'utilisateur.
    witnesses = []
    for name, where, rel_dir in (('wama_temoin_libere_suppr.mp4', folder, home),
                                 ('wama_temoin_libere_garde.mp4', folder, home),
                                 ('wama_temoin_libere_designe.mp4', temp, f'users/{uid}/temp'),
                                 ('wama_temoin_libere_direct.mp4', folder, home)):
        path = _temoin(where, name, '.mp4')
        job = ConversionJob.objects.create(user=user, input_filename=name, media_type='video',
                                           output_format='', status='PENDING')
        job.input_file.name = f'{rel_dir}/{name}'
        job.save(update_fields=['input_file'])
        witnesses.append((job, path, f'{rel_dir}/{name}'))
    # ⑤ ⑥ : deux cards dont le fichier (un texte) a été versé au RAG pour lui-même.
    rag_sources, rag_refused = [], []
    for name in ('wama_temoin_rag_retire.txt', 'wama_temoin_rag_garde.txt'):
        path = folder / name
        path.write_text(f'témoin du RAG au retrait — {name}', encoding='utf-8')
        job = ConversionJob.objects.create(user=user, input_filename=name, media_type='document',
                                           output_format='', status='PENDING')
        job.input_file.name = f'{home}/{name}'
        job.save(update_fields=['input_file'])
        witnesses.append((job, path, f'{home}/{name}'))
        added = add_file_to_rag(user, f'{home}/{name}')
        if added.get('erreur'):
            rag_refused.append(f"{name} : {added['erreur']}")
        rag_sources.append(added.get('source_id') or '')
    ((gone_job, gone_path, _r1), (kept_job, kept_path, kept_rel),
     (ref_job, ref_path, _r3), (direct_job, direct_path, _r4),
     (rag_gone_job, _p5, _r5), (rag_kept_job, rag_kept_path, rag_kept_rel)) = witnesses[:6]
    # ⑨ à ⑫ : chacune dans son lot d'une ligne, sur un fichier du temp (rien à libérer).
    heir = get_test_dev_user()
    if heir is None or heir.pk == user.pk:
        raise SkipScenario('il faut deux comptes de test distincts')

    def family(name):
        path = _temoin(temp, name, '.mp4')
        job = ConversionJob.objects.create(
            user=user, input_filename=name, media_type='video', output_format='', status='PENDING',
            batch=ConversionBatch.objects.create(user=user, total=1))
        job.input_file.name = f'users/{uid}/temp/{name}'
        job.save(update_fields=['input_file'])
        witnesses.append((job, path, job.input_file.name))
        return job

    def double(job):
        made = duplicate_instance(job, reset_fields={
            'status': 'PENDING', 'batch': ConversionBatch.objects.create(user=user, total=1)})
        doubles.append(made)
        return made
    doubles = []
    same_job, left_job, taken_job, shared_job = (family(f'wama_temoin_{n}.mp4') for n in (
        'meme_source', 'tire_laisse', 'tire_coche', 'partage'))
    neighbour = ConversionJob.objects.create(
        user=user, input_filename=same_job.input_filename, media_type='video', output_format='',
        status='PENDING', batch=ConversionBatch.objects.create(user=user, total=1),
        input_file=same_job.input_file.name)
    doubles.append(neighbour)
    left_double, taken_double = double(left_job), double(taken_job)
    # Son fichier est à l'app : seul le partage explique qu'il ne soit pas proposé.
    owned = _temoin(folder, 'wama_temoin_partage_possede.mp4', '.mp4')
    shared_job.input_file.name = f'{home}/{owned.name}'
    shared_job.save(update_fields=['input_file'])
    witnesses.append((shared_job, owned, f'{home}/{owned.name}'))
    share_with_person(user, shared_job, ConversionJob, heir, 'read', surface='converter')
    mixed_lot = ConversionBatch.objects.create(user=user, total=2)
    mixed_shared, mixed_private = (family(f'wama_temoin_{n}.mp4') for n in ('lot_partage', 'lot_prive'))
    for row, job in enumerate((mixed_private, mixed_shared)):
        single, job.batch, job.batch_row_index = job.batch, mixed_lot, row
        job.save(update_fields=['batch', 'batch_row_index'])
        ConversionBatch.objects.filter(pk=single.pk).delete()
    share_with_person(user, mixed_shared, ConversionJob, heir, 'read', surface='converter')
    exists = (lambda job: _in_plain_thread(lambda: ConversionJob.objects.filter(pk=job.pk).exists()))
    in_rag = (lambda source: _in_plain_thread(
        lambda: RagDocument.objects.filter(user=user, source_id=source).exists()))
    before, verdicts = _session_keys(), []
    announce = '#wama-released-files [data-released-files]'
    button = "`.wama-card[data-id='${pk}'] .delete-btn[data-delete-url]`"
    remove = f"(pk) => document.querySelector({button})?.click()"
    seen = "() => (window.__wamaConfirmSeen || []).splice(0)"

    def removed(page, pk):
        page.wait_for_function(f"(pk) => !document.querySelector({button})", arg=pk, timeout=15000)
        page.wait_for_timeout(1200)          # la décision sur les fichiers, puis l'annonce éventuelle

    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, session_token)
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, PAGE)
                if refused_page:
                    return refused_page
                page.evaluate(seen)
                verdicts.append((not rag_refused and all(rag_sources),
                                 f'témoins versés au RAG ({rag_refused or "ok"})'))
                # ① Dernière card du fichier, case COCHÉE : le fichier part avec elle.
                set_delete_files(page, True)
                page.evaluate(remove, gone_job.pk)
                removed(page, gone_job.pk)
                asked = page.evaluate(seen)
                verdicts.append((len(asked) == 1 and asked[0]['option'],
                                 f'la confirmation propose « supprimer aussi le fichier » ({asked})'))
                verdicts.append((len(asked) == 1 and not asked[0].get('extras'),
                                 'rien au RAG : aucune case « retirer aussi de mon RAG »'))
                verdicts.append((not gone_path.exists(), 'case cochée : le fichier est supprimé'))
                verdicts.append((page.locator(announce).count() == 0, 'rien d’annoncé ensuite'))

                # ② Case laissée DÉCOCHÉE : gardé, pas ré-annoncé, dit en rouge.
                set_delete_files(page, False)
                page.evaluate(remove, kept_job.pk)
                removed(page, kept_job.pk)
                page.evaluate(seen)
                verdicts.append((kept_path.exists(), 'case décochée : le fichier est gardé'))
                verdicts.append((page.locator(announce).count() == 0,
                                 'gardé à la confirmation : pas annoncé une seconde fois'))
                # Sa copie de lecture, posée à la main : la fenêtre la dit issue du fichier (plus bas).
                preview_copy = Path(settings.MEDIA_ROOT) / derived_rel(kept_rel, '.mp4')
                preview_copy.parent.mkdir(parents=True, exist_ok=True)
                preview_copy.write_bytes(kept_path.read_bytes())
                page.evaluate('(path) => FileManager.showInfo(path)', kept_rel)
                page.wait_for_selector('#fileInfoModal.show', timeout=10000)
                red = page.locator('#fileInfoModal .file-info-table td.text-danger')
                verdicts.append((red.count() == 1 and 'aucune card' in red.inner_text(),
                                 'informations du fichier : inutilisé, en rouge'))
                # Sa FILIATION (2026-12-26, `lineage.of_file`) : il est issu de la card qui l'a libéré.
                came_from = ' '.join(page.locator('#fileInfoModal .file-info-table tr',
                                                  has_text='Vient de').all_inner_texts())
                verdicts.append(('Libéré par' in came_from and str(kept_job.pk) in came_from,
                                 f'informations du fichier : la card qui l’a libéré ({came_from!r})'))
                came_of_it = page.inner_text('#fileInfoModal .file-info-table')
                verdicts.append(('Copie de lecture' in came_of_it,
                                 'informations du fichier : sa copie de lecture en est issue'))
                page.click('#fileInfoModal [data-bs-dismiss="modal"]')
                page.wait_for_selector('#fileInfoModal', state='hidden', timeout=10000)
                # …et il figure dans l'onglet « Inutilisés » de la médiathèque, d'où on le supprime
                # par son bouton de ligne (2026-10-01).
                # The row is born of the gesture, so it is read DURING it: from a bare thread, the
                # Playwright context refusing the ORM (`SynchronousOnlyOperation`, red on 2026-10-12).
                released_pk = _in_plain_thread(lambda: ReleasedFile.objects.get(path=kept_rel).pk)
                kept_row = f'#assetGrid [data-unused-row="{released_pk}"]'
                # La médiathèque ne se tait jamais (ses rafraîchissements s'enchaînent) : « réseau au
                # repos » n'y arrive pas — rouge à chaque nuit du 11/12 au 24/12. On attend la LIGNE.
                # Une liste qui ne vient pas est un verdict ROUGE, pas une exception : les gestes qui
                # suivent rendent le leur (mesuré le 2026-12-25 : 711 lignes au compte de test, la liste
                # revérifie l'usage de chacune — 459 requêtes, 0,16 s par fichier, ~111 s en tout).
                try:
                    page.goto(BASE_URL + '/media-library/?tab=unused', wait_until='domcontentloaded',
                              timeout=60000)
                    page.wait_for_selector(kept_row, timeout=60000)
                    verdicts.append((kept_path.name in page.inner_text(kept_row),
                                     '« Fichiers inutilisés » de la médiathèque : le fichier y figure'))
                    page.click(f'{kept_row} [data-unused-delete]')
                    page.wait_for_selector(kept_row, state='detached', timeout=15000)
                    verdicts.append((not kept_path.exists(), 'supprimé depuis la liste, un par un'))
                except PlaywrightTimeout as exc:
                    count = _in_plain_thread(lambda: ReleasedFile.objects.filter(user=user).count())
                    verdicts.append((False, f'onglet « Inutilisés » : la liste n’a pas chargé ({count} '
                                            f'fichier(s) inutilisé(s) au compte) — {str(exc)[:80]}'))
                page.goto(BASE_URL + PAGE, wait_until='domcontentloaded', timeout=60000)
                page.wait_for_function(f"(pk) => !!document.querySelector({button})", arg=ref_job.pk,
                                       timeout=60000)

                # ③ Card qui ne fait que DÉSIGNER : rien à proposer, rien de touché.
                set_delete_files(page, True)
                page.evaluate(remove, ref_job.pk)
                removed(page, ref_job.pk)
                asked = page.evaluate(seen)
                verdicts.append((len(asked) == 1 and not asked[0]['option'],
                                 f'fichier seulement désigné : aucune case ({asked})'))
                verdicts.append((ref_path.exists(), 'le fichier du temp est intact'))

                # ④ Retrait HORS confirmation (POST direct, comme l'assistant) : l'annonce le dit.
                page.evaluate("""(pk) => {
                    const b = document.querySelector(`.wama-card[data-id='${pk}'] .delete-btn[data-delete-url]`);
                    const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
                    return fetch(b.dataset.deleteUrl, {method: 'POST', headers: {'X-CSRFToken': csrf,
                        'Content-Type': 'application/json'}, body: '{}'}).then(() => WamaFM.deleted());
                }""", direct_job.pk)
                page.wait_for_selector(announce, timeout=15000)
                text = page.inner_text(announce)
                verdicts.append((direct_path.name in text and direct_path.exists(),
                                 f'retrait hors confirmation : annoncé, fichier gardé (« {text[:80]} »)'))
                page.click(f'{announce} [data-released-delete]')
                page.wait_for_selector(announce, state='detached', timeout=10000)
                verdicts.append((not direct_path.exists(), '« Supprimer » de l’annonce supprime le fichier'))

                # ⑤ Le fichier de la card est AU RAG, seconde case COCHÉE : il en sort.
                set_delete_files(page, False)
                set_confirm_extra(page, 'rag', True)
                page.evaluate(remove, rag_gone_job.pk)
                removed(page, rag_gone_job.pk)
                asked = page.evaluate(seen)
                verdicts.append((len(asked) == 1 and asked[0].get('extras') == ['rag']
                                 and 'RAG' in asked[0]['text'],
                                 f'au RAG : la confirmation le dit et propose de l’en retirer ({asked})'))
                verdicts.append((not in_rag(rag_sources[0]), 'case RAG cochée : le document sort du RAG'))

                # ⑥ Seconde case laissée DÉCOCHÉE : le document reste au RAG.
                set_confirm_extra(page, 'rag', False)
                page.evaluate(remove, rag_kept_job.pk)
                removed(page, rag_kept_job.pk)
                page.evaluate(seen)
                verdicts.append((in_rag(rag_sources[1]),
                                 'case RAG laissée : le document reste au RAG (un retrait n’y touche pas)'))

                # ⑨ Le fichier d'une AUTRE card, ni filiation ni partage : la question simple.
                set_delete_files(page, True)
                page.evaluate(remove, same_job.pk)
                removed(page, same_job.pk)
                asked = page.evaluate(seen)
                verdicts.append((len(asked) == 1 and not asked[0]['option'] and not asked[0].get('extras')
                                 and 'définitive' in asked[0]['text'],
                                 f'source d’une autre card : la question simple, rien à cocher ({asked})'))
                verdicts.append((exists(neighbour) and (temp / same_job.input_filename).exists(),
                                 'l’autre card et le fichier sont intacts'))

                # ⑩ Un double en a été tiré, case laissée.
                page.evaluate(remove, left_job.pk)
                removed(page, left_job.pk)
                asked = page.evaluate(seen)
                verdicts.append((len(asked) == 1 and asked[0].get('extras') == ['drawn'],
                                 f'un double tiré d’elle : la fenêtre propose de le supprimer aussi ({asked})'))
                verdicts.append((exists(left_double) and not exists(left_job), 'case laissée : le double reste'))

                # ⑪ Case cochée : le double part, et sa card quitte la page EN PLACE.
                set_confirm_extra(page, 'drawn', True)
                page.evaluate('() => { window.__wamaSamePage = true; }')
                page.evaluate(remove, taken_job.pk)
                removed(page, taken_job.pk)
                page.evaluate(seen)
                verdicts.append((not exists(taken_double) and not exists(taken_job),
                                 'case cochée : le double part avec elle'))
                verdicts.append((page.locator(f".wama-card[data-id='{taken_double.pk}']").count() == 0
                                 and page.locator(f".wama-card[data-id='{left_double.pk}']").count() > 0
                                 and page.evaluate('() => window.__wamaSamePage === true'),
                                 'sa card quitte la page sans la recharger, celle d’à côté reste'))
                set_confirm_extra(page, 'drawn', False)

                # ⑫ Card PARTAGÉE : cédée, pas supprimée ; son fichier n'est pas proposé.
                page.evaluate(remove, shared_job.pk)
                removed(page, shared_job.pk)
                asked = page.evaluate(seen)
                verdicts.append((len(asked) == 1 and 'ne sera pas supprimé' in asked[0]['text']
                                 and not asked[0]['option'],
                                 f'partagée : la fenêtre dit qu’elle est cédée, sans son fichier ({asked})'))
                now = _in_plain_thread(lambda: ConversionJob.objects.filter(pk=shared_job.pk).first())
                offered = _in_plain_thread(lambda: ObjectGrant.objects.filter(
                    beneficiary=heir, level=ObjectGrant.LEVEL_OWN, object_type=ConversionBatch._meta.label,
                    object_id=shared_job.batch_id, state=ObjectGrant.STATE_OFFERED).exists())
                verdicts.append((now is not None and owned.exists() and offered,
                                 'elle vit, avec son fichier, proposée à qui l’a reçue '
                                 f'(card {now is not None}, fichier {owned.exists()}, proposée {offered})'))

                # ⑦ Le même fichier, supprimé dans le gestionnaire de fichiers : la confirmation pose la
                # même question (Q2 de `WAMA_MEMORY §7ter`, 2026-12-25) ; case laissée, il reste au RAG.
                page.evaluate('(path) => FileManager.deleteFile(path)', rag_kept_rel)
                page.wait_for_function("() => (window.__wamaConfirmSeen || []).length", timeout=15000)
                asked = page.evaluate(seen)
                _until(lambda: not rag_kept_path.exists(), page)
                verdicts.append((len(asked) == 1 and asked[0].get('extras') == ['rag']
                                 and 'RAG' in asked[0]['text'],
                                 f'gestionnaire de fichiers : la confirmation propose de l’en retirer ({asked})'))
                verdicts.append((not rag_kept_path.exists() and in_rag(rag_sources[1]),
                                 'fichier supprimé, case laissée : le document reste au RAG'))

                # ⑬ Un lot partagé EN PARTIE. La page se recharge après un lot : ce que la fenêtre a dit est
                # gardé hors d'elle.
                page.evaluate('''() => { const heard = window.__wamaConfirmSeen = window.__wamaConfirmSeen || [];
                    const push = heard.push.bind(heard);
                    heard.push = (x) => { sessionStorage.setItem('wama_temoin_lot', x.text); return push(x); }; }''')
                page.evaluate("(pk) => document.querySelector("
                              "`.batch-delete-btn[data-batch-delete-url*='/${pk}/']`)?.click()", mixed_lot.pk)
                _until(lambda: not exists(mixed_private), page)
                page.wait_for_timeout(1500)
                said = page.evaluate("() => sessionStorage.getItem('wama_temoin_lot') || ''")
                verdicts.append(('1 de ses cards' in said and not exists(mixed_private) and exists(mixed_shared),
                                 f'lot partagé en partie : la partagée est cédée, l’autre supprimée ({said!r})'))
                offered = _in_plain_thread(lambda: list(ObjectGrant.objects.filter(
                    beneficiary=heir, level=ObjectGrant.LEVEL_OWN, object_type=ConversionJob._meta.label,
                    object_id__in=[mixed_shared.pk, mixed_private.pk]).values_list('object_id', flat=True)))
                verdicts.append((offered == [mixed_shared.pk], f'elle seule est proposée ({offered})'))

                # ⑧ « Mon RAG » le MARQUE « source disparue », « Retirer » à côté (Q3) — sans le retirer.
                row = f'.rag-doc[data-source-id="{rag_sources[1]}"]'
                page.goto(BASE_URL + '/common/rag/', wait_until='domcontentloaded', timeout=60000)
                page.wait_for_selector(row, timeout=30000)
                verdicts.append((page.locator(f'{row}[data-source-gone="1"] .rag-source-gone').count() == 1
                                 and page.locator(f'{row} .rag-retirer').count() == 1,
                                 '« Mon RAG » : « source disparue », « Retirer » à côté'))
                page.locator(f'{row} .rag-retirer').click()
                page.wait_for_selector(row, state='detached', timeout=15000)
                verdicts.append((not in_rag(rag_sources[1]), '« Retirer » le sort du RAG'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        lots = ({j.batch_id for j, _p, _r in witnesses if j.batch_id} | {j.batch_id for j in doubles}
                | {mixed_lot.pk})
        for made in doubles:
            ConversionJob.objects.filter(pk=made.pk).delete()
        for model, pks in ((ConversionJob, [shared_job.pk, mixed_shared.pk]), (ConversionBatch, lots)):
            ObjectGrant.objects.filter(object_type=model._meta.label, object_id__in=pks).delete()
            Notification.objects.filter(app='converter', object_type=model.__name__,
                                        object_id__in=[str(pk) for pk in pks]).delete()
        for job, path, rel in witnesses:
            ConversionJob.objects.filter(pk=job.pk).delete()
            ReleasedFile.objects.filter(path=rel).delete()
            path.unlink(missing_ok=True)
            drop_playback_copy(rel)
        ConversionBatch.objects.filter(pk__in=lots, user__in=(user, heir)).delete()
        for source in filter(None, rag_sources):
            remove_from_rag(user, source)
    return _bilan(verdicts)


def check_removal_outside_queues():
    """La fenêtre commune d'un retrait, là où il n'y a pas de file (2026-12-27) : gestionnaire de fichiers,
    médiathèque, Lab. (ok, detail)

      ① un fichier dont une card a gardé une COPIE, supprimé dans le gestionnaire : la fenêtre nomme cette
        card, case laissée → elle reste ; ② idem, cochée → elle part avec lui ;
      ③ un asset PARTAGÉ, renommé puis supprimé dans la médiathèque : la fenêtre dit qu'il est cédé ; il quitte la page,
        vit chez qui l'a reçu, qui se le voit proposer ;
      ④ une session du Cam Analyzer, supprimée par son bouton : la fenêtre propose sa vidéo, case laissée →
        la session part, la vidéo reste, dite inutilisée ; ⑤ idem au Face Analyzer, cochée → le fichier part.
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.models import LineageLink, ObjectGrant, ReleasedFile
    from wama.common.services import lineage
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import share_with_person
    from wama.common.utils.media_paths import app_media_dir
    from wama.converter.models import ConversionBatch, ConversionJob
    from wama.media_library.models import UserAsset
    from wama_lab.cam_analyzer.models import AnalysisSession, CameraView
    from wama_lab.face_analyzer.models import AnalysisSession as FaceSession

    token, uid = _test_session_key('cam_analyzer'), _test_account_id('cam_analyzer')
    heir = get_test_dev_user()
    if not (token and uid and heir) or heir.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    user = get_user_model().objects.get(pk=uid)
    temp = Path(settings.MEDIA_ROOT) / f'users/{uid}/temp'

    def witness(folder, name, suffix='.mp4'):
        folder.mkdir(parents=True, exist_ok=True)
        made.append(_temoin(folder, name, suffix))
        return made[-1]

    def drawn_card(rel):
        job = ConversionJob.objects.create(
            user=user, input_filename=rel.rsplit('/', 1)[-1], media_type='video', output_format='',
            status='PENDING', batch=ConversionBatch.objects.create(user=user, total=1))
        lineage.record(job, relation=LineageLink.RELATION_INPUT, path=rel, user=user)
        cards.append(job)
        return job

    def exists(row):
        return _in_plain_thread(lambda: type(row).objects.filter(pk=row.pk).exists())

    made, cards, rows, verdicts, before = [], [], [], [], _session_keys()
    seen = "() => (window.__wamaConfirmSeen || []).splice(0)"
    try:
        kept_source, taken_source = (witness(temp, f'wama_temoin_source_{n}.mp4') for n in ('laisse', 'coche'))
        kept_card, taken_card = (drawn_card(f'users/{uid}/temp/{p.name}') for p in (kept_source, taken_source))
        asset = UserAsset(user=user, name='Témoin cédé', asset_type='video')
        asset.file.name = f"{app_media_dir('media_library', uid, 'assets')}/wama_temoin_cede.mp4".replace('//', '/')
        shelf = witness((Path(settings.MEDIA_ROOT) / asset.file.name).parent, 'wama_temoin_cede.mp4')
        asset.save()
        rows.append(asset)
        share_with_person(user, asset, UserAsset, heir, 'read', surface='media_library')
        video = witness(Path(settings.MEDIA_ROOT) / app_media_dir('cam_analyzer', uid, 'input'), 'wama_temoin_cam.mp4')
        cam = AnalysisSession.objects.create(user=user, name='Témoin du retrait')
        rows.append(cam)
        camera = CameraView(session=cam, position='front')
        camera.video_file.name = video.relative_to(settings.MEDIA_ROOT).as_posix()
        camera.save()
        face_video = witness(Path(settings.MEDIA_ROOT) / app_media_dir('face_analyzer', uid, 'input'),
                             'wama_temoin_face.mp4')
        face = FaceSession.objects.create(user=user, input_file=face_video.relative_to(settings.MEDIA_ROOT).as_posix())
        rows.append(face)
        video_rel = camera.video_file.name
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                def opened(path):
                    page.goto(BASE_URL + path, wait_until='domcontentloaded', timeout=60000)
                    page.wait_for_function('() => !!(window.WamaApp && WamaApp.confirmRemoval && window.WamaQueueActions)',
                                           timeout=30000)
                    page.wait_for_timeout(1500)
                    page.evaluate(seen)

                def asked_after(gesture, arg):
                    page.evaluate(gesture, arg)
                    page.wait_for_function("() => (window.__wamaConfirmSeen || []).length", timeout=20000)
                    return page.evaluate(seen)

                opened('/converter/')
                for source, card, tick in ((kept_source, kept_card, False), (taken_source, taken_card, True)):
                    set_confirm_extra(page, 'drawn', tick)
                    asked = asked_after('(path) => FileManager.deleteFile(path)', f'users/{uid}/temp/{source.name}')
                    _until(lambda: not source.exists() and (not tick or not exists(card)), page)
                    verdicts.append((len(asked) == 1 and asked[0].get('extras') == ['drawn'],
                                     f'fichier : la fenêtre propose ce qui en a été tiré ({asked})'))
                    verdicts.append((not source.exists() and exists(card) is not tick,
                                     f"case {'cochée : la card part' if tick else 'laissée : la card reste'}"))
                set_confirm_extra(page, 'drawn', False)

                opened('/media-library/?tab=video')
                card = f".asset-card[data-id='{asset.pk}']"
                page.wait_for_selector(card, timeout=30000)
                page.evaluate("(s) => document.querySelector(s + ' .edit-btn').click()", card)
                page.wait_for_selector('#editName', state='visible', timeout=10000)
                page.fill('#editName', 'Témoin renommé')
                page.click('#saveEditBtn')
                page.wait_for_selector('#editName', state='hidden', timeout=10000)
                verdicts.append((_in_plain_thread(lambda: UserAsset.objects.get(pk=asset.pk).name) == 'Témoin renommé',
                                 'asset : « Modifier » enregistre le nom'))
                asked = asked_after("(s) => document.querySelector(s + ' .delete-btn').click()", card)
                page.wait_for_selector(card, state='detached', timeout=20000)
                verdicts.append((len(asked) == 1 and 'ne sera pas supprimé' in asked[0]['text']
                                 and 'Médiathèque' in asked[0]['text'],
                                 f'asset partagé : la fenêtre dit qu’il est cédé ({asked})'))
                offered = _in_plain_thread(lambda: ObjectGrant.objects.filter(
                    beneficiary=heir, level=ObjectGrant.LEVEL_OWN, object_type=UserAsset._meta.label,
                    object_id=asset.pk, state=ObjectGrant.STATE_OFFERED).exists())
                verdicts.append((exists(asset) and shelf.exists() and offered,
                                 'il a quitté la page, vit avec son fichier, proposé à qui l’a reçu'))

                for path, row, button, media, tick in (
                        ('/lab/cam-analyzer/', cam, '.delete-session-btn[data-id="%s"]', video, False),
                        ('/lab/face-analyzer/', face, '.delete-session[data-session-id="%s"]', face_video, True)):
                    opened(path)
                    set_delete_files(page, tick)
                    page.wait_for_selector(button % row.pk, state='attached', timeout=30000)
                    asked = asked_after('(s) => document.querySelector(s).click()', button % row.pk)
                    page.wait_for_selector(button % row.pk, state='detached', timeout=20000)
                    _until(lambda: not tick or not media.exists(), page)
                    verdicts.append((len(asked) == 1 and asked[0]['option'],
                                     f'{path} : la fenêtre propose son fichier ({asked})'))
                    verdicts.append((not exists(row) and media.exists() is not tick,
                                     f"session partie, fichier {'supprimé' if tick else 'gardé'}"))
                unused = _in_plain_thread(lambda: ReleasedFile.objects.filter(path=video_rel).exists())
                verdicts.append((unused, 'la vidéo gardée est dite inutilisée'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        for row in rows:
            ObjectGrant.objects.filter(object_type=row._meta.label, object_id=row.pk).delete() \
                if isinstance(row.pk, int) else None
            type(row).objects.filter(pk=row.pk).delete()
        for job in cards:
            ConversionJob.objects.filter(pk=job.pk).delete()
            ConversionBatch.objects.filter(pk=job.batch_id).delete()
        for path in made:
            ReleasedFile.objects.filter(path=path.relative_to(settings.MEDIA_ROOT).as_posix()).delete()
            path.unlink(missing_ok=True)
    return _bilan(verdicts)


def check_received_card_duplicate():
    """⧉ sur une card REÇUE crée une card À SOI : privée, ses fichiers copiés chez soi, l'original
    intact (2026-10-01, `WAMA_COLLABORATION §3bis`, mode lecture). (ok, detail)

    Joué sur le DESCRIBER : sa file passe par la brique commune (`batch_common`), qui montre les
    lots partagés. (La file du converter, construite à part, montre aussi les cards reçues depuis
    le 2026-10-02 : geste `common.received_card_visible` ci-dessous.)
    Le propriétaire est le compte de test DÉVELOPPEUR ; sa card témoin n'est publique que le temps
    du geste (repassée privée puis supprimée au nettoyage). Le destinataire est le compte de test.
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import partager
    from wama.common.utils.media_paths import app_media_dir
    from wama.describer.models import BatchDescription, Description
    from wama.describer.views import _wrap_description_in_batch

    page_path = '/describer/'
    session_token, uid = _test_session_key('describer'), _test_account_id('describer')
    owner = get_test_dev_user()
    if not (session_token and uid and owner) or owner.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    requester = get_user_model().objects.get(pk=uid)
    owner_home = app_media_dir('describer', owner.pk, 'input')
    folder = Path(settings.MEDIA_ROOT) / owner_home
    folder.mkdir(parents=True, exist_ok=True)
    name = 'wama_temoin_card_recue.txt'
    source = _temoin(folder, name, '.txt')
    item = Description.objects.create(user=owner, filename=name)
    item.input_file.name = f'{owner_home}/{name}'
    item.save(update_fields=['input_file'])
    # Un VRAI partage : la card dans son lot (la file se construit à partir des lots), partagée par
    # le service commun — qui pose la visibilité sur la card ET sur son lot.
    owner_batch = _wrap_description_in_batch(item)
    partager(owner, item, 'public')
    before_ids = set(Description.objects.filter(user=requester).values_list('pk', flat=True))
    before, verdicts, copies = _session_keys(), [], []
    button = f".wama-card[data-id='{item.pk}'] .duplicate-btn"
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, session_token)
            try:
                resp = page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, page_path)
                if refused_page:
                    return refused_page
                shown = page.locator(button).count() > 0
                verdicts.append((shown, 'la card reçue est dans la file du destinataire, avec ⧉'))
                if shown:
                    page.evaluate(f"() => document.querySelector(\"{button}\").click()")
                    page.wait_for_timeout(3500)
                verdicts.append(_console(errors))
            finally:
                nav.close()
        copies = list(Description.objects.filter(user=requester).exclude(pk__in=before_ids))
        copy = copies[0] if len(copies) == 1 else None
        verdicts.append((copy is not None, f'{len(copies)} copie(s) créée(s) chez le destinataire'))
        if copy is not None:
            copied = Path(settings.MEDIA_ROOT) / copy.input_file.name if copy.input_file else None
            verdicts.append((copy.visibility == 'private', 'la copie naît privée'))
            verdicts.append((bool(copied) and copied.exists()
                             and copy.input_file.name.startswith(app_media_dir('describer', uid, '')),
                             f'son fichier est une copie chez le destinataire ({copy.input_file.name})'))
        verdicts.append((source.exists(), 'le fichier du propriétaire est intact'))
    finally:
        _drop_new_sessions(before)
        partager(owner, item, 'private')
        # Ménage DANS le `finally` (2026-12-22) : une page refusée (retour anticipé) ou une erreur le
        # sautait — cinq cards témoins et leurs lots restaient au compte développeur, et le passage
        # suivant effaçait leur fichier (même nom) : 404 dans la console des autres gestes.
        # Les lignes témoins (lots compris) et leurs fichiers, copies du destinataire comprises.
        for c in Description.objects.filter(user=requester).exclude(pk__in=before_ids):
            path = Path(settings.MEDIA_ROOT) / c.input_file.name if c.input_file else None
            BatchDescription.objects.filter(user=requester, items__description=c).delete()
            Description.objects.filter(pk=c.pk).delete()
            if path:
                path.unlink(missing_ok=True)
        Description.objects.filter(pk=item.pk).delete()
        BatchDescription.objects.filter(pk=owner_batch.pk).delete()
        source.unlink(missing_ok=True)
    return _bilan(verdicts)


def check_received_card_visible():
    """Une card REÇUE est dans la file du CONVERTER du destinataire, s'y rafraîchit et se
    télécharge ; il ne peut pas la supprimer ; repassée privée, elle disparaît. (ok, detail)

    Le converter construit sa file à part (FK directe job→lot, pas `batch_common`) : c'est la file
    qui ne montrait que les cards du propriétaire jusqu'au 2026-10-02 (`WAMA_COLLABORATION
    §3bis.1`). Le rafraîchissement (`card_html`) est mesuré parce que c'est lui qui répondait 404
    au destinataire dans quatre autres apps — la file listait, la card refusait.
    Propriétaire : le compte de test DÉVELOPPEUR ; destinataire : le compte de test.
    """
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import partager
    from wama.converter.models import ConversionBatch, ConversionJob
    from wama.converter.views import _auto_wrap_orphans

    page_path = '/converter/'
    session_token, uid = _test_session_key('converter'), _test_account_id('converter')
    owner = get_test_dev_user()
    if not (session_token and uid and owner) or owner.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    job, output = _sortie_converter(owner.pk, 'wama_temoin_card_recue_converter.png')
    _auto_wrap_orphans(owner)            # dans son lot, comme toute card que son propriétaire a vue : la file part des lots
    job.refresh_from_db()
    partager(owner, job, 'public')
    card = f".wama-card[data-id='{job.pk}']"
    fetch_status = """([url, method]) => {
        const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
        return fetch(url, {method, headers: {'X-CSRFToken': csrf}}).then(r => r.status);
    }"""
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, session_token)
            try:
                resp = page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, page_path)
                if refused_page:
                    return refused_page
                verdicts.append((page.locator(card).count() == 1,
                                 'la card reçue est dans la file du destinataire'))
                refreshed = page.evaluate(fetch_status, [f'{page_path}card/{job.pk}/html/', 'GET'])
                verdicts.append((refreshed == 200, f'son fragment se rafraîchit ({refreshed})'))
                fetched = page.evaluate(fetch_status, [f'{page_path}{job.pk}/download/', 'GET'])
                verdicts.append((fetched == 200, f'son résultat se télécharge ({fetched})'))
                # Console relevée AVANT la sonde de refus : le navigateur journalise le 403 attendu
                # comme une erreur de ressource.
                verdicts.append(_console(errors))
                refused = page.evaluate(fetch_status, [f'{page_path}{job.pk}/delete/', 'POST'])
                verdicts.append((refused in (403, 404), f'il ne peut pas la supprimer ({refused})'))
            finally:
                nav.close()
        # Contre-épreuve : repassée PRIVÉE, elle sort de sa file.
        partager(owner, job, 'private')
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, session_token)
            try:
                page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                verdicts.append((page.locator(card).count() == 0,
                                 'repassée privée, elle n’est plus dans sa file'))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        still_there = ConversionJob.objects.filter(pk=job.pk).exists()
        ConversionJob.objects.filter(pk=job.pk).delete()
        ConversionBatch.objects.filter(pk=job.batch_id, user=owner).delete()
        output.unlink(missing_ok=True)
    verdicts.append((still_there, 'la card du propriétaire est intacte'))
    return _bilan(verdicts)


def check_received_entry_arrangement():
    """Le RANGEMENT chez le destinataire par le VRAI chemin (2026-10-02, `WAMA_COLLABORATION
    §3bis.2`) : la card reçue est marquée « Reçue de … » ; son menu offre « Retirer de ma file » et
    pas les gestes du propriétaire ; retirée, elle quitte la file SANS rechargement ; au retour sur
    la page, « Réafficher » sous la barre la remet. L'élément du propriétaire n'est jamais touché.
    (ok, detail)

    Joué sur le DESCRIBER (file commune `build_batches_list`). Propriétaire : le compte de test
    DÉVELOPPEUR ; destinataire : le compte de test. ⚠ Pas de `accept_dialogs` à craindre : le geste
    n'ouvre aucune boîte.
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.models import ReceivedEntry
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import partager
    from wama.common.utils.media_paths import app_media_dir
    from wama.describer.models import BatchDescription, Description
    from wama.describer.views import _wrap_description_in_batch

    page_path = '/describer/'
    session_token, uid = _test_session_key('describer'), _test_account_id('describer')
    owner = get_test_dev_user()
    if not (session_token and uid and owner) or owner.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    requester = get_user_model().objects.get(pk=uid)
    home = app_media_dir('describer', owner.pk, 'input')
    folder = Path(settings.MEDIA_ROOT) / home
    folder.mkdir(parents=True, exist_ok=True)
    name = 'wama_temoin_rangement.txt'
    source = _temoin(folder, name, '.txt')
    item = Description.objects.create(user=owner, filename=name)
    item.input_file.name = f'{home}/{name}'
    item.save(update_fields=['input_file'])
    owner_batch = _wrap_description_in_batch(item)
    partager(owner, item, 'public')
    card = f".wama-card[data-id='{item.pk}']"
    menu = '.wama-card-menu .wama-cm-item'
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, session_token)
            try:
                resp = page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, page_path)
                if refused_page:
                    return refused_page
                label = page.evaluate(
                    f"() => getComputedStyle(document.querySelector(\"{card}\"), '::before').content")
                verdicts.append(('Reçue de' in (label or ''), f'la card est marquée « reçue » ({label})'))
                page.evaluate("() => { window.__wamaNoReload = 'meme-page'; }")
                page.locator(card).first.click(button='right')
                page.wait_for_selector('.wama-card-menu', timeout=10000)
                remove = page.locator(f'{menu}:has-text("de ma file")')
                verdicts.append((remove.count() == 1, 'le menu propose « Retirer … de ma file »'))
                owner_only = page.locator(f'{menu}:has-text("Partager"), {menu}:has-text("Transférer")')
                verdicts.append((owner_only.count() == 0,
                                 f'ni « Partager » ni « Transférer » ({owner_only.count()})'))
                if remove.count() == 1:
                    remove.first.click()
                    page.wait_for_selector(card, state='detached', timeout=15000)
                verdicts.append((page.evaluate("() => window.__wamaNoReload") == 'meme-page',
                                 'elle quitte la file sans rechargement'))
                page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                page.wait_for_selector('[data-reception-hidden]', timeout=15000)
                verdicts.append((page.locator(card).count() == 0,
                                 'au retour sur la page, elle n’y est plus'))
                page.click('[data-reception-hidden] [data-reception-show-all]')
                page.wait_for_selector(card, timeout=20000)
                verdicts.append((True, '« Réafficher » la remet dans la file'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        verdicts.append((Description.objects.filter(pk=item.pk, user=owner).exists() and source.exists(),
                         'l’élément du propriétaire et son fichier sont intacts'))
    finally:
        _drop_new_sessions(before)
        partager(owner, item, 'private')
        # Ménage DANS le `finally` (2026-12-22, même défaut que `check_received_card_duplicate`) :
        # la ligne de rangement, le témoin, son lot, son fichier.
        ReceivedEntry.objects.filter(recipient=requester).filter(
            object_type=BatchDescription._meta.label, object_id=owner_batch.pk).delete()
        Description.objects.filter(pk=item.pk).delete()
        BatchDescription.objects.filter(pk=owner_batch.pk).delete()
        source.unlink(missing_ok=True)
    return _bilan(verdicts)


def check_received_card_readonly_and_request():
    """Card REÇUE en LECTURE SEULE, puis demande de PROPRIÉTÉ jusqu'à son acceptation (2026-10-03,
    décisions de Fabien). (ok, detail)

    Destinataire (compte de test, sur le describer) : la pastille dit « Lecture seule » ; ▶ et 🗑
    ouvrent l'encart au lieu d'agir ; ⚙ s'ouvre en CONSULTATION (bandeau, rien à enregistrer) ;
    « Mon accès » coche la lecture, propose les modes plus larges, et la demande de propriété part.
    Propriétaire (compte de test DÉVELOPPEUR, pages communes) : la notification surgit en bas à
    droite ; « Ouvrir » mène à la demande ; « Accepter » lui cède la card.
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.models import Notification, ObjectGrant, ReceivedEntry
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import partager
    from wama.common.utils.media_paths import app_media_dir
    from wama.describer.models import BatchDescription, Description
    from wama.describer.views import _wrap_description_in_batch

    page_path = '/describer/'
    recipient_token, uid = _test_session_key('describer'), _test_account_id('describer')
    owner_token = _test_session_key('describer_01')          # le compte DÉVELOPPEUR
    owner = get_test_dev_user()
    if not (recipient_token and owner_token and uid and owner) or owner.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    requester = get_user_model().objects.get(pk=uid)
    home = app_media_dir('describer', owner.pk, 'input')
    folder = Path(settings.MEDIA_ROOT) / home
    folder.mkdir(parents=True, exist_ok=True)
    name = 'wama_temoin_lecture_seule.txt'
    source = _temoin(folder, name, '.txt')
    item = Description.objects.create(user=owner, filename=name)
    item.input_file.name = f'{home}/{name}'
    item.save(update_fields=['input_file'])
    owner_batch = _wrap_description_in_batch(item)
    partager(owner, item, 'public')
    status_before = item.status
    card = f".wama-card[data-id='{item.pk}']"
    notice = '.wama-readonly-notice'
    before, verdicts, grant = _session_keys(), [], None
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, recipient_token)
            try:
                resp = page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, page_path)
                if refused_page:
                    return refused_page
                label = page.evaluate(
                    f"() => getComputedStyle(document.querySelector(\"{card}\"), '::before').content")
                verdicts.append(('Lecture seule' in (label or ''), f'pastille : {label}'))
                for selector, what in (('.wama-cycle-btn', '▶'), ('.delete-btn', '🗑')):
                    page.locator(f'{card} {selector}').first.click()
                    shown = page.locator(notice).count() == 1 and 'Lecture seule' in page.inner_text(notice)
                    verdicts.append((shown, f'{what} ouvre l’encart « lecture seule »'))
                    page.keyboard.press('Escape')
                    page.wait_for_timeout(150)
                    verdicts.append((page.locator(notice).count() == 0, f'Échap referme l’encart ouvert par {what}'))
                page.locator(f'{card} .settings-btn').first.click()
                page.wait_for_selector('.modal.show [data-wama-ro-banner]', timeout=15000)
                verdicts.append((page.locator('.modal.show .save-settings-btn:visible').count() == 0,
                                 '⚙ en consultation : rien à enregistrer'))
                page.locator('.modal.show [data-bs-dismiss="modal"]').first.click()
                page.wait_for_selector('.modal.show', state='detached', timeout=10000)
                page.locator(card).first.click(button='right')
                page.locator('.wama-card-menu .wama-cm-item:has-text("Mon accès")').first.click()
                page.wait_for_selector('.wama-cm-sous .wama-cm-item:has-text("propriétaire")',
                                       timeout=15000)
                texts = page.locator('.wama-cm-sous .wama-cm-item').all_inner_texts()
                verdicts.append((any('Lecture seule' in t and 'votre accès' in t for t in texts)
                                 and all(any(f'Demander : {m}' in t for t in texts)
                                         for m in ('Modification', 'Collaboration')),
                                 f'« Mon accès » : lecture cochée, modes plus larges à demander ({texts})'))
                page.locator('.wama-cm-sous .wama-cm-item:has-text("Demander à en devenir")').first.click()
                page.wait_for_timeout(1500)
                verdicts.append(_console(errors))
            finally:
                nav.close()
        grant = ObjectGrant.objects.filter(beneficiary=requester, object_id=item.pk,
                                           level=ObjectGrant.LEVEL_OWN).first()
        verdicts.append((grant is not None and grant.state == ObjectGrant.STATE_REQUESTED,
                         'la demande de propriété est enregistrée'))
        note = Notification.objects.filter(recipient=owner, kind='access_request').order_by('-pk').first()
        if grant is not None and note is not None:
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, owner_token)
                try:
                    # La fenêtre en bas à droite montre ce qui est plus récent que le dernier vu.
                    page.add_init_script(
                        f"localStorage.setItem('wama.notifications.lastSeen', '{note.pk - 1}')")
                    page.goto(BASE_URL + '/common/notifications/', wait_until='networkidle', timeout=60000)
                    popup = page.locator(f'.wama-notif-popup[data-notification-id="{note.pk}"]')
                    popup.wait_for(timeout=15000)
                    verdicts.append(('demande' in popup.inner_text(),
                                     'la notification surgit en bas à droite'))
                    popup.locator('a:has-text("Ouvrir")').click()
                    page.wait_for_selector('[data-request-answer="1"]', timeout=15000)
                    page.click('[data-request-answer="1"]')
                    page.wait_for_selector('[data-request-answer]', state='detached', timeout=20000)
                    verdicts.append(('Accordé' in page.inner_text('[data-request-state]'),
                                     'la demande est accordée'))
                    verdicts.append(_console(errors))
                finally:
                    nav.close()
        item.refresh_from_db()
        verdicts.append((item.status == status_before, '▶ n’a rien lancé'))
        verdicts.append((item.user_id == requester.pk, 'acceptée, la card est au demandeur'))
    finally:
        _drop_new_sessions(before)
        # Ménage, MÊME sur un échec (un témoin resté en base fausse la mesure suivante) : la card
        # (chez l'un ou l'autre), son lot, la demande, les notifications, le fichier.
        item.refresh_from_db()
        moved = Path(settings.MEDIA_ROOT) / item.input_file.name if item.input_file else None
        ObjectGrant.objects.filter(object_id=item.pk, beneficiary=requester).delete()
        Notification.objects.filter(recipient__in=[owner, requester],
                                    kind__in=['access_request', 'card_transferred']).filter(
            body__contains=name).delete()
        ReceivedEntry.objects.filter(recipient=requester, object_id=owner_batch.pk).delete()
        BatchDescription.objects.filter(items__description=item).delete()
        Description.objects.filter(pk=item.pk).delete()
        BatchDescription.objects.filter(pk=owner_batch.pk).delete()
        for path in (source, moved):
            if path:
                path.unlink(missing_ok=True)
    return _bilan(verdicts)


#: Les notifications d'un retrait de partage demandé puis accepté (`share_removal`), au ménage.
UNSHARE_KINDS = ('removal_requested', 'removal_answered', 'removal_cancelled')


def _answer_unshare(person, *objects) -> bool:
    """`person` ACCEPTE la demande de retrait de son partage qui l'attend sur `objects` — par le
    service de la route « Accepter » (`access_requests.answer_offer`) ; le geste de la page de la
    demande est joué par `converter.unshare_person`. Rend s'il y en avait une."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import answer_offer
    row = ObjectGrant.objects.filter(
        beneficiary=person, level=ObjectGrant.LEVEL_UNSHARE, state=ObjectGrant.STATE_OFFERED,
        object_type__in=[o._meta.label for o in objects],
        object_id__in=[o.pk for o in objects]).first()
    if row is None:
        return False
    answer_offer(person, row, True)
    return True


def check_collaboration_cycle():
    """La COLLABORATION de bout en bout (2026-10-03, E1-E5 tranchées par Fabien). (ok, detail)

    Destinataire (compte de test, describer) : « Mon accès » → « Demander : Collaboration ».
    Propriétaire (compte DÉVELOPPEUR, pages communes) : la notification surgit, « Accepter ».
    Destinataire : la pastille dit « Collaboration », ⚙ s'ouvre EN ÉDITION (pas de bandeau de
    consultation, « Enregistrer » visible), 🗑 garde l'encart (la suppression reste au
    propriétaire) ; un réglage qu'il y change se lit, chez le propriétaire, sur la tuile de « Mes partages »
    (qui, de quoi à quoi), le détail au volet (2026-12-27). Propriétaire : « retirer ». Destinataire : de
    nouveau en lecture seule (E5 : effet immédiat).
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.models import CardGesture, Notification, ObjectGrant, ReceivedEntry
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import partager
    from wama.common.utils.media_paths import app_media_dir
    from wama.describer.models import BatchDescription, Description
    from wama.describer.views import _wrap_description_in_batch

    page_path = '/describer/'
    recipient_token, uid = _test_session_key('describer'), _test_account_id('describer')
    owner_token = _test_session_key('describer_01')
    owner = get_test_dev_user()
    if not (recipient_token and owner_token and uid and owner) or owner.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    requester = get_user_model().objects.get(pk=uid)
    home = app_media_dir('describer', owner.pk, 'input')
    folder = Path(settings.MEDIA_ROOT) / home
    folder.mkdir(parents=True, exist_ok=True)
    name = 'wama_temoin_collaboration.txt'
    source = _temoin(folder, name, '.txt')
    item = Description.objects.create(user=owner, filename=name)
    item.input_file.name = f'{home}/{name}'
    item.save(update_fields=['input_file'])
    owner_batch = _wrap_description_in_batch(item)
    partager(owner, item, 'public')
    card = f".wama-card[data-id='{item.pk}']"
    label_js = f"() => getComputedStyle(document.querySelector(\"{card}\"), '::before').content"
    from django.utils import timezone
    started = timezone.now()
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, recipient_token)
            try:
                resp = page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, page_path)
                if refused_page:
                    return refused_page
                page.locator(card).first.click(button='right')
                page.locator('.wama-card-menu .wama-cm-item:has-text("Mon accès")').first.click()
                ask = page.locator('.wama-cm-sous .wama-cm-item:has-text("Demander : Collaboration")')
                ask.first.wait_for(timeout=15000)
                ask.first.click()
                page.wait_for_timeout(1500)
            finally:
                nav.close()
        grant = ObjectGrant.objects.filter(beneficiary=requester, level='collaborate',
                                           object_id=owner_batch.pk).first()
        verdicts.append((grant is not None and grant.state == 'requested',
                         'la demande de collaboration vise le lot et attend'))
        note = Notification.objects.filter(recipient=owner, kind='access_request').order_by('-pk').first()
        if grant is not None and note is not None:
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, owner_token)
                try:
                    page.add_init_script(
                        f"localStorage.setItem('wama.notifications.lastSeen', '{note.pk - 1}')")
                    page.goto(BASE_URL + '/common/notifications/', wait_until='networkidle', timeout=60000)
                    popup = page.locator(f'.wama-notif-popup[data-notification-id="{note.pk}"]')
                    popup.wait_for(timeout=15000)
                    verdicts.append(('collaborer' in popup.inner_text(),
                                     'le propriétaire est prévenu en bas à droite'))
                    popup.locator('a:has-text("Ouvrir")').click()
                    page.wait_for_selector('[data-request-answer="1"]', timeout=15000)
                    page.click('[data-request-answer="1"]')
                    page.wait_for_selector('[data-request-answer]', state='detached', timeout=20000)
                finally:
                    nav.close()
            grant.refresh_from_db()
            verdicts.append((grant.state == 'granted', 'la collaboration est accordée'))
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, recipient_token)
                try:
                    page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                    verdicts.append(('Collaboration' in (page.evaluate(label_js) or ''),
                                     'la pastille dit « Collaboration »'))
                    page.locator(f'{card} .settings-btn').first.click()
                    page.wait_for_selector('.modal.show', timeout=15000)
                    page.wait_for_timeout(800)
                    verdicts.append((page.locator('.modal.show [data-wama-ro-banner]').count() == 0
                                     and page.locator('.modal.show .save-settings-btn:visible').count() >= 1,
                                     '⚙ s’ouvre en ÉDITION (« Enregistrer » visible)'))
                    from .ui_smoke_panel import JS_CHANGE
                    touched = page.evaluate(JS_CHANGE, [[], '.modal.show'])
                    page.locator('.modal.show .save-settings-btn:visible').first.click()
                    page.wait_for_selector('.modal.show', state='detached', timeout=20000)
                    page.locator(f'{card} .delete-btn').first.click()
                    notice = page.locator('.wama-readonly-notice')
                    verdicts.append((notice.count() == 1 and 'Suppression réservée' in notice.inner_text(),
                                     '🗑 reste au propriétaire (encart)'))
                    verdicts.append(_console(errors))
                finally:
                    nav.close()
            # La collaboratrice s'en est SERVIE : retirer lui demande son accord (2026-12-24).
            from .ui_smoke_matching import mark_used
            mark_used(requester, item)
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, owner_token)
                try:
                    page.goto(BASE_URL + '/common/shares/', wait_until='networkidle', timeout=60000)
                    tile = page.locator(f'[data-preview-url]:has([data-person="{grant.pk}"])').first
                    told = tile.locator('[data-others-changes]')
                    told = told.first.inner_text() if told.count() else ''
                    verdicts.append((bool(touched) and requester.username in told and '→' in told,
                                     f'« Mes partages » dit ce que l’autre a modifié ({told!r})'))
                    tile.locator('h4').first.click()
                    said = page.locator('#history-section .wama-gesture-said')
                    try:
                        said.first.wait_for(timeout=15000)
                    except Exception:
                        pass
                    verdicts.append((said.count() >= 1 and '→' in said.first.inner_text(),
                                     'le détail est au volet, dans l’historique'))
                    page.click(f'[data-revoke="{grant.pk}"]')
                    # Le retrait d'une collaboration en vigueur se DEMANDE (2026-12-23).
                    page.wait_for_selector(f'[data-person="{grant.pk}"] [data-unshare-pending]',
                                           state='attached', timeout=15000)
                finally:
                    nav.close()
            verdicts.append((_answer_unshare(requester, item, owner_batch), 'la personne accepte le retrait'))
            grant.refresh_from_db()
            verdicts.append((grant.state == 'revoked', '« Mes partages » : le droit est retiré'))
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, recipient_token)
                try:
                    page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                    verdicts.append(('Lecture seule' in (page.evaluate(label_js) or ''),
                                     'retiré : de nouveau en lecture seule (dès l’accord)'))
                finally:
                    nav.close()
            verdicts += _partly_worked_lot(owner, requester, recipient_token)
    finally:
        from .ui_smoke_matching import drop_usage
        drop_usage(requester, item)
        _drop_new_sessions(before)
        partager(owner, item, 'private')
        ObjectGrant.objects.filter(beneficiary=requester, object_id__in=[item.pk, owner_batch.pk]).delete()
        Notification.objects.filter(recipient__in=[owner, requester], created_at__gte=started,
                                    kind__in=['access_request', 'access_granted',
                                              'access_revoked', *UNSHARE_KINDS]).delete()
        ReceivedEntry.objects.filter(recipient=requester, object_id=owner_batch.pk).delete()
        CardGesture.objects.filter(app='describer', object_type='Description', object_id=str(item.pk)).delete()
        Description.objects.filter(pk=item.pk).delete()
        BatchDescription.objects.filter(pk=owner_batch.pk).delete()
        source.unlink(missing_ok=True)
    return _bilan(verdicts)


#: Choisit une autre langue de sortie dans la ⚙ ouverte, comme la personne.
JS_OTHER_LANGUAGE = """() => {
  const s = document.querySelector('.modal.show select[name="output_language"], .modal.show [id^="settingsOutputLanguage"]');
  const other = s && Array.from(s.options || []).find(o => o.value && o.value !== s.value);
  if (!other) return '';
  s.value = other.value;
  s.dispatchEvent(new Event('change', { bubbles: true }));
  return s.value;
}"""


def _settled_page(page, path=''):
    """Ouvre `path` (recharge sans lui) et attend que la page soit posée. Jamais `networkidle` : une page qui interroge le
    serveur en boucle n'est au repos que sur une machine peu chargée."""
    resp = (page.goto(BASE_URL + path, wait_until='load', timeout=90000) if path
            else page.reload(wait_until='load', timeout=90000))
    page.wait_for_timeout(2500)
    _choices_arrived(page)
    return resp


def _choices_arrived(page):
    """Les listes de choix (modèles) arrivent après la page ou la ⚙ : enregistrer avant elles attend, puis garde l'ancien choix."""
    page.wait_for_function("() => !Array.from(document.querySelectorAll('select option'))"
                           ".some(o => /^Chargement/.test(o.textContent.trim()))", timeout=90000)


def _versions_follow(page, owner, pks, owned, hers, neutralize='') -> list:
    """Le propriétaire change, sur ses deux premières cards, la longueur et le format ; la personne n'a changé que
    `hers` sur la première. Sa page rechargée : ce qui a suivi, ce qui est resté, ce que « Filiation » en dit."""
    from unittest import mock

    from wama.common.utils.batch_views import columns_snapshot, settings_saved
    from wama.describer.models import Description
    names = ('max_length', 'output_style')
    if hers not in names or not all(owned):
        return [(False, f'le réglage changé par la personne ({hers}) ne se suit pas ici')]

    def read(pk):
        return dict(zip(names, Description.objects.values_list(*names).get(pk=pk)))

    def owner_changes():
        styles = [value for value, _label in Description._meta.get_field('output_style').choices]
        before = read(owned[0])
        for pk in pks[:2]:
            card = Description.objects.get(pk=pk)
            was = columns_snapshot(card)
            card.max_length = 1250
            card.output_style = next(v for v in styles if v not in (card.output_style, before['output_style']))
            card.save(update_fields=names)
            settings_saved(card, list(names), before=was, user=owner)
        return before, [read(pk) for pk in (pks[0], *owned)]

    def language(pk):
        return Description.objects.get(pk=pk).output_language
    # Sa page reste OUVERTE pendant ce temps, la deuxième version choisie : volet et file montrent les valeurs d'avant.
    page.locator(f'.wama-card[data-id="{owned[1]}"]:not(.is-batch):visible').first.click(position={'x': 6, 'y': 6})
    page.wait_for_timeout(1200)
    with mock.patch('wama.common.services.fork_follow.changed') if neutralize == 'follow' else nullcontext():
        before, (original, first, second) = _in_plain_thread(owner_changes)
    other = next(name for name in names if name != hers)
    was = _in_plain_thread(lambda: language(owned[1]))
    page.focus('#output_language')
    page.keyboard.press('ArrowUp' if page.evaluate(
        "() => { const s = document.getElementById('output_language'); return s.selectedIndex === s.options.length - 1; }")
        else 'ArrowDown')
    page.wait_for_timeout(2500)
    by_panel, heard = _in_plain_thread(lambda: (read(owned[1]), language(owned[1])))
    late = page.locator(f'.wama-card[data-id="{owned[0]}"]:not(.is-batch):visible').first
    late.locator('.settings-btn').first.click()
    page.wait_for_selector('.modal.show .modal-body', timeout=15000)
    page.wait_for_timeout(800)
    _choices_arrived(page)
    chosen = page.evaluate(JS_OTHER_LANGUAGE)
    page.locator('.modal.show .save-settings-btn').first.click()
    page.wait_for_selector('.modal.show', state='detached', timeout=20000)
    by_gear, spoken = _in_plain_thread(lambda: (read(owned[0]), language(owned[0])))
    verdicts = [(heard != was and by_panel == original,
                 f'une page ouverte d’avant : le volet n’enregistre que ce qu’on y change ({was} → {heard}, {by_panel})'),
                (bool(chosen) and spoken == chosen and by_gear == first,
                 f'… et la ⚙ aussi ({chosen} → {spoken}, {by_gear})'),
                (first == {hers: before[hers], other: original[other]},
                 f'son réglage ({hers}) reste le sien, l’autre suit l’originale'),
                (second == original, 'une version où rien n’est changé suit tout')]
    _settled_page(page)
    page.evaluate("document.querySelectorAll('.batch-group .collapse').forEach(c => c.classList.add('show'))")
    card = page.locator(f'.wama-card[data-id="{owned[1]}"]:not(.is-batch):visible').first
    card.locator('.settings-btn').first.click()
    page.wait_for_selector('.modal.show .modal-body', timeout=15000)
    page.wait_for_timeout(800)
    _choices_arrived(page)
    seen = page.evaluate("() => Array.from(document.querySelectorAll('.modal.show input, .modal.show select'))"
                         ".filter(e => /max_?length/i.test([e.id, e.name, e.dataset.param].join(' '))).map(e => e.value)")
    verdicts.append(('1250' in seen, f'sa ⚙ montre la valeur descendue ({seen})'))
    page.locator('.modal.show [data-bs-dismiss="modal"]').first.click()
    page.wait_for_selector('.modal.show', state='detached', timeout=20000)
    page.locator(f'.wama-card[data-id="{owned[0]}"]:not(.is-batch):visible').first.click(
        button='right', position={'x': 6, 'y': 6})
    page.hover('.wama-card-menu .wama-cm-item:has-text("Filiation")')
    page.wait_for_function("() => { const s = document.querySelector('.wama-cm-sous'); "
                           "return !!s && !s.querySelector('.fa-spinner') && /version/.test(s.textContent); }", timeout=10000)
    line = page.locator('.wama-cm-sous').first.inner_text()
    verdicts.append(('suit l\'originale, sauf' in line, f'« Filiation » dit qu’elle suit, et ce qui est à elle ({line[:160]})'))
    _fermer_menus(page)
    return verdicts


def _owner_changes_length(owner, pk, length):
    from wama.common.utils.batch_views import columns_snapshot, settings_saved
    from wama.describer.models import Description
    card = Description.objects.get(pk=pk)
    was, card.max_length = columns_snapshot(card), length
    card.save(update_fields=['max_length'])
    settings_saved(card, ['max_length'], before=was, user=owner)


def _open_page_moves(page, owner, original, own) -> tuple:
    """L'originale change pendant que la page de la personne est ouverte : sa card et son volet le montrent, sans recharger."""
    page.evaluate("() => document.querySelectorAll('.batch-group .collapse').forEach(c => c.classList.add('show'))")
    page.locator(f'.wama-card[data-id="{own}"]:not(.is-batch):visible').first.click(position={'x': 6, 'y': 6})
    page.wait_for_timeout(1200)
    page.evaluate("() => { window.__sameWamaPage = true; if (document.activeElement) document.activeElement.blur(); "
                  "WamaApp.checkNotifications(); }")
    page.wait_for_timeout(1500)
    shown = "pk => { const f = document.getElementById('max_length'); return f ? f.value : null; }"
    page.focus('#output_language')              # un réglage du volet sous la main : la card attend
    _in_plain_thread(_owner_changes_length, owner, original, 1350)
    page.evaluate("() => WamaApp.checkNotifications()")
    page.wait_for_timeout(3500)
    waited = page.evaluate(shown, own) != '1350'
    page.evaluate("() => document.activeElement.blur()")
    for _ in range(40):
        if page.evaluate(shown, own) == '1350':
            break
        page.wait_for_timeout(250)
    seen, same = page.evaluate(shown, own), page.evaluate("window.__sameWamaPage === true")
    return seen == '1350' and same and waited, (f'une page ouverte montre ce qui vient de descendre ({seen}), sans recharger, '
                                                f'jamais pendant qu’un réglage est sous la main ({waited})')


def _owner_reviews(p, token, original, own, person, neutralize='') -> list:
    """Chez le PROPRIÉTAIRE (étape 3, `services/fork_review.py`) : le volet de sa card liste la version de la personne ; il
    la regarde, la compare à la sienne, la reprend — sa card change sans recharger la page, et il n'y a plus rien à reprendre."""
    from wama.describer.models import Description
    texts = {original: 'Le chat dort sur le mur.', own: 'Le chien dort sur le mur.'}

    def results():
        for pk, text in texts.items():
            Description.objects.filter(pk=pk).update(status='SUCCESS', result_text=text)
    _in_plain_thread(results)
    read = lambda pk: Description.objects.values_list('output_style', 'result_text').get(pk=pk)  # noqa: E731
    before, hers = _in_plain_thread(lambda: (read(original), read(own)))
    nav, page, errors = _ouvrir(p, token)
    try:
        if neutralize == 'people':
            def without_people(route):
                body = route.fetch().json()
                (body.get('versions') or {}).pop('people', None)
                route.fulfill(json=body)
            page.route(re.compile(r'/common/detail/'), without_people)
        _settled_page(page, '/describer/')
        page.evaluate("() => { window.__sameWamaPage = true; "
                      "document.querySelectorAll('.batch-group .collapse').forEach(c => c.classList.add('show')); }")
        page.locator(f'.wama-card[data-id="{original}"]:not(.is-batch):visible').first.click(position={'x': 6, 'y': 6})
        row = page.locator(f'.wama-version-people .wama-version-row:has([data-person-card="{own}"])')
        try:
            row.first.wait_for(state='visible', timeout=15000)
        except Exception:
            return [(False, 'propriétaire : le volet ne liste pas la version de la personne')]
        listed = page.locator('.wama-version-people').inner_text()
        verdicts = [(person.username in listed and 'sauf' in listed and row.locator('.wama-people-take').count() == 1,
                     f'propriétaire : la version de la personne au volet, avec ce qui diffère ({listed[:140]!r})')]
        for kind, words, what in (('look', ('chien',), 'il la regarde'),
                                  ('compare', ('Votre originale', f'Version de {person.username}', 'chat', 'chien'),
                                   'il la compare à la sienne')):
            row.locator(f'.wama-people-{kind}').first.click()
            page.wait_for_selector('.modal.show', timeout=15000)
            page.wait_for_timeout(1000)
            said = page.locator('.modal.show').first.inner_text()
            verdicts.append((all(word in said for word in words), f'propriétaire : {what} ({said[:120]!r})'))
            page.locator('.modal.show [data-bs-dismiss="modal"]').first.click()
            page.wait_for_selector('.modal.show', state='detached', timeout=20000)
        face = page.locator(f'.wama-card[data-id="{original}"]:not(.is-batch):visible').first
        shown_before = face.inner_text()
        row.locator('.wama-people-take').first.click()             # la confirmation commune est acceptée (`accept_dialogs`)
        for _ in range(60):
            if _in_plain_thread(read, original) == hers:
                break
            page.wait_for_timeout(250)
        after = _in_plain_thread(read, original)
        verdicts.append((before != hers and after == hers and _in_plain_thread(read, own) == hers,
                         f'propriétaire : reprise, sa card devient la version ({before} → {after})'))
        page.wait_for_function("() => { const p = document.querySelector('.wama-version-people'); "
                               "return !!p && !p.querySelector('.wama-people-take') "
                               "&& /Version gardée|v\\d/.test(document.querySelector('.wama-version-list')?.innerText || ''); }",
                               timeout=20000)
        shown, same = face.inner_text(), page.evaluate("window.__sameWamaPage === true")
        verdicts.append((shown != shown_before and same, 'propriétaire : sa card le montre sans recharger, son ancien résultat est '
                         f'gardé, plus rien à reprendre ({same}, {shown_before[:90]!r} → {shown[:90]!r})'))
        verdicts.append(_console(errors))
        return verdicts
    finally:
        nav.close()


def check_own_version_cycle(neutralize: str = ''):
    """Le mode MODIFICATION (2026-12-28, `services/forks.py`), chez le destinataire, sur le describer. (ok, detail)

    Un lot de trois cards partagé en « Modification ». 🗑 d'une card et ▶ du lot gardent l'encart ; ⚙ s'ouvre en
    édition et dit où va le changement ; fermée sans rien changer, aucune version n'est née. Un réglage enregistré
    crée SA version : elle prend la place de la card, SANS rechargement, le reste du lot demeure. « Créer ma
    version » du menu fait la même chose d'avance. L'originale garde ses réglages ; après rechargement, la file est
    la même ; chez le propriétaire, ses trois cards. La file est FILTRÉE par un classeur de la personne qui tient le
    lot : sa version y entre, donc y paraît. Puis la version SUIT (étape 2, `services/fork_follow.py`) : le
    propriétaire change deux réglages ; celui que la personne n'a pas touché descend dans ses versions, le sien reste,
    et « Filiation » le dit. Une page restée ouverte le montre aussi. Enfin les versions se CONSULTENT (étape 3,
    `services/fork_review.py`) : chez le propriétaire, la regarder, la comparer, la reprendre. `neutralize` : la
    contre-épreuve (`page`, la file ignore la réponse ; `follow`, rien ne descend ; `moved`, la page n'entend pas ce qui est
    descendu ; `people`, le volet ne reçoit pas les versions des autres)."""
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.models import ItemRevision, LineageLink, Notification, ObjectGrant, ReceivedEntry
    from wama.common.services import binders
    from wama.common.services.forks import forks_of
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import share_with_person
    from wama.describer.models import BatchDescription, BatchDescriptionItem, Description

    from .ui_smoke_panel import JS_CHANGE
    token, uid, owner = _test_session_key('describer'), _test_account_id('describer'), get_test_dev_user()
    if not (token and uid and owner) or owner.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    owner_session = open_session(owner)                      # `_test_session_key('describer_01')` ne le rend qu'avec sa jumelle
    person = get_user_model().objects.get(pk=uid)
    if binders.current_filter(person, 'describer'):
        raise SkipScenario('la file du compte de test est déjà filtrée')
    lot, before, verdicts = BatchDescription.objects.create(user=owner, total=3), _session_keys(), []
    cards = [Description.objects.create(user=owner, filename=f'wama_temoin_version_{n}.txt') for n in range(3)]
    pks = [c.pk for c in cards]
    originals = lambda: {pk: Description.objects.filter(pk=pk).values().get() for pk in pks}  # noqa: E731
    kept, owned, box = originals(), {}, None
    try:
        for row, card in enumerate(cards):
            BatchDescriptionItem.objects.create(batch=lot, description=card, row_index=row)
        share_with_person(owner, lot, Description, person, 'fork', nature='lot', surface='describer')
        box = binders.create(person, 'wama_temoin_version')
        binders.file(person, box.pk, [('describer', binders.BATCH, lot.pk)])
        binders.set_filter(person, box.pk, surface='describer')
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                if neutralize == 'page':
                    page.add_init_script("document.addEventListener('wama:own-version', e => "
                                         "e.stopImmediatePropagation(), true)")
                if neutralize == 'moved':
                    page.add_init_script("document.addEventListener('wama:cards-moved', e => "
                                         "e.stopImmediatePropagation(), true)")
                resp = _settled_page(page, '/describer/')
                refused_page = _exiger_la_page(page, resp, '/describer/')
                if refused_page:
                    return refused_page
                page.evaluate("window.__sameWamaPage = true")
                group = page.locator(f'.batch-group[data-batch-id="{lot.pk}"]')
                label = group.evaluate("g => getComputedStyle(g.querySelector('.is-batch'), '::before').content")
                verdicts.append(('Modification' in label, f'la pastille du lot dit le mode ({label})'))
                group.locator('.collapse').first.evaluate("c => c.classList.add('show')")
                first = group.locator(f'.wama-card[data-id="{pks[0]}"]')
                notice = page.locator('.wama-readonly-notice')
                dim = "b => parseFloat(getComputedStyle(b).opacity) < 0.6"
                verdicts.append((not first.locator('.wama-cycle-btn').first.evaluate(dim), '▶ de la card est actif'))
                for spot, what in ((first.locator('.delete-btn'), '🗑 d’une card'),
                                   (group.locator('.is-batch .wama-cycle-btn, .is-batch .batch-start-btn'), '▶ du lot')):
                    spot.first.click()
                    verdicts.append((notice.count() == 1 and 'Modification' in notice.inner_text(),
                                     f'{what} reste au propriétaire (encart)'))
                    page.keyboard.press('Escape')
                    page.wait_for_timeout(150)

                def settings(change):
                    first.locator('.settings-btn').first.click()
                    page.wait_for_selector('.modal.show [data-wama-own-banner]', timeout=15000)
                    page.wait_for_timeout(800)
                    _choices_arrived(page)
                    touched = page.evaluate(JS_CHANGE, [['output_style'], '.modal.show']) if change else True
                    page.locator('.modal.show .save-settings-btn:visible' if change
                                 else '.modal.show [data-bs-dismiss="modal"]').first.click()
                    page.wait_for_selector('.modal.show', state='detached', timeout=20000)
                    return touched
                settings(False)
                verdicts.append((not _in_plain_thread(forks_of, person, Description, pks),
                                 '⚙ ouverte puis fermée : aucune version'))
                touched = settings(True)

                def appeared(original):
                    for _ in range(160):
                        own = _in_plain_thread(forks_of, person, Description, [original]).get(original)
                        if own and page.locator(f'.wama-card[data-id="{own}"]').count():
                            break
                        page.wait_for_timeout(250)
                    own = _in_plain_thread(forks_of, person, Description, [original]).get(original)
                    return own, bool(own) and page.locator(f'.wama-card[data-id="{own}"]').count() >= 1
                own, shown = appeared(pks[0])
                verdicts.append((bool(touched) and bool(own), 'un réglage enregistré crée sa version'))
                verdicts.append((shown and page.locator(f'.wama-card[data-id="{pks[0]}"]').count() == 0,
                                 'elle prend la place de la card dans la file'))
                mine = page.locator(f'.wama-card[data-id="{own or 0}"]').first
                for _ in range(20):
                    if mine.locator('.wama-binder-chip').count():
                        break
                    page.wait_for_timeout(250)
                verdicts.append((mine.is_visible() and mine.locator('.wama-binder-chip').count() == 1,
                                 'elle est dans le classeur qui filtre la file, et le dit'))
                verdicts.append((page.locator(f'.wama-card[data-id="{pks[1]}"]').count() >= 1
                                 and page.evaluate("window.__sameWamaPage === true"),
                                 'le reste du lot demeure, la page n’a pas été rechargée'))
                group.locator('.collapse').first.evaluate("c => c.classList.add('show')")
                group.locator(f'.wama-card[data-id="{pks[1]}"]').first.click(button='right')
                page.locator('.wama-card-menu .wama-cm-item:has-text("Créer ma version")').first.click()
                second, shown = appeared(pks[1])
                verdicts.append((shown, '« Créer ma version » du menu'))
                _settled_page(page)
                there = [page.locator(f'.wama-card[data-id="{pk}"]').count() > 0
                         for pk in (own or 0, second or 0, pks[2], pks[0], pks[1])]
                verdicts.append((there == [True, True, True, False, False], f'après rechargement, la même file ({there})'))
                verdicts.append((_in_plain_thread(originals) == kept, 'les originales n’ont pas bougé'))
                verdicts += _versions_follow(page, owner, pks, (own, second), (touched or {}).get('name'), neutralize)
                if own and second:
                    verdicts.append(_open_page_moves(page, owner, pks[1], second))
                    verdicts += _owner_reviews(p, owner_session.session_key, pks[0], own, person, neutralize)
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        owner_session.delete()
        _drop_new_sessions(before)
        binders.set_filter(person, surface='describer')
        if box is not None:
            binders.delete(person, box.pk)
        owned = forks_of(person, Description, pks)
        BatchDescription.objects.filter(items__description__in=owned.values()).delete()
        Description.objects.filter(pk__in=owned.values()).delete()
        LineageLink.objects.filter(relation='fork', source_object_type='Description',
                                   source_object_id__in=[str(pk) for pk in pks]).delete()
        everything = [lot.pk, *pks]
        ObjectGrant.objects.filter(beneficiary=person, object_type__startswith='describer.',
                                   object_id__in=everything).delete()
        ReceivedEntry.objects.filter(recipient=person, object_type__startswith='describer.',
                                     object_id__in=everything).delete()
        Notification.objects.filter(recipient__in=[owner, person], kind__in=['share_received', 'own_version'],
                                    title__contains='wama_temoin_version').delete()
        ItemRevision.objects.filter(app='describer', object_type='Description', object_id__in=pks).delete()
        Description.objects.filter(pk__in=pks).delete()
        BatchDescription.objects.filter(pk=lot.pk).delete()
    return _bilan(verdicts)


def _partly_worked_lot(owner, requester, token) -> list:
    """Un lot REÇU de deux cards dont UNE se modifie (2026-12-27, `reception.received_mode`) : elle se déverrouille
    seule — ⚙ en édition —, sa sœur et le lot restent en lecture. Rend les verdicts ; retire ses témoins."""
    from playwright.sync_api import sync_playwright

    from wama.common.models import Notification, ObjectGrant, ReceivedEntry
    from wama.common.services.sharing import share_with_person
    from wama.describer.models import BatchDescription, BatchDescriptionItem, Description
    lot, verdicts = BatchDescription.objects.create(user=owner, total=2), []
    cards = [Description.objects.create(user=owner, filename=f'wama_temoin_mixte_{n}.txt') for n in range(2)]
    pks = [lot.pk, *(c.pk for c in cards)]
    try:
        for row, (card, level) in enumerate(zip(cards, ('collaborate', 'read'))):
            BatchDescriptionItem.objects.create(batch=lot, description=card, row_index=row)
            share_with_person(owner, card, Description, requester, level, surface='describer')
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                page.goto(BASE_URL + '/describer/', wait_until='networkidle', timeout=60000)
                group = page.locator(f'.batch-group[data-batch-id="{lot.pk}"]')
                worked, read = (group.locator(f'.wama-card[data-id="{c.pk}"]') for c in cards)
                label = group.evaluate("g => getComputedStyle(g.querySelector('.is-batch'), '::before').content")
                verdicts.append(('Collaboration sur 1 card' in label, f'lot mixte : la pastille le dit ({label})'))
                group.locator('.collapse').first.evaluate("c => c.classList.add('show')")
                dim = "b => parseFloat(getComputedStyle(b).opacity) < 0.6"
                verdicts.append((not worked.locator('.wama-cycle-btn').first.evaluate(dim)
                                 and read.locator('.wama-cycle-btn').first.evaluate(dim),
                                 'lot mixte : ▶ actif sur la card en collaboration, estompé sur sa sœur'))
                read.locator('.wama-cycle-btn').first.click()
                notice = page.locator('.wama-readonly-notice')
                verdicts.append((notice.count() == 1 and 'Lecture seule' in notice.inner_text(),
                                 'lot mixte : ▶ de la sœur dit « Lecture seule »'))
                page.keyboard.press('Escape')
                worked.locator('.settings-btn').first.click()
                page.wait_for_selector('.modal.show', timeout=15000)
                page.wait_for_timeout(800)
                verdicts.append((page.locator('.modal.show [data-wama-ro-banner]').count() == 0
                                 and page.locator('.modal.show .save-settings-btn:visible').count() >= 1,
                                 'lot mixte : ⚙ de la card en collaboration s’ouvre en édition'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        ObjectGrant.objects.filter(beneficiary=requester, object_type__startswith='describer.', object_id__in=pks).delete()
        ReceivedEntry.objects.filter(recipient=requester, object_type__startswith='describer.', object_id__in=pks).delete()
        Notification.objects.filter(recipient=requester, kind='share_received', title__contains='wama_temoin_mixte').delete()
        Description.objects.filter(pk__in=pks[1:]).delete()
        BatchDescription.objects.filter(pk=lot.pk).delete()
    return verdicts


def check_person_share_cycle():
    """PARTAGER À UNE PERSONNE de bout en bout (2026-10-06, `WAMA_COLLABORATION §3bis.2`). (ok, detail)

    Propriétaire (compte DÉVELOPPEUR, describer) : clic droit sur une card PRIVÉE → « Partager… »
    → « Avec une personne » : identifiant du destinataire, « Partager » ; la personne s'inscrit dans
    la modale. Destinataire (compte de test) : prévenu en bas à droite (N1), la card est dans SA
    file, marquée « Reçue de ». Propriétaire : « Mes partages » dit la personne et depuis quand,
    « retirer ». Destinataire : la card a quitté sa file (effet immédiat, lot compris).

    Depuis le 2026-12-22, l'entrée de la card vient d'un DOSSIER CONNECTÉ du propriétaire, donc POINTÉE
    (`MEDIA_STORAGE_TIERING §8.8.1`) : la modale propose de la copier dans WAMA, le propriétaire coche,
    et le fichier à l'adresse de la card devient une copie (le lien part, la proposition aussi).

    Depuis le 2026-12-24 (étape 1 du partage allégé, `WAMA_COLLABORATION §4.8`) : le partage porte une
    DATE DE FIN, posée dans la modale (le droit la garde, la modale la dit) ; le destinataire s'est
    servi de la card, donc « retirer » lui DEMANDE son accord ; le propriétaire ANNULE cette demande
    (« annuler » sur la pastille : rien n'est retiré, le destinataire est prévenu), puis la refait,
    et le destinataire l'accepte.
    """
    import shutil
    import tempfile

    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.models import Notification, ObjectGrant, ReceivedEntry
    from wama.common.services import light_inputs
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.utils.media_paths import designate
    from wama.describer.models import BatchDescription, Description
    from wama.describer.views import _wrap_description_in_batch
    from wama.filemanager.models import MountedFolder

    page_path = '/describer/'
    recipient_token, uid = _test_session_key('describer'), _test_account_id('describer')
    owner_token = _test_session_key('describer_01')
    owner = get_test_dev_user()
    if not (recipient_token and owner_token and uid and owner) or owner.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    recipient = get_user_model().objects.get(pk=uid)
    # Un dossier connecté jetable du propriétaire, hors des médias (le serveur le lit sur la même machine).
    outside = Path(tempfile.mkdtemp(prefix='wama_smoke_mount_'))
    mount = MountedFolder.objects.create(user=owner, name='Témoin du partage', local_path=str(outside))
    name = 'wama_temoin_partage_personne.txt'
    item = None
    try:
        source = _temoin(outside, name, '.txt')
        received = designate(f'mounts/{mount.pk}/{name}', owner, 'describer')
        rel = received.value
        at_card = Path(settings.MEDIA_ROOT) / rel
        item = Description.objects.create(user=owner, filename=name)
        item.input_file.name = rel
        item.save(update_fields=['input_file'])
        received.record(item, 'input_file')
        owner_batch = _wrap_description_in_batch(item)
    except Exception:
        # La mise en place a échoué avant le `try` du geste : son ménage ici (le lien, la card, le dossier).
        if item is not None:
            Description.objects.filter(pk=item.pk).delete()
        if 'rel' in locals() and not light_inputs.drop_pointer(rel):
            (Path(settings.MEDIA_ROOT) / rel).unlink(missing_ok=True)
        mount.delete()
        shutil.rmtree(outside, True)
        raise
    if not at_card.is_symlink():
        # Un plafond de copie posé sur l'instance (`accounts.limits.MOUNT_COPY_MB`) : rien à proposer.
        Description.objects.filter(pk=item.pk).delete()
        BatchDescription.objects.filter(pk=owner_batch.pk).delete()
        at_card.unlink(missing_ok=True)
        mount.delete()
        shutil.rmtree(outside, True)
        raise SkipScenario("le plafond de copie des dossiers connectés copie le témoin : rien n'est pointé")
    card = f".wama-card[data-id='{item.pk}']"
    label_js = f"() => getComputedStyle(document.querySelector(\"{card}\"), '::before').content"
    from django.utils import timezone
    started = timezone.now()
    import datetime
    until = (started + datetime.timedelta(days=30)).date()
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, recipient_token)
            try:
                page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                verdicts.append((page.locator(card).count() == 0,
                                 'privée : absente de la file du destinataire'))
            finally:
                nav.close()
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, owner_token)
            try:
                resp = page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, page_path)
                if refused_page:
                    return refused_page
                page.locator(card).first.click(button='right')
                page.locator('.wama-card-menu .wama-cm-item:has-text("Partager…")').first.click()
                modal = '.wama-share-modal.show'
                page.wait_for_selector(f'{modal} [data-person-input]', timeout=15000)
                offer = page.locator(f'{modal} [data-connected]')
                verdicts.append((offer.count() == 1 and 'dossiers connectés' in offer.inner_text(),
                                 'la modale propose de copier le fichier du dossier connecté'))
                if offer.count():
                    page.check(f'{modal} [data-copy-connected]')
                page.fill(f'{modal} [data-person-input]', recipient.username)
                page.select_option(f'{modal} [data-person-mode]', 'read')
                page.fill(f'{modal} [data-person-until]', until.isoformat())
                page.click(f'{modal} [data-person-add]')
                page.wait_for_selector(f'{modal} [data-person-row]', timeout=15000)
                listed = page.inner_text(f'{modal} [data-person-list]')
                verdicts.append((recipient.username in listed, 'la personne s’inscrit dans la modale'))
                verdicts.append(("jusqu'au" in listed, 'la modale dit la date de fin du partage'))
                verdicts.append((page.locator(f'{modal} [data-connected]').count() == 0,
                                 'copie lancée : la proposition quitte la modale'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        # La copie se fait en TÂCHE DE FOND (`common.copy_connected_inputs`, décision de Fabien du
        # 2026-12-22) : on attend que le worker l'ait faite, le propriétaire en est prévenu.
        import time
        deadline = time.monotonic() + 90
        while at_card.is_symlink() and time.monotonic() < deadline:
            time.sleep(1)
        verdicts.append((Notification.objects.filter(recipient=owner, kind='connected_copy_done',
                                                     created_at__gte=started).exists(),
                         'le propriétaire est prévenu de la fin de la copie'))
        verdicts.append((at_card.is_file() and not at_card.is_symlink()
                         and at_card.read_bytes() == source.read_bytes()
                         and not light_inputs.name_taken(rel),
                         'le fichier est COPIÉ dans WAMA à l’adresse de la card (le lien est parti)'))
        verdicts.append((source.is_file(), 'le fichier du dossier connecté reste en place'))
        lines = ObjectGrant.objects.filter(beneficiary=recipient, state='granted', level='read')
        verdicts.append((lines.filter(object_id=item.pk).exists()
                         and lines.filter(object_id=owner_batch.pk).exists(),
                         'une ligne accordée sur la card ET son lot'))
        ends = {g.expires_at and timezone.localtime(g.expires_at).date()
                for g in lines.filter(object_id__in=[item.pk, owner_batch.pk])}
        verdicts.append((ends == {until}, f'le partage s’arrête à la date posée ({ends})'))
        note = Notification.objects.filter(recipient=recipient, kind='share_received',
                                           created_at__gte=started).order_by('-pk').first()
        verdicts.append((note is not None, 'le destinataire est prévenu (share_received)'))
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, recipient_token)
            try:
                if note is not None:
                    page.add_init_script(
                        f"localStorage.setItem('wama.notifications.lastSeen', '{note.pk - 1}')")
                page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                if note is not None:
                    popup = page.locator(f'.wama-notif-popup[data-notification-id="{note.pk}"]')
                    try:
                        popup.wait_for(timeout=15000)
                        shown = 'partage' in popup.inner_text()
                    except Exception:
                        shown = False
                    verdicts.append((shown, 'la notification surgit en bas à droite'))
                verdicts.append((page.locator(card).count() == 1, 'la card est dans SA file'))
                verdicts.append(('Reçue de' in (page.evaluate(label_js) or ''),
                                 'la pastille dit « Reçue de … »'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        batch_line = lines.filter(object_id=owner_batch.pk).first()
        if batch_line is not None:
            # Le destinataire s'est SERVI de la card : retirer le partage lui demande son accord.
            from .ui_smoke_matching import mark_used
            mark_used(recipient, item)
            pending = f'[data-person="{batch_line.pk}"] [data-unshare-pending]'
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, owner_token)
                try:
                    page.goto(BASE_URL + '/common/shares/', wait_until='networkidle', timeout=60000)
                    pill = page.locator(f'[data-person="{batch_line.pk}"]')
                    verdicts.append((pill.count() == 1 and 'depuis le' in pill.inner_text()
                                     and "jusqu'au" in pill.inner_text(),
                                     '« Mes partages » : la personne, depuis quand, jusqu’à quand'))
                    page.click(f'[data-revoke="{batch_line.pk}"]')
                    # Retirer un partage en vigueur et SERVI se DEMANDE (2026-12-23) : la pastille
                    # reste, marquée, jusqu'à l'accord de la personne.
                    page.wait_for_selector(pending, state='attached', timeout=15000)
                    # « annuler » : la demande est reprise, rien n'est retiré (2026-12-24).
                    page.click(f'{pending} [data-cancel-grant]')
                    page.wait_for_selector(pending, state='detached', timeout=15000)
                    # L'ORM hors de la boucle de Playwright (`_in_plain_thread`).
                    verdicts.append((_in_plain_thread(lambda: not ObjectGrant.objects.filter(
                        beneficiary=recipient, level=ObjectGrant.LEVEL_UNSHARE,
                        state=ObjectGrant.STATE_OFFERED,
                        object_id__in=[item.pk, owner_batch.pk]).exists()
                        and ObjectGrant.in_force().filter(pk=batch_line.pk).exists()),
                        '« annuler » : la demande est reprise, le partage reste'))
                    verdicts.append((_in_plain_thread(lambda: Notification.objects.filter(
                        recipient=recipient, kind='removal_cancelled', created_at__gte=started).exists()),
                        'le destinataire est prévenu de l’annulation'))
                    # La demande, refaite après rechargement, attend son accord.
                    page.reload(wait_until='networkidle', timeout=60000)
                    page.click(f'[data-revoke="{batch_line.pk}"]')
                    page.wait_for_selector(pending, state='attached', timeout=15000)
                    verdicts.append(_console(errors))
                finally:
                    nav.close()
            verdicts.append((_answer_unshare(recipient, item, owner_batch), 'la personne accepte le retrait'))
            verdicts.append((not ObjectGrant.in_force().filter(beneficiary=recipient,
                                                               object_id__in=[item.pk, owner_batch.pk],
                                                               level__in=ObjectGrant.VISIBLE_LEVELS)
                             .exists(), 'retiré : la card et son lot, ensemble'))
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, recipient_token)
                try:
                    page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                    verdicts.append((page.locator(card).count() == 0,
                                     'retiré : la card quitte sa file (dès l’accord)'))
                finally:
                    nav.close()
    finally:
        _drop_new_sessions(before)
        from .ui_smoke_matching import drop_usage
        drop_usage(recipient, item)
        ObjectGrant.objects.filter(beneficiary=recipient,
                                   object_id__in=[item.pk, owner_batch.pk]).delete()
        Notification.objects.filter(recipient__in=[owner, recipient], created_at__gte=started,
                                    kind__in=['share_received', 'access_revoked', 'connected_copy_done',
                                              'connected_copy_failed', *UNSHARE_KINDS]).delete()
        ReceivedEntry.objects.filter(recipient=recipient, object_id=owner_batch.pk).delete()
        Description.objects.filter(pk=item.pk).delete()
        BatchDescription.objects.filter(pk=owner_batch.pk).delete()
        # La card retirée : son lien (s'il reste) ou la copie que le partage a faite, puis le dossier.
        if not light_inputs.drop_pointer(rel):
            at_card.unlink(missing_ok=True)
        mount.delete()
        shutil.rmtree(outside, True)
    return _bilan(verdicts)


def _lost_answer_and_cut(owner_page, collab_page, segment, item, collaborator, verdicts):
    """La suite de `check_correction_conflict` : une réponse perdue, puis un segment coupé et remis."""
    import re

    from wama.transcriber.models import Transcript
    stored = lambda: _in_plain_thread(lambda: [s['text'] for s in Transcript.objects.get(pk=item.pk).corrected_segments_json])
    owner_page.wait_for_function("s => document.querySelector(s)?.textContent.includes('monde')", arg=segment, timeout=30000)
    lost = []

    def drop_the_answer(route):
        if lost:
            return route.continue_()
        lost.append(route.fetch().status)                   # écrit par WAMA, la page n'en saura rien
        route.abort()
    owner_page.route(re.compile(r'/save/$'), drop_the_answer)
    owner_page.click(segment)
    owner_page.keyboard.press('End')
    owner_page.keyboard.type(' encore')
    for _ in range(40):
        if lost:
            break
        owner_page.wait_for_timeout(250)
    owner_page.wait_for_timeout(800)
    owner_page.keyboard.type(' merci')
    for _ in range(40):
        if stored()[0].endswith('merci'):
            break
        owner_page.wait_for_timeout(250)
    text, asked = stored()[0], owner_page.locator('.wama-conflict').count()
    verdicts.append((lost == [200] and text.count('encore') == 1 and text.endswith('encore merci') and not asked,
                     f'une réponse perdue ne double rien et ne se demande pas à soi-même (« {text} », {asked} question)'))
    # L'autre coupe le segment en deux : une seule ligne à lire, remise d'un bloc.
    cut = collab_page.evaluate("""async pk => {
        const base = `/common/surface/transcriber/correct/${pk}/`, data = await (await fetch(base + 'data/')).json();
        const one = data.value[0], half = {...one, text: one.text.slice(0, 7), end_time: 1};
        const value = [half, {...one, text: one.text.slice(8), start_time: 1}, ...data.value.slice(1)];
        const res = await WamaApp.csrfFetch(base + 'save/', WamaApp.csrfToken(), {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify({value: value, base: data.token})});
        return res.status; }""", item.pk)
    said = f'HTTP {cut}'
    try:
        owner_page.wait_for_selector('.seg-text[data-i="1"]', timeout=30000)
        chip = owner_page.locator(f'.wama-author-chip[data-author="u{collaborator.pk}"]')
        chip.click()
        row = owner_page.locator('.wama-authors-panel .wama-author-change:not(.is-accepted)').first
        row.wait_for(timeout=10000)
        row.locator('button:has-text("Remettre")').click()
        owner_page.wait_for_function("() => !document.querySelector('.seg-text[data-i=\"1\"]')", timeout=15000)
        owner_page.wait_for_timeout(500)
        said = f'« {" | ".join(stored())} »'
    except Exception as error:
        said = str(error).splitlines()[0][:200]
    verdicts.append((stored() == [text], f'un segment coupé se remet d’un bloc ({said})'))


def check_correction_conflict():
    """Deux personnes corrigent la MÊME transcription (2026-10-07, `WAMA_COLLABORATION §2.4`,
    marche 1 du conflit). (ok, detail)

    Propriétaire (compte DÉVELOPPEUR) et collaborateur (compte de test) ouvrent la page de
    correction. Le second voit que le premier est là. Le propriétaire corrige : enregistré. Le
    collaborateur, dont la page date d'AVANT, corrige le même passage : les deux versions se MONTRENT
    (2026-12-31 ; un refus « Recharger » jusque-là), rien n'est écrit avant son choix, et « Garder les
    deux » n'en perd aucune. Avant la marche 1, la première était effacée sans que personne le sache.
    Puis un enregistrement ÉCRIT dont la réponse se perd (rien en double, aucune question à soi-même), et un segment
    coupé par l'autre, montré en une ligne et remis d'un bloc.
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.models import Notification, ObjectGrant, ReceivedEntry
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import share_with_person
    from wama.transcriber.models import BatchTranscript, Transcript
    from wama.transcriber.views import _wrap_transcript_in_batch

    collab_token, uid = _test_session_key('transcriber'), _test_account_id('transcriber')
    owner = get_test_dev_user()
    owner_token = open_session(owner).session_key if owner else None
    if not (collab_token and owner_token and uid and owner) or owner.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    collaborator = get_user_model().objects.get(pk=uid)
    item = Transcript.objects.create(
        user=owner, audio='', status='SUCCESS',
        segments_json=[{'start_time': 0, 'end_time': 2, 'text': 'bonjour', 'speaker_id': 'A'}])
    owner_batch = _wrap_transcript_in_batch(item)
    from django.utils import timezone
    started = timezone.now()
    share_with_person(owner, item, Transcript, collaborator, 'collaborate', surface='transcriber')
    # La page de correction est une SURFACE depuis le 2026-10-21 (ROUTE §F3b) : son conflit et son
    # verrou doux sont ceux du noyau des surfaces, portés de cette page même le 2026-10-13.
    from django.urls import reverse
    page_path = reverse('common:surface', args=['transcriber', 'correct', item.pk])
    segment = '.seg-text[data-i="0"]'
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav_o, owner_page, errors_o = _ouvrir(p, owner_token)
            nav_c, collab_page, errors_c = _ouvrir(p, collab_token)
            try:
                # L'ÉDITEUR prêt (son segment rendu), pas le réseau au repos : la page charge aussi
                # l'avatar 3D de l'assistant, et après un geste qui vient d'en tirer les fichiers,
                # `networkidle` dépassait 60 s sur le live (2026-10-09) sans rien dire de l'éditeur.
                resp = owner_page.goto(BASE_URL + page_path, wait_until='domcontentloaded',
                                       timeout=60000)
                refused_page = _exiger_la_page(owner_page, resp, page_path)
                if refused_page:
                    return refused_page
                owner_page.wait_for_selector(segment, timeout=30000)
                owner_page.wait_for_timeout(800)            # le verrou est pris
                collab_page.goto(BASE_URL + page_path, wait_until='domcontentloaded', timeout=60000)
                collab_page.wait_for_selector(segment, timeout=30000)
                here = collab_page.locator(f'.wama-author-chip.is-here[data-author="u{owner.pk}"]')
                try:
                    here.wait_for(timeout=10000)
                    seen = True
                except Exception:
                    seen = False
                verdicts.append((seen, 'le collaborateur voit que le propriétaire est sur la page'))
                # Sa page ne reçoit plus rien : elle datera d'avant l'écriture de l'autre.
                collab_page.evaluate(
                    "() => { const f = window.fetch; window.fetch = (u, o) => "
                    "String(u).includes('only=pulse') ? new Promise(() => {}) : f(u, o); }")
                # Deux enregistrements du MÊME propriétaire, le second demandé pendant que le premier
                # est EN VOL (envoi retardé de 1,5 s) : la page ne doit pas se refuser à elle-même
                # (défaut relevé sur le live le 2026-10-09 — le second portait l'ancienne empreinte).
                owner_page.evaluate(
                    "() => { const f = window.fetch; window.fetch = (u, o) => "
                    "String(u).endsWith('/save/') ? new Promise(r => setTimeout(r, 1500))"
                    ".then(() => f(u, o)) : f(u, o); }")
                owner_saves = []
                owner_page.on('response', lambda r: owner_saves.append(r.status)
                              if r.url.endswith('/save/') else None)
                owner_page.click(segment)
                owner_page.keyboard.press('End')
                owner_page.keyboard.type(' à')
                owner_page.wait_for_timeout(1000)          # le 1er enregistrement est parti, en vol
                owner_page.keyboard.type(' tous')
                for _ in range(40):
                    if len(owner_saves) >= 2:
                        break
                    owner_page.wait_for_timeout(250)
                verdicts.append((len(owner_saves) >= 2 and all(s == 200 for s in owner_saves),
                                 f'le propriétaire enregistre deux fois, sans se refuser ({owner_saves})'))
                with collab_page.expect_response(lambda r: r.url.endswith('/save/'),
                                                 timeout=15000) as late:
                    collab_page.click(segment)
                    collab_page.keyboard.press('End')
                    collab_page.keyboard.type(' le monde')
                verdicts.append((late.value.status == 409,
                                 f'l’enregistrement périmé n’écrase rien (HTTP {late.value.status})'))
                conflict = collab_page.locator('.wama-conflict')
                try:
                    conflict.first.wait_for(timeout=10000)
                    shown = 'tous' in conflict.first.inner_text() and 'monde' in conflict.first.inner_text()
                    asked = collab_page.locator('.wama-conflict-head').first.inner_text()
                    verdicts.append(((owner.get_full_name() or owner.username) in asked, f'la question nomme qui a écrit (« {asked} »)'))
                    item_text = _in_plain_thread(lambda: Transcript.objects.get(pk=item.pk).corrected_segments_json[0]['text'])
                    verdicts.append((item_text == 'bonjour à tous', 'rien n’est écrit avant le choix'))
                    conflict.first.locator('button:has-text("Garder les deux")').click()
                    collab_page.wait_for_function("() => !document.querySelector('.wama-conflict')", timeout=10000)
                    collab_page.wait_for_timeout(2000)
                except Exception:
                    shown = False
                verdicts.append((shown, 'les deux versions se montrent, et « Garder les deux » se choisit'))
                kept = _in_plain_thread(lambda: Transcript.objects.get(pk=item.pk).corrected_segments_json[0]['text'])
                verdicts.append(('à tous' in kept and 'le monde' in kept, f'en base : aucune des deux corrections n’est perdue (« {kept} »)'))
                _lost_answer_and_cut(owner_page, collab_page, segment, item, collaborator, verdicts)
                # L'envoi coupé exprès, et le refus qui le suit, sont des erreurs voulues de la page.
                verdicts.append(_console([e for e in errors_o if '409' not in e and 'ERR_FAILED' not in e]))
                verdicts.append(_console([e for e in errors_c if '409' not in e]))
            finally:
                nav_o.close()
                nav_c.close()
    finally:
        _drop_new_sessions(before)
        ObjectGrant.objects.filter(beneficiary=collaborator,
                                   object_id__in=[item.pk, owner_batch.pk]).delete()
        Notification.objects.filter(recipient__in=[owner, collaborator], created_at__gte=started,
                                    kind__in=['share_received', 'access_revoked']).delete()
        ReceivedEntry.objects.filter(recipient=collaborator, object_id=owner_batch.pk).delete()
        Transcript.objects.filter(pk=item.pk).delete()
        BatchTranscript.objects.filter(pk=owner_batch.pk).delete()
    return _bilan(verdicts)


def check_received_child_alone():
    """Une FILLE de lot partagée arrive SEULE (2026-10-07, constaté par Fabien : *« j'ai bien reçu
    tout le lot »*). (ok, detail)

    Propriétaire (compte DÉVELOPPEUR, describer) : un lot de DEUX cards, une seule partagée au
    public. Destinataire (compte de test) : la card partagée est dans sa file en card SEULE, la
    sœur privée n'y est pas, l'état du lot ne liste qu'elle. Propriétaire : « Mes partages » dit
    depuis quand la portée est posée.
    """
    import json as _json

    from playwright.sync_api import sync_playwright

    from wama.common.models import ObjectGrant, ReceivedEntry
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.services.sharing import partager
    from wama.describer.models import BatchDescription, BatchDescriptionItem, Description

    page_path = '/describer/'
    recipient_token, uid = _test_session_key('describer'), _test_account_id('describer')
    owner_token = _test_session_key('describer_01')
    owner = get_test_dev_user()
    if not (recipient_token and owner_token and uid and owner) or owner.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    batch = BatchDescription.objects.create(user=owner, total=2)
    shared = Description.objects.create(user=owner, filename='wama_temoin_fille_partagee.txt')
    sister = Description.objects.create(user=owner, filename='wama_temoin_soeur_privee.txt')
    for row, el in enumerate((shared, sister)):
        BatchDescriptionItem.objects.create(batch=batch, description=el, row_index=row)
    partager(owner, shared, 'public')
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, recipient_token)
            try:
                resp = page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, page_path)
                if refused_page:
                    return refused_page
                verdicts.append((page.locator(f".wama-card[data-id='{shared.pk}']").count() == 1,
                                 'la fille partagée est dans la file du destinataire'))
                verdicts.append((page.locator(f".wama-card[data-id='{sister.pk}']").count() == 0,
                                 'la sœur PRIVÉE n’y est pas'))
                verdicts.append((page.locator(f".batch-group[data-batch-id='{batch.pk}']").count() == 0,
                                 'elle arrive en card SEULE, pas dans le lot du propriétaire'))
                body = page.evaluate(
                    "(u) => fetch(u, {credentials: 'same-origin'}).then(r => r.text())",
                    f'/describer/batch/{batch.pk}/status/')
                try:
                    ids = [i['id'] for i in _json.loads(body).get('items', [])]
                except ValueError:
                    ids = None
                verdicts.append((ids == [shared.pk], f'l’état du lot ne liste qu’elle ({ids})'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, owner_token)
            try:
                page.goto(BASE_URL + '/common/shares/', wait_until='networkidle', timeout=60000)
                row = page.locator(f"[data-shared-entry='describer:lot:{batch.pk}']")
                verdicts.append((row.count() == 1 and 'depuis le' in row.inner_text(),
                                 '« Mes partages » : depuis quand la portée est posée'))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        ObjectGrant.objects.filter(object_id__in=[shared.pk, sister.pk, batch.pk],
                                   beneficiary__isnull=True,
                                   object_type__startswith='describer.').delete()
        ReceivedEntry.objects.filter(recipient_id=uid, object_id=batch.pk).delete()
        Description.objects.filter(pk__in=[shared.pk, sister.pk]).delete()
        BatchDescription.objects.filter(pk=batch.pk).delete()
    return _bilan(verdicts)


def check_notification_open_marks_read():
    """« Ouvrir » une notification la MARQUE LUE et mène à son élément (2026-10-07, remarque de
    Fabien). (ok, detail)

    Compte de test : une notification surgit en bas à droite ; « Ouvrir » mène à son lien, et elle
    est lue — la cloche ne la compte plus. Même chose depuis la page des notifications.

    2026-12-26 (rapport d'une tâche coupé partout) : un long texte est borné dans la fenêtre, qui dit où
    lire la suite, et ENTIER sur la page, dans une zone qui défile.
    """
    from playwright.sync_api import sync_playwright

    from wama.common.models import Notification
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.notifications import notify_in_app
    from django.contrib.auth import get_user_model

    token, uid = _test_session_key('describer'), _test_account_id('describer')
    if not (token and uid):
        raise SkipScenario('compte de test absent')
    user = get_user_model().objects.get(pk=uid)
    report = '\n'.join(f'ligne témoin {i}' for i in range(300)) + '\nfin du rapport témoin'
    notify_in_app([user], 'smoke_open', 'Témoin : ouvrir marque lu', body=report, url='/describer/')
    popup_note = Notification.objects.filter(recipient=user, kind='smoke_open').latest('pk')
    notify_in_app([user], 'smoke_open', 'Témoin : ouvrir depuis la page', url='/describer/')
    page_note = Notification.objects.filter(recipient=user, kind='smoke_open').latest('pk')
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                page.add_init_script(
                    f"localStorage.setItem('wama.notifications.lastSeen', '{popup_note.pk - 1}')")
                page.goto(BASE_URL + '/common/notifications/', wait_until='networkidle', timeout=60000)
                popup = page.locator(f'.wama-notif-popup[data-notification-id="{popup_note.pk}"]')
                popup.wait_for(timeout=15000)
                shown = popup.inner_text()
                verdicts.append(('page Notifications' in shown and 'fin du rapport témoin' not in shown,
                                 'un long texte est borné dans la fenêtre, qui dit où lire la suite'))
                box = page.evaluate("""() => { const b = [...document.querySelectorAll('.notif-body')]
                    .find(e => e.textContent.includes('fin du rapport témoin'));
                    return b && {high: b.clientHeight, whole: b.scrollHeight, room: innerHeight}; }""")
                verdicts.append((bool(box) and box['whole'] > box['high'] and box['high'] < box['room'],
                                 f'la page le porte entier, dans une zone qui défile ({box})'))
                popup.locator('a:has-text("Ouvrir")').click()
                page.wait_for_url('**/describer/**', timeout=20000)
                verdicts.append(('/describer/' in page.url, 'la fenêtre mène à l’élément'))
                page.goto(BASE_URL + '/common/notifications/', wait_until='networkidle', timeout=60000)
                # Le lien de la PAGE, pas celui de la fenêtre en bas à droite (la même notification
                # peut y surgir) : l'ancêtre `.wama-notif-popup` les distingue.
                page.locator(f'xpath=//a[@href="/common/notifications/{page_note.pk}/open/" and '
                             'not(ancestor::*[contains(@class, "wama-notif-popup")])]').click()
                page.wait_for_url('**/describer/**', timeout=20000)
                verdicts.append(('/describer/' in page.url, 'la page mène à l’élément'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        popup_note.refresh_from_db()
        page_note.refresh_from_db()
        verdicts.append((popup_note.read_at is not None, '« Ouvrir » (fenêtre) : marquée lue'))
        verdicts.append((page_note.read_at is not None, '« Ouvrir » (page) : marquée lue'))
    finally:
        _drop_new_sessions(before)
        Notification.objects.filter(recipient=user, kind='smoke_open').delete()
    return _bilan(verdicts)


def check_people_completion():
    """La COMPLÉTION des personnes dans « Partager… » (2026-10-07, demande de Fabien). (ok, detail)

    Compte DÉVELOPPEUR, describer : clic droit sur une card → « Partager… » ; dans « Avec une
    personne », l'identifiant d'une personne réelle la fait proposer ; un début
    d'adresse e-mail ne propose RIEN (décision de Fabien). Lecture seule : rien n'est partagé.
    """
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.accounts.permissions import TEST_ACCOUNT_PREFIX, ANONYMOUS_USERNAME
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.describer.models import BatchDescription, Description
    from wama.describer.views import _wrap_description_in_batch

    token = _test_session_key('describer_01')
    owner = get_test_dev_user()
    target = (get_user_model().objects.filter(is_active=True)
              .exclude(username__startswith=TEST_ACCOUNT_PREFIX)
              .exclude(username=ANONYMOUS_USERNAME).exclude(pk=getattr(owner, 'pk', None))
              .order_by('pk').first())
    if not (token and owner and target) or len(target.username) < 3:
        raise SkipScenario('compte développeur ou personne à chercher absents')
    item = Description.objects.create(user=owner, filename='wama_temoin_completion.txt')
    batch = _wrap_description_in_batch(item)
    card = f".wama-card[data-id='{item.pk}']"
    options_js = "() => Array.from(document.querySelectorAll('.wama-share-modal datalist option')).map(o => o.value)"
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                resp = page.goto(BASE_URL + '/describer/', wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, '/describer/')
                if refused_page:
                    return refused_page
                page.locator(card).first.click(button='right')
                page.locator('.wama-card-menu .wama-cm-item:has-text("Partager…")').first.click()
                field = '.wama-share-modal.show [data-person-input]'
                page.wait_for_selector(field, timeout=15000)
                verdicts.append((bool(page.get_attribute(field, 'list')), 'le champ porte une liste'))
                # L'identifiant ENTIER : trois lettres peuvent désigner plus de personnes que la
                # liste n'en montre (8), et le verdict dépendrait alors de l'annuaire.
                with page.expect_response(lambda r: '/common/api/people/?q=' in r.url
                                          and len(r.url.split('q=')[1]) >= 2, timeout=15000):
                    page.fill(field, target.username)
                page.wait_for_timeout(300)
                verdicts.append((target.username in page.evaluate(options_js),
                                 f'la saisie propose {target.username}'))
                page.fill(field, (target.email or 'x@y').split('@')[0] + '@')
                page.wait_for_timeout(600)
                verdicts.append((page.evaluate(options_js) == [],
                                 'un début d’adresse e-mail ne propose rien'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        Description.objects.filter(pk=item.pk).delete()
        BatchDescription.objects.filter(pk=batch.pk).delete()
    return _bilan(verdicts)


#: Le flux d'un tour servi PAR LA PAGE (aucun modèle, rien d'écrit) : le tour dit ce qu'il fait,
#: puis répond.
_CHAT_STREAM = ''.join('data: ' + json.dumps(event, ensure_ascii=False) + '\n\n' for event in (
    {'type': 'progress', 'text': 'Concile réuni : 3 avis demandés.'},
    {'type': 'progress', 'text': 'Avis 1/3 reçu (modèle témoin, 12 s).'},
    {'type': 'delta', 'text': 'Réponse témoin du flux'},
    {'type': 'done', 'result': {'success': True, 'response': 'Réponse témoin du flux\n\n| Mesure | Valeur |\n'
                                                             '|---|--:|\n| **témoin** | 12 |',
                                'tool_steps': []}}))

#: Le mot d'attente relevé à CHAQUE chose que le tour dit faire, tel que la page le montre.
JS_CHAT_PROGRESS_SPY = """() => {
    const root = document.querySelector('[data-wama-chat]');
    const chat = root && root._wamaChat;
    if (!chat || !chat.showProgress) return false;
    window.__said = [];
    const show = chat.showProgress;
    chat.showProgress = function (text) {
        show.call(chat, text);
        const word = document.querySelector('#ai-chat .wama-assistant-waiting .wama-assistant-wait-word');
        window.__said.push(word ? word.textContent : null);
    };
    return true;
}"""


def check_discussions_page(neutralize: bool = False):
    """La PAGE DES DISCUSSIONS de l'assistant, famille à auteur (2026-12-23, décision de Fabien :
    « Famille + page »). (ok, detail)

    Compte DÉVELOPPEUR : une discussion témoin est une tuile de la page ; le CLIC DROIT ouvre le menu
    COMMUN des cards de registre (`WamaCardMenu.mountRegistry`, monté par `data-wama-inspecte`), qui
    porte ses gestes de rangée — Renommer, Partager…, Supprimer ; « Lire » montre ses messages sans
    zone de saisie ; à l'accueil, le menu des discussions du chat mène à la page. Rien n'est modifié :
    la discussion témoin part à la fin.

    2026-12-25 (Fabien : « exporter une discussion complète », « explique mieux ce qu'il fait ») :
    le ⬇ de la tuile rend la discussion ENTIÈRE en fichier, la page de lecture l'offre aussi ; et à
    l'accueil, un tour dont le flux est servi par la page (aucun modèle) montre ce qu'il FAIT à la
    place du mot d'attente, puis sa réponse, sans ligne d'attente oubliée. `neutralize` : la brique
    du chat servie sans la lecture de ce que le tour dit faire, et l'export refusé — la
    contre-épreuve, qui doit échouer.
    """
    from playwright.sync_api import sync_playwright

    from wama.common.models import Conversation, ConversationTurn
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user

    token, owner = _test_session_key('describer_01'), get_test_dev_user()
    if not (token and owner):
        raise SkipScenario('compte développeur absent')
    row = Conversation.objects.create(user=owner, surface='web', thread_key='wama-smoke-discussions',
                                      title='Témoin des discussions')
    ConversationTurn.objects.create(conversation=row, role='user', content='question témoin')
    ConversationTurn.objects.create(conversation=row, role='assistant',
                                    content='réponse témoin\n\n| Relu | **En forme** |\n|---|---|\n| a | b |')
    ConversationTurn.objects.create(conversation=row, role='assistant', model='notification WAMA',
                                    content='\n\n'.join(f'ligne {i} du rapport témoin' for i in range(120)))
    tile = f".wama-cat-card[data-pk='{row.pk}']"
    menu_js = "() => [...document.querySelectorAll('.wama-card-menu .wama-cm-item')].map(b => b.textContent.trim())"
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                if neutralize:
                    def chat_script(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text().replace(
                            'self.showProgress(evt.text);', '').replace(
                            'opensTable(lines, i)) {', 'false) {').replace('this.bindSentKeys();', ''))
                    page.route('**/wama-assistant-chat.js*', chat_script)
                path = '/common/discussions/'
                resp = page.goto(BASE_URL + path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, path)
                if refused_page:
                    return refused_page
                verdicts.append((page.locator(tile).count() == 1, 'la discussion est une tuile de la page'))
                page.locator(f'{tile} h4').first.click(button='right')
                page.wait_for_selector('.wama-card-menu', timeout=5000)
                entries = page.evaluate(menu_js)
                verdicts.append((all(any(e.startswith(w) for e in entries)
                                     for w in ('Renommer', 'Partager', 'Supprimer')),
                                 f'clic droit : le menu commun porte ses gestes ({entries})'))
                _fermer_menus(page)
                page.locator(f'{tile} a:has-text("Lire")').first.click()
                page.wait_for_selector('[data-discussion-entries]', timeout=15000)
                said = page.locator('[data-discussion-entries]').inner_text()
                verdicts.append(('question témoin' in said and 'réponse témoin' in said
                                 and page.locator('[data-discussion-entries] textarea').count() == 0,
                                 'Lire : ses messages, sans zone de saisie'))
                cells = page.locator('[data-discussion-entries] table :is(th, td)').all_inner_texts()
                verdicts.append((cells == ['Relu', 'En forme', 'a', 'b'], f'Lire : la réponse est mise en forme ({cells})'))
                # Un canal renvoie à la FIN de la discussion (`gateway.core.bounded_end`, 2026-12-26).
                page.goto(BASE_URL + f'{path}{row.pk}/#end', wait_until='networkidle', timeout=60000)
                last = page.evaluate("""() => { const all = document.querySelectorAll('[data-entry]');
                    const r = all[all.length - 1].getBoundingClientRect();
                    const f = all[0].getBoundingClientRect();
                    return {bottom: Math.round(r.bottom), first: Math.round(f.top), room: innerHeight}; }""")
                verdicts.append((0 < last['bottom'] <= last['room'] + 40 and last['first'] < 0,
                                 f'« lire la suite » mène à la fin de la discussion ({last})'))
                # EXPORTER (2026-12-25) : la page de lecture l'offre, et le ⬇ de la tuile rend le
                # fichier — tous ses messages, dans le format choisi au menu.
                export = f'/common/discussions/{row.pk}/export/'
                # Les formats OFFERTS sont ceux DÉCLARÉS (`user_discussions.export_formats`), ni plus
                # ni moins — jamais un compte écrit ici : un format de plus au rendu commun se
                # voit. Par leurs VALEURS et non par le nombre de liens : le bouton principal
                # porte lui aussi `?format=<premier déclaré>` (`_download_button.html`).
                from wama.common.services.user_discussions import export_formats
                offered = sorted(set(page.evaluate(
                    """(prefix) => Array.from(document.querySelectorAll('#discussionRead a'))
                        .map(a => a.getAttribute('href') || '')
                        .filter(h => h.indexOf(prefix) === 0)
                        .map(h => new URLSearchParams(h.split('?')[1] || '').get('format'))""",
                    f'{export}?format=')))
                verdicts.append((offered == sorted(export_formats()),
                                 f'Lire : la discussion s’exporte ({len(offered)} formats : {offered})'))
                if neutralize:
                    page.route(f'**{export}**', lambda route: route.fulfill(status=404, body=''))
                page.goto(BASE_URL + path, wait_until='networkidle', timeout=60000)
                page.locator(f'{tile} .dropdown-toggle-split').first.click()
                taken = ''
                try:
                    with page.expect_download(timeout=20000) as download:
                        page.locator(f'{tile} .dropdown-menu a[href="{export}?format=md"]').first.click()
                    taken = Path(download.value.path()).read_text(encoding='utf-8')
                    name = download.value.suggested_filename
                except Exception as exc:
                    name = f'aucun fichier ({type(exc).__name__})'
                verdicts.append((name.endswith('.md') and '# Témoin des discussions' in taken
                                 and 'question témoin' in taken and 'réponse témoin' in taken,
                                 f'⬇ de la tuile : la discussion entière en fichier ({name})'))
                # L'accueil interroge le serveur en boucle : jamais « networkidle » — on attend le
                # menu du chat lui-même, comme les scénarios de l'accueil (`ui_smoke_layout`).
                page.goto(BASE_URL + '/', wait_until='domcontentloaded', timeout=60000)
                page.wait_for_selector('#ai-chat [data-thread-menu]', timeout=30000)
                page.locator('#ai-chat [data-thread-menu]').first.click()
                page.wait_for_selector('#ai-chat [data-thread-all]', timeout=15000)
                verdicts.append((page.get_attribute('#ai-chat [data-thread-all]', 'href') == path,
                                 'le menu du chat mène à la page'))
                # CE QUE LE TOUR FAIT (2026-12-25) : son flux, servi par la page, dit deux choses
                # avant de répondre — chacune remplace le mot d'attente, dans UNE ligne.
                _fermer_menus(page)
                page.route('**/api/ai-chat/stream/**', lambda route: route.fulfill(
                    content_type='text/event-stream', body=_CHAT_STREAM))
                spied = page.evaluate(JS_CHAT_PROGRESS_SPY)
                page.fill('#ai-chat textarea', 'question du flux témoin')
                page.locator('#ai-chat textarea').press('Enter')
                try:
                    page.wait_for_function(
                        "() => document.querySelector('#ai-chat').textContent.includes('Réponse témoin du flux')",
                        timeout=20000)
                except Exception:
                    pass
                said = page.evaluate('() => window.__said || []')
                left = page.locator('#ai-chat .wama-assistant-waiting').count()
                answered = 'Réponse témoin du flux' in page.locator('#ai-chat').inner_text()
                verdicts.append((bool(spied) and said == ['Concile réuni : 3 avis demandés.',
                                                         'Avis 1/3 reçu (modèle témoin, 12 s).'],
                                 f'le tour dit ce qu’il fait à la place du mot d’attente ({said})'))
                table = page.evaluate("""() => [...document.querySelectorAll(
                    '#ai-chat .wama-assistant-msg-assistant table :is(th, td)')].map(c => c.textContent)""")
                verdicts.append((table[-4:] == ['Mesure', 'Valeur', 'témoin', '12'],
                                 f'son tableau est mis en forme ({table[-4:]})'))
                verdicts.append((answered and left == 0,
                                 f'puis sa réponse, sans attente oubliée (réponse : {answered}, attentes : {left})'))
                verdicts.append(_console(errors))
                # LES MESSAGES ENVOYÉS (2026-12-26) : ↑ / ↓ dans la saisie, au clavier. Après le relevé
                # de la console : le geste coupe un envoi exprès.
                verdicts += _sent_messages_gestures(page, row)
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        Conversation.objects.filter(pk=row.pk).delete()
    return _bilan(verdicts)


def _sent_messages_gestures(page, row) -> list:
    """↑ rappelle le message envoyé, ↓ rend le brouillon ; un message parti dans une ERREUR se retrouve
    après rechargement de la page ; une autre discussion a les siens."""
    box, verdicts = page.locator('#ai-chat textarea'), []

    def press(key, expected):
        box.press(key)
        try:
            page.wait_for_function("t => document.querySelector('#ai-chat textarea').value === t",
                                   arg=expected, timeout=15000)
        except Exception:
            pass
        return box.input_value() == expected

    box.fill('question')
    verdicts.append((press('ArrowUp', 'question du flux témoin') and press('ArrowDown', 'question'),
                     f'↑ rappelle le message envoyé, ↓ rend le brouillon (« {box.input_value()} »)'))
    box.fill('ligne une\nligne deux')
    verdicts.append((press('ArrowUp', 'ligne une\nligne deux'), 'au milieu d’un texte, ↑ déplace le curseur'))
    # L'erreur : le serveur ne répond pas, la page est rechargée.
    page.unroute('**/api/ai-chat/stream/**')
    page.route('**/api/ai-chat/stream/**', lambda route: route.abort())
    box.fill('message parti dans une erreur')
    box.press('Enter')
    page.wait_for_selector('#ai-chat .wama-assistant-msg-error', timeout=15000)
    page.goto(BASE_URL + '/', wait_until='domcontentloaded', timeout=60000)
    page.wait_for_selector('#ai-chat [data-thread-menu]', timeout=30000)
    box.click()
    verdicts.append((press('ArrowUp', 'message parti dans une erreur'),
                     f'un message en erreur se rappelle après rechargement (« {box.input_value()} »)'))
    # Une autre discussion, montrée sans changer celle que le compte garde ouverte.
    page.evaluate("key => WamaAssistantChat.instances.find(c => c.full).takeThread({thread: key})", row.thread_key)
    box.fill('')
    verdicts.append((press('ArrowUp', 'question témoin'),
                     f'une autre discussion a ses propres messages (« {box.input_value()} »)'))
    return verdicts


def _until(ready, page, tries: int = 60):
    """Attend un fait relevé côté Python (une requête interceptée), en laissant vivre la page."""
    for _ in range(tries):
        if ready():
            return True
        page.wait_for_timeout(250)
    return False


def check_stem_mixer(page_hook=None):
    """Le mixeur des pistes séparées (Fabien, 2026-12-24) : une piste dont la card est DÉSACTIVÉE n'y est pas
    listée ; bouger un niveau et « Tout à 100 % » n'écrivent jamais le sien ; toutes désactivées, il le dit. Le morceau est
    COUPÉ (2026-12-31) : le mixage saute ce qui est masqué, et rien ne sort du volet. (ok, detail)"""
    from playwright.sync_api import sync_playwright

    from django.urls import reverse

    from wama.common.services import card_activity
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.media_paths import app_media_dir
    from wama.composer.models import ComposerGeneration
    from wama.composer.tasks import derive_stem_cards

    token, uid = _test_session_key('composer'), _test_account_id('composer')
    if not (token and uid):
        raise SkipScenario('compte de test absent')
    folder = f"{app_media_dir('composer', uid, 'input')}/wama_smoke_mixer_{uuid.uuid4().hex[:6]}"
    root = Path(settings.MEDIA_ROOT) / folder
    root.mkdir(parents=True)
    song = _temoin(root, 'song.wav', '.wav')
    stems = [(key, f"{folder}/{_temoin(root, key + '.wav', '.wav').name}") for key in ('vocals', 'drums', 'bass')]
    index = root / 'stems.json'
    # Le témoin dure 2 s ; sa partie du milieu est masquée, ses pistes n'en tiennent que le début et la fin.
    index.write_text(json.dumps({'kept': [[0, 0.5], [1.5, 2]],
                                 'stems': [{'stem': key, 'path': path} for key, path in stems]}), encoding='utf-8')
    gen = ComposerGeneration.objects.create(
        user_id=uid, prompt='Témoin mixeur', status='SUCCESS', separate_stems=True, stems_index=f'{folder}/{index.name}',
        melody_reference=f'{folder}/{song.name}', remix_levels={'drums': '0.4', 'bass': '0.5'})
    made, before, verdicts, uploaded, marks_file = [gen.pk], _session_keys(), [], [], None
    rows = "() => [...document.querySelectorAll('.wama-brick-mixer [data-track]')].map(e => e.dataset.track)"
    try:
        cards = {card.derived_role: card for card in derive_stem_cards(gen, stems)}
        made += [card.pk for card in cards.values()]
        card_activity.set_active(cards['drums'], False)
        marks_file, refused = _middle_masked(gen, f'{folder}/{song.name}')
        verdicts.append((not refused, f'la partie du milieu est masquée ({refused or "oui"})'))
        url = BASE_URL.rstrip('/') + reverse('common:surface', args=['composer', 'score', gen.pk])
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            if page_hook:
                page_hook(page)
            try:
                resp = page.goto(url, wait_until='load', timeout=60000)
                if not resp or resp.status != 200:
                    return False, f"la page d'édition rend HTTP {getattr(resp, 'status', None)}"
                page.wait_for_selector('.wama-brick-mixer [data-track]', state='attached', timeout=30000)
                listed = page.evaluate(rows)
                verdicts.append((sorted(listed) == ['bass', 'vocals'], f'la piste désactivée n’est pas listée ({listed})'))
                verdicts += _cut_mix_verdicts(page)
                sent = []
                page.on('request', lambda r: sent.append(r.post_data or '') if r.method == 'POST' and 'remix_levels' in
                        (r.post_data or '') else None)
                page.evaluate("""() => { const r = document.querySelector('[data-track="vocals"] [data-mixer="level"]');
                    r.value = '70'; r.dispatchEvent(new Event('input', {bubbles: true})); }""")
                _until(lambda: len(sent) >= 1, page)
                page.evaluate("() => document.querySelector('.wama-brick-mixer [data-mixer=\"reset\"]').click()")
                _until(lambda: len(sent) >= 2, page)
                page.wait_for_timeout(1500)                  # la réponse du second enregistrement
                verdicts.append((len(sent) >= 2, f'les deux gestes s’écrivent ({len(sent)})'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        gen.refresh_from_db()
        verdicts.append((gen.remix_levels == {'drums': '0.4'},
                         f'« Tout à 100 % » laisse le niveau de la piste désactivée ({gen.remix_levels})'))
        for card in cards.values():
            card_activity.set_active(card, False)
        with sync_playwright() as p:
            nav, page, _errors = _ouvrir(p, token)
            try:
                page.goto(url, wait_until='load', timeout=60000)
                page.wait_for_selector('.wama-brick-mixer p', state='attached', timeout=30000)
                said = page.locator('.wama-brick-mixer').first.text_content().strip()
                verdicts.append(('désactivées' in said, f'toutes désactivées, il le dit ({said[:70]!r})'))
            finally:
                nav.close()
        verdicts += _added_track_verdicts(token, gen, url, _temoin(root, 'mine.wav', '.wav'), made, uploaded)
    finally:
        _drop_new_sessions(before)
        from wama.common.utils.batch_common import batch_of
        lots = {(type(b), b.pk) for b in (batch_of(c) for c in ComposerGeneration.objects.filter(pk__in=made)) if b}
        ComposerGeneration.objects.filter(pk__in=made).delete()
        for model, pk in lots:
            model.objects.filter(pk=pk).delete()
        if marks_file:
            marks_file.unlink(missing_ok=True)
        for name in ('song.wav', 'vocals.wav', 'drums.wav', 'bass.wav', 'mine.wav', index.name):
            (root / name).unlink(missing_ok=True)
        root.rmdir()
        for path in uploaded:                       # ce que le geste a téléversé, par son chemin exact
            _forget_file(path)
    return _bilan(verdicts)


def _middle_masked(gen, song):
    """Le morceau témoin (2 s) reçoit trois parties, celle du milieu masquée par le geste de la card. `(fichier des
    marques, refus)`."""
    from wama import tool_api
    from wama.common.utils import media_marks
    structure = media_marks.producers()['structure'].derived
    structure.store(song, {'v': media_marks.STORED_VERSION, 'producer': 'structure', 'params': {}, 'marks': [
        {'start': start, 'end': end, 'label': label} for start, end, label in
        ((0.0, 0.5, 'début'), (0.5, 1.5, 'milieu'), (1.5, 2.0, 'fin'))]})
    port = next(place for place, rel in media_marks.card_media(gen) if rel == song)
    said = tool_api.edit_item_marks(gen.user, 'composer', gen.pk, f'{port}.structure', 'mask', mark=1)
    return Path(settings.MEDIA_ROOT) / structure.rel(song), said.get('error', '')


def _cut_mix_verdicts(page):
    """Le mixage choisi au transport : l'horloge dit le morceau SANS sa partie masquée, la lecture va jusqu'au bout ; rien ne sort
    du volet droit."""
    from wama.common.services.ui_smoke_layout import JS_PAST_ITS_HOST
    clock = "() => (document.querySelector('[data-transport=\"clock\"]') || {}).textContent || ''"
    pick = '[data-transport="source"]'
    page.wait_for_selector(f'{pick} option[value="live-mix"]', state='attached', timeout=20000)
    page.wait_for_timeout(800)
    whole = page.evaluate(clock)
    page.evaluate("([s, v]) => { const p = document.querySelector(s); p.value = v; p.dispatchEvent(new Event('change')); }",
                  [pick, 'live-mix'])
    _until(lambda: page.evaluate(clock).endswith('0:01'), page, tries=40)
    cut = page.evaluate(clock)
    past = page.evaluate(JS_PAST_ITS_HOST, '#wama-right-panel .right-panel-content, #wama-right-panel .grid-stack-item-content')
    return [(whole.endswith('0:02') and cut.endswith('0:01'), f'le mixage saute la partie masquée ({whole} → {cut})'),
            (not past, f'rien ne sort du volet ({past or "0"})')]


def _added_track_verdicts(token, gen, url, track_file, made, uploaded):
    """La piste AJOUTÉE (2026-12-31) : déposée dans l'onglet « Éléments d'entrée » de la card du morceau, elle devient une
    card posée sans recharger ; le mixeur la liste et son départ s'enregistre."""
    from playwright.sync_api import sync_playwright

    from wama.common.services import added_parts
    model, verdicts = type(gen), []

    def parts():
        return _in_plain_thread(lambda: [(one.pk, one.melody_reference.path) for one in model.objects.filter(
            derived_from=gen, derived_role__startswith='added:')])

    def start(pk):
        return _in_plain_thread(lambda: added_parts.start_of(model.objects.get(pk=pk)))
    with sync_playwright() as p:
        nav, page, errors = _ouvrir(p, token)
        try:
            page.goto(BASE_URL.rstrip('/') + '/composer/', wait_until='load', timeout=60000)
            tab = f'.wama-card[data-id="{gen.pk}"]:not(.is-batch) [data-card-tab="inputs"]'
            page.wait_for_selector(tab, state='attached', timeout=30000)
            page.evaluate("s => { window.__same = true; document.querySelector(s).click(); }", tab)
            pane = '[data-held-card] [data-port-pane="added_parts"]'
            page.wait_for_selector(pane, state='attached', timeout=30000)
            if page.locator('[data-held-card] [data-port-tab="added_parts"]').count():
                page.evaluate("() => document.querySelector('[data-held-card] [data-port-tab=\"added_parts\"]').click()")
            page.locator(f'{pane} input[type="file"]').first.set_input_files(str(track_file))
            page.wait_for_selector('[data-held-actions]:not([hidden]) [data-held-apply]', state='visible', timeout=15000)
            page.evaluate("() => document.querySelector('[data-held-actions]:not([hidden]) [data-held-apply]').click()")
            _until(lambda: len(parts()) == 1, page)
            born = parts()
            made += [pk for pk, _path in born]
            uploaded += [path for _pk, path in born]
            verdicts.append((len(born) == 1, f'la piste déposée devient une card ({len(born)})'))
            if not born:
                return verdicts
            pk = born[0][0]
            laid = f'.wama-card[data-id="{pk}"]'
            _until(lambda: page.locator(laid).count() > 0, page)
            verdicts.append((page.locator(laid).count() > 0 and page.evaluate('() => window.__same === true'),
                             'sa card est posée sans recharger la page'))
            page.goto(url, wait_until='load', timeout=60000)
            field = '[data-mixer-start="added:1"]'
            page.wait_for_selector(field, state='attached', timeout=30000)
            listed = page.evaluate("() => [...document.querySelectorAll('.wama-brick-mixer [data-track]')].map(e => e.dataset.track)")
            verdicts.append((listed == ['added:1'], f'le mixeur la liste ({listed})'))
            page.evaluate("""s => { const f = document.querySelector(s); f.value = '1.5';
                f.dispatchEvent(new Event('change', {bubbles: true})); }""", field)
            _until(lambda: start(pk) == 1.5, page)
            verdicts.append((start(pk) == 1.5, 'son départ s’enregistre'))
            verdicts.append(_console(errors))
        finally:
            nav.close()
    return verdicts


def check_dataset_replaced():
    """Redéposer un jeu de données du même nom (`WAMA_DATA_WORLD` D16, 2026-12-24) : la page MONTRE ce qui
    change avant de le remplacer ; refusé, le jeu reste tel quel ; accepté, il est remplacé. (ok, detail)"""
    from playwright.sync_api import sync_playwright

    from django.contrib.auth.models import User

    from wama.common.models import Manifest
    from wama.common.services import user_datasets
    from wama.common.services.nightly_tests import SkipScenario

    token, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (token and uid):
        raise SkipScenario('compte de test absent')
    manifest = {'key': 'wama-smoke-replaced', 'name': 'Témoin remplacé', 'world': 'data', 'body': {
        'source': {'type': 'share', 'ref': 'sources/x', 'license': 'mit'}, 'subjects': ['face']}}
    row = user_datasets.save(User.objects.get(pk=uid), manifest, replace=True)
    text = json.dumps({**manifest, 'body': {**manifest['body'], 'subjects': ['vehicle']}})
    before, verdicts, dialog = _session_keys(), [], '.wama-confirm.show'
    try:
        with sync_playwright() as p:
            nav = p.chromium.launch()
            try:
                ctx = nav.new_context(viewport={'width': 1500, 'height': 1000})
                ctx.add_cookies(_cookie(token))
                page, errors = ctx.new_page(), []          # sans `accept_dialogs` : la question est l'objet
                page.on('pageerror', lambda e: errors.append(f'PAGEERROR {e}'))
                page.goto(f'{BASE_URL}/common/datasets/', wait_until='load', timeout=60000)
                page.locator('#dsDeposit summary').click()
                page.fill('#dsNew textarea', text)
                page.locator('#dsNew button[type="submit"]').click()
                page.wait_for_selector(dialog, timeout=20000)
                said = page.locator(dialog).inner_text()
                verdicts.append(('face' in said and 'vehicle' in said, f'ce qui change est montré ({said[:120]!r})'))
                page.wait_for_timeout(400)
                page.locator(f'{dialog} [data-confirm-cancel]').click()
                page.wait_for_selector('.wama-confirm', state='detached', timeout=10000)
                page.reload(wait_until='load', timeout=60000)
                kept = page.locator(f'.wama-cat-card[data-id="{row.key}"]').get_attribute('data-f-sujet')
                verdicts.append((kept == 'Visages', f'annulé, le jeu est intact ({kept})'))
                page.locator('#dsDeposit summary').click()
                page.fill('#dsNew textarea', text)
                page.locator('#dsNew button[type="submit"]').click()
                page.wait_for_selector(dialog, timeout=20000)
                page.wait_for_timeout(400)
                with page.expect_navigation(wait_until='load', timeout=60000):
                    page.locator(f'{dialog} [data-confirm-ok]').click()
                verdicts.append(_console(errors))
            finally:
                nav.close()
        row.refresh_from_db()
        verdicts.append((row.body['subjects'] == ['vehicle'], 'accepté, il est remplacé'))
    finally:
        _drop_new_sessions(before)
        Manifest.objects.filter(manifest_kind='dataset', key=manifest['key'], owner_id=uid).delete()
    return _bilan(verdicts)


def _explorer_search_verdicts(page, binder, other, tag) -> list:
    """La section des Classeurs se replie par son titre et défile avec l'arbre ; la recherche du volet porte sur
    TOUTES les sections : un classeur, mots en désordre et sans accent, et un fichier d'un dossier que
    la page n'a pas lu (elle dit lequel). La recherche vidée rend tout."""
    out, box = [], page.locator('[data-wama-binders]')
    opened = "e => [e.open, getComputedStyle(e).overflowY, !!e.closest('[data-wama-panel-body]')]"
    title = box.locator('summary')
    was = box.evaluate(opened)
    title.click(position={'x': 60, 'y': 8})
    folded = box.evaluate(opened)
    title.click(position={'x': 60, 'y': 8})
    out.append((was == [True, 'visible', True] and not folded[0] and box.evaluate(opened)[0],
                f"la section des classeurs se replie par son titre et défile avec l'arbre ({was}, {folded})"))
    row = '[data-wama-binders] .wama-binder-name:has-text("{}")'.format
    unread = page.evaluate("""() => { const t = FileManager.tree.get_node('section_apps').children_d
        .map(id => FileManager.tree.get_node(id)).find(n => n.data && n.data.path && !n.state.loaded);
        return t ? t.data.path : ''; }""")
    if not unread:
        return out + [(False, "aucun dossier non lu à l'écran : la recherche au serveur n'est pas mesurée")]
    witness = Path(settings.MEDIA_ROOT) / unread / f'wama_smoke_seek_{tag}.txt'
    file = f'{ARBRE} .jstree-anchor:text-is("{witness.name}")'
    field, said = '#filemanager-tree-filter', '#filemanager-search-said'
    page.fill(field, f'{tag} {binder.split()[1]} temoin')
    out.append((_until(lambda: page.locator(row(binder)).is_visible() and not page.locator(row(other)).is_visible()
                       and not page.locator('[data-fm-section]:visible').count(), page),
                "chercher un classeur, mots en désordre et sans accent, ne laisse que lui"))
    try:
        witness.parent.mkdir(parents=True, exist_ok=True)
        witness.write_text('x')
        page.fill(field, witness.name.upper())
        try:
            page.wait_for_selector(file, timeout=20000)
        except Exception:
            pass
        out.append((page.locator(file).count() == 1 and page.locator(file).is_visible() and not box.is_visible(),
                    f"un fichier d'un dossier jamais ouvert ({unread}) se trouve "
                    f"({page.locator(file).count()} ; {page.locator(said).inner_text()!r})"))
    finally:
        witness.unlink(missing_ok=True)
    page.fill(field, f'zz{tag}zz')
    try:
        page.wait_for_function("sel => document.querySelector(sel).textContent.includes('Aucun nom')", arg=said, timeout=20000)
    except Exception:
        pass
    out.append(('Aucun nom' in page.locator(said).inner_text(), "sans réponse, le volet le dit"))
    # La traduction du mot tapé (posée ici, aucun modèle appelé) trouve ce que le mot ne trouve pas, et se dit.
    terms = '**/common/api/search-terms/'
    page.route(terms, lambda route: route.fulfill(status=200, content_type='application/json',
                                                  body=json.dumps({'also': [other]})))
    page.fill(field, f'unbekannt{tag}')
    out.append((_until(lambda: page.locator(row(other)).is_visible() and 'aussi :' in page.locator(said).inner_text(),
                       page), f"par la traduction du mot tapé ({page.locator(said).inner_text()!r})"))
    page.unroute(terms)
    page.fill(field, '')
    out.append((_until(lambda: page.locator(row(other)).is_visible()
                       and page.locator('[data-fm-section]:visible').count() >= 3
                       and not page.locator(said).inner_text(), page), 'la recherche vidée rend toutes les sections'))
    return out


def _binder_sharing_verdicts(p, page, box, recipient, recipient_token) -> list:
    """PARTAGER un classeur partage ce qu'il contient (étape 3, 2026-12-26) : « Partager… » de sa page, la
    fenêtre commune ; la page dit alors qui le voit ; la personne le trouve sous « Partagés avec moi », en lit le
    contenu, sans geste ; ce qu'on retire du classeur quitte aussi ce qu'elle voit."""
    verdicts, modal = [], '.wama-share-modal.show'
    page.goto(f'{BASE_URL}/common/binders/{box.pk}/', wait_until='load', timeout=60000)
    page.locator('[data-binder-act="share"]').click()
    page.wait_for_selector(f'{modal} [data-person-input]', timeout=15000)
    page.fill(f'{modal} [data-person-input]', recipient.username)
    page.click(f'{modal} [data-person-add]')
    page.wait_for_selector(f'{modal} [data-person-row]', timeout=15000)
    page.locator(f'{modal} [data-bs-dismiss="modal"]').first.click()
    page.wait_for_selector('[data-binder-shared]', timeout=20000)         # la page se relit à la fermeture
    said = page.locator('[data-binder-shared]').inner_text()
    verdicts.append(('1 personne' in said, f'le classeur partagé dit qui le voit ({said.strip()[:60]!r})'))
    # L'arbre se lit après la page, par sa propre requête : on l'attend.
    marked = page.locator(f'[data-wama-binders] .wama-binder-name:has-text("{box.name}") .wama-binder-shared')
    verdicts.append((_until(lambda: marked.count() == 1, page), "l'arbre le marque partagé"))

    def read_by_recipient():
        nav, theirs, errors = _ouvrir(p, recipient_token)
        try:
            theirs.goto(f'{BASE_URL}/common/binders/', wait_until='load', timeout=60000)
            listed = theirs.locator(f'[data-binder-received].wama-cat-card:has-text("{box.name}")').count()
            theirs.goto(f'{BASE_URL}/common/binders/{box.pk}/', wait_until='load', timeout=60000)
            return (listed, theirs.locator('#bdPage [data-element]').count(),
                    theirs.locator('#bdPage [data-binder-act]').count(), _console(errors))
        finally:
            nav.close()
    listed, elements, gestures, console = read_by_recipient()
    verdicts.append(((listed, elements, gestures) == (1, 1, 0),
                     f'la personne le trouve, en lit la card, sans geste ({listed}, {elements}, {gestures})'))
    verdicts.append(console)
    page.locator('[data-binder-act="unfile"]').first.click()
    page.wait_for_selector('text=Ce classeur est vide', timeout=20000)
    verdicts.append((read_by_recipient()[1] == 0, 'retirée du classeur, la card quitte ce que la personne voit'))
    return verdicts


def _binder_launch_verdicts(page, binder, job, sent) -> list:
    """« Tout lancer » depuis la page du classeur `binder`, qui porte une card réussie et `job`, en attente : le
    menu dit combien chaque périmètre lancerait ; refaire une card réussie est DEMANDÉ par le serveur (seul l'envoi
    validé est retenu avant lui, `sent` le reçoit) ; le clic principal part pour de vrai."""
    out, line = [], '.wama-card-menu .wama-cm-item:has-text("{}")'.format
    page.goto(f'{BASE_URL}/common/binders/{binder.pk}/', wait_until='load', timeout=60000)
    page.locator('[data-binder-act="launch"]').click()
    page.wait_for_selector(line('Tout lancer ('), timeout=15000)
    said = page.locator('.wama-card-menu').last.inner_text()
    out.append(('Tout lancer (1)' in said and 'Tout relancer (2)' in said and page.locator(line('Échecs (0)')).is_disabled(),
                f'« Tout lancer » dit ce que chaque périmètre lancerait ({said!r})'))

    def held(route):
        if 'agreed' not in (route.request.post_data or ''):
            return route.continue_()
        sent.append(route.request.post_data or '')
        route.fulfill(status=400, content_type='application/json', body='{"error": "retenu par le test"}')
    page.route('**/api/binders/*/launch/', held)
    page.evaluate("() => { window.__wamaConfirmSeen = []; }")
    page.locator(line('Tout relancer (2)')).click()
    _until(lambda: sent, page)
    asked = page.evaluate("() => ((window.__wamaConfirmSeen || [])[0] || {}).text || ''")
    out.append(('1 card déjà réussie' in asked and sent and json.loads(sent[0]) == {'scope': 'all', 'agreed': True},
                f'refaire une card réussie se demande ({asked!r}, {sent})'))
    page.unroute_all()
    page.locator('[data-binder-act="launch"]').click()
    with page.expect_response(lambda r: r.request.method == 'POST' and '/launch/' in r.url, timeout=30000) as answer:
        page.locator(line('Tout lancer (1)')).click()
    done = answer.value.json()
    out.append((done.get('count') == 1, f"« Tout lancer » lance la card en attente, dans sa file ({done})"))
    return out


def check_binders():
    """Les CLASSEURS (`WAMA_COLLABORATION §4.9`, 2026-12-24). (ok, detail)

    Sur une file à deux cards : « Classer dans… » pose la pastille ; un clic sur l'arbre du volet gauche
    filtre la file et DIT ce qu'il masque ; « Tout afficher » le lève ; une card glissée sur un classeur y
    entre. Partagé à une personne, le classeur lui montre ce qu'il contient (`_binder_sharing_verdicts`). Sur la
    page du classeur : « Type… » en fait un projet neuf, sa fiche nomme son membre ; « Retirer » laisse la card
    dans sa file. Un troisième classeur se lance (`_binder_launch_verdicts`) : sa card en attente est convertie
    pour de vrai. Classeurs, projet et cards témoins partent à la fin.
    """
    from playwright.sync_api import sync_playwright

    from django.contrib.auth.models import User

    from django.db.models import Q

    from wama.common.models import Binder, Manifest, Notification, ObjectGrant, Project
    from wama.common.services import binders
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.converter.models import ConversionJob

    token, uid = _test_session_key('converter'), _test_account_id('converter')
    if not (token and uid):
        raise SkipScenario('compte de test absent')
    recipient, recipient_token = get_test_dev_user(), _test_session_key('describer_01')
    if not (recipient and recipient_token) or recipient.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    user = User.objects.get(pk=uid)
    made = [_sortie_converter(user.pk, f'wama_smoke_binder_{i}.png') for i in (1, 2)]
    first, second = (job for job, _file in made)
    # Un nom PAR PASSAGE : un passage tué avant son nettoyage laisse ses classeurs, et le suivant classait
    # sa card dans l'ancien « Témoin A » — la page du neuf restait vide (vécu le 2026-12-24).
    # En chiffres : un « a » tiré dans l'étiquette faisait répondre « Témoin B » à la recherche de « A » (2026-12-26).
    tag = str(uuid.uuid4().int)[:6]
    name_a, name_b = f'Témoin A {tag}', f'Témoin B {tag}'
    boxes = [binders.create(user, name) for name in (name_a, name_b, f'Témoin C {tag}')]
    # La card que le classeur C lance : une vraie image, convertie par le worker.
    from wama.common.utils.media_paths import app_media_dir
    home = f"{app_media_dir('converter', user.pk, 'input')}"
    (Path(settings.MEDIA_ROOT) / home).mkdir(parents=True, exist_ok=True)
    source = _temoin(Path(settings.MEDIA_ROOT) / home, f'wama_smoke_binder_launch_{tag}.png', '.png')
    waiting = ConversionJob.objects.create(user=user, input_filename=source.name, media_type='image',
                                           output_format='webp', status='PENDING')
    waiting.input_file.name = f'{home}/{source.name}'
    waiting.save(update_fields=['input_file'])
    binders.file(user, boxes[2].pk, [('converter', 'element', str(j.pk)) for j in (first, waiting)])
    before, verdicts = _session_keys(), []
    card = "#converterQueue .wama-card[data-id='{}']:not(.is-batch)".format
    row = '[data-wama-binders] .wama-binder-name:has-text("{}")'.format
    chip = '.wama-binder-chip:has-text("{}")'.format
    item = '.wama-card-menu .wama-cm-item:has-text("{}")'.format
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token)
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='load', timeout=60000)
                refused_page = _exiger_la_page(page, resp, PAGE)
                if refused_page:
                    return refused_page
                page.wait_for_selector(row(name_a), timeout=15000)
                page.wait_for_function(TEMP_READY, timeout=30000)
                verdicts += _explorer_search_verdicts(page, name_a, name_b, tag)
                page.evaluate("""ids => ids.forEach(id => {
                    let e = document.querySelector(`#converterQueue .wama-card[data-id='${id}']`);
                    while (e && e.id !== 'converterQueue') { if (e.classList.contains('collapse')) e.classList.add('show'); e = e.parentElement; }
                })""", [first.pk, second.pk])
                page.locator(card(first.pk)).first.click(button='right', position={'x': 30, 'y': 12})
                page.locator(item('Classer dans')).first.click()
                _attendre_sous(page)
                page.locator(f'.wama-cm-sous .wama-cm-item:has-text("{name_a}")').first.click()
                page.wait_for_selector(f"{card(first.pk)} {chip(name_a)}", timeout=10000)
                verdicts.append((page.locator(f"{card(second.pk)} {chip(name_a)}").count() == 0,
                                 'classer pose la pastille sur la seule card classée'))
                page.locator(row(name_a)).first.click()
                page.wait_for_selector('.wama-binder-banner', timeout=10000)
                said = page.locator('.wama-binder-banner').inner_text()
                verdicts.append((page.locator(card(first.pk)).first.is_visible()
                                 and not page.locator(card(second.pk)).first.is_visible()
                                 and 'masquée' in said, f'le filtre masque et le dit ({said})'))
                # « Effacer la file » n'efface que ce que le classeur montre (Fabien, 2026-12-24). Joué SANS
                # atteindre le serveur : la file du compte de test porte d'autres cards que les témoins.
                sent = []

                def held(route):
                    sent.append(route.request.post_data or '')
                    route.fulfill(status=200, content_type='application/json', body='{"error": "retenu par le test"}')
                page.route(lambda url: '/clear' in url and 'converter' in url, held)
                page.evaluate("() => { window.__wamaConfirmSeen = []; }")
                page.locator('[data-queue-clear-url]:not([data-queue-scope])').first.click()
                page.wait_for_function("() => (window.__wamaConfirmSeen || []).length", timeout=15000)
                asked = page.evaluate("() => window.__wamaConfirmSeen[0].text")
                _until(lambda: sent, page)
                shown = json.loads(sent[0] or '{}').get('shown') if sent else None
                verdicts.append((shown == [str(first.pk)] and name_a in asked,
                                 f'« Effacer la file » ne vise que la card montrée ({shown}) et le dit'))
                page.unroute_all()
                page.locator('.wama-binder-banner button').click()
                page.wait_for_selector('.wama-binder-banner', state='detached', timeout=10000)
                verdicts.append((page.locator(card(second.pk)).first.is_visible(), '« Tout afficher » la rend'))
                page.drag_and_drop(card(second.pk), row(name_b), source_position={'x': 30, 'y': 12})
                page.wait_for_selector(f"{card(second.pk)} {chip(name_b)}", timeout=10000)
                verdicts.append((True, "glissée sur un classeur de l'arbre, la card y entre"))
                verdicts += _binder_sharing_verdicts(p, page, boxes[1], recipient, recipient_token)
                # Glisser dans un classeur PARTAGÉ dit AVANT qui le verra (Fabien ; relecture du 2026-12-26).
                page.goto(BASE_URL + PAGE, wait_until='load', timeout=60000)
                page.wait_for_selector(row(name_b), timeout=15000)
                page.evaluate("() => { window.__wamaConfirmSeen = []; }")
                page.locator(card(second.pk)).first.scroll_into_view_if_needed()
                page.drag_and_drop(card(second.pk), row(name_b), source_position={'x': 30, 'y': 12})
                page.wait_for_selector(f"{card(second.pk)} {chip(name_b)}", timeout=15000)
                asked = page.evaluate("() => ((window.__wamaConfirmSeen || [])[0] || {}).text || ''")
                verdicts.append((name_b in asked and '1 personne' in asked,
                                 f'glisser dans un classeur partagé demande en disant qui voit ({asked[:90]!r})'))
                # …et par le MENU, qui classait sans rien demander jusqu'au 2026-12-26.
                page.evaluate("() => { window.__wamaConfirmSeen = []; }")
                page.locator(card(first.pk)).first.click(button='right', position={'x': 30, 'y': 12})
                page.locator(item('Classer dans')).first.click()
                _attendre_sous(page)
                page.locator(f'.wama-cm-sous .wama-cm-item:has-text("{name_b}")').first.click()
                page.wait_for_selector(f"{card(first.pk)} {chip(name_b)}", timeout=15000)
                asked = page.evaluate("() => ((window.__wamaConfirmSeen || [])[0] || {}).text || ''")
                verdicts.append(('sur le point de partager' in asked and '1 personne' in asked,
                                 f'« Classer dans… » le demande aussi ({asked[:90]!r})'))
                page.goto(f'{BASE_URL}/common/binders/{boxes[0].pk}/', wait_until='load', timeout=60000)
                page.locator('[data-binder-act="kind"]').click()
                page.locator(item('Projet')).first.click()
                page.locator('.wama-cm-sous .wama-cm-item:has-text("Nouveau projet")').first.click()
                # Le nom proposé est celui du classeur ; `accept_dialogs` valide la boîte.
                page.wait_for_selector('[data-binder-sheet]', timeout=20000)
                sheet = page.locator('[data-binder-sheet]').inner_text()
                verdicts.append((name_a in sheet and 'responsable' in sheet.lower(),
                                 f'« Type… » crée le projet, sa fiche nomme son membre ({sheet[:90]!r})'))
                page.locator('[data-binder-act="unfile"]').first.click()
                page.wait_for_selector('text=Ce classeur est vide', timeout=20000)
                verdicts += _binder_launch_verdicts(page, boxes[2], waiting, [])
                # Le refus joué ci-dessus (400) et la question du serveur (409) ont leur ligne à la console : voulus.
                verdicts.append(_console([e for e in errors if not any(code in str(e) for code in ('400 (', '409 ('))]))
            finally:
                nav.close()
        verdicts.append((ConversionJob.objects.filter(pk=first.pk).exists(),
                         'retirée du classeur, la card reste dans sa file'))
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            waiting.refresh_from_db()
            if waiting.status in ('SUCCESS', 'FAILURE'):
                break
            time.sleep(1)
        verdicts.append((waiting.status == 'SUCCESS' and bool(waiting.output_file),
                         f'la card lancée depuis le classeur est convertie ({waiting.status}, {waiting.error_message!r})'))
    finally:
        _drop_new_sessions(before)
        pks = [b.pk for b in boxes]
        ObjectGrant.objects.filter(Q(through_binder__in=pks)
                                   | Q(object_type=Binder._meta.label, object_id__in=pks)).delete()
        Notification.objects.filter(app='common', object_type='Binder', object_id__in=[str(pk) for pk in pks]).delete()
        Notification.objects.filter(recipient=recipient, kind='access_revoked', body__contains=name_b).delete()
        Binder.objects.filter(pk__in=pks).delete()
        born = Project.objects.filter(owner=user, name=name_a)
        Manifest.objects.filter(manifest_kind='project', key__in=list(born.values_list('code', flat=True))).delete()
        born.delete()
        binders.set_filter(user, None, surface='converter')
        waiting = ConversionJob.objects.filter(pk=waiting.pk).first() or waiting
        result = Path(settings.MEDIA_ROOT) / waiting.output_file.name if waiting.output_file else None
        ConversionJob.objects.filter(pk__in=[first.pk, second.pk, waiting.pk]).delete()
        for output in [output for _job, output in made] + [source] + ([result] if result else []):
            output.unlink(missing_ok=True)
    return _bilan(verdicts)


#: L'ajout `key` est-il OUVERT ? Une boîte ou une fenêtre visible, ou son formulaire à l'écran, le curseur dedans.
_ADDITION_OPEN_JS = """key => {
    const shown = [...document.querySelectorAll('.modal.show, .wama-confirm.show')].some(m => m.offsetHeight);
    const form = document.querySelector(`[data-addition-form="${key}"]`), r = form && form.getBoundingClientRect();
    return !location.hash && (shown || (!!form && !form.matches('.modal') && r.height > 0 && r.top < innerHeight && r.bottom > 0
        && form.contains(document.activeElement))); }"""


def _project_member_verdicts(page, person, name) -> list:
    """La page d'un classeur PROJET : on y ajoute quelqu'un après avoir lu ce que cela lui ouvre, on change son rôle, on
    le retire ; annuler n'ajoute personne (2026-12-29)."""
    from wama.common.models import ProjectMembership
    out, row = [], f'[data-project-members] [data-member="{person.username}"]'
    held = lambda: _in_thread(lambda: list(ProjectMembership.objects.filter(             # noqa: E731
        project__name=name, user=person).values_list('role', flat=True)))
    box = page.locator('.wama-confirm.show')

    def propose():
        page.fill('[data-member-add] [name="person"]', person.username)
        page.click('[data-member-add] button[type="submit"]')
        box.wait_for(state='visible', timeout=10000)
        return box.inner_text()
    said = propose()
    box.locator('[data-confirm-cancel]').click()
    box.wait_for(state='detached', timeout=5000)
    out.append((name in said and 'verra tout ce qui est partagé' in said and held() == [],
                f"ajouter un membre dit d'abord ce qu'il verra ; annuler n'ajoute personne ({said[:80]!r})"))
    propose()
    with page.expect_navigation(wait_until='load', timeout=30000):      # la page se relit après chaque geste
        box.locator('[data-confirm-ok]').click()
    page.wait_for_selector(row, timeout=20000)
    out.append((held() == ['member'], f'accepté, il est membre ({held()})'))
    with page.expect_navigation(wait_until='load', timeout=30000):
        page.select_option(f'{row} [data-member-role]', 'viewer')
    out.append((held() == ['viewer'], f'son rôle se change sur sa ligne ({held()})'))
    page.click(f'{row} [data-member-remove]')
    box.wait_for(state='visible', timeout=10000)
    said = box.inner_text()
    with page.expect_navigation(wait_until='load', timeout=30000):
        box.locator('[data-confirm-ok]').click()
    out.append((held() == [] and not page.locator(row).count() and 'ne verra plus' in said, f'retiré, après avoir lu ce qui se referme ({said[:80]!r})'))
    return out


def _project_rename_verdicts(page, person, name) -> list:
    """La fiche d'un projet : « Modifier le projet… » ouvre son nom et sa description, enregistrer le renomme pour tous, et
    l'historique dit qui a fait quoi, dans l'ordre (2026-12-29)."""
    from wama.common.models import Project
    form, button, renamed = page.locator('[data-project-form]'), page.locator('[data-project-edit]'), f'{name} bis'
    held = lambda: _in_thread(lambda: list(Project.objects.filter(             # noqa: E731
        name__startswith=name).values_list('name', 'description')))
    folded = not form.is_visible()
    button.click()
    out = [(folded and form.is_visible() and page.evaluate("() => document.activeElement.name") == 'name',
            '« Modifier le projet… » ouvre son formulaire, le curseur au nom')]
    form.locator('[name="name"]').fill(renamed)
    button.click()
    out.append((not form.is_visible() and form.locator('[name="name"]').input_value() == name and held() == [(name, '')],
                'le refermer ne change rien et oublie la saisie'))
    button.click()
    form.locator('[name="name"]').fill(renamed)
    form.locator('[name="description"]').fill('Première ligne\nSeconde ligne')
    with page.expect_request('**/api/projects/update/') as sent, page.expect_navigation(wait_until='load', timeout=30000):
        form.locator('button[type="submit"]').click()
    out.append((sorted(json.loads(sent.value.post_data)) == ['description', 'name', 'project'], 'les deux champs changés partent'))
    button.click()
    form.locator('[name="description"]').fill('Une ligne')
    with page.expect_request('**/api/projects/update/') as sent, page.expect_navigation(wait_until='load', timeout=30000):
        form.locator('button[type="submit"]').click()
    out.append((sorted(json.loads(sent.value.post_data)) == ['description', 'project'],
                f"seul le champ changé part : le nom qu'un autre vient d'écrire n'est pas défait ({sent.value.post_data[:80]})"))
    shown = page.locator('[data-binder-sheet] h3').inner_text()
    out.append((held() == [(renamed, 'Une ligne')] and renamed in shown and renamed in page.locator('h2').first.inner_text(),
                f'enregistré, le projet et son classeur portent le nouveau nom ({held()}, {shown[:60]!r})'))
    log = page.locator('[data-project-history]')
    closed = not log.locator('li').first.is_visible()
    log.locator('summary').click()
    lines, who = log.locator('li').all_inner_texts(), person.get_full_name() or person.username
    order = [next((i for i, line in enumerate(lines) if part in line), -1) for part in (
        'a changé la description', 'a changé la description', f'« {name} » → « {renamed} »', f'a retiré {who}', f'a changé le rôle de {who}', f'a ajouté {who}', 'a créé le projet')]
    out.append((closed and order == [0, 0, 2, 3, 4, 5, 6], f"l'historique dit chaque geste, du plus récent au plus ancien ({order}, {lines[:2]})"))
    return out


def _project_transfer_verdicts(page, user, person, name, errors) -> list:
    """« Transférer la propriété… » : proposée à un membre après avoir lu ce que cela donne ; annuler, ou la retirer, ne
    change rien ; la personne accepte sur la page de la demande et en est propriétaire. Puis un ADMINISTRATEUR ouvre la
    fiche depuis « Projets » : son geste s'y écrit et se dit au propriétaire (2026-12-29)."""
    from wama.accounts.permissions import set_account_tier
    from wama.common.models import Notification, ObjectGrant, Project
    from wama.common.services import projects
    from wama.common.services.nightly_tests import SkipScenario

    from .ui_smoke import open_session
    from .ui_smoke_accounts import _admin_session
    out, box, sheet = [], page.locator('.wama-confirm.show'), page.url
    project = _in_thread(lambda: Project.objects.get(name__startswith=name, owner=user))
    offers = lambda: _in_thread(lambda: list(ObjectGrant.objects.filter(                 # noqa: E731
        object_type='common.Project', object_id=project.pk).order_by('pk').values_list('pk', 'state')))
    owner = lambda: _in_thread(lambda: Project.objects.get(pk=project.pk).owner_id)      # noqa: E731
    _in_thread(lambda: projects.set_member(user, project.code, person.username, agreed=True))
    page.goto(sheet, wait_until='load', timeout=60000)

    def propose():
        if not page.locator('[data-project-transfer]').is_visible():
            page.click('[data-project-cede]')
        page.select_option('[data-project-transfer] [name="person"]', person.username)
        page.click('[data-project-transfer] button[type="submit"]')
        box.wait_for(state='visible', timeout=10000)
        return box.inner_text()

    def reloads(selector):
        with page.expect_navigation(wait_until='load', timeout=30000):
            page.click(selector)
    # Une réponse donnée pendant que la boîte apparaît est prise : Bootstrap l'ignorait, et la boîte restait ouverte.
    quick = page.evaluate("""async () => { const out = [];
        for (const keys of [['cancel'], ['ok'], ['ok', 'cancel'], ['cancel', 'ok']]) {
            const answer = WamaApp.ask({ text: 'Témoin' }), box = [...document.querySelectorAll('.wama-confirm')].pop();
            keys.forEach(k => box.querySelector(`[data-confirm-${k}]`).click());
            out.push(await Promise.race([answer.then(a => a.ok), new Promise(r => setTimeout(() => r('ouverte'), 8000))]));
            if (out[out.length - 1] === 'ouverte') { bootstrap.Modal.getInstance(box).hide(); await answer; }
        } return out; }""")
    out.append((quick == [False, True, False, False], f'une réponse rapide à une confirmation est prise ({quick})'))
    folded = not page.locator('[data-project-transfer]').is_visible()
    said = propose()
    box.locator('[data-confirm-cancel]').click()
    box.wait_for(state='detached', timeout=5000)
    out.append((folded and 'en resterez responsable' in said and offers() == [],
                f"transférer dit d'abord ce que cela donne ; annuler ne propose rien ({said[:90]!r})"))
    propose()
    reloads('.wama-confirm.show [data-confirm-ok]')
    waiting = page.locator('[data-project-offer]').inner_text()
    out.append(([s for _pk, s in offers()] == ['offered'] and owner() == user.pk and not page.locator('[data-project-cede]').count(),
                f'proposée, la fiche le dit et rien ne change encore ({waiting[:80]!r})'))
    reloads('[data-project-offer-cancel]')
    out.append(([s for _pk, s in offers()] == ['revoked'] and page.locator('[data-project-cede]').count() == 1, 'retirée, elle se repropose'))
    propose()
    reloads('.wama-confirm.show [data-confirm-ok]')
    granted = _in_thread(_admin_session)
    if granted is None:
        raise SkipScenario('compte de test administrateur absent')
    boss, previous_tier, session = granted
    theirs = _in_thread(lambda: open_session(person))
    try:
        for key, act in ((theirs.session_key, 'answer'), (session.session_key, 'unblock')):
            context = page.context.browser.new_context(viewport={'width': 1500, 'height': 1000})
            context.add_cookies(_cookie(key))
            other = context.new_page()
            other.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
            other.on('pageerror', lambda e: errors.append(f'PAGEERROR {e}'))
            if act == 'answer':
                other.goto(f'{BASE_URL}/common/requests/{offers()[-1][0]}/', wait_until='load', timeout=60000)
                told = other.locator('dl').first.inner_text()
                other.click('[data-request-answer="1"]')
                out.append((_until(lambda: owner() == person.pk, other) and 'vous en répondez' in told,
                            'la personne accepte sur la page de la demande : le projet est à elle'))
            else:
                other.goto(f'{BASE_URL}/common/projects/', wait_until='load', timeout=60000)
                other.locator(f'.wama-cat-card:has-text("{name}") a').click()
                other.wait_for_selector('[data-project-as-admin]', timeout=30000)
                with other.expect_navigation(wait_until='load', timeout=30000):
                    other.select_option(f'[data-project-members] [data-member="{user.username}"] [data-member-role]', 'viewer')
                role = _in_thread(lambda: project.memberships.get(user=user).role)
                heard = _in_thread(lambda: Notification.objects.filter(recipient=person, title__contains=name,
                                                                       title__startswith='Un administrateur').count())
                other.locator('[data-project-history] summary').click()
                first = other.locator('[data-project-history] li').first.inner_text()
                out.append((role == 'viewer' and heard == 1 and 'Administration' in first and not other.locator('[data-project-form]').count(),
                            f"un administrateur ouvre la fiche et change un rôle : écrit, et dit au propriétaire ({role}, {heard}, {first[:90]!r})"))
            context.close()
    finally:
        def give_back():
            set_account_tier(boss, previous_tier)
            session.delete()
            theirs.delete()
        _in_thread(give_back)
    page.goto(sheet, wait_until='load', timeout=60000)
    out.append((not page.locator('[data-project-cede], [data-project-form]').count() and person.username in page.locator('[data-binder-sheet] dl').inner_text(),
                "l'ancien propriétaire n'a plus ces gestes, la fiche dit le nouveau"))
    return out


def _in_thread(read):
    from .ui_smoke_surfaces import _in_plain_thread
    return _in_plain_thread(read)


#: What brings a file over the folded addition of a list page : the computer (`dragenter`), WAMA's explorer (vakata).
_FOLDED_ADDITION_JS = """() => {
    const box = document.querySelector('details[data-wama-brick="catalog_addition"]'), out = {};
    const fold = () => { box.open = false; return box.getBoundingClientRect(); };
    const enter = data => { fold(); box.querySelector('summary').dispatchEvent(new DragEvent('dragenter', {bubbles: true, dataTransfer: data}));
        return box.open; };
    const text = new DataTransfer(), file = new DataTransfer();
    text.setData('text/plain', 'x'); file.items.add(new File(['x'], 'x.txt'));
    out.text = enter(text); out.computer = enter(file);
    const at = fold();
    window._fileManagerDragData = {files: []};
    jQuery(document).triggerHandler('dnd_move.vakata', [{event: {pageX: at.left + 20, pageY: at.top + at.height / 2}}]);
    window._fileManagerDragData = null;
    out.explorer = box.open;
    return out; }"""


def _refused_recall_verdict(page):
    """« Mon RAG » : un niveau que le serveur refuse revient à ce qui est gardé ; la réponse est posée par le test."""
    boxes = page.locator('#ragRecall [name="niveaux_rappel"]')
    read = lambda: boxes.evaluate_all('all => all.map(b => b.checked)')                      # noqa: E731
    before, sent = read(), []

    def refuse(route):
        sent.append(route.request.method)
        route.fulfill(status=200, content_type='application/json', body='{"error": "refus témoin"}')
    page.route('**/common/api/rag/preference/**', refuse)
    try:
        # Deux cases d'affilée (la seconde part après la première), lues dans le même tour : la réponse n'a pas pu passer.
        clicked = boxes.evaluate_all('all => { all.slice(0, 2).forEach(b => b.click()); return all.map(b => b.checked); }')
        _until(lambda: len(sent) == 2 and read() == before, page)
        after, turned = read(), [not b for b in before[:2]] + before[2:]
        return (clicked == turned and sent == ['POST', 'POST'] and after == before,
                f'une case refusée par le serveur revient ({before} → {clicked} → {after} ; envois : {sent})')
    finally:
        page.unroute('**/common/api/rag/preference/**', refuse)


def check_additions():
    """Les « + » de WAMA (2026-12-29, `common/additions.py`). (ok, detail) — rien n'y est nommé : le menu de l'en-tête offre
    ce que ce compte peut ajouter, groupé ; chaque ajout s'OUVRE à son adresse ; depuis une page qui ne l'a pas, sa ligne y
    mène. Puis un projet naît du « + » de « Mes classeurs », et reçoit un membre (`_project_member_verdicts`)."""
    from playwright.sync_api import sync_playwright

    from django.contrib.auth import get_user_model

    from wama.common.additions import offered
    from wama.common.models import Binder, Manifest, Notification, ObjectGrant, Project
    from wama.common.services.binder_kinds import KINDS
    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user

    token, uid, person = _test_session_key('converter'), _test_account_id('converter'), get_test_dev_user()
    if not (token and uid and person) or person.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    user = get_user_model().objects.get(pk=uid)
    offers, project = offered(user), KINDS['project'].create_label.rstrip('…')
    before, verdicts, name = _session_keys(), [], f'Témoin projet {str(uuid.uuid4().int)[:6]}'
    lines = '.wama-card-menu .wama-cm-item'
    try:
        with sync_playwright() as p:
            nav, page, errors = _ouvrir(p, token, accept=False)
            try:
                resp = page.goto(BASE_URL + PAGE, wait_until='load', timeout=60000)
                refused = _exiger_la_page(page, resp, PAGE)
                if refused:
                    return refused
                page.click('.wama-header [data-wama-adds=""]')
                seen = [t.strip() for t in page.locator(lines).all_inner_texts()]
                parts = page.locator('.wama-card-menu .wama-cm-sep').count() + 1
                grouped = [row for row in offers if row['group']]
                verdicts.append((seen == [row['label'] for row in grouped] and parts == len({row['group'] for row in grouped}),
                                 f"le « + » de l'en-tête offre ce que le compte peut ajouter, groupé ({len(seen)} lignes, {parts} groupes)"))
                page.keyboard.press('Escape')
                closed = {}
                for row in offers:
                    page.goto('about:blank')
                    page.goto(BASE_URL + row['url'], wait_until='load', timeout=60000)
                    try:
                        page.wait_for_function(_ADDITION_OPEN_JS, arg=row['key'], timeout=8000)
                    except Exception:
                        closed[row['key']] = row['url']
                verdicts.append((not closed, f"chaque ajout s'ouvre à son adresse, qui se nettoie ({len(offers)} ajouts ; restés fermés : {closed})"))
                page.goto(BASE_URL + PAGE, wait_until='load', timeout=60000)
                away = next(row for row in grouped if not page.evaluate(
                    "row => !!document.querySelector(`[data-addition-form='${row.key}']`)", row) and row['key'] == row['opener']
                    and row['group'] == 'knowledge')
                page.click('.wama-header [data-wama-adds=""]')
                page.locator(lines).nth(seen.index(away['label'])).click()
                page.wait_for_url(lambda url: away['url'].partition('#')[0] in url, timeout=30000)
                page.wait_for_function(_ADDITION_OPEN_JS, arg=away['key'], timeout=15000)
                verdicts.append((True, f"depuis une page qui ne l'a pas, sa ligne mène à la sienne, ouverte ({away['key']})"))
                page.goto(BASE_URL + '/common/rag/', wait_until='load', timeout=60000)
                opened = page.evaluate(_FOLDED_ADDITION_JS)
                verdicts.append((opened == {'text': False, 'computer': True, 'explorer': True},
                                 f"un fichier amené sur l'ajout replié l'ouvre, un texte non ({opened})"))
                verdicts.append(_refused_recall_verdict(page))
                page.goto(f'{BASE_URL}/common/binders/', wait_until='load', timeout=60000)
                page.click('h2 [data-wama-adds]')
                page.locator(f'{lines}:has-text("{project}")').click()
                box = page.locator('.wama-confirm.show')
                box.wait_for(state='visible', timeout=10000)
                asked = box.inner_text()
                box.locator('[data-confirm-input]').fill(name)
                with page.expect_navigation(wait_until='load', timeout=30000):       # la page relit ses classeurs
                    box.locator('[data-confirm-ok]').click()
                born = lambda: _in_thread(lambda: Binder.objects.filter(user=user, name=name).first())   # noqa: E731
                _until(lambda: born() is not None, page)
                binder = born()
                verdicts.append((binder is not None and binder.kind == 'project' and project in asked,
                                 f'le « + » de « Mes classeurs » crée un projet et son classeur ({asked[:40]!r})'))
                page.goto(f'{BASE_URL}/common/binders/{binder.pk}/', wait_until='load', timeout=60000)
                verdicts += _project_member_verdicts(page, person, name)
                verdicts += _project_rename_verdicts(page, person, name)
                verdicts += _project_transfer_verdicts(page, user, person, name, errors)
                # La question du serveur (409) a sa ligne à la console : voulue. Une image 3D de la page qu'on quitte aussitôt
                # (`blob:`) aussi : ces adresses s'enchaînent sans attendre.
                verdicts.append(_console([e for e in errors if '409 (' not in str(e) and 'blob:' not in str(e)]))
            finally:
                nav.close()
    finally:
        _drop_new_sessions(before)
        Binder.objects.filter(user=user, name__startswith=name).delete()
        born = Project.objects.filter(owner__in=(user, person), name__startswith=name)
        ObjectGrant.objects.filter(object_type='common.Project', object_id__in=list(born.values_list('pk', flat=True))).delete()
        Manifest.objects.filter(manifest_kind='project', key__in=list(born.values_list('code', flat=True))).delete()
        born.delete()
        Notification.objects.filter(recipient__in=(user, person), title__contains=name).delete()
    return _bilan(verdicts)


def check_card_transfer():
    """« Transférer à… » par le VRAI chemin : clic droit sur une card → entrée du menu → saisie du
    destinataire → la card QUITTE la file sans rechargement ; en base, elle est au destinataire,
    privée, son fichier déplacé chez lui (2026-10-01, `WAMA_COLLABORATION §3bis`). (ok, detail)

    ⚠ Pas de `accept_dialogs` ici : la réponse automatique validerait la boîte AVANT la saisie.
    Destinataire : le compte de test DÉVELOPPEUR ; le témoin est supprimé au nettoyage.
    """
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.utils.media_paths import app_media_dir
    from wama.describer.models import BatchDescription, Description
    from wama.describer.views import _wrap_description_in_batch

    page_path = '/describer/'
    session_token, uid = _test_session_key('describer'), _test_account_id('describer')
    recipient = get_test_dev_user()
    if not (session_token and uid and recipient) or recipient.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    from django.contrib.auth import get_user_model
    owner = get_user_model().objects.get(pk=uid)
    home = app_media_dir('describer', uid, 'input')
    folder = Path(settings.MEDIA_ROOT) / home
    folder.mkdir(parents=True, exist_ok=True)
    name = 'wama_temoin_transfert.txt'
    source = _temoin(folder, name, '.txt')
    item = Description.objects.create(user=owner, filename=name)
    item.input_file.name = f'{home}/{name}'
    item.save(update_fields=['input_file'])
    _wrap_description_in_batch(item)
    # Le double que l'ancien propriétaire garde : le geste le DIT (`ROUTE §10.7.17` marche ④, 2026-12-27).
    # Sans fichier : partagé, le témoin serait COPIÉ au lieu d'être déplacé.
    from wama.common.utils.queue_duplication import duplicate_instance
    double = duplicate_instance(item, clear_fields=['input_file'])
    _wrap_description_in_batch(double)
    card = f".wama-card[data-id='{item.pk}']"
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav = p.chromium.launch()
            ctx = nav.new_context(viewport={'width': 1500, 'height': 1000})
            ctx.add_cookies(_cookie(session_token))
            page = ctx.new_page()
            errors = []
            page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
            page.on('pageerror', lambda e: errors.append(f'PAGEERROR {e}'))
            try:
                resp = page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, page_path)
                if refused_page:
                    return refused_page
                page.evaluate("() => { window.__wamaNoReload = 'meme-page'; }")
                page.locator(card).first.click(button='right')
                entry = page.locator('.wama-card-menu .wama-cm-item:has-text("Transférer à")')
                verdicts.append((entry.count() == 1, 'le menu de la card propose « Transférer à… »'))
                entry.first.click()
                page.wait_for_selector('.wama-confirm.show [data-confirm-input]', timeout=10000)
                page.fill('.wama-confirm.show [data-confirm-input]', recipient.username)
                page.click('.wama-confirm.show [data-confirm-ok]')
                page.wait_for_selector(card, state='detached', timeout=15000)
                verdicts.append((page.evaluate("() => window.__wamaNoReload") == 'meme-page',
                                 'la card quitte la file sans rechargement'))
                toast = ' '.join(page.locator('.wama-toast').all_inner_texts())
                verdicts.append(('restent à vous' in toast, f'le double qui reste est dit ({toast[-120:]})'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        item.refresh_from_db()
        moved = Path(settings.MEDIA_ROOT) / item.input_file.name if item.input_file else None
        verdicts.append((item.user_id == recipient.pk and item.visibility == 'private',
                         'la card est au destinataire, privée'))
        verdicts.append((bool(moved) and moved.exists() and not source.exists()
                         and item.input_file.name.startswith(app_media_dir('describer', recipient.pk, '')),
                         f'son fichier a été DÉPLACÉ chez lui ({item.input_file.name})'))
    finally:
        _drop_new_sessions(before)
        # Ménage MÊME sur une interruption (2026-10-07) : il vivait après ce bloc, et un geste
        # interrompu laissait sa card en base — qui désignait encore le fichier témoin, si bien
        # que le transfert suivant le COPIAIT au lieu de le déplacer (quatre restes mesurés).
        fresh = Description.objects.filter(pk=item.pk).first()
        if fresh is not None and fresh.input_file:
            (Path(settings.MEDIA_ROOT) / fresh.input_file.name).unlink(missing_ok=True)
        BatchDescription.objects.filter(items__description__in=[item, double]).delete()
        Description.objects.filter(pk__in=[item.pk, double.pk]).delete()
        source.unlink(missing_ok=True)
    return _bilan(verdicts)


def check_batch_transfer():
    """« Transférer le lot à… » depuis la card MÈRE : le groupe quitte la file sans rechargement ;
    en base, le lot ET ses deux cards sont au destinataire, leurs fichiers déplacés (2026-10-01).
    (ok, detail) — même montage et même réserve que `check_card_transfer`."""
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario, get_test_dev_user
    from wama.common.utils.media_paths import app_media_dir
    from wama.describer.models import BatchDescription, BatchDescriptionItem, Description
    from wama.describer.views import _wrap_description_in_batch

    page_path = '/describer/'
    session_token, uid = _test_session_key('describer'), _test_account_id('describer')
    recipient = get_test_dev_user()
    if not (session_token and uid and recipient) or recipient.pk == uid:
        raise SkipScenario('deux comptes de test distincts sont nécessaires')
    owner = get_user_model().objects.get(pk=uid)
    home = app_media_dir('describer', uid, 'input')
    folder = Path(settings.MEDIA_ROOT) / home
    folder.mkdir(parents=True, exist_ok=True)
    items, sources = [], []
    for i in range(2):
        name = f'wama_temoin_lot_transfert_{i}.txt'
        sources.append(_temoin(folder, name, '.txt'))
        el = Description.objects.create(user=owner, filename=name)
        el.input_file.name = f'{home}/{name}'
        el.save(update_fields=['input_file'])
        items.append(el)
    lot = _wrap_description_in_batch(items[0])
    BatchDescriptionItem.objects.create(batch=lot, description=items[1], row_index=1)
    BatchDescription.objects.filter(pk=lot.pk).update(total=2)
    group = f".batch-group[data-batch-id='{lot.pk}']"
    before, verdicts = _session_keys(), []
    try:
        with sync_playwright() as p:
            nav = p.chromium.launch()
            ctx = nav.new_context(viewport={'width': 1500, 'height': 1000})
            ctx.add_cookies(_cookie(session_token))
            page = ctx.new_page()
            errors = []
            page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
            page.on('pageerror', lambda e: errors.append(f'PAGEERROR {e}'))
            try:
                resp = page.goto(BASE_URL + page_path, wait_until='networkidle', timeout=60000)
                refused_page = _exiger_la_page(page, resp, page_path)
                if refused_page:
                    return refused_page
                page.evaluate("() => { window.__wamaNoReload = 'meme-page'; }")
                page.locator(f'{group} .wama-card.is-batch').first.click(button='right')
                entry = page.locator('.wama-card-menu .wama-cm-item:has-text("Transférer le lot")')
                verdicts.append((entry.count() == 1, 'le menu de la card mère propose « Transférer le lot à… »'))
                entry.first.click()
                page.wait_for_selector('.wama-confirm.show [data-confirm-input]', timeout=10000)
                page.fill('.wama-confirm.show [data-confirm-input]', recipient.username)
                page.click('.wama-confirm.show [data-confirm-ok]')
                page.wait_for_selector(group, state='detached', timeout=15000)
                verdicts.append((page.evaluate("() => window.__wamaNoReload") == 'meme-page',
                                 'le lot quitte la file sans rechargement'))
                verdicts.append(_console(errors))
            finally:
                nav.close()
        lot.refresh_from_db()
        for el in items:
            el.refresh_from_db()
        moved = [Path(settings.MEDIA_ROOT) / el.input_file.name for el in items if el.input_file]
        verdicts.append((lot.user_id == recipient.pk and all(el.user_id == recipient.pk for el in items),
                         'le lot et ses deux cards sont au destinataire'))
        verdicts.append((BatchDescriptionItem.objects.filter(batch=lot).count() == 2,
                         'le lot garde ses deux cards'))
        verdicts.append((len(moved) == 2 and all(m.exists() for m in moved)
                         and not any(s.exists() for s in sources),
                         'leurs fichiers ont été DÉPLACÉS chez lui'))
    finally:
        _drop_new_sessions(before)
        # Ménage MÊME sur une interruption (2026-10-07, même défaut que `check_card_transfer`) :
        # les fichiers là où la base les désigne À CET INSTANT, puis le lot et ses cards.
        current = [Path(settings.MEDIA_ROOT) / el.input_file.name
                   for el in Description.objects.filter(pk__in=[e.pk for e in items]) if el.input_file]
        Description.objects.filter(pk__in=[el.pk for el in items]).delete()
        BatchDescription.objects.filter(pk=lot.pk).delete()
        for path in current + sources:
            path.unlink(missing_ok=True)
    return _bilan(verdicts)


def register_menu_scenarios():
    from wama.common.services.nightly_tests import register
    register(id='common.tree_menu_keyboard', app='common', stage='ui',
             description="Menu contextuel de l'arbre au CLAVIER (focus, ↓, → entre, ← remonte, "
                         "Échap rend le focus)",
             run=lambda ctx: check_tree_menu_keyboard(), timeout_s=180)
    register(id='common.tree_send_to_menus', app='common', stage='ui',
             description="« Envoyer vers » de l'arbre = résolveur SERVEUR (fichier, sélection en "
                         "partiel annoncé, dossier)",
             run=lambda ctx: check_tree_send_to_menus(), timeout_s=240)
    register(id='media_library.explorer', app='media_library', stage='ui',
             description="La médiathèque dans l'explorateur : son « + », ce qu'on y lâche, la recherche, le menu d'un "
                         "fichier, et le glisser sur la card d'entrée",
             run=lambda ctx: check_explorer_library(), timeout_s=240)
    register(id='common.access_windows', app='common', stage='ui',
             description="Les « + » d'« Applications » (demander un accès) et du « Bac à sable » (créer une app) : "
                         "absents pour qui n'en a pas l'usage, la fenêtre d'un développeur",
             run=lambda ctx: check_access_windows(), timeout_s=180)
    register(id='common.additions', app='common', stage='ui',
             description="Les « + » de WAMA : le menu de l'en-tête, chaque ajout ouvert à son adresse, un projet né du "
                         "« + » de « Mes classeurs » et ses membres",
             run=lambda ctx: check_additions(), timeout_s=240)
    register(id='media_library.card_menu_state', app='media_library', stage='ui',
             description='Menu « … » d\'une card : état médiathèque PERSISTÉ (+ → ✓) et retrait, '
                         'copie retirée, sortie intacte',
             run=lambda ctx: check_card_menu_library_state(), timeout_s=240)
    register(id='common.card_menu_versions', app='common', stage='ui',
             description="Menu « … » d'une card réussie : les gestes de version sous UNE entrée "
                         "« Versions » (garder, garder et relancer)",
             run=lambda ctx: check_card_menu_versions(), timeout_s=240)
    register(id='common.card_protection', app='common', stage='ui',
             description="« Protection » du menu « … » : une card, un lot et ses cards, une discussion — pastille, "
                         "volet droit, retrait",
             run=lambda ctx: check_card_protection(), timeout_s=240)
    register(id='common.protection_request', app='common', stage='ui',
             description="Lever la protection qu'un autre tient : la demande depuis le menu, la réponse sur sa page, "
                         "la pastille retirée",
             run=lambda ctx: check_protection_request(), timeout_s=240)
    register(id='media_library.card_menu_late_binding', app='media_library', stage='ui',
             description='Menu « … » d\'une card LATE-BINDING (transcriber) : les FORMATS du ⬇ '
                         'en médiathèque, rendu → ✓ → retrait',
             run=lambda ctx: check_card_menu_library_late_binding(), timeout_s=240)
    register(id='common.tree_item_menu', app='common', stage='ui',
             description="Arbre : gestes d'élément du menu « … » (partager, médiathèque, RAG) sur un "
                         "fichier de SORTIE — mêmes entrées que la card, résolues au serveur après "
                         "l'ouverture ; rien de tel sur un dépôt temporaire",
             run=lambda ctx: check_tree_item_menu(), timeout_s=240)
    register(id='common.tree_delete_in_use', app='common', stage='ui',
             description="Arbre : supprimer un fichier qu'une card UTILISE prévient (combien de "
                         "cards), un refus ne supprime rien, une confirmation détache la card",
             run=lambda ctx: check_tree_delete_in_use(), timeout_s=240)
    register(id='common.released_files', app='common', stage='ui',
             description="Retirer la dernière card d'un fichier demande s'il faut le supprimer "
                         "(case décochée) ; gardé, il est dit en rouge ; seulement désigné, rien "
                         "n'est proposé ; un retrait hors confirmation l'annonce",
             run=lambda ctx: check_released_files(), timeout_s=240)
    register(id='common.removal_outside_queues', app='common', stage='ui',
             description="La fenêtre commune d'un retrait hors des files : un fichier du gestionnaire "
                         "nomme ce qui en a été tiré (case laissée, puis cochée), un asset partagé est "
                         "cédé, une session du Cam Analyzer et du Face Analyzer propose son fichier",
             run=lambda ctx: check_removal_outside_queues(), timeout_s=240)
    register(id='common.received_card_duplicate', app='common', stage='ui',
             description="⧉ sur une card REÇUE crée une card à soi : privée, fichiers copiés chez "
                         "soi, original intact",
             run=lambda ctx: check_received_card_duplicate(), timeout_s=240)
    register(id='common.received_card_visible', app='common', stage='ui',
             description="Card REÇUE dans la file du converter : listée, rafraîchie, téléchargée, "
                         "pas supprimable par le destinataire ; repassée privée, elle disparaît",
             run=lambda ctx: check_received_card_visible(), timeout_s=240)
    register(id='common.received_entry_arrangement', app='common', stage='ui',
             description="Card REÇUE rangée par son destinataire : marquée « reçue », « Retirer de "
                         "ma file » sans rechargement, « Réafficher » la remet ; rien ne bouge chez "
                         "le propriétaire",
             run=lambda ctx: check_received_entry_arrangement(), timeout_s=240)
    register(id='common.received_card_readonly_request', app='common', stage='ui',
             description="Card REÇUE en lecture seule (▶ 🗑 → encart, ⚙ en consultation, « Mon "
                         "accès ») puis demande de propriété : notification en bas à droite chez "
                         "le propriétaire, « Accepter » lui cède la card",
             run=lambda ctx: check_received_card_readonly_and_request(), timeout_s=300)
    register(id='common.collaboration_cycle', app='common', stage='ui',
             description="Collaboration de bout en bout : demandée par « Mon accès », acceptée par "
                         "le propriétaire, ⚙ en édition, 🗑 réservée, retirée depuis « Mes partages »",
             run=lambda ctx: check_collaboration_cycle(), timeout_s=360)
    register(id='common.own_version_cycle', app='common', stage='ui',
             description="Lot reçu en « Modification » : le premier réglage enregistré crée la version de la "
                         "personne, qui prend la place de la card sans rechargement ; l'originale ne bouge pas",
             run=lambda ctx: check_own_version_cycle(), timeout_s=300)
    register(id='common.person_share_cycle', app='common', stage='ui',
             description="Partager à UNE PERSONNE depuis la card : le destinataire est prévenu, la "
                         "voit dans sa file ; « Mes partages » dit depuis quand, et le retrait la "
                         "lui retire (card et lot)",
             run=lambda ctx: check_person_share_cycle(), timeout_s=300)
    register(id='common.correction_conflict', app='common', stage='ui',
             description="Deux personnes corrigent le même passage d'une transcription : chacune voit "
                         "l'autre, les deux versions se montrent, « Garder les deux » n'en perd aucune",
             run=lambda ctx: check_correction_conflict(), timeout_s=300)
    register(id='common.received_child_alone', app='common', stage='ui',
             description="Une fille de lot partagée arrive SEULE : en card seule chez le "
                         "destinataire, sans sa sœur privée, l'état du lot ne liste qu'elle ; "
                         "« Mes partages » dit depuis quand",
             run=lambda ctx: check_received_child_alone(), timeout_s=240)
    register(id='common.notification_open_marks_read', app='common', stage='ui',
             description="« Ouvrir » une notification (fenêtre en bas à droite ou page) mène à "
                         "l'élément et la marque lue",
             run=lambda ctx: check_notification_open_marks_read(), timeout_s=180)
    register(id='common.people_completion', app='common', stage='ui',
             description="« Partager… » → « Avec une personne » : la saisie d'un identifiant propose "
                         "la personne ; un début d'adresse e-mail ne propose rien",
             run=lambda ctx: check_people_completion(), timeout_s=180)
    register(id='common.discussions_page', app='common', stage='ui',
             description="« Mes discussions » : une discussion est une tuile, le clic droit ouvre le "
                         "menu commun avec ses gestes, « Lire » la montre sans zone de saisie, le ⬇ "
                         "la rend entière en fichier, le menu du chat y mène ; à l'accueil, un tour "
                         "dit ce qu'il fait à la place du mot d'attente",
             run=lambda ctx: check_discussions_page(), timeout_s=180)
    register(id='common.binders', app='common', stage='ui',
             description="Classeurs : « Classer dans… » et le dépôt sur l'arbre posent la pastille, le "
                         "filtre masque et le dit, « Effacer la file » s'y limite, « Type… » crée un projet et sa fiche, retirer laisse "
                         "la card dans sa file ; partagé à une personne, il lui montre ce qu'il contient",
             run=lambda ctx: check_binders(), timeout_s=300)
    register(id='composer.stem_mixer', app='composer', stage='ui',
             description="Mixeur des pistes séparées : une piste désactivée n'est pas listée et garde son "
                         "niveau ; toutes désactivées, il le dit ; une piste ajoutée est une card, avec son départ",
             run=lambda ctx: check_stem_mixer(), timeout_s=240)
    register(id='common.dataset_replaced', app='common', stage='ui',
             description="Redéposer un jeu de données du même nom : ce qui change est montré avant ; annulé, "
                         "le jeu reste ; accepté, il est remplacé",
             run=lambda ctx: check_dataset_replaced(), timeout_s=180)
    register(id='common.card_transfer', app='common', stage='ui',
             description="« Transférer à… » depuis le menu de la card : elle quitte la file sans "
                         "rechargement, appartient au destinataire, son fichier déplacé chez lui",
             run=lambda ctx: check_card_transfer(), timeout_s=240)
    register(id='common.batch_transfer', app='common', stage='ui',
             description="« Transférer le lot à… » depuis la card mère : le groupe quitte la file, "
                         "le lot et ses cards appartiennent au destinataire, fichiers déplacés",
             run=lambda ctx: check_batch_transfer(), timeout_s=240)
    register(id='common.nav_sandbox_keyboard', app='common', stage='ui',
             description='Sous-menu « Bac à sable » au CLAVIER, sans détournement par Bootstrap',
             run=lambda ctx: check_nav_sandbox_keyboard(), timeout_s=180)
    register(id='common.nav_search', app='common', stage='ui',
             description='Menus de l’en-tête : taper le nom d’une page ou d’une app la trouve et l’ouvre',
             run=lambda ctx: check_nav_search(), timeout_s=120)
