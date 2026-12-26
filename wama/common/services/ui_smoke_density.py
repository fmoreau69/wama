"""Les DENSITÉS d'une file, au navigateur (2026-12-26, `CARD_DESIGN §11.6ter`) : ce qu'une card montre selon la
densité, la card touchée, celle qu'on garde, la place et l'imbrication. Un scénario par page découverte."""
from __future__ import annotations

from .ui_smoke import BASE_URL, IGNORED_CONSOLE, _in_plain_thread, _test_account_id, _test_session_key
from .ui_smoke_matching import _cookie

#: Les cards visibles de la file : leur étage, leur hauteur, ce qui déborde, leur bouton de dépliage.
_CARDS_JS = """() => [...document.querySelectorAll('[data-card-design] .wama-card')].filter(c => c.offsetHeight && c.querySelector('.wcv3-unfold'))
    .map((c, i) => { c.dataset.densityProbe = i; const root = c.getBoundingClientRect(), queue = c.closest('[data-card-design]');
        const seen = sel => [...c.querySelectorAll(sel)].some(e => e.offsetHeight);
        const lines = [...c.querySelectorAll('.filename, .wcv3-in-name, .wama-status-dot, .btn')].filter(e => e.offsetHeight)
            .map(e => { const r = e.getBoundingClientRect(); return r.top + r.height / 2; });
        let level = 0; for (let e = c.parentElement; e && e !== queue; e = e.parentElement) level += e.matches('.collapse[data-wama-batch-key], .wama-derived');
        return {i: i, mother: c.matches('.is-batch'), level: level, h: Math.round(root.height), top: Math.round(root.top),
                one: !lines.length || Math.max(...lines) - Math.min(...lines) < 9,
                out: [...c.querySelectorAll('.btn, .filename')].some(e => { const r = e.getBoundingClientRect(); return r.width && r.right > root.right + 1; }),
                label: seen('.wcv3-lbl'), ingest: seen('.wcv3-ingest'), band: seen('.wcv3-processes'), preview: seen('.wama-card-preview'),
                has: !!c.querySelector('.wama-card-preview'), unfold: seen('.wcv3-unfold')}; })"""


def _density_gestures(page, stored, verdict):
    """Les gestes de `check_card_density`, dans l'ordre."""
    def cards():
        page.wait_for_timeout(350)
        return page.evaluate(_CARDS_JS)

    def choose(value):
        page.locator('.wama-design-select:visible > button').first.click()
        with page.expect_response(lambda r: '/profile/layout' in r.url):
            page.locator(f'.wama-design-opt[data-value="{value}"]:visible').first.click()
        return cards()

    def narrow_line(card):                       # un fichier distant qu'on télécharge prend sa ligne en plus
        return card['h'] <= (66 if card['ingest'] else 48)

    def folded(card):
        return card['one'] and not card['label'] and not card['band'] and not card['preview'] and not card['out']

    def touch(card):
        page.locator(f'[data-density-probe="{card["i"]}"]').evaluate(
            "c => { c.scrollIntoView({block: 'center'}); (c.querySelector('.wcv3-sec--state') || c.querySelector('.wama-batch-meta')).click(); }")

    whole = choose('v3')
    items = [c for c in whole if not c['mother']]
    verdict(all(c['label'] for c in items) and not any(c['unfold'] for c in whole), f"Détaillé : rien n'est replié ({whole[:3]})")
    refined = choose('v3np')
    verdict(all(c['label'] and not c['preview'] and c['unfold'] for c in refined if not c['mother'])
            and not any(c['unfold'] for c in refined if c['mother']),
            f"Affiné : seul l'aperçu sort, la mère d'un lot n'a rien à déplier ({[c for c in refined if c['unfold'] == c['mother']][:3]})")
    line = choose('v2')
    verdict(all(folded(c) and c['unfold'] for c in line), f"Compact : chaque card, mère comprise, sur une ligne ({[c for c in line if not folded(c)][:3]})")
    verdict(all(narrow_line(c) for c in line), f"Compact : une ligne étroite ({[c['h'] for c in line][:8]} px)")

    pill = page.evaluate("""() => { const card = document.querySelector('[data-card-design] .wama-queue-entry > .wama-card:not(.is-batch)');
        if (!card) return null; const entry = card.parentElement, had = entry.hasAttribute('data-shared'), bar = card.querySelector('.wcv3-actions .btn');
        entry.setAttribute('data-shared', ''); const at = () => { const s = getComputedStyle(card, '::before'); return [parseFloat(s.top), parseFloat(s.height)]; };
        const line = at(); card.setAttribute('data-stack', '1'); const pile = at(); card.removeAttribute('data-stack');
        if (!had) entry.removeAttribute('data-shared');
        return {line: line, pile: pile, actions: bar ? bar.getBoundingClientRect().top - card.getBoundingClientRect().top : 0}; }""")
    if pill:
        verdict(pill['line'][0] + pill['line'][1] / 2 <= pill['actions'] and pill['pile'][0] >= 0,
                f"« Partagée » laisse les gestes libres, et reste lisible dans la pile ({pill})")
    if page.locator('.wama-layout-btn[data-layout="grid"]:visible').count():
        page.locator('.wama-layout-btn[data-layout="grid"]:visible').first.click()
        tiles = cards()
        verdict(all(folded(c) and narrow_line(c) for c in tiles),
                f"Compact en mosaïque : une ligne aussi, mère comprise ({[c for c in tiles if not folded(c) or not narrow_line(c)][:3]})")
        page.locator('.wama-layout-btn[data-layout="list"]:visible').first.click()
        page.wait_for_timeout(350)
    mothers = [c for c in line if c['mother']]
    if mothers:
        touch(mothers[0])
        _unfold_lots(page)                                             # le même clic replie le lot
        lot = cards()
        verdict(lot[mothers[0]['i']]['h'] > mothers[0]['h'] and all(folded(c) for c in lot if c['i'] != mothers[0]['i']),
                f"un lot choisi montre sa mère entière, elle seule ({mothers[0]['h']} → {lot[mothers[0]['i']]['h']} px)")
        page.keyboard.press('Escape')

    first, second = (items + items)[:2]
    touch(first)
    one = cards()
    verdict(one[first['i']]['label'] and one[first['i']]['preview'] == first['preview']
            and all(folded(c) for c in one if c['i'] != first['i']), f"la card touchée se montre entière, elle seule ({one[first['i']]})")
    if second is not first:
        page.set_viewport_size({'width': 1700, 'height': 560})          # de quoi défiler : sans cela rien à compenser
        page.wait_for_timeout(400)
        before = page.evaluate(f"""() => {{ const c = document.querySelector('[data-density-probe="{second['i']}"]');
            c.scrollIntoView({{block: 'center'}}); return c.getBoundingClientRect().top; }}""")
        touch(second)
        two = cards()
        verdict(folded(two[first['i']]) and two[second['i']]['label'], "en toucher une autre l'ouvre et replie la précédente")
        verdict(abs(two[second['i']]['top'] - before) <= 60, f"elle ne fuit pas sous le pointeur ({round(before)} → {two[second['i']]['top']} px)")
        page.set_viewport_size({'width': 1700, 'height': 1300})
    page.keyboard.press('Escape')
    page.locator(f'[data-density-probe="{first["i"]}"] .wcv3-unfold').click()
    page.keyboard.press('Escape')
    kept = cards()[first['i']]
    verdict(kept['label'] and not kept['preview'], f"son bouton la garde dépliée, sans l'aperçu ({kept})")
    page.reload(wait_until='load')
    _ready(page)
    verdict(cards()[first['i']]['label'], "elle le reste au rechargement")
    page.locator(f'[data-density-probe="{first["i"]}"] .wcv3-unfold').click()
    page.keyboard.press('Escape')
    verdict(folded(cards()[first['i']]), "le même bouton la replie")

    room = choose('auto')
    verdict(stored() == 'auto', "« Adaptatif » est gardé au compte")
    width = page.evaluate("() => document.querySelector('[data-card-design]').clientWidth")
    if width > 784:
        verdict(all((c['label'] or c['mother']) and (c['level'] == 0 or c['mother']) == (not c['unfold']) for c in room
                    if c['level'] < 2 - c['mother']),
                f"Adaptatif, la place y est : une card seule entière, une fille sans son aperçu ({room[:4]})")
    page.evaluate("() => document.querySelectorAll('[data-card-design]').forEach(q => { q.style.width = '390px'; })")
    narrow = cards()
    verdict(all(folded(c) for c in narrow), f"Adaptatif, à l'étroit : tout passe sur une ligne ({[c for c in narrow if not folded(c)][:3]})")
    page.evaluate("() => document.querySelectorAll('[data-card-design]').forEach(q => { q.style.width = ''; })")
    verdict([c['label'] for c in cards()] == [c['label'] for c in room], "la place revenue, les cards se rouvrent")


def _ready(page):
    page.wait_for_function('() => !!(window.WamaCardV3 && window.WamaQueue)', timeout=30000)
    page.wait_for_timeout(700)
    _unfold_lots(page)


def _unfold_lots(page):
    page.wait_for_timeout(450)                                         # l'animation de Bootstrap
    page.evaluate("""() => document.querySelectorAll('[data-card-design] .collapse[data-wama-batch-key]')
        .forEach(c => c.classList.add('show'))""")


def check_card_density(app: str, url_path: str, page_hook=None):
    """La DENSITÉ des cards d'une page — (ok, détail). En lecture seule sur les cards ; la densité et l'agencement
    du compte de test sont rendus en sortie. `page_hook(page)` : posé avant l'ouverture (contre-épreuve)."""
    from playwright.sync_api import sync_playwright

    from wama.accounts.models import UserProfile
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.card_layout import CARD_PAGE

    from .ui_smoke_surfaces import _undisposed
    token, uid = _test_session_key(app), _test_account_id(app)
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    verdicts, errors = [], []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    def stored():
        return _in_plain_thread(lambda: UserProfile.objects.get(user_id=uid).card_design)

    density = stored()
    with _undisposed(uid, [CARD_PAGE]), sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1700, 'height': 1300})
            context.add_cookies(_cookie(token))
            page = context.new_page()
            page.set_default_timeout(30000)
            page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
            if page_hook:
                page_hook(page)
            page.goto(BASE_URL.rstrip('/') + url_path, wait_until='load', timeout=90000)
            _ready(page)
            if not any(not c['mother'] for c in page.evaluate(_CARDS_JS)):
                raise SkipScenario(f"{app} : aucune card dans la file du compte de test")
            try:
                _density_gestures(page, stored, verdict)
            except Exception as error:
                verdict(False, f"geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:200]}")
        finally:
            browser.close()
            _in_plain_thread(lambda: UserProfile.objects.filter(user_id=uid).update(card_design=density))
    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdict(not shown, f"aucune erreur JS ({shown[:3]})")
    failed = [text for ok, text in verdicts if not ok]
    return (not failed), (f"densités de {app} : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
                          + (f" — ÉCHECS : {failed}" if failed else ''))


def register_density_scenarios():
    from .nightly_tests import register
    from .ui_smoke import discoverable_pages
    for label, path, key in discoverable_pages():
        register(
            id=f'{key}.card_density', app=label, stage='ui',
            description=(f"Densités de la file {label} : Compact tient sur une ligne, la card touchée se montre entière "
                         f"et replie la précédente, son bouton la garde dépliée ; Adaptatif suit la place et l'étage"),
            run=(lambda a=label, p=path: (lambda ctx: check_card_density(a, p)))(),
            timeout_s=150, vram_gb=0.0,
        )
