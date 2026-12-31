"""
Smoke nocturne des SURFACES — chaque page d'édition déclarée s'ouvre sur un élément témoin, sans
erreur, et chaque brique y est CAPTURÉE pour le catalogue des briques UI (2026-10-18, décision de
Fabien : « une petite prévisualisation de la brique pour qu'on sache rapidement de quoi il
s'agit », la vignette qui s'agrandit au clic).

POURQUOI UN TÉMOIN. Le compte de test ne travaille pas : il n'avait AUCUN élément sur les trois
surfaces (mesuré ce jour-là), et une surface ne s'ouvre que sur un élément qui porte ce qu'elle
édite. Aucun chemin de création commun n'est sans effet de bord (`add_to_composer` LANCE la
génération, le Writer n'a pas de triade) : chaque surface DÉCLARE donc son témoin
(`Surface.witness`, une donnée — écrite aussi au manifeste d'une app générée), et le contenu des
champs fichiers vient de la fabrique de témoins du harnais (`ui_smoke.witness_sample`). Rien ne
nomme une app ici : le scénario parcourt les surfaces déclarées.

CE QUI EST ÉCRIT, ET CE QUI NE L'EST PAS. Les éléments témoins vivent le temps du passage, sous
la garde de montage commune (`_garde_de_montage` : ce que le passage a créé, fichiers compris,
jamais un objet préexistant). Les vignettes, elles, RESTENT : c'est leur raison d'être
(`surfaces.thumbnail_path`, sous `STATIC_ROOT`, non versionnées). Aucune tâche n'est lancée.

Des BRIQUES seules (2026-10-19, « trois niveaux », `ROUTE §F3b`) : un mécanisme n'a pas de
vignette, il se voit dans la brique qu'il compose.
"""
from __future__ import annotations

import json
import re
import time
from contextlib import ExitStack, contextmanager

from .ui_smoke import (BASE_URL, console_text, IGNORED_CONSOLE, _born_since, _drop_new_sessions, _garde_de_montage,
                       _in_plain_thread, _purge_created, _session_keys, open_session, _test_account_id, _test_session_key,
                       _total_nettoye, witness_sample)
from .ui_smoke_matching import _cookie

#: Les emplacements d'une surface, repérés par le PANNEAU que WAMA pose (`data-panel` : la brique,
#: ou la tête de sa brique imbriquée, `wama-brick-layout.js`) — jamais par l'intérieur d'un moteur
#: d'agencement (2026-12-15). La capture est celle du panneau entier, comme avant.
_TAG_SLOTS_JS = """() => {
    const out = [];
    document.querySelectorAll('[data-panel]').forEach(el => {
        const id = el.dataset.panel;
        if (id && el.querySelector('.wama-brick-section')) {
            el.setAttribute('data-capture-slot', id); out.push(id); }
    });
    return out; }"""


def witness_surfaces() -> tuple:
    """`(à ouvrir, glu en attente)` — les surfaces qui déclarent un témoin. Celles dont un crochet
    est encore un TROU DE GLU (`Surface.glue_pending` : une app générée en marche B, 2026-11-10)
    ne s'ouvrent pas : elles sont rendues À PART, pour être dites — ce n'est pas une panne. Lu par
    chaque passage qui ouvre une surface sur son témoin, et par leurs gardes. Aucune app nommée."""
    from wama.common.surfaces import SURFACES, load_all
    load_all()
    declaring = [s for s in SURFACES.values() if s.witness]
    return ([s for s in declaring if not s.glue_pending()],
            [s for s in declaring if s.glue_pending()])


def _witness_surfaces():
    """Les surfaces à ouvrir sur leur témoin, et ce qui empêche d'en fabriquer un (par surface)."""
    ready, refused = [], []
    for surface in witness_surfaces()[0]:
        problems = surface.witness_problems()
        (refused if problems else ready).append((surface, problems))
    return [s for s, _p in ready], [p for _s, problems in refused for p in problems]


def mount_witness(surface, user_id: int):
    """L'élément témoin d'une surface, pour le compte de test : les valeurs déclarées, les champs
    FICHIER remplis par la fabrique de témoins (`wama_temoin_*` : le balayage les reconnaît).
    Rend son pk, ou lève `ValueError` avec la raison que la surface donne de ne pas s'ouvrir."""
    from django.contrib.auth import get_user_model
    from django.core.files.base import ContentFile
    from django.db.models import FileField

    model = surface.model_class()
    item = model(user=get_user_model().objects.get(pk=user_id))
    files = [value for name, value in surface.witness.items()
             if isinstance(model._meta.get_field(name), FileField)]
    for name, value in surface.witness.items():
        if isinstance(model._meta.get_field(name), FileField):
            content, ext = witness_sample(value, beside=[v for v in files if v is not value])
            getattr(item, name).save(f'wama_temoin_brique_{surface.key}_{name}{ext}',
                                     ContentFile(content), save=False)
        else:
            setattr(item, name, value)
    item.save()
    ok, reason = surface.can_open(item)
    if not ok:
        raise ValueError(f"surface {surface.id} : le témoin ne l'ouvre pas — {reason}")
    return item.pk


def witness_guard(surface, label: str):
    """La garde de montage d'un témoin : elle retire ce que `mount_witness` crée, le modèle DE LA
    SURFACE.

    Le registre d'aperçus, que la garde lit par défaut, ne connaît pas toute app qui déclare une
    surface. Le Face Analyzer n'y est pas : son témoin survivait au passage, le fichier balayé et
    la ligne restée (38 lignes relevées le 2026-11-10)."""
    return _garde_de_montage(surface.app, label, model=surface.model_class())


def witness_guards(surfaces, label: str):
    """Une garde par MODÈLE : deux surfaces d'un même modèle (lecture, partition) n'en font qu'une."""
    by_model = {surface.model_class(): surface for surface in surfaces}
    return [witness_guard(surface, label) for surface in by_model.values()]


#: L'action que le clavier commun de la page donne à chaque touche, pour une brique — demandée
#: avec une table de défauts VIDE : seule une surcharge posée par la page peut répondre.
_PRESET_KEYS_JS = """([brick, keys]) => { const out = {};
    keys.forEach(k => { const parts = k === '+' ? ['+'] : k.split('+'), name = parts.pop();
        const e = {code: name, key: name, ctrlKey: parts.includes('Ctrl'), altKey: parts.includes('Alt'),
                   shiftKey: parts.includes('Shift'), metaKey: false};
        const a = window.WamaKeys.action(e, brick, {}); if (a) out[k] = a; });
    return out; }"""


def _capture_surface(context, token, surface, pk, captured, opened, faults, reverse):
    """Ouvre UNE surface sur son témoin et capture celles de ses briques pas encore capturées.

    ⚠ Pas de `networkidle` : une surface temporelle interroge le serveur EN CONTINU (suivi du
    rendu, pics de l'onde) — le réseau ne se tait jamais, mesuré le 2026-10-18 sur la partition du
    composer (45 s d'attente, puis échec). On attend que les briques soient MONTÉES."""
    context.add_cookies(_cookie(token))
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
    page.on('console', lambda m: errors.append(f'console: {console_text(m)}') if m.type == 'error' else None)
    url = BASE_URL.rstrip('/') + reverse('common:surface', args=[surface.app, surface.key, pk])
    response = page.goto(url, wait_until='load', timeout=45000)
    if not response or response.status != 200:
        faults.append(f"{surface.id} : HTTP {getattr(response, 'status', None)}")
        return
    page.wait_for_selector('.grid-stack-item .wama-brick-body', timeout=20000)
    page.wait_for_timeout(2500)                          # le temps que les briques dessinent
    slots = page.evaluate(_TAG_SLOTS_JS)
    errors = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    if errors:
        faults.append(f"{surface.id} : erreurs JS {errors[:3]}")
    opened.append(surface.id)
    # Le PRÉRÉGLAGE de touches de la page (`Surface.keymap`, 2026-11-14) est arrivé au clavier
    # commun : chaque touche qu'il donne y répond par SON action, sans rien lire des défauts.
    for brick, table in surface.keymap().items():
        expected = {key: name for name, keys in table.items() for key in keys}
        answered = page.evaluate(_PRESET_KEYS_JS, [brick, sorted(expected)])
        if answered != expected:
            faults.append(f"{surface.id} : le préréglage de touches de {brick} n'est pas au "
                          f"clavier commun (attendu {expected}, lu {answered})")
    for slot in surface.slots:
        # La présentation de RÉFÉRENCE d'une brique est un emplacement sans options : « Texte en
        # sections » renommé « Source ABC » sur la partition ne dit pas ce que la brique est
        # d'ordinaire (vu à la 1ʳᵉ capture, 2026-10-18). Rang 0 = sans options, gardé s'il existe.
        rank = 1 if slot.options else 0
        if slot.id not in slots or captured.get(slot.brick, (2,))[0] <= rank:
            continue
        shot = page.locator(f'[data-capture-slot="{slot.id}"]').screenshot()
        captured[slot.brick] = (rank, surface.id, shot)


#: Une brique rendue DÉFAILLANTE avant que la page ne la déclare (`WamaSurface.registerBrick`
#: emballé) : son montage lève. Argument : la clé de la brique.
_FAILING_BRICK_JS = """(brick) => { let held; Object.defineProperty(window, 'WamaSurface', {configurable: true,
    get() { return held; }, set(v) { const orig = v.registerBrick;
      v.registerBrick = function (k, d) {
          if (k === brick) d = Object.assign({}, d, {mount() { throw new Error('témoin de panne'); }});
          return orig(k, d); };
      held = v; } }); }"""

#: Ce que montre chaque emplacement : sa brique, si son cadre dit la panne, s'il a du contenu.
_SLOT_BODIES_JS = """() => [...document.querySelectorAll('.wama-brick-section[data-slot]')].map(item => {
    const body = item.querySelector('.wama-brick-body');
    return {id: item.dataset.slot,
            failed: !!body && /indisponible : témoin de panne/.test(body.textContent),
            filled: !!body && body.childElementCount > 0};
})"""


def _failing_brick(context, surface, token, pk, faults, reverse):
    """Une brique qui LÈVE à son montage n'emporte pas la page (2026-11-16, `mountBrick` du noyau) :
    elle le dit dans son cadre et dans la console, les autres se montent. Vécu le 2026-11-16 : un
    script de brique servi avant la relance du Python qui le déclarait — la partition du composer
    sans transport, et « aucune erreur »."""
    broken = surface.slots[0].brick
    context.add_cookies(_cookie(token))
    context.add_init_script(script=f'({_FAILING_BRICK_JS})({json.dumps(broken)})')
    page = context.new_page()
    said = []
    page.on('console', lambda m: said.append(console_text(m)) if m.type == 'error' else None)
    url = BASE_URL.rstrip('/') + reverse('common:surface', args=[surface.app, surface.key, pk])
    page.goto(url, wait_until='load', timeout=45000)
    page.wait_for_selector('.grid-stack-item .wama-brick-body', timeout=20000)
    page.wait_for_timeout(2500)
    slots = {s['id']: s for s in page.evaluate(_SLOT_BODIES_JS)}
    others = [s.id for s in surface.slots if s.brick != broken]
    empty = [sid for sid in others if not (slots.get(sid) or {}).get('filled')]
    failed = [s.id for s in surface.slots if s.brick == broken and (slots.get(s.id) or {}).get('failed')]
    if not failed or empty or not any('non montée' in text for text in said):
        faults.append(f"{surface.id} : une brique en panne ({broken}) emporte la page — cadre qui le "
                      f"dit {failed}, autres briques vides {empty}, console {said[:2]}")


#: Écrit dans la valeur éditée, quelle que soit la page : un mot de plus dans un texte (`rank` : le n-ième texte d'une
#: liste), une zone de plus sur une image. Rend le texte écrit, '' pour une zone.
#: Le champ que la page montre : le dernier dont elle a demandé les auteurs (une partition a plusieurs champs).
_FIELD_JS = """const field = new URL((performance.getEntriesByType('resource').map(e => e.name)
        .filter(name => name.includes('/authors/')).pop() || location.href)).searchParams.get('field') || '',
        asked = field ? '?field=' + encodeURIComponent(field) : '';"""

_SHOWN_JS = "async () => { " + _FIELD_JS + """
    return JSON.stringify((await (await fetch(location.pathname + 'data/' + asked)).json()).value); }"""

_WRITE_JS = "async ([rank, word]) => { " + _FIELD_JS + """
    const c = JSON.parse(document.getElementById('wama-surface-config').textContent);
    const read = await (await fetch(c.data_url + asked)).json();
    let value = read.value, said = word;
    if (typeof value === 'string') value = value.replace(/(\\w)(\\W*)$/, '$1' + word + '$2');
    else if (Array.isArray(value)) value[Math.min(rank, value.length - 1)].text += word;
    else { value = Object.assign({added: [], removed: []}, value); said = '';
           value.added = (value.added || []).concat([{i: 0, box: [4 + 9 * rank, 4, 12 + 9 * rank, 12], label: 'face'}]); }
    const res = await WamaApp.csrfFetch(c.save_url, WamaApp.csrfToken(), {method: 'POST',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({value: value, base: read.token}, field ? {field: field} : {}))});
    return [res.status, said]; }"""

#: Ce qui est peint au nom de quelqu'un, par le navigateur ou par la brique.
_PAINTED_JS = """() => document.querySelectorAll('.wama-by').length +
    (window.CSS && CSS.highlights ? [...CSS.highlights.keys()].filter(k => k.startsWith('wama-author-')).length : 0)"""


def _look(page):
    """La page regarde maintenant si un autre a écrit, au lieu d'attendre son battement."""
    page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")


def _together_on(surface, pk, open_page, other, verdict):
    """Deux comptes sur la même page d'édition. `open_page(compte)` rend une page ouverte ; `other` : l'autre compte."""
    chip = f'.wama-author-chip[data-author="u{other.pk}"]'
    mine, theirs = open_page('mine'), open_page('theirs')
    try:
        _look(mine)
        mine.wait_for_selector(f'{chip}.is-here', timeout=12000)
        verdict(mine.locator(f'{chip} b').count() == 0, 'la présence de l’autre se voit, sans changement à relire')
        status, _said = theirs.evaluate(_WRITE_JS, [1, 'zz'])
        verdict(status == 200, f'l’autre écrit (HTTP {status})')
        _look(mine)
        mine.wait_for_selector(f'{chip} b', timeout=15000)
        mine.wait_for_timeout(1200)
        painted = mine.evaluate(_PAINTED_JS)
        verdict(painted > 0, f'son écriture arrive seule et se colore ({painted})')
        mine.click(chip)
        mine.wait_for_selector('.wama-author-change', timeout=5000)
        rows = mine.locator('.wama-author-change').count()
        with mine.expect_response(lambda r: '/authors/' in r.url and r.request.method == 'POST', timeout=10000) as answer:
            mine.locator('.wama-author-change button:has-text("Accepter")').first.click()
        verdict(answer.value.ok, f'accepter ({rows} changement(s) dans la liste)')
        mine.wait_for_function(f"""() => !document.querySelector('{chip} b')""", timeout=10000)
        verdict(mine.evaluate(_PAINTED_JS) == 0, 'accepté : la couleur s’en va, l’écriture reste')
        theirs.evaluate(_WRITE_JS, [0, 'yy'])
        _look(mine)
        mine.wait_for_selector(f'{chip} b', timeout=15000)
        written = mine.evaluate(_SHOWN_JS)
        mine.click(chip)
        with mine.expect_response(lambda r: '/authors/' in r.url and r.request.method == 'POST', timeout=10000) as answer:
            mine.locator('.wama-author-change button:has-text("Remettre")').first.click()
        verdict(answer.value.ok, 'remettre l’ancien')
        mine.wait_for_timeout(1500)
        now = mine.evaluate(_SHOWN_JS)
        verdict(now != written and 'yy' not in now, 'l’ancien est revenu, dans la card')
        _type_together(mine, theirs, verdict)
    finally:
        theirs.context.close()
        mine.context.close()


def _type_together(mine, theirs, verdict):
    """Les deux écrivent le MÊME passage avant de s'être vus : rien ne s'écrase, la personne choisit. Joué là où le
    texte se tape dans la page."""
    field = mine.locator('.seg-text[contenteditable="true"], .wama-text-section [contenteditable="true"], '
                         '.wama-brick-body [contenteditable="true"]').first
    if not field.count():
        return
    said = field.inner_text().strip()
    # Sa page ne reçoit plus rien : elle datera d'avant l'écriture de l'autre.
    mine.evaluate("() => { const f = window.fetch; window.fetch = (u, o) => "
                  "String(u).includes('only=pulse') ? new Promise(() => {}) : f(u, o); }")
    field.click()
    theirs.evaluate("""async ([word]) => {
        const conf = JSON.parse(document.getElementById('wama-surface-config').textContent), read = await (await fetch(conf.data_url)).json(); let value = read.value;
        const change = t => t.replace(/\\w+/, word);
        if (typeof value === 'string') value = change(value); else value[0].text = change(value[0].text);
        await WamaApp.csrfFetch(conf.save_url, WamaApp.csrfToken(), {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({value: value, base: read.token})}); }""", ['autre'])
    mine.keyboard.press('Control+A')
    mine.keyboard.type('tout autrement')
    mine.wait_for_selector('.wama-conflict', timeout=12000)
    verdict('autre' in mine.inner_text('.wama-conflict'), f'le même passage (« {said[:20]} ») : les deux versions se montrent')
    while mine.locator('.wama-conflict:not([data-chosen])').count():
        mine.locator('.wama-conflict:not([data-chosen]) button:has-text("Garder le mien")').first.click()
    mine.wait_for_function("() => !document.querySelector('.wama-conflict')", timeout=10000)
    mine.wait_for_timeout(1500)
    now = mine.evaluate('async () => JSON.stringify((await (await fetch(location.pathname + "data/")).json()).value)')
    verdict('tout autrement' in now, 'le choix est enregistré')


def check_shared_editing(neutralize: str = '', only: str = ''):
    """Deux comptes sur CHAQUE page d'édition déclarée (2026-12-31, `WAMA_COLLABORATION §6`). (ok, detail)

    L'élément témoin du compte de test est partagé en collaboration avec le compte développeur : présence, écriture de
    l'un qui arrive chez l'autre à sa couleur, accepter, remettre l'ancien, et le même passage écrit par les deux.
    Aucune page n'est nommée. `neutralize` ('module' : la page ne reçoit pas le module) : la contre-épreuve, rouge."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from .nightly_tests import SkipScenario, get_test_dev_user
    from .sharing import share_with_person
    ready, problems = _witness_surfaces()
    other = get_test_dev_user()
    editable = [s for s in ready if not s.read_only and only in s.id]
    # Une app du bac à sable n'a que le compte développeur : personne avec qui l'éditer, sa page est celle de l'app réelle.
    pages = [s for s in editable if _test_account_id(s.app) not in (None, other.pk)]
    if not pages:
        raise SkipScenario('il faut deux comptes de test distincts')
    verdicts, faults, before = [], list(problems), _session_keys()

    def play(browser, surface, tokens, pk):
        def open_page(who):
            context = browser.new_context(viewport={'width': 1500, 'height': 1000})
            context.add_cookies(_cookie(tokens[who]))
            page = context.new_page()
            if neutralize == 'module':
                page.route(re.compile(r'wama-edit-authors\.js'), lambda route, _r=None: route.fulfill(body='', content_type='text/javascript'))
            page.on('pageerror', lambda e: faults.append(f'{surface.id} : {e}'))
            page.on('console', lambda m: faults.append(f'{surface.id} : {console_text(m)}')
                    if m.type == 'error' and '409' not in m.text and not any(t in console_text(m) for t in IGNORED_CONSOLE) else None)
            response = page.goto(BASE_URL.rstrip('/') + reverse('common:surface', args=[surface.app, surface.key, pk]),
                                 wait_until='load', timeout=45000)
            if not response or response.status != 200:
                raise AssertionError(f"HTTP {getattr(response, 'status', None)} ({who})")
            page.wait_for_selector('.grid-stack-item .wama-brick-body', timeout=20000)
            page.wait_for_timeout(2500)
            return page
        _together_on(surface, pk, open_page, other, lambda ok, said: verdicts.append((ok, f'{surface.id} : {said}')))

    def run():
        with ExitStack() as guards:
            for guard in witness_guards(pages, 'édition à plusieurs'):
                guards.enter_context(guard)
            shared = []
            for surface in pages:
                token, uid = _test_session_key(surface.app), _test_account_id(surface.app)
                pk = mount_witness(surface, uid)
                item = surface.model_class().objects.get(pk=pk)
                share_with_person(get_user_model().objects.get(pk=uid), item, type(item), other, 'collaborate', surface=surface.app)
                shared.append((surface, {'mine': token, 'theirs': open_session(other).session_key}, pk))

            with sync_playwright() as p:
                browser = p.chromium.launch()
                for surface, tokens, pk in shared:
                    try:
                        play(browser, surface, tokens, pk)
                    except Exception as error:
                        verdicts.append((False, f"{surface.id} : {str(error).splitlines()[0][:220]}"))
                browser.close()

    try:
        run()
    finally:
        _drop_new_sessions(before)
    red = [said for ok, said in verdicts if not ok] + faults
    done = sum(1 for ok, _said in verdicts if ok)
    return not red and bool(verdicts), f"{done}/{len(verdicts)} gestes sur {len(pages)} pages" + (f" — {red[:6]}" if red else '')


def capture_brick_thumbnails():
    """Ouvre chaque surface sur son témoin et capture ses briques — (ok, détail).

    Échec : une surface qui ne s'ouvre pas, une erreur JS, un témoin déclaré mais refusé. Une
    brique montée sur plusieurs surfaces garde sa présentation de RÉFÉRENCE (un emplacement sans
    options), sinon la première vue ; les vignettes ne s'écrivent qu'à la fin du passage."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.surfaces import thumbnail_path

    surfaces, refused = _witness_surfaces()
    if not surfaces and not refused:
        raise SkipScenario("aucune surface ne déclare de témoin (`Surface.witness`)")
    faults, captured, opened = list(refused), {}, []
    sessions_before = _session_keys()
    with ExitStack() as guards:
        cleaned = [guards.enter_context(guard) for guard in witness_guards(surfaces, 'surfaces')]
        plan = []
        for surface in surfaces:
            token, uid = _test_session_key(surface.app), _test_account_id(surface.app)
            if not (token and uid):
                faults.append(f"{surface.id} : aucun compte de test disponible")
                continue
            try:
                pk = _in_plain_thread(mount_witness, surface, uid)
            except Exception as error:
                faults.append(str(error))
                continue
            plan.append((surface, token, pk))
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                for surface, token, pk in plan:
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    try:
                        _capture_surface(context, token, surface, pk, captured, opened, faults,
                                         reverse)
                    except Exception as error:           # une surface en échec n'arrête pas les autres
                        faults.append(f"{surface.id} : {type(error).__name__} — {str(error)[:200]}")
                    finally:
                        context.close()
                # Une brique en panne n'emporte pas la page : sur la première surface qui en porte
                # deux différentes.
                isolated = next(((s, t, k) for s, t, k in plan
                                 if len({slot.brick for slot in s.slots}) > 1), None)
                if isolated:
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    try:
                        _failing_brick(context, *isolated, faults, reverse)
                    except Exception as error:
                        faults.append(f"{isolated[0].id} (brique en panne) : {type(error).__name__} — "
                                      f"{str(error)[:200]}")
                    finally:
                        context.close()
            finally:
                browser.close()
    for brick, (_rank, _surface, shot) in captured.items():
        target = thumbnail_path(brick)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(shot)
    dropped = _drop_new_sessions(sessions_before)
    pending = [f"{s.id} ({', '.join(s.glue_pending())})" for s in witness_surfaces()[1]]
    detail = (f"{len(opened)} surface(s) ouverte(s) sur leur témoin ({', '.join(opened) or '—'}) ; "
              + (f"glu en attente, non ouverte(s) : {', '.join(pending)} ; " if pending else '')
              + f"{len(captured)} brique(s) capturée(s) : "
              f"{len(captured)} brique(s) capturée(s) : "
              + ', '.join(f'{b} ← {s}' for b, (_r, s, _shot) in sorted(captured.items()))
              + f" ; {sum(_total_nettoye(c) for c in cleaned)} objet(s) témoin(s) retiré(s)"
              + (f", {dropped} session(s) de test closes" if dropped else ''))
    if faults:
        return False, ' ; '.join(faults) + ' — ' + detail
    return True, detail


#: Ce que la page dit de sa grille : figée, places des emplacements (et leur ZONE : la grille ou
#: la colonne du volet, 2026-10-21), titres visibles, poignées.
_GRID_STATE_JS = """() => {
    const root = document.querySelector('.wama-surface-grid');
    const panel = document.querySelector('.wama-surface-panel');
    const seen = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    // Par l'INTERFACE D'AGENCEMENT (2026-12-15), jamais par l'intérieur d'un moteur : les places
    // MONTRÉES (`places`), et la PARITÉ entre ce qu'il montre (`describe`) et la lecture commune de
    // ce qu'il garde (`kept`).
    const L = window.WamaLayout, lay = L && L.page();
    const kept = lay && lay.kept ? lay.kept() : null;
    const places = {};
    const shown = lay && lay.places ? lay.places() : {};
    Object.keys(shown).forEach(id => { const p = shown[id];
        // L'explorateur n'est pas déclaré par la surface : ses places se lisent dans `_PAGE_LAYOUT_JS`.
        if (p.zone !== 'left') places[id] = {x: p.x, y: p.y, w: p.w, h: p.h, zone: p.zone}; });
    let parity = null;
    if (kept) {
        const d = lay.describe(), r = L.fromStored(kept.layout, kept.slots, kept.has);
        parity = ['centre', 'panel'].every(z => L.same(d.zones[z], r.zones[z]))
            && ['top', 'bottom', 'left', 'right'].every(e => L.same(d.edges[e], r.edges[e]));
    }
    // Le nombre de COLONNES que la page montre, mesuré sur les briques visibles du centre (quel
    // que soit le moteur) : leurs bords gauches distincts.
    const lefts = new Set([...(root ? root.querySelectorAll('.wama-brick-section') : [])]
        .filter(seen).map(el => Math.round(el.getBoundingClientRect().left)));
    // Le cadenas et le bandeau des CONTRÔLES DE PAGE de l'en-tête (2026-10-29, `wama-page-controls.js`).
    const freeze = document.querySelector('#wamaLayoutToggle');
    const reset = document.querySelector('.wama-layout-banner:not([hidden]) [data-page-layout="reset"]');
    // Les DEUX zones comptent : figer, c'est figer la grille ET la colonne du volet.
    const zones = [root, panel].filter(Boolean);
    const all = s => zones.reduce((n, z) => n + [...z.querySelectorAll(s)].filter(seen).length, 0);
    return {
        static: zones.every(z => z.classList.contains('grid-stack-static')),
        loose: zones.every(z => !z.classList.contains('grid-stack-static')),
        frozen: !!document.querySelector('.wama-surface-page.is-frozen')
                && (!panel || panel.classList.contains('is-frozen')),
        columns: lefts.size || null,
        places: places,
        parity: parity,
        heads: all('.wama-brick-head'),
        bareHeads: all('.wama-brick-head:not(.has-tools)'),
        // PRÉSENTES, pas visibles : gridstack ne les montre qu'au survol ; une grille figée les retire.
        handles: zones.reduce((n, z) => n + z.querySelectorAll('.ui-resizable-handle').length, 0),
        // Ce que le cadenas propose : « Modifier » tant que la disposition est figée.
        freezeText: freeze ? (freeze.getAttribute('aria-pressed') === 'true'
                              ? 'Figer la disposition' : 'Modifier la disposition') : null,
        // « Disposition par défaut » n'existe que dans le bandeau de la disposition modifiable.
        resetDisabled: !reset,
    }; }"""

#: Un geste par l'INTERFACE D'AGENCEMENT (2026-12-15, `move`) — celui que joue le glisser ou la
#: poignée, quel que soit le moteur : l'emplacement `id` prend la place `place`.
_MOVE_JS = """([id, place]) => {
    const lay = window.WamaLayout && window.WamaLayout.page();
    return !!(lay && lay.move(id, place)); }"""

#: Le même élément passé de la grille à la COLONNE du volet, par l'interface (`move` vers la zone
#: `panel` : ce que fait un glisser d'une zone à l'autre). Marqué avant : on vérifie après coup
#: que c'est bien le même élément, la brique n'étant jamais remontée. Sans hauteur : au volet, la
#: brique suit son contenu (une hauteur donnée serait réglée à la main).
_TO_PANEL_JS = """([id, h]) => {
    const lay = window.WamaLayout && window.WamaLayout.page();
    const el = lay && lay.elementOf(id);
    if (!el) return false;
    el.dataset.smokeMoved = id;
    return !!lay.move(id, {zone: 'panel', x: 0, y: 0}); }"""

#: Une brique passée dans le volet y suit son contenu (2026-10-31) : ce que son corps cache
#: (défilement) et le vide sous son contenu, à moins d'une rangée (46 px).
_FITTED_JS = """(id) => {
    const el = document.querySelector('[data-smoke-moved="' + id + '"]');
    const body = el && el.querySelector('.wama-brick-body');
    if (!body) return null;
    const bottom = Math.max(0, ...[...body.children].filter(c => c.offsetParent)
        .map(c => c.offsetTop + c.offsetHeight));
    return {hidden: body.scrollHeight - body.clientHeight, slack: body.clientHeight - bottom};
}"""

#: L'élément marqué est-il toujours là, et dans quelle zone ?
_MOVED_JS = """(id) => { const el = document.querySelector('[data-smoke-moved="' + id + '"]');
    return el ? (el.closest('.wama-surface-panel') ? 'panel' : 'grid') : null; }"""


def check_surface_layout(page_hook=None):
    """La DISPOSITION par compte d'une surface (2026-10-21, demande de Fabien) — (ok, détail).

    Sur une surface témoin qui porte le panneau Actions : elle s'ouvre FIGÉE (verrouillée par défaut
    pour tous) ; « Modifier » rend la main ; un panneau agrandi est gardé au serveur, un panneau
    passé dans la COLONNE du volet aussi, avec sa zone, sans être remonté ; « Figer » fige les deux
    zones (plus de poignée, titres sans outils masqués, « Disposition par défaut » inactif) et
    survit au rechargement ; « Disposition par défaut » rend la disposition DÉCLARÉE (gardée vide),
    le panneau revenu dans sa zone ; sur une fenêtre de téléphone la grille s'empile sur une colonne
    sans rien réécrire. Le réglage du compte de test est rendu tel qu'il était en sortie.
    `page_hook(page)` : posé sur chaque page avant son ouverture (la contre-épreuve y réécrit le
    noyau servi)."""
    return _on_layout_witness(_layout_gestures, page_hook)


def check_surface_nests(page_hook=None):
    """EMPILER et ÉPINGLER (2026-10-26, demande de Fabien : « empiler des briques pour les
    compacter en une seule, uniquement en affichage », et les garder à un bord) — (ok, détail).

    Sur la même surface témoin, disposition modifiable : deux panneaux empilés en UN (les mêmes
    éléments, gardés au serveur) ; le panneau épinglé en bas (entre l'en-tête et le pied, la page
    s'en écarte), puis à gauche (une colonne fixe sous l'en-tête) ; le rechargement le rend tel
    quel ; descendre la tête change la tête et l'épinglage la suit ; détacher rend deux panneaux ;
    « Dans la page » le désépingle. Puis (revérification du 2026-10-27) : FIGÉE, la pile épinglée
    reste à son bord sans ses outils d'atelier, et l'épingle quitte les panneaux ordinaires ;
    « Disposition par défaut » défait les piles et GARDE l'épinglage (une préférence de lecture) ;
    sur un téléphone la colonne reste dans la page sans rien réécrire. Et (2026-10-27, le cadre
    des bords) la GARDE PERMANENTE après chaque geste et chaque ouverture — rien d'épinglé hors de
    la zone sûre mesurée sur l'en-tête, le pied et les volets réels, aucune brique écrasée —, plus
    la pile épinglée retouchée (un 3ᵉ panneau empilé puis détaché, la page rechargée) qui garde sa
    bande. Depuis la marche 4 (2026-12-21) la pile est une brique COMPOSÉE (`nests`, un arbre),
    et deux gestes de plus : lâchée sur le bord droit d'une brique de la PAGE, une brique s'y
    imbrique côte à côte ; lâchée en son centre, dessous. Mêmes garanties de sortie que
    `check_surface_layout`."""
    return _on_layout_witness(_nest_gestures, page_hook)


def check_surface_palette(page_hook=None):
    """AJOUTER une brique à une page d'édition par la PALETTE (2026-12-05, `WAMA_VOLETS §3-ter`
    marche ③) — (ok, détail). Sur la première surface témoin qui peut porter une brique qu'elle ne
    déclare pas (`Surface.fit`, aucune nommée) : disposition modifiable, la palette la propose ; un
    clic la pose, montée, gardée par sa clé ; elle reste au rechargement ; sa croix la retire (plus
    « ajoutée ») et la palette la repropose ; un glisser sur la page la pose de nouveau ;
    « Disposition par défaut » la retire. Depuis le 2026-12-22 (Fabien : « depuis la palette, le
    comportement est le même »), la grammaire du glisser : sur le bord intérieur droit d'une brique
    de la page, côte à côte ; en son centre, dessous ; dans la zone du bord haut, épinglée — chaque
    fois annoncée avant le lâcher. Puis (marche ④) la palette dans SA fenêtre : un clic, puis
    un glisser d'une fenêtre à l'autre, la posent ; la fenêtre fermée, elle revient dans la page.
    Mêmes garanties de sortie que `check_surface_layout`."""
    from wama.common.surfaces import BRICKS

    def can_add(surface):
        return any(surface.fit(key)[0] is not None for key in BRICKS)
    return _on_layout_witness(_surface_palette_gestures, page_hook, pick=can_add,
                              missing="aucune surface témoin ne peut porter une brique de plus")


def _on_layout_witness(gestures, page_hook=None, pick=None, missing=''):
    """La charpente commune des scénarios de DISPOSITION : la surface témoin qui porte le panneau
    Actions (ou la première que `pick` retient), le compte de test, le réglage de disposition du
    compte rendu tel qu'il était en sortie ; `gestures(page, url, surface, declared, stored,
    verdict, errors)` joue les gestes."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.user_settings import get_user_app_setting, save_user_app_settings

    surfaces, _refused = _witness_surfaces()
    candidates = [s for s in surfaces if (pick(s) if pick else
                                          any(slot.brick == 'card_history' for slot in s.slots))]
    if not candidates:
        raise SkipScenario(missing or "aucune surface témoin ne porte le panneau Actions")
    surface = sorted(candidates, key=lambda s: s.id)[0]
    token, uid = _test_session_key(surface.app), _test_account_id(surface.app)
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    name = f'surface_layout.{surface.key}'

    def stored():
        from django.contrib.auth import get_user_model
        return get_user_app_setting(get_user_model().objects.get(pk=uid), surface.app, name)

    def restore(value):
        from django.contrib.auth import get_user_model

        from wama.common.utils.user_settings import clear_user_app_settings
        user = get_user_model().objects.get(pk=uid)
        if value is None:
            clear_user_app_settings(user, surface.app, [name])
        else:
            save_user_app_settings(user, surface.app, {name: value})

    before = _in_plain_thread(stored)
    verdicts = []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    sessions_before = _session_keys()
    try:
        with witness_guard(surface, 'surfaces'):
            pk = _in_plain_thread(mount_witness, surface, uid)
            _in_plain_thread(restore, None)          # le passage part de la disposition déclarée
            declared = {s.id: {'x': s.x, 'y': s.y, 'w': s.w, 'h': s.h, 'zone': s.zone}
                        for s in surface.slots}
            url = BASE_URL.rstrip('/') + reverse('common:surface', args=[surface.app, surface.key, pk])
            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    context.add_cookies(_cookie(token))
                    page = context.new_page()
                    page.set_default_timeout(10000)
                    errors = []
                    page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                    if page_hook:
                        page_hook(page)
                    gestures(page, url, surface, declared, stored, verdict, errors)
                finally:
                    browser.close()
    finally:
        _in_plain_thread(restore, before)
        _drop_new_sessions(sessions_before)
    failed = [text for ok, text in verdicts if not ok]
    detail = f"{surface.id} : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
    return (not failed), detail + (f" — ÉCHECS : {failed}" if failed else '')


#: Les VOLETS et leurs onglets (2026-12-25) : les noms de la barre, celui qui est ouvert, le panneau qu'un volet
#: couvert montre (toute la place sous le titre), ce que le milieu du volet touche, et si la page le recouvre.
_SIDE_TABS_JS = """() => Object.fromEntries([['left', 'filemanager-sidebar'], ['right', 'wama-right-panel']].map(([side, id]) => {
    const el = document.getElementById(id), bar = el && el.querySelector('.wama-side-tabs');
    if (!bar) return [side, null];
    const region = el.querySelector('.wama-side-region'), box = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom].map(Math.round); };
    const front = [...region.children].filter(e => e.offsetHeight), head = box(el.querySelector('[data-wama-panel-head]')), all = box(el);
    const hit = document.elementFromPoint((all[0] + all[2]) / 2, head[3] + 60), at = front[0] && box(front[0]);
    return [side, {tabs: [...bar.children].map(t => t.dataset.sideTab), open: (bar.querySelector('.is-active') || {dataset: {}}).dataset.sideTab || '',
        fits: [...el.querySelector('[data-wama-panel-head]').children].every(e => !e.offsetWidth || box(e)[2] <= all[2] + 1),
        front: front.map(e => e.dataset.panel), under: !!(hit && region.contains(hit)),
        whole: !!at && Math.abs(at[1] - head[3]) <= 1 && Math.abs(at[3] - all[3]) <= 1 && at[2] - at[0] >= el.clientWidth - 2}]; }))"""


def _side_tab(name):
    return f'.wama-side-tabs [data-side-tab="{name}"]'


def _show_palette(page):
    """La PALETTE au premier plan, par le clic de qui s'en sert : elle s'ouvre avec la disposition en onglet du
    volet gauche, derrière l'explorateur (2026-12-25)."""
    page.wait_for_function("(tab) => { const p = document.querySelector('.wama-palette');"
                           " return !!(p && p.offsetHeight) || !!document.querySelector(tab); }",
                           arg=_side_tab('brick_palette'), timeout=10000)
    if not page.is_visible('.wama-palette'):
        page.click(_side_tab('brick_palette'))
        page.wait_for_selector('.wama-palette', state='visible', timeout=5000)


def _own_nests(layout) -> dict:
    """Les compositions d'une disposition, SANS celles que la page range d'elle-même (`volet.side_nests`, « Mes
    fichiers ») : ce qu'un geste a composé."""
    from wama.common.surfaces import nest_shape
    from wama.common.utils.volet import side_nests
    origin = {head: nest_shape(node) for head, node in side_nests().items()}
    return {head: node for head, node in ((layout or {}).get('nests') or {}).items() if nest_shape(node) != origin.get(head)}


def _surface_palette_gestures(page, url, surface, declared, stored, verdict, errors):
    """Les gestes de `check_surface_palette`, dans l'ordre ; un geste impossible est rouge."""
    def open_page():
        page.goto(url, wait_until='load', timeout=45000)
        page.wait_for_selector('#wamaLayoutToggle', timeout=20000)
        page.wait_for_timeout(800)

    def kept():
        page.wait_for_timeout(900)
        return _in_plain_thread(stored) or {}

    def mounted(slot_id):
        # Sa SECTION montée dans un panneau de la page — le sien, ou une brique composée où un lâcher
        # sur une autre brique l'a imbriquée (marche 4, 2026-12-21 : la grammaire vaut pour la palette).
        return page.evaluate("(id) => { const s = document.querySelector(`.wama-brick-section[data-slot='${id}']`);"
                             " const el = s && s.closest('.grid-stack-item');"
                             " const body = s && s.querySelector('.wama-brick-body');"
                             " return !!(el && el.offsetParent && body && body.children.length"
                             " && !el.closest('.wama-brick-parking')); }", slot_id)

    def where(at, slot_id):
        """Où le layout gardé met la brique : sa case, ou la brique composée qui la porte."""
        from wama.common.surfaces import nest_ids
        heads = [h for h, tree in _own_nests(at).items() if slot_id in nest_ids(tree)]
        return f"imbriquée dans « {heads[0]} »" if heads else (at.get('slots') or {}).get(slot_id)

    item = '.wama-palette .wama-palette-item[data-kind="add"]'
    open_page()
    page.click('#wamaLayoutToggle')
    try:
        _show_palette(page)
        page.wait_for_selector(item, state='visible', timeout=8000)
    except Exception as exc:
        verdict(False, f"disposition modifiable : la palette ne propose rien à ajouter ({exc})")
        return
    slot_id = page.get_attribute(item, 'data-id')
    key = slot_id.split('-', 1)[1]
    verdict(True, f"la palette propose « {key} »")
    page.click(f'{item}[data-id="{slot_id}"] [data-palette="place"]')
    page.wait_for_timeout(1500)
    at = kept()
    verdict(mounted(slot_id) and at.get('added') == [key],
            f"un clic pose « {key} », montée, gardée ({at.get('added')})")
    open_page()
    verdict(mounted(slot_id), f"rechargée, la page porte « {key} »")
    if page.evaluate(_GRID_STATE_JS)['frozen']:      # la disposition modifiable se garde, figée aussi
        page.click('#wamaLayoutToggle')
        page.wait_for_timeout(900)
    try:
        page.locator(f'.grid-stack-item[data-panel="{slot_id}"] '
                     '.wama-brick-layout-tools button[title^="Retirer"]').first.click()
    except Exception as exc:
        verdict(False, f"« {key} » : aucune croix pour la retirer ({exc})")
        return
    at = kept()
    offered = page.is_visible(f'{item}[data-id="{slot_id}"]')
    verdict(not mounted(slot_id) and not at.get('added') and not at.get('removed') and offered,
            f"retirée, elle n'est plus ajoutée et la palette la repropose ({at}, proposée : {offered})")
    start = page.locator(f'{item}[data-id="{slot_id}"] .wama-palette-text').bounding_box()
    grid = page.locator('.wama-surface-grid').first.bounding_box()
    page.mouse.move(start['x'] + 20, start['y'] + 8)
    page.mouse.down()
    # Dans le cadre de la page (la grille peut descendre sous le pied, où rien ne se pose).
    end = (grid['x'] + grid['width'] * 0.6, min(grid['y'] + grid['height'] - 20, page.viewport_size['height'] - 140))
    for step in range(1, 11):
        page.mouse.move(start['x'] + 20 + (end[0] - start['x'] - 20) * step / 10,
                        start['y'] + 8 + (end[1] - start['y'] - 8) * step / 10)
        page.wait_for_timeout(40)
    page.mouse.up()
    page.wait_for_timeout(1500)
    at = kept()
    verdict(mounted(slot_id) and at.get('added') == [key],
            f"glissée sur la page, « {key} » revient ({at.get('added')}, {where(at, slot_id)})")
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    at = kept()
    verdict(not mounted(slot_id) and not at.get('added'),
            f"« Disposition par défaut » la retire ({at.get('added')})")
    _palette_grammar_gestures(page, item, slot_id, key, surface, kept, mounted, verdict)
    _windowed_palette_gestures(page, item, slot_id, key, kept, mounted, verdict)
    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdict(not shown, f"aucune erreur JS ({shown[:3]})")


def _palette_grammar_gestures(page, item, slot_id, key, surface, kept, mounted, verdict):
    """La palette suit la MÊME grammaire que le glisser d'un panneau (Fabien, 2026-12-22 : « depuis la
    palette, le comportement est le même : on peut placer une brique sur un bord, à côté, au centre,
    etc. Toujours les mêmes gestes universels et uniformes dans tout wama ») : tirée de la palette et
    lâchée sur le bord intérieur droit d'une brique de la page, les deux côte à côte en une brique
    composée — et sur leur bord bas commun, la bande partagée (`_shared_band_gestures`) ; au centre,
    dedans, dessous ; dans la zone du bord haut du cadre, épinglée en haut —
    chaque fois annoncée avant le lâcher. « Disposition par défaut » la retire entre deux gestes."""
    from wama.common.surfaces import nest_ids

    def composed(at, head):
        tree = _own_nests(at).get(head)
        return nest_ids(tree) if tree else []

    def drag_from_palette(to):
        _show_palette(page)                                  # « Par défaut » rend l'explorateur
        start = page.locator(f'{item}[data-id="{slot_id}"] .wama-palette-text').bounding_box()
        page.mouse.move(start['x'] + 20, start['y'] + 8)
        page.mouse.down()
        page.mouse.move(to[0], to[1], steps=14)
        page.wait_for_timeout(250)
        shown = page.evaluate(_DROP_SHOWN_JS)
        page.mouse.up()
        page.wait_for_timeout(1500)
        return shown

    def reset():
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        return kept()

    # Une fenêtre haute : la brique visée se voit entière, et son bord intérieur droit loin du bord
    # du cadre (sinon la zone du bord du cadre l'emporte — reste de la marche 4, `WAMA_VOLETS §3-ter`).
    page.set_viewport_size({'width': 1500, 'height': 2600})
    page.wait_for_timeout(600)
    try:
        frame = page.evaluate(_FRAME_BOX_JS)
        target, box = None, None
        for slot in surface.slots:
            if slot.zone != 'grid':
                continue
            b = page.evaluate(_SECTION_BOX_JS, slot.id)
            if (b and b['w'] >= 240 and b['h'] >= 120 and frame['x'] + frame['w'] - (b['x'] + b['w']) >= 80
                    and b['y'] + b['h'] < frame['y'] + frame['h'] - 80):
                target, box = slot.id, b
                break
        if not target:
            verdict(False, "palette : aucune brique de la page assez loin du bord du cadre pour y imbriquer")
            return
        shown = drag_from_palette((box['x'] + box['w'] * 0.85, box['y'] + box['h'] * 0.5))
        at = kept()
        verdict(shown.get('hint') and 'Imbriquer à droite de' in shown.get('chip', '')
                and composed(at, target) == [target, slot_id]
                and 'columns' in _own_nests(at).get(target, {})
                and at.get('added') == [key] and mounted(slot_id),
                f"tirée de la palette sur le bord droit de « {target} » : côte à côte en une brique "
                f"composée ({shown}, {at.get('nests')}, {at.get('added')})")
        _shared_band_gestures(page, target, slot_id, surface, kept, verdict, drag_from_palette, reset)
        at = reset()
        box = page.evaluate(_SECTION_BOX_JS, target)
        shown = drag_from_palette((box['x'] + box['w'] * 0.5, box['y'] + box['h'] * 0.5))
        at = kept()
        verdict(shown.get('hint') and 'Imbriquer dans' in shown.get('chip', '')
                and composed(at, target) == [target, slot_id]
                and 'rows' in _own_nests(at).get(target, {})
                and at.get('added') == [key] and mounted(slot_id),
                f"tirée de la palette au centre de « {target} » : dedans, dessous "
                f"({shown}, {at.get('nests')}, {at.get('added')})")
        at = reset()
        frame = page.evaluate(_FRAME_BOX_JS)
        shown = drag_from_palette((frame['x'] + frame['w'] / 2, frame['y'] + 8))
        at = kept()
        verdict(shown.get('zone') == 'top' and 'haut' in shown.get('chip', '')
                and at.get('docked') == {'top': [[slot_id]]} and at.get('added') == [key],
                f"tirée de la palette dans la zone du bord haut : épinglée en haut "
                f"({shown}, {at.get('docked')}, {at.get('added')})")
        # Rendue à la page par son épingle, puis retirée : la suite part de la disposition déclarée.
        page.locator(f'.wama-brick-section[data-slot="{slot_id}"] > .wama-brick-head '
                     'button:has(i.fa-thumbtack)').first.click()
        page.locator('.wama-card-menu button.wama-cm-item', has_text='Dans la page').first.click()
        kept()
        at = reset()
        verdict(not mounted(slot_id) and not at.get('added') and not at.get('docked')
                and not _own_nests(at),
                f"rendue à la page puis « Disposition par défaut » : retirée, rien d'épinglé ni de "
                f"composé ({at})")
        _added_head_gestures(page, item, slot_id, target, surface, kept, reset, verdict)
    except Exception as error:
        verdict(False, f"palette, gestes de la grammaire interrompus : {type(error).__name__} — "
                       f"{(str(error).splitlines() or [''])[0][:200]}")
    finally:
        page.set_viewport_size({'width': 1500, 'height': 1000})
        page.wait_for_timeout(600)


def _added_head_gestures(page, item, slot_id, target, surface, kept, reset, verdict):
    """Une brique AJOUTÉE qui porte un panneau, puis retirée (revérification du 2026-12-22) : le reste
    garde la place du panneau, au serveur et au rechargement — il la perdait avec sa tête."""
    from wama.common.surfaces import nest_ids
    other = next((s.id for s in surface.slots if s.zone == 'grid' and s.id != target), None)
    call = lambda name, *args: page.evaluate(_CALL_JS, [name, list(args)])
    _show_palette(page)
    page.click(f'{item}[data-id="{slot_id}"] [data-palette="place"]')
    kept()
    done = [call('nest', target, slot_id, 'bottom'), call('nest', other, target, 'bottom'),
            call('move', slot_id, {'zone': 'grid', 'x': 6, 'y': 0, 'w': 30, 'h': 40})]
    before = kept()
    page.locator(f'.wama-brick-section[data-slot="{slot_id}"] > .wama-brick-head '
                 'button[title^="Retirer"]').first.click()
    at = kept()
    place = (at.get('slots') or {}).get(target) or {}
    page.reload(wait_until='load')
    page.wait_for_timeout(1500)
    shown = (page.evaluate(_NEST_STATE_JS)['panels'].get(target) or {}).get('sections')
    live = page.evaluate('() => window.WamaLayout.page().places()').get(target) or {}
    verdict(done == [True] * 3 and list(_own_nests(before)) == [slot_id] and not at.get('added')
            and {k: nest_ids(v) for k, v in _own_nests(at).items()} == {target: [target, other]}
            and (place.get('x'), place.get('w')) == (6, 30) == (live.get('x'), live.get('w'))
            and shown == [target, other],
            f"la tête AJOUTÉE d'un panneau retirée : le reste garde sa place, rechargé aussi ({done}, "
            f"{at.get('nests')}, {place} → {live}, {shown})")
    reset()


def _shared_band_gestures(page, target, slot_id, surface, kept, verdict, drag_from_palette, reset):
    """La BANDE PARTAGÉE d'un bord commun (décision de Fabien du 2026-12-22, sa proposition 1) : la
    brique de la palette posée à droite de `target`, son bord bas est AUSSI celui de la brique
    composée — un panneau de la page lâché tout au bord se pose sous les deux, lâché plus haut dans la
    bande, sous elle seule. Chaque fois annoncé par la pastille, qui nomme la brique qui reçoit."""
    from wama.common.surfaces import nest_ids
    others = [s.id for s in surface.slots if s.zone == 'grid' and s.id != target
              and page.is_visible(f'.grid-stack > .grid-stack-item[data-panel="{s.id}"] .wama-brick-title')]
    if not others:
        verdict(False, "bande partagée : aucun autre panneau dans la page témoin")
        return
    other = others[0]
    outer_title = ' + '.join(page.evaluate(_MARK_SECTION_JS, i) for i in (target, slot_id))
    inner_title = page.evaluate(_MARK_SECTION_JS, slot_id)
    for outer in (True, False):
        if not outer:                               # la même composition, de nouveau
            reset()
            box = page.evaluate(_SECTION_BOX_JS, target)
            drag_from_palette((box['x'] + box['w'] * 0.85, box['y'] + box['h'] * 0.5))
            kept()
            # Chacune demande la hauteur qu'elle aurait seule (2026-12-23) : l'ajoutée, moins haute, ne
            # fait pas grandir le panneau qui la reçoit.
            grown = page.evaluate(_SECTION_BOX_JS, target)['h'] - box['h']
            verdict(abs(grown) <= 12, f"une brique de la palette posée à côté ne change pas la hauteur du "
                                      f"panneau qui la reçoit ({box['h']} px, {grown:+} px)")
        box = page.evaluate(_SECTION_BOX_JS, slot_id)
        band = min(box['h'] / 2, max(0.25 * box['h'], 16 * 2))
        title = page.locator(f'.wama-brick-section[data-slot="{other}"] > .wama-brick-head '
                             '.wama-brick-title').first.bounding_box()
        page.mouse.move(title['x'] + 4, title['y'] + title['height'] / 2)
        page.mouse.down()
        page.mouse.move(box['x'] + box['w'] * 0.5, box['y'] + box['h'] - (4 if outer else band * 0.75), steps=14)
        page.wait_for_timeout(250)
        shown = page.evaluate(_DROP_SHOWN_JS)
        page.mouse.up()
        at = kept()
        tree = _own_nests(at).get(target) or {}
        if outer:
            ok = (f'en dessous de « {outer_title} »' in shown.get('chip', '')
                  and [nest_ids(part) for part in tree.get('rows', [])] == [[target, slot_id], [other]])
            text = f"au bord bas commun, tout au bord : « {other} » sous la brique composée"
        else:
            ok = (f'en dessous de « {inner_title} »' in shown.get('chip', '')
                  and [nest_ids(part) for part in tree.get('columns', [])] == [[target], [slot_id, other]])
            text = f"au même bord, plus haut dans la bande : « {other} » sous la brique fille seule"
        verdict(ok, f"{text} ({shown}, {at.get('nests')})")
        if outer and ok:
            _member_level_gestures(page, target, slot_id, other, outer_title, inner_title, kept, verdict)


def _member_level_gestures(page, target, slot_id, other, outer_title, inner_title, kept, verdict):
    """Une brique FILLE se déplace d'un NIVEAU par son titre (décision de Fabien du 2026-12-22 :
    « déplacer une brique fille pour la placer directement au niveau supérieur ou inférieur ») : sous
    la brique composée, `other` lâché au centre de la brique de la palette y DESCEND (dedans, sous
    elle) ; lâché tout au bord bas de `target`, il REMONTE sous toute la composition. La même
    grammaire que tout lâcher, la pastille annonçant la brique qui reçoit."""
    from wama.common.surfaces import nest_ids

    def drag_member(to):
        title = page.locator(f'.wama-brick-section[data-slot="{other}"] > .wama-brick-head '
                             '.wama-brick-title').first.bounding_box()
        page.mouse.move(title['x'] + 4, title['y'] + title['height'] / 2)
        page.mouse.down()
        page.mouse.move(to[0], to[1], steps=14)
        page.wait_for_timeout(250)
        shown = page.evaluate(_DROP_SHOWN_JS)
        page.mouse.up()
        at = kept()
        return shown, _own_nests(at).get(target) or {}, at

    box = page.evaluate(_SECTION_BOX_JS, slot_id)
    shown, tree, at = drag_member((box['x'] + box['w'] * 0.5, box['y'] + box['h'] * 0.5))
    verdict(f'Imbriquer dans « {inner_title} »' in shown.get('chip', '')
            and [nest_ids(part) for part in tree.get('columns', [])] == [[target], [slot_id, other]],
            f"une brique fille tirée par son titre au centre d'une sœur : elle DESCEND d'un niveau, "
            f"dedans ({shown}, {at.get('nests')})")
    box = page.evaluate(_SECTION_BOX_JS, target)
    shown, tree, at = drag_member((box['x'] + box['w'] * 0.5, box['y'] + box['h'] - 4))
    up = (f'en dessous de « {outer_title} »' in shown.get('chip', '')
          and [nest_ids(part) for part in tree.get('rows', [])] == [[target, slot_id], [other]])
    verdict(up, f"la même, lâchée tout au bord bas de sa mère : elle REMONTE d'un niveau, sous la brique "
                f"composée ({shown}, {at.get('nests')})")
    if up:
        _fold_gestures(page, target, slot_id, other, kept, verdict)


#: Le repli d'une brique composée de tête `head` : sa SOUS-composition côte à côte, repliée ou non,
#: sa hauteur, et pour chaque brique `ids` sa réduction, sa largeur, son titre et son corps montrés.
_FOLD_STATE_JS = """([head, ids]) => {
    const shell = document.querySelector('.grid-stack-item[data-panel="' + head + '"]');
    if (!shell) return null;
    const sub = shell.querySelector('.wama-brick-nest.is-columns:not([data-nest-path=""])');
    const content = shell.querySelector('.grid-stack-item-content');
    const out = {folded: !!(sub && sub.classList.contains('is-reduced')), sub: sub ? sub.offsetHeight : 0,
                 width: content ? content.clientWidth : 0, bricks: {}};
    ids.forEach(id => {
        const s = shell.querySelector('.wama-brick-section[data-slot="' + id + '"]');
        if (!s) return;
        const h = s.querySelector(':scope > .wama-brick-head'), b = s.querySelector(':scope > .wama-brick-body');
        out.bricks[id] = {reduced: s.classList.contains('is-reduced'), w: s.offsetWidth,
                          head: h ? h.offsetHeight : 0, body: b ? b.offsetHeight : 0};
    });
    return out; }"""

#: Une brique par son geste NOMMÉ (`WamaLayout.page()`, celui de l'assistant) : `[name, id, place]`,
#: la place lue de sa place actuelle et complétée de `place`.
_NAMED_GESTURE_JS = """([name, id, place]) => {
    const lay = window.WamaLayout && window.WamaLayout.page();
    if (!lay) return false;
    if (name === 'unnest') return !!lay.unnest(id);
    const at = lay.places()[id] || {};
    return !!lay.move(id, Object.assign({zone: 'grid', x: at.x || 0, y: at.y || 0}, place)); }"""


def _fold_gestures(page, target, slot_id, other, kept, verdict):
    """Une SOUS-COMPOSITION dont toutes les briques sont réduites se replie à leurs titres, qui
    restent visibles (décision de Fabien du 2026-12-22 : « il faut toujours laisser les onglets de ses
    filles repliées visibles ») : `other` sorti, agrandi, reposé sous la brique composée (chacune garde
    sa hauteur), puis le panneau ramené à une hauteur où la part côte à côte tombe sous le minimum —
    elle ne garde que la hauteur de ses titres, chacun à sa part de la largeur ; `other` prend le reste."""
    from wama.common.surfaces import nest_ids
    page.evaluate(_NAMED_GESTURE_JS, ['unnest', other, {}])
    kept()
    # Haute, pour qu'il lui reste de la place sous des titres hauts (celui de l'image : 122 px à
    # 306 px de large, mesuré le 2026-12-22).
    page.evaluate(_NAMED_GESTURE_JS, ['move', other, {'h': 160}])
    kept()
    box = page.evaluate(_SECTION_BOX_JS, target)
    title = page.locator(f'.wama-brick-section[data-slot="{other}"] > .wama-brick-head '
                         '.wama-brick-title').first.bounding_box()
    page.mouse.move(title['x'] + 4, title['y'] + title['height'] / 2)
    page.mouse.down()
    page.mouse.move(box['x'] + box['w'] * 0.5, box['y'] + box['h'] - 4, steps=14)
    page.wait_for_timeout(250)
    page.mouse.up()
    at = kept()
    tree = _own_nests(at).get(target) or {}
    parts = tree.get('rows', [])
    sizes = [part.get('size') or 0 for part in parts]
    if [nest_ids(part) for part in parts] != [[target, slot_id], [other]] or len(sizes) != 2 or not all(sizes):
        verdict(False, f"repli : la brique composée à replier ne s'est pas formée ({at.get('nests')})")
        return
    # `other` a une hauteur choisie, servie d'abord : la part côte à côte n'a plus que celle d'un titre
    # (46 px, sous le minimum de 69 px), `other` a le reste — la hauteur du panneau, en rangées.
    row = page.evaluate('() => window.WamaLayout.ROW_HEIGHT') or 11.5
    rows = round(200 / row)
    page.evaluate(_NAMED_GESTURE_JS, ['move', target, {'h': rows}])
    kept()
    got = page.evaluate(_FOLD_STATE_JS, [target, [target, slot_id, other]]) or {}
    bricks = got.get('bricks') or {}
    pair = [bricks.get(i) or {} for i in (target, slot_id)]
    rest = bricks.get(other) or {}
    tallest = max([b.get('head', 0) for b in pair] or [0])
    verdict(got.get('folded') and all(b.get('reduced') and b.get('head', 0) > 0 and b.get('body') == 0 for b in pair)
            and 0 < got.get('sub', 0) <= tallest + 3 and rest.get('body', 0) > 0 and not rest.get('reduced'),
            f"une sous-composition toute réduite se replie à ses titres, visibles ; la sœur prend le reste "
            f"({rows} rangées, poids {sizes}, {got})")
    verdict(all(b.get('w', 0) >= 0.3 * got.get('width', 0) > 0 for b in pair),
            f"repliées côte à côte, chacune garde sa part de la largeur ({got})")
    # Les titres de la page témoin sont LARGES (leurs outils les remplissent) : la largeur gardée s'y
    # voit mal. La même composition à titres COURTS, montée un instant dans la page, avec sa feuille
    # servie (mesuré le 2026-12-22 : sans la règle, 25 et 24 px au lieu de 300).
    short = page.evaluate(_FOLD_SHORT_TITLES_JS) or []
    verdict(len(short) == 2 and all(w >= 250 for w in short),
            f"repliées côte à côte à titres courts, chacune garde sa part de la largeur ({short} px sur 600)")


#: Une brique composée minimale, montée un instant dans la page : deux briques réduites côte à côte,
#: titres d'une lettre, sous-composition repliée ; rend leurs largeurs, puis se retire.
_FOLD_SHORT_TITLES_JS = """() => {
    const host = document.createElement('div');
    host.style.cssText = 'position:absolute;left:-10000px;top:0;width:600px;height:400px;display:flex';
    host.className = 'grid-stack-item wama-brick-shell';
    const brick = (id, reduced, weight) => '<div class="wama-brick-section' + (reduced ? ' is-reduced' : '')
        + '" data-probe="' + id + '" style="--wama-nest-weight:' + weight + '"><div class="wama-brick-head">'
        + '<span class="wama-brick-title">' + id + '</span></div><div class="wama-brick-body">x</div></div>';
    host.innerHTML = '<div class="grid-stack-item-content" style="display:flex;flex:1">'
        + '<div class="wama-brick-nest is-rows" data-nest-path="" style="flex:1">'
        + '<div class="wama-brick-nest is-columns is-reduced" data-nest-path="0" style="--wama-nest-weight:1">'
        + brick('A', true, 1) + brick('B', true, 1) + '</div>' + brick('C', false, 3) + '</div></div>';
    document.body.appendChild(host);
    const out = ['A', 'B'].map(id => host.querySelector('[data-probe="' + id + '"]').offsetWidth);
    host.remove();
    return out; }"""


#: Le glisser NATIF d'une fenêtre à l'autre, rejoué par ses événements — un navigateur piloté ne
#: traîne pas un pointeur d'une fenêtre à l'autre : `dragstart` sur la brique dans la fenêtre de la
#: palette, `dragenter`/`dragover` puis `drop` sur la page, au point visé. Ce que le rejeu ne fait
#: pas, il le VÉRIFIE : la brique est glissable et rien n'empêche le navigateur de lancer le
#: glisser (un `pointerdown` ou un `mousedown` retenu le tuerait). Une zone de dépôt de fichiers
#: sous le point ne doit ni s'allumer ni prendre la brique (`stopPropagation` à la capture).
_CARRY_JS = """([id, x, y]) => {
    const doc = WamaBrickPalette.windowed().document;
    const li = doc.querySelector(`.wama-palette-item[data-id="${id}"]`);
    if (!li || li.getAttribute('draggable') !== 'true') return 'pas glissable';
    for (const Kind of [PointerEvent, MouseEvent]) {
        const down = new Kind(Kind === PointerEvent ? 'pointerdown' : 'mousedown',
                              {bubbles: true, cancelable: true, button: 0});
        li.dispatchEvent(down);
        if (down.defaultPrevented) return `${down.type} retenu : le navigateur ne lancerait pas le glisser`;
        li.dispatchEvent(new Kind(Kind === PointerEvent ? 'pointerup' : 'mouseup', {bubbles: true, button: 0}));
    }
    const data = new DataTransfer();
    li.dispatchEvent(new DragEvent('dragstart', {bubbles: true, cancelable: true, dataTransfer: data}));
    const at = document.elementFromPoint(x, y) || document.body;
    at.dispatchEvent(new DragEvent('dragenter', {bubbles: true, cancelable: true, dataTransfer: data,
                                                 clientX: x, clientY: y}));
    for (const step of [0.5, 1]) {
        at.dispatchEvent(new DragEvent('dragover', {bubbles: true, cancelable: true, dataTransfer: data,
                                                    clientX: x * step, clientY: y}));
    }
    at.dispatchEvent(new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: data,
                                            clientX: x, clientY: y}));
    li.dispatchEvent(new DragEvent('dragend', {bubbles: true, dataTransfer: data}));
    return 'glissée'; }"""


def _windowed_palette_gestures(page, item, slot_id, key, kept, mounted, verdict):
    """La palette dans SA fenêtre (2026-12-05, `WAMA_VOLETS §3-ter` marche ④) — celle de toute brique, par
    l'épingle de son titre, depuis le 2026-12-25 : elle y part et l'explorateur reprend le volet ; un clic y
    pose la brique ; sa croix la retire ; un glisser d'une fenêtre à l'autre la pose sur la page ; la fenêtre
    fermée, la palette retrouve son onglet."""
    _show_palette(page)
    try:
        page.click('.wama-brick-section[data-slot="brick_palette"] > .wama-brick-head .wama-brick-dock')
        with page.context.expect_page(timeout=8000) as opened:
            page.locator('.wama-card-menu button.wama-cm-item', has_text='Dans une autre fenêtre').first.click()
        win = opened.value
        win.wait_for_selector(item, state='visible', timeout=8000)
    except Exception as exc:
        verdict(False, f"la palette ne part pas dans sa fenêtre ({exc})")
        return
    state = page.evaluate("() => ({windowed: !!WamaBrickPalette.windowed(), inPage: !!document.querySelector('.wama-palette')})")
    side = page.evaluate(_SIDE_TABS_JS)['left']
    verdict(state == {'windowed': True, 'inPage': False} and not side['tabs'] and not side['front'],
            f"la palette part dans sa fenêtre, l'explorateur reprend le volet ({state}, {side})")
    win.click(f'{item}[data-id="{slot_id}"] [data-palette="place"]')
    page.wait_for_timeout(1500)
    at = kept()
    verdict(mounted(slot_id) and at.get('added') == [key],
            f"dans sa fenêtre, un clic pose « {key} » ({at.get('added')})")
    page.locator(f'.wama-brick-section[data-slot="{slot_id}"] > .wama-brick-head '
                 'button[title^="Retirer"]').first.click()
    at = kept()
    verdict(not mounted(slot_id) and not at.get('added') and not win.is_closed(),
            f"sa croix la retire de nouveau, avant de la glisser ({at.get('added')})")
    grid = page.locator('.wama-surface-grid').first.bounding_box()
    point = (grid['x'] + grid['width'] * 0.6,
             min(grid['y'] + grid['height'] - 20, page.viewport_size['height'] - 140))
    carried = page.evaluate(_CARRY_JS, [slot_id, point[0], point[1]])
    page.wait_for_timeout(1500)
    at = kept()
    verdict(carried == 'glissée' and mounted(slot_id) and at.get('added') == [key],
            f"glissée de la fenêtre sur la page, « {key} » s'y pose ({carried}, {at.get('added')})")
    win.close()
    page.wait_for_timeout(900)
    back, side = page.evaluate("() => !!WamaBrickPalette.windowed()"), page.evaluate(_SIDE_TABS_JS)['left']
    verdict(not back and side['front'] == ['brick_palette'],
            f"la fenêtre fermée, la palette retrouve son onglet ({side})")
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.wait_for_timeout(900)


def _compared(places: dict) -> dict:
    """Des places telles qu'on les COMPARE à la disposition déclarée : dans la colonne du volet, la
    hauteur d'un panneau est celle de son CONTENU, jamais la déclarée (la règle que
    `check_panel_fit` tient) — elle ne se compare donc pas. Vu le 2026-11-29, première surface du
    scénario à déclarer un emplacement au volet (les réglages du floutage de l'anonymizer). La
    marque « réglée à la main » (`sized`) n'est pas une place."""
    return {key: ({**_unsized(place), 'h': None} if place.get('zone') == 'panel' else _unsized(place))
            for key, place in (places or {}).items()}


def _unsized(place) -> dict:
    """Une place sans la marque « réglée à la main » (`sized`, gardée au volet puis au centre)."""
    return {k: v for k, v in (place or {}).items() if k != 'sized'}


def _shown(declared: dict, places: dict) -> dict:
    """La disposition déclarée RESTREINTE aux panneaux montrés. Un panneau dont le contenu s'est
    retiré (l'historique d'une card qui n'a pas de version, 2026-12-15) sort de sa zone et y
    revient à SA place : il n'est pas dans les places montrées, et sa place se vérifie par la
    PARITÉ (`describe` compte les places des panneaux cachés, `fromStored` aussi)."""
    return {key: place for key, place in declared.items() if key in (places or {})}


def _layout_gestures(page, url, surface, declared, stored, verdict, errors):
    """Les gestes de `check_surface_layout`, dans l'ordre ; un geste qui ne peut plus se faire
    (bouton inactif, page qui ne monte pas) est un verdict rouge, pas une exception."""

    def open_page():
        page.goto(url, wait_until='load', timeout=45000)
        page.wait_for_selector('#wamaLayoutToggle', timeout=20000)
        page.wait_for_timeout(800)
        return page.evaluate(_GRID_STATE_JS)

    def settle():
        page.wait_for_timeout(900)                   # la garde part 300 ms après le geste
        _saved(page)                                 # … et arrive plus tard sur une machine chargée
        return _in_plain_thread(stored)

    try:
        state = open_page()
        # Verrouillée, elle se retaille (décision de Fabien du 2026-12-24) : la grille n'est plus inerte.
        verdict(state['loose'] and state['frozen'] and state['handles'] > 0
                and state['freezeText'] == 'Modifier la disposition'
                and _compared(state['places']) == _compared(_shown(declared, state['places']))
                and state['parity'],
                f"ouverture : verrouillée, disposition déclarée, montrée telle que gardée ({state})")
        # L'explorateur (2026-12-24, marche 5) : celui de toute page — à sa place tant que rien n'est disposé.
        at_home = page.evaluate(_EXPLORER_JS)
        verdict(at_home['marked'] and not any(brick for _kind, brick in at_home['marked']),
                f"jamais disposée, la page garde son explorateur tel quel ({at_home['marked']})")

        page.click('#wamaLayoutToggle')
        state = page.evaluate(_GRID_STATE_JS)
        kept = settle() or {}
        verdict(state['loose'] and not state['frozen'] and state['handles'] > 0
                and state['bareHeads'] > 0 and not state['resetDisabled'] and kept.get('frozen') is False,
                f"« Modifier » : la main est rendue ({state}, {kept})")
        page.evaluate(_AT_REST_JS)
        _explorer_gestures(page, verdict)

        moved_id = surface.slots[0].id
        target = dict(declared[moved_id], h=declared[moved_id]['h'] + 2)
        page.evaluate(_MOVE_JS, [moved_id, target])
        kept = settle() or {}
        # Une hauteur donnée est réglée à la main, gardée comme telle (au centre aussi, 2026-12-19).
        verdict((kept.get('slots') or {}).get(moved_id) == dict(target, sized=True) and not kept.get('frozen'),
                f"panneau agrandi → gardé au serveur, sa hauteur réglée à la main ({kept})")

        to_panel = next(s.id for s in surface.slots if s.brick == 'card_history')
        moved = page.evaluate(_TO_PANEL_JS, [to_panel, declared[to_panel]['h']])
        kept = settle() or {}
        in_panel = (kept.get('slots') or {}).get(to_panel) or {}
        verdict(moved and in_panel.get('zone') == 'panel' and (in_panel.get('x'), in_panel.get('w')) == (0, 1)
                and page.evaluate(_MOVED_JS, to_panel) == 'panel',
                f"panneau passé dans la colonne du volet → gardé avec sa zone, même élément ({in_panel})")
        page.wait_for_timeout(400)
        fitted = page.evaluate(_FITTED_JS, to_panel)
        verdict(fitted and fitted['hidden'] <= 1 and 0 <= fitted['slack'] < 46,
                f"dans le volet, il est à la hauteur de son contenu, sans défiler ({fitted})")

        page.click('#wamaLayoutToggle')
        state = page.evaluate(_GRID_STATE_JS)
        kept = settle() or {}
        verdict(state['loose'] and state['frozen'] and state['handles'] > 0
                and state['bareHeads'] == 0 and state['resetDisabled']
                and state['freezeText'] == 'Modifier la disposition' and kept.get('frozen') is True,
                f"« Figer » : les deux zones figées, titres sans outils masqués ({state}, {kept})")

        state = open_page()
        verdict(state['loose'] and state['frozen'] and _unsized(state['places'].get(moved_id)) == target
                and (state['places'].get(to_panel) or {}).get('zone') == 'panel' and state['parity'],
                f"rechargement : toujours figée, places et zone gardées, montrées telles que "
                f"gardées ({state['places']}, parité {state['parity']})")
        page.evaluate(_SECTIONS_SETTLED_JS)          # ses arbres se chargent, ses briques les suivent
        page.evaluate(_AT_REST_JS)
        again = page.evaluate(_EXPLORER_JS)
        verdict(again['marked'] and all(kind == brick for kind, brick in again['marked']) and not again['inner'],
                f"disposée, la page s'ouvre avec son explorateur en briques ({again['marked']})")

        page.click('#wamaLayoutToggle')
        settle()
        page.evaluate("(id) => { const el = window.WamaLayout.page().elementOf(id); "
                      "if (el) el.dataset.smokeMoved = id; }", to_panel)
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        state = page.evaluate(_GRID_STATE_JS)
        kept = settle() or {}
        verdict(_compared(state['places']) == _compared(_shown(declared, state['places']))
                and kept.get('slots') is None
                and state['parity']
                and page.evaluate(_MOVED_JS, to_panel) == declared[to_panel]['zone'],
                f"« Disposition par défaut » : la disposition déclarée, gardée vide, le panneau "
                f"rendu à sa zone sans être remonté ({kept})")

        page.click('#wamaLayoutToggle')
        settle()
        _locked_gestures(page, verdict, moved_id)
        page.click('#wamaLayoutToggle')
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        page.click('#wamaLayoutToggle')                      # figée au défaut : plus rien de gardé
        settle()
        _closed_page(page, url, verdict)

        open_page()
        page.evaluate(_SECTIONS_SETTLED_JS)
        asleep = page.evaluate(_EXPLORER_JS)['marked']
        first = '#filemanager-sidebar [data-wama-brick="binders"]'
        _pull_loose(page, first, 's', 58)
        woken = page.evaluate(_EXPLORER_JS)['marked']
        sized = ((settle() or {}).get('slots') or {}).get('binders') or {}
        verdict(asleep and not any(brick for _kind, brick in asleep) and all(kind == brick for kind, brick in woken)
                and sized.get('sized') and page.evaluate('() => window.WamaLayout.page().frozen()'),
                f"cadenas fermé, une section de l'explorateur se retaille : il passe en briques ({asleep} → {woken}, {sized})")
        page.click('#wamaLayoutToggle')
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        settle()
        page.evaluate(_MOVE_JS, [moved_id, target])
        kept_wide = settle()
        page.set_viewport_size({'width': 600, 'height': 900})
        state = open_page()
        kept = settle()
        verdict(state['columns'] == 1 and kept == kept_wide,
                f"téléphone : une colonne, rien de réécrit ({state['columns']} col., {kept})")
    except Exception as error:
        verdict(False, f"geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:200]}")
    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdict(not shown, f"aucune erreur JS ({shown[:3]})")


#: Ce que la page dit de ses PANNEAUX (2026-10-26) : les briques de chacun (une pile en a
#: plusieurs), son bord épinglé, sa boîte à l'écran ; l'en-tête, le pied, la marge des volets et
#: celle que la page laisse aux bords épinglés.
_NEST_STATE_JS = """() => {
    const panels = {};
    // Par `data-panel` : un panneau ÉPINGLÉ a quitté la grille pour la région de son bord, il n'a
    // plus de nœud gridstack.
    document.querySelectorAll('.grid-stack > .grid-stack-item, .wama-dock-row > .grid-stack-item').forEach(el => {
        const id = el.dataset.panel;
        if (!id) return;
        const r = el.getBoundingClientRect();
        panels[id] = {
            sections: [...el.querySelectorAll('.wama-brick-section')].map(s => s.dataset.slot),
            // Réduites en BANDE (B17, marche 2) : leur hauteur, celle de leur titre montré, leur
            // corps montré ou non.
            reduced: [...el.querySelectorAll('.wama-brick-section.is-reduced')].map(s => s.dataset.slot),
            heights: Object.fromEntries([...el.querySelectorAll('.wama-brick-section')].map(s => {
                const head = s.querySelector(':scope > .wama-brick-head'), body = s.querySelector(':scope > .wama-brick-body');
                return [s.dataset.slot, [s.offsetHeight, head ? head.offsetHeight : 0, body ? body.offsetHeight : 0]]; })),
            // Gardé à l'écran = rangé dans le cadre FIXE des bords (2026-10-27), pas fixe lui-même.
            docked: el.dataset.docked || '', fixed: !!el.closest('.wama-dock-frame')
                && getComputedStyle(el.closest('.wama-dock-frame')).position === 'fixed',
            rect: [r.left, r.top, r.right, r.bottom].map(Math.round)};
    });
    const value = (el, v) => parseFloat(getComputedStyle(el).getPropertyValue(v)) || 0;
    const pageEl = document.querySelector('.wama-surface-page');
    const root = document.querySelector('.wama-surface-grid');
    return {panels: panels, viewport: [innerWidth, innerHeight],
            // Les rangées qu'occupe la grille, lues par l'interface (`places`) : un panneau
            // épinglé n'y est plus.
            rows: (() => { const lay = window.WamaLayout && window.WamaLayout.page();
                           if (!root || !lay) return null; const at = lay.places();
                           return Math.max(0, ...Object.values(at).filter(p => p.zone === 'grid')
                                                    .map(p => p.y + p.h)); })(),
            header: value(document.body, '--fm-header-height') || 50,
            footer: value(document.body, '--fm-footer-height') || 40,
            gutterLeft: value(document.body, '--wama-left-gutter'),
            padLeft: parseFloat(getComputedStyle(pageEl).paddingLeft),
            padBottom: parseFloat(getComputedStyle(pageEl).paddingBottom)}; }"""

#: La GARDE PERMANENTE des bords (2026-10-27, Fabien : « une garde permanente pour ne jamais avoir
#: d'élément masqué par le header ou le pied de page », et la même pour les volets) : la zone
#: sûre se MESURE sur les éléments réels — l'en-tête, le pied, chaque volet affiché —, jamais sur
#: les variables que le cadre lit (une variable fausse passerait alors des deux côtés). Chaque
#: panneau épinglé doit y tenir, et aucune de ses briques n'être écrasée sous son titre (la
#: bande retombée à une cellule, 46 px, après « Détacher » : le défaut relevé ce jour-là).
_SAFE_AREA_JS = """() => {
    const box = sel => {
        const el = document.querySelector(sel);
        if (!el || getComputedStyle(el).display === 'none') return null;
        const r = el.getBoundingClientRect();
        return r.width && r.height ? r : null;
    };
    const header = box('nav.wama-header'), footer = box('body > footer');
    const left = box('#filemanager-sidebar'), right = box('#wama-right-panel');
    const safe = {top: header ? header.bottom : 0, bottom: footer ? footer.top : innerHeight,
                  left: 0, right: innerWidth};
    // Chaque volet affiché retire la place qu'il prend au bord où il EST (2026-12-24 : tout bord).
    [left, right].filter(Boolean).forEach(r => {
        if (r.width > r.height * 1.5 && r.width > innerWidth / 2) {
            if (r.top < innerHeight / 2) safe.top = Math.max(safe.top, r.bottom);
            else safe.bottom = Math.min(safe.bottom, r.top);
        } else if (r.left < innerWidth / 2) safe.left = Math.max(safe.left, r.right);
        else safe.right = Math.min(safe.right, r.left);
    });
    const faults = [];
    // Ce qui se VOIT d'un panneau épinglé est sa région (une bande trop haute y défile) : c'est
    // elle qui doit tenir dans la zone sûre.
    document.querySelectorAll('.wama-dock-region').forEach(region => {
        if (!region.children.length) return;
        const r = region.getBoundingClientRect();
        if (r.top < safe.top - 1 || r.bottom > safe.bottom + 1
                || r.left < safe.left - 1 || r.right > safe.right + 1) {
            faults.push(region.dataset.edge + ' hors de la zone sûre ' + JSON.stringify(
                [r.left, r.top, r.right, r.bottom].map(Math.round)) + ' / ' + JSON.stringify(safe));
        }
    });
    document.querySelectorAll('.wama-dock-row > .grid-stack-item').forEach(el => {
        const sections = [...el.querySelectorAll('.wama-brick-section')];
        const open = sections.filter(s => !s.classList.contains('is-reduced'));
        sections.forEach(s => {
            // Réduite en BANDE (B17, 2026-12-19) : son titre seul, par la règle, tant qu'une autre
            // brique du panneau garde son corps — un panneau tout entier réduit reste un défaut.
            // REPLIÉE à son titre par choix (2026-12-23) : c'est sa hauteur.
            if (s.classList.contains('is-reduced') && (open.length || s.classList.contains('is-collapsed'))) return;
            const head = s.querySelector('.wama-brick-head');
            if (s.clientHeight < (head ? head.offsetHeight : 0) + 20) {
                faults.push(s.dataset.slot + ' écrasée (' + s.clientHeight + ' px)');
            }
        });
    });
    return faults; }"""

#: Le cadre des bords à l'écran (où viser un glisser).
_FRAME_BOX_JS = """() => { const r = document.querySelector('.wama-dock-frame').getBoundingClientRect();
    return {x: r.left, y: r.top, w: r.width, h: r.height}; }"""

#: Ce que montre un glisser en cours : la zone de bord active, le repère (un TRAIT d'insertion pour
#: superposer en onglets, depuis le 2026-12-21), la pastille.
_DROP_SHOWN_JS = """() => {
    const f = document.querySelector('.wama-dock-frame');
    const active = f.querySelector('.wama-dock-zone.is-active');
    const hint = f.querySelector('.wama-dock-hint'), chip = f.querySelector('.wama-dock-chip');
    return {dropping: f.classList.contains('is-dropping'),
            zone: active && getComputedStyle(active).display !== 'none' ? active.dataset.edge : '',
            hint: !!hint && getComputedStyle(hint).display !== 'none',
            line: !!hint && hint.classList.contains('is-line'),
            chip: chip && getComputedStyle(chip).display !== 'none' ? chip.textContent : ''}; }"""

#: Un groupe d'onglets à l'écran (marche 3, 2026-12-21) : ses onglets, l'ouvert, les sections
#: montrées — une seule.
_TABS_SHOWN_JS = """(key) => {
    const el = document.querySelector('.grid-stack-item.wama-brick-tabs[data-panel="' + key + '"]');
    if (!el) return null;
    const active = el.querySelector('.wama-brick-tab.is-active');
    return {tabs: [...el.querySelectorAll('.wama-brick-tab')].filter(t => !t.hidden).map(t => t.dataset.tab),
            active: active ? active.dataset.tab : '',
            shown: [...el.querySelectorAll('.wama-brick-section')].filter(s => s.offsetHeight > 0)
                .map(s => s.dataset.slot)}; }"""

#: Marque une section (titre + corps d'une brique) pour vérifier ensuite que c'est la MÊME.
_MARK_SECTION_JS = """(id) => {
    const s = document.querySelector('.wama-brick-section[data-slot="' + id + '"]');
    if (s) s.dataset.smokeKept = id;
    return s ? s.querySelector('.wama-brick-title').textContent : null; }"""

#: Les outils d'un titre à l'écran : ceux de la pile (calques, flèches, détacher) et l'épingle.
_TOOLS_SHOWN_JS = """(id) => {
    const head = document.querySelector('.wama-brick-section[data-slot="' + id + '"] > .wama-brick-head');
    const shown = el => !!(el && el.offsetParent !== null && !el.hidden);
    return head ? {tools: shown(head.querySelector('.wama-brick-layout-tools')),
                   pin: shown(head.querySelector('.wama-brick-dock'))} : null; }"""

#: Une brique COMPOSÉE à l'écran (marche 4, 2026-12-21) : le sens de sa racine (`.wama-brick-nest`,
#: l'une sous l'autre ou côte à côte) et la place de chacune de ses sections.
_NEST_SHOWN_JS = """(key) => {
    const el = document.querySelector('.grid-stack-item[data-panel="' + key + '"]');
    const nest = el && el.querySelector('.wama-brick-nest');
    if (!nest) return null;
    return {dir: nest.classList.contains('is-columns') ? 'columns' : nest.classList.contains('is-rows') ? 'rows' : '',
            rects: Object.fromEntries([...el.querySelectorAll('.wama-brick-section')].map(s => {
                const r = s.getBoundingClientRect();
                return [s.dataset.slot, [r.left, r.top, r.right, r.bottom].map(Math.round)]; }))}; }"""

#: La boîte d'une section à l'écran (où viser un lâcher DANS une brique de la page).
_SECTION_BOX_JS = """(id) => { const s = document.querySelector('.wama-brick-section[data-slot="' + id + '"]');
    if (!s) return null; const r = s.getBoundingClientRect();
    return {x: r.left, y: r.top, w: r.width, h: r.height}; }"""

#: La place LIBRE à droite du panneau `own` sur sa hauteur (et celle du panneau `moved`, qu'on
#: va y poser), sans compter `moved` — lue au moteur avant le glisser : la largeur que doit prendre
#: la brique composée (décision de Fabien du 2026-12-22).
_ROOM_JS = """([own, moved]) => {
    const node = key => { const el = document.querySelector('.grid-stack-item[data-panel="' + key + '"]');
                          return el && el.gridstackNode; };
    const a = node(own), b = node(moved);
    if (!a || !b || !a.grid) return null;
    const h = Math.max(a.h, b.h), cols = a.grid.getColumn();
    const others = a.grid.engine.nodes.filter(n => n !== a && n !== b && n.y < a.y + h && n.y + n.h > a.y);
    let free = 0;
    for (let c = a.x + a.w; c < cols && !others.some(n => n.x <= c && c < n.x + n.w); c++) free++;
    return {w: a.w, moved: b.w, free: free}; }"""

#: Les sections marquées sont-elles toutes dans un panneau composé ?
_IN_SHELL_JS = """(ids) => ids.every(id => {
    const s = document.querySelector('[data-smoke-kept="' + id + '"]');
    return !!(s && s.closest('.wama-brick-shell')); })"""


#: L'onglet `id` : son nom montré, et le nom de chaque brique qu'il porte.
_TAB_LABEL_JS = """(id) => { const t = document.querySelector('.wama-brick-tab[data-tab="' + id + '"]');
    return t && !t.hidden ? t.textContent : ''; }"""


def _page_void(page, state):
    """Un point dans le VIDE de la page, sous son dernier panneau."""
    frame = page.evaluate(_FRAME_BOX_JS)
    low = max(v['rect'][3] for v in state()['panels'].values()
              if not v['fixed'] and v['rect'][0] < frame['x'] + frame['w'])
    return frame['x'] + frame['w'] * 0.4, min(low + 60, frame['y'] + frame['h'] - 90)


#: Un geste NOMMÉ de l'interface d'agencement (`WamaLayout.CONTRACT`), tel quel : `[nom, arguments]`.
_CALL_JS = '([name, args]) => window.WamaLayout.page()[name](...args)'

#: Les outils qui RANGENT, dans le titre des briques `ids` : flèches, « Détacher », « Imbriquer »,
#: « Sortir cet onglet ».
#: Les onglets du groupe de `id` réduit en bande : écrits à la verticale, dans la largeur de la bande ; sa croix.
_THIN_TABS_JS = """(id) => {
    const s = document.querySelector('.wama-brick-section[data-slot="' + id + '"]'), bar = s.parentElement.querySelector('.wama-brick-tabbar');
    const cross = s.querySelector('.wama-brick-remove'), all = s.parentElement.getBoundingClientRect();
    return {narrow: s.classList.contains('is-narrow'), cross: !!cross && cross.offsetWidth > 0,
            tabs: [...bar.children].map(t => { const r = t.getBoundingClientRect();
                return getComputedStyle(t).writingMode === 'vertical-rl' && r.left >= all.left && r.right <= all.right + 1; })}; }"""


_ARRANGING_TOOLS_JS = """(ids) => ids.reduce((n, id) => n + document.querySelectorAll(
    ['chevron-up', 'chevron-down', 'chevron-left', 'chevron-right', 'object-ungroup', 'object-group', 'right-from-bracket']
        .map(i => '.wama-brick-section[data-slot="' + id + '"] > .wama-brick-head button i.fa-' + i).join()).length, 0)"""


def _interface_gestures(page, state, settle, press, drag, open_page, verdict):
    """L'interface des gestes est COMPLÈTE (Fabien, 2026-12-22 : « parfaitement alignée et complète
    sur tout ce qu'on a fait ») : ce que la main fait a son geste NOMMÉ, qui fait la même chose —
    retailler (les voisines suivent, ou non), insérer, ranger, replacer un onglet, viser une brique
    mère, ouvrir une fenêtre — ; et les défauts de la revérification du même jour : une part à peine
    bougée reste chez elle, un panneau épinglé va où on le lâche, une brique retirée tirée de la
    palette en sort seule, la hauteur réglée d'un groupe se garde, une brique du volet imbriquée garde
    une largeur, un groupe parti dans une fenêtre ne se range pas, rien ne se range sur une colonne."""
    from wama.common.surfaces import nest_ids
    call = lambda name, *args: page.evaluate(_CALL_JS, [name, list(args)])

    def reset():
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        settle('disposition par défaut')

    def said(kept):
        return ({k: v['ids'] for k, v in (kept.get('tabs') or {}).items()},
                {k: nest_ids(v) for k, v in _own_nests(kept).items()})

    def at(kept, *ids):
        slots = kept.get('slots') or {}
        return [tuple((slots.get(i) or {}).get(k) for k in ('x', 'w')) for i in ids]

    reset()
    free = [k for k, v in state()['panels'].items() if not v['fixed'] and v.get('sections') == [k]
            and page.is_visible(f'.grid-stack > .grid-stack-item[data-panel="{k}"] .wama-brick-title')]
    if len(free) < 3:
        verdict(False, f"gestes nommés : moins de trois panneaux libres sur la surface témoin ({free})")
        return
    a, b, c = free[:3]
    names = {i: page.evaluate(_MARK_SECTION_JS, i) for i in (a, b, c)}

    def side_by_side():
        call('move', a, {'zone': 'grid', 'x': 0, 'y': 0, 'w': 24, 'h': 20})
        call('move', b, {'zone': 'grid', 'x': 24, 'y': 0, 'w': 24, 'h': 20})
        return settle('deux panneaux joints')

    # RETAILLER : la voisine jointe suit ; `alone` (Maj) la laisse.
    start = at(side_by_side(), a, b)
    done = [call('resize', a, {'w': 30, 'edge': 'e'})]
    followed = at(settle('retailler, nommé'), a, b)
    done.append(call('resize', a, {'w': 24, 'alone': True}))
    alone = at(settle('retailler seule, nommé'), a, b)
    done.append(call('resize', b, {'w': 24, 'edge': 'w'}))
    joined = at(settle('retailler par la gauche, nommé'), a, b)
    verdict(done == [True] * 3 and start == [(0, 24), (24, 24)] and followed == [(0, 30), (30, 18)]
            and alone == [(0, 24), (30, 18)] and joined == start,
            f"retailler, nommé : la voisine jointe suit, seule elle ne bouge pas ({done}, {start} → "
            f"{followed} → {alone} → {joined})")

    # INSÉRER entre deux panneaux joints ; ils ne le sont plus : refusé.
    done = [call('insert', c, a, b)]
    kept = settle('insérer, nommé')
    (ax, aw), (cx, cw), (bx, _bw) = at(kept, a, c, b)
    done.append(call('insert', c, a, b))
    between = lambda ax, aw, cx, cw, bx: None not in (ax, aw, cx, cw, bx) and ax + aw == cx and cx + cw == bx
    verdict(done == [True, False] and between(ax, aw, cx, cw, bx),
            f"insérer, nommé : entre les deux, qui cèdent la place ; refusé s'ils ne se touchent plus "
            f"({done}, {at(kept, a, c, b)})")

    # Un panneau ÉPINGLÉ lâché sur une frontière jointe s'y insère ; dans le vide, à la case visée.
    call('pin', c, 'top')
    settle('épingler, nommé')
    side_by_side()
    box, right = page.evaluate(_SECTION_BOX_JS, a), page.evaluate(_SECTION_BOX_JS, b)
    shown = drag(c, ((box['x'] + box['w'] + right['x']) / 2, box['y'] + box['h'] / 2))
    kept = settle('un panneau épinglé sur une frontière')
    (ax, aw), (cx, cw), (bx, _bw) = at(kept, a, c, b)
    verdict(shown.get('hint') and not kept.get('docked') and between(ax, aw, cx, cw, bx),
            f"un panneau épinglé lâché sur une frontière jointe s'y insère ({shown}, {at(kept, a, c, b)}, "
            f"{kept.get('docked')})")
    call('pin', c, 'top')
    settle('épingler de nouveau')
    shown = drag(c, _page_void(page, state))
    kept = settle('un panneau épinglé dans le vide')
    place = (kept.get('slots') or {}).get(c) or {}
    verdict('ici' in shown.get('chip', '') and not kept.get('docked') and place.get('y', 0) >= 20,
            f"un panneau épinglé lâché dans le vide de la page va à la case visée, pas à son ancienne "
            f"place ({shown}, {place})")

    # La HAUTEUR réglée d'un groupe d'onglets, sur un autre onglet que le premier.
    reset()
    call('superpose', a, b)
    call('resize', b, {'h': 34})
    kept = settle('la hauteur d’un groupe')
    before = (kept.get('slots') or {}).get(a) or {}
    open_page()
    after = page.evaluate('() => window.WamaLayout.page().places()').get(a) or {}
    verdict(before.get('sized') is True and before.get('h') == 34 == after.get('h') and after.get('sized'),
            f"la hauteur réglée d'un groupe d'onglets se garde au rechargement ({before} → {after})")

    # Un groupe réduit en BANDE dans la largeur : ses onglets se lisent à la verticale (2026-12-24).
    call('resize', b, {'w': 2, 'alone': True})
    settle('un groupe d’onglets en bande')
    thin = page.evaluate(_THIN_TABS_JS, b)
    verdict(len(thin['tabs']) == 2 and all(thin['tabs']) and thin['cross'],
            f"réduit en bande, un groupe d'onglets écrit leurs noms à la verticale, sans les couper, et garde "
            f"sa croix ({thin})")
    reset()
    call('superpose', a, b)
    settle('le groupe, large de nouveau')

    # Une PART à peine bougée reste chez elle : l'onglet, puis la brique fille.
    def nudge(box):
        x, y = box['x'] + min(8, box['width'] / 4), box['y'] + box['height'] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 12, y, steps=6)
        page.wait_for_timeout(200)
        shown = page.evaluate(_DROP_SHOWN_JS)
        page.mouse.up()
        return shown

    shown = nudge(page.locator(f'.wama-brick-tab[data-tab="{b}"]').first.bounding_box())
    kept = settle('un onglet à peine bougé')
    verdict(shown.get('dropping') and not shown.get('hint') and said(kept) == ({a: [a, b]}, {}),
            f"un onglet à peine bougé reste dans son groupe ({shown}, {said(kept)})")
    call('nest', c, b, 'bottom')
    settle('imbriquer, nommé')
    shown = nudge(page.locator(f'.wama-brick-section[data-slot="{c}"] > .wama-brick-head '
                               '.wama-brick-title').first.bounding_box())
    kept = settle('une brique fille à peine bougée')
    verdict(shown.get('dropping') and not shown.get('hint') and said(kept) == ({a: [a, b]}, {b: [b, c]}),
            f"une brique fille à peine bougée reste dans sa composition ({shown}, {said(kept)})")

    # La CROIX d'une brique d'un onglet composé ; la palette : un clic l'y remet, un glisser l'en sort.
    item = f'.wama-palette .wama-palette-item[data-id="{c}"]'
    press(c, 'fa-xmark')
    kept, label = settle('retirer une brique d’un onglet'), page.evaluate(_TAB_LABEL_JS, b)
    _show_palette(page)
    page.wait_for_selector(item, state='visible', timeout=5000)
    page.click(f'{item} [data-palette="place"]')
    settle('la remettre d’un clic')
    tabs = page.evaluate(_TABS_SHOWN_JS, a) or {}
    verdict(kept.get('removed') == [c] and label == names[b] and tabs.get('shown') == [b, c],
            f"retirée d'un onglet composé, l'onglet ne la dit plus ; un clic de la palette l'y remet "
            f"({kept.get('removed')}, « {label} », {tabs})")
    press(c, 'fa-xmark')
    settle('la retirer de nouveau')
    _show_palette(page)
    page.wait_for_selector(item, state='visible', timeout=5000)
    grip, to = page.locator(f'{item} .wama-palette-text').bounding_box(), _page_void(page, state)
    page.mouse.move(grip['x'] + 20, grip['y'] + 8)
    page.mouse.down()
    page.mouse.move(*to, steps=14)
    page.wait_for_timeout(250)
    page.mouse.up()
    page.wait_for_timeout(900)
    kept, now = settle('la tirer de la palette'), state()
    verdict(said(kept) == ({a: [a, b]}, {}) and not kept.get('removed')
            and (now['panels'].get(c) or {}).get('sections') == [c],
            f"tirée de la palette, une brique retirée sort SEULE de son panneau, qui ne bouge pas "
            f"({said(kept)}, {now['panels'].get(c)})")

    # RANGER parmi ses sœurs, REPLACER un onglet, viser une brique MÈRE par ses briques.
    call('nest', c, b, 'bottom')
    done = [call('shift', c, -1), call('shift', c, -1)]
    shifted = said(settle('ranger, nommé'))
    done.append(call('reorderTab', b, 0))
    reordered = said(settle('replacer un onglet, nommé'))
    done += [call('leaveTab', a), call('nest', a, [c, 'inconnue'], 'right'), call('nest', a, [c, b], 'right')]
    kept = settle('imbriquer à côté d’une brique mère')
    tree = _own_nests(kept).get(c) or {}
    verdict(done == [True, False, True, True, False, True] and shifted == ({a: [a, c]}, {c: [c, b]})
            and reordered == ({c: [c, a]}, {c: [c, b]})
            and [nest_ids(part) for part in tree.get('columns', [])] == [[c, b], [a]],
            f"ranger, replacer un onglet, imbriquer à côté de toute une brique mère, nommés "
            f"({done}, {shifted}, {reordered}, {tree})")

    # Une AUTRE FENÊTRE, nommée par une brique qui n'est pas la tête du panneau ; un groupe parti ne
    # se range pas : sa barre d'onglets ne se tire plus.
    call('unnest', a)
    call('superpose', a, c)
    group = said(settle('un groupe à ouvrir ailleurs'))
    with page.context.expect_page(timeout=8000) as opened:
        done = [call('openWindow', b)]
    popup = opened.value
    page.wait_for_timeout(700)
    tab = popup.locator(f'.wama-brick-tab[data-tab="{a}"]').first.bounding_box()
    popup.mouse.move(tab['x'] + 8, tab['y'] + tab['height'] / 2)
    popup.mouse.down()
    popup.mouse.move(tab['x'] + 90, tab['y'] + 90, steps=8)
    dropping = page.evaluate(_DROP_SHOWN_JS).get('dropping')
    popup.mouse.up()
    done += [call('unnest', b), call('openWindow', b), call('closeWindow', b), call('closeWindow', b)]
    kept = settle('la fenêtre fermée')
    verdict(done == [True, False, False, True, False] and not dropping and said(kept) == group
            and (state()['panels'].get(a) or {}).get('sections') == [a, c, b],
            f"une autre fenêtre, nommée : le groupe y part entier, ne s'y range pas, revient ({done}, "
            f"glisser {dropping}, {group} → {said(kept)})")

    # Une brique du VOLET (une colonne) imbriquée à droite d'une brique du centre y prend une largeur.
    reset()
    call('move', a, {'zone': 'grid', 'x': 0, 'y': 0, 'w': 48, 'h': 20})
    call('move', b, {'zone': 'grid', 'x': 0, 'y': 20, 'w': 48, 'h': 20})     # rien ne remonte à côté de `a`
    call('resize', a, {'w': 20, 'alone': True})
    call('move', c, {'zone': 'panel', 'x': 0, 'y': 0})
    call('resize', c, {'h': 16})                     # pas plus haute que `a` : la place est à sa droite
    zone = ((settle('une brique au volet').get('slots') or {}).get(c) or {}).get('zone')
    call('nest', c, a, 'right')
    kept = settle('du volet au centre')
    sizes = [part.get('size') for part in (_own_nests(kept).get(a) or {}).get('columns', [])]
    wide = ((kept.get('slots') or {}).get(a) or {}).get('w') or 0
    verdict(zone == 'panel' and len(sizes) == 2 and sizes[0] == 20 and sizes[1] >= 8 and wide == sum(sizes),
            f"du volet, imbriquée à droite d'une brique du centre : une vraie largeur ({zone}, poids "
            f"{sizes}, panneau {wide})")

    # Sur UNE colonne, rien ne se range — ni outil dans les titres, ni geste nommé ; large, tout revient.
    tools = [page.evaluate(_ARRANGING_TOOLS_JS, [a, c])]
    page.set_viewport_size({'width': 600, 'height': 900})
    page.wait_for_timeout(900)
    tools.append(page.evaluate(_ARRANGING_TOOLS_JS, [a, c]))
    done = [call('unnest', c), call('shift', c, -1), call('resize', a, {'h': 30}), call('openWindow', a)]
    page.set_viewport_size({'width': 1500, 'height': 2600})
    try:        # gridstack change de colonnes APRÈS la fenêtre : on attend l'état, borné, pas une durée
        page.wait_for_function(f'([ids, n]) => ({_ARRANGING_TOOLS_JS})(ids) === n', arg=[[a, c], tools[0]], timeout=8000)
    except Exception:
        pass                                         # jamais revenus : le verdict ci-dessous le dit
    tools.append(page.evaluate(_ARRANGING_TOOLS_JS, [a, c]))
    verdict(tools[0] > 0 and tools[1] == 0 and tools[2] == tools[0] and done == [False] * 4
            and said(settle('large de nouveau')) == ({}, {a: [a, c]}),
            f"sur une colonne, aucun outil ni geste ne range ; large, ils reviennent ({tools}, {done})")

    # ÉPINGLER avant un voisin de la même ligne, puis retailler cette ligne par l'un de ses panneaux.
    reset()
    done = [call('pin', a, 'bottom'), call('pin', b, 'bottom', a, True)]
    docked = settle('épingler avant, nommé').get('docked')
    tall = lambda: [rect[3] - rect[1] for rect in (state()['panels'][k]['rect'] for k in (a, b))]
    before = tall()
    done.append(call('resize', a, {'h': 30}))
    settle('retailler une ligne épinglée')
    after = tall()
    verdict(done == [True] * 3 and docked == {'bottom': [[b, a]]} and after[0] == after[1]
            and abs(after[0] - 30 * 11.5) <= 12 and after != before,
            f"épingler avant un voisin, puis retailler leur ligne par le second, nommés ({done}, {docked}, "
            f"{before} → {after})")


#: Chaque brique d'une composition à l'écran : sa hauteur, sa largeur, celles de son titre, ce que son
#: corps CACHE (il défile d'autant) ; et ce que la mère, le panneau, fait défiler elle-même.
_PARTS_SHOWN_JS = """(ids) => {
    const out = {};
    ids.forEach(id => {
        const s = document.querySelector('.wama-brick-section[data-slot="' + id + '"]');
        const body = s && s.querySelector(':scope > .wama-brick-body'), head = s && s.querySelector(':scope > .wama-brick-head');
        out[id] = s ? {h: s.offsetHeight, w: s.offsetWidth, head: head.offsetHeight, hidden: body.scrollHeight - body.clientHeight,
                       reduced: s.classList.contains('is-reduced')} : null; });
    const first = document.querySelector('.wama-brick-section[data-slot="' + ids[0] + '"]');
    const panel = first && first.closest('.grid-stack-item-content');
    out.mother = panel ? panel.scrollHeight - panel.clientHeight : null;
    return out; }"""

#: Donne au corps de chaque brique un contenu de `[id, px]` de haut, à la place du sien (caché). Rien ne
#: se garde : la page rechargée l'oublie.
_FILL_BODIES_JS = """(rows) => rows.forEach(([id, px]) => {
    const body = document.querySelector('.wama-brick-section[data-slot="' + id + '"] > .wama-brick-body');
    [...body.children].forEach(c => { c.style.display = 'none'; });
    const probe = document.createElement('div');
    probe.style.cssText = 'flex:none;height:' + px + 'px'; body.appendChild(probe); })"""

#: Le centre de ce que vise `sel` à l'écran.
_CENTRE_JS = """(sel) => { const el = document.querySelector(sel); if (!el) return null;
    const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2, r.width, r.height]; }"""


def _part_gestures(page, surface, state, settle, open_page, verdict):
    """CE QU'ON FAIT SUR UN PANNEAU SE FAIT DANS UNE BRIQUE COMPOSÉE (Fabien, 2026-12-23 : « ça doit
    être universel, uniforme, homogène partout, les mêmes gestes ») : la frontière de deux sœurs se
    tire, l'une sous l'autre (une hauteur réglée) et côte à côte (leur largeur partagée) ; une
    sous-composition se tire d'un bloc ; un double-clic rend au contenu la hauteur réglée d'une part
    comme d'un panneau. Et la règle de hauteur (4.2b) : à l'étroit, le contenu long défile en lui-même,
    le court reste entier, la mère ne défile pas."""
    from wama.common.surfaces import nest_ids
    call = lambda name, *args: page.evaluate(_CALL_JS, [name, list(args)])
    for key in state()['panels']:
        call('pin', key, '')

    def reset():
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        return settle('disposition par défaut')

    reset()
    free = [k for k, v in state()['panels'].items() if not v['fixed'] and v.get('sections') == [k]
            and page.is_visible(f'.grid-stack > .grid-stack-item[data-panel="{k}"] .wama-brick-title')]
    if len(free) < 3:
        verdict(False, f"gestes d'une part : moins de trois panneaux libres sur la surface témoin ({free})")
        return
    # Selon la NATURE que le registre leur donne : une dont la hauteur est son contenu, une qui défile.
    kinds = {s.id: s.to_dict()['height'] for s in surface.slots}
    a = next((k for k in free if kinds.get(k) == 'content'), None)
    b = next((k for k in free if kinds.get(k) == 'scroll'), None)
    if not a or not b:
        verdict(False, f"gestes d'une part : ni brique `content` ni `scroll` libre sur la surface témoin ({kinds})")
        return
    c = next(k for k in free if k not in (a, b))
    row = page.evaluate('() => window.WamaLayout.ROW_HEIGHT')
    grip = lambda id_: f'.wama-brick-section[data-slot="{id_}"] > .wama-nest-grip'

    def pull(selector, dx, dy):
        at = page.evaluate(_CENTRE_JS, selector)
        page.mouse.move(at[0], at[1])
        page.mouse.down()
        page.mouse.move(at[0] + dx, at[1] + dy, steps=10)
        page.mouse.up()

    def double(selector):
        at = page.evaluate(_CENTRE_JS, selector)
        page.mouse.move(at[0], at[1])
        page.wait_for_timeout(200)
        page.mouse.dblclick(at[0], at[1])

    def tree(kept, head=a):
        return _own_nests(kept).get(head) or {}

    # L'une sous l'autre, un contenu court et un long ; le panneau ramené trop bas.
    call('move', a, {'zone': 'grid', 'x': 0, 'y': 0, 'w': 48, 'h': 20})
    call('nest', b, a, 'bottom')
    page.evaluate(_FILL_BODIES_JS, [[a, 60], [b, 700]])
    settle('deux contenus')
    free_height = page.evaluate(_PARTS_SHOWN_JS, [a, b])
    call('resize', a, {'h': 30})
    settle('un panneau trop bas pour deux')
    low = page.evaluate(_PARTS_SHOWN_JS, [a, b])
    verdict(low[a]['hidden'] <= 1 and not low[a]['reduced'] and not low[b]['reduced'] and low[b]['hidden'] > 100
            and low[b]['h'] < free_height[b]['h'] - 20 and low['mother'] <= 1
            and abs(low[a]['h'] - free_height[a]['h']) <= 2,
            f"une hauteur trop courte : seul le contenu long défile, en lui-même, le court reste entier, "
            f"la mère ne défile pas ({free_height} → {low})")

    # Le DOUBLE-CLIC sur la poignée du panneau : la hauteur réglée s'oublie, le contenu se montre.
    page.hover(f'.grid-stack-item[data-panel="{a}"] .wama-brick-head')
    double(f'.grid-stack-item[data-panel="{a}"] > .ui-resizable-s')
    kept = settle('double-clic sur la poignée')
    full = page.evaluate(_PARTS_SHOWN_JS, [a, b])
    verdict(not ((kept.get('slots') or {}).get(a) or {}).get('sized')
            and all(abs(full[i]['h'] - free_height[i]['h']) <= row for i in (a, b)),
            f"un double-clic sur la poignée d'un panneau lui rend la hauteur de ses briques "
            f"({(kept.get('slots') or {}).get(a)}, {full})")

    # La FRONTIÈRE de deux sœurs l'une sous l'autre : celle du dessus prend la hauteur tirée.
    pull(grip(b), 0, 10 * row)
    kept = settle('tirer la frontière')
    pulled = page.evaluate(_PARTS_SHOWN_JS, [a, b])
    held = [part.get('h') for part in tree(kept).get('rows', [])]
    verdict(len(held) == 2 and held[0] and held[1] is None and abs(pulled[a]['h'] - full[a]['h'] - 10 * row) <= row
            and abs(pulled[b]['h'] - full[b]['h']) <= row and pulled['mother'] <= 1,
            f"tirer la frontière de deux briques l'une sous l'autre : celle du dessus prend la hauteur tirée, "
            f"l'autre garde la sienne ({held}, {full} → {pulled})")
    open_page()
    reloaded = [part.get('h') for part in tree(settle('recharger une hauteur de part')).get('rows', [])]
    seen = page.evaluate(_PARTS_SHOWN_JS, [a, b])
    verdict(reloaded == held and abs(seen[a]['h'] - pulled[a]['h']) <= row,
            f"la hauteur d'une part survit au rechargement ({held} → {reloaded}, {pulled[a]} → {seen[a]})")
    double(grip(b))
    kept = settle('double-clic sur la frontière')
    verdict(all('h' not in part for part in tree(kept).get('rows', [{'h': 0}])),
            f"un double-clic sur la frontière rend aux deux la hauteur de leur contenu ({tree(kept)})")

    # Côte à côte : la frontière partage leur largeur, le panneau ne bouge pas.
    call('unnest', b)
    call('nest', b, a, 'right')
    kept = settle('côte à côte')
    before, width = page.evaluate(_PARTS_SHOWN_JS, [a, b]), (kept.get('slots') or {}).get(a, {}).get('w')
    pull(grip(b), -120, 0)
    kept = settle('tirer la frontière côte à côte')
    after = page.evaluate(_PARTS_SHOWN_JS, [a, b])
    column = page.evaluate("() => document.querySelector('.wama-surface-grid').clientWidth / 48")
    verdict(abs(before[a]['w'] - after[a]['w'] - 120) <= column and abs(after[b]['w'] - before[b]['w'] - 120) <= column
            and (kept.get('slots') or {}).get(a, {}).get('w') == width,
            f"tirer la frontière de deux briques côte à côte : elles se partagent la largeur, le panneau "
            f"garde la sienne ({before} → {after}, {width} colonnes)")

    # Une SOUS-COMPOSITION tirée d'un bloc par la poignée du titre de sa première brique ; puis d'un clic.
    call('unnest', b)
    call('nest', b, a, 'bottom')
    call('nest', c, b, 'right')
    made = settle('une sous-composition')
    block = f'.wama-brick-section[data-slot="{b}"] > .wama-brick-head .wama-nest-block'
    at, to = page.evaluate(_CENTRE_JS, block), _page_void(page, state)
    page.mouse.move(at[0], at[1])
    page.mouse.down()
    page.mouse.move(*to, steps=14)
    page.wait_for_timeout(250)
    shown = page.evaluate(_DROP_SHOWN_JS)
    page.mouse.up()
    kept = settle('tirer une sous-composition')
    verdict([nest_ids(p) for p in tree(made).get('rows', [])] == [[a], [b, c]] and 'Poser' in shown.get('chip', '')
            and list(_own_nests(kept)) == [b] and [nest_ids(p) for p in tree(kept, b).get('columns', [])] == [[b], [c]],
            f"une sous-composition tirée par sa poignée sort d'UN bloc, côte à côte gardées ({shown}, "
            f"{made.get('nests')} → {kept.get('nests')})")
    done = [call('nest', b, a, 'bottom')]
    again = settle('la remettre')
    page.click(block)
    clicked = settle('détacher le bloc d’un clic')
    done += [call('nest', b, a, 'bottom'), call('unnest', [b, a]), call('unnest', [c, b])]
    named = settle('sortir un bloc, nommé')
    verdict(done == [True, True, False, True] and a in _own_nests(again)
            and list(_own_nests(clicked)) == [b] == list(_own_nests(named)),
            f"un clic sur la poignée détache le bloc, comme le geste nommé ; des briques qui ne forment pas "
            f"une part sont refusées ({done}, {again.get('nests')} → {clicked.get('nests')}, {named.get('nests')})")

    # Figée (2026-12-24, décision de Fabien) : la frontière se tire encore, rien ne sort ni ne se déplace.
    call('nest', b, a, 'bottom')
    settle('avant de figer')
    page.click('#wamaLayoutToggle')
    settle('figer')
    shown = [page.is_visible(s) for s in (grip(c), block)]
    before = page.evaluate(_PARTS_SHOWN_JS, [b, c])
    pull(grip(c), -60, 0)
    kept, after = settle('tirer une frontière, figée'), page.evaluate(_PARTS_SHOWN_JS, [b, c])
    held = call('unnest', [b, c])
    page.click('#wamaLayoutToggle')
    settle('modifiable')
    verdict(shown == [True, False] and not held and kept.get('frozen') and before[b]['w'] - after[b]['w'] > 30
            and abs(before[b]['w'] + before[c]['w'] - after[b]['w'] - after[c]['w']) <= 2,
            f"figée, deux parts se partagent encore leur largeur par leur frontière, et aucune ne sort"
            f" (frontière et poignée de bloc : {shown}, sortie {held}, {before} → {after})")


#: Le focus, pendant un placement au clavier : sur la pastille ; après, sur le bouton de sa brique.
_FOCUS_JS = """() => { const el = document.activeElement, s = el && el.closest('.wama-brick-section');
    return el && el.classList.contains('wama-dock-chip') ? 'chip'
        : el && el.classList.contains('wama-brick-place') && s ? s.dataset.slot : ''; }"""


def _keyboard_gestures(page, state, settle, open_page, verdict):
    """PLACER AU CLAVIER (proposition acceptée par Fabien le 2026-12-23) : le bouton « Placer » d'un titre
    prend ce que la souris en tirerait, les flèches sautent d'une cible à la suivante, Entrée pose, Échap
    annule — les mêmes cibles, donc la même disposition gardée que par le geste nommé ; la page défile
    vers ce qui n'est pas à l'écran ; le temps du geste, les touches de la page se taisent."""
    from wama.common.surfaces import nest_ids
    call = lambda name, *args: page.evaluate(_CALL_JS, [name, list(args)])
    chip = lambda: page.evaluate(_DROP_SHOWN_JS)
    button = lambda id_: f'.wama-brick-section[data-slot="{id_}"] > .wama-brick-head .wama-brick-place'
    for key in state()['panels']:
        call('pin', key, '')

    def reset():
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        return settle('disposition par défaut')

    def take(id_, what=''):
        """Prend la brique `id_` par son bouton, au clavier ; `what`, l'entrée du menu à choisir."""
        page.focus(button(id_))
        page.keyboard.press('Enter')
        page.wait_for_timeout(120)
        entries = page.locator('.wama-card-menu button.wama-cm-item').all_inner_texts()
        if what:
            page.locator('.wama-card-menu button.wama-cm-item', has_text=what).first.press('Enter')
            page.wait_for_timeout(120)
        return entries

    def aim(key, wanted, most=40):
        """Presse la flèche `key` jusqu'à ce que `wanted(ce qui est montré)` ; rend ce qui l'est."""
        for _ in range(most):
            page.keyboard.press(key)
            shown = chip()
            if wanted(shown):
                return shown
        return dict(chip(), missed=True)

    reset()
    free = [k for k, v in state()['panels'].items() if not v['fixed'] and v.get('sections') == [k]
            and page.is_visible(f'.grid-stack > .grid-stack-item[data-panel="{k}"] .wama-brick-title')]
    if len(free) < 3:
        verdict(False, f"placer au clavier : moins de trois panneaux libres sur la surface témoin ({free})")
        return
    a, b, c = free[:3]
    names = {i: page.evaluate(_MARK_SECTION_JS, i) for i in (a, b, c)}
    says = lambda verb, id_: (lambda shown: verb in shown['chip'] and f'« {names[id_]} »' in shown['chip'])

    def two_rows():
        reset()
        call('move', a, {'zone': 'grid', 'x': 0, 'y': 0, 'w': 24, 'h': 20})
        call('move', b, {'zone': 'grid', 'x': 24, 'y': 0, 'w': 24, 'h': 20})
        call('move', c, {'zone': 'grid', 'x': 0, 'y': 20, 'w': 24, 'h': 20})
        return settle('trois panneaux')

    # IMBRIQUER : la même disposition gardée que par le geste nommé ; le focus revient au bouton.
    two_rows()
    call('nest', c, a, 'bottom')
    named = settle('imbriquer, nommé').get('nests')
    before = two_rows()
    take(c)
    held = [page.evaluate(_FOCUS_JS), chip()['dropping']]
    page.keyboard.press('?')                         # une touche de la page : muette, une couche la tient
    page.wait_for_timeout(300)
    held.append(page.locator('.wama-page-help.show').count())
    shown = aim('ArrowUp', says('en dessous', a))
    page.keyboard.press('Enter')
    kept, focus = settle('imbriquer au clavier'), page.evaluate(_FOCUS_JS)
    verdict(held == ['chip', True, 0] and shown['hint'] and kept.get('nests') == named and named and focus == c,
            f"placer au clavier : flèche haut puis Entrée imbrique comme le geste nommé, les touches de la page "
            f"se taisent, le focus revient au bouton ({held}, {shown}, {kept.get('nests')} / {named}, « {focus} »)")

    # ÉCHAP, et le focus parti ailleurs : rien ne bouge.
    ended = []
    for leave in (lambda: page.keyboard.press('Escape'), lambda: page.focus('#wamaLayoutToggle')):
        before = two_rows()
        take(c)
        aim('ArrowUp', says('en dessous', a))
        leave()
        page.wait_for_timeout(150)
        ended.append((chip()['dropping'], settle('annuler') == before))
    verdict(ended == [(False, True)] * 2, f"Échap, comme le focus parti ailleurs, annule : rien ne bouge ({ended})")

    # Une brique FILLE : le menu dit ce qui se prend ; sortie seule, elle devient un onglet.
    two_rows()
    call('nest', c, a, 'bottom')
    call('nest', b, c, 'right')
    settle('une composition à deux niveaux')
    offers = [take(c), None]
    page.keyboard.press('Escape')
    offers[1] = take(a, 'La brique')
    page.keyboard.press('Escape')
    call('unnest', b)
    settle('sortir')
    take(c)                                          # une seule chose à prendre : aucun menu
    shown = aim('ArrowDown', says('Superposer', b))  # `b`, sortie, est revenue sous le panneau
    page.keyboard.press('Enter')
    kept = settle('superposer au clavier')
    groups = sorted(sorted(v['ids']) for v in (kept.get('tabs') or {}).values())
    verdict([len(o) for o in offers] == [2, 2] and 'bloc' in offers[0][1] and 'panneau' in offers[1][1]
            and groups == [sorted([b, c])] and not _own_nests(kept),
            f"d'une composition, le menu offre la brique, son bloc, le panneau ; la brique seule devient un "
            f"onglet ({offers}, {shown}, {groups}, {kept.get('nests')})")

    # Le BLOC, d'un seul tenant.
    two_rows()
    call('nest', c, a, 'bottom')
    call('nest', b, c, 'right')
    settle('une sous-composition')
    take(c, 'Le bloc')
    shown = aim('ArrowDown', lambda s: 'Poser ici' in s['chip'])
    page.keyboard.press('Enter')
    kept = settle('le bloc au clavier')
    verdict([sorted(nest_ids(v)) for v in _own_nests(kept).values()] == [sorted([b, c])],
            f"un bloc se pose d'un seul tenant dans la page ({shown}, {kept.get('nests')})")

    # Un BORD, puis le panneau épinglé remis dans la page.
    two_rows()
    take(a)
    shown = [aim('ArrowLeft', lambda s: s['zone'] == 'left')]
    page.keyboard.press('Enter')
    docked = settle('épingler au clavier').get('docked')
    take(a)
    shown.append(aim('ArrowRight', lambda s: 'Remettre' in s['chip'] or 'Imbriquer' in s['chip']))
    page.keyboard.press('Enter')
    kept = settle('remettre au clavier')
    verdict(docked == {'left': [[a]]} and not kept.get('docked') and shown[1]['hint'],
            f"un bord de la page, puis le retour, au clavier ({shown}, {docked} → {kept.get('docked')})")

    # Ce qui n'est pas à l'écran : la page défile jusqu'à lui.
    two_rows()
    call('move', a, {'zone': 'grid', 'x': 0, 'y': 0, 'w': 48, 'h': 80})       # toute la fenêtre à lui
    settle('un panneau plus haut que la fenêtre')
    page.set_viewport_size({'width': 1500, 'height': 700})
    page.wait_for_timeout(600)
    page.evaluate(_SCROLL_CENTRE_JS, 0)
    take(a)
    shown = aim('ArrowDown', lambda s: says('', b)(s) or says('', c)(s))
    top = page.evaluate(_SCROLL_CENTRE_JS, None)
    page.keyboard.press('Escape')
    verdict(shown['hint'] and not shown.get('missed') and top > 0,
            f"une place hors de l'écran : les flèches y font défiler la page ({shown}, défilé de {top} px)")

    # Figée, ou sur une colonne : aucun bouton.
    offered = [page.locator('.wama-brick-place:visible').count()]
    page.set_viewport_size({'width': 600, 'height': 900})
    page.wait_for_timeout(900)
    offered.append(page.locator('.wama-brick-place').count())
    page.set_viewport_size({'width': 1500, 'height': 2600})
    page.wait_for_timeout(900)
    page.click('#wamaLayoutToggle')
    settle('figer')
    offered.append(page.locator('.wama-brick-place:visible').count())
    page.click('#wamaLayoutToggle')
    settle('modifiable')
    verdict(offered[0] >= 3 and offered[1:] == [0, 0], f"figée ou sur une colonne, rien à placer ({offered})")


#: Règle le défilement du cadre qui porte la grille du centre (`null` : le lit seulement) ; le rend.
_SCROLL_CENTRE_JS = """(top) => { let el = document.querySelector('.wama-surface-grid');
    while ((el = el.parentElement) && !/auto|scroll/.test(getComputedStyle(el).overflowY));
    el = el || document.scrollingElement; if (top !== null) el.scrollTop = top; return el.scrollTop; }"""

#: Ce qui DÉFILE en hauteur dans le centre : les cadres au-dessus de sa grille, puis les corps des briques `ids`.
_CENTRE_SCROLLERS_JS = """(ids) => {
    const scrolls = el => /auto|scroll/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight + 2;
    const above = []; let el = document.querySelector('.wama-surface-grid');
    while ((el = el.parentElement)) if (scrolls(el)) above.push(el.tagName + '.' + el.className);
    const inside = {}; ids.forEach(id => {
        let one = document.querySelector('.wama-brick-section[data-slot="' + id + '"] > .wama-brick-body');
        inside[id] = one.scrollHeight - one.clientHeight;
        for (one = one.parentElement; one && !one.classList.contains('wama-surface-grid'); one = one.parentElement)
            if (scrolls(one)) above.push('DANS ' + one.className); });
    return {above: above, inside: inside, page: document.scrollingElement.scrollHeight - innerHeight}; }"""


def _whole_centre_gesture(page, surface, state, settle, verdict):
    """QUI DÉFILE quand le centre entier est UNE brique composée (question de Fabien, 2026-12-23, sur la page
    d'édition du Composer) : le cadre du centre, seul, comme avant — la composition grandit avec ses
    briques, même quand l'une d'elles remplit sa place ; aucune ne défile en elle-même ni n'est coupée."""
    call = lambda name, *args: page.evaluate(_CALL_JS, [name, list(args)])
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    settle('disposition par défaut')
    free = [k for k, v in state()['panels'].items() if not v['fixed'] and v.get('sections') == [k]
            and page.is_visible(f'.wama-surface-grid > .grid-stack-item[data-panel="{k}"] .wama-brick-title')]
    page.set_viewport_size({'width': 1500, 'height': 1000})
    done = [call('nest', other, free[0], 'bottom') for other in free[1:]]
    settle('tout le centre composé')
    # Un long contenu dans celles dont la hauteur est leur contenu ; les autres gardent la leur.
    long = [s.id for s in surface.slots if s.id in free and s.to_dict()['height'] == 'content']
    page.evaluate(_FILL_BODIES_JS, [[id_, 1800] for id_ in long])   # plus que la hauteur de toutes
    settle('un long contenu')
    seen = page.evaluate(_CENTRE_SCROLLERS_JS, free)
    verdict(len(free) > 1 and long and all(done) and len(seen['above']) == 1 and seen['page'] <= 0
            and all(hidden <= 1 for hidden in seen['inside'].values()),
            f"tout le centre en une brique composée : seul le cadre du centre défile, aucune brique coupée "
            f"({free}, long : {long}, {seen})")


def _composed_tab_gestures(page, state, settle, press, drag, open_page, verdict):
    """Un ONGLET porte une COMPOSITION (décision de Fabien du 2026-12-22 : « une brique d'onglet doit
    pouvoir comporter des sous-briques, sinon ça ne sert à rien »), par la grammaire de tout lâcher :
    dans le corps de l'onglet ouvert, une brique s'y imbrique ; l'onglet dit toutes ses briques, se
    ferme et se rouvre entier, survit au rechargement, se tire ENTIER hors du groupe ; une brique
    composée lâchée sur un titre y devient un onglet ; une de ses briques en sort seule, sa tête
    comprise ; « Sortir cet onglet » le fait d'un bouton."""
    from wama.common.surfaces import nest_ids
    free = [k for k, v in state()['panels'].items() if not v['fixed'] and v.get('sections') == [k]
            and page.is_visible(f'.grid-stack > .grid-stack-item[data-panel="{k}"] .wama-brick-title')]
    if len(free) < 3:
        verdict(False, f"onglet composé : moins de trois panneaux libres sur la surface témoin ({free})")
        return
    a, b, c = free[:3]
    names = {i: page.evaluate(_MARK_SECTION_JS, i) for i in (a, b, c)}

    def on_title(slot_id, share):
        """Un point du TITRE d'un panneau seul, ou de l'onglet `slot_id` d'un groupe."""
        tab = page.locator(f'.wama-brick-tab[data-tab="{slot_id}"]')
        box = (tab.first if tab.count() else page.locator(
            f'.wama-brick-section[data-slot="{slot_id}"] > .wama-brick-head').first).bounding_box()
        return box['x'] + box['width'] * share, box['y'] + box['height'] / 2

    def said(kept):
        """Ce que garde le serveur : les groupes, et les briques de chaque composition."""
        return kept.get('tabs') or {}, {k: nest_ids(v) for k, v in _own_nests(kept).items()}

    drag(b, on_title(a, 0.75))
    settle('superposer deux panneaux')
    box = page.evaluate(_SECTION_BOX_JS, b)
    shown = drag(c, (box['x'] + box['w'] * 0.5, box['y'] + box['h'] * 0.55))
    kept = settle('imbriquer dans l’onglet ouvert')
    group = {a: {'ids': [a, b], 'active': b}}
    tabs, label = page.evaluate(_TABS_SHOWN_JS, a), page.evaluate(_TAB_LABEL_JS, b)
    rects = [page.evaluate(_SECTION_BOX_JS, i) for i in (b, c)]
    verdict(shown.get('hint') and f'Imbriquer dans « {names[b]} »' in shown.get('chip', '')
            and said(kept) == (group, {b: [b, c]})
            and tabs == {'tabs': [a, b], 'active': b, 'shown': [b, c]}
            and label == f'{names[b]} + {names[c]}' and page.evaluate(_IN_SHELL_JS, [a, b, c])
            and all(r and r['h'] > 20 for r in rects) and rects[1]['y'] >= rects[0]['y'] + rects[0]['h'] - 1,
            f"lâchée dans le corps de l'onglet ouvert : il porte les deux, l'une sous l'autre, et les "
            f"dit ({shown}, {said(kept)}, {tabs}, « {label} », {rects})")

    page.locator(f'.wama-brick-tab[data-tab="{a}"]').first.click()
    settle('ouvrir l’onglet simple')
    closed = page.evaluate(_TABS_SHOWN_JS, a)
    page.locator(f'.wama-brick-tab[data-tab="{b}"]').first.click()
    settle('rouvrir l’onglet composé')
    open_page()
    kept, tabs = settle('recharger'), page.evaluate(_TABS_SHOWN_JS, a)
    verdict(closed and closed['shown'] == [a] and said(kept) == (group, {b: [b, c]})
            and tabs == {'tabs': [a, b], 'active': b, 'shown': [b, c]},
            f"l'onglet composé se ferme et se rouvre entier, et survit au rechargement "
            f"({closed}, {tabs}, {said(kept)})")

    def drag_below(at):
        """Tire de `at` jusque dans le VIDE de la page, sous son dernier panneau."""
        to = _page_void(page, state)
        page.mouse.move(*at)
        page.mouse.down()
        page.mouse.move(*to, steps=14)
        page.wait_for_timeout(250)
        shown = page.evaluate(_DROP_SHOWN_JS)
        page.mouse.up()
        return shown

    # Tiré par son ONGLET sous le dernier panneau de la page : il en sort entier.
    shown = drag_below(on_title(b, 0.5))
    kept, now = settle('tirer l’onglet hors du groupe'), state()
    verdict('Poser' in shown.get('chip', '') and said(kept) == ({}, {b: [b, c]})
            and (now['panels'].get(b) or {}).get('sections') == [b, c]
            and (now['panels'].get(a) or {}).get('sections') == [a],
            f"tiré par son onglet, il quitte le groupe ENTIER, sa composition avec lui "
            f"({shown}, {said(kept)}, { {k: v['sections'] for k, v in now['panels'].items()} })")

    shown = drag(b, on_title(a, 0.25))
    kept, tabs = settle('une composition sur un titre'), page.evaluate(_TABS_SHOWN_JS, b)
    verdict(shown.get('line') and said(kept) == ({b: {'ids': [b, a], 'active': b}}, {b: [b, c]})
            and tabs == {'tabs': [b, a], 'active': b, 'shown': [b, c]},
            f"une brique composée lâchée sur la moitié gauche d'un titre : UN onglet devant, sa "
            f"composition gardée ({shown}, {said(kept)}, {tabs})")

    # Sa TÊTE, tirée par son titre sur l'onglet voisin : elle seule en sort, en onglet ; ce qui reste
    # prend le nom et la place de l'onglet, du groupe et du panneau.
    shown = drag(b, on_title(a, 0.75))
    kept, tabs = settle('tirer la tête de la composition'), page.evaluate(_TABS_SHOWN_JS, c)
    verdict(shown.get('line') and said(kept) == ({c: {'ids': [c, a, b], 'active': b}}, {})
            and tabs == {'tabs': [c, a, b], 'active': b, 'shown': [b]},
            f"la tête d'une composition, tirée par son titre sur l'onglet voisin : un onglet à elle, "
            f"le reste garde le sien ({shown}, {said(kept)}, {tabs})")

    # Les gestes NOMMÉS, ceux de l'assistant : imbriquer en un onglet, sortir d'UN niveau, sortir
    # l'onglet entier ; puis le bouton du titre.
    played = page.evaluate("""([a, b, c]) => { const lay = window.WamaLayout.page();
        const said = () => { const d = lay.kept().layout; return [Object.values(d.tabs).map(t => t.ids.join()).join('|'),
                                                                  Object.keys(d.nests).join('|')]; };
        const out = [[lay.nest(b, a, 'right'), said()]];
        out.push([lay.superpose(a, b), said()]);              // déjà dans le même panneau : refusé
        return out; }""", [a, b, c])
    verdict(played[0][0] is False and played[1][0] is False,
            f"nommés, imbriquer et superposer deux briques du MÊME panneau n'ont pas lieu ({played})")
    press(b, 'fa-right-from-bracket')
    kept = settle('sortir l’onglet')
    page.evaluate("([b, a]) => window.WamaLayout.page().nest(b, a, 'right')", [b, a])
    kept = settle('imbriquer, nommé, dans un onglet')
    nested = said(kept)
    page.evaluate("(b) => window.WamaLayout.page().leaveTab(b)", b)
    kept = settle('sortir l’onglet entier, nommé')
    left = said(kept)
    page.evaluate("(b) => window.WamaLayout.page().unnest(b)", b)
    kept = settle('sortir d’un niveau, nommé')
    verdict(nested == ({c: {'ids': [c, a], 'active': a}}, {a: [a, b]}) and left == ({}, {a: [a, b]})
            and said(kept) == ({}, {}),
            f"« Sortir cet onglet » puis les gestes nommés : imbriquer en l'onglet visé, sortir "
            f"l'onglet entier, sortir d'un niveau ({nested}, {left}, {said(kept)})")

    # Une brique FILLE tirée par son titre dans le vide de la page y reprend un panneau.
    page.evaluate("([b, a]) => window.WamaLayout.page().nest(b, a, 'bottom')", [b, a])
    settle('imbriquer de nouveau')
    title = page.locator(f'.wama-brick-section[data-slot="{b}"] > .wama-brick-head .wama-brick-title').first.bounding_box()
    shown = drag_below((title['x'] + 4, title['y'] + title['height'] / 2))
    kept, now = settle('tirer une brique fille dans la page'), state()
    verdict('Poser' in shown.get('chip', '') and said(kept) == ({}, {})
            and all((now['panels'].get(i) or {}).get('sections') == [i] for i in (a, b)),
            f"une brique fille tirée par son titre dans le vide de la page y reprend un panneau "
            f"({shown}, {said(kept)})")


#: Le groupe d'onglets que porte une COMPOSITION, dans le panneau `key` (2026-12-23) : ses onglets,
#: l'ouvert, la boîte du VIDE de sa barre, et les briques que tout le panneau montre.
_INNER_TABS_JS = """(key) => {
    const el = document.querySelector('.grid-stack-item[data-panel="' + key + '"]');
    const bar = el && el.querySelector('.wama-brick-nest.is-tabs > .wama-brick-tabbar');
    const shown = el ? [...el.querySelectorAll('.wama-brick-section')].filter(s => s.offsetHeight > 0).map(s => s.dataset.slot) : [];
    if (!bar) return {tabs: [], shown: shown};
    const tabs = [...bar.children].filter(t => !t.hidden), b = bar.getBoundingClientRect();
    const last = tabs[tabs.length - 1].getBoundingClientRect(), active = bar.querySelector('.is-active');
    return {tabs: tabs.map(t => t.dataset.tab), active: active ? active.dataset.tab : '', shown: shown,
            bare: [(last.right + b.right) / 2, b.top + b.height / 2], void: b.right - last.right}; }"""


def _inner_tab_gestures(page, state, settle, press, drag, open_page, verdict):
    """Une COMPOSITION porte un groupe d'ONGLETS (Fabien, 2026-12-23 : « ce qu'on peut faire sur des
    briques UI hors composition, on peut aussi le faire dans une composition. ça doit être universel,
    uniforme, homogène partout, les mêmes gestes ») : sur le titre d'une brique imbriquée, un panneau
    s'y superpose, dans la composition ; l'onglet s'ouvre, change de place, survit au rechargement, sort
    seul ; le groupe se tire d'un bloc par le vide de sa barre, et s'imbrique comme une brique ; le
    titre de la première brique désigne le panneau entier en haut, elle seule en bas."""
    free = [k for k, v in state()['panels'].items() if not v['fixed'] and v.get('sections') == [k]
            and page.is_visible(f'.grid-stack > .grid-stack-item[data-panel="{k}"] .wama-brick-title')]
    if len(free) < 3:
        verdict(False, f"onglets d'une composition : moins de trois panneaux libres ({free})")
        return
    a, b, c = free[:3]

    def shape(node):
        if 'brick' in node:
            return node['brick']
        way = next(d for d in ('rows', 'columns', 'tabs') if d in node)
        return f"{way}({','.join(shape(kid) for kid in node[way])})"

    def said(kept):
        """Ce que garde le serveur : la forme de chaque composition, les groupes de panneau."""
        return ({k: shape(v) for k, v in _own_nests(kept).items()},
                {k: v['ids'] for k, v in (kept.get('tabs') or {}).items()})

    def on(slot_id, across, down=0.5, what='> .wama-brick-head'):
        box = page.locator(f'.wama-brick-section[data-slot="{slot_id}"] {what}').first.bounding_box()
        return box['x'] + box['width'] * across, box['y'] + box['height'] * down

    def on_tab(slot_id, across):
        box = page.locator(f'.wama-brick-tab[data-tab="{slot_id}"]').first.bounding_box()
        return box['x'] + box['width'] * across, box['y'] + box['height'] / 2

    def pull(at, to):
        page.mouse.move(*at)
        page.mouse.down()
        page.mouse.move(*to, steps=14)
        page.wait_for_timeout(250)
        shown = page.evaluate(_DROP_SHOWN_JS)
        page.mouse.up()
        return shown

    page.evaluate("([b, a]) => window.WamaLayout.page().nest(b, a, 'bottom')", [b, a])
    settle('imbriquer pour les onglets')
    shown = drag(c, on(b, 0.75))
    kept, inner = settle('superposer à une brique imbriquée'), page.evaluate(_INNER_TABS_JS, a)
    verdict(shown.get('line') and 'Superposer' in shown.get('chip', '')
            and said(kept) == ({a: f'rows({a},tabs({b},{c}))'}, {})
            and (inner['tabs'], inner['active'], inner['shown']) == ([b, c], c, [a, c]),
            f"lâchée sur le titre d'une brique imbriquée : deux onglets DANS la composition, sa sœur "
            f"toujours visible ({shown}, {said(kept)}, {inner})")

    page.locator(f'.wama-brick-tab[data-tab="{b}"]').first.click()
    settle('ouvrir un onglet de la composition')
    opened = page.evaluate(_INNER_TABS_JS, a)
    open_page()
    kept, again = settle('recharger'), page.evaluate(_INNER_TABS_JS, a)
    verdict(opened['shown'] == [a, b] and (again['tabs'], again['active'], again['shown']) == ([b, c], b, [a, b]),
            f"un clic ouvre l'onglet, gardé au rechargement ({opened}, {again})")

    shown = pull(on_tab(b, 0.5), on_tab(c, 0.8))
    kept, inner = settle('ranger un onglet de la composition'), page.evaluate(_INNER_TABS_JS, a)
    verdict(said(kept) == ({a: f'rows({a},tabs({c},{b}))'}, {}) and inner['tabs'] == [c, b],
            f"tiré sur la moitié droite de l'autre, l'onglet passe après lui ({shown}, {said(kept)})")

    verdict(inner.get('void', 0) > 30, f"la barre garde un vide où prendre le groupe ({inner})")
    shown = pull(inner['bare'], _page_void(page, state))
    kept = settle('tirer le groupe de sa composition')
    verdict('Poser' in shown.get('chip', '') and said(kept) == ({}, {c: [c, b]}),
            f"par le vide de sa barre, le groupe entier sort et devient un panneau ({shown}, {said(kept)})")

    # Le groupe, devenu un panneau, S'IMBRIQUE à côté d'une brique : refusé jusqu'au 2026-12-23.
    page.locator(f'.grid-stack-item[data-panel="{c}"]').first.scroll_into_view_if_needed()
    bar = page.locator(f'.grid-stack-item[data-panel="{c}"] .wama-brick-tabbar').first.bounding_box()
    body = page.evaluate(_SECTION_BOX_JS, a)
    shown = pull((bar['x'] + bar['width'] - 60, bar['y'] + bar['height'] / 2),
                 (body['x'] + body['w'] - 12, body['y'] + body['h'] * 0.6))
    kept, inner = settle('imbriquer un groupe d’onglets'), page.evaluate(_INNER_TABS_JS, a)
    verdict('Imbriquer à droite' in shown.get('chip', '') and said(kept) == ({a: f'columns({a},tabs({c},{b}))'}, {})
            and inner['tabs'] == [c, b] and a in inner['shown'],
            f"un groupe d'onglets s'imbrique comme une brique, du côté visé ({shown}, {said(kept)}, {inner})")

    shown = pull(on_tab(c, 0.5), _page_void(page, state))
    kept = settle('tirer un onglet de la composition')
    verdict('Poser' in shown.get('chip', '') and said(kept) == ({a: f'columns({a},{b})'}, {}),
            f"un onglet tiré dans le vide sort seul, l'autre redevient une brique ({shown}, {said(kept)})")

    # Le titre de la première brique : le panneau entier en haut, elle seule en bas.
    page.locator(f'.wama-brick-section[data-slot="{c}"]').first.scroll_into_view_if_needed()
    shown = drag(c, on(a, 0.75, 0.8))
    low = said(settle('superposer à la première brique'))
    press(c, 'fa-right-from-bracket')
    out = said(settle('sortir l’onglet de la composition'))
    high = drag(c, on(a, 0.75, 0.2))
    kept = settle('superposer au panneau composé')
    verdict(low == ({a: f'columns(tabs({a},{c}),{b})'}, {}) and out == ({a: f'columns({a},{b})'}, {})
            and said(kept) == ({a: f'columns({a},{b})'}, {a: [a, c]}),
            f"titre de la première brique : en bas elle seule, « Sortir l'onglet », en haut tout le "
            f"panneau ({shown}, {low}, {out}, {high}, {said(kept)})")
    page.evaluate("([a, b, c]) => { const lay = window.WamaLayout.page(); lay.leaveTab(c); lay.unnest(b); }", [a, b, c])
    kept = settle('rendre les trois panneaux')
    verdict(said(kept) == ({}, {}), f"les trois panneaux sont rendus ({said(kept)})")


#: Une brique et son CHEVRON : la hauteur de son panneau, de sa part, de son titre et de son corps, le
#: chevron montré ou non et ce qu'il dit, et s'il porte le focus.
_COLLAPSE_JS = """(id) => {
    const s = document.querySelector(`.wama-brick-section[data-slot="${id}"]`), it = s && s.closest('.grid-stack-item');
    if (!it) return {};
    const tall = sel => { const e = s.querySelector(sel); return e ? e.offsetHeight : 0; };
    const btn = s.querySelector(':scope > .wama-brick-head > .wama-brick-fold');
    return {panel: it.offsetHeight, part: s.offsetHeight, head: tall(':scope > .wama-brick-head'),
            body: tall(':scope > .wama-brick-body'), chevron: !!(btn && btn.offsetParent),
            open: btn && btn.getAttribute('aria-expanded') === 'true', focused: document.activeElement === btn}; }"""


def _collapse_gestures(page, state, settle, press, drag, open_page, verdict):
    """REPLIER une brique à son titre, par choix (2026-12-23, `WAMA_VOLETS §3-ter`, premier préalable
    de la card composée) — son chevron, à la souris et au clavier : le panneau prend la hauteur de son
    titre et retrouve la sienne, après un rechargement comme disposition figée (là, le chevron ne reste
    que sur une brique repliée, ou que la page déclare) ; dans une composition, ses sœurs gardent leur
    hauteur et le panneau suit ; épinglée, sa bande suit ; tirée par son bord, elle se rouvre ; « Par
    défaut » rend ce que la page déclare. À ne pas confondre avec `_fold_gestures` (la TAILLE réduit)."""
    free = [k for k, v in state()['panels'].items() if not v['fixed'] and v.get('sections') == [k]
            and page.is_visible(f'.grid-stack > .grid-stack-item[data-panel="{k}"] .wama-brick-title')]
    if len(free) < 2:
        verdict(False, f"replier : moins de deux panneaux libres ({free})")
        return
    a, b = free[:2]
    look = lambda slot_id: page.evaluate(_COLLAPSE_JS, slot_id)                              # noqa: E731
    chevron = lambda slot_id: page.locator(f'.wama-brick-section[data-slot="{slot_id}"] '    # noqa: E731
                                           '> .wama-brick-head > .wama-brick-fold')
    near = lambda x, y, by=13: abs((x or 0) - (y or 0)) <= by          # (à une rangée près) noqa: E731

    page.click('.wama-layout-banner [data-page-layout="reset"]')       # la disposition déclarée
    settle('« Par défaut » avant de replier')
    page.evaluate(_SECTIONS_SETTLED_JS)              # l'explorateur chargé : ses hauteurs ne bougent plus
    was, places = look(a), page.evaluate('() => window.WamaLayout.page().places()')
    chevron(a).click()
    kept, shut = settle('replier'), look(a)
    place = (kept.get('slots') or {}).get(a) or {}
    verdict(was['chevron'] and was['open'] and was['body'] > 0 and shut['body'] == 0 and not shut['open']
            and shut['panel'] <= shut['head'] + 24 < was['panel'] and shut['focused']
            and kept.get('collapsed') == {a: True} and place.get('open') == places[a]['h'],
            f"le chevron replie « {a} » à son titre, gardé avec sa hauteur dépliée ({was} → {shut}, "
            f"{kept.get('collapsed')}, {place})")
    before = page.evaluate('() => window.WamaLayout.page().places()')
    open_page()
    again, after = look(a), page.evaluate('() => window.WamaLayout.page().places()')
    verdict(again['body'] == 0 and near(again['panel'], shut['panel'], 1) and after == before,
            f"rechargée, repliée à la même hauteur, toutes les places identiques ({again}, "
            f"{[k for k in before if after.get(k) != before[k]]})")

    page.click('#wamaLayoutToggle')                                    # figer
    settle('figer, une brique repliée')
    frozen, other = look(a), look(b)
    chevron(a).click()
    kept, back = settle('déplier, figé'), look(a)
    verdict(frozen['chevron'] and frozen['body'] == 0 and not other['chevron'] and back['body'] > 0
            and near(back['panel'], was['panel']) and not back['chevron'] and not kept.get('collapsed'),
            f"figé, le chevron reste sur la brique repliée seule, et la rend à sa hauteur ({frozen}, "
            f"voisine {other['chevron']}, {was['panel']} → {back}, {kept.get('collapsed')})")
    page.click('#wamaLayoutToggle')                                    # rouvrir
    settle('rouvrir la disposition')
    same = page.evaluate('() => window.WamaLayout.page().places()')
    verdict(same == places, f"replier puis déplier rend les places d'avant "
                            f"({ {k: (places[k], same.get(k)) for k in places if same.get(k) != places[k]} })")

    chevron(a).focus()
    page.keyboard.press('Enter')
    settle('replier au clavier')
    keyed = look(a)
    page.keyboard.press('Space')
    settle('déplier au clavier')
    verdict(keyed['body'] == 0 and keyed['focused'] and look(a)['body'] > 0,
            f"au clavier : Entrée replie, Espace déplie, le focus reste au chevron ({keyed})")

    page.evaluate("([a, b]) => window.WamaLayout.page().nest(b, a, 'bottom')", [a, b])
    settle('imbriquer pour replier')
    first, second = look(a), look(b)
    chevron(b).click()
    kept, top, low = settle('replier dans une composition'), look(a), look(b)
    verdict(low['body'] == 0 and top['body'] > 0 and near(top['part'], first['part'])
            and near(first['panel'] - top['panel'], second['part'] - low['part']),
            f"dans une composition, la fille repliée rend sa hauteur au panneau, sa sœur garde la sienne "
            f"({first}, {second} → {top}, {low})")
    page.evaluate("([a, b]) => window.WamaLayout.page().collapse([a, b])", [a, b])
    settle('replier toute la composition')
    both = [look(a), look(b)]
    verdict(all(x['body'] == 0 and x['head'] > 0 for x in both)
            and both[0]['panel'] <= both[0]['head'] + both[1]['head'] + 26,
            f"une composition toute repliée garde les titres de ses filles ({both})")
    page.evaluate("([a, b]) => { const lay = window.WamaLayout.page(); lay.expand([a, b]); }", [a, b])
    settle('déplier toute la composition')
    verdict(near(look(a)['panel'], first['panel']) and near(look(b)['part'], second['part']),
            f"dépliée, elle retrouve ses hauteurs ({first} → {look(a)})")
    page.evaluate("(b) => window.WamaLayout.page().unnest(b)", b)
    settle('sortir de la composition')

    page.evaluate("(a) => window.WamaLayout.page().pin(a, 'bottom')", a)
    settle('épingler pour replier')
    pinned = look(a)
    chevron(a).click()
    kept, strip = settle('replier un panneau épinglé'), look(a)
    open_page()                                                        # repliée ET épinglée, rechargée
    settle('recharger, un panneau épinglé replié')
    chevron(a).click()
    settle('déplier un panneau épinglé')
    verdict(strip['body'] == 0 and strip['panel'] <= strip['head'] + 24 < pinned['panel']
            and near(look(a)['panel'], pinned['panel']),
            f"épinglée en bas, sa bande suit le repli et revient, rechargée entre les deux ({pinned} → {strip} → {look(a)})")
    page.evaluate("(a) => window.WamaLayout.page().pin(a, null)", a)
    settle('rendre à la page')

    chevron(a).click()
    settle('replier pour tirer')
    item = page.locator(f'.grid-stack > .grid-stack-item[data-panel="{a}"]')
    item.scroll_into_view_if_needed()
    item.hover()
    box = item.bounding_box()
    grip = item.locator('> .ui-resizable-s').first.bounding_box() or {
        'x': box['x'] + box['width'] / 2, 'y': box['y'] + box['height'] - 4, 'width': 0, 'height': 0}
    x, y = grip['x'] + grip['width'] / 2, grip['y'] + grip['height'] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y + 180, steps=12)
    page.mouse.up()
    kept, drawn = settle('tirer une brique repliée'), look(a)
    verdict(drawn['body'] > 0 and near(drawn['panel'], shut['panel'] + 180, 24) and not kept.get('collapsed'),
            f"tirée par son bord, une brique repliée se rouvre à la hauteur tirée ({drawn}, {kept.get('collapsed')})")
    chevron(b).click()
    settle('replier avant « Par défaut »')
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    kept = settle('« Par défaut » déplie')
    now = page.evaluate('() => window.WamaLayout.page().places()')
    verdict(not kept.get('collapsed') and look(b)['body'] > 0 and now == places,
            f"« Par défaut » rend les briques dépliées, à leur place "
            f"({kept.get('collapsed')}, { {k: (places[k], now.get(k)) for k in places if now.get(k) != places[k]} })")


#: Une composition DÉCLARÉE, montée par `WamaLayout.composed` dans le corps d'une brique de la page (ou
#: remontée, avec ce que l'utilisateur avait choisi) : cinq parts, dont une repliée au départ, un groupe
#: d'onglets et deux côte à côte. `window.__composed` la tient, avec les montages et les choix entendus.
_COMPOSED_MOUNT_JS = """([slot, state]) => {
    const old = document.getElementById('composedWitness');
    if (old) old.remove();
    const host = document.createElement('div');
    host.id = 'composedWitness';
    window.WamaLayout.page().elementOf(slot).querySelector(`.wama-brick-section[data-slot="${slot}"] > .wama-brick-body`).prepend(host);
    const heard = [], mounted = [];
    const part = (title, px) => ({title, mount: body => {
        mounted.push(title);
        body.innerHTML = '<div style="height:' + px + 'px">' + title + '</div>'; }});
    const card = window.WamaLayout.composed(host, {
        tree: {rows: [{brick: 'entry', collapsed: true},
                      {tabs: [{brick: 'inputs'}, {brick: 'preview'}]},
                      {columns: [{brick: 'settings', size: 2}, {brick: 'actions'}, {brick: 'gone'}]}]},
        parts: {entry: part('Entrée', 40), inputs: part("Éléments d'entrée", 60), preview: part('Prévisualisation', 150),
                settings: part('Réglages', 80), actions: part('Actions', 50)},
        state, onState: s => heard.push(s)});
    window.__composed = {card, heard, mounted}; }"""

#: Ce que la composition montre : chaque part (son titre, son corps, sa place), ses onglets, sa hauteur.
_COMPOSED_LOOK_JS = """() => {
    const host = document.getElementById('composedWitness'), parts = {};
    host.querySelectorAll('[data-part]').forEach(s => {
        const r = s.getBoundingClientRect(), tall = c => s.querySelector(':scope > ' + c).offsetHeight;
        parts[s.dataset.part] = {head: tall('.wama-brick-head'), body: tall('.wama-brick-body'),
                                 x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width)}; });
    const bodies = [...host.querySelectorAll('.wama-brick-body')];
    return {parts, tabs: [...host.querySelectorAll('.wama-brick-tab')].filter(t => t.offsetHeight).map(t => t.textContent),
            open: [...host.querySelectorAll('.wama-brick-tab.is-active')].map(t => t.dataset.tab),
            height: host.offsetHeight, scrolls: bodies.some(b => b.scrollHeight > b.clientHeight + 1 && b.offsetHeight),
            mounted: window.__composed.mounted, heard: window.__composed.heard, state: window.__composed.card.state()}; }"""


def _composed_brick_gestures(page, state, settle, press, drag, open_page, verdict):
    """Une composition DÉCLARÉE, sans moteur de grille (2026-12-23, `WamaLayout.composed`, dernier préalable
    de la card universelle) : les mêmes titres, onglets et triangles que la page, chaque part à la hauteur
    de son contenu ; ce qui ne se montre pas ne se monte pas ; le choix se dit et se reprend ; côte à côte
    ou l'une sous l'autre selon la LARGEUR de la brique ; et la page, qui range la brique qui la porte, ne
    range pas ses parts. Montée dans une FILLE d'une composition de la page : le cas le plus imbriqué."""
    a, b = [k for k, v in state()['panels'].items() if not v['fixed'] and v.get('sections') == [k]
            and page.is_visible(f'.grid-stack > .grid-stack-item[data-panel="{k}"] .wama-brick-title')][:2]
    look = lambda: page.evaluate(_COMPOSED_LOOK_JS)                                          # noqa: E731
    fold = lambda part: page.locator(f'#composedWitness [data-part="{part}"] .wama-brick-fold')   # noqa: E731
    mount = lambda kept=None: page.evaluate(_COMPOSED_MOUNT_JS, [b, kept])                   # noqa: E731
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.evaluate("([a, b]) => window.WamaLayout.page().nest(b, a, 'bottom')", [a, b])
    settle('une brique fille pour la porter')
    mount()
    settle('monter une composition déclarée')
    was, p = look(), look()['parts']
    verdict(p['entry']['body'] == 0 and p['entry']['head'] > 0 and p['inputs']['body'] == 60 and p['preview']['head'] == 0
            and p['settings']['body'] >= 80 and p['actions']['body'] >= 50 and not was['scrolls']
            and p['settings']['y'] == p['actions']['y'] and p['settings']['w'] > p['actions']['w']
            and 'gone' not in p and was['tabs'] == ["Éléments d'entrée", 'Prévisualisation'],
            f"une composition déclarée se rend telle quelle, chaque part à la hauteur de son contenu ({was})")
    verdict(was['mounted'] == ["Éléments d'entrée", 'Réglages', 'Actions'] and was['heard'] == []
            and was['state'] == {'collapsed': {}, 'active': []},
            f"ce qui ne se montre pas ne se monte pas, et rien n'est à garder ({was['mounted']}, {was['state']})")

    page.click('#composedWitness .wama-brick-tab[data-tab="preview"]')
    fold('entry').click()
    fold('settings').focus()
    page.keyboard.press('Enter')
    page.wait_for_timeout(200)
    now, p = look(), look()['parts']
    chosen = {'collapsed': {'entry': False, 'settings': True}, 'active': ['preview']}
    verdict(p['preview']['body'] == 150 and p['inputs']['head'] == 0 and p['entry']['body'] == 40
            and p['settings']['body'] == 0 and p['settings']['head'] > 0 and p['actions']['body'] >= 50
            and now['mounted'].count('Prévisualisation') == 1 and now['heard'][-1:] == [chosen],
            f"un onglet, un triangle à la souris, un autre au clavier : montrés, montés une fois, dits "
            f"({now['mounted']}, {now['heard'][-1:]}, {p})")
    mount(now['state'])
    again = look()
    verdict(again['parts'] == p and again['open'] == ['preview'] and again['state'] == chosen,
            f"remontée avec ce qu'on avait choisi, elle est la même ({again['state']}, {again['open']})")
    page.evaluate('() => window.__composed.card.reset()')
    back = look()
    verdict(back['open'] == ['inputs'] and back['parts']['entry']['body'] == 0 and back['parts']['settings']['body'] >= 80
            and back['state'] == {'collapsed': {}, 'active': []},
            f"rendue à sa déclaration ({back['state']}, {back['open']})")

    page.evaluate("() => { document.getElementById('composedWitness').style.width = '260px'; }")
    thin = look()['parts']
    page.evaluate("() => { document.getElementById('composedWitness').style.width = ''; }")
    verdict(thin['actions']['y'] > thin['settings']['y'] and thin['actions']['x'] == thin['settings']['x']
            and min(thin['actions']['w'], thin['settings']['w']) >= 250,
            f"étroite, les parts côte à côte passent l'une sous l'autre, à toute la largeur ({thin})")
    page.evaluate("""() => { const c = window.__composed.card;
        c.setShown('settings', false); c.setShown('actions', false); c.setShown('inputs', false); }""")
    less = look()
    verdict(less['tabs'] == ['Prévisualisation'] and less['open'] == ['preview'] and less['parts']['settings']['head'] == 0
            and less['state'] == {'collapsed': {}, 'active': []},
            f"une part sans contenu se retire, sans être un choix à garder ({less})")

    # La PAGE range la brique qui la porte, jamais ses parts. Son panneau est refait APRÈS le montage :
    # la grille relève les titres qui la tirent à ce moment-là (contre-épreuve du 2026-12-23).
    mount()
    page.evaluate("([a, b]) => { const lay = window.WamaLayout.page(); lay.unnest(b); lay.nest(b, a, 'bottom'); }", [a, b])
    settle('refaire le panneau qui la porte')
    before = page.evaluate('() => window.WamaLayout.show(window.WamaLayout.page().describe().zones.centre)')
    page.evaluate("() => document.getElementById('composedWitness').scrollIntoView({block: 'center'})")
    grabbed = []
    for selector in ('[data-part="actions"] .wama-brick-title', '.wama-brick-tab[data-tab="inputs"]'):
        box = page.locator(f'#composedWitness {selector}').first.bounding_box()
        page.mouse.move(box['x'] + 6, box['y'] + box['height'] / 2)
        page.mouse.down()
        page.mouse.move(box['x'] + 90, box['y'] + 130, steps=10)
        grabbed.append(page.evaluate(_DROP_SHOWN_JS).get('dropping'))
        page.mouse.up()
    tab = page.locator('#composedWitness .wama-brick-tab[data-tab="preview"]').bounding_box()
    other = next(k for k, v in state()['panels'].items() if k not in (a, b) and not v['fixed'])
    aimed = drag(other, (tab['x'] + tab['width'] / 2, tab['y'] + tab['height'] / 2))
    settle('viser un onglet de la composition déclarée')
    seen = page.evaluate("([k, b]) => window.WamaLayout.bricksOf(window.WamaLayout.page().describe().zones.centre).filter(i => i === k || i === b)",
                         [other, b])
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    settle('défaire')
    verdict(not any(grabbed) and 'Prévisualisation' not in aimed.get('chip', '') and 'Imbriquer' in aimed.get('chip', '')
            and sorted(seen) == sorted([other, b]),
            f"la page ne prend ni ne vise ses parts, mais la brique qui la porte ({grabbed}, {aimed}, {seen}, {before})")
    page.click('#wamaLayoutToggle')                                    # figer
    settle('figer, une composition déclarée')
    frozen = look()
    page.click('#composedWitness .wama-brick-tab[data-tab="preview"]')
    fold('actions').click()
    read = look()
    page.click('#wamaLayoutToggle')
    settle('rouvrir')
    verdict(all(frozen['parts'][k]['head'] > 0 for k in ('entry', 'inputs', 'settings', 'actions'))
            and read['open'] == ['preview'] and read['parts']['actions']['body'] == 0,
            f"page figée, ses titres, ses onglets et ses triangles restent ({frozen['parts']}, {read['state']})")
    page.evaluate("() => document.getElementById('composedWitness').remove()")


def _nest_gestures(page, url, surface, declared, stored, verdict, errors):
    """Les gestes de `check_surface_nests`, dans l'ordre ; un geste impossible est un verdict
    rouge. Les panneaux se pilotent par leurs BOUTONS et le menu commun — ce que fait la main."""
    from wama.common.surfaces import nest_ids
    first, second = [s.id for s in surface.slots if s.zone == 'grid'][:2]
    guarded = []

    def composed(kept, head):
        """Les briques de la brique COMPOSÉE `head` gardée au serveur (`nests`, marche 4), dans l'ordre."""
        tree = _own_nests(kept).get(head)
        return nest_ids(tree) if tree else []

    def state():
        return page.evaluate(_NEST_STATE_JS)

    def guard(after):
        """La garde PERMANENTE, après CHAQUE geste et chaque ouverture — pas seulement après le
        premier épinglage, où elle seule était mesurée (le défaut du 2026-10-27 venait après)."""
        faults = page.evaluate(_SAFE_AREA_JS)
        guarded.append(after)
        if faults:
            verdict(False, f"zone sûre rompue après « {after} » : {faults[:3]}")

    # Les envois de la disposition EN VOL : lire la base avant leur réponse rendait des rouges
    # intermittents sur un serveur chargé (trois gestes différents en dix passages, le 2026-10-27 —
    # la page montrait le bon état, la base pas encore).
    inflight = {'n': 0}

    def _layout_post(request):
        return request.method == 'POST' and '/layout/' in request.url

    page.on('request', lambda r: inflight.update(n=inflight['n'] + 1) if _layout_post(r) else None)
    for done in ('requestfinished', 'requestfailed'):
        page.on(done, lambda r: inflight.update(n=inflight['n'] - 1) if _layout_post(r) else None)

    def settle(after='geste'):
        page.wait_for_timeout(600)                   # la garde part 300 ms après le geste
        for _ in range(100):                         # puis sa réponse, au plus 10 s
            if inflight['n'] <= 0:
                break
            page.wait_for_timeout(100)
        guard(after)
        return _in_plain_thread(stored) or {}

    def press(slot_id, icon):
        page.locator(f'.wama-brick-section[data-slot="{slot_id}"] > .wama-brick-head '
                     f'button:has(i.{icon})').first.click()

    def pick(text):
        page.locator('.wama-card-menu button.wama-cm-item', has_text=text).first.click()

    def drag(slot_id, to):
        """Glisse un panneau par son titre jusqu'à `to` (x, y) ; rend ce que la page MONTRAIT
        juste avant le lâcher (bande active, repère, pastille)."""
        title = page.locator(f'.wama-brick-section[data-slot="{slot_id}"] > .wama-brick-head '
                             f'.wama-brick-title').first
        b = title.bounding_box()
        page.mouse.move(b['x'] + 4, b['y'] + b['height'] / 2)
        page.mouse.down()
        page.mouse.move(to[0], to[1], steps=14)
        page.wait_for_timeout(250)
        shown = page.evaluate(_DROP_SHOWN_JS)
        page.mouse.up()
        return shown

    def open_page():
        page.goto(url, wait_until='load', timeout=45000)
        page.wait_for_selector('#wamaLayoutToggle', timeout=20000)
        page.wait_for_timeout(800)
        guard('ouverture')

    try:
        open_page()
        page.click('#wamaLayoutToggle')            # disposition modifiable
        before = settle()
        page.evaluate(_MARK_SECTION_JS, first)
        title = page.evaluate(_MARK_SECTION_JS, second)

        # SUPERPOSER EN ONGLETS par le TITRE (marche 3, 2026-12-21 — la grammaire unique de Fabien,
        # alignée sur Adobe Premiere ; jusque-là le même lâcher EMPILAIT, 2026-10-28) : glisser le
        # titre d'un panneau sur celui d'un autre, dans sa moitié droite, l'y range en onglet APRÈS
        # lui, à la place qu'avait la cible quand on l'a visée, au premier plan. Un clic sur un
        # onglet l'ouvre ; « Sortir » rend l'état d'avant au reste du scénario.
        head = page.locator(f'.wama-brick-section[data-slot="{first}"] > .wama-brick-head').first.bounding_box()
        shown = drag(second, (head['x'] + head['width'] * 0.75, head['y'] + head['height'] / 2))
        kept, now = settle('superposer par le titre'), state()
        origin = ((before.get('slots') or {}).get(first)
                  or next({'x': s.x, 'y': s.y} for s in surface.slots if s.id == first))
        place = (kept.get('slots') or {}).get(first) or {}
        tabs = page.evaluate(_TABS_SHOWN_JS, first)
        verdict(shown.get('line') and 'Superposer' in shown.get('chip', '')
                and (now['panels'].get(first) or {}).get('sections') == [first, second]
                and (kept.get('tabs') or {}).get(first) == {'ids': [first, second], 'active': second}
                and not _own_nests(kept)
                and tabs == {'tabs': [first, second], 'active': second, 'shown': [second]}
                and (place.get('x'), place.get('y')) == (origin['x'], origin['y']),
                f"glisser un titre sur un titre de la page : superposés en onglets, à la place de la "
                f"cible, le lâché au premier plan ({shown}, {kept.get('tabs')}, {tabs}, place {place} / "
                f"{origin})")
        page.locator(f'.wama-brick-tab[data-tab="{first}"]').first.click()
        kept = settle('ouvrir un onglet')
        tabs = page.evaluate(_TABS_SHOWN_JS, first)
        verdict(tabs and tabs['active'] == first and tabs['shown'] == [first]
                and (kept.get('tabs') or {}).get(first, {}).get('active') == first,
                f"cliquer un onglet l'ouvre, gardé avec la disposition ({tabs}, {kept.get('tabs')})")
        page.locator(f'.wama-brick-tab[data-tab="{second}"]').first.click()
        settle('ouvrir l’autre onglet')
        press(second, 'fa-right-from-bracket')
        kept, now = settle('sortir du groupe'), state()
        verdict(not kept.get('tabs') and (now['panels'].get(first) or {}).get('sections') == [first]
                and (now['panels'].get(second) or {}).get('sections') == [second],
                f"« Sortir » : chaque brique reprend un panneau à elle ({kept.get('tabs')})")
        # IMBRIQUER par le menu du titre (« Imbriquer dans ce panneau », la pile d'avant le
        # 2026-12-21 devenue une brique composée) : l'une sous l'autre.
        press(first, 'fa-object-group')
        pick(title)
        kept, now = settle(), state()
        same = page.evaluate(_IN_SHELL_JS, [first, second])
        verdict((now['panels'].get(first) or {}).get('sections') == [first, second]
                and second not in now['panels'] and same
                and composed(kept, first) == [first, second]
                and 'rows' in _own_nests(kept).get(first, {}),
                f"imbriquer : un seul panneau, les MÊMES briques l'une sous l'autre, gardé au serveur "
                f"({now['panels'].get(first)}, {kept.get('nests')})")

        rows_before = now['rows']
        press(first, 'fa-thumbtack')
        pick('En bas de la fenêtre')
        kept, now = settle(), state()
        box = now['panels'][first]
        verdict(now['rows'] < rows_before and (kept.get('slots') or {}).get(first),
                f"la page se referme derrière le panneau épinglé ({rows_before} → {now['rows']} "
                f"rangées) et sa place reste gardée ({(kept.get('slots') or {}).get(first)})")
        height = box['rect'][3] - box['rect'][1]
        verdict(box['fixed'] and box['docked'] == 'bottom'
                and box['rect'][3] <= now['viewport'][1] - now['footer'] + 1
                and box['rect'][1] >= now['header'] - 1
                and abs(now['padBottom'] - (32 + height)) <= 2
                and kept.get('docked') == {'bottom': [[first]]},
                f"épinglé en bas : au-dessus du pied, la page s'en écarte ({box}, pied "
                f"{now['footer']}, marge {now['padBottom']}, {kept.get('docked')})")

        press(first, 'fa-thumbtack')
        pick('À gauche')
        kept, now = settle(), state()
        box = now['panels'][first]
        verdict(box['fixed'] and box['docked'] == 'left'
                and box['rect'][0] >= now['gutterLeft'] - 1 and box['rect'][1] >= now['header'] - 1
                and box['rect'][3] <= now['viewport'][1] - now['footer'] + 1
                and abs(now['padLeft'] - (box['rect'][2] - box['rect'][0])) <= 2
                and kept.get('docked') == {'left': [[first]]},
                f"épinglé à gauche : une colonne fixe sous l'en-tête, la page s'en écarte ({box}, "
                f"volet {now['gutterLeft']}, marge {now['padLeft']}, {kept.get('docked')})")

        open_page()
        now = state()
        verdict((now['panels'].get(first) or {}).get('sections') == [first, second]
                and now['panels'][first]['docked'] == 'left',
                f"rechargement : la brique composée et son bord rendus tels quels ({now['panels'].get(first)})")

        press(first, 'fa-chevron-down')
        kept, now = settle(), state()
        verdict((now['panels'].get(second) or {}).get('sections') == [second, first]
                and now['panels'][second]['docked'] == 'left'
                and kept.get('docked') == {'left': [[second]]} and list(_own_nests(kept)) == [second],
                f"descendre la tête : la nouvelle tête porte la brique composée et l'épinglage "
                f"({now['panels'].get(second)}, {kept.get('docked')})")

        press(first, 'fa-object-ungroup')
        kept, now = settle(), state()
        verdict((now['panels'].get(first) or {}).get('sections') == [first]
                and (now['panels'].get(second) or {}).get('sections') == [second]
                and not _own_nests(kept) and now['panels'][second]['docked'] == 'left',
                f"détacher : deux panneaux, l'épinglage reste au panneau ({kept.get('nests')})")

        press(second, 'fa-thumbtack')
        pick('Dans la page')
        kept, now = settle(), state()
        verdict(not now['panels'][second]['fixed'] and not kept.get('docked') and now['padLeft'] == 0,
                f"« Dans la page » : désépinglé, plus de marge ({now['panels'][second]}, "
                f"{kept.get('docked')})")

        # FIGÉE : la brique composée épinglée reste à son bord, ses outils d'atelier disparaissent, et
        # l'épingle ne reste qu'au panneau épinglé — un panneau ordinaire n'en porte plus.
        third = next(s.id for s in surface.slots if s.id not in (first, second))
        press(first, 'fa-object-group')
        pick(title)
        press(first, 'fa-thumbtack')
        pick('En bas de la fenêtre')
        settle()
        page.click('#wamaLayoutToggle')
        kept, now = settle(), state()
        head, other = page.evaluate(_TOOLS_SHOWN_JS, first), page.evaluate(_TOOLS_SHOWN_JS, third)
        verdict(now['panels'][first]['fixed'] and now['panels'][first]['sections'] == [first, second]
                and head == {'tools': False, 'pin': True} and other and not other['pin']
                and kept.get('frozen') is True and kept.get('docked') == {'bottom': [[first]]},
                f"figée : la brique composée reste épinglée, ses outils masqués, épingle au seul panneau "
                f"épinglé ({head}, {third} : {other}, {kept.get('docked')})")

        # « Disposition par défaut » défait les COMPOSITIONS (un geste de disposition) ; l'épinglage, une
        # préférence de LECTURE, reste au panneau qui le portait.
        page.click('#wamaLayoutToggle')
        settle()
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        kept, now = settle(), state()
        verdict((now['panels'].get(first) or {}).get('sections') == [first]
                and (now['panels'].get(second) or {}).get('sections') == [second]
                and not _own_nests(kept) and kept.get('slots') is None
                and kept.get('docked') == {'bottom': [[first]]} and now['panels'][first]['fixed'],
                f"« Disposition par défaut » : compositions défaites, l'épinglage gardé "
                f"({kept.get('nests')}, {kept.get('docked')})")

        # Une brique composée ÉPINGLÉE qu'on retouche garde sa bande (2026-10-27, relevé par Fabien) :
        # imbriquer un troisième panneau, le détacher, recharger — la bande retombait à une cellule
        # (46 px), écrasée sur le pied, sa hauteur MESURÉE sur un panneau reconstruit à l'instant.
        third_title = page.evaluate(_MARK_SECTION_JS, third)
        press(first, 'fa-object-group')
        pick(title)
        settle('imbriquer dans le panneau épinglé')
        press(first, 'fa-object-group')
        pick(third_title)
        full = state()['panels'].get(first) or {}
        settle('imbriquer un troisième panneau')
        press(third, 'fa-object-ungroup')
        settle('détacher le troisième')
        after = state()['panels'].get(first) or {}
        open_page()
        reloaded = state()['panels'].get(first) or {}
        tall = [b['rect'][3] - b['rect'][1] if b.get('rect') else 0 for b in (after, reloaded)]
        verdict(full.get('sections') == [first, second, third]
                and after.get('sections') == [first, second] == reloaded.get('sections')
                and after.get('fixed') and reloaded.get('fixed')
                and min(tall) > 2 * 46 and abs(tall[0] - tall[1]) <= 2,
                f"brique composée épinglée retouchée : sa bande garde sa hauteur après « Détacher » et au "
                f"rechargement ({tall} px ; briques {full.get('sections')} → {after.get('sections')} → "
                f"{reloaded.get('sections')} ; fixe {after.get('fixed')}/{reloaded.get('fixed')})")

        # À CÔTÉ (2026-10-27, Fabien : un petit élément « se placerait à côté, collé au
        # transport ») : un panneau rejoint la LIGNE d'un panneau épinglé — même bande, même
        # hauteur, à sa droite, gardé comme une ligne ; puis il revient dans la page.
        press(third, 'fa-thumbtack')
        pick('À côté de')
        kept, now = settle('épingler à côté'), state()
        a, b = now['panels'].get(first) or {}, now['panels'].get(third) or {}
        verdict(a.get('fixed') and b.get('fixed') and b.get('docked') == 'bottom'
                and abs(a['rect'][1] - b['rect'][1]) <= 1 and abs(a['rect'][3] - b['rect'][3]) <= 1
                and b['rect'][0] >= a['rect'][2] - 1
                and kept.get('docked') == {'bottom': [[first, third]]},
                f"à côté : la même ligne de la bande, collé à droite ({a.get('rect')}, "
                f"{b.get('rect')}, {kept.get('docked')})")

        # RETAILLER sur place (2026-10-28, Fabien) : la poignée de la ligne, tirée de deux cellules
        # vers le bas — la ligne rétrécit, s'aligne sur la grille, et la place de son PREMIER
        # panneau garde la hauteur (celle qu'il retrouvera rendu à la page).
        def row_height(box):
            return box['rect'][3] - box['rect'][1]
        # La rangée de la grille (11,5 px depuis le 2026-12-21), lue au moteur : la ligne s'y aligne.
        cell = page.evaluate('() => window.WamaBrickLayout.cellHeight')
        grip = page.locator('.wama-dock-region[data-edge="bottom"] .wama-dock-resize').first.bounding_box()
        gx, gy = grip['x'] + grip['width'] / 2, grip['y'] + grip['height'] / 2
        page.mouse.move(gx, gy)
        page.mouse.down()
        page.mouse.move(gx, gy + 2 * 46, steps=8)
        page.mouse.up()
        want = round((row_height(a) - 2 * 46) / cell)
        kept, now = settle('retailler la ligne'), state()
        a, b = now['panels'].get(first) or {}, now['panels'].get(third) or {}
        verdict(((kept.get('slots') or {}).get(first) or {}).get('h') == want
                and abs(row_height(a) - want * cell) <= 2 and abs(row_height(b) - row_height(a)) <= 1,
                f"retailler une ligne épinglée par sa poignée : alignée sur la grille, gardée "
                f"({((kept.get('slots') or {}).get(first) or {}).get('h')} rangées, voulu {want} ; "
                f"{row_height(a)} / {row_height(b)} px)")

        # La taille du PREMIER panneau (2026-10-28, Fabien : la taille du plus grand laissait un
        # vide sous le transport) : posé à côté d'un panneau plus BAS, un panneau prend sa hauteur.
        press(third, 'fa-thumbtack')
        pick('Dans la page')
        settle('rendre à la page')
        press(third, 'fa-thumbtack')
        pick('En bas de la fenêtre')
        settle('épingler seul')
        press(first, 'fa-thumbtack')
        pick(f'À côté de « {third_title}')
        kept, now = settle('à côté d’un panneau plus bas'), state()
        a, b = now['panels'].get(first) or {}, now['panels'].get(third) or {}
        low = ((kept.get('slots') or {}).get(third) or {}).get('h', 0) * cell
        verdict(kept.get('docked') == {'bottom': [[third, first]]} and low
                and abs(row_height(b) - low) <= 2 and abs(row_height(a) - row_height(b)) <= 1,
                f"la ligne prend la taille de son premier panneau, pas du plus grand "
                f"({row_height(b)} / {row_height(a)} px, premier {low} px, {kept.get('docked')})")
        # RÉDUITE EN BANDE (B17, marche 2, 2026-12-19) : dans cette ligne basse, la brique composée n'a pas la
        # place de ses deux briques — celle dont la part tombe sous le minimum ne montre plus que
        # son titre (il en gardait 16 px de corps illisible, mesuré), et rend sa place à l'autre ;
        # la ligne rendue à la page, elle se rouvre.
        sizes = (a.get('heights') or {})
        squeezed = [s for s in a.get('sections') or [] if s in (a.get('reduced') or [])]
        # … et ne garde que la hauteur de son titre (revérification du 2026-12-21 : un poids posé en
        # ligne passait devant la règle, la brique réduite gardait sa part, vide sous son titre).
        verdict(squeezed and all(sizes[s][1] > 0 and sizes[s][2] == 0 and sizes[s][0] <= sizes[s][1] + 2
                                 for s in squeezed)
                and all(sizes[s][2] > 0 for s in a.get('sections') or [] if s not in squeezed)
                and len(squeezed) < len(a.get('sections') or []),
                f"une brique composée trop basse : la brique sous le minimum réduite à son titre, l'autre "
                f"garde son corps ({a.get('sections')}, réduites {squeezed}, [section, titre, corps] "
                f"{sizes})")
        press(third, 'fa-thumbtack')
        pick('Dans la page')
        settle('rendre à la page')
        back = state()['panels'].get(first) or {}
        verdict(back.get('sections') == a.get('sections') and not back.get('reduced'),
                f"la ligne défaite, la brique composée reprend sa hauteur : la bande se rouvre "
                f"({back.get('sections')}, réduites {back.get('reduced')}, {back.get('heights')})")

        # Le GLISSER-DÉPOSER (2026-10-27, Fabien : « par simple drag&drop aux extrémités de la
        # zone centrale, on visualise directement si l'élément va se fixer ») : les mêmes gestes
        # que les menus, à la souris — la zone d'un bord, à côté, rendu à la page, imbriqué. Les
        # zones de bord, retirées par la marche 3, RÉTABLIES le soir même (Fabien : « il faut
        # garder les zones et les afficher comme c'était déjà le cas ») : ce geste les garde.
        frame = lambda: page.evaluate(_FRAME_BOX_JS)
        f = frame()
        shown = drag(third, (f['x'] + f['w'] / 2, f['y'] + 8))
        kept, now = settle('glisser au bord du haut'), state()
        verdict(shown.get('dropping') and shown.get('zone') == 'top' and 'haut' in shown.get('chip', '')
                and (now['panels'].get(third) or {}).get('docked') == 'top'
                and kept.get('docked') == {'top': [[third]], 'bottom': [[first]]},
                f"glisser au bord : la zone du haut s'éclaire, la pastille le dit, lâché il s'y "
                f"place ({shown}, {kept.get('docked')})")
        box = now['panels'][first]['rect']
        # Dans la bande EXTÉRIEURE de son bord droit : là où plusieurs niveaux se rejoignent (la ligne
        # épinglée, la brique composée, sa brique), la bande se partage, la ligne au bord (décision de
        # Fabien du 2026-12-22) — elle visait 10 % de la largeur, la part de la brique composée depuis.
        # À la mi-hauteur de sa PREMIÈRE brique : celle du panneau tombe sur la frontière de ses deux
        # briques depuis que chacune prend la hauteur qu'elle demande (4.2b, 2026-12-23).
        top = page.evaluate(_SECTION_BOX_JS, first)
        shown = drag(third, (box[2] - (box[2] - box[0]) * 0.03, top['y'] + top['h'] / 2))
        kept, now = settle('glisser à côté'), state()
        verdict(shown.get('hint') and 'À côté' in shown.get('chip', '')
                and kept.get('docked') == {'bottom': [[first, third]]},
                f"glisser sur le côté d'un panneau épinglé : à côté, dans sa ligne ({shown}, "
                f"{kept.get('docked')})")
        f = frame()
        shown = drag(third, (f['x'] + f['w'] / 2, f['y'] + f['h'] * 0.4))
        kept, now = settle('glisser dans la page'), state()
        verdict('page' in shown.get('chip', '') and kept.get('docked') == {'bottom': [[first]]}
                and not (now['panels'].get(third) or {}).get('fixed'),
                f"un panneau épinglé glissé dans la page y revient ({shown}, {kept.get('docked')})")
        # Le bord INTÉRIEUR d'une brique d'un panneau épinglé (décision de Fabien du 2026-12-22 : la
        # même grammaire partout) : la part intérieure de la bande de son bord droit l'imbrique de ce
        # côté, DANS la composition épinglée — puis détachée, elle revient à la page.
        box = page.evaluate(_SECTION_BOX_JS, second)
        shown = drag(third, (box['x'] + box['w'] * 0.8, box['y'] + box['h'] * 0.5))
        kept, now = settle('imbriquer dans un panneau épinglé'), state()
        tree = _own_nests(kept).get(first) or {}
        verdict(shown.get('hint') and 'Imbriquer à droite de' in shown.get('chip', '')
                and composed(kept, first) == [first, second, third]
                and any('columns' in part and nest_ids(part) == [second, third] for part in tree.get('rows', []))
                and kept.get('docked') == {'bottom': [[first]]},
                f"lâchée sur le bord intérieur droit d'une brique épinglée : à sa droite, dans la "
                f"composition épinglée ({shown}, {kept.get('nests')}, {kept.get('docked')})")
        press(third, 'fa-object-ungroup')
        kept = settle('détacher de la composition épinglée')
        verdict(composed(kept, first) == [first, second] and kept.get('docked') == {'bottom': [[first]]},
                f"détachée, la composition épinglée redevient la sienne ({kept.get('nests')})")

        # IMBRIQUER DANS UNE BRIQUE DE LA PAGE (marche 4, 2026-12-21 — Fabien : « déposer à
        # l'intérieur d'une brique UI hors des bords place la brique à l'intérieur de celle sur
        # laquelle on dépose », et son bord intérieur la place de ce côté) : lâchée sur le bord
        # droit d'une brique de la page, les deux côte à côte en UNE brique ; détachée, puis lâchée
        # en son centre, dessous. Une fenêtre haute pour que la brique tirée et sa cible se voient.
        page.set_viewport_size({'width': 1500, 'height': 2600})
        page.wait_for_timeout(500)
        free = [k for k, v in state()['panels'].items()
                if k not in (first, second, third) and not v['fixed'] and v.get('sections') == [k]]
        if not free:
            verdict(False, "imbriquer dans la page : aucun quatrième panneau libre sur la surface témoin")
        else:
            fourth = free[0]
            # Marquées APRÈS le dernier rechargement : « les MÊMES sections », pas des copies.
            page.evaluate(_MARK_SECTION_JS, third)
            page.evaluate(_MARK_SECTION_JS, fourth)
            box = page.evaluate(_SECTION_BOX_JS, third)
            room = page.evaluate(_ROOM_JS, [third, fourth])
            shown = drag(fourth, (box['x'] + box['w'] * 0.85, box['y'] + box['h'] * 0.55))
            kept, now = settle('imbriquer sur le bord droit'), state()
            nest = page.evaluate(_NEST_SHOWN_JS, third) or {}
            rect = nest.get('rects') or {}
            verdict(shown.get('hint') and 'Imbriquer à droite de' in shown.get('chip', '')
                    and composed(kept, third) == [third, fourth]
                    and 'columns' in _own_nests(kept).get(third, {})
                    and nest.get('dir') == 'columns' and fourth not in now['panels']
                    and page.evaluate(_IN_SHELL_JS, [third, fourth])
                    and rect.get(fourth) and rect.get(third)
                    and rect[fourth][0] >= rect[third][2] - 1 and abs(rect[fourth][1] - rect[third][1]) <= 2,
                    f"lâchée sur le bord droit d'une brique de la page : les deux côte à côte en une "
                    f"brique composée ({shown}, {kept.get('nests')}, {nest})")
            # CÔTE À CÔTE, chacune garde sa largeur s'il y a la place à côté — comme l'une sous l'autre
            # chacune garde sa hauteur (décision de Fabien du 2026-12-22) : la composée prend les
            # colonnes libres à droite de la visée, autant que la largeur de la posée.
            width = ((kept.get('slots') or {}).get(third) or {}).get('w')
            weights = [part.get('size') for part in _own_nests(kept).get(third, {}).get('columns', [])]
            want = room and room['w'] + min(room['moved'], room['free'])
            verdict(room and room['free'] > 0 and width == want
                    and weights == ([room['w'], room['moved']] if room['free'] >= room['moved'] else weights),
                    f"côte à côte, chacune garde sa largeur quand la place libre le permet ({room} → "
                    f"{width} colonnes, voulu {want}, poids {weights})")
            press(fourth, 'fa-object-ungroup')
            kept = settle('détacher de la brique composée')
            # Au centre d'une brique seule, chacune garde sa hauteur et le panneau prend leur somme
            # — la règle du centre d'un panneau épinglé et du menu (revérification du 2026-12-21).
            heights = [((kept.get('slots') or {}).get(i) or {}).get('h') for i in (third, fourth)]
            box = page.evaluate(_SECTION_BOX_JS, third)
            shown = drag(fourth, (box['x'] + box['w'] * 0.5, box['y'] + box['h'] * 0.55))
            kept, now = settle('imbriquer au centre'), state()
            nest = page.evaluate(_NEST_SHOWN_JS, third) or {}
            rect = nest.get('rects') or {}
            verdict(shown.get('hint') and 'Imbriquer dans' in shown.get('chip', '')
                    and composed(kept, third) == [third, fourth]
                    and 'rows' in _own_nests(kept).get(third, {})
                    and nest.get('dir') == 'rows' and fourth not in now['panels']
                    and rect.get(fourth) and rect.get(third) and rect[fourth][1] >= rect[third][3] - 1
                    and all(heights)
                    and [p.get('size') for p in _own_nests(kept).get(third, {}).get('rows', [])] == heights
                    and ((kept.get('slots') or {}).get(third) or {}).get('h') == sum(heights),
                    f"lâchée au centre d'une brique de la page : dedans, dessous, chacune sa hauteur "
                    f"({shown}, {heights} → {((kept.get('slots') or {}).get(third) or {}).get('h')}, "
                    f"{kept.get('nests')}, {nest})")
            press(fourth, 'fa-object-ungroup')
            kept = settle('détacher de nouveau')
            verdict(not composed(kept, third), f"détachée : la page retrouve deux panneaux ({kept.get('nests')})")
        page.set_viewport_size({'width': 1500, 'height': 1000})
        page.wait_for_timeout(500)
        now = state()                                # les places à la fenêtre rendue
        # Le centre de sa DERNIÈRE brique (2026-12-22 : les briques d'un panneau épinglé offrent la
        # grammaire de la page — le centre du panneau entier tombait sur la frontière de ses deux).
        box = page.evaluate(_SECTION_BOX_JS, second)
        shown = drag(third, (box['x'] + box['w'] / 2, box['y'] + box['h'] / 2))
        kept, now = settle('glisser au centre'), state()
        # Son CENTRE l'IMBRIQUE (Fabien, 2026-12-21 : « déposer à l'intérieur d'une brique UI hors
        # des bords place la brique à l'intérieur de celle sur laquelle on dépose »).
        verdict(shown.get('hint') and 'Imbriquer' in shown.get('chip', '')
                and composed(kept, first) == [first, second, third]
                and kept.get('docked') == {'bottom': [[first]]} and not kept.get('tabs')
                and (now['panels'].get(first) or {}).get('fixed'),
                f"glisser au centre d'un panneau épinglé : imbriqué dedans ({shown}, "
                f"{kept.get('nests')}, {kept.get('docked')})")

        # Téléphone : une colonne fixe n'y a pas sa place — le panneau reste dans la page, et
        # rien n'est réécrit (le bord reste gardé pour la fenêtre large).
        press(first, 'fa-thumbtack')
        pick('À gauche')
        kept_wide = settle()
        page.set_viewport_size({'width': 600, 'height': 900})
        open_page()
        kept, now = settle(), state()
        verdict(not (now['panels'].get(first) or {}).get('fixed') and now['padLeft'] == 0
                and kept == kept_wide and kept.get('docked') == {'left': [[first]]},
                f"téléphone : la colonne reste dans la page, rien de réécrit "
                f"({now['panels'].get(first)}, {kept.get('docked')}, marge {now['padLeft']}, "
                f"réécrit : { {k: (kept_wide.get(k), kept.get(k)) for k in set(kept) | set(kept_wide) if kept.get(k) != kept_wide.get(k)} })")

        # DES ONGLETS QUI PORTENT UNE COMPOSITION, d'une page rendue à sa disposition déclarée.
        page.set_viewport_size({'width': 1500, 'height': 2600})
        open_page()
        press(first, 'fa-thumbtack')
        pick('Dans la page')
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        settle('disposition par défaut')
        _composed_tab_gestures(page, state, settle, press, drag, open_page, verdict)
        _inner_tab_gestures(page, state, settle, press, drag, open_page, verdict)
        _collapse_gestures(page, state, settle, press, drag, open_page, verdict)
        _composed_brick_gestures(page, state, settle, press, drag, open_page, verdict)
        _interface_gestures(page, state, settle, press, drag, open_page, verdict)
        _part_gestures(page, surface, state, settle, open_page, verdict)
        _keyboard_gestures(page, state, settle, open_page, verdict)
        _whole_centre_gesture(page, surface, state, settle, verdict)
    except Exception as error:
        verdict(False, f"geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:200]}")
    verdict(len(guarded) >= 15,f"garde permanente : zone sûre mesurée après {len(guarded)} gestes "
                                f"et ouvertures")
    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdict(not shown, f"aucune erreur JS ({shown[:3]})")


@contextmanager
def _undisposed(uid, keys):
    """Les pages `keys` (clés de disposition) comme JAMAIS disposées par le compte de test, le temps d'un
    scénario ; en sortie, sa disposition, son domaine retenu et ses sessions rendus tels quels. Rend
    `stored(key)`, ce que le serveur garde."""
    from wama.common.services.navigation import PAGE_DOMAIN_SETTING
    from wama.common.utils.user_settings import (clear_user_app_settings, get_user_app_setting,
                                                 save_user_app_settings)
    from wama.common.utils.volet import CHOICE_SETTING_PREFIX, DENSITY_FIRST, LAYOUT_SETTING

    def read(key, name):
        from django.contrib.auth import get_user_model
        return get_user_app_setting(get_user_model().objects.get(pk=uid), key, name)

    def write(key, name, value):
        from django.contrib.auth import get_user_model
        account = get_user_model().objects.get(pk=uid)
        if value is None:
            clear_user_app_settings(account, key, [name])
        else:
            save_user_app_settings(account, key, {name: value})

    before = {(key, name): _in_plain_thread(read, key, name)
              for key in keys for name in (LAYOUT_SETTING, PAGE_DOMAIN_SETTING, f'{CHOICE_SETTING_PREFIX}{key}', DENSITY_FIRST)}
    sessions_before = _session_keys()
    try:
        for key, name in before:
            if name != PAGE_DOMAIN_SETTING:
                _in_plain_thread(write, key, name, None)
        yield lambda key: _in_plain_thread(read, key, LAYOUT_SETTING)
    finally:
        for (key, name), value in before.items():
            _in_plain_thread(write, key, name, value)
        _drop_new_sessions(sessions_before)


def check_panel_layout(page_hook=None):
    """Le VOLET d'une page en briques (2026-10-28, `WAMA_VOLETS §3-ter` étape ②) — (ok, détail).

    Sur la page du journal (une page commune : aucune app nommée), avec le compte de test : le
    volet s'ouvre tel qu'avant, sans grille ni ses fichiers ; le cadenas en fait une colonne de
    panneaux, chaque section dans le sien, gardée par compte ; figée aussitôt, chaque section garde
    la hauteur qu'elle avait à l'ouverture (`_freeze_gesture`) ; une section que la page masque
    (l'aperçu, les infos) retire son panneau SANS sortir du document — l'inspecteur la retrouve —
    et revient à son rang quel que soit l'ordre où la page les montre ; une card cliquée montre
    l'aperçu ; un panneau épinglé en bas tient entre le pied et le volet, et le reste au
    rechargement ; « Disposition par défaut » garde l'épinglage ; « Dans la page » le rend à la
    colonne ; ouvert DANS UNE AUTRE FENÊTRE, il y part, la page le retrouve, une touche y est relayée
    à la page (pas une frappe de champ), et il revient à son rang à la fermeture ; la croix de son
    titre le RETIRE (garé dans la page, gardé au serveur, retiré au rechargement), la PALETTE des
    briques le remet d'un clic puis d'un glisser, « Disposition par défaut » le ramène ; figé puis rechargé, le volet redevient celui d'avant. Le réglage du compte est rendu
    tel qu'il était en sortie. `page_hook(page)` : posé avant l'ouverture (contre-épreuve)."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.volet import page_key_of

    token, uid = _test_session_key(), _test_account_id()
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    key = page_key_of('common:journal')
    verdicts = []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    with _undisposed(uid, [key]) as kept:
        url = BASE_URL.rstrip('/') + reverse('common:journal')
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                page.set_default_timeout(10000)
                errors = []
                page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                if page_hook:
                    page_hook(page)
                _panel_gestures(page, url, lambda: kept(key), verdict, errors)
            finally:
                browser.close()
    failed = [text for ok, text in verdicts if not ok]
    detail = f"volet du journal : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
    return (not failed), detail + (f" — ÉCHECS : {failed}" if failed else '')


#: Montre une section masquée et relève, image par image, l'ordre des panneaux du volet À L'ÉCRAN dès
#: qu'elle y est : une section qui passe d'abord sous sa voisine donne deux ordres.
_SHOWN_ORDERS_JS = """async (sections) => {
    const orders = [], until = performance.now() + 1500;
    const seen = () => [...document.querySelectorAll('.wama-panel-column[data-zone="panel"] > .grid-stack-item[data-panel]')]
        .filter((e) => e.offsetHeight).map((e) => [e.dataset.panel, e.getBoundingClientRect().top])
        .sort((a, b) => a[1] - b[1]).map((e) => e[0]).join(' ');
    const show = (on) => sections.forEach((id) => { document.getElementById(id).style.display = on ? '' : 'none'; });
    show(false);
    await new Promise((r) => setTimeout(r, 600));
    const count = seen().split(' ').length;
    show(true);
    while (performance.now() < until) {
        await new Promise((r) => requestAnimationFrame(r));
        const now = seen();
        if (now.split(' ').length === count + sections.length && orders[orders.length - 1] !== now) orders.push(now);
    }
    return orders;
}"""


def _unknown_sections_gesture(page, url, uid, key, verdict):
    """Une section que la disposition gardée ne CONNAÎT pas (2026-12-25, Fabien : « au rafraîchissement,
    l'ordre des sections change parfois ») se range par ses voisines déclarées, quelles que soient les
    hauteurs gardées, et se montre à sa place DÈS qu'elle arrive."""
    from django.contrib.auth import get_user_model

    from wama.common.surfaces import GRID_COLUMNS, ROW_HEIGHT
    from wama.common.utils.user_settings import save_user_app_settings
    from wama.common.utils.volet import LAYOUT_SETTING, declaration
    late = {'preview': 'media-section', 'info': 'info-section'}
    declared = [s.id for s in declaration(key).slots if s.zone == 'panel']
    # Des places BASSES : les rangées déclarées des sections manquantes tombent alors après toutes les autres.
    places = {s: {'x': 0, 'y': 4 * i, 'w': 1, 'h': 4, 'zone': 'panel'}
              for i, s in enumerate(s for s in declared if s not in late)}
    _in_plain_thread(lambda: save_user_app_settings(get_user_model().objects.get(pk=uid), key, {LAYOUT_SETTING: {
        'columns': GRID_COLUMNS, 'row_height': ROW_HEIGHT, 'frozen': False, 'slots': places}}))
    page.goto(url, wait_until='load', timeout=45000)
    page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
    page.evaluate(_SECTIONS_SETTLED_JS)
    page.evaluate(_AT_REST_JS)
    orders = page.evaluate(_SHOWN_ORDERS_JS, list(late.values()))
    shown = [o.split() for o in orders]
    verdict(len(shown) == 1 and set(late) < set(shown[0]) and shown[0] == [s for s in declared if s in shown[0]],
            f"des sections que la disposition gardée ne connaît pas se montrent d'emblée à leur rang "
            f"({orders} ; déclaré {declared})")


#: L'état du volet en briques tel que la page le montre : les panneaux de la colonne dans l'ordre
#: de la grille, le panneau de chaque section et ce qui est épinglé.
_PANEL_STATE_JS = """() => {
    const col = document.querySelector('.wama-panel-column[data-zone="panel"]');
    const ids = {preview: 'media-section', info: 'info-section'};
    // L'ordre de la colonne par l'interface d'agencement (`places`), pas par gridstack.
    const lay = window.WamaLayout && window.WamaLayout.page(), at = lay ? lay.places() : {};
    const panels = Object.keys(at).filter(id => at[id].zone === 'panel')
        .sort((a, b) => at[a].y - at[b].y);
    const docked = Array.from(document.querySelectorAll('.wama-dock-row > .grid-stack-item:not([hidden])'))
        .map(el => { const r = el.getBoundingClientRect();
                     return {panel: el.dataset.panel, edge: el.dataset.docked, left: r.left, right: r.right,
                             top: r.top, bottom: r.bottom}; });
    const foot = document.querySelector('body > footer'), volet = document.getElementById('wama-right-panel');
    // Avant le cadenas, ni moteur monté ni ses fichiers chargés (la librairie de gridstack).
    return {column: !!col, grid: !!lay || !!window.GridStack, lock: !!(document.querySelector('#wamaLayoutToggle') && !document.querySelector('[data-page-control="layout"]').hidden),
            panels: panels, docked: docked,
            inDocument: Object.values(ids).every(id => !!document.getElementById(id)),
            unwrapped: Array.from(document.querySelectorAll('#wama-right-panel .right-panel-section'))
                .filter(s => !s.closest('.grid-stack-item') && s.offsetParent).map(s => s.id),
            footerTop: foot ? foot.getBoundingClientRect().top : null,
            voletLeft: volet ? volet.getBoundingClientRect().left : null};
}"""


def _panel_gestures(page, url, stored, verdict, errors):
    """Les gestes de `check_panel_layout`, dans l'ordre ; un geste impossible est un verdict rouge."""

    def state():
        return page.evaluate(_PANEL_STATE_JS)

    def open_page():
        page.goto(url, wait_until='load', timeout=45000)
        page.wait_for_timeout(1200)
        _avatar_here(page)

    def lock():
        page.click('#wamaLayoutToggle')
        # Le premier clic charge la grille : on attend la disposition montée, pas un délai (`_centre_gestures`).
        page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
        page.wait_for_timeout(900)

    def show(ids, display):
        for element in ids:
            # Une section sortie du document n'est plus montrable : le verdict « toujours dans la
            # page » l'a déjà dit, la suite continue.
            page.evaluate("([id, d]) => { const el = document.getElementById(id); "
                          "if (el) el.style.display = d; }", [element, display])
            page.wait_for_timeout(120)

    def pin_menu(panel, choice):
        button = page.locator(f'.grid-stack-item[data-panel="{panel}"] .wama-brick-dock').first
        button.click()
        page.wait_for_timeout(300)
        # Dans le MENU de l'épingle : l'aide de la disposition (2026-10-29) cite aussi ces mots.
        page.locator('[role="menu"]').get_by_text(choice).first.click()
        page.wait_for_timeout(900)

    open_page()
    s = state()
    verdict(s['lock'] and not s['column'] and not s['grid'],
            f"ouvert tel qu'avant : cadenas, ni colonne ni grille chargée ({s})")
    opened = page.evaluate(_SECTION_HEIGHTS_JS)
    lock()
    s = state()
    verdict(s['column'] and s['panels'] and not s['unwrapped'],
            f"le cadenas fait une colonne de panneaux, chaque section dans le sien ({s})")
    page.wait_for_timeout(500)
    kept = _in_plain_thread(stored) or {}
    verdict(kept.get('frozen') is False, f"rendu modifiable, gardé au serveur ({kept})")
    _freeze_gesture(page, opened, lock, verdict)
    verdict('preview' not in s['panels'] and 'info' not in s['panels'] and s['inDocument'],
            f"aperçu et infos masqués : pas de panneau, mais toujours dans la page ({s['panels']})")
    _fit_gesture(page, s['panels'][0], verdict)
    # L'ordre de l'inspecteur d'abord (l'aperçu, puis les infos) : retirés ensemble au montage,
    # les deux avaient la même rangée — c'est leur RANG qui les remet dans l'ordre.
    show(['media-section', 'info-section'], '')
    first = state()['panels']
    show(['media-section', 'info-section'], 'none')
    show(['info-section', 'media-section'], '')
    second = state()['panels']
    ok = all('preview' in p and 'info' in p and p.index('preview') < p.index('info')
             for p in (first, second))
    verdict(ok, f"aperçu puis infos, quel que soit l'ordre où la page les montre ({first} / {second})")
    show(['media-section', 'info-section'], 'none')
    card = page.query_selector('[data-preview-url][data-id]')
    if card:
        card.click(position={'x': 30, 'y': 12})
        page.wait_for_timeout(2000)
        verdict('preview' in state()['panels'], f"une card cliquée montre l'aperçu ({state()['panels']})")
        page.keyboard.press('Escape')
        page.wait_for_timeout(800)
    target = state()['panels'][0]
    pin_menu(target, 'En bas de la fenêtre')
    s = state()
    dock = next((d for d in s['docked'] if d['panel'] == target), None)
    verdict(dock and dock['edge'] == 'bottom' and dock['bottom'] <= s['footerTop'] + 1
            and dock['right'] <= s['voletLeft'] + 1 and target not in s['panels'],
            f"« {target} » épinglé en bas, entre le pied et le volet ({dock})")
    page.wait_for_timeout(500)
    kept = _in_plain_thread(stored) or {}
    verdict(kept.get('docked') == {'bottom': [[target]]}, f"épinglage gardé au serveur ({kept})")
    open_page()
    s = state()
    verdict(s['column'] and any(d['panel'] == target for d in s['docked']),
            f"rechargé : disposé, toujours épinglé ({s['docked']})")
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.wait_for_timeout(900)
    s = state()
    verdict(any(d['panel'] == target for d in s['docked']),
            f"« Disposition par défaut » garde l'épinglage ({s['docked']})")
    pin_menu(target, 'Dans la page')
    s = state()
    verdict(target in s['panels'] and not s['docked'], f"« Dans la page » le rend à la colonne ({s})")
    _window_gestures(page, target, state, verdict, errors)
    _remove_gestures(page, open_page, state, stored, verdict)
    _side_tab_gestures(page, open_page, stored, verdict)
    lock()
    page.wait_for_timeout(500)
    kept = _in_plain_thread(stored) or {}
    open_page()
    s = state()
    # Figé sans autre changement : rendu au défaut, qui n'est plus gardé (`volet.keep_layout`).
    verdict((kept.get('frozen') is True or not kept) and not s['column'] and not s['grid'],
            f"figé puis rechargé : le volet d'avant ({kept}, {s})")
    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdict(not shown, f"aucune erreur JS ({shown[:3]})")


def _remove_gestures(page, open_page, state, stored, verdict):
    """RETIRER une brique (2026-12-01, `WAMA_VOLETS §3-ter` marche ①) : la croix de son titre,
    disposition modifiable — le panneau quitte la colonne, GARÉ (toujours dans le document),
    gardé au serveur, retiré encore au rechargement ; la PALETTE (marche ②, 2026-12-05) le remet
    d'un clic, puis d'un glisser sur la colonne ; « Disposition par défaut » le ramène."""
    target = state()['panels'][0]

    def remove():
        cross = page.locator(f'.grid-stack-item[data-panel="{target}"] '
                             '.wama-brick-layout-tools button[title^="Retirer"]').first
        try:
            cross.click()
        except Exception as exc:             # pas de croix : le geste est impossible, c'est rouge
            verdict(False, f"« {target} » : aucune croix pour le retirer ({exc})")
            return False
        page.wait_for_timeout(900)
        return True

    if not remove():
        return
    s = state()
    parked = page.evaluate("(p) => !!document.querySelector("
                           "`.wama-brick-parking .grid-stack-item[data-panel='${p}']`)", target)
    verdict(target not in s['panels'] and parked,
            f"la croix retire « {target} » de la colonne, garé dans la page ({s['panels']}, garé : {parked})")
    kept = _in_plain_thread(stored) or {}
    verdict(kept.get('removed') == [target], f"retrait gardé au serveur ({kept.get('removed')})")
    open_page()
    s = state()
    verdict(s['column'] and target not in s['panels'],
            f"rechargé : « {target} » reste retiré ({s['panels']})")
    _palette_gestures(page, target, state, stored, verdict, remove)
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.wait_for_timeout(900)
    s = state()
    kept = _in_plain_thread(stored) or {}
    verdict(target in s['panels'] and not kept.get('removed'),
            f"« Disposition par défaut » ramène « {target} » ({s['panels']}, {kept.get('removed')})")


def _palette_gestures(page, target, state, stored, verdict, remove):
    """La PALETTE des briques (2026-12-05, `WAMA_VOLETS §3-ter` marche ②) : ouverte avec la
    disposition, elle propose la brique retirée ; un clic la remet (au serveur aussi) ; retirée de
    nouveau, un glisser de la palette sur la colonne la remet aussi."""
    item = f'.wama-palette .wama-palette-item[data-id="{target}"]'
    try:
        _show_palette(page)
        page.wait_for_selector(item, state='visible', timeout=5000)
    except Exception as exc:
        verdict(False, f"la palette, ouverte avec la disposition, ne propose pas « {target} » ({exc})")
        return
    verdict(True, f"la palette propose « {target} », retirée")
    page.click(f'{item} [data-palette="place"]')
    page.wait_for_timeout(900)
    _saved(page)
    kept = _in_plain_thread(stored) or {}
    s = state()
    verdict(target in s['panels'] and not kept.get('removed'),
            f"un clic de la palette remet « {target} » ({s['panels']}, gardé : {kept.get('removed')})")
    if not remove():
        return
    page.wait_for_selector(item, state='visible', timeout=5000)
    start = page.locator(f'{item} .wama-palette-text').bounding_box()
    column = page.locator('.wama-panel-column[data-zone="panel"]').bounding_box()
    if not (start and column):
        verdict(False, f"glisser de la palette : rien à saisir ({start}, {column})")
        return
    page.mouse.move(start['x'] + 20, start['y'] + 8)
    page.mouse.down()
    for step in range(1, 9):
        page.mouse.move(start['x'] + 20 + (column['x'] + column['width'] / 2 - start['x'] - 20) * step / 8,
                        start['y'] + 8 + (column['y'] + 30 - start['y'] - 8) * step / 8)
        page.wait_for_timeout(40)
    page.mouse.up()
    page.wait_for_timeout(1200)
    _saved(page)
    kept = _in_plain_thread(stored) or {}
    s = state()
    verdict(target in s['panels'] and not kept.get('removed'),
            f"glissée de la palette sur la colonne, « {target} » revient ({s['panels']}, gardé : {kept.get('removed')})")
    remove()


def _side_tab_gestures(page, open_page, stored, verdict):
    """Des panneaux EN ONGLETS d'un volet (2026-12-25, accord de Fabien : la palette « une vraie brique, en onglet
    avec l'explorateur par défaut et déplaçable. L'onglet survolé s'ouvrirait pendant un glisser »), sur une page
    disposée et modifiable : la palette derrière l'explorateur ; un clic l'ouvre, sous le titre, à toute la
    hauteur ; le bouton du bandeau mène de l'un à l'autre et rouvre un volet replié ; une brique de la page
    lâchée sur ce titre y devient un onglet, gardé, rechargé, lisible figée (la palette, elle, se retire) ;
    attardée sur l'onglet fermé, elle l'ouvre et s'y pose ; au clavier, la même cible ; flottante, la palette se
    déplace puis se range ; « Dans la page » en rend le panneau."""
    look = lambda: page.evaluate(_SIDE_TABS_JS)                                              # noqa: E731
    call = lambda name, *args: page.evaluate(_CALL_JS, [name, list(args)])                   # noqa: E731
    where = lambda: (_in_plain_thread(stored) or {}).get('docked') or {}                     # noqa: E731
    middle = lambda sel: (lambda b: (b['x'] + b['width'] / 2, b['y'] + b['height'] / 2))(page.locator(sel).first.bounding_box())  # noqa: E731
    P, V = 'brick_palette', 'left_panel'

    def settle():
        page.evaluate(_AT_REST_JS)
        _saved(page)
        return look()

    first = settle()
    page.click(_side_tab(P))
    opened = look()
    page.click(_side_tab(V))
    back = look()
    verdict(first['left']['tabs'] == [V, P] and [s['left']['open'] for s in (first, opened, back)] == [V, P, V]
            and opened['left']['front'] == [P] and opened['left']['under'] and opened['left']['whole']
            and not back['left']['front'] and first['right']['tabs'] == [],
            f"la palette est un onglet du volet gauche, derrière l'explorateur ; un clic ouvre l'un ou l'autre ({first} → {opened})")
    button, ways = '.wama-layout-banner [data-page-layout="palette"]', []
    for fold in (False, False, True):
        if fold:
            page.evaluate("() => WamaPanels.setCollapsed('left', true)")
            _panels_at_rest(page)
        page.click(button)
        _panels_at_rest(page)
        ways.append([look()['left']['open'], page.evaluate("() => WamaPanels.isCollapsed('left')")])
    verdict(ways == [[P, False], [V, False], [P, False]],
            f"« Briques » ouvre la palette, rend l'explorateur, rouvre le volet replié ({ways})")

    # FLOTTANTE : elle se déplace par son titre, l'explorateur revient ; rangée, elle reprend son onglet.
    page.click('.wama-palette [data-palette="float"]')
    page.wait_for_timeout(300)
    was, over = page.locator('.wama-palette').bounding_box(), look()['left']
    page.mouse.move(was['x'] + 60, was['y'] + 14)
    page.mouse.down()
    page.mouse.move(was['x'] + 360, was['y'] + 134, steps=6)
    page.mouse.up()
    now = page.locator('.wama-palette').bounding_box()
    page.click('.wama-palette [data-palette="dock"]')
    page.wait_for_timeout(300)
    home = look()['left']
    verdict([round(now['x'] - was['x']), round(now['y'] - was['y'])] == [300, 120] and not over['tabs'] and home['open'] == P,
            f"flottante, elle se déplace par son titre ; rangée, elle reprend son onglet ({was} → {now}, {over}, {home})")

    # Une brique de la page, sur le titre du volet : un onglet de plus, qui s'ouvre.
    a = page.evaluate(_PANEL_STATE_JS)['panels'][0]
    page.click(_side_tab(V))
    x, y = page.evaluate(_AIM_JS, [a, 'hold'])
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(*middle(_side_tab(V)), steps=10)
    page.wait_for_timeout(120)
    shown = page.evaluate(_DROP_SHOWN_JS)
    page.mouse.up()
    now, kept = settle(), where()
    verdict('Superposer à « Explorateur »' in shown['chip'] and shown['line'] and now['left']['tabs'] == [V, a, P]
            and now['left']['front'] == [a] and now['left']['whole'] and now['left']['fits'] and kept == {V: [[a, P]]},
            f"« {a} » lâché sur le titre du volet en devient un onglet, ouvert ({shown}, {now['left']}, gardé {kept})")
    open_page()
    page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
    page.wait_for_selector(_side_tab(P), state='visible', timeout=10000)
    again = settle()['left']
    page.click('#wamaLayoutToggle')
    page.wait_for_timeout(900)
    frozen = look()['left']
    page.click(_side_tab(V))
    read = look()['left']
    page.click('#wamaLayoutToggle')
    page.wait_for_selector(_side_tab(P), state='visible', timeout=10000)
    verdict(again['tabs'] == [V, a, P] and again['front'] == [a] and frozen['tabs'] == [V, a] and frozen['front'] == [a]
            and read['open'] == V, f"rechargée, l'onglet est là ; figée, il se lit encore, la palette se retire ({again} / {frozen} / {read})")

    # ATTARDÉ sur l'onglet fermé : il s'ouvre, et ce qu'il montre se vise.
    page.click(_side_tab(a))
    page.mouse.move(*middle(_side_tab(a)))
    page.mouse.down()
    clock, tab = "() => performance.now()", middle(_side_tab(V))
    page.mouse.move(tab[0], tab[1] + 60, steps=6)         # à côté : rien ne s'ouvre encore
    since = page.evaluate(clock)
    page.mouse.move(*tab)
    page.wait_for_timeout(200)
    soon = look()['left']['open']
    waited = page.evaluate(clock) - since                 # une machine chargée a pu le laisser s'attarder déjà
    page.wait_for_timeout(700)
    late = look()['left']['open']
    into = page.evaluate(_AIM_JS, ['my_files', 'title'])
    page.mouse.move(*into, steps=6)
    page.wait_for_timeout(120)
    shown = page.evaluate(_DROP_SHOWN_JS)
    page.mouse.up()
    now, kept = settle(), page.evaluate('() => window.WamaLayout.show(window.WamaLayout.page().describe().zones.left)')
    verdict(late == V and (soon == a or waited >= 600) and 'Superposer à « Temporaires »' in shown['chip'] and now['left']['tabs'] == [V, P]
            and re.search(rf'tabs\((?:my_files,{a}|{a},my_files)\)', kept) and where() == {},
            f"attardé sur l'onglet fermé, le glisser l'ouvre et s'y pose ({soon} à {waited:.0f} ms → {late}, « {shown['chip']} », {kept})")

    # Au CLAVIER : le bouton « Placer » trouve le même titre.
    call('leaveTab', a)
    settle()
    page.focus(f'.wama-brick-section[data-slot="{a}"] > .wama-brick-head .wama-brick-place')
    page.keyboard.press('Enter')
    said, key = '', 'ArrowUp'
    for _ in range(40):                                     # jusqu'au titre du volet, puis au premier de ses onglets
        page.keyboard.press(key)
        said = page.evaluate(_DROP_SHOWN_JS)['chip']
        if 'Explorateur' in said:
            break
        key = 'ArrowLeft' if '« Briques »' in said else key
    page.keyboard.press('Enter')
    now = settle()['left']
    verdict('Superposer à « Explorateur »' in said and now['tabs'] == [V, a, P] and now['front'] == [a],
            f"au clavier, la même place (« {said} » → {now})")
    named = [call('showTab', V), look()['left']['open'], call('showTab', a), look()['left']['open'], call('showTab', a),
             call('pin', a, 'right_panel'), look()['right']['front'], call('pin', a, '')]
    now = settle()
    verdict(named == [True, V, True, a, False, True, [a], True] and now['left']['tabs'] == [V, P] and not now['right']['tabs']
            and where() == {}, f"nommés, les mêmes gestes : ouvrir un onglet, le poser dans l'autre volet, le rendre à la page ({named}, {now})")
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    settle()


#: Un panneau du volet mesuré : sa hauteur, et ce que son corps cache (défilement).
_PANEL_FIT_JS = """(panel) => {
    const it = document.querySelector(`.wama-panel-column[data-zone="panel"] > .grid-stack-item[data-panel="${panel}"]`);
    const body = it && it.querySelector('.wama-brick-body');
    return it ? {h: it.offsetHeight, hidden: body.scrollHeight - body.clientHeight} : null;
}"""


#: La hauteur de chaque section MONTRÉE du volet (où qu'elle soit : dans le volet d'avant ou dans
#: son panneau), et les panneaux de la colonne de nature `content` dont le corps défile.
_SECTION_HEIGHTS_JS = """() => {
    const lay = window.WamaLayout && window.WamaLayout.page();
    const heights = {};
    document.querySelectorAll('#wama-right-panel .right-panel-section').forEach(s => {
        if (s.id && s.offsetParent) heights[s.id] = s.offsetHeight; });
    const scrolled = (lay ? lay.bricks() : []).filter(r => r.height === 'content').map(r => r.id)
        .filter(id => { const b = document.querySelector(
            `.wama-panel-column[data-zone="panel"] > .grid-stack-item[data-panel="${id}"] .wama-brick-body`);
            return b && b.scrollHeight - b.clientHeight > 1; });
    return {heights: heights, scrolled: scrolled};
}"""


def _freeze_gesture(page, opened, lock, verdict):
    """Modifier puis FIGER rend au volet les hauteurs qu'il avait à l'ouverture (relevé par Fabien
    le 2026-12-19 : « il faut recharger la page pour que les briques retrouvent leur hauteur
    complète » — la borne du volet valait pour TOUTE brique, `WamaLayout.fitLimit` la donne
    désormais à sa nature) : chaque section montrée garde sa hauteur, et aucune brique de nature
    `content` ne défile dans son panneau. `opened` : `_SECTION_HEIGHTS_JS` lu avant le cadenas. Le
    cadenas rouvre ensuite la disposition, pour les gestes qui suivent."""
    lock()                                   # figer
    frozen = page.evaluate(_SECTION_HEIGHTS_JS)
    was = opened['heights']
    off = {k: (was[k], h) for k, h in frozen['heights'].items()
           if k in was and abs(h - was[k]) > max(8, 0.03 * was[k])}
    verdict(frozen['heights'] and not off and not frozen['scrolled'],
            f"modifier puis figer : chaque section à sa hauteur d'avant, aucune brique « au contenu » "
            f"qui défile (écarts {off}, défilent {frozen['scrolled']}, {frozen['heights']})")
    lock()                                   # rouvrir


def _fit_gesture(page, panel, verdict):
    """Un panneau du volet SUIT la hauteur de son contenu (2026-10-30, Fabien : « sinon on se
    retrouve avec du scroll dans toutes les briques ») : son contenu grandit de 300 px, le panneau
    grandit sans que son corps défile ; le contenu revient, le panneau aussi. Une brique BORNÉE par
    sa nature (`fill`, `scroll` — `WamaLayout.fitLimit`, 2026-12-19 ; la borne du 2026-11-18 valait
    pour toutes) le suit JUSQU'À sa taille utile : au-delà, elle garde cette hauteur et son corps
    défile — un panneau déjà à la limite y reste en grandissant. Une brique `content` n'a pas de
    borne : elle grandit toujours, son corps ne défile jamais."""
    cap = page.evaluate("(panel) => { const L = window.WamaLayout, c = window.WamaBrickLayout.cellHeight; "
                        "const row = (L.page().bricks() || []).find(r => r.id === panel); "
                        "const limit = L.fitLimit(row, 'panel', innerHeight); "
                        "return limit === Infinity ? null : Math.max(2, Math.floor(limit / c)) * c; }", panel)
    before = page.evaluate(_PANEL_FIT_JS, panel)
    page.evaluate("(panel) => { const s = document.querySelector(`.grid-stack-item[data-panel=\"${panel}\"] "
                  ".wama-panel-body > [id]`); const d = document.createElement('div'); "
                  "d.id = 'wama-fit-probe'; d.style.height = '300px'; s.appendChild(d); }", panel)
    page.wait_for_timeout(600)
    grown = page.evaluate(_PANEL_FIT_JS, panel)
    page.evaluate("() => document.getElementById('wama-fit-probe').remove()")
    page.wait_for_timeout(600)
    back = page.evaluate(_PANEL_FIT_JS, panel)
    at_cap = lambda m: cap is not None and abs(m['h'] - cap) <= 6
    if not (before and grown and back):
        ok = False
    elif cap is None:                        # `content` : il grandit, son corps ne défile jamais —
        # de 300 px à une rangée près (la hauteur d'avant arrondie à la rangée en avait déjà une part)
        cell = page.evaluate('() => window.WamaBrickLayout.cellHeight')
        ok = before['hidden'] <= 1 and grown['h'] - before['h'] >= 300 - cell and grown['hidden'] <= 1
    elif before['hidden'] <= 1:              # il tient : il grandit, jusqu'à la limite
        ok = ((grown['h'] - before['h'] >= 280 and grown['hidden'] <= 1)
              or (at_cap(grown) and grown['h'] > before['h'] and grown['hidden'] > 0))
    else:                                    # déjà à la limite : il y reste, son corps défile
        ok = at_cap(before) and at_cap(grown) and grown['hidden'] - before['hidden'] >= 280
    ok = ok and abs(back['h'] - before['h']) <= 46 and abs(back['hidden'] - before['hidden']) <= 1
    verdict(ok, f"« {panel} » à la hauteur de son contenu, "
                + (f"jusqu'à sa taille utile ({cap} px)" if cap else "sans borne (nature `content`)")
                + f" ({before} → {grown} → {back})")


def _window_gestures(page, target, state, verdict, errors):
    """Un panneau DANS UNE AUTRE FENÊTRE (2026-10-28) : il y part (déplacé, pas recréé) et quitte
    la colonne ; la page le retrouve par l'identifiant de sa section ; une touche frappée dans la
    fenêtre est rejouée sur la page, pas une frappe dans un champ ; fermée, la fenêtre le rend à la
    colonne, à son rang."""
    first_section = page.evaluate(
        f"() => document.querySelector('.grid-stack-item[data-panel=\"{target}\"] .wama-panel-body > [id]').id")
    page.locator(f'.grid-stack-item[data-panel="{target}"] .wama-brick-dock').first.click()
    page.wait_for_timeout(300)
    with page.context.expect_page() as opened:
        page.locator('[role="menu"]').get_by_text('Dans une autre fenêtre').first.click()
    popup = opened.value
    popup.on('pageerror', lambda e: errors.append(f'fenêtre : {e}'))
    page.wait_for_timeout(900)
    moved = popup.evaluate(f"() => !!document.getElementById('{first_section}')")
    found = page.evaluate(f"() => {{ const el = document.getElementById('{first_section}'); "
                          "return !!el && el.ownerDocument !== document; }")
    verdict(moved and found and target not in state()['panels'],
            f"« {target} » dans une autre fenêtre, retrouvé par la page ({moved}, {found})")
    page.evaluate("() => { window.__relayed = []; document.addEventListener('keydown', "
                  "e => window.__relayed.push(e.key)); }")
    popup.evaluate("() => document.body.dispatchEvent(new KeyboardEvent('keydown', "
                   "{key: 'F9', bubbles: true}))")
    popup.evaluate("() => { const f = document.querySelector('textarea, input'); if (f) "
                   "f.dispatchEvent(new KeyboardEvent('keydown', {key: 'F8', bubbles: true})); }")
    relayed = page.evaluate('() => window.__relayed')
    verdict(relayed == ['F9'], f"une touche de la fenêtre passe à la page, pas une frappe de champ ({relayed})")
    popup.close()
    page.wait_for_timeout(900)
    s = state()
    verdict(s['panels'][:1] == [target] and page.evaluate(
        f"() => document.getElementById('{first_section}').ownerDocument === document"),
        f"fenêtre fermée : « {target} » revient à son rang dans la colonne ({s['panels']})")


#: Où est la card d'entrée (`data-wama-brick="entry_card"`) : dans Direct, dans la file, ailleurs.
_DIRECT_STATE = """() => {
    const cards = Array.from(document.querySelectorAll('[data-wama-brick="entry_card"]'));
    const seen = cards.filter(c => !c.hidden && c.offsetParent !== null);
    return {first: (document.querySelector('#appTabs .nav-link') || {}).id || '',
            direct: !!document.querySelector('#direct-tab.active'),
            cards: cards.map(c => c.closest('#direct-pane') ? 'direct' : (c.closest('#queue-pane') ? 'queue' : 'other')),
            seen: seen.map(c => c.getAttribute('data-wama-brick-domain') || ''),
            domain: ((document.querySelector('.tab-pane[data-domain].active') || document).dataset || {}).domain || '',
            same: cards.every(c => c.__wamaMark === 1),
            selected: Array.from((document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card'))
                .filter(c => Array.from(c.classList).some(k => /selected/.test(k))).map(c => c.dataset.id)};
}"""

#: La card d'entrée DÉPLIÉE (2026-12-01) : la classe, la zone du résultat montrée, et posée À DROITE
#: de l'entrée — mesuré à l'écran, pas sur la classe seule.
_UNFOLD_STATE = """() => {
    const card = Array.from(document.querySelectorAll('[data-wama-brick="entry_card"]'))
        .find(c => !c.hidden && c.offsetParent !== null);
    const zone = card && card.querySelector('[data-wama-live-result]');
    const entry = card && card.querySelector('.wama-entry-in');
    const shown = !!(zone && zone.offsetParent !== null);
    const a = entry ? entry.getBoundingClientRect() : null, b = shown ? zone.getBoundingClientRect() : null;
    return {unfolded: !!(card && card.classList.contains('is-unfolded')), shown: shown,
            side: !!(a && b && b.left >= a.right - 1 && Math.abs(b.top - a.top) < 40)};
}"""


def check_direct_tab(page_hook=None):
    """La page « DIRECT », premier onglet de toute app (2026-11-28, `CARD_DESIGN §11.8` exigence 6) —
    (ok, détail).

    Avec le compte de test (qui ARRIVE sur la file, `navigation.landing_tab`), sur la première app
    d'un seul domaine dont la card d'entrée est câblée par sa voie d'import, puis sur la première app
    à plusieurs domaines : Direct est le premier onglet ; montré, il reçoit la card d'entrée — le MÊME
    élément, marqué avant — et la file la récupère quand on y revient ; sur une app à domaines, seule
    la card du domaine montré y est visible. Sur l'app d'un domaine : un fichier témoin déposé dans
    Direct, « Ajouter à la file » — on RESTE sur Direct, la card créée est sélectionnée (le volet la
    montre) ; la page rechargée rouvre Direct (l'onglet de la session). Puis la première app qui
    DÉCLARE un résultat en direct (micro ou frappe, 2026-12-01) : dans Direct sa card se déplie,
    l'entrée à gauche et le résultat à droite ; dans la file, elle reprend sa forme. Les éléments
    créés sont retirés en sortie. `page_hook(page)` : posé avant l'ouverture (contre-épreuve)."""
    from playwright.sync_api import sync_playwright

    from wama.common.app_registry import app_has_live_input, app_instant_preview
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.templatetags.wama_actions import input_slots
    from wama.common.utils.app_modes import has_domain_tabs

    from .ui_smoke import _element_model, _fichier_temoin, discoverable_apps

    token = _test_session_key()
    if not token:
        raise SkipScenario("aucun compte de test disponible")
    apps = [(label, path) for label, path in _in_plain_thread(discoverable_apps)
            if not label.rsplit('_', 1)[-1].isdigit()]
    # L'app d'UN domaine dont le port de travail suffit seul (« Ajouter » câblé par la voie d'import),
    # puis la première à plusieurs domaines — choisies par leur déclaration, jamais par leur nom.
    single = next(((label, path) for label, path in apps
                   if not _in_plain_thread(has_domain_tabs, label)
                   and _in_plain_thread(lambda a: input_slots(a).entry.get('work_suffices'), label)), None)
    multi = next(((label, path) for label, path in apps if _in_plain_thread(has_domain_tabs, label)), None)
    live = next(((label, path) for label, path in apps
                 if _in_plain_thread(lambda a: app_has_live_input(a) or app_instant_preview(a), label)), None)
    if single is None:
        raise SkipScenario("aucune app d'un seul domaine dont la card d'entrée crée par sa voie d'import")
    model = _in_plain_thread(_element_model, single[0])
    known = set(_in_plain_thread(lambda: list(model.objects.values_list('id', flat=True)))) if model else set()
    verdicts, errors, witnesses = [], [], []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    sessions_before = _session_keys()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                page.set_default_timeout(15000)
                page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                if page_hook:
                    page_hook(page)
                label, path = single
                page.goto(f"{BASE_URL.rstrip('/')}{path}", wait_until='networkidle', timeout=90000)
                page.wait_for_timeout(800)
                page.evaluate("() => document.querySelectorAll('[data-wama-brick=\"entry_card\"]')"
                              ".forEach(c => { c.__wamaMark = 1; })")
                s = page.evaluate(_DIRECT_STATE)
                verdict(s['first'] == 'direct-tab', f"{label} : « Direct » est le premier onglet ({s['first']})")
                verdict(not s['direct'] and set(s['cards']) == {'queue'},
                        f"{label} : le compte de test arrive sur la file, la card y est ({s})")
                page.click('#direct-tab')
                page.wait_for_timeout(400)
                s = page.evaluate(_DIRECT_STATE)
                verdict(s['direct'] and set(s['cards']) == {'direct'} and s['same'],
                        f"{label} : Direct montré reçoit la card d'entrée, le même élément ({s['cards']})")
                page.click('#queue-tab')
                page.wait_for_timeout(400)
                s = page.evaluate(_DIRECT_STATE)
                verdict(set(s['cards']) == {'queue'} and s['same'],
                        f"{label} : la file récupère sa card ({s['cards']})")
                page.click('#direct-tab')
                page.wait_for_timeout(400)
                field = page.evaluate("() => { const p = document.querySelector('#direct-pane "
                                      "[data-port-pane][data-port-kind=\"file\"]'); return p ? p.dataset.portInput : ''; }")
                if model is not None and field:
                    witness = _fichier_temoin(page.get_attribute(f'#{field}', 'accept') or '')
                    witnesses.append(witness)
                    page.set_input_files(f'#{field}', str(witness))
                    page.wait_for_timeout(600)
                    page.click('#direct-pane [data-entry-add]')
                    page.wait_for_timeout(6000)
                    try:
                        page.wait_for_load_state('networkidle', timeout=20000)
                    except Exception:
                        pass
                    page.wait_for_timeout(800)
                    s = page.evaluate(_DIRECT_STATE)
                    created = [str(i) for i in _in_plain_thread(lambda: _born_since(model, known))]
                    verdict(s['direct'] and set(s['cards']) == {'direct'},
                            f"{label} : après « Ajouter », on reste sur Direct ({s['cards']})")
                    verdict(bool(created) and set(s['selected']) & set(created),
                            f"{label} : la card créée est sélectionnée (créées {created}, sélection {s['selected']})")
                    page.reload(wait_until='networkidle')
                    page.wait_for_timeout(800)
                    s = page.evaluate(_DIRECT_STATE)
                    verdict(s['direct'], f"{label} : rechargée, la page rouvre Direct (l'onglet de la session)")
                if multi is not None:
                    label, path = multi
                    page.goto(f"{BASE_URL.rstrip('/')}{path}", wait_until='networkidle', timeout=90000)
                    page.wait_for_timeout(800)
                    page.click('#direct-tab')
                    page.wait_for_timeout(400)
                    s = page.evaluate(_DIRECT_STATE)
                    verdict(s['seen'] == [s['domain']],
                            f"{label} : seule la card du domaine montré est visible dans Direct "
                            f"(visibles {s['seen']}, domaine {s['domain']})")
                # La card DÉPLIÉE d'une app à résultat en direct (2026-12-01, « à la DeepL ») : la
                # première app qui DÉCLARE le micro ou le résultat pendant la frappe — dans Direct,
                # l'entrée et le résultat côte à côte ; dans la file, la card d'avant.
                if live is not None:
                    label, path = live
                    page.goto(f"{BASE_URL.rstrip('/')}{path}", wait_until='networkidle', timeout=90000)
                    page.wait_for_timeout(800)
                    page.click('#direct-tab')
                    page.wait_for_timeout(400)
                    u = page.evaluate(_UNFOLD_STATE)
                    verdict(u['unfolded'] and u['shown'] and u['side'],
                            f"{label} : dans Direct, la card se déplie, le résultat à droite de l'entrée ({u})")
                    page.click('#queue-tab')
                    page.wait_for_timeout(400)
                    u = page.evaluate(_UNFOLD_STATE)
                    verdict(not u['unfolded'] and not u['side'],
                            f"{label} : dans la file, la card reprend sa forme ({u})")
                verdict(not errors, f"aucune erreur de page ({errors[:2]})")
            finally:
                browser.close()
    except SkipScenario:
        raise
    except Exception as exc:
        raise SkipScenario(f"non mesuré — le pilotage a échoué ({type(exc).__name__}: {str(exc)[:160]})")
    finally:
        _drop_new_sessions(sessions_before)
        if model is not None:
            # Les seuls éléments nés pendant le geste ET d'un compte de test : un élément qu'une
            # personne crée au même moment n'est jamais touché (`_born_since`), et ce que la card
            # porte part avec elle (`_purge_created`).
            _in_plain_thread(lambda: _purge_created(model, _born_since(model, known)))
        for w in witnesses:
            try:
                w.unlink()
            except OSError:
                pass
    failed = [text for ok, text in verdicts if not ok]
    if failed:
        return False, ' ; '.join(failed[:3])
    return True, f"{len(verdicts)} gestes : " + ' ; '.join(text.split(' (')[0] for _ok, text in verdicts[:4]) + '…'


def check_centre_layout(page_hook=None):
    """Le CENTRE d'une page d'app en briques (2026-10-28, `WAMA_VOLETS §3-ter` étape ④) — (ok, détail).

    Avec le compte de test, sur la première app d'un seul domaine qui rend la file commune, puis sur
    la première app à onglets de domaine : la page s'ouvre telle qu'avant, sans grille ; le cadenas
    fait de la card d'entrée, de la progression, de la barre de la file et de la file des panneaux
    de la grille du centre, dans l'ordre de LA page, chacun le même élément ; la recherche de la
    barre garde SA file ; la file passée en tête est gardée par compte et le reste au rechargement ;
    une section du volet passe dans la grille ; « Disposition par défaut » remet chacun à sa place ;
    sur une page à onglets, l'autre onglet montre les briques de son domaine et retire les autres ;
    figée puis rechargée, la page d'avant ; réorganisée par l'ASSISTANT (2026-12-23,
    `volet.arrange_brick`), elle montre ce qu'il a dit. Les réglages du compte sont rendus en sortie.
    `page_hook(page)` : posé avant l'ouverture (contre-épreuve)."""
    from playwright.sync_api import sync_playwright

    from wama.common.services.navigation import domain_links
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.app_modes import has_domain_tabs

    from .ui_smoke import discoverable_apps

    token, uid = _test_session_key(), _test_account_id()
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    # Les jumelles du bac à sable (`<app>_NN`) rendent les mêmes pièces : les apps en place suffisent.
    apps = [(label, path) for label, path in _in_plain_thread(discoverable_apps)
            if not label.rsplit('_', 1)[-1].isdigit()]
    tabs = {label: _in_plain_thread(has_domain_tabs, label) for label, _ in apps}
    # Le domaine se choisit AU-DESSUS de la page depuis le 2026-11-12 (`navigation.page_domain`) :
    # une adresse par domaine, plus d'onglets dans la page.
    links = {label: _in_plain_thread(domain_links, label, path) for label, path in apps}

    def account():
        from django.contrib.auth import get_user_model
        return get_user_model().objects.get(pk=uid)

    def arrange(key, *gesture, **how):
        from wama.common.utils.volet import arrange_brick
        return arrange_brick(account(), key, *gesture, **how)

    verdicts, done = [], {}

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    with _undisposed(uid, [label for label, _ in apps]) as kept:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                page.set_default_timeout(10000)
                errors = []
                page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                if page_hook:
                    page_hook(page)
                for label, path in apps:
                    kind = 'tabs' if tabs[label] else 'single'
                    if kind in done:
                        continue
                    url = BASE_URL.rstrip('/') + path
                    page.goto(url, wait_until='load', timeout=45000)
                    page.wait_for_timeout(1000)
                    if len(page.evaluate(_CENTRE_STATE_JS)['marks']) < 3:
                        continue                         # pas la file commune : l'app suivante
                    done[kind] = label
                    _centre_gestures(page, url, label, links[label] if kind == 'tabs' else [],
                                     lambda key=label: kept(key), verdict)
                    _assistant_gesture(page, url, label, verdict,
                                       lambda *a, key=label, **how: _in_plain_thread(lambda: arrange(key, *a, **how)))
                    if len(done) == 2:
                        break
                shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
                verdict(not shown, f"aucune erreur JS ({shown[:3]})")
            finally:
                browser.close()
    verdict(len(done) == 2, f"une app d'un domaine et une app à plusieurs domaines parcourues ({done})")
    failed = [text for ok, text in verdicts if not ok]
    detail = f"centre des pages d'apps ({', '.join(done.values())}) : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
    return (not failed), detail + (f" — ÉCHECS : {failed}" if failed else '')


#: L'état des CONTRÔLES DE PAGE (`wama-page-controls.js`, 2026-10-29) : le cadenas, le bandeau dans
#: l'en-tête, le logo, le texte des gestes, l'aide ouverte et ce qu'elle liste.
_PAGE_CONTROLS_JS = """() => {
    const shown = el => !!el && !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    const lock = document.getElementById('wamaLayoutToggle');
    const banner = document.querySelector('.wama-layout-banner');
    const hint = document.querySelector('.wama-layout-hint');
    const modal = document.querySelector('#wamaPageHelpModal.show');
    return {lock: shown(lock), open: !!lock && lock.getAttribute('aria-pressed') === 'true',
            help: shown(document.getElementById('wamaPageHelpToggle')),
            banner: shown(banner), inHeader: !!banner && !!banner.closest('.wama-header'),
            logo: shown(document.querySelector('.wama-header .wama-logo')),
            hint: hint && !hint.hidden ? hint.textContent : '',
            hintHeight: hint && !hint.hidden ? Math.round(hint.getBoundingClientRect().height) : 0,
            told: modal ? modal.querySelector('.wama-help-layout').textContent : '',
            hintPassesClicks: !!hint && getComputedStyle(hint).pointerEvents === 'none',
            modal: !!modal,
            groups: modal ? [...modal.querySelectorAll('.wama-keys-group > b')].map(b => b.textContent) : [],
            keys: modal ? [...modal.querySelectorAll('.wama-keys-group kbd')].map(k => k.textContent) : [],
            layoutSection: !!modal && !modal.querySelector('[data-help="layout"]').hidden};
}"""


#: L'aide de la page OUVERTE (`on`) ou fermée, son fondu fini : Bootstrap ignore Échap tant qu'il dure
#: (2026-12-25 : sur une machine chargée, une attente fixe laissait l'aide couvrir le cadenas).
_HELP_AT_REST_JS = """(on) => { const m = document.getElementById('wamaPageHelpModal');
    const settled = !m || !m.getAnimations({subtree: true}).length;
    return settled && !!(m && m.classList.contains('show')) === on && !!document.querySelector('.modal-backdrop') === on; }"""


#: L'ALLURE de chaque brique de la page, cadenas fermé (2026-12-26), montée ou non : la place de son contenu, les
#: bords de son cadre, la couleur du cadre et du fond. Les hauteurs n'y sont pas : la grille compte en rangées.
_LOCKED_LOOK_JS = """() => {
    const config = JSON.parse(document.getElementById('wama-panel-layout').textContent), out = {};
    const seen = el => el && el.offsetHeight > 0;
    for (const slot of config.slots) {
        const el = slot.zone === 'panel' ? document.getElementById(slot.element)
            : [...document.querySelectorAll('[data-wama-brick="' + slot.kind + '"]')].find(seen);
        if (!seen(el) || (slot.zone === 'panel' && !el.classList.contains('right-panel-section'))) continue;
        const own = getComputedStyle(el), r = el.getBoundingClientRect(), px = v => parseFloat(v) || 0;
        const held = el.closest('.grid-stack-item-content, .wama-brick-part, .right-panel-content > .right-panel-section');
        let left, right, drawn;
        if (held) { drawn = getComputedStyle(held); const b = held.getBoundingClientRect(); left = b.left; right = b.right; }
        else { drawn = getComputedStyle(el, '::before'); left = r.left + px(drawn.left); right = r.right - px(drawn.right); }
        out[slot.kind || slot.id] = [r.left + px(own.paddingLeft) + px(own.borderLeftWidth),
            r.right - px(own.paddingRight) - px(own.borderRightWidth), left, right].map(Math.round)
            .concat(drawn.borderLeftWidth, drawn.borderLeftColor, drawn.backgroundColor); }
    return out; }"""


def _opacity_gestures(page, verdict, frame, kept):
    """Le réglage du CADRE des briques (2026-12-26, décision de Fabien), sur la page Agencements : il se voit pendant
    qu'on le glisse, se garde pour le compte quand on le lâche, vaut à la page suivante dès son ouverture ; à zéro,
    ni cadre ni fond ; « Par défaut » le rend."""
    from django.urls import reverse
    layouts, profile = _in_plain_thread(lambda: (reverse('common:page_layouts_catalog'), reverse('accounts:profile')))
    open_page = lambda path: (page.goto(BASE_URL.rstrip('/') + path, wait_until='load', timeout=45000),  # noqa: E731
                              page.wait_for_selector('[data-wama-brick-opacity] input'))
    clear = lambda looks: all(look[-1].endswith(('0)', '/ 0)')) and look[-2].endswith(('0)', '/ 0)')) for look in looks.values())  # noqa: E731
    open_page(layouts)
    drawn, box = frame(), page.locator('[data-wama-brick-opacity] input')
    box.evaluate("e => { e.value = 0; e.dispatchEvent(new Event('input', {bubbles: true})); }")
    held, unsaved = frame(), _in_plain_thread(kept)
    verdict(drawn and not clear(drawn) and clear(held) and unsaved is None,
            f"le cadre des briques se règle à vue, rien n'est gardé tant qu'on le glisse ({drawn} → {held}, {unsaved})")
    box.focus()
    with page.expect_response(lambda r: 'bricks/opacity' in r.url):
        page.keyboard.press('ArrowRight')
    saved = _in_plain_thread(kept)
    open_page(profile)
    there = page.evaluate("() => [document.documentElement.style.getPropertyValue('--wama-account-opacity').trim(), "
                          "document.querySelector('[data-wama-brick-opacity] input').value]")
    verdict(saved == 5 and there == ['5%', '5'], f"lâché, il est gardé pour le compte : la page suivante s'ouvre ainsi ({saved}, {there})")
    with page.expect_response(lambda r: 'bricks/opacity' in r.url):
        page.click('[data-wama-brick-opacity] [data-default]')
    page.wait_for_timeout(200)
    back = frame()
    verdict(_in_plain_thread(kept) is None and all(back[key][-2:] == drawn[key][-2:] for key in back if key in drawn),
            f"« Par défaut » rend celui de WAMA, au Profil comme aux Agencements ({back})")


#: Les TITRES des sections de l'explorateur et leur première ligne, en pixels depuis le bord du titre : [place de la
#: flèche, son dessin, place et taille de l'icône, place et police du nom], puis ceux de la ligne.
_EXPLORER_TITLES_JS = """() => {
    const word = e => { const g = document.createRange(), w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let n;
        while ((n = w.nextNode())) if (n.textContent.trim()) { g.selectNodeContents(n); return g.getBoundingClientRect(); } };
    const out = {};
    for (const box of document.querySelectorAll('#filemanager-sidebar [data-wama-brick]')) {
        const line = box.querySelector('li[id^="section_"], .wama-explorer-section'); if (!line) continue;
        const at = line.getBoundingClientRect(), ocl = line.querySelector('.jstree-ocl'), name = line.querySelector('.jstree-anchor');
        const icon = name.querySelector('.jstree-themeicon'), css = getComputedStyle(icon), font = getComputedStyle(name), text = word(name);
        const from = e => { const r = e.getBoundingClientRect(); return [r.left - at.left, r.top - at.top, r.width, r.height].map(Math.round); };
        const kid = box.querySelector('li li .jstree-anchor, .wama-binder-name'), mark = kid && kid.firstElementChild.getBoundingClientRect();
        const said = kid && word(kid), link = box.querySelector('.wama-title-actions:not(.jstree-node > *) > a'), page = link && link.getAttribute('href').split('?')[0];
        out[box.dataset.wamaBrick] = {title: [getComputedStyle(ocl).backgroundPosition, ...from(ocl), ...from(icon), css.fontSize, Math.round(text.left - at.left), font.fontSize].join(' '), tone: font.color,
            row: kid && kid.offsetHeight ? [Math.round(mark.left + mark.width / 2 - at.left), Math.round(said.left - at.left),
                Math.round(said.top - text.top), getComputedStyle(kid).fontSize].join(' ') : null,
            color: css.color, menu: [...document.querySelectorAll('.dropdown-menu a')].filter(a => page && a.getAttribute('href') === page)
                .map(a => getComputedStyle(a.querySelector('i')).color),
            actions: [...box.querySelectorAll('.wama-title-actions:not(.jstree-node > *) > *')].map(e => { const r = e.getBoundingClientRect();
                return [e.title, e.getAttribute('href'), Math.round(r.right - box.getBoundingClientRect().right),
                        r.left >= text.right && r.width >= 20 && Math.abs(r.top + r.height / 2 - text.top - text.height / 2) <= 2]; })};
    }
    return out; }"""


def _test_account_additions():
    from django.contrib.auth import get_user_model

    from wama.common.additions import offered
    return {row['key']: row['label'] for row in offered(get_user_model().objects.get(pk=_test_account_id('converter')))}


def _explorer_titles(page, verdict, where):
    """Les SECTIONS de l'explorateur se lisent toutes pareil (2026-12-27, Fabien : « l'esthétique de Classeurs n'est pas
    tout à fait consistante ») : même flèche, même retrait, même nom, mêmes lignes ; l'icône à la couleur que le menu donne à sa page ; à droite du titre,
    ce que la brique DÉCLARE (`UIBrick.adds`, `.page`), sans recouvrir son nom, et sa page s'ouvre."""
    from wama.common.surfaces import BRICKS, EXPLORER_BRICK, FILES_BRICK
    seen = page.evaluate(_EXPLORER_TITLES_JS)
    files = BRICKS[FILES_BRICK].contains
    order = [key for part in BRICKS[EXPLORER_BRICK].contains for key in (files if part == FILES_BRICK else (part,))]
    mothers, daughters = ({t['tone'] for key, t in seen.items() if (key in files) == inside} for inside in (False, True))
    titles, rows = {t['title'] for t in seen.values()}, {t['row'] for t in seen.values() if t['row']}
    verdict(list(seen) == order and len(titles) == len(mothers) == len(daughters) == 1 and mothers != daughters,
            f"{where} : les titres ont une seule allure, les mères d'un ton, leurs filles d'un autre ({ {k: t['title'] for k, t in seen.items()} }, {mothers} / {daughters})")
    verdict(len(rows) == 1 and sum(bool(t['row']) for t in seen.values()) > 1,
            f"{where} : leurs lignes ont le même retrait et le même pas ({ {k: t['row'] for k, t in seen.items()} })")
    verdict(all(t['color'] in t['menu'] for key, t in seen.items() if BRICKS[key].page) and len({t['color'] for t in seen.values()}) == len(seen),
            f"{where} : l'icône d'un titre a la couleur de sa page au menu ({ {k: (t['color'], t['menu']) for k, t in seen.items()} })")
    may = _in_plain_thread(_test_account_additions)      # ce que CE compte peut ajouter (`common/additions.py`)
    declared = {key: [said for said in (' · '.join(may[add] for add in BRICKS[key].adds if add in may), *BRICKS[key].page[1:]) if said]
                for key in seen}
    offered = {key: [a[0] for a in t['actions']] for key, t in seen.items()}
    verdict(declared == offered and all(a[3] for t in seen.values() for a in t['actions'])
            and {t['actions'][-1][2] for t in seen.values() if t['actions']} == {0},
            f"{where} : chaque titre offre ce que sa brique déclare, au même endroit, à côté de son nom ({ {k: t['actions'] for k, t in seen.items()} })")
    links = [a[1] for t in seen.values() for a in t['actions'] if a[1]]
    codes = page.evaluate("urls => Promise.all(urls.map(u => fetch(u).then(r => r.redirected ? r.url : r.status)))", links)
    verdict(links and set(codes) == {200}, f"{where} : la page d'une section s'ouvre depuis son titre ({dict(zip(links, codes))})")


def _mother_gesture(page, verdict, where):
    """« Mes fichiers » (2026-12-28) : son titre replie d'un clic toutes ses filles, dont les titres restent lisibles, un
    autre les déplie ; « Mes classeurs », qui n'est pas à elle, ne bouge pas."""
    look = lambda: page.evaluate("""() => { const t = document.querySelector('.wama-explorer-mother');        // noqa: E731
        const open = [...document.querySelectorAll('[data-fm-section] li[id^="section_"]')].map(e => [e.classList.contains('jstree-open'), e.offsetHeight > 20]);
        return {name: t.innerText.trim(), says: [t.classList.contains('jstree-open'), t.getAttribute('aria-expanded')],
                open: open.filter(o => o[0]).length, read: open.filter(o => o[1]).length, binders: document.querySelector('[data-wama-binders]').open}; }""")
    states = [look()]
    for _turn in range(2):
        page.click('.wama-explorer-mother')
        page.wait_for_timeout(600)
        states.append(look())
    first, shut, back = states
    verdict(first['open'] and shut['open'] == 0 and shut['read'] == first['read'] == 4 and shut['says'] == [False, 'false']
            and back['open'] == back['read'] == 4 and back['says'] == [True, 'true'] and len({s['binders'] for s in states}) == 1,
            f"{where} : le titre « {first['name']} » replie ses filles à leur titre, puis les déplie ({states})")


def _title_gestures(page, verdict):
    """Un clic sur le nom d'une section la replie, un autre la déplie, sa flèche le dit — un arbre comme les classeurs ;
    le « + » d'un titre fait ce qu'il dit sans la replier."""
    held = "() => document.querySelector('[data-wama-binders]').open"
    arrows = """() => [...document.querySelectorAll('#filemanager-sidebar li[id^="section_"], [data-wama-brick] .wama-explorer-section')].map(t => {
        const kid = t.closest('[data-wama-brick]').querySelector('li li, .wama-binder-row');
        return [getComputedStyle(t.querySelector('.jstree-ocl')).backgroundPosition, !!kid && kid.checkVisibility()]; })"""
    names = page.locator('#filemanager-sidebar li[id^="section_"] > .jstree-anchor, [data-wama-brick] .wama-explorer-section > .jstree-anchor')
    said = [page.evaluate(arrows)]
    for _turn in range(2):
        for i in range(names.count()):
            names.nth(i).click(position={'x': 40, 'y': 12})
            page.wait_for_timeout(350)
        said.append(page.evaluate(arrows))
    opened, shut, again = said
    chosen = page.evaluate("() => document.querySelectorAll('#filemanager-sidebar li[id^=\"section_\"] > .jstree-clicked').length")
    verdict(len(opened) == 5 and len({a for a, _k in opened}) == 1 and len({a for a, _k in shut}) == 1 and opened[0][0] != shut[0][0]
            and not any(kid for _a, kid in shut) and again == opened and not chosen,
            f"un clic sur chaque titre replie sa section, un autre la déplie, la même flèche partout ({opened} → {shut})")
    _mother_gesture(page, verdict, 'page jamais agencée')
    for brick, window in (('mounted_folders', '#mountModal'), ('binders', '.modal.show [data-confirm-input]')):
        page.click(f'[data-wama-brick="{brick}"] .wama-title-actions button')
        if brick == 'binders':       # deux ajouts : le « + » offre un menu (2026-12-29)
            page.locator('.wama-card-menu .wama-cm-item').first.click()
        try:
            page.wait_for_selector(window, state='visible', timeout=5000)
            asked = True
        except Exception:
            asked = False
        page.wait_for_timeout(500)
        page.keyboard.press('Escape')
        page.wait_for_function("() => !document.querySelector('.modal.show, .modal-backdrop')")
        verdict(asked and page.evaluate(held), f"le « + » de « {brick} » ouvre sa fenêtre, sa section ne bouge pas ({asked})")


#: Ce qui reste du CADRE de la page, et la place du centre.
_FRAME_JS = """() => { const shown = s => { const e = document.querySelector(s); if (!e) return false; const r = e.getBoundingClientRect();
        return r.width > 1 && r.height > 1 && getComputedStyle(e).visibility !== 'hidden' && r.right > 0 && r.left < innerWidth; };
    const main = document.querySelector('body > .container-fluid, body > .container').getBoundingClientRect();
    return {header: shown('.wama-header'), footer: shown('body > footer'), left: shown('#filemanager-sidebar'), right: shown('#wama-right-panel'),
            edges: shown('.wama-panel-edge'), leave: shown('.wama-full-screen-leave'), browser: !!document.fullscreenElement,
            centre: [main.left, innerWidth - main.right].map(Math.round), over: document.documentElement.scrollWidth - innerWidth}; }"""


def _display_gestures(page, verdict, stored):
    """Le MENU d'affichage du bouton des volets (2026-12-27, demande de Fabien) : le plein écran de la zone centrale —
    ni en-tête, ni volets, ni pied, le navigateur en plein écran, et par le bouton comme par Échap tout revient comme
    c'était ; la disposition par défaut sans passer par le cadenas — les volets se déploient, ce qu'on avait retaillé
    s'oublie après question, « Annuler » n'y touche pas."""
    from .ui_smoke_layout import ANIM_MS
    frame = lambda: (page.wait_for_timeout(ANIM_MS + 300), page.evaluate(_FRAME_JS))[1]              # noqa: E731
    choose = lambda what: (page.click('[data-wama-display] .dropdown-toggle-split'),                 # noqa: E731
                           page.click(f'[data-page-display="{what}"]'))
    page.evaluate("() => window.WamaPanels.setCollapsed('right', true)")
    was = frame()
    for way, leave in (('son bouton', lambda: page.click('.wama-full-screen-leave')),
                       ('Échap', lambda: page.keyboard.press('Escape'))):
        choose('full-screen')
        full = frame()
        verdict(full['browser'] and full['leave'] and full['centre'] == [0, 0] and full['over'] <= 0
                and not any(full[k] for k in ('header', 'footer', 'left', 'right', 'edges')),
                f"« Plein écran » ne laisse que la zone centrale ({full})")
        leave()
        back = frame()
        verdict(back == was, f"{way} en sort, tout revient comme c'était ({back})")
    choose('reset')
    plain = frame()
    verdict(plain['left'] and plain['right'] and not page.query_selector('.wama-confirm'),
            f"« Disposition par défaut », rien de gardé : les volets se déploient, sans question ({plain})")
    height = "() => { const L = window.WamaLayout.page(); return L && L.elementOf('binders').offsetHeight; }"
    first = page.evaluate(height)                      # figée : sans la barre de titre du mode modifiable
    page.click('#wamaLayoutToggle')
    page.evaluate(_AT_REST_JS)
    page.evaluate("() => window.WamaLayout.page().resizeBy('binders', 's', 120)")
    page.wait_for_timeout(900)
    page.click('.wama-layout-banner [data-page-layout="freeze"]')
    page.wait_for_timeout(900)
    taller, kept = page.evaluate(height), _in_plain_thread(stored)
    for answer, text in (('[data-confirm-cancel]', 'Annuler'), ('[data-confirm-ok]', 'Remettre par défaut')):
        choose('reset')
        page.wait_for_selector('.wama-confirm.show', timeout=5000)
        page.wait_for_timeout(500)
        page.click(f'.wama-confirm .modal-footer {answer}')
        page.wait_for_function("() => !document.querySelector('.wama-confirm')")
        page.wait_for_timeout(1200)
        page.evaluate(_AT_REST_JS)
        now, held = page.evaluate(height), (_in_plain_thread(stored) or {}).get('slots')
        verdict(taller > first + 60 and (kept or {}).get('slots')
                and (now == taller and held if text == 'Annuler' else abs(now - first) <= 2 and not held),
                f"une brique retaillée, puis « Disposition par défaut » et « {text} » ({first} → {taller} → {now} px, gardé : {held})")


#: La barre du haut, cadenas ouvert : ce qui sort de la barre, et les gestes du bandeau encore montrés (avec leur mot ou non).
_ARRANGING_BAR_JS = """() => {
    const box = e => e.getBoundingClientRect(), bar = document.querySelector('.wama-header'), end = box(bar).right;
    const over = [...bar.querySelectorAll('*')].filter(e => e.offsetWidth && !e.closest('.dropdown-menu') && box(e).right > end + 1)
        .map(e => (e.id || e.className).toString().slice(0, 40) + ' +' + Math.round(box(e).right - end));
    const parts = ['.wama-header-left', '.wama-layout-banner', '.wama-header-right'].map(q => bar.querySelector(q)).filter(e => e && e.offsetWidth).map(box);
    const shown = [...bar.querySelectorAll('.wama-layout-banner [data-page-layout]')].filter(e => e.offsetWidth);
    return {over: over.slice(0, 4), parts: parts.length, apart: parts.every((p, i) => !i || p.left >= parts[i - 1].right - 1),
            ways: shown.map(e => e.dataset.pageLayout), said: shown.every(e => e.title),
            words: shown.filter(e => box(e.querySelector('.wama-header-label')).width > 2).length};
}"""


def _banner_fits(context, url, verdict, hook=None):
    """Le cadenas laissé OUVERT (il se garde au compte), la page rouverte ailleurs : le bandeau tient dans la barre
    à toute largeur, ses mots cèdent avant de déborder, et la palette ne se propose pas au téléphone (2026-12-27)."""
    for width, words in ((360, False), (390, False), (768, False), (1024, None), (1500, None), (1920, True)):
        page = context.new_page()
        try:
            if hook:
                hook(page)
            page.set_viewport_size({'width': width, 'height': 900})
            page.goto(url, wait_until='load', timeout=45000)
            page.wait_for_selector('.wama-layout-banner:not([hidden])', state='attached', timeout=10000)
            page.wait_for_timeout(1200)
            bar = page.evaluate(_ARRANGING_BAR_JS)
        finally:
            page.close()
        verdict(not bar['over'] and bar['parts'] == 3 and bar['apart'] and bar['said'] and {'reset', 'freeze'} <= set(bar['ways'])
                and ('palette' in bar['ways']) == (width >= 768) and (words is None or bool(bar['words']) == words),
                f"cadenas ouvert, page de {width} px : le bandeau tient dans la barre ({bar})")


def check_page_controls(page_hook=None):
    """Les CONTRÔLES DE PAGE de l'en-tête (2026-10-29, décision de Fabien : « une barre de page »)
    — (ok, détail). Sur une page d'app, avec le compte de test : le cadenas et l'aide sont dans
    l'en-tête ; « ? » ouvre l'aide, qui liste les raccourcis des briques de la page (la file,
    l'inspecteur, la visionneuse — lus au registre) et la disposition ; « ? » tapé dans un champ ne
    l'ouvre pas ; le cadenas rend la disposition modifiable : son bandeau prend la place du logo
    DANS l'en-tête et les gestes s'affichent dessous sans prendre le pointeur ; « Figer » le
    referme et le garde, et chaque brique a l'allure qu'elle avait avant d'ouvrir (2026-12-26 : même cadre,
    même place) ; les sections de l'explorateur ont une seule allure (`_explorer_titles`), agencées ou non ; le menu
    d'affichage met en plein écran et remet par défaut (`_display_gestures`) ; le cadre se règle (`_opacity_gestures`). Sur une page sans volet droit (les notifications), le cadenas est celui de
    l'explorateur (2026-12-24, marche 5) et l'aide ne liste que ses briques. Les réglages du compte sont
    rendus en sortie. `page_hook(page)` : contre-épreuve. La page sans volet est une page du COMPTE (les notifications, sans volet) : le substrat
    ne cite aucun monde (elle était celle du face_analyzer jusqu'à la revérification du 29/10)."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services import binders
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.surfaces import BRICKS
    from wama.common.utils.user_settings import (clear_user_app_settings, get_user_app_setting,
                                                 save_user_app_settings)
    from wama.common.utils.volet import HINT_APP, HINT_SETTING, LAYOUT_SETTING, OPACITY_SETTING

    from .ui_smoke import discoverable_apps

    token, uid = _test_session_key(), _test_account_id()
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    apps = [(label, path) for label, path in _in_plain_thread(discoverable_apps)
            if not label.rsplit('_', 1)[-1].isdigit()]
    if not apps:
        raise SkipScenario("aucune page d'app atteignable")
    label, path = apps[0]
    names = {key: BRICKS[key].name for key in ('queue', 'inspector_panel', 'media_viewer')}

    def account():
        from django.contrib.auth import get_user_model
        return get_user_model().objects.get(pk=uid)

    def stored():
        return get_user_app_setting(account(), label, LAYOUT_SETTING)

    def restore(value):
        if value is None:
            clear_user_app_settings(account(), label, [LAYOUT_SETTING])
        else:
            save_user_app_settings(account(), label, {LAYOUT_SETTING: value})

    def hint_seen():
        return get_user_app_setting(account(), HINT_APP, HINT_SETTING)

    def restore_hint(value):
        if value is None:
            clear_user_app_settings(account(), HINT_APP, [HINT_SETTING])
        else:
            save_user_app_settings(account(), HINT_APP, {HINT_SETTING: value})

    def opacity():
        return get_user_app_setting(account(), 'common', OPACITY_SETTING)

    def restore_opacity(value):
        if value is None:
            clear_user_app_settings(account(), 'common', [OPACITY_SETTING])
        else:
            save_user_app_settings(account(), 'common', {OPACITY_SETTING: value})

    before, hint_before, opacity_before = (_in_plain_thread(read) for read in (stored, hint_seen, opacity))
    binder = None
    verdicts = []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    sessions_before = _session_keys()
    try:
        _in_plain_thread(restore, None)                # la page part jamais disposée
        _in_plain_thread(restore_hint, None)           # …et la bulle jamais vue
        _in_plain_thread(restore_opacity, None)
        binder = _in_plain_thread(lambda: binders.create(account(), 'Classeur témoin'))      # une ligne à mesurer
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                page.set_default_timeout(10000)
                errors = []
                page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                if page_hook:
                    page_hook(page)
                state = lambda: page.evaluate(_PAGE_CONTROLS_JS)        # noqa: E731
                page.goto(BASE_URL.rstrip('/') + path, wait_until='load', timeout=45000)
                page.wait_for_timeout(1200)
                s = state()
                verdict(s['lock'] and s['help'] and s['logo'] and not s['banner'] and not s['open'],
                        f"{label} : le cadenas et l'aide dans l'en-tête, figée ({s})")
                # La BULLE du premier passage : sous le cadenas, une fois par compte.
                bubble = page.evaluate("""() => { const b = document.querySelector('.wama-page-hint');
                    const l = document.getElementById('wamaLayoutToggle').getBoundingClientRect();
                    if (!b) return null; const r = b.getBoundingClientRect();
                    return {text: b.textContent, below: r.top >= l.bottom,
                            near: Math.abs(r.left - l.left) < 80}; }""")
                verdict(bubble and 'se réorganise' in bubble['text'] and bubble['below'] and bubble['near'],
                        f"la bulle du premier passage, sous le cadenas ({bubble})")
                if bubble:
                    page.click('.wama-page-hint [data-hint="ok"]')
                    page.wait_for_timeout(300)
                page.reload(wait_until='load', timeout=45000)
                page.wait_for_timeout(1200)
                again = page.evaluate("() => !!document.querySelector('.wama-page-hint')")
                verdict(not again and _in_plain_thread(hint_seen) is True,
                        f"vue une fois : elle ne revient pas, gardée au serveur ({again})")
                page.evaluate('() => document.activeElement && document.activeElement.blur()')
                page.keyboard.press('?')
                page.wait_for_function(_HELP_AT_REST_JS, arg=True)
                s = state()
                verdict(s['modal'] and {names['queue'], names['inspector_panel'], names['media_viewer']}
                        <= set(s['groups']) and 'Ctrl+A' in s['keys'] and '?' in s['keys']
                        and s['layoutSection'] and 'Glissez un panneau' in s['told'],
                        f"« ? » ouvre l'aide : les raccourcis des briques de la page et la disposition "
                        f"({s['groups']})")
                page.keyboard.press('Escape')
                page.wait_for_function(_HELP_AT_REST_JS, arg=False)
                page.evaluate("() => { const i = document.createElement('input'); i.id = 'smokeTyping'; "
                              "document.body.appendChild(i); i.focus(); }")
                page.keyboard.press('?')
                page.wait_for_timeout(500)
                typed = page.evaluate("() => { const i = document.getElementById('smokeTyping'); "
                                      "const v = i.value; i.remove(); return v; }")
                verdict(not state()['modal'] and typed == '?',
                        f"« ? » tapé dans un champ reste au champ ({typed!r})")
                page.evaluate(_SECTIONS_SETTLED_JS)
                page.evaluate("() => { document.querySelector('[data-wama-binders]').open = true; "
                              "['section_apps', 'section_library'].forEach(id => window.FileManager.tree.open_node(id)); }")
                page.wait_for_timeout(600)
                _explorer_titles(page, verdict, 'page jamais agencée')
                _title_gestures(page, verdict)
                page.evaluate(_SECTIONS_SETTLED_JS)
                looked = page.evaluate(_LOCKED_LOOK_JS)
                page.click('#wamaLayoutToggle')
                page.wait_for_timeout(1500)
                s = state()
                verdict(s['open'] and s['banner'] and s['inHeader'] and not s['logo']
                        and 'Tirez un panneau' in s['hint'] and s['hintPassesClicks'],
                        f"le cadenas : bandeau dans l'en-tête à la place du logo, gestes dessous "
                        f"sans prendre le pointeur ({s})")
                # Le texte entier couvrait la page (Fabien, 2026-12-25) : deux lignes au plus, le reste dans l'aide.
                verdict(0 < s['hintHeight'] <= 60, f"l'aide montrée au cadenas tient en deux lignes ({s['hintHeight']} px)")
                page.wait_for_timeout(500)
                kept = _in_plain_thread(stored) or {}
                verdict(kept.get('frozen') is False, f"rendue modifiable, gardé au serveur ({kept})")
                _banner_fits(context, BASE_URL.rstrip('/') + path, verdict, page_hook)
                page.click('.wama-layout-banner [data-page-layout="freeze"]')
                page.wait_for_timeout(900)
                s = state()
                kept = _in_plain_thread(stored) or {}
                # Figée SANS rien changer d'autre, la disposition est celle du défaut : elle n'est
                # plus gardée (`volet.keep_layout`, 2026-12-06), le compte suit le défaut — figé.
                verdict(not s['open'] and not s['banner'] and s['logo'] and not s['hint']
                        and (kept.get('frozen') is True or not kept),
                        f"« Figer » referme le bandeau ; figée, gardée ou rendue au défaut ({s}, {kept})")
                page.evaluate(_AT_REST_JS)
                now = page.evaluate(_LOCKED_LOOK_JS)
                moved = {key: (look, now.get(key)) for key, look in looked.items() if not now.get(key) or look[4:] != now[key][4:]
                         or any(abs(a - b) > 1 for a, b in zip(look[:4], now[key][:4]))}
                verdict(len(looked) > 6 and not moved and all(look[4] == '1px' for look in looked.values()),
                        f"ouvrir puis refermer le cadenas ne change ni le cadre ni la place d'une brique "
                        f"({len(looked)} briques, {moved})")
                _explorer_titles(page, verdict, 'en briques')
                _mother_gesture(page, verdict, 'en briques')
                _display_gestures(page, verdict, stored)
                _opacity_gestures(page, verdict, lambda: page.evaluate(_LOCKED_LOOK_JS), opacity)
                page.goto(BASE_URL.rstrip('/') + _in_plain_thread(reverse, 'common:notifications'),
                          wait_until='load', timeout=45000)
                page.wait_for_timeout(1000)
                page.click('#wamaPageHelpToggle')
                page.wait_for_timeout(700)
                s = state()
                # Ni file ni inspecteur sur cette page : l'aide ne liste que ce qui y est.
                # Son cadenas y est depuis le 2026-12-24 (marche 5) : l'explorateur se dispose partout.
                verdict(s['lock'] and s['modal'] and names['media_viewer'] in s['groups']
                        and names['queue'] not in s['groups']
                        and names['inspector_panel'] not in s['groups'],
                        f"page sans volet : le cadenas de son explorateur, l'aide ne liste que ses briques ({s})")
                shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
                verdict(not shown, f"aucune erreur JS ({shown[:3]})")
            finally:
                browser.close()
    finally:
        _in_plain_thread(restore, before)
        _in_plain_thread(restore_hint, hint_before)
        _in_plain_thread(restore_opacity, opacity_before)
        if binder is not None:
            _in_plain_thread(lambda: binder.delete())
        _drop_new_sessions(sessions_before)
    failed = [text for ok, text in verdicts if not ok]
    detail = f"contrôles de page ({label}, notifications) : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
    return (not failed), detail + (f" — ÉCHECS : {failed}" if failed else '')


def check_brick_keys(page_hook=None):
    """Les TOUCHES D'UNE BRIQUE réglées par un compte (2026-11-15, `WAMA_VOLETS §3-ter`) — (ok,
    détail). Sur la page des briques, avec le compte de test : la touche d'une action se clique
    puis se frappe, elle est gardée au compte et montrée ; une touche qu'une autre brique de la
    même page prend est DITE sur les deux briques, et une autre frappe lève le conflit ;
    « Rétablir » retire le réglage. Le réglage du compte est rétabli tel qu'il était."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.user_keys import SETTING, SETTINGS_APP, user_keymap
    from wama.common.utils.user_settings import (clear_user_app_settings, get_user_app_setting,
                                                 save_user_app_settings)

    token, uid = _test_session_key(), _test_account_id()
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")

    def account():
        from django.contrib.auth import get_user_model
        return get_user_model().objects.get(pk=uid)

    # La page des briques est celle où chaque compte règle ses touches (`Registry.account_page`,
    # 2026-11-15) : le compte de test STANDARD l'ouvre. Si une instance la lui fermait, le
    # scénario le DIRAIT et jouerait avec le compte de test développeur — celui des jumelles,
    # routé par la clé d'une jumelle (`_test_session_key`).
    def reaches():
        from wama.accounts.permissions import refused_app
        return refused_app(account(), reverse('common:ui_bricks_catalog')) is None

    who = 'compte de test standard'
    if not _in_plain_thread(reaches):
        from wama.common.app_registry import APP_CATALOG
        twin = next((key for key, spec in APP_CATALOG.items() if spec.get('generated_from')), None)
        if not twin:
            raise SkipScenario("la page des briques est fermée au compte de test standard, et "
                               "aucune jumelle ne donne le compte développeur")
        token, uid = _test_session_key(twin), _test_account_id(twin)
        if not (token and uid) or not _in_plain_thread(reaches):
            raise SkipScenario("la page des briques est fermée aux deux comptes de test")
        who = 'compte de test DÉVELOPPEUR (page fermée au compte standard)'

    def restore(value):
        if value is None:
            clear_user_app_settings(account(), SETTINGS_APP, [SETTING])
        else:
            save_user_app_settings(account(), SETTINGS_APP, {SETTING: value})

    before = _in_plain_thread(lambda: get_user_app_setting(account(), SETTINGS_APP, SETTING))
    kept = lambda: _in_plain_thread(lambda: user_keymap(account()))        # noqa: E731
    verdicts = []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    row = lambda brick: f'[data-key-settings="{brick}"]'                   # noqa: E731
    sessions_before = _session_keys()
    try:
        _in_plain_thread(restore, None)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                page.set_default_timeout(10000)
                errors = []
                page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                if page_hook:
                    page_hook(page)
                page.goto(BASE_URL.rstrip('/') + reverse('common:ui_bricks_catalog'),
                          wait_until='load', timeout=45000)
                page.wait_for_timeout(800)

                def press(brick, name, key):
                    page.click(f'{row(brick)} .wama-key-edit[data-name="{name}"]')
                    page.keyboard.press(key)
                    page.wait_for_timeout(900)

                def shown(brick, name):
                    return page.evaluate(
                        """([row, name]) => { const k = document.querySelector(row + ' .wama-key-edit[data-name="' + name + '"]');
                            return k ? {label: k.textContent, clash: k.classList.contains('is-conflict')} : null; }""",
                        [row(brick), name])

                clashes = lambda brick: page.locator(f'{row(brick)} .wama-key-conflict').count()   # noqa: E731
                seen = page.evaluate(
                    """(row) => ({data: !!document.getElementById('wama-key-settings'),
                        module: !!document.querySelector('script[src*="wama-key-settings.js"]'),
                        row: !!document.querySelector(row),
                        keys: document.querySelectorAll('.wama-key-edit').length,
                        signed: !!(JSON.parse((document.getElementById('wama-page-controls') || {}).textContent || '{}').hint),
                        cards: document.querySelectorAll('.wama-cat-card').length, url: location.pathname,
                        common: [!!window.WamaKeys, !!window.WamaApp]})""", row('media_transport'))
                verdict(shown('media_transport', 'toggle'),
                        f"la touche d'une action est cliquable ({seen}, {errors[:2]})")
                if not shown('media_transport', 'toggle'):
                    raise RuntimeError(f"page des briques sans touche à régler : {seen} {errors[:2]}")
                press('media_transport', 'toggle', 'p')
                s = shown('media_transport', 'toggle')
                verdict(kept() == {'media_transport': {'toggle': ['KeyP']}} and s and s['label'] == 'P'
                        and not s['clash'],
                        f"un clic puis P : gardé au compte et montré ({kept()}, {s})")
                press('media_transport', 'toggle', 'Escape')
                verdict(kept() == {'media_transport': {'toggle': ['KeyP']}},
                        f"Échap annule sans rien changer ({kept()})")
                # C est l'outil Bornes de la ligne de temps, sur une page qui porte les deux briques.
                press('media_transport', 'toggle', 'c')
                s = shown('media_transport', 'toggle')
                verdict(s and s['clash'] and clashes('media_transport') and clashes('media_timeline'),
                        f"une touche prise par une autre brique est dite sur les DEUX ({s}, "
                        f"{clashes('media_transport')}, {clashes('media_timeline')})")
                press('media_timeline', 'boundaries', 'b')
                verdict(not clashes('media_transport') and not clashes('media_timeline')
                        and kept().get('media_timeline') == {'boundaries': ['KeyB']},
                        f"une autre frappe lève le conflit ({kept()})")
                page.click(f"{row('media_transport')} .wama-key-reset")
                page.wait_for_timeout(900)
                page.click(f"{row('media_timeline')} .wama-key-reset")
                page.wait_for_timeout(900)
                s = shown('media_transport', 'toggle')
                verdict(kept() == {} and s and s['label'] == 'Espace',
                        f"« Rétablir » retire le réglage ({kept()}, {s})")
                verdict(not errors, f"aucune erreur de script ({errors[:2]})")
            finally:
                browser.close()
    finally:
        _in_plain_thread(restore, before)
        _drop_new_sessions(sessions_before)
    failed = [text for ok, text in verdicts if not ok]
    detail = (f"touches d'une brique par compte ({who}) : "
              f"{len(verdicts) - len(failed)}/{len(verdicts)} gestes")
    return (not failed), detail + (f" — ÉCHECS : {failed}" if failed else '')


#: Le centre tel que la page le montre : ses panneaux montrés dans l'ordre de la grille, les marques
#: des briques (hors du volet) dans l'ordre de la page, celles restées hors d'un panneau et visibles,
#: la portée de la barre de file, les entrées de file visibles.
_CENTRE_STATE_JS = """() => {
    const grid = document.querySelector('.wama-centre-grid');
    // Les places par l'interface d'agencement (`places`), pas par gridstack.
    const lay = window.WamaLayout && window.WamaLayout.page(), at = lay ? lay.places() : {};
    const items = grid ? [...grid.querySelectorAll(':scope > [data-panel]')]
        .filter(e => at[e.dataset.panel] && at[e.dataset.panel].zone === 'grid' && !e.hidden)
        .sort((a, b) => at[a.dataset.panel].y - at[b.dataset.panel].y
                        || at[a.dataset.panel].x - at[b.dataset.panel].x) : [];
    const marks = [...document.querySelectorAll('[data-wama-brick]')].filter(e => !e.closest('#wama-right-panel, #filemanager-sidebar'));
    const bar = document.querySelector('[data-wama-brick="toolbar"]');
    const queue = document.querySelector('[data-wama-brick="queue"]');
    // Une brique à la hauteur de son contenu (toutes sauf la file) a le nombre de rangées que
    // demande son contenu — celles qui s'en écartent.
    const cell = window.WamaBrickLayout ? window.WamaBrickLayout.cellHeight : 46;
    const unfit = items.filter(e => !e.dataset.panel.startsWith('queue') && e.querySelector('.wama-centre-body'))
        .filter(e => { const b = e.querySelector('.wama-brick-body'), c = b.firstElementChild;
                       const want = Math.ceil((c.getBoundingClientRect().height + e.clientHeight - b.clientHeight) / cell);
                       return want !== at[e.dataset.panel].h; }).map(e => e.dataset.panel);
    return {grid: !!grid, loaded: !!lay, panels: items.map(e => e.dataset.panel), unfit: unfit,
            headed: marks.filter(e => e.offsetParent && e.previousElementSibling
                                 && /^H[1-6]$/.test(e.previousElementSibling.tagName)).map(e => e.dataset.wamaBrick),
            marks: marks.filter(e => e.offsetParent).map(e => e.dataset.wamaBrick),
            loose: marks.filter(e => !e.closest('.grid-stack-item') && e.offsetParent).map(e => e.dataset.wamaBrick),
            scope: bar ? bar.getAttribute('data-cible-dans') : null, queue: queue ? queue.id : null,
            entries: queue ? queue.querySelectorAll('.wama-queue-entry:not(.wama-f-hors-filtre)').length : 0};
}"""

#: Un panneau du centre (ou du volet) passé à la place `place` de la grille du centre, par
#: l'interface d'agencement (`move`, 2026-12-15) — ce que fait un glisser, quel que soit le moteur.
_CENTRE_MOVE_JS = """([id, place]) => {
    const lay = window.WamaLayout && window.WamaLayout.page();
    return !!(lay && lay.move(id, Object.assign({zone: 'grid'}, place))); }"""

_CENTRE_PLACES_JS = """(ids) => { const p = window.WamaLayout.page().places(); const o = {};
    ids.forEach(k => { const v = p[k]; if (v) o[k] = [v.x, v.w]; }); return o; }"""


def _joint_gesture(page, app, queue, entry, verdict):
    """Le MAGNÉTISME (décision de Fabien du 2026-12-19, `WAMA_VOLETS §3-ter`) : la file et la card
    d'entrée côte à côte, on tire à la souris le bord droit de la file — la voisine JOINTE suit (son
    bord droit reste) ; écartées d'une colonne, seul le bord tiré bouge. Sans le magnétisme, gridstack
    pousse la voisine SOUS la file et laisse un trou quand on la rétrécit (contre-épreuve du jour)."""
    places = lambda: page.evaluate(_CENTRE_PLACES_JS, [queue, entry])  # noqa: E731
    # Une colonne en px : la largeur de la grille sur SES colonnes (48 depuis le 2026-12-20).
    column = page.evaluate("() => { const g = document.querySelector('.wama-centre-grid'); "
                           "return g.getBoundingClientRect().width / g.gridstack.getColumn(); }")

    def drag(columns, detach=False):
        page.evaluate('() => window.scrollTo(0, 0)')
        item = page.locator(f'.wama-centre-grid .grid-stack-item[gs-id="{queue}"]')
        box = item.bounding_box()
        page.mouse.move(box['x'] + box['width'] - 30, box['y'] + 60)    # le survol montre la poignée
        page.wait_for_timeout(300)
        handle = item.locator(':scope > .ui-resizable-e').bounding_box()
        x, y = handle['x'] + handle['width'] / 2, handle['y'] + min(60, handle['height'] / 2)
        page.mouse.move(x, y)
        if detach:                                    # la touche qui décolle la frontière (Maj)
            page.keyboard.down('Shift')
        page.mouse.down()
        for step in range(1, 11):
            page.mouse.move(x + columns * column * step / 10, y)
            page.wait_for_timeout(40)
        page.mouse.up()
        if detach:
            page.keyboard.up('Shift')
        page.wait_for_timeout(900)
        return places()

    # Des places sur les 48 colonnes de la grille (les gestes d'avant le 2026-12-20, ×4).
    page.evaluate(_CENTRE_MOVE_JS, [queue, {'x': 0, 'y': 0, 'w': 24}])
    page.wait_for_timeout(500)
    page.evaluate(_CENTRE_MOVE_JS, [entry, {'x': 24, 'y': 0, 'w': 24}])
    page.wait_for_timeout(900)
    grown = drag(8)
    verdict(grown.get(queue) == [0, 32] and grown.get(entry) == [32, 16],
            f"{app} : la file élargie, la card jointe suit sa frontière ({grown})")
    shrunk = drag(-12)
    verdict(shrunk.get(queue) == [0, 20] and shrunk.get(entry) == [20, 28],
            f"{app} : la file rétrécie, la card jointe suit sans laisser de trou ({shrunk})")
    page.evaluate(_CENTRE_MOVE_JS, [entry, {'x': 28, 'y': 0, 'w': 20}])
    page.wait_for_timeout(900)
    apart = drag(-4)
    verdict(apart.get(queue) == [0, 16] and apart.get(entry) == [28, 20],
            f"{app} : écartées de quatre colonnes, seul le bord tiré bouge ({apart})")
    # Au CHOIX (décision de Fabien du 2026-12-19) : jointes, mais la touche Maj tenue pendant le
    # geste décolle la frontière — la card garde sa place et sa largeur (gridstack la pousse dessous).
    page.evaluate(_CENTRE_MOVE_JS, [entry, {'x': 16, 'y': 0, 'w': 32}])
    page.wait_for_timeout(900)
    held = drag(8, detach=True)
    verdict(held.get(queue) == [0, 24] and held.get(entry) == [16, 32],
            f"{app} : Maj tenue, la frontière se décolle, la card ne suit pas ({held})")



def _insert_gesture(page, app, queue, entry, verdict):
    """INSÉRER sur une frontière jointe (marche 2, 2026-12-20 — « lâcher sur une frontière jointe
    insère entre les deux ») : la file et la card côte à côte, la barre glissée par son titre et
    lâchée sur leur frontière se pose ENTRE les deux, chacune lui cédant sa part. gridstack seul la
    poserait dessus et pousserait les deux vers le bas (contre-épreuve du jour)."""
    toolbar = page.evaluate("() => { const el = [...document.querySelectorAll('.wama-centre-grid > .grid-stack-item')]"
                            ".find(e => (e.dataset.panel || '').startsWith('toolbar')); return el ? el.dataset.panel : null; }")
    if not toolbar:
        verdict(False, f"{app} : pas de barre à insérer")
        return
    # La file à quatre rangées : la barre, juste dessous, reste dans la fenêtre (la souris la saisit).
    page.evaluate(_CENTRE_MOVE_JS, [queue, {'x': 0, 'y': 0, 'w': 24, 'h': 16}])
    page.wait_for_timeout(500)
    page.evaluate(_CENTRE_MOVE_JS, [entry, {'x': 24, 'y': 0, 'w': 24}])
    page.wait_for_timeout(900)
    page.evaluate('() => window.scrollTo(0, 0)')
    head = page.locator(f'.wama-centre-grid .grid-stack-item[gs-id="{toolbar}"] .wama-brick-head').first.bounding_box()
    seam = page.evaluate("""([q, e]) => {
        const a = document.querySelector('.wama-centre-grid .grid-stack-item[gs-id="' + q + '"]').getBoundingClientRect();
        const b = document.querySelector('.wama-centre-grid .grid-stack-item[gs-id="' + e + '"]').getBoundingClientRect();
        return {x: (a.right + b.left) / 2, y: Math.max(a.top, b.top) + Math.min(a.height, b.height) / 2}; }""",
                         [queue, entry])
    x0, y0 = head['x'] + 30, head['y'] + head['height'] / 2
    page.mouse.move(x0, y0)
    page.mouse.down()
    for step in range(1, 21):
        page.mouse.move(x0 + (seam['x'] - x0) * step / 20, y0 + (seam['y'] - y0) * step / 20)
        page.wait_for_timeout(40)
    said = page.evaluate("() => { const c = document.querySelector('.wama-dock-chip'); return c ? c.textContent : ''; }")
    page.mouse.up()
    page.wait_for_timeout(1200)
    got = page.evaluate(_CENTRE_PLACES_JS, [queue, toolbar, entry])
    verdict(said.startswith('Insérer entre'), f"{app} : la frontière visée se dit ({said!r})")
    verdict(got.get(queue) == [0, 16] and got.get(toolbar) == [16, 16] and got.get(entry) == [32, 16],
            f"{app} : la barre lâchée sur la frontière jointe s'insère entre la file et la card ({got})")


def _half_gesture(page, app, queue, entry, verdict):
    """CÔTE À CÔTE SELON LA LARGEUR (Fabien, 2026-12-23 : « une règle universelle dépendant de la largeur
    de la brique me semble suffire ») : visée à son bord droit, la barre se partage si sa MOITIÉ porte
    encore un titre ; trop étroite (une centaine de px, une voisine collée à droite), elle ne l'offre
    plus. Rien n'est nommé : la même règle au centre, dans un volet, dans une composition."""
    toolbar = queue.replace('queue', 'toolbar', 1)
    said = []
    for wide in (24, 6):
        for key, x, y, w in ((queue, 0, 24, 48), (entry, wide, 0, 48 - wide), (toolbar, 0, 0, wide)):
            page.evaluate(_CENTRE_MOVE_JS, [key, {'x': x, 'y': y, 'w': w, 'h': 12}])
        page.evaluate(_AT_REST_JS)
        half = page.evaluate(_AIM_JS, [toolbar, 'half'])
        said.append((page.evaluate('w => window.WamaLayout.narrows(w)', half),
                     _page_drag(page, queue, toolbar, 'right')['chip']))
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        page.evaluate(_AT_REST_JS)
    verdict([narrow for narrow, _chip in said] == [False, True] and 'à droite' in said[0][1]
            and said[1][1] and 'à droite' not in said[1][1],
            f"{app} : côte à côte si la moitié de la largeur porte un titre, sinon non ({said})")


def _transit_gesture(page, app, verdict):
    """UN TITRE QUI PASSE n'est pas une cible (2026-12-23) : tirer la première brique du volet fait remonter
    les suivantes, et un titre en chemin sous le pointeur prenait la place de la brique visée — un geste
    sur vingt, au hasard du moment. L'animation RALENTIE, le pointeur va chercher le titre de la
    troisième pendant qu'il traverse le corps de la deuxième : c'est elle, la deuxième, qui est visée."""
    look = page.evaluate(_PAGE_LAYOUT_JS)
    hand = [k for k in look['panel'] if k in look['hand']][:3]
    if len(hand) < 3:
        verdict(False, f"{app} : moins de trois briques à prendre dans le volet ({hand})")
        return
    # Des hauteurs CHOISIES (des réglages longs mettaient la cible hors de l'écran) : la première, plus
    # haute, passe devant la troisième, qui remonte à travers le corps de la deuxième.
    page.evaluate("ids => ids.forEach((id, i) => window.WamaLayout.page().resize(id, {h: i ? 22 : 44}))", hand[:2])
    page.evaluate(_AT_REST_JS)
    # Pas la brique tenue en main : gridstack la garde sans transition.
    slow = page.add_style_tag(content='.grid-stack > .grid-stack-item:not(.ui-draggable-dragging) '
                                      '{ transition: all 9s linear !important; }')
    box = "id => { const r = window.WamaLayout.page().elementOf(id).querySelector('%s').getBoundingClientRect();" \
          " return [r.top, r.bottom]; }"
    head, body = (box % part for part in ('.wama-brick-head', '.wama-brick-body'))
    x0, y0 = page.evaluate(_AIM_JS, [hand[0], 'hold'])
    x1, y1 = page.evaluate(_AIM_JS, [hand[1], 'inside'])
    top, bottom = page.evaluate(body, hand[1])
    page.mouse.move(x0, y0)
    page.mouse.down()
    for step in range(1, 5):
        page.mouse.move(x0 + (x1 - x0) * step / 4, y0 + (y1 - y0) * step / 4)
    said, until = [], time.monotonic() + 10
    while time.monotonic() < until and len(said) < 25:
        at = sum(page.evaluate(head, hand[2])) / 2
        if at < top + 20:
            break
        if at < bottom - 20:                # hors des bords de la deuxième : ils imbriquent d'un côté
            page.mouse.move(x1, at)
            said.append(page.evaluate(_DROP_SHOWN_JS)['chip'])
        page.wait_for_timeout(40)
    page.mouse.move(x0, y0)
    page.mouse.up()
    slow.evaluate('el => el.remove()')
    page.evaluate(_AT_REST_JS)
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.evaluate(_AT_REST_JS)
    verdict(said and all(s.startswith('Imbriquer') for s in said),
            f"{app} : le titre de « {hand[2]} » en chemin sous le pointeur ({len(said)} relevés), la brique visée "
            f"reste « {hand[1]} » ({sorted(set(said))})")


def _growing_gesture(page, app, verdict):
    """UNE BRIQUE QUI GRANDIT PENDANT QU'ON LA TIENT (2026-12-23) : l'Assistant reçoit sa réponse, sa
    hauteur suit — et gridstack cassait à la fin du geste, la brique mise à jour sous la main. Elle
    attend le lâcher, puis prend la hauteur de son contenu."""
    look = page.evaluate(_PAGE_LAYOUT_JS)
    a = next((k for k in look['centre'] if k.startswith('entry_card') and k in look['hand']), '')
    if not a:
        verdict(False, f"{app} : pas de card d'entrée à tenir ({look['hand']})")
        return
    grow = """([id, px]) => { const b = window.WamaLayout.page().elementOf(id).querySelector('.wama-centre-body');
        if (px) { const d = document.createElement('div'); d.className = 'zz-grown'; d.style.height = px + 'px'; b.append(d); }
        else document.querySelectorAll('.zz-grown').forEach(d => d.remove()); }"""
    tall = "id => window.WamaLayout.page().elementOf(id).offsetHeight"
    was = page.evaluate(tall, a)
    x, y = page.evaluate(_AIM_JS, [a, 'hold'])
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 4, y + 8, steps=4)
    page.evaluate(grow, [a, 120])
    page.wait_for_timeout(300)
    held = page.evaluate(tall, a)
    page.mouse.move(x, y, steps=3)
    page.mouse.up()
    page.evaluate(_AT_REST_JS)
    now = page.evaluate(tall, a)
    page.evaluate(grow, [a, 0])
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.evaluate(_AT_REST_JS)
    verdict(abs(held - was) <= 2 and 110 <= now - was <= 145 and not page.evaluate("() => !!document.querySelector('.is-dropping')"),
            f"{app} : « {a} » grandit de 120 px pendant qu'on la tient : elle attend le lâcher, puis suit "
            f"({was} → tenue {held} → {now} px)")


#: La brique `id` du centre : réduite en bande ou non, la hauteur de son titre et de son corps
#: montrés, et ce qu'en dit la liste de la disposition (`bricks()`).
_BAND_STATE_JS = """(id) => {
    const s = document.querySelector('.wama-centre-grid .wama-brick-section[data-slot="' + id + '"]');
    if (!s) return null;
    const head = s.querySelector(':scope > .wama-brick-head'), body = s.querySelector(':scope > .wama-brick-body');
    const row = (window.WamaLayout.page().bricks() || []).filter(r => r.id === id)[0] || {};
    return {reduced: s.classList.contains('is-reduced'), head: head ? head.offsetHeight : 0,
            body: body ? body.offsetHeight : 0, listed: !!row.reduced,
            narrow: s.classList.contains('is-narrow'), listedNarrow: !!row.narrow,
            headWidth: head ? head.offsetWidth : 0,
            vertical: head ? getComputedStyle(head).writingMode : '',
            // Les outils VISIBLES de son titre : la croix, et les autres (2026-12-20).
            cross: !!(head && [...head.querySelectorAll('.wama-brick-remove')].some(b => b.offsetWidth > 0)),
            tools: head ? [...head.querySelectorAll('button')].filter(b => b.offsetWidth > 0
                && !b.classList.contains('wama-brick-remove')).length : 0}; }"""


def _band_gesture(page, app, queue, lock, verdict):
    """RÉDUIRE EN BANDE (B17, marche 2, 2026-12-19 — Fabien : « une brique UI trop réduite devient une
    sorte d'onglet qui porte juste son titre ») : la file ramenée à une rangée ne montre plus que son
    titre, figée comme modifiable ; rendue à quatre rangées, elle se rouvre. Dans la LARGEUR
    (2026-12-20) : ramenée à deux colonnes, son titre à la verticale ; élargie, elle se rouvre. Par
    le geste nommé (`move`), celui de la poignée et de l'assistant."""
    band = lambda: page.evaluate(_BAND_STATE_JS, queue)  # noqa: E731
    page.evaluate(_CENTRE_MOVE_JS, [queue, {'x': 0, 'y': 0, 'w': 48, 'h': 4}])
    page.wait_for_timeout(900)
    low = band() or {}
    verdict(low.get('reduced') and low.get('listed') and low.get('head', 0) > 0 and low.get('body') == 0,
            f"{app} : la file ramenée à une rangée, réduite à son titre ({low})")
    lock()
    frozen = band() or {}
    verdict(frozen.get('reduced') and frozen.get('head', 0) > 0 and frozen.get('body') == 0,
            f"{app} : figée, la bande garde son titre ({frozen})")
    lock()
    page.evaluate(_CENTRE_MOVE_JS, [queue, {'x': 0, 'y': 0, 'w': 48, 'h': 16}])
    page.wait_for_timeout(900)
    high = band() or {}
    verdict(not high.get('reduced') and not high.get('listed') and high.get('body', 0) > 0,
            f"{app} : rendue à quatre rangées, la file se rouvre ({high})")
    # Dans la LARGEUR (2026-12-20, grille de 48 colonnes) : ramenée à deux colonnes, la file ne
    # montre que son titre à la verticale, sur toute sa hauteur ; élargie, elle se rouvre.
    page.evaluate(_CENTRE_MOVE_JS, [queue, {'x': 0, 'y': 0, 'w': 2, 'h': 24}])
    page.wait_for_timeout(900)
    thin = band() or {}
    verdict(thin.get('narrow') and thin.get('listedNarrow') and not thin.get('reduced')
            and thin.get('vertical') == 'vertical-rl' and thin.get('body') == 0
            and thin.get('head', 0) > thin.get('headWidth', 0) > 0,
            f"{app} : ramenée à deux colonnes, la file montre son titre à la verticale ({thin})")
    # Seule la croix reste, pour fermer l'onglet (Fabien, 2026-12-20).
    verdict(thin.get('cross') and thin.get('tools') == 0,
            f"{app} : la bande verticale ne garde que sa croix ({thin})")
    lock()
    thin_frozen = band() or {}
    verdict(thin_frozen.get('narrow') and thin_frozen.get('head', 0) > 0 and thin_frozen.get('body') == 0
            and not thin_frozen.get('cross'),
            f"{app} : figée, la bande verticale garde son titre, sans croix ({thin_frozen})")
    lock()
    page.evaluate(_CENTRE_MOVE_JS, [queue, {'x': 0, 'y': 0, 'w': 48, 'h': 16}])
    page.wait_for_timeout(900)
    wide = band() or {}
    verdict(not wide.get('narrow') and not wide.get('listedNarrow') and wide.get('body', 0) > 0
            and wide.get('vertical') != 'vertical-rl',
            f"{app} : rendue à toute la largeur, la file se rouvre ({wide})")


def _centre_gestures(page, url, app, domains, stored, verdict):
    """Les gestes de `check_centre_layout` sur la page `url` ; un geste impossible est un verdict rouge.
    `domains` : les liens de domaine de l'app (`navigation.domain_links`), vide pour un seul domaine."""

    def state():
        return page.evaluate(_CENTRE_STATE_JS)

    def open_page():
        page.goto(url, wait_until='load', timeout=45000)
        page.wait_for_timeout(1200)

    def lock():
        page.click('#wamaLayoutToggle')
        # Le premier clic charge la grille et l'interface, un fichier après l'autre : on attend la
        # disposition montée, pas un délai (vécu le 2026-12-16, serveur chargé : 900 ms ne
        # suffisaient plus, la file n'avait pas encore de panneau).
        page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
        page.wait_for_timeout(900)

    def saved():
        _saved(page)

    try:
        s = state()
        order, headed = s['marks'], s['headed']
        verdict(not s['grid'] and not s['loaded'] and s['loose'] == order,
                f"{app} : ouvert tel qu'avant, sans grille ({s})")
        lock()
        s = state()
        verdict(s['grid'] and not s['loose'] and [p.split('-')[0] for p in s['panels']] == order,
                f"{app} : le cadenas fait des panneaux du centre, dans l'ordre de la page ({order} → {s})")
        verdict(s['headed'] == headed, f"{app} : chaque titre part avec le bloc qu'il introduit ({headed} → {s['headed']})")
        verdict(not s['unfit'], f"{app} : la card, la progression et la barre à la hauteur de leur contenu ({s['unfit']})")
        verdict(s['scope'] == f"#{s['queue']}", f"{app} : la barre garde SA file ({s['scope']})")
        if s['entries']:
            page.fill('[data-wama-brick="toolbar"] [data-f-role="recherche"]', 'zz-aucune-entree-zz')
            page.wait_for_timeout(600)
            hidden = state()['entries']
            page.fill('[data-wama-brick="toolbar"] [data-f-role="recherche"]', '')
            page.wait_for_timeout(600)
            verdict(hidden == 0 and state()['entries'] == s['entries'],
                    f"{app} : la recherche filtre la file, dans sa brique ({s['entries']} → {hidden})")
        queue = next(p for p in s['panels'] if p.startswith('queue'))
        page.evaluate(_CENTRE_MOVE_JS, [queue, {'x': 0, 'y': 0}])
        page.wait_for_timeout(900)
        saved()
        kept = stored() or {}
        verdict(state()['panels'][:1] == [queue] and (kept.get('slots') or {}).get(queue, {}).get('y') == 0,
                f"{app} : la file passée en tête, gardée au serveur ({kept.get('slots')})")
        section = page.evaluate("() => { const el = document.querySelector('.wama-panel-column[data-zone=\"panel\"] > .grid-stack-item');"
                                " return el ? el.dataset.panel : null; }")
        if section:
            page.evaluate(_CENTRE_MOVE_JS, [section, {'x': 32, 'y': 0, 'w': 16, 'h': 16}])
            page.wait_for_timeout(900)
            saved()
            kept = stored() or {}
            verdict((kept.get('slots') or {}).get(section, {}).get('zone') == 'grid',
                    f"{app} : la section « {section} » du volet passe dans la grille du centre ({kept.get('slots')})")
        open_page()
        s = state()
        centre = [p for p in s['panels'] if p != section]
        verdict(s['grid'] and centre[:1] == [queue], f"{app} : rechargé, la file toujours en tête ({s['panels']})")
        if domains:
            # Le domaine de la page : le suffixe de ses briques (`queue-<domaine>`).
            here = next((d for d in domains if any(p.endswith('-' + d['id']) for p in centre)), None)
            elsewhere = next((d for d in domains if d is not here), None)
            switched = bool(here and elsewhere)
            if switched:
                page.goto(BASE_URL.rstrip('/') + elsewhere['url'], wait_until='load', timeout=45000)
                page.wait_for_timeout(1200)
            other = [p for p in state()['panels'] if p != section]
            verdict(switched and other and not set(other) & set(centre),
                    f"{app} : l'autre domaine montre ses briques ({centre} → {other})")
            if here:
                page.goto(BASE_URL.rstrip('/') + here['url'], wait_until='load', timeout=45000)
                page.wait_for_timeout(1200)
            back = [p for p in state()['panels'] if p != section]
            verdict(back == centre, f"{app} : de retour, chaque brique à son rang ({back})")
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        page.wait_for_timeout(900)
        saved()
        s = state()
        kept = stored() or {}
        verdict([p.split('-')[0] for p in s['panels']] == order and kept.get('slots') is None,
                f"{app} : « Disposition par défaut » remet chacun à sa place ({s['panels']})")
        entry = next((p for p in s['panels'] if p.startswith('entry_card')), None)
        if entry:
            _joint_gesture(page, app, queue, entry, verdict)
            page.click('.wama-layout-banner [data-page-layout="reset"]')
            page.wait_for_timeout(900)
            _insert_gesture(page, app, queue, entry, verdict)
            page.click('.wama-layout-banner [data-page-layout="reset"]')
            page.wait_for_timeout(900)
            _half_gesture(page, app, queue, entry, verdict)
        _transit_gesture(page, app, verdict)
        _growing_gesture(page, app, verdict)
        _band_gesture(page, app, queue, lock, verdict)
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        page.wait_for_timeout(900)
        was = page.evaluate(_SIDE_PANELS_JS)['panels']['right']
        _pull_side(page, was, -80)
        lock()
        page.wait_for_timeout(500)
        unfit = state()['unfit']
        verdict(not unfit, f"{app} : figée (titres masqués), toujours à la hauteur de leur contenu ({unfit})")
        open_page()
        s = state()
        verdict(not s['grid'] and s['loose'] == order, f"{app} : figée puis rechargée, la page d'avant ({s})")
        # …au volet droit près, élargi avant de figer : sa largeur revient sans la grille ; et sa frontière se
        # tire cadenas fermé (2026-12-24, décision de Fabien : elle ne se tirait plus, figée).
        now = page.evaluate(_SIDE_PANELS_JS)['panels']['right']
        _pull_side(page, now, 40)
        page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
        page.wait_for_timeout(900)
        _saved(page)
        after, frozen = page.evaluate(_SIDE_PANELS_JS)['panels']['right'], page.evaluate('() => window.WamaLayout.page().frozen()')
        verdict(now['width'] == was['width'] + 80 and after['width'] == now['width'] - 40 and frozen,
                f"{app} : le volet élargi l'est encore au rechargement ({was['width']} → {now['width']} px),"
                f" et figé, sa frontière se tire ({after['width']} px)")
    except Exception as error:
        verdict(False, f"{app} : geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:200]}")


#: Ce que montre la page disposée : les panneaux de chaque zone dans l'ordre de lecture, ceux qu'une main
#: peut prendre (un titre montré, une brique qui se déplace), la disposition DITE, les panneaux qui se
#: recouvrent, un glisser resté ouvert.
_PAGE_LAYOUT_JS = """() => {
    const L = window.WamaLayout, lay = L.page(), at = lay.places(), d = lay.describe();
    const fixed = lay.bricks().filter(b => !b.movable).map(b => b.id);
    const order = zone => Object.keys(at).filter(k => at[k].zone === zone).sort((a, b) => at[a].y - at[b].y || at[a].x - at[b].x);
    const held = id => { const h = lay.elementOf(id) && lay.elementOf(id).querySelector('.wama-brick-title');
                         return !!(h && h.offsetHeight) && !fixed.includes(id); };
    const over = [...document.querySelectorAll('.grid-stack')].flatMap(g => {
        const r = [...g.querySelectorAll(':scope > .grid-stack-item[data-panel]')].filter(e => e.offsetHeight)
            .map(e => [e.dataset.panel, e.getBoundingClientRect()]);
        return r.flatMap(([a, p], i) => r.slice(i + 1).filter(([, q]) => p.left < q.right - 1 && q.left < p.right - 1
            && p.top < q.bottom - 1 && q.top < p.bottom - 1).map(([b]) => a + '/' + b)); });
    const zones = {centre: order('grid'), panel: order('panel'), left: order('left')}, trees = Object.values(d.zones);
    return {...zones, hand: Object.values(zones).flat().filter(held),
            said: Object.fromEntries(Object.entries(d.zones).map(([k, tree]) => [k, L.show(tree)])), over,
            bricks: trees.flatMap(tree => L.bricksOf(tree)).sort(),
            dropping: !!document.querySelector('.is-dropping')}; }"""

#: Où viser le panneau `id` : son titre, son corps, la bande de son bord droit (en deçà de la zone qui
#: ÉPINGLE à la fenêtre, plus extérieure), la frontière au-dessus (avant son titre, qui superpose) ou
#: au-dessous.
_AIM_JS = """([id, where]) => {
    // Avant et après : dans la marge, pas SUR la brique — au bout d’une colonne, son bord imbrique (Fabien, 2026-12-22).
    const el = window.WamaLayout.page().elementOf(id), box = e => e.getBoundingClientRect();
    const item = box(el), head = box(el.querySelector('.wama-brick-head')), body = box(el.querySelector('.wama-brick-body'));
    const x = item.left + item.width * 0.45, y = body.top + body.height / 2;
    return {hold: [head.left + 40, head.top + head.height / 2], title: [head.left + head.width * 0.4, head.top + head.height / 2],
            inside: [x, y], right: [item.right - item.width * 0.15, y], before: [x, item.top - 4], after: [x, item.bottom + 4], end: [x, item.bottom],
            half: body.width / 2}[where]; }"""


#: La page POSÉE : plus aucun panneau ne bouge sur trois relevés de suite (la grille GLISSE vers la place
#: rendue, 0,3 s ; davantage sur une machine chargée). Un recouvrement vu ensuite est un défaut, pas une
#: image de l'animation. Rend faux si elle bouge encore après 5 s.
_AT_REST_JS = """async () => {
    const shot = () => [...document.querySelectorAll('.grid-stack > .grid-stack-item[data-panel]')].map(e => {
        const r = e.getBoundingClientRect(); return [e.dataset.panel, r.left, r.top, r.width, r.height].join(); }).join('|');
    let last = '', same = 0;
    for (let i = 0; i < 50 && same < 3; i++) {
        await new Promise(done => setTimeout(done, 100));
        const now = shot(); same = now === last ? same + 1 : 0; last = now;
    }
    return same >= 3; }"""


#: Les sections des volets POSÉES : le décompte de la file (« Infos ») n'arrive qu'avec elle, une à deux
#: secondes après la page, et chaque arbre de l'explorateur se charge à part — un relevé pris avant se
#: comparerait à une page qui a une section de plus.
_SECTIONS_SETTLED_JS = """async () => {
    const shot = () => [...document.querySelectorAll('.right-panel-section')].map(s => s.id + s.style.display + s.hidden).join()
        + [...document.querySelectorAll('[data-fm-section]')].map(s => s.offsetHeight).join();
    let last = shot(), same = 0;
    for (let i = 0; i < 48 && same < 10; i++) {
        await new Promise(done => setTimeout(done, 250));
        const now = shot(); same = now === last ? same + 1 : 0; last = now;
    }
    return same >= 10; }"""


def _in_a_nest(said, brick) -> bool:
    """`brick` est-elle DANS une composition, d'après ce que la page dit de sa zone (`WamaLayout.show`) ?"""
    opened = []
    for name, sign in re.findall(r'(\w*)([(),]?)', said):
        if name == brick:
            return 'nest' in opened
        if sign == '(':
            opened.append(name)
        elif sign == ')':
            opened.pop()
    return False


def _page_drag(page, source, target, where, cancel=False, hold=None):
    """Glisse le panneau `source`, par son titre, là où `_AIM_JS` dit `where` sur `target` ; rend ce que la
    page montrait avant le lâcher (`_DROP_SHOWN_JS`). `cancel` : Échap avant de lâcher. `hold` : le sélecteur de ce
    qu'on saisit, si ce n'est pas ce titre (celui d'une brique mère)."""
    # Un TITRE visé se tient hors de la bande du haut, où lâcher épingle (l'accueil, plus long que la fenêtre, 2026-12-31).
    page.evaluate("""([id, title]) => { const e = window.WamaLayout.page().elementOf(id); e.scrollIntoView({block: 'nearest'});
        const head = title && e.querySelector('.wama-brick-head');
        if (head && head.getBoundingClientRect().top < 80) head.scrollIntoView({block: 'center'}); }""", [target, where == 'title'])
    page.evaluate(_AT_REST_JS)
    if hold is None:             # ce qu'on saisit se voit aussi : un volet plus rempli le met sous la fenêtre (2026-12-29)
        page.evaluate("""id => { const e = window.WamaLayout.page().elementOf(id).querySelector('.wama-brick-head'), r = e.getBoundingClientRect();
            if (r.top < 60 || r.bottom > innerHeight - 60) e.scrollIntoView({block: 'nearest'}); }""", source)
    x0, y0 = page.evaluate(_AIM_JS, [source, 'hold']) if hold is None else page.evaluate(
        "sel => { const r = document.querySelector(sel).getBoundingClientRect(); return [r.left + 40, r.top + r.height / 2]; }", hold)
    x1, y1 = page.evaluate(_AIM_JS, [target, where])
    height = page.viewport_size['height']
    if not all(45 < y < height - 40 for y in (y0, y1)):
        raise AssertionError(f"{source} → {target} ({where}) : hors de l'écran ({y0:.0f}, {y1:.0f})")
    page.mouse.move(x0, y0)
    page.mouse.down()
    for step in range(1, 7):
        page.mouse.move(x0 + (x1 - x0) * step / 6, y0 + (y1 - y0) * step / 6)
    page.wait_for_timeout(120)
    shown = page.evaluate(_DROP_SHOWN_JS)
    if cancel:
        page.keyboard.press('Escape')
        page.wait_for_timeout(120)
    page.mouse.up()
    page.evaluate(_AT_REST_JS)
    return shown


#: Les VOLETS de la page : largeur, ce que la page en montre, et ce qui se trouve sous la barre de
#: défilement du centre (jamais la frontière d'un volet : elle repliait le volet qu'on voulait défiler).
_SIDE_PANELS_JS = """() => {
    const out = {};
    for (const [side, id] of [['left', 'filemanager-sidebar'], ['right', 'wama-right-panel']]) {
        const panel = document.getElementById(id), edge = document.querySelector(`.wama-panel-edge[data-side="${side}"]`);
        if (!panel || !edge) continue;
        const r = panel.getBoundingClientRect(), e = edge.getBoundingClientRect();
        out[side] = {width: Math.round(r.width), x: e.left + e.width / 2, y: e.top + e.height / 2,
                     edge: Math.round(side === 'left' ? r.right : r.left), shut: WamaPanels.isCollapsed(side),
                     band: Math.round(e.width), name: edge.querySelector('.wama-panel-edge-name').offsetHeight > 0};
    }
    const main = document.querySelector('body > .container, body > .container-fluid').getBoundingClientRect();
    const over = document.elementFromPoint(main.right - 5, innerHeight / 2);
    return {panels: out, centre: [Math.round(main.left), Math.round(main.right)],
            bar: !!(over && over.closest('.wama-panel-edge')),
            kept: ((window.WamaLayout && window.WamaLayout.page()) || {kept: () => ({layout: {}})}).kept().layout.side_panels || {}};
}"""


def _saved(page):
    """Attend que le serveur ait REÇU la disposition (2026-12-21) : l'envoi attend 300 ms sans autre
    changement et le fil de la page est chargé ; relu après un délai fixe, l'état gardé précédait parfois
    le geste (mesuré sur HEAD aussi : envoi à 1,1 s du clic). `saved()` est le geste du produit pour qui
    lit la disposition gardée (« Proposer »)."""
    page.evaluate('() => { const p = window.WamaLayout && window.WamaLayout.page();'
                  ' return p && p.saved ? p.saved().then(() => true) : false; }')


def _avatar_here(page):
    """Attend que l'avatar du volet soit chargé (2026-12-24) : sa ligne « Chargement… » s'efface alors et
    tout ce qui le suit remonte de 25 px — au milieu d'une mesure ou d'un geste, sur une machine chargée.
    Un avatar qui ne se charge pas n'arrête rien."""
    try:
        page.wait_for_function("""() => { const s = document.getElementById('assistant-avatar-section');
            return !s || ![...s.querySelectorAll('.text-muted')].some(e => e.offsetHeight && /^Chargement/.test(e.textContent.trim())); }""",
                               timeout=15000)
    except Exception:                                       # noqa: BLE001 — la mesure se fait sans lui
        pass


def _panels_at_rest(page):
    """Attend que plus rien ne glisse (le volet, sa frontière, la zone centrale) : un délai fixe ne suffit
    pas sur une machine chargée, et le clic suivant manquait la frontière."""
    page.wait_for_timeout(60)
    page.wait_for_function("() => !document.getAnimations().some(a => a instanceof CSSTransition)")


def _pull_side(page, edge, by):
    """Tire la frontière d'un volet (`_SIDE_PANELS_JS`) de `by` px."""
    page.mouse.move(edge['x'], edge['y'])
    page.mouse.down()
    page.mouse.move(edge['x'] + by, edge['y'], steps=8)
    page.mouse.up()
    _panels_at_rest(page)


def _side_panel_gestures(page, verdict):
    """La largeur des VOLETS (décision de Fabien du 2026-12-23 : « ajustables à volonté ») : leur frontière
    se tire, la zone centrale suit, la disposition la garde ; un clic replie toujours, à sa BANDE qui le
    nomme (2026-12-24, B14), et rouvre à cette largeur ; tirée trop loin elle le réduit à sa bande, et la
    bande tirée le rouvre ; au clavier aussi ; « Par défaut » rend celle de la page. Le même geste pour
    les deux."""
    look = lambda: page.evaluate(_SIDE_PANELS_JS)                                            # noqa: E731
    first = look()
    verdict(not first['bar'], "la barre de défilement du centre n'est sous aucune frontière de volet")
    for side, was in first['panels'].items():
        way, name = (1 if side == 'left' else -1), f'{side}_panel'
        _pull_side(page, was, way * 80)
        wide = look()
        now = wide['panels'][side]
        joined = wide['centre'][0 if side == 'left' else 1]
        verdict(now['width'] == was['width'] + 80 and not now['shut'] and abs(joined - now['edge']) <= 1
                and wide['kept'].get(name) == {'width': now['width']},
                f"le volet {side} tiré de 80 px ({was['width']} → {now['width']} px, zone centrale au bord,"
                f" gardé {wide['kept'].get(name)})")
        page.mouse.click(now['x'], now['y'])
        _panels_at_rest(page)
        shut = look()
        now, view = shut['panels'][side], page.viewport_size['width']
        reach = shut['centre'][0] if side == 'left' else view - shut['centre'][1]
        verdict(now['shut'] and now['name'] and reach == now['band'] == 28,
                f"le volet {side} replié : sa bande, nommée, la zone centrale contre elle ({reach} px, {now})")
        page.mouse.click(now['x'], now['y'])
        _panels_at_rest(page)
        now = look()['panels'][side]
        verdict(not now['shut'] and now['width'] == was['width'] + 80,
                f"le volet {side} replié d'un clic puis rouvert à sa largeur ({now['width']} px)")
        page.focus(f'.wama-panel-edge[data-side="{side}"]')
        page.keyboard.press('ArrowRight' if side == 'left' else 'ArrowLeft')
        _panels_at_rest(page)                        # sa frontière glisse encore : la suite la viserait à côté
        now = look()['panels'][side]
        verdict(now['width'] == was['width'] + 96, f"… et au clavier, d'un pas ({now['width']} px)")
    side, way = 'right', -1
    if side in first['panels']:
        was = look()['panels'][side]
        _pull_side(page, was, -way * (was['width'] - 60))
        band = look()['panels'][side]
        _pull_side(page, band, way * 300)
        now = look()['panels'][side]
        verdict(band['shut'] and not now['shut'] and 300 <= now['width'] <= 330,
                f"le volet {side} tiré jusqu'à sa bande, et sa bande tirée le rouvre là où on la lâche"
                f" ({was['width']} → bande → {now['width']} px)")
    view = page.viewport_size['width']
    for side in first['panels']:                       # l'autre à sa largeur : le centre garde la sienne
        now = look()['panels'][side]
        _pull_side(page, now, view / 2 * (1 if side == 'left' else -1))
        most = look()
        _pull_side(page, most['panels'][side], (150 - most['panels'][side]['width']) * (1 if side == 'left' else -1))
        least = look()['panels'][side]['width']
        room = most['centre'][1] - most['centre'][0]
        verdict(now['width'] < most['panels'][side]['width'] <= view * 0.4 + 1 and room >= 359 and least == 200,
                f"le volet {side} borné : {most['panels'][side]['width']} px au plus, {room} px laissés au centre,"
                f" {least} px au moins")
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.evaluate(_AT_REST_JS)
    back = look()
    verdict({s: p['width'] for s, p in back['panels'].items()} == {s: p['width'] for s, p in first['panels'].items()}
            and not back['kept'], f"« Par défaut » rend aux volets la largeur de la page ({back['panels']})")


#: Les volets, l'en-tête, le pied et la zone centrale à l'écran, et ce qui s'y recouvre ; le bord où la
#: page dit chaque volet.
_SIDE_EDGES_JS = """() => {
    const box = sel => { const el = document.querySelector(sel), r = el && el.getBoundingClientRect();
                         return r && r.width && r.height ? [r.left, r.top, r.right, r.bottom].map(Math.round) : null; };
    const at = {left: box('#filemanager-sidebar'), right: box('#wama-right-panel'), header: box('nav.wama-header'),
                footer: box('body > footer'), centre: box('.wama-dock-frame')};
    const names = Object.keys(at).filter(k => at[k]);
    const over = names.flatMap((a, i) => names.slice(i + 1).filter(b => { const p = at[a], q = at[b];
        return p[0] < q[2] - 1 && q[0] < p[2] - 1 && p[1] < q[3] - 1 && q[1] < p[3] - 1; }).map(b => a + '/' + b));
    return {at, over, edges: {left: WamaPanels.edgeOf('left'), right: WamaPanels.edgeOf('right')},
            where: [...document.querySelectorAll('[data-wama-panel-where="right"]')].map(el => el.textContent), view: [innerWidth, innerHeight]}; }"""


#: Montre, puis retire, la première section que la page masque dans le volet en bande ; relève la rangée :
#: null si toutes se montrent.
_BAND_ROW_JS = """async () => {
    const lay = window.WamaLayout.page(), rest = () => new Promise(done => setTimeout(done, 500));
    const row = () => { const at = lay.places(); return Object.keys(at).filter(k => at[k].zone === 'panel')
        .sort((a, b) => at[a].x - at[b].x).map(k => [k, at[k].x, at[k].y, at[k].w]); };
    const full = r => r[0][1] === 0 && r.every((p, i) => p[2] === 0 && p[1] + p[3] === (r[i + 1] ? r[i + 1][1] : 48));
    const was = row(), shown = was.map(p => p[0]);
    const all = [...document.querySelectorAll('.wama-brick-parking .wama-brick-section')].map(s => s.dataset.slot);
    const id = all.find(k => !shown.includes(k) && document.querySelector(`.wama-brick-parking [data-slot="${k}"]`).hidden);
    if (!id) return null;
    lay.setShown(id, true); await rest();
    const on = row();
    lay.setShown(id, false); await rest();
    const off = row(), names = on.map(p => p[0]);
    return {id, was, on, back: off, one: on.length === was.length + 1, full: [full(was), full(on), full(off)],
            at_rank: names.filter(k => k !== id).join() === shown.join() && (id !== 'preview' || names[0] !== id)}; }"""


def _move_side(page, side, edge):
    """Glisse le volet `side`, par son titre, au bord `edge` de la page ; rend ce qu'elle montrait avant le
    lâcher (`_DROP_SHOWN_JS`)."""
    head = page.locator(f"#{'filemanager-sidebar' if side == 'left' else 'wama-right-panel'} [data-wama-panel-head]").bounding_box()
    f = page.evaluate(_FRAME_BOX_JS)
    to = {'left': (f['x'] + 12, f['y'] + f['h'] / 2), 'right': (f['x'] + f['w'] - 12, f['y'] + f['h'] / 2),
          'top': (f['x'] + f['w'] / 2, f['y'] + 12), 'bottom': (f['x'] + f['w'] / 2, f['y'] + f['h'] - 12)}[edge]
    page.mouse.move(head['x'] + 60, head['y'] + head['height'] / 2)
    page.mouse.down()
    page.mouse.move(*to, steps=10)
    page.wait_for_timeout(120)
    shown = page.evaluate(_DROP_SHOWN_JS)
    page.mouse.up()
    _panels_at_rest(page)
    page.evaluate(_AT_REST_JS)
    return shown


def _side_edge_gestures(page, verdict):
    """Un VOLET s'épingle à tout bord (2026-12-24, `WAMA_VOLETS §3-ter`, marche 4.3) : tiré par son titre en
    bas, il devient une bande ; ses sections se rangent côte à côte et se retaillent comme au centre, qui
    reprend la largeur laissée ; sa hauteur se règle, un clic le replie à une bande qui le nomme ;
    l'autre volet tiré au même bord s'y range contre lui (2026-12-25) ; le menu de l'épingle le mène à chaque bord, où
    rien ne se recouvre ; rechargée, la page s'ouvre ainsi ; « Par défaut » la rend."""
    look = lambda: page.evaluate(_SIDE_EDGES_JS)                                            # noqa: E731
    lay = lambda: page.evaluate(_PAGE_LAYOUT_JS)                                            # noqa: E731
    kept = lambda: page.evaluate(_SIDE_PANELS_JS)['kept']                                   # noqa: E731
    first, was, sections = look(), lay(), page.evaluate(_EXPLORER_JS)['sections']
    if not (first['at']['right'] and first['at']['left']):
        verdict(True, 'page sans volet droit : rien à déplacer')
        return
    shown = _move_side(page, 'right', 'bottom')
    now, bricks = look(), lay()
    at, view = now['at'], now['view']
    # Celles que la page montre : une rangée ; celles qu'elle masque attendent dessous, à leur rang.
    apart = page.evaluate("() => { const p = window.WamaLayout.page().places();"
                          " return Object.values(p).filter(a => a.zone === 'panel').every(a => a.y === 0); }")
    verdict(shown['zone'] == 'bottom' and 'en bas' in shown['chip'] and now['edges']['right'] == 'bottom'
            and at['right'][3] == at['footer'][1] and at['right'][1] >= at['centre'][3] - 1
            and at['centre'][2] == at['right'][2] == view[0] and not now['over']
            and set(now['where']) <= {'volet du bas'},                  # la card d'entrée le dit
            f"le volet droit tiré en bas (« {shown['chip']} ») : une bande sur le pied, le centre reprend sa largeur"
            f" ({at}, recouvrements {now['over']}, dit {now['where']})")
    verdict(bricks['bricks'] == was['bricks'] and bricks['panel'] == was['panel'] and not bricks['over']
            and apart and kept() == {'right_panel': {'edge': 'bottom'}},
            f"ses sections côte à côte, dans leur ordre, aucune perdue ({was['said']['panel']} → {bricks['said']['panel']}"
            f"{', recouvrements ' + str(bricks['over']) if bricks['over'] else ''}, gardé {kept()})")
    if len(bricks['panel']) > 1:
        a, b = bricks['panel'][:2]
        spans = """ids => ids.map(id => { const p = window.WamaLayout.page().places()[id]; return [p.x, p.x + p.w]; })"""
        before = page.evaluate(spans, [a, b])
        box = page.evaluate("id => { const r = window.WamaLayout.page().elementOf(id).getBoundingClientRect();"
                            " return [r.right, r.top + Math.min(r.height / 2, 60)]; }", a)
        page.mouse.move(box[0] - 4, box[1])
        page.mouse.down()
        page.mouse.move(box[0] - 120, box[1], steps=8)
        page.mouse.up()
        page.evaluate(_AT_REST_JS)
        after = page.evaluate(spans, [a, b])
        joined = before[0][1] == before[1][0]
        verdict(after[0][1] < before[0][1] and (not joined or after[0][1] == after[1][0]) and not lay()['over'],
                f"« {a} » se retaille en largeur dans la bande, « {b} » suit, comme au centre ({before} → {after})")
    # Une section que la page masque (l'aperçu, les infos) prend sa part de la rangée en se montrant, à son
    # rang, et la rend en repartant : la bande est pleine dans les deux cas.
    rowed = page.evaluate(_BAND_ROW_JS)
    verdict(rowed is None or (rowed['one'] and rowed['full'] == [True, True, True] and rowed['at_rank']
                              and rowed['back'] == rowed['was']),
            f"une section qui se montre prend sa part de la bande, à son rang, puis la rend ({rowed})")
    pill = page.evaluate(_SIDE_PANELS_JS)['panels']['right']
    page.mouse.move(pill['x'], pill['y'])
    page.mouse.down()
    page.mouse.move(pill['x'], pill['y'] - 60, steps=6)
    page.mouse.up()
    _panels_at_rest(page)
    tall = look()['at']['right']
    height = at['right'][3] - at['right'][1]
    verdict(tall[3] - tall[1] == height + 60 and kept().get('right_panel') == {'edge': 'bottom', 'height': height + 60},
            f"sa frontière tirée règle sa hauteur ({height} → {tall[3] - tall[1]} px, gardé {kept()})")
    pill = page.evaluate(_SIDE_PANELS_JS)['panels']['right']
    page.mouse.click(pill['x'], pill['y'])
    _panels_at_rest(page)
    shut, box = look(), page.locator('.wama-panel-edge[data-side="right"]').bounding_box()
    page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    _panels_at_rest(page)
    again = look()['at']['right']
    verdict(round(box['height']) == 28 and shut['at']['centre'][3] == view[1] - (view[1] - at['footer'][1]) - 28
            and again == tall, f"replié d'un clic à sa bande, couchée, puis rouvert ({box['height']} px → {again})")
    shown = _move_side(page, 'left', 'bottom')
    now = look()
    verdict('à côté de' in shown['chip'] and now['edges'] == {'left': 'bottom', 'right': 'bottom'} and not now['over']
            and now['at']['left'][3] == now['at']['right'][1] and now['at']['centre'][3] <= now['at']['left'][1] + 1,
            f"l'autre volet tiré au même bord : contre lui, du côté du centre (« {shown['chip']} » → {now['at']}, {now['over']})")
    seen = {}
    for side, target in (('left', 'top'), ('right', 'top'), ('left', 'right'), ('right', 'right'), ('right', 'bottom')):
        page.locator(f"#{'filemanager-sidebar' if side == 'left' else 'wama-right-panel'} .wama-panel-pin").click()
        page.locator('.wama-card-menu button.wama-cm-item').filter(
            has_text={'left': 'gauche', 'right': 'droite', 'top': 'haut', 'bottom': 'bas'}[target]).first.click()
        _panels_at_rest(page)
        page.evaluate(_AT_REST_JS)
        now, held = look(), lay()
        # De retour à son bord, le volet droit retrouve l'ordre de sa colonne, sections masquées comprises.
        whole = held['said']['panel'] == was['said']['panel'] if target == 'right' and side == 'right' else held['bricks'] == was['bricks']
        seen[f'{side}→{target}'] = [now['edges'][side] == target, now['over'], held['over'], whole]
        if (side, target) == ('left', 'top'):
            band = held['said']['left'], held['left'], page.evaluate(_EXPLORER_JS)
        elif (side, target) == ('left', 'right'):
            column = held['said']['left']
    verdict(all(s == [True, [], [], True] for s in seen.values()),
            f"par le menu de son épingle, chaque bord : rien ne se recouvre, aucune brique perdue ({seen})")
    verdict(band[0] == 'columns' + was['said']['left'].removeprefix('rows') and band[2]['sections'] == sections      # une section vide le reste
            and not band[2]['inner'] and column == was['said']['left'],
            f"l'explorateur en haut : ses sections côte à côte ({band[0]}, {sections} → {band[2]}), de retour en colonne ({column})")
    _saved(page)
    was_edges, was_said = look(), lay()['said']['panel']
    page.reload(wait_until='domcontentloaded', timeout=45000)
    early = page.evaluate("() => ['left', 'right'].map(s => document.body.getAttribute('data-' + s + '-edge'))")
    page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
    page.evaluate(_SECTIONS_SETTLED_JS)
    _avatar_here(page)
    page.evaluate(_AT_REST_JS)
    now, there = look(), lay()
    said = there['said']['panel']
    # Une section SEULE à l'écran (le journal, sans card choisie) fait toute la bande : rien n'est côte à côte, la
    # disposition dite est la même avant et après.
    alone = len([k for k in there['panel'] if k in there['hand']]) == 1 and was_said == said
    # La bande, dans son ordre. Une section que la page ne montre que d'un côté (« Infos », le décompte de la
    # file, selon ce que le compte y a) n'en dit rien.
    rows = [text.partition('columns(')[2].partition(')')[0].split(',') for text in (was_said, said)]
    both = [[k for k in row if k in rows[0] and k in rows[1]] for row in rows]
    verdict(early == [was_edges['edges']['left'], was_edges['edges']['right']] and now['at']['right'] == was_edges['at']['right']
            and now['at']['left'] == was_edges['at']['left'] and both[0] == both[1] and (any(both[0]) or alone) and not now['over'],
            f"rechargée, la page s'ouvre avec ses volets à leur bord ({early}, {now['at']['left']}, {now['at']['right']},"
            f" {was_said} → {said})")
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.evaluate(_AT_REST_JS)
    _panels_at_rest(page)
    now, back = look(), lay()
    verdict(now['at'] == first['at'] and back['said'] == was['said'] and not kept(),
            f"« Par défaut » rend les volets à leur bord ({now['at']}, {back['said']})")


#: Les deux volets l'un par rapport à l'autre : leur nom, la place de chacun, leurs onglets et celui qu'on voit, ce
#: que touche le milieu de chacun, celui qui est dans une autre fenêtre, les entrées de l'agencement gardé.
_SIDE_PAIR_JS = """() => {
    const ids = {left: 'filemanager-sidebar', right: 'wama-right-panel'}, out = {name: {}, tabs: {}, open: {}, seen: {}, border: {}};
    for (const [side, id] of Object.entries(ids)) {
        const el = document.getElementById(id), head = el && el.querySelector('[data-wama-panel-head]'), bar = head && head.querySelector('.wama-side-tabs');
        if (!head) continue;
        out.name[side] = head.querySelector('h5').textContent.trim();
        out.tabs[side] = [...bar.children].map(t => t.dataset.sideTab);
        out.open[side] = (bar.querySelector('.is-active') || {dataset: {}}).dataset.sideTab || '';
        const r = el.getBoundingClientRect(), hit = el.ownerDocument === document
            && document.elementFromPoint((r.left + r.right) / 2, Math.min(r.bottom, innerHeight) - 30);
        out.seen[side] = !!(hit && el.contains(hit) && !hit.closest('.wama-side-region'));
        const edge = document.querySelector('.wama-panel-edge[data-side="' + side + '"]');
        out.border[side] = !!edge && !edge.hidden && edge.offsetWidth > 0;
    }
    const kept = window.WamaLayout.page().kept().layout;
    return Object.assign(out, {away: window.WamaLayout.page().describe().away, docked: kept.docked, sides: kept.side_panels}); }"""


def _side_places_gestures(page, verdict):
    """Les VOLETS se placent comme les autres briques (2026-12-25, GO de Fabien : ils « doivent avoir les
    comportements des briques UI ») : au même bord, l'un contre l'autre, dans l'ordre que dit la moitié visée ;
    chacun sa frontière, repliée ou tirée sans toucher l'autre ; en onglet l'un de l'autre, dans les deux sens, où
    un clic, un glisser qui s'attarde et le menu mènent ; dans une autre fenêtre, d'où il revient à sa place ;
    rechargée, la page s'ouvre ainsi avant même que ses scripts tournent. Il se replie, il ne se retire pas."""
    look, pair = (lambda: page.evaluate(_SIDE_EDGES_JS)), (lambda: page.evaluate(_SIDE_PAIR_JS))
    lay = lambda: page.evaluate(_PAGE_LAYOUT_JS)                                            # noqa: E731
    L, R, IDS = 'left_panel', 'right_panel', {'left': 'filemanager-sidebar', 'right': 'wama-right-panel'}
    first, was = look(), lay()
    if not (first['at']['right'] and first['at']['left']):
        return
    name, home = pair()['name'], pair()['docked']

    def settle():
        _panels_at_rest(page)
        page.evaluate(_AT_REST_JS)
        return look(), pair()

    def drag(side, to, grip=None):
        """Le volet `side` tiré par son titre (ou par `grip`) jusqu'au point `to` ; ce que dit la pastille."""
        head = page.locator(grip or f'#{IDS[side]} [data-wama-panel-head]').first.bounding_box()
        page.mouse.move(head['x'] + min(head['width'] / 2, 60), head['y'] + head['height'] / 2)
        page.mouse.down()
        page.mouse.move(*to, steps=10)
        page.wait_for_timeout(120)
        shown = page.evaluate(_DROP_SHOWN_JS)
        page.mouse.up()
        return shown, *settle()

    def menu(side, text):
        page.locator(f'#{IDS[side]} .wama-panel-pin').click()
        return page.locator('.wama-card-menu button.wama-cm-item').filter(has_text=text).first

    on_title = lambda side: (lambda b: (b['x'] + b['width'] / 2, b['y'] + b['height'] / 2))(  # noqa: E731
        page.locator(f'#{IDS[side]} [data-wama-panel-head] h5').bounding_box())

    # ── CÔTE À CÔTE : la moitié de l'autre volet qui est du côté du centre, puis l'autre moitié.
    box = first['at']['left']
    shown, now, two = drag('right', (box[2] - 30, (box[1] + box[3]) / 2))
    a, b = now['at']['left'], now['at']['right']
    verdict(f"À côté de « {name['left']} »" in shown['chip'] and now['edges'] == {'left': 'left', 'right': 'left'} and not now['over']
            and a[0] == 0 and b[0] == a[2] and now['at']['centre'][0] == b[2] and now['at']['centre'][2] == now['view'][0]
            and two['border'] == {'left': True, 'right': True} and lay()['bricks'] == was['bricks'],
            f"le volet droit lâché sur la moitié intérieure du gauche se range contre lui (« {shown['chip']} » → {now['at']}, {two})")
    pill = page.evaluate(_SIDE_PANELS_JS)['panels']['left']
    page.mouse.move(pill['x'], pill['y'])
    page.mouse.down()
    page.mouse.move(pill['x'] + 50, pill['y'], steps=6)
    page.mouse.up()
    wide = settle()[0]['at']
    pill = page.evaluate(_SIDE_PANELS_JS)['panels']['left']
    page.mouse.click(pill['x'], pill['y'])
    shut = settle()[0]
    pill = page.evaluate(_SIDE_PANELS_JS)['panels']['left']
    page.mouse.click(pill['x'], pill['y'])
    again = settle()[0]['at']
    verdict(wide['left'][2] == a[2] + 50 and wide['right'][2] - wide['right'][0] == b[2] - b[0] == shut['at']['right'][2] - shut['at']['right'][0]
            and wide['right'][0] == wide['left'][2] and shut['at']['right'][0] < 60 and shut['at']['centre'][0] == shut['at']['right'][2]
            and again == wide, f"la frontière de l'un ne touche pas l'autre, qui glisse avec lui ({wide} → {shut['at']} → {again})")
    shown, now, two = drag('left', (wide['right'][2] - 30, (box[1] + box[3]) / 2))
    a, b = now['at']['left'], now['at']['right']
    verdict(f"À côté de « {name['right']} »" in shown['chip'] and b[0] == 0 and a[0] == b[2] and not now['over'] and two['sides'][L].get('inner'),
            f"l'autre moitié les met dans l'autre ordre (« {shown['chip']} » → {now['at']}, {two['sides']})")
    shown, now, two = drag('left', (30, (box[1] + box[3]) / 2))
    a, b = now['at']['left'], now['at']['right']
    verdict(f"À côté de « {name['right']} »" in shown['chip'] and a[0] == 0 and b[0] == a[2] and not now['over'],
            f"la moitié du côté de la fenêtre le met avant (« {shown['chip']} » → {now['at']}, {two['sides']})")
    drag('left', (b[2] - 30, (box[1] + box[3]) / 2))
    page.locator(f'#{IDS["left"]} .wama-panel-pin').click()
    entries = page.evaluate("() => [...document.querySelectorAll('.wama-card-menu button.wama-cm-item')].map(b => [b.textContent.trim(), b.disabled])")
    page.keyboard.press('Escape')
    verdict(len(entries) == 7 and [text for text, off in entries if off] == ['À gauche — une colonne fixe']
            and entries[-1][0] == f"Avant « {name['right']} »" and not any('dans la page' in text.lower() for text, _ in entries),
            f"le menu de son épingle : quatre bords, l'autre volet, une autre fenêtre, avant lui ({entries})")
    turned = []
    for text in ('Avant «', 'Après «'):              # au clavier : le bouton, l'entrée
        page.locator(f'#{IDS["left"]} .wama-panel-pin').press('Enter')
        page.locator('.wama-card-menu button.wama-cm-item').filter(has_text=text).press('Enter')
        at = settle()[0]['at']
        turned.append(at['left'][0] < at['right'][0])
    verdict(turned == [True, False], f"au clavier, le menu les inverse, puis les remet ({turned})")

    def reopened(what):
        """Rechargée, la page est ainsi avant ses scripts, puis après."""
        _saved(page)
        before = look()['at'], pair()
        page.reload(wait_until='commit', timeout=45000)
        page.wait_for_selector('#wama-right-panel', state='attached', timeout=45000)
        page.wait_for_function("() => document.readyState !== 'loading'", timeout=45000)
        early = page.evaluate("() => ['left', 'right'].map(s => document.body.getAttribute('data-' + s + '-edge')"
                              " + '/' + (document.body.getAttribute('data-' + s + '-tab') || '')).concat(document.body.dataset.panelsInner || '')")
        page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
        page.evaluate(_SECTIONS_SETTLED_JS)
        _avatar_here(page)
        # Une pièce qui arrive tard (la palette) rend son onglet après la page : on l'attend, lue ensuite telle quelle.
        page.evaluate("""async count => { const until = performance.now() + 8000;
            while (document.querySelectorAll('.wama-side-tabs [data-side-tab]').length < count && performance.now() < until) await new Promise(r => setTimeout(r, 60)); }""",
                      sum(len(tabs) for tabs in before[1]['tabs'].values()))
        now, two = settle()
        same = [now['at'][k] == before[0][k] for k in ('left', 'right', 'centre')], two['open'] == before[1]['open'], two['docked'] == before[1]['docked']
        verdict(all(same[0]) and all(same[1:]), f"rechargée, {what} ({early}, {same}, {now['at']})")
        return early

    early = reopened('les deux volets côte à côte')
    verdict(early == ['left/', 'left/', 'left'], f"dits avant la première image ({early})")

    # ── EN ONGLET de l'autre, dans les deux sens.
    shown, now, two = drag('left', on_title('right'))
    inside = now['at']['left'], now['at']['right']
    verdict(f"Superposer à « {name['right']} »" in shown['chip'] and shown['line'] and two['tabs']['right'][:2] == [R, L] and two['open']['right'] == L
            and two['seen'] == {'left': True, 'right': False} and inside[0][0] == inside[1][0] and inside[0][2] == inside[1][2]
            and inside[0][3] == inside[1][3] and now['at']['centre'][0] == inside[1][2] and two['border'] == {'left': False, 'right': True},
            f"le volet gauche lâché sur le titre du droit en devient un onglet, ouvert, à sa place (« {shown['chip']} » → {now['at']}, {two})")
    tab = lambda key: f'#{IDS["right"]} [data-side-tab="{key}"]'                              # noqa: E731
    page.click(tab(R))
    back = settle()[1]
    page.click(tab(L))
    on = settle()[1]
    pill = page.evaluate(_SIDE_PANELS_JS)['panels']['right']
    page.mouse.click(pill['x'], pill['y'])
    shut = settle()[0]
    page.evaluate("() => WamaPanels.setCollapsed('left', false)")           # ce que fait un bouton qui ouvre l'explorateur
    here = settle()[1]
    verdict([s['open']['right'] for s in (back, on, here)] == [R, L, L] and back['seen'] == {'left': False, 'right': True}
            and shut['at']['centre'][0] < 60 and here['seen']['left'],
            f"un clic passe de l'un à l'autre ; repliés ensemble, ce qui ouvre l'un le montre ({back['seen']}, {on['seen']}, {shut['at']['centre']}, {here['seen']})")
    early = reopened("l'un est l'onglet de l'autre")
    verdict(early == ['left/front', 'left/', ''], f"dit avant la première image ({early})")
    # Ce qui MONTRE le volet couvert (l'assistant à qui l'on confie un fichier) passe devant l'onglet.
    page.evaluate("() => WamaPanels.reveal('right')")
    ahead = settle()[1]['seen']
    page.evaluate("() => WamaPanels.reveal('left')")
    behind = settle()[1]['seen']
    verdict(ahead == {'left': False, 'right': True} and behind == {'left': True, 'right': False},
            f"montrer un volet le met devant l'autre onglet ({ahead}, {behind})")
    # Entre une colonne (768 px) et le contexte large (992 px), chacun est à son bord : aucun ne couvre l'autre.
    view, narrow = page.viewport_size, []
    page.set_viewport_size({'width': 900, 'height': view['height']})
    for side in ('right', 'left'):
        page.evaluate("side => WamaPanels.setCollapsed(side, false)", side)
        settle()
        narrow.append(page.evaluate("""side => { const el = WamaPanels.panelOf(side), body = el.querySelector('.wama-brick-section, [data-wama-brick]');
            return [document.body.getAttribute('data-' + side + '-edge'), el.classList.contains('is-covered'), !!body && getComputedStyle(body).visibility]; }""", side))
    # Le menu d'une brique n'y offre que le volet qui porte : logé chez l'autre, il enverrait la brique chez son hôte.
    pinned = page.locator('.grid-stack-item[data-panel] .wama-brick-dock:visible').first
    if pinned.count():
        pinned.click()
        offers = page.evaluate("() => [...document.querySelectorAll('.wama-card-menu button.wama-cm-item')].map(b => b.textContent.trim()).filter(t => t.startsWith('En onglet du volet'))")
        page.keyboard.press('Escape')
        verdict(offers == ['En onglet du volet droit'], f"à 900 px, l'épingle d'une brique n'offre que le volet qui porte l'autre ({offers})")
    page.set_viewport_size(view)
    wide = settle()[1]
    verdict(narrow == [['right', False, 'visible'], ['left', False, 'visible']] and wide['open']['right'] == L and wide['seen'] == behind,
            f"à 900 px, chaque volet s'ouvre à son bord avec ce qu'il porte ; au large, l'onglet revient ({narrow}, {wide})")
    f = page.evaluate(_FRAME_BOX_JS)
    shown, now, two = drag('left', (f['x'] + f['w'] - 12, f['y'] + f['h'] / 2), grip=tab(L))
    verdict('droite' in shown['chip'] and now['edges'] == {'left': 'right', 'right': 'left'} and L not in two['tabs']['right'] and not now['over']
            and lay()['bricks'] == was['bricks'], f"tiré par son onglet, il en sort et s'épingle à un bord (« {shown['chip']} » → {now['at']}, {two['docked']})")
    menu('right', 'En onglet du volet gauche').click()
    now, two = settle()
    verdict(R in two['tabs']['left'] and two['open']['left'] == R and two['seen'] == {'left': False, 'right': True},
            f"et l'autre, par le menu : le volet droit en onglet du gauche ({two})")

    # Une brique de la page qui s'ATTARDE sur l'onglet du volet couvert l'ouvre, et se pose dans ses sections ;
    # couvert, il n'offre rien : ses titres sont dessous. (Une section du volet qui couvre, elle, se cacherait.)
    own = f'#{IDS["left"]} [data-side-tab="{L}"]'
    a = page.evaluate("() => { const p = window.WamaLayout.page().places(); return Object.keys(p).find(k => p[k].zone === 'grid') || ''; }")
    if a:                                                # une page sans brique au centre n'a rien à y mener
        below = page.evaluate(_AIM_JS, ['my_files', 'title'])
        page.mouse.move(*page.evaluate(_AIM_JS, [a, 'hold']))
        page.mouse.down()
        page.mouse.move(*below, steps=10)
        page.wait_for_timeout(120)
        hidden = page.evaluate(_DROP_SHOWN_JS)['chip']
        b = page.locator(own).bounding_box()
        page.mouse.move(b['x'] + b['width'] / 2, b['y'] + b['height'] / 2, steps=8)
        page.wait_for_timeout(900)
        opened_tab = pair()['open']['left']
        page.mouse.move(*page.evaluate(_AIM_JS, ['my_files', 'title']), steps=6)
        page.wait_for_timeout(120)
        shown = page.evaluate(_DROP_SHOWN_JS)
        page.mouse.up()
        settle()
        held = page.evaluate('() => window.WamaLayout.show(window.WamaLayout.page().describe().zones.left)')
        verdict('Temporaires' not in hidden and opened_tab == L and 'Superposer à « Temporaires »' in shown['chip']
                and re.search(rf'tabs\((?:my_files,{a}|{a},my_files)\)', held) and lay()['bricks'] == was['bricks'],
                f"« {a} » attardée sur l'onglet du volet couvert l'ouvre et s'y pose (« {hidden} », {opened_tab}, « {shown['chip']} », {held})")
        page.click(f'#{IDS["left"]} [data-side-tab="{R}"]')

    # ── Dans une AUTRE FENÊTRE, puis de retour.
    out = menu('left', 'Dans une autre fenêtre')
    with page.expect_popup(timeout=10000) as opened:
        out.click()
    window = opened.value
    window.wait_for_function("() => document.body && getComputedStyle(document.body).marginTop === '0px'", timeout=30000)   # ses feuilles
    now, two = settle()
    held = window.evaluate("() => { const e = document.getElementById('filemanager-sidebar'), r = e && e.getBoundingClientRect(), b = document.querySelector('.wama-window-bar');"
                           " return r && [Math.round(r.left), Math.round(r.top - b.offsetHeight), Math.round(r.width - innerWidth), Math.round(r.bottom - innerHeight)]; }")
    verdict(held == [0, 0, 0, 0] and now['at']['left'] is None and L in two['away'] and two['seen']['right'] and not now['over']
            and now['at']['centre'][0] == 0 and now['at']['right'][0] >= now['at']['centre'][2] - 1,
            f"le volet qui portait l'autre part dans sa fenêtre et la remplit ; l'autre reste, la page reprend la place ({held}, {now['at']}, {two['away']})")
    window.click('.wama-window-bar button')
    page.wait_for_function("() => !window.WamaLayout.page().describe().away.length", timeout=10000)
    now, two = settle()
    verdict(two['open']['left'] == R and now['edges']['left'] == 'right' and two['seen'] == {'left': False, 'right': True} and lay()['bricks'] == was['bricks'],
            f"« Remettre dans la page » : il reprend son bord et son onglet ({now['at']}, {two})")
    # L'explorateur emmène ses onglets dans l'autre volet, et en ressort sans eux : « Par défaut » les lui rend.
    for side, text in (('right', 'À droite'), ('left', 'En onglet du volet droit'), ('left', 'À gauche')):
        menu(side, text).click()
        settle()
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    now, two = settle()
    verdict(now['at'] == first['at'] and lay()['said'] == was['said'] and not two['sides'] and two['docked'] == home,
            f"« Par défaut » les rend chacun à son bord ({now['at']}, {two['docked']})")


#: L'explorateur en briques : chaque section dans la sienne, visible ou non, le volet seul à défiler, et aucun
#: onglet du volet devant lui.
_EXPLORER_JS = """() => {
    const bar = document.getElementById('filemanager-sidebar'), pieces = [...bar.querySelectorAll('[data-wama-brick]')].filter(e => e.offsetHeight);
    const brick = el => { const s = el.closest('.wama-brick-section'); return s && s.dataset.slot; };
    const scrolls = [...bar.querySelectorAll('.wama-brick-body')].filter(e => e.offsetHeight
        && e.scrollHeight > e.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(e).overflowY));
    return {marked: [...document.querySelectorAll('#filemanager-sidebar [data-wama-brick]')].map(e => [e.dataset.wamaBrick, brick(e)]),
            sections: Object.fromEntries([...document.querySelectorAll('[data-fm-section]')].map(e =>
                [e.dataset.fmSection, [brick(e), !!e.offsetHeight, e.querySelectorAll('.jstree-node').length]])),
            inner: scrolls.length,
            covered: pieces.some(e => getComputedStyle(e).visibility === 'hidden')}; }"""


#: Les TRAITS entre les zones de l'explorateur, de haut en bas : [panneau, le cadre au-dessus de lui, combien
#: au milieu d'une de ses briques, les filles qu'un trait sépare de la précédente].
_EXPLORER_LINES_JS = """() => {
    const line = el => { const c = getComputedStyle(el); return !!el.offsetHeight && parseFloat(c.borderTopWidth) > 0
        && !/^transparent$|, 0\\)$/.test(c.borderTopColor); };
    return [...document.querySelectorAll('#filemanager-sidebar .grid-stack > .grid-stack-item')].filter(e => e.offsetHeight)
        .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
        .map(e => [e.dataset.panel, line(e.querySelector('.grid-stack-item-content')),
                   [...e.querySelectorAll('[data-fm-section] li[id^="section_"], .wama-binders')].filter(line).length,
                   [...e.querySelectorAll('.wama-brick-nest > .wama-brick-section')].filter(s => s.offsetHeight).map(line)]); }"""


def _explorer_gestures(page, verdict):
    """L'EXPLORATEUR reste l'explorateur une fois en briques (2026-12-24, `WAMA_VOLETS §3-ter`, 4.4) : chaque
    pièce est dans la brique qu'elle nomme, le volet seul défile, il est l'onglet ouvert au départ ; un
    dossier s'ouvre et la brique suit ; le clic droit ouvre le menu de l'élément ; la recherche retire ce qui n'a rien, puis rend tout à sa place."""
    look, lay = (lambda js=js: page.evaluate(js) for js in (_EXPLORER_JS, _PAGE_LAYOUT_JS))
    first, was = look(), lay()
    verdict(first['marked'] and all(kind == brick for kind, brick in first['marked'])
            and all(brick for brick, _seen, _n in first['sections'].values()) and not first['inner'] and not first['covered'],
            f"l'explorateur en briques : chaque pièce dans la sienne, le volet seul défile, devant la palette ({first})")
    tall = lambda: page.evaluate("() => window.WamaLayout.page().elementOf('app_files').offsetHeight")   # noqa: E731
    apps, before = page.locator('[data-fm-section="section_apps"] .jstree-node.jstree-closed > .jstree-ocl'), tall()
    apps.first.click()
    page.wait_for_timeout(1500)
    page.evaluate(_AT_REST_JS)
    opened, now = tall(), lay()
    verdict(opened > before and not now['over'] and not look()['inner'],
            f"un dossier ouvert : sa brique suit ({before} → {opened} px), rien ne se recouvre ({now['over']})")
    page.locator('[data-fm-section="section_user"] .jstree-anchor').first.click(button='right')   # le dossier temporaire
    menu = page.locator('.wama-card-menu .wama-cm-item')
    menu.first.wait_for(state='visible', timeout=5000)
    offered = menu.count()
    page.keyboard.press('Escape')
    verdict(offered, f"le clic droit y ouvre le menu de l'élément ({offered} gestes)")
    page.fill('#filemanager-tree-filter', 'Temporaires')
    page.wait_for_timeout(1200)
    page.evaluate(_AT_REST_JS)
    empty, gone = look()['sections'], lay()['left']
    page.fill('#filemanager-tree-filter', '')
    page.wait_for_timeout(1200)
    page.evaluate(_AT_REST_JS)
    back = lay()
    verdict(empty['section_user'][1] and not empty['section_apps'][1] and 'app_files' not in gone and back['left'] == was['left']
            and not back['over'], f"la recherche retire les sections sans résultat, l'effacer les rend à leur place ({gone} → {back['left']})")
    page.click('#wamaLayoutToggle')                  # cadenas refermé : ses zones se lisent encore
    page.evaluate(_AT_REST_JS)
    lines = page.evaluate(_EXPLORER_LINES_JS)
    page.click('#wamaLayoutToggle')
    page.evaluate(_AT_REST_JS)
    verdict(len(lines) > 1 and all(above and not inside and all(daughters) for _kind, above, inside, daughters in lines)
            and any(len(daughters) > 1 for *_, daughters in lines),
            f"cadenas fermé, un cadre sépare chaque zone de l'explorateur, un trait chaque fille d'une même mère, aucun au milieu d'une zone ({lines})")
    _mother_block_gestures(page, verdict)


def _mother_block_gestures(page, verdict):
    """Une brique MÈRE du volet gauche, en briques (2026-12-28, « Mes fichiers ») : son titre la tire d'un bloc, son nom à
    l'étiquette ; une fille en sort seule, la mère reste ; « Disposition par défaut » la reforme à sa place (son repli :
    `_mother_gesture`)."""
    from wama.common.surfaces import BRICKS, EXPLORER_BRICK, FILES_BRICK
    left = lambda: page.evaluate("() => { const L = window.WamaLayout; return L.show(L.page().describe().zones.left); }")  # noqa: E731
    daughters, name = BRICKS[FILES_BRICK].contains, BRICKS[FILES_BRICK].name
    other = next(key for key in BRICKS[EXPLORER_BRICK].contains if key != FILES_BRICK)
    block, bar = f"nest(rows({','.join(daughters)}))", f'.wama-nest-title[data-nest-name="{FILES_BRICK}"]'
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.evaluate(_AT_REST_JS)
    home = left()
    verdict(block in home, f"« Disposition par défaut » : « {name} » tient ses filles ({home})")
    shown = _page_drag(page, daughters[0], other, 'before', hold=bar)
    moved = left()
    verdict(block in moved and moved.index(block) < moved.index(other) and home.index(other) < home.index(block),
            f"tirée par son titre, « {name} » passe d'un bloc au-dessus de « {other} » (« {shown['chip']} », {home} → {moved})")
    tall = lambda: page.evaluate("""ids => ids.map(id =>  // noqa: E731
        document.querySelector(`.wama-brick-section[data-slot="${id}"]`).offsetHeight)""", list(daughters))
    out = daughters[2]
    page.evaluate('id => window.WamaLayout.page().unnest(id)', out)
    page.evaluate(_AT_REST_JS)
    alone = left()
    rest = [key for key in daughters if key != out]
    verdict(f"nest(rows({','.join(rest)}))" in alone and out in alone and page.locator(bar).is_visible(),
            f"« {out} » en sort seule, « {name} » garde les autres sous son titre ({alone})")
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.evaluate(_AT_REST_JS)
    verdict(left() == home and min(tall()) > 10, f"« Disposition par défaut » la reforme à sa place ({left()}, {tall()})")
    _group_name_gestures(page, verdict, daughters, name, other, bar, left)
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.evaluate(_AT_REST_JS)
    verdict(left() == home, f"… et le nom d'un groupe s'en va avec elle ({left()})")


#: Les titres de groupe à l'écran : leur texte, s'il est au-dessus de TOUTES ses briques, et leur largeur sur celle du volet.
_GROUP_TITLES_JS = """() => [...document.querySelectorAll('.wama-nest-title')].filter(e => e.offsetHeight).map(bar => {
    const r = bar.getBoundingClientRect(), ids = JSON.parse(bar.dataset.nestIds);
    const below = ids.map(id => window.WamaLayout.page().elementOf(id)).filter(e => e.offsetHeight).map(e => e.getBoundingClientRect());
    return {name: bar.title, above: below.every(b => b.top >= r.bottom - 1 && b.left >= r.left - 1 && b.right <= r.right + 1), ids}; })"""


def _group_name_gestures(page, verdict, daughters, name, other, bar, left):
    """Une imbrication faite À LA MAIN (2026-12-29, Fabien : elle « juxtapose les briques […] mais n'a pas créé de
    brique mère portant un onglet de nom ») : les filles d'une brique mère rassemblées à la souris la refont, titre
    compris ; un autre groupe reçoit le sien par « Nommer ce groupe », le garde au serveur, le change, le perd."""
    def settle():
        page.evaluate(_AT_REST_JS)
        return page.evaluate(_GROUP_TITLES_JS)

    def answer(text):
        page.locator('.modal.show input[type="text"]').fill(text)
        page.click('.modal.show [data-confirm-ok]')
        page.wait_for_function("() => !document.querySelector('.modal.show')", timeout=5000)
        return settle()
    first, *others = daughters
    for one in daughters:
        page.evaluate("id => { const p = window.WamaLayout.page(); while (p.unnest(id)); }", one)
    alone = settle()
    for one in others:                                            # la dernière posée se range juste sous la première
        _page_drag(page, one, first, 'inside')
    titles = settle()
    mother = [t for t in titles if set(t['ids']) == set(daughters)]
    verdict(not alone and len(mother) == 1 and mother[0]['name'] == name and mother[0]['above'] and page.locator(bar).is_visible(),
            f"ses filles rassemblées à la main refont « {name} », son titre au-dessus d'elles ({alone} → {titles}, {left()})")
    page.evaluate("id => window.WamaLayout.page().unnest(id)", first)
    settle()
    _page_drag(page, first, other, 'right')                       # côte à côte
    bare = settle()
    tool = page.locator('.wama-brick-section .wama-nest-rename')
    offered = tool.count()
    tool.first.click()
    titles = answer('  Mon   coin ')
    pair = {first, other}
    mine = [t for t in titles if set(t['ids']) == pair]
    verdict(offered >= 1 and not [t for t in bare if set(t['ids']) == pair] and len(mine) == 1 and mine[0]['name'] == 'Mon coin' and mine[0]['above'],
            f"« Nommer ce groupe » met un titre au-dessus de deux briques côte à côte ({offered} bouton(s), {titles})")
    kept = page.evaluate("async () => { await window.WamaLayout.page().saved(); return JSON.stringify(window.WamaLayout.page().kept().layout.nests); }")
    pen = page.locator('.wama-nest-title .wama-nest-rename')
    pen.click()
    titles = answer('Autre nom')
    verdict('"title":"Mon coin"' in kept and [t['name'] for t in titles if set(t['ids']) == pair] == ['Autre nom'],
            f"son crayon le change ({kept} → {titles})")
    page.locator('.wama-nest-title .wama-nest-rename').click()
    titles = answer('')
    verdict(not [t for t in titles if set(t['ids']) == pair] and pen.count() == 0, f"… et, vidé, le retire ({titles})")


#: Une brique à l'écran : sa taille (celle de son élément, en briques ou non) et celle de toutes les autres,
#: et ce que la page dit de sa disposition.
_LOCKED_JS = """(id) => {
    const L = window.WamaLayout, lay = L && L.page(), box = el => el && [el.offsetWidth, el.offsetHeight];
    const kept = lay ? lay.kept().layout : {};
    const over = [...document.querySelectorAll('.grid-stack')].flatMap(g => {
        const r = [...g.querySelectorAll(':scope > .grid-stack-item[data-panel]')].filter(e => e.offsetHeight)
            .map(e => [e.dataset.panel, e.getBoundingClientRect()]);
        return r.flatMap(([i, p], n) => r.slice(n + 1).filter(([, q]) => p.left < q.right - 1 && q.left < p.right - 1
            && p.top < q.bottom - 1 && q.top < p.bottom - 1).map(([j]) => i + '/' + j)); });
    return {bricks: !!lay, frozen: lay ? lay.frozen() : null, size: lay ? box(lay.elementOf(id)) : null,
            kept: (kept.slots || {})[id] || null, side: kept.side_panels || {}, over};
}"""

#: Là où la souris prend le bord `side` de la brique `id` d'une page qui n'est pas en briques.
_LOOSE_EDGE_JS = """([selector, side]) => {
    const all = [...document.querySelectorAll(selector)].filter(e => e.offsetHeight), el = all[all.length - 1];
    if (!el) return null;
    el.scrollIntoView({block: 'nearest'});
    const r = el.getBoundingClientRect();
    return side === 's' ? [r.left + r.width / 2, r.bottom - 1] : [r.right - 1, r.top + Math.min(r.height / 2, 60)];
}"""


def _locked_gestures(page, verdict, brick):
    """Cadenas FERMÉ, une page en briques se retaille et rien d'autre (décision de Fabien du 2026-12-24 : « on
    pourrait au moins laisser le redimensionnement […] locker/délocker pour l'ajout/retrait ») : la brique
    `brick` tirée par son bord, la frontière d'un volet ; un déplacement, un retrait, une superposition
    demandés par leur nom sont refusés."""
    look = lambda: page.evaluate(_LOCKED_JS, brick)                                          # noqa: E731
    was = look()
    page.evaluate("id => window.WamaLayout.page().elementOf(id).scrollIntoView({block: 'nearest'})", brick)
    page.evaluate(_AT_REST_JS)
    item = page.locator(f'.grid-stack-item[data-panel="{brick}"]').first
    held = item.bounding_box()                                # les poignées ne se montrent qu'au survol
    page.mouse.move(held['x'] + held['width'] / 2, held['y'] + min(held['height'] / 2, 60))
    grip = item.locator('> .ui-resizable-s').first.bounding_box()
    x, y = grip['x'] + grip['width'] / 2, grip['y'] + grip['height'] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y + 58, steps=8)
    page.mouse.up()
    page.evaluate(_AT_REST_JS)
    page.wait_for_timeout(500)
    now = look()
    verdict(now['frozen'] and abs(now['size'][1] - was['size'][1] - 58) <= 12 and (now['kept'] or {}).get('sized')
            and not now['over'], f"cadenas fermé, « {brick} » se retaille par son bord et le garde ({was} → {now})")
    side = page.evaluate(_SIDE_PANELS_JS)['panels'].get('right')
    if side:
        _pull_side(page, side, -48)
        wide = page.evaluate(_SIDE_PANELS_JS)
        verdict(wide['panels']['right']['width'] == side['width'] + 48 and wide['kept'].get('right_panel'),
                f"cadenas fermé, le volet se retaille ({side['width']} → {wide['panels']['right']['width']} px)")
    said = page.evaluate("""id => { const lay = window.WamaLayout.page(), ids = lay.bricks().map(b => b.id);
        const other = ids.find(k => k !== id), before = JSON.stringify(lay.places());
        const done = [lay.move(id, {zone: 'grid', x: 0, y: 90}), lay.remove(id), lay.superpose(other, id), lay.pin(id, 'top')];
        return {done: done.map(Boolean), still: JSON.stringify(lay.places()) === before,
                titles: [...document.querySelectorAll('.wama-brick-head .fa-xmark')].filter(e => e.offsetHeight).length}; }""", brick)
    verdict(not any(said['done']) and said['still'] and not said['titles'],
            f"… et rien d'autre : ni déplacer, ni retirer, ni superposer, ni épingler ({said})")


def _pull_loose(page, selector, side, by):
    """Tire de `by` px le bord `side` d'une brique d'une page qui n'est pas en briques ; rend ce que la page
    montrait au SURVOL, avant de tirer."""
    x, y = page.evaluate(_LOOSE_EDGE_JS, [selector, side])
    page.mouse.move(x, y - 30)
    page.mouse.move(x, y, steps=3)
    page.wait_for_timeout(250)
    near = page.evaluate("() => { const g = document.querySelector('.wama-edge-grip'); return {shown: !!g && g.offsetWidth > 0,"
                         " side: g && g.dataset.side, bricks: !!(window.WamaLayout && window.WamaLayout.page())}; }")
    page.mouse.down()
    page.mouse.move(x + (by if side == 'e' else 0), y + (by if side == 's' else 0), steps=8)
    page.mouse.up()
    page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
    page.wait_for_timeout(600)
    page.evaluate(_AT_REST_JS)
    return near


def _first_edge_gestures(page, verdict):
    """Une page JAMAIS disposée se retaille sans ouvrir le cadenas (2026-12-24, `wama-edge-grip.js`) : survoler un
    bord ne change rien à la page ; tirer celui d'une section d'un volet, ou d'une brique du centre, la met
    en briques à cette taille, figée — les autres gestes attendent toujours le cadenas."""
    found = page.evaluate("""() => {
        const sections = [...document.querySelectorAll('#wama-right-panel .right-panel-section')].filter(e => e.offsetHeight && e.id);
        const queue = document.querySelector('[data-wama-brick="queue"]');
        return {section: sections.length ? '#' + sections[0].id : null, queue: queue && queue.offsetHeight ? '[data-wama-brick="queue"]' : null}; }""")
    # Le volet droit, sinon la file, sinon l'explorateur, que toute page porte.
    selector, side, by = ((found['section'], 's', 58) if found['section'] else (found['queue'], 'e', -200) if found['queue']
                          else ('#filemanager-sidebar [data-wama-brick="binders"]', 's', 58))
    # (Une section de l'explorateur est faite de plusieurs pièces : sa hauteur est la leur, marges comprises.)
    was = page.evaluate("s => { const a = [...document.querySelectorAll(s)].filter(e => e.offsetHeight), px = parseFloat;"
                        " const tall = e => { const c = getComputedStyle(e); return e.offsetHeight + px(c.marginTop) + px(c.marginBottom); };"
                        " return [a[0].offsetWidth, a.length > 1 ? Math.round(a.reduce((h, e) => h + tall(e), 0)) : a[0].offsetHeight]; }", selector)
    near = _pull_loose(page, selector, side, by)
    now = page.evaluate("""([s, i]) => { const a = [...document.querySelectorAll(s)].filter(e => e.offsetHeight), e = a[a.length - 1];
        const item = e.closest('.grid-stack-item'), lay = window.WamaLayout.page(), at = lay.kept().layout.slots || {};
        return {id: item && item.dataset.panel, size: item && [item.offsetWidth, item.offsetHeight], frozen: lay.frozen(),
                sized: Object.keys(at).filter(k => at[k].sized), place: item && at[item.dataset.panel]}; }""", [selector, side])
    axis = 1 if side == 's' else 0
    # À une rangée (11,5 px) ou une colonne près, plus la gouttière et le titre qu'une brique ajoute.
    verdict(near == {'shown': True, 'side': side, 'bricks': False} and now['frozen'] and now['id']
            and abs(now['size'][axis] - was[axis] - by) <= 45,
            f"jamais disposée, « {selector} » se retaille par son bord : la page passe en briques, figée"
            f" (survol {near} ; {was} → {now})")


def _closed_page(page, url, verdict):
    """Une page qui ne laisse RIEN faire (`arranging` `none` — une application finie, Fabien, 2026-12-24) : ni
    cadenas, ni poignée, ni frontière qui se tire, ni geste. La déclaration est posée dans la page servie."""
    pattern = re.compile(r'^' + re.escape(url) + r'(\?|$)')
    posed = []

    def close(route):
        answer = route.fetch()
        body, count = re.subn(r'"arranging": \{"locked": "resize", "open": "all"\}',
                              '"arranging": {"locked": "none", "open": "none"}', answer.text())
        posed.append(count)
        route.fulfill(response=answer, body=body)

    page.route(pattern, close)
    try:
        page.goto(url, wait_until='load', timeout=45000)
        page.wait_for_function("() => { const l = window.WamaLayout && window.WamaLayout.page();"
                               " return !!l && l.bricks().length > 0; }", timeout=20000)
        page.wait_for_timeout(600)
        seen = page.evaluate("""() => { const lay = window.WamaLayout && window.WamaLayout.page(), id = lay && lay.bricks()[0].id;
            const lock = document.querySelector('[data-page-control="layout"]');
            return {padlock: !!lock && !lock.hidden, sides: document.body.classList.contains('wama-panels-adjustable'),
                    handles: [...document.querySelectorAll('.grid-stack .ui-resizable-handle')].length,
                    resized: !!lay && !!lay.resize(id, {h: 30})}; }""")
        verdict(posed == [1] and seen == {'padlock': False, 'sides': False, 'handles': 0, 'resized': False},
                f"une page qui ne laisse rien faire n'offre rien ({seen}, déclaration posée {posed})")
    finally:
        page.unroute(pattern)


#: Chaque menu déroulant VISIBLE de la page, ouvert puis refermé (2026-12-25, Fabien : « des tests
#: systématiques pour savoir si des menus déroulant font scroller leur brique ») : ouvert, il
#: n'agrandit aucune boîte qui défile ou qui rogne, il tient dans la fenêtre, et ses quatre coins et
#: son milieu sont À LUI (rien ne le coupe ni ne le recouvre). Rend `[menus ouverts, [défauts]]`.
#: ⚠ La fenêtre est celle d'un écran ordinaire (`_menus_open_whole`) : sur une fenêtre haute, un menu
#: trop long tient toujours.
_DROPDOWNS_JS = """async () => {
    const settle = (ms) => new Promise((r) => setTimeout(r, ms)), faults = [];
    let opened = 0;
    const boxes = (el) => { const out = []; for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const o = getComputedStyle(p); if (/(auto|scroll|hidden|clip)/.test(o.overflowX + o.overflowY)) out.push(p); } return out; };
    for (const toggle of document.querySelectorAll('[data-bs-toggle="dropdown"]')) {
        if (!toggle.offsetWidth || toggle.disabled) continue;
        toggle.scrollIntoView({block: 'nearest'}); await settle(20);
        const name = (toggle.title || toggle.id || toggle.textContent).trim().slice(0, 50);
        const around = boxes(toggle), room = around.map((p) => [p.scrollHeight, p.scrollWidth]);
        toggle.click(); await settle(90);
        const menu = [...document.querySelectorAll('.dropdown-menu.show')].pop();
        if (!menu) { faults.push(`« ${name} » ne s'ouvre pas`); continue; }
        opened += 1;
        const grown = around.filter((p, i) => p.scrollHeight > Math.max(room[i][0], p.clientHeight) + 1
            || p.scrollWidth > Math.max(room[i][1], p.clientWidth) + 1).map((p) => String(p.className || p.id).slice(0, 40));
        if (grown.length) faults.push(`« ${name} » fait défiler ${grown.join(', ')}`);
        const r = menu.getBoundingClientRect(), x = [r.left + 6, r.right - 6], y = [r.top + 6, r.bottom - 6];
        const lost = [[x[0], y[0]], [x[1], y[0]], [x[0], y[1]], [x[1], y[1]], [(x[0] + x[1]) / 2, (y[0] + y[1]) / 2]]
            .filter(([px, py]) => { const e = document.elementFromPoint(px, py); return !(e && menu.contains(e)); }).length;
        if (lost) faults.push(`« ${name} » est coupé ou recouvert (${lost} points sur 5 ; ${Math.round(r.top)}→${Math.round(r.bottom)})`);
        toggle.click(); await settle(30);
    }
    return [opened, faults];
}"""


def _menus_open_whole(page, verdict, when):
    tall = page.viewport_size
    page.set_viewport_size({'width': tall['width'], 'height': 900})
    page.evaluate(_AT_REST_JS)
    opened, faults = page.evaluate(_DROPDOWNS_JS)
    page.set_viewport_size(tall)
    page.evaluate(_AT_REST_JS)
    verdict(not faults, f"{when}, {opened} menu(s) déroulant(s) s'ouvre(nt) entier(s) sans faire défiler leur brique ({faults})")


def _page_layout_gestures(page, verdict):
    """LES MÊMES GESTES PARTOUT (décision de Fabien du 2026-12-23) : au centre comme dans le volet, le
    premier panneau d'une zone (le centre, chaque volet) lâché sur le suivant — entre lui et ce qui suit, au milieu, au bord droit
    (si la moitié de sa LARGEUR porte encore une brique : la seule règle, aucune zone nommée), sur son
    titre ; puis d'une zone à l'autre, dans les deux sens ; au clavier dans le volet ; puis replié et
    rouvert. Chaque geste est annoncé avant le lâcher, ne perd aucune brique, n'en recouvre aucune, et
    « Par défaut » rend la page. Et les volets : l'explorateur en briques (`_explorer_gestures`), leur largeur
    (`_side_panel_gestures`), leur bord (`_side_edge_gestures`), l'un par rapport à l'autre (`_side_places_gestures`). Rend ce qui n'a pas pu se jouer (une zone d'une seule brique) : dit,
    jamais tu."""
    look = lambda: page.evaluate(_PAGE_LAYOUT_JS)                                            # noqa: E731
    first, unplayed, zones = look(), [], ('centre', 'panel', 'left')

    def play(source, target, where, chip, zone, expected):
        shown = _page_drag(page, source, target, where)
        now = look()
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        still = page.evaluate(_AT_REST_JS)
        back = look()
        said = now['said'][zone]
        verdict(chip in shown['chip'] and expected(now) and not now['over'] and not now['dropping']
                and now['bricks'] == first['bricks'],
                f"{source} → {target} ({where}) : « {shown['chip']} » → {said}"
                + (f" ; recouvrements {now['over']}" if now['over'] else '')
                + (f" ; briques {now['bricks']}" if now['bricks'] != first['bricks'] else ''))
        if not still or any(back[z] != first[z] for z in zones):
            verdict(False, f"« Par défaut » après {source} → {target} ({where}) ne rend pas la page : {back['said']}")

    hands = {zone: [k for k in first[zone] if k in first['hand']] for zone in zones}
    for zone, hand in hands.items():
        if len(hand) < 2:
            unplayed.append(f"{zone} : {len(hand)} brique à prendre")
            continue
        a, b = hand[:2]
        order = [k for k in first[zone] if k != a]
        order.insert(order.index(b) + 1, a)
        # Une brique qui est la FILLE d'une composition (« Mes fichiers », 2026-12-28) y reçoit ce qu'on lui apporte.
        housed = _in_a_nest(first['said'][zone], b)
        # (Dans une composition, sous la brique commence le titre de la suivante : son bord, pas au-delà.)
        play(a, b, 'end' if housed else 'after', 'Imbriquer' if housed else 'Insérer', zone,
             lambda now: f'{b},{a}' in now['said'][zone] if housed else now[zone] == order)

        def nested(way, now):
            said = now['said'][zone]
            if not housed:
                return f'nest({way}({b},{a}))' in said
            return _in_a_nest(said, a) and (f'{b},{a}' if way == 'rows' else f'columns({b},{a})') in said
        play(a, b, 'inside', 'Imbriquer', zone, lambda now: nested('rows', now))
        half = page.evaluate(_AIM_JS, [b, 'half'])
        way = 'rows' if page.evaluate('w => window.WamaLayout.narrows(w)', half) else 'columns'
        play(a, b, 'right', 'Imbriquer', zone, lambda now: nested(way, now))
        play(a, b, 'title', 'Superposer', zone,
             lambda now: re.search(rf'tabs\((?:{a},{b}|{b},{a})\)', now['said'][zone]))
    for side in ('panel', 'left'):
        if not (hands['centre'] and hands[side]):
            unplayed.append(f"d'une zone à l'autre ({side})")
            continue
        a, b = hands['centre'][0], hands[side][0]
        play(b, a, 'title', 'Superposer', 'centre',
             lambda now: b not in now[side] and re.search(rf'tabs\((?:{a},{b}|{b},{a})\)', now['said']['centre']))
        play(a, b, 'before', 'Insérer', side, lambda now: now[side][:2] == [a, b] and a not in now['centre'])
    if len(hands['panel']) > 1:
        # AU CLAVIER, les mêmes places : « Placer », puis les flèches jusqu'au-dessus de la première.
        a, b = hands['panel'][:2]
        page.focus(f'.wama-brick-section[data-slot="{b}"] > .wama-brick-head .wama-brick-place')
        page.keyboard.press('Enter')
        page.wait_for_timeout(120)
        said = ''
        for _ in range(12):
            page.keyboard.press('ArrowUp')
            said = page.evaluate(_DROP_SHOWN_JS)['chip']
            if said.startswith('Insérer avant'):
                break
        page.keyboard.press('Enter')
        page.evaluate(_AT_REST_JS)
        now = look()
        verdict(said.startswith('Insérer avant') and now['panel'].index(b) < now['panel'].index(a) and not now['over'],
                f"au clavier, « {b} » passe avant « {a} » dans le volet (« {said} » → {now['said']['panel']})")
        page.click('.wama-layout-banner [data-page-layout="reset"]')
        page.evaluate(_AT_REST_JS)
    for zone, (a, b) in [(zone, hand[:2]) for zone, hand in hands.items() if len(hand) > 1][:1]:
        shown = _page_drag(page, a, b, 'title', cancel=True)
        now = look()
        verdict('Superposer' in shown['chip'] and now['said'] == first['said'] and not now['dropping'],
                f"Échap en plein glisser : rien ne se pose (« {shown['chip']} » → {now['said'][zone]})")
    for a in [hand[0] for hand in hands.values() if hand]:
        was = page.evaluate(_COLLAPSE_JS, a)
        fold = page.locator(f'.wama-brick-section[data-slot="{a}"] > .wama-brick-head > .wama-brick-fold')
        fold.click()
        page.evaluate(_AT_REST_JS)
        shut = page.evaluate(_COLLAPSE_JS, a)
        fold.click()
        page.evaluate(_AT_REST_JS)
        back = page.evaluate(_COLLAPSE_JS, a)
        verdict(shut['body'] == 0 and shut['panel'] <= shut['head'] + 24 and back['body'] > 0
                and abs(back['panel'] - was['panel']) <= 13,
                f"« {a} » repliée à son titre, puis rouverte à sa hauteur ({was} → {shut} → {back})")
    _explorer_gestures(page, verdict)
    _side_panel_gestures(page, verdict)
    _side_edge_gestures(page, verdict)
    _side_places_gestures(page, verdict)
    faults = page.evaluate(_SAFE_AREA_JS)
    verdict(not faults, f"rien d'épinglé hors de la zone sûre ({faults})")
    return unplayed


def _saving_gestures(page, url, uid, app, stored, verdict):
    """Un geste s'ENREGISTRE, ou dit pourquoi (2026-12-24) : quitter la page aussitôt ne le perd pas ; le serveur
    injoignable se dit, et le geste suivant renvoie tout ; ce que l'assistant (ou un autre onglet) a rangé
    entre-temps n'est jamais écrasé en silence."""
    from django.contrib.auth import get_user_model

    from wama.common.utils.volet import arrange_brick, reset_layout
    account = _in_plain_thread(lambda: get_user_model().objects.get(pk=uid))
    folded = lambda: {k for k, on in ((stored(app) or {}).get('collapsed') or {}).items() if on}      # noqa: E731
    toasts = lambda: ' | '.join(page.locator('.wama-toast').all_inner_texts())                         # noqa: E731

    def opened():
        page.goto(url, wait_until='load', timeout=45000)
        page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
        page.evaluate(_AT_REST_JS)

    def fold(brick):
        page.locator(f'.wama-brick-section[data-slot="{brick}"] > .wama-brick-head > .wama-brick-fold').click()

    def until(reached):
        """Attend le FAIT, pas un délai : la réponse tarde quand le serveur calcule autre chose (2026-12-25)."""
        for _ in range(40):
            page.wait_for_timeout(250)
            if reached():
                return

    ids = page.evaluate("() => window.WamaLayout.page().bricks().map(b => b.id).filter(id => {"
                        " const f = document.querySelector('.wama-brick-section[data-slot=\"' + id + '\"] > .wama-brick-head > .wama-brick-fold');"
                        " return f && f.offsetWidth; })")
    if len(ids) < 2:
        return
    one, other = ids[:2]
    page.wait_for_timeout(700)                       # les gestes d'avant sont partis
    # (Une page vide, tout de suite : une page de WAMA laisserait à l'ancienne le temps d'envoyer.)
    page.evaluate("id => { document.querySelector('.wama-brick-section[data-slot=\"' + id + '\"] > .wama-brick-head"
                  " > .wama-brick-fold').click(); location.replace('about:blank'); }", one)
    page.wait_for_url('about:blank')
    page.wait_for_timeout(700)
    opened()
    verdict(folded() == {one}, f"repliée puis la page quittée aussitôt : c'est gardé ({one} ; {folded()})")
    # Deux gestes, la page quittée quand le serveur a gardé le PREMIER sans qu'elle ait lu sa réponse.
    page.evaluate("""ids => { const real = window.fetch; let gone = false;
        const fold = id => document.querySelector(`.wama-brick-section[data-slot="${id}"] > .wama-brick-head > .wama-brick-fold`).click();
        window.fetch = function (url, sent) { const reply = real.apply(window, arguments);
            if (gone || !sent || sent.method !== 'POST' || !/layout/.test(url)) return reply;
            gone = true;
            return reply.then(() => { fold(ids[1]); location.replace('about:blank'); return new Promise(() => {}); }); };
        fold(ids[0]); }""", [one, other])
    page.wait_for_url('about:blank')
    page.wait_for_timeout(1500)
    opened()
    verdict(folded() == {other}, f"deux gestes, la page quittée entre eux : le second est gardé aussi ({other} ; {folded()})")
    fold(other)
    fold(one)
    page.wait_for_timeout(1200)

    route = re.compile(r'/panel/layout|/panel/.*/layout|layout/' + re.escape(app))
    lost = []
    page.route(route, lambda r: (lost.append(1), r.abort()) if r.request.method == 'POST' else r.continue_())
    fold(other)
    until(lambda: 'non enregistrée' in toasts())
    said, during = toasts(), folded()
    page.unroute(route)
    fold(one)
    until(lambda: folded() == {other})
    verdict(lost and 'non enregistrée' in said and during == {one} and folded() == {other},
            f"serveur injoignable : c'est dit, et le geste suivant renvoie tout (« {said} » ; {during} → {folded()})")

    done = _in_plain_thread(lambda: arrange_brick(account, app, 'collapse', one))
    page.locator('.wama-toast').first.wait_for(state='detached', timeout=20000)
    fold(other)
    until(lambda: 'réorganisée ailleurs' in toasts())
    verdict('error' not in done and 'réorganisée ailleurs' in toasts() and folded() == {one, other},
            f"rangée ailleurs entre-temps : la page le dit et n'écrase rien (« {toasts()} » ; {folded()})")
    _in_plain_thread(lambda: reset_layout(account, app))


def _absent_panel_kept(page, url, uid, app, stored, verdict):
    """Une page SANS volet droit (2026-12-24, `WAMA_VOLETS §3-ter`, marche 5) garde les places des briques
    qu'elle ne montre pas : la disposition est celle de la page ET des autres qui la partagent."""
    from wama.common.surfaces import GRID_COLUMNS, ROW_HEIGHT
    from wama.common.utils.user_settings import save_user_app_settings
    from wama.common.utils.volet import LAYOUT_SETTING, declaration
    absent = [s for s in declaration(app).slots if s.zone == 'panel']
    places = {s.id: {'x': 0, 'y': 10 * i, 'w': 1, 'h': 10, 'zone': 'panel'} for i, s in enumerate(reversed(absent))}

    def seed():
        from django.contrib.auth import get_user_model
        save_user_app_settings(get_user_model().objects.get(pk=uid), app, {LAYOUT_SETTING: {
            'columns': GRID_COLUMNS, 'row_height': ROW_HEIGHT, 'frozen': False, 'slots': places}})

    _in_plain_thread(seed)
    page.goto(url, wait_until='load', timeout=45000)
    page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
    page.evaluate(_AT_REST_JS)
    shown = page.evaluate(_PAGE_LAYOUT_JS)
    first, second = shown['left'][:2]
    # Sous une brique logée (« Mes fichiers ») commence le titre de la suivante : son bord, pas au-delà.
    housed = _in_a_nest(shown['said']['left'], second)
    _page_drag(page, first, second, 'end' if housed else 'after')
    page.wait_for_timeout(900)                       # la garde part 300 ms après le geste
    now, kept = page.evaluate(_PAGE_LAYOUT_JS), (stored(app) or {}).get('slots') or {}
    order = sorted((k for k in kept if k in places), key=lambda k: kept[k]['y'])
    moved = f'{second},{first}' in now['said']['left'] if housed else now['left'][:2] == [second, first]
    verdict(moved and order == list(places) and all(kept[k]['zone'] == 'panel' for k in order),
            f"sans volet droit, un geste du gauche garde les places du droit ({now['said']['left']} ; {order})")


def check_page_layout(app: str, url_path: str, page_hook=None, entry=None):
    """Les gestes d'agencement sur UNE page d'app (2026-12-23) — (ok, détail). Un scénario par page que
    découvrent les URL (`ui_smoke.discoverable_pages`) : une app neuve y entre d'elle-même ; une page sans
    cadenas n'est pas encore en briques, le scénario se SAUTE en le disant. `url_path` vide : une page qui s'ouvre
    SUR un élément, atteinte par le lien de celle que son `entry` nomme (`_way_in`). Ce que la disposition GARDE
    (au rechargement, figée) se vérifie une fois, sur `check_centre_layout` et `check_panel_layout`. La
    disposition gardée du compte de test est rendue en sortie."""
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    token, uid = _test_session_key(app), _test_account_id(app)
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    verdicts, errors, unplayed = [], [], []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    with _undisposed(uid, [app]) as stored, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            # Assez haute pour que la page et son volet tiennent sans défiler : les gestes se VOIENT.
            context = browser.new_context(viewport={'width': 1500, 'height': 2600})
            context.add_cookies(_cookie(token))
            page = context.new_page()
            page.set_default_timeout(10000)
            page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
            if page_hook:
                page_hook(page)
            url_path = url_path or _way_in(page, entry or {})
            if not url_path:
                raise SkipScenario(f"{app} : aucun élément à ouvrir pour le compte de test")
            url = BASE_URL.rstrip('/') + url_path
            page.goto(url, wait_until='load', timeout=45000)
            page.wait_for_timeout(800)
            _avatar_here(page)
            if not page.is_visible('#wamaLayoutToggle'):
                raise SkipScenario(f"{app} : page sans disposition — pas encore portée en briques")
            page.evaluate(_SECTIONS_SETTLED_JS)
            try:
                _menus_open_whole(page, verdict, 'page ouverte')
                _first_edge_gestures(page, verdict)
                brick = page.evaluate("() => { const l = window.WamaLayout.page(), at = l.kept().layout.slots || {};"
                                      " return Object.keys(l.places()).find(k => at[k] && at[k].sized) || ''; }")
                if brick:
                    _locked_gestures(page, verdict, brick)
            except Exception as error:
                verdict(False, f"cadenas fermé, geste interrompu : {(str(error).splitlines() or [''])[0][:200]}")
            page.click('#wamaLayoutToggle')
            page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
            page.evaluate(_SECTIONS_SETTLED_JS)
            page.click('.wama-layout-banner [data-page-layout="reset"]')
            page.evaluate(_AT_REST_JS)
            try:
                _menus_open_whole(page, verdict, 'page rangée')
                unplayed = _page_layout_gestures(page, verdict)
                if not page.query_selector('#wama-right-panel'):
                    _absent_panel_kept(page, url, uid, app, stored, verdict)
                _saving_gestures(page, url, uid, app, stored, verdict)
                if page.query_selector('#wama-right-panel #info-section'):
                    _unknown_sections_gesture(page, url, uid, app, verdict)
            except Exception as error:
                verdict(False, f"geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:200]}")
        finally:
            browser.close()
    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdict(not shown, f"aucune erreur JS ({shown[:3]})")
    failed = [text for ok, text in verdicts if not ok]
    return (not failed), (f"{app} : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
                          + (f" ; non joués : {', '.join(unplayed)}" if unplayed else '')
                          + (f" — ÉCHECS : {failed}" if failed else ''))


def _arranged_pages() -> list:
    """`[(entrée, clé de disposition, chemin)]` — les pages dont la zone centrale déclare ce qu'elle contient : celles du
    MENU (`register_account_page(centre=…)`), puis celles qu'aucun menu ne liste (`register_opened_page`, 2026-12-30). Une
    page portée y entre d'elle-même. Chemin '' : elle s'ouvre SUR un élément (un document, un classeur) — `_way_in`."""
    from django.urls import NoReverseMatch, reverse

    from wama.common.app_registry import APP_CATALOG, account_pages, opened_pages
    from wama.common.utils.volet import page_key_of

    def path(page):
        try:
            return reverse(page['url_name'])
        except NoReverseMatch:
            return ''
    return [(page, page_key_of(page['url_name']), path(page))
            for page in [*account_pages(), *({**p, 'key': p['url_name'].split(':')[-1]} for p in opened_pages())]
            if page['centre'] and page_key_of(page['url_name']) not in APP_CATALOG]


def _way_in(page, entry) -> str:
    """Le chemin d'une page qui s'ouvre sur un élément : le premier lien qui y mène, sur la page d'où elle se dit ouverte
    (`parent`) — le geste d'une personne. '' quand cette page n'en montre aucun."""
    from django.urls import Resolver404, resolve, reverse
    if not entry.get('parent'):
        return ''
    page.goto(BASE_URL.rstrip('/') + reverse(entry['parent']), wait_until='load', timeout=45000)
    for path in page.evaluate("() => [...new Set([...document.links].filter(a => a.host === location.host).map(a => a.pathname))]"):
        try:
            if resolve(path).view_name == entry['url_name']:
                return path
        except Resolver404:
            continue
    return ''


#: Le centre d'une page disposée : ses briques dans l'ordre de l'écran, celles qui ne tiennent pas
#: ENTIÈRES dans leur panneau, ce que la page dessine encore hors d'elles, les tuiles montrées et la choisie.
_CATALOGUE_JS = """() => {
    const lay = window.WamaLayout.page(), at = lay.places(), seen = e => !!(e && e.offsetHeight);
    const order = Object.keys(at).filter(k => at[k].zone === 'grid').sort((a, b) => at[a].y - at[b].y || at[a].x - at[b].x);
    const cut = order.filter(k => { const b = lay.elementOf(k).querySelector('.wama-brick-body');
                                    return b && b.scrollHeight > b.clientHeight + 2; });
    const wrap = document.querySelector('.wama-cat-wrap, .wama-home'), grid = document.querySelector('[data-wama-brick="catalog_grid"]');
    const bar = document.querySelector('[data-wama-brick="toolbar"] [data-cible], [data-wama-brick="toolbar"][data-cible]');
    return {order, cut, tall: Math.max(0, ...order.map(k => at[k].h)),
            left: wrap ? [...wrap.children].filter(e => seen(e) && !e.matches('.wama-centre-grid')).map(e => e.id || e.className || e.tagName) : [],
            tiles: grid ? [...grid.querySelectorAll('.wama-cat-card')].filter(seen).length
                        : bar ? [...document.querySelectorAll(bar.dataset.cible)].filter(seen).length : 0,
            height: grid ? grid.offsetHeight : 0}; }"""


def check_catalog_layout(page_hook=None, only=None):
    """LES PAGES EN BRIQUES (2026-12-30, `WAMA_VOLETS §3-ter`, étapes ② à ④ du portage) — (ok, détail). Chaque page qui
    déclare ce que contient sa zone centrale — un catalogue, le profil, l'accueil, un classeur ouvert —, ouverte avec le
    compte de test (le niveau administrateur prêté, le formulaire d'ajout n'est que pour lui) : jamais disposée, elle est telle qu'avant ; cadenas ouvert, chaque partie qu'elle
    déclare est une brique, entière, et rien d'elle ne reste dehors ; une brique déplacée se GARDE au serveur et au
    rechargement, aussi longue que soit la grille ; dans sa brique, le filtre filtre encore, la grille se resserre
    puis revient, et un clic choisit une tuile ; « Par défaut » rend la page. Les gestes eux-mêmes sont ceux de
    `check_page_layout`. `only` : ces entrées seulement (la clé du menu, ou le nom de route). `page_hook(page)` : avant l'ouverture."""
    from playwright.sync_api import sync_playwright

    from wama.accounts.permissions import set_account_tier
    from wama.common.services.nightly_tests import SkipScenario
    from .ui_smoke_accounts import _admin_session
    pages = [row for row in _arranged_pages() if not only or row[0]['key'] in only]
    granted = _in_plain_thread(_admin_session)
    if granted is None:
        raise SkipScenario('compte de test administrateur absent')
    user, tier, session = granted
    verdicts, errors, unplayed = [], [], []
    settled = ('() => !!(window.WamaLayout && window.WamaLayout.page())')
    try:
        with _undisposed(user.pk, [key for _p, key, _u in pages]) as stored, sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1400})
                context.add_cookies(_cookie(session.session_key))
                for entry, key, path in pages:
                    page = context.new_page()
                    page.set_default_timeout(15000)
                    page.on('pageerror', lambda e, k=key: errors.append(f'{k} : {e}'))
                    if page_hook:
                        page_hook(page)
                    verdict = lambda ok, text, k=entry['key']: verdicts.append((bool(ok), f'{k} : {text}'))    # noqa: E731
                    try:
                        path = path or _way_in(page, entry)
                        if not path:
                            unplayed.append(f"{entry['key']} : rien à ouvrir")
                            page.close()
                            continue
                        _catalogue_gestures(page, BASE_URL.rstrip('/') + path, entry, lambda: stored(key), settled, verdict, unplayed)
                    except Exception as error:
                        verdict(False, f"geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:200]}")
                    page.close()
            finally:
                browser.close()
    finally:
        _in_plain_thread(lambda: (set_account_tier(user, tier), session.delete()))
    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdicts.append((not shown, f'aucune erreur JS ({shown[:3]})'))
    failed = [text for ok, text in verdicts if not ok]
    return (not failed and len(pages) > 0), (f"{len(pages)} page(s), {len(verdicts) - len(failed)}/{len(verdicts)} constats"
                                             + (f" ; non joués : {', '.join(unplayed)}" if unplayed else '')
                                             + (f" — ÉCHECS : {failed}" if failed else ''))


#: Ce que le volet droit d'une page montre, de haut en bas : ses titres visibles, et le cadre au repos d'une brique.
_PANEL_READ_JS = """() => [...document.querySelectorAll('#wama-right-panel :is(.right-panel-section-title, .wama-nest-title, .wama-brick-head)')]
    .filter(e => e.offsetHeight && e.offsetWidth).map(e => ({top: e.getBoundingClientRect().top, text: e.textContent.replace(/\\s+/g, ' ').trim()}))
    .sort((a, b) => a.top - b.top).map(e => e.text).filter(Boolean)"""
_REST_FRAME_JS = "id => getComputedStyle(window.WamaLayout.page().elementOf(id)).getPropertyValue('--wama-brick-opacity').trim()"


#: Les sections MONTRÉES d'une brique, par groupe de sœurs, dans l'ordre de l'écran : `[[clé, …], …]`, et leurs poignées.
_SECTIONS_JS = """root => { const groups = [];
    document.querySelectorAll(root + ' [data-wama-section]').forEach(el => { if (!el.offsetHeight) return;
        const one = groups.find(g => g.parent === el.parentNode);
        if (one) one.keys.push(el.dataset.wamaSection); else groups.push({parent: el.parentNode, keys: [el.dataset.wamaSection]}); });
    return groups.map(g => g.keys); }"""
_SECTIONS_ROOT = '#settings-section'          # les réglages d'une app, la fiche de l'élément sur une page de liste


def _sections_gestures(page, url, root, slot, pick, stored, verdict, label):
    """Les SECTIONS d'une brique (2026-12-31, Fabien : « les sections doivent être des sous-briques […] pour permettre leur
    réorganisation ») — `pick()` fait ce qui les montre (rien pour des réglages, un clic sur une tuile pour une fiche)."""
    def sisters():
        return max(page.evaluate(_SECTIONS_JS, root), key=len, default=[])

    def wait_kept(test):
        for _ in range(40):
            if test(((stored() or {}).get('sections') or {}).get(slot)):
                return True
            page.wait_for_timeout(250)
        return False

    def opened():
        page.goto(url, wait_until='domcontentloaded', timeout=45000)
        page.wait_for_timeout(1200)
        pick(0)

    grip = lambda key: page.locator(f'{root} [data-wama-section="{key}"] .wama-section-grip').first         # noqa: E731

    def lock(frozen):
        page.click('#wamaLayoutToggle')
        page.wait_for_function('on => !!(window.WamaLayout && window.WamaLayout.page() && window.WamaLayout.page().frozen() === on)',
                               arg=frozen, timeout=30000)
        page.wait_for_timeout(900)

    opened()
    natural = sisters()
    fields = page.evaluate("root => document.querySelectorAll(root + ' :is(input, select, textarea)').length", root)
    verdict(len(natural) > 1 and not page.locator(f'{root} .wama-section-grip').count(),
            f'{label} : jamais disposée, ses sections dans leur ordre, sans poignée ({natural})')
    lock(False)
    first, second = natural[:2]
    verdict(sisters() == natural and grip(first).count() == 1, f'{label} : cadenas ouvert, le même ordre, une poignée par section')
    grip(first).focus()
    page.keyboard.press('ArrowDown')
    swapped = [second, first, *natural[2:]]
    focused = page.evaluate("() => document.activeElement.classList.contains('wama-section-grip')")
    verdict(sisters() == swapped and focused and wait_kept(lambda k: k == swapped), f'{label} : la flèche la descend, gardée ({sisters()})')
    pick(1)                                                              # la page rend la fiche d'un autre élément à neuf
    mine = [k for k in sisters() if k in swapped]
    verdict(mine == [k for k in swapped if k in mine], f"{label} : l'élément suivant garde l'ordre ({mine})")
    lock(True)
    verdict(not page.locator(f'{root} .wama-section-grip').count(), f'{label} : cadenas fermé, plus de poignée')
    opened()
    page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())')
    page.wait_for_timeout(600)
    kept = sisters()
    now = page.evaluate("root => document.querySelectorAll(root + ' :is(input, select, textarea)').length", root)
    verdict(kept == swapped and now == fields, f'{label} : rechargée, le même ordre et tous ses réglages ({kept}, {fields} → {now})')
    lock(False)
    grip(first).scroll_into_view_if_needed()
    page.evaluate("el => el.scrollIntoView({block: 'start'})", page.locator(f'{root} [data-wama-section="{second}"]').first.element_handle())
    page.wait_for_timeout(300)
    box, above = grip(first).bounding_box(), page.locator(f'{root} [data-wama-section="{second}"]').first.bounding_box()
    page.mouse.move(box['x'] + 4, box['y'] + 4)
    page.mouse.down()
    page.mouse.move(box['x'] + 4, above['y'] + 2, steps=8)
    page.mouse.up()
    page.wait_for_timeout(200)
    verdict(sisters() == natural and wait_kept(lambda k: not k), f'{label} : tirée à sa place, plus rien à garder ({sisters()} ; de {box} à {above})')
    grip(first).focus()
    page.keyboard.press('ArrowDown')
    wait_kept(bool)
    page.evaluate('() => window.WamaLayout.page().reset()')
    page.wait_for_timeout(900)
    verdict(sisters() == natural and wait_kept(lambda k: not k), f"{label} : « Par défaut » rend l'ordre de la page ({sisters()})")


def check_brick_sections(page_hook=None):
    """LES SECTIONS D'UNE BRIQUE se rangent (2026-12-31, `WAMA_VOLETS §3-ter`) — (ok, détail). Sur les deux premières apps dont
    les réglages ont plusieurs sections, puis sur une page de liste (la fiche de l'élément choisi) : la page jamais
    disposée est telle qu'avant ; cadenas ouvert, chaque section a sa poignée ; les flèches et la souris la déplacent ;
    l'ordre se garde par compte, tient pour l'élément suivant et au rechargement, sans perdre un réglage ; « Par défaut »
    le rend ; le titre d'une section de fiche la replie, et l'élément suivant la garde repliée."""
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    from .ui_smoke import discoverable_apps
    token, uid = _test_session_key(), _test_account_id()
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    apps = [(label, path) for label, path in _in_plain_thread(discoverable_apps) if not label.rsplit('_', 1)[-1].isdigit()]
    lists = [(entry, key, path) for entry, key, path in _arranged_pages() if entry['key'] == 'models' and path]
    verdicts, errors, counted = [], [], {}
    verdict = lambda ok, text: verdicts.append((bool(ok), text))                                             # noqa: E731
    with _undisposed(uid, [*(label for label, _ in apps), *(key for _e, key, _p in lists)]) as kept, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1500, 'height': 1400})
            context.add_cookies(_cookie(token))
            page = context.new_page()
            page.set_default_timeout(10000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            if page_hook:
                page_hook(page)
            for label, path in apps:
                page.goto(BASE_URL.rstrip('/') + path, wait_until='domcontentloaded', timeout=45000)
                page.wait_for_timeout(700)
                counted[label] = len(max(page.evaluate(_SECTIONS_JS, _SECTIONS_ROOT), key=len, default=[]))
            for label, path in [row for row in apps if counted[row[0]] > 1][:2]:
                _sections_gestures(page, BASE_URL.rstrip('/') + path, _SECTIONS_ROOT, 'settings', lambda n: None,
                                   lambda key=label: kept(key), verdict, label)
            for entry, key, path in lists:
                def pick(n):
                    tile = page.locator('[data-wama-brick="catalog_grid"] .wama-cat-card h4:visible').nth(n)
                    tile.click()
                    page.wait_for_timeout(500)
                _sections_gestures(page, BASE_URL.rstrip('/') + path, _SECTIONS_ROOT, 'settings', pick, lambda: kept(key), verdict, entry['key'])
                title = page.locator(f'{_SECTIONS_ROOT} details.wai-section > summary').first
                name = title.inner_text()
                title.click(position={'x': 60, 'y': 6})
                pick(1)
                shut = page.evaluate("root => [...document.querySelectorAll(root + ' details.wai-section')].filter(d => !d.open).map(d => d.querySelector('summary').innerText)", _SECTIONS_ROOT)
                verdict(shut == [name], f"{entry['key']} : repliée par son titre, elle le reste pour l'élément suivant ({shut})")
        finally:
            browser.close()
    verdict(not [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)], f'aucune erreur JS ({errors[:3]})')
    failed = [text for ok, text in verdicts if not ok]
    return (not failed and len(verdicts) > 10), (f"sections des réglages : {counted} ; {len(verdicts) - len(failed)}/{len(verdicts)} constats"
                                                 + (f" — ÉCHECS : {failed}" if failed else ''))


def _own_opacity_gestures(page, brick, stored, reload, verdict):
    """L'opacité d'UNE brique dans son agencement (2026-12-31, Fabien : « un réglage porté par toutes les briques,
    ajustable par brique »), par l'outil de son titre : elle vaut pour elle, pas pour sa voisine, se garde avec la
    disposition, et « Par défaut » la rend à ce que la brique déclare (0 sur une page de liste)."""
    def choose(text):
        page.evaluate("""id => { const head = window.WamaLayout.page().elementOf(id);
            const icon = [...head.querySelectorAll('.wama-brick-layout-tools .fa-circle-half-stroke')][0]; icon.closest('button').click(); }""", brick)
        page.locator('.wama-card-menu .wama-cm-item', has_text=text).first.click()
        page.wait_for_timeout(300)

    kept = lambda: ((stored() or {}).get('opacity') or {}).get(brick)                        # noqa: E731
    beside = 'catalog_grid'
    before = [page.evaluate(_REST_FRAME_JS, one) for one in (brick, beside)]
    choose('75 %')
    for _ in range(40):
        if kept() == 75:
            break
        page.wait_for_timeout(250)
    reload()
    after = [page.evaluate(_REST_FRAME_JS, one) for one in (brick, beside)]
    verdict(kept() == 75 and after == ['75%', before[1]] and before[0] == '0%',
            f"« {brick} » a son cadre à elle, gardé ; sa voisine garde le sien ({before} → {after}, {kept()})")
    choose('Par défaut')
    for _ in range(40):
        if kept() is None:
            break
        page.wait_for_timeout(250)
    back = page.evaluate(_REST_FRAME_JS, brick)
    verdict(kept() is None and back == before[0], f"« Par défaut » la rend à ce qu'elle déclare ({back}, {kept()})")


def _panel_tools_gestures(page, entry, verdict, state, silent=None):
    """Le volet droit d'une page (2026-12-31) : la fiche de l'élément d'abord, puis les briques qui gèrent la page, chacune
    à son nom, sous celui de leur mère — cadenas ouvert ou fermé. Rend celles qui se taisent, lues sur la page jamais
    disposée : rangée, une brique qui manquerait ne se confond pas avec elles (`silent`)."""
    from wama.common.surfaces import BRICKS
    said, wanted = page.evaluate(_PANEL_READ_JS), []
    # Une brique qui n'a rien à dire s'efface (aucune proposition à valider).
    if silent is None:
        silent = page.evaluate("() => [...document.querySelectorAll('#wama-right-panel [data-wama-brick][hidden]')].map(e => e.dataset.wamaBrick)")
    if 'catalog_grid' in entry['centre'] and entry['key'] != 'journal':
        wanted.append("Détail de l'élément")
    for key in [one for one in entry.get('panel') or () if one not in silent]:
        wanted += [BRICKS[key].name, *(BRICKS[one].name for one in BRICKS[key].contains if one not in silent)]
    at = [next((i for i, text in enumerate(said) if text.startswith(name)), None) for name in wanted]
    verdict(None not in at and at == sorted(at), f"{state}, le volet dit l'élément puis ce qui gère la page ({wanted} → {said})")
    return silent


def _catalogue_gestures(page, url, entry, stored, settled, verdict, unplayed):
    """Une page en briques, de son ouverture à « Par défaut » (`check_catalog_layout`)."""
    page.goto(url, wait_until='load', timeout=45000)
    plain = page.evaluate("kinds => [!!document.querySelector('.wama-centre-grid'),"
                          " [...document.querySelectorAll('[data-wama-brick]')].map(e => e.dataset.wamaBrick)"
                          ".filter(k => kinds.includes(k))]", list(entry['centre']))
    # Une fiche qui n'a rien à dire n'est pas dessinée (un classeur qui ne désigne aucun projet).
    centre = [k for k in entry['centre'] if k in plain[1] or k != 'record_sheet' or 'catalog_grid' not in entry['centre']]
    verdict(plain == [False, centre], f"jamais disposée, elle est telle qu'avant ({plain})")
    if entry.get('panel'):
        silent = _panel_tools_gestures(page, entry, verdict, 'jamais disposée')
    # Un inspecteur se branche par l'attribut de la grille ou par le script de la page (les sources) : le clic le dit.
    tile = page.locator('[data-wama-brick="catalog_grid"] .wama-cat-card h4:visible')
    # Une grille lue par le script (les modèles) : ses tuiles arrivent après la page.
    page.wait_for_function("""() => !document.querySelector('[data-wama-brick="catalog_grid"] .fa-spin')""", timeout=30000)

    def chosen():
        tile.first.click()
        page.wait_for_timeout(300)
        return page.locator('.wama-cat-active').count() == 1

    declared = page.locator('[data-wama-brick="catalog_grid"][data-wama-inspecte]').count()
    scripted = page.evaluate("() => [...document.scripts].some(s => s.textContent.includes('WamaInspector.init('))")
    inspects = bool(tile.count() and (declared or scripted)) and chosen()
    if (declared or scripted) and tile.count():
        verdict(inspects, 'un clic choisit une tuile, avant de ranger la page')
    page.click('#wamaLayoutToggle')
    page.wait_for_function(settled, timeout=30000)
    page.evaluate(_SECTIONS_SETTLED_JS)
    page.evaluate(_AT_REST_JS)
    first = page.evaluate(_CATALOGUE_JS)
    verdict(first['order'] == centre and not first['left'],
            f"une brique par partie, rien dehors ({first['order']} ; dehors {first['left']})")
    verdict(not first['cut'], f"chaque brique est entière, sans défiler en elle-même ({first['cut']}, {first['tall']} rangées)")
    a, b = first['order'][:2]
    shown = _page_drag(page, a, b, 'after')
    page.evaluate(_AT_REST_JS)
    moved = [b, a, *first['order'][2:]]
    now = page.evaluate(_CATALOGUE_JS)['order']
    for _ in range(80):                               # une machine chargée : on cesse dès que c’est gardé
        if stored():
            break
        page.wait_for_timeout(250)
    kept = (stored() or {}).get('slots') or {}
    verdict(now == moved and set(moved) <= set(kept), f"« {a} » sous « {b} » (« {shown['chip']} » → {now}), gardé au serveur ({sorted(kept)})")
    page.goto(url, wait_until='load', timeout=45000)
    page.wait_for_function(settled, timeout=30000)
    page.evaluate(_AT_REST_JS)
    back = page.evaluate(_CATALOGUE_JS)
    verdict(back['order'] == moved and not back['left'] and not back['cut'],
            f"rechargée, elle s'ouvre comme on l'a rangée ({back['order']} ; dehors {back['left']} ; coupées {back['cut']})")
    if entry.get('panel'):
        _panel_tools_gestures(page, entry, verdict, 'rangée', silent)
    if 'toolbar' in centre and 'catalog_grid' in centre:
        def reload():
            page.goto(url, wait_until='load', timeout=45000)
            page.wait_for_function(settled, timeout=30000)
            page.evaluate(_AT_REST_JS)
        if page.evaluate('() => window.WamaLayout.page().frozen()'):
            page.click('#wamaLayoutToggle')
        _own_opacity_gestures(page, 'toolbar', stored, reload, verdict)
    field = page.locator('[data-wama-brick="toolbar"] input[type="text"]').first
    if 'toolbar' in centre and back['tiles']:
        field.fill('zzzz-rien-de-tel')
        page.wait_for_timeout(700)
        none = page.evaluate(_CATALOGUE_JS)
        field.fill('')
        page.wait_for_timeout(700)
        page.evaluate(_AT_REST_JS)
        again = page.evaluate(_CATALOGUE_JS)
        verdict(none['tiles'] == 0 and again['tiles'] == back['tiles'] and not again['cut'],
                f"le filtre filtre encore : {back['tiles']} → {none['tiles']} → {again['tiles']} tuiles ({again['cut']})")
    else:
        unplayed.append(f"{entry['key']} : filtre")
    if inspects:
        verdict(chosen(), 'rangée, un clic choisit encore une tuile')
    else:
        unplayed.append(f"{entry['key']} : inspecteur")
    if page.evaluate('() => window.WamaLayout.page().frozen()'):
        page.click('#wamaLayoutToggle')
    page.click('.wama-layout-banner [data-page-layout="reset"]')
    page.evaluate(_AT_REST_JS)
    given = page.evaluate(_CATALOGUE_JS)['order']
    verdict(given == first['order'], f"« Par défaut » rend la page ({given})")


def _assistant_gesture(page, url, app, verdict, arrange):
    """Une page jamais disposée, réorganisée par l'ASSISTANT sans être ouverte (2026-12-23) : le moteur
    sans écran ne connaît pas la hauteur des contenus, la page rechargée doit pourtant montrer la
    disposition qu'il a DITE, chaque brique entière et sans en recouvrir une autre, le cadenas fermé."""
    suffix = page.evaluate("() => { const q = document.querySelector('[data-wama-brick=\"queue\"]');"
                           " return (q && q.dataset.wamaBrickDomain) || ''; }")
    name = lambda kind: f'{kind}-{suffix}' if suffix else kind                       # noqa: E731
    done = {}
    for gesture in (('move', name('queue'), {'target': name('entry_card'), 'side': 'top'}),
                    ('nest', name('toolbar'), {'target': name('entry_card'), 'side': 'left'}),
                    ('superpose', 'settings', {'target': 'info'})):
        done = arrange(gesture[0], gesture[1], **gesture[2])
        if 'error' in done:
            verdict(False, f"{app} : l'assistant : {gesture[0]} refusé ({done['error']})")
            return
    page.goto(url, wait_until='load', timeout=45000)
    page.wait_for_function('() => !!(window.WamaLayout && window.WamaLayout.page())', timeout=30000)
    page.wait_for_timeout(1500)
    seen = page.evaluate("""() => {
        const L = window.WamaLayout, d = L.page().describe();
        const boxes = [...document.querySelectorAll('.wama-centre-grid > .grid-stack-item')]
            .map(el => el.getBoundingClientRect()).filter(r => r.width && r.height);
        const over = boxes.some((a, i) => boxes.some((b, j) => j > i && a.left < b.right - 1 && b.left < a.right - 1
                                                               && a.top < b.bottom - 1 && b.top < a.bottom - 1));
        return {centre: L.show(d.zones.centre), panel: L.show(d.zones.panel), frozen: d.frozen, over: over,
                shown: L.page().kept().slots.map(s => s.id).filter(id => {
                    const el = L.page().elementOf(id); return el && !el.hidden; })};
    }""")
    ids = lambda said: re.findall(r'[\w-]+(?![\w-]*\()', said)                       # noqa: E731
    # Une brique sans rien à montrer (l'aperçu, les versions, sans card choisie) est hors de la page.
    told, there = ({zone: [i for i in ids(said[zone]) if i in seen['shown']] for zone in ('centre', 'panel')}
                   for said in (done['arrangement'], seen))
    verdict(told == there and len(told['centre']) >= 3
            and f"nest(columns({name('toolbar')},{name('entry_card')}))" in seen['centre']
            and 'tabs(info,settings)' in seen['panel'],
            f"{app} : réorganisée par l'assistant, la page rechargée montre ce qu'il a dit ({done['arrangement']} → {seen})")
    verdict(seen['frozen'] and not seen['over'],
            f"{app} : réorganisée par l'assistant, elle reste figée et rien ne se recouvre ({seen})")


#: Les cards visibles d'une page : la densité de leur file, et le rectangle de chaque part, relatif à sa card.
_CARDS_JS = """() => {
    const parts = JSON.parse(document.getElementById('wama-card-layout').textContent).parts;
    return [...document.querySelectorAll('[data-card-design] .wama-card')].filter(c => c.querySelector('.wcv3') && c.offsetHeight)
        .sort((a, b) => a.matches('.is-batch') - b.matches('.is-batch'))        // celle qu'on organise d'abord
        .map(c => { const b = c.getBoundingClientRect(), out = {design: c.closest('[data-card-design]').dataset.cardDesign, at: {}};
            parts.forEach(p => { const e = c.querySelector(p.selector), r = e && e.getBoundingClientRect();
                if (r && r.width && r.height) out.at[p.id] = [r.left - b.left, r.top - b.top, r.width, r.height].map(Math.round); });
            return out; });
}"""


def check_card_layout(app: str, url_path: str, page_hook=None):
    """ORGANISER LES CARDS d'une page (2026-12-24, `WAMA_VOLETS §3-ter` marche 6) — (ok, détail). Un scénario par
    page découverte (`ui_smoke.discoverable_pages`) : les parts viennent du registre, aucune app n'est nommée.

    Par « Organiser les cards » du menu des densités, sur UNE card, toutes suivent : une part glissée à côté
    d'une autre y passe et garde sa largeur, les autres restent ; repliée, il reste son nom ; retirée puis
    remise ; prises rangées, une frontière se tire encore ; tout revient au rechargement ; une densité passe
    devant sans perdre l'agencement ; le cadenas de la page montre les mêmes prises ; « Par défaut » rend la card
    d'avant. La bande des étapes tient sur UNE ligne et se déplie. L'agencement et la densité du compte de test
    sont rendus en sortie. `page_hook(page)` : posé avant l'ouverture (contre-épreuve)."""
    from playwright.sync_api import sync_playwright

    from wama.accounts.models import UserProfile
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.card_layout import CARD_PAGE
    token, uid = _test_session_key(app), _test_account_id(app)
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    verdicts, errors = [], []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    density = _in_plain_thread(lambda: UserProfile.objects.get(user_id=uid).card_design)
    with _undisposed(uid, [CARD_PAGE]) as stored, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1700, 'height': 1400})
            context.add_cookies(_cookie(token))
            page = context.new_page()
            page.set_default_timeout(20000)
            page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
            if page_hook:
                page_hook(page)
            _open_cards(page, BASE_URL.rstrip('/') + url_path)
            if not page.evaluate("() => !!document.getElementById('wama-card-layout')") or not page.evaluate(_CARDS_JS):
                raise SkipScenario(f"{app} : aucune card dans la file du compte de test")
            try:
                _card_layout_gestures(page, BASE_URL.rstrip('/') + url_path, lambda: stored(CARD_PAGE), verdict)
            except Exception as error:
                verdict(False, f"geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:200]}")
        finally:
            browser.close()
            _in_plain_thread(lambda: UserProfile.objects.filter(user_id=uid).update(card_design=density))
    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdict(not shown, f"aucune erreur JS ({shown[:3]})")
    failed = [text for ok, text in verdicts if not ok]
    return (not failed), (f"cards de {app} : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
                          + (f" — ÉCHECS : {failed}" if failed else ''))


def _open_cards(page, url):
    """La page `url`, l'onglet de sa file montré et ses lots dépliés : ses cards ont une hauteur."""
    page.goto(url, wait_until='load', timeout=45000)
    page.wait_for_timeout(900)
    page.evaluate("""() => { document.querySelectorAll('[data-card-design] .collapse').forEach(c => {
        if (c.querySelector('.wama-card')) c.classList.add('show'); });
        const c = [...document.querySelectorAll('[data-card-design] .wama-card:not(.is-batch)')].find(c => c.querySelector('.wcv3') && c.offsetHeight);
        if (c) c.scrollIntoView({block: 'center'}); }""")
    page.wait_for_timeout(500)
    page.evaluate(_CARDS_AT_REST_JS)


#: Les cards POSÉES : leurs colonnes GLISSENT vers la largeur mesurée (218 → 225 px en 0,3 s sur la file du reader,
#: 2026-12-31 ; davantage sur une machine chargée) — la même place, cinq relevés de suite, 8 s au plus.
_CARDS_AT_REST_JS = """async () => {
    const shot = () => [...document.querySelectorAll('[data-card-design] .wama-card .wcv3-sec')].map(e => {
        const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.width)].join(); }).join('|');
    let last = '', same = 0;
    for (let i = 0; i < 80 && same < 5; i++) {
        await new Promise(done => setTimeout(done, 100));
        const now = shot(); same = now === last ? same + 1 : 0; last = now;
    } }"""


def _card_layout_gestures(page, url, stored, verdict):
    """Les gestes de `check_card_layout`, dans l'ordre."""
    def cards():
        return page.evaluate(_CARDS_JS)

    def settled(act):
        """`act()`, puis la réponse du serveur posée sur les cards ; leur état."""
        with page.expect_response(lambda r: '/panel/layout' in r.url or '/profile/layout' in r.url or 'reset' in r.url):
            act()
        page.wait_for_timeout(350)
        return cards()

    def chip(key):
        return page.locator(f'.wama-card-part[data-part="{key}"] .wama-card-chip')

    def entry(key, label):
        chip(key).click()
        page.locator('.wama-card-menu').first.get_by_text(label, exact=True).click()

    def densities():
        page.locator('.wama-design-select:visible > button').first.click()

    def near(a, b, by=3):
        return all(abs(x - y) <= by for x, y in zip(a, b, strict=True))

    first = cards()
    start = first[0]['at']
    line = [key for key in start if key not in ('card_pipeline', 'card_preview')]
    head, moved = line[0], line[-1]                   # l'Entrée et les Actions : la première et la dernière

    band = page.evaluate("""() => { const b = [...document.querySelectorAll('.wcv3-processes')].find(b => b.offsetHeight); if (!b) return null;
        const flow = b.querySelector('.wcv3-proc-flow'), one = flow.querySelector('.wcv3-proc').offsetHeight, h = b.offsetHeight;
        flow.style.maxWidth = '6rem'; window.WamaCardV3.measure();
        return new Promise(done => setTimeout(() => { const tight = b.offsetHeight, unfold = b.querySelector('.wcv3-proc-unfold');
            const at = [...flow.querySelectorAll('.wcv3-proc')].map(s => s.getBoundingClientRect());
            const seen = !!unfold.offsetWidth, names = at.every((r, i) => r.width > 20 && (!i || r.left >= at[i - 1].right - 1));
            unfold.click(); const open = b.offsetHeight; unfold.click(); flow.style.maxWidth = ''; window.WamaCardV3.measure();
            done({one: one, h: h, tight: tight, seen: seen, names: names, open: open, back: b.offsetHeight}); }, 200)); }""")
    if band and band['seen']:
        verdict(band['h'] <= band['one'] + 8 and band['tight'] <= band['one'] + 8 and band['names']
                and band['open'] >= band['tight'] and band['back'] <= band['one'] + 8,
                f"la bande des étapes tient sur une ligne, à l'étroit aussi sans qu'une étape en couvre une autre, et se déplie ({band})")
    elif band:
        verdict(band['h'] <= band['one'] + 8, f"la bande des étapes tient sur une ligne ({band})")

    densities()
    page.locator('[data-card-organise]:visible').first.click()
    chip(head).wait_for(state='visible')
    shown = page.eval_on_selector_all('.wama-card-part:not([hidden])', 'els => els.map(e => e.dataset.part)')
    # Les places et les largeurs : la hauteur d'un aperçu qui finit de se charger n'est pas un geste.
    still = cards()[0]['at']
    verdict(set(start) <= set(shown) and all(near(still[key][::2], start[key][::2]) for key in start),
            f"« Organiser les cards » : une prise par part, rien ne bouge ({shown})")

    grip, target = chip(moved).bounding_box(), page.locator(f'.wama-card-part[data-part="{line[1]}"]').bounding_box()
    page.mouse.move(grip['x'] + 12, grip['y'] + 6)
    page.mouse.down()
    page.mouse.move(target['x'] + 40, target['y'] + target['height'] / 2, steps=6)
    page.mouse.move(target['x'] + 8, target['y'] + target['height'] / 2, steps=4)
    page.wait_for_timeout(100)
    said = page.locator('.wama-card-drop').inner_text()
    after = settled(page.mouse.up)
    at = after[0]['at']
    between = all(c['at'][head][0] < c['at'][moved][0] < c['at'][line[1]][0] for c in after if {head, moved, line[1]} <= set(c['at']))
    verdict(between and len(after) == len(first) and {c['design'] for c in after} == {'own'} and 'à gauche de' in said,
            f"une part glissée entre deux autres : toutes les cards suivent ({said} ; {at})")
    verdict(abs(at[moved][2] - start[moved][2]) <= 12 and set(start) <= set(at),
            f"elle garde sa largeur, aucune part ne se perd ({start[moved]} → {at[moved]})")
    verdict((stored() or {}).get('nests'), "l'agencement est gardé au compte")

    folded = settled(lambda: entry('card_state', 'Replier à son nom'))
    verdict(all('card_state' in c['at'] for c in folded) and page.evaluate(
        """() => [...document.querySelectorAll('[data-card-design="own"] .wcv3-sec--state')].filter(s => s.offsetHeight)
            .every(s => [...s.children].every(k => k.matches('.wcv3-lbl') === !!k.offsetHeight))"""),
            "repliée, il reste le nom de la part")
    settled(lambda: entry('card_state', 'Déplier'))
    gone = settled(lambda: entry('card_output', 'Retirer des cards'))
    chip(head).click()
    kept = page.locator('.wama-card-menu').first.inner_text()
    page.keyboard.press('Escape')
    back = settled(lambda: page.locator('.wama-card-organiser-bar button', has_text='Sortie').click())
    verdict(not any('card_output' in c['at'] for c in gone) and near(back[0]['at']['card_output'], at['card_output'])
            and 'Retirer' not in kept, "retirée de toutes les cards, puis remise à sa place ; l'Entrée ne se retire pas")

    wide = settled(lambda: entry('card_output', 'Plus large'))[0]['at']['card_output'][2]
    slim = settled(lambda: entry('card_output', 'Moins large'))[0]['at']['card_output'][2]
    verdict(abs(wide - at['card_output'][2] - 48) <= 6 and abs(slim - at['card_output'][2]) <= 6,
            f"sans la souris : « Plus large », « Moins large » ({at['card_output'][2]} → {wide} → {slim})")

    # Deux gestes sans attendre, sur un serveur lent : le second part de ce que le premier a donné.
    page.evaluate("""() => { const real = window.fetch; window.swiftFetch = real;
        window.fetch = (...all) => new Promise(go => setTimeout(go, 1500)).then(() => real.apply(window, all)); }""")
    entry('card_output', 'Retirer des cards')
    entry('card_settings', 'Retirer des cards')
    page.wait_for_timeout(5000)
    page.evaluate("() => { window.fetch = window.swiftFetch; }")
    both = cards()
    gone = [key for key in ('card_output', 'card_settings') if any(key in c['at'] for c in both)]
    for name in ('Sortie', 'Réglages'):
        settled(page.locator('.wama-card-organiser-bar button', has_text=name).click)
    verdict(not gone and near(cards()[0]['at']['card_output'], at['card_output'], 6),
            f"deux gestes rapprochés tiennent tous les deux (encore là : {gone})")

    page.locator('.wama-card-organiser-bar button', has_text='Terminer').click()
    page.wait_for_timeout(150)
    put_away = not page.locator('.wama-card-organiser').is_visible()
    # À la MÊME hauteur dans la section : le bord se vise là où aucune autre part ne passe.
    page.evaluate("() => document.querySelector('[data-card-design] .wama-card:not(.is-batch) .wcv3-sec--output').scrollIntoView({block: 'center'})")
    edge = page.evaluate("""() => { const c = [...document.querySelectorAll('[data-card-design] .wama-card:not(.is-batch)')].find(c => c.querySelector('.wcv3') && c.offsetHeight);
        const r = c.querySelector('.wcv3-sec--output').getBoundingClientRect(); return [r.left, r.top + r.height / 2]; }""")
    page.mouse.move(edge[0] + 25, edge[1])
    page.wait_for_timeout(150)
    page.mouse.move(edge[0], edge[1], steps=4)
    page.wait_for_timeout(150)
    page.mouse.down()
    page.mouse.move(edge[0] - 40, edge[1], steps=5)
    pulled = settled(page.mouse.up)
    now = pulled[0]['at']
    verdict(put_away and abs(now['card_output'][2] - at['card_output'][2] - 40) <= 6 and near(now[moved][::2], at[moved][::2]),
            f"prises rangées ({put_away}), une frontière se tire : deux parts se partagent leur largeur, les autres restent "
            f"({at['card_output']} → {now['card_output']} ; {at[moved]} → {now[moved]})")

    _open_cards(page, url)
    verdict(near(cards()[0]['at']['card_output'], now['card_output'], 6) and cards()[0]['design'] == 'own',
            f"au rechargement, l'agencement est là ({cards()[0]['at']})")

    densities()
    other = page.locator('.wama-design-opt[data-value]:not(.wama-design-own):visible').last
    name = other.get_attribute('data-value')
    dense = settled(other.click)
    if page.is_visible('#wamaLayoutToggle'):
        settled(lambda: page.click('#wamaLayoutToggle'))
        page.wait_for_timeout(2500)
        covered = page.locator('.wama-card-organiser').is_visible()
        # Gardé AVANT de recharger : sinon la page rechargée peut avoir été lue avant l'envoi, cadenas encore ouvert.
        settled(lambda: page.click('#wamaLayoutToggle'))
        verdict(not covered, "derrière une densité, le cadenas ne range pas l'agencement qu'on ne voit pas")
        _open_cards(page, url)
    densities()
    own = settled(page.locator('.wama-design-own:visible').first.click)
    verdict(dense[0]['design'] == name and own[0]['design'] == 'own' and near(own[0]['at']['card_output'], now['card_output'], 6),
            f"une densité passe devant, « Mon agencement » revient tel quel ({name} ; {own[0]['at']})")

    if page.is_visible('#wamaLayoutToggle'):
        settled(lambda: page.click('#wamaLayoutToggle'))
        page.wait_for_function("() => { const l = document.querySelector('.wama-card-organiser'); return l && !l.hidden; }", timeout=30000)
        settled(lambda: page.click('#wamaLayoutToggle'))
        verdict(not page.locator('.wama-card-organiser').is_visible(), "le cadenas montre les mêmes prises, et les range")
        _open_cards(page, url)

    # L'aperçu, qui vit à côté des autres parts, passe devant elles : à l'étroit il ouvre la card.
    densities()
    page.locator('[data-card-organise]:visible').first.click()
    chip('card_preview').wait_for(state='visible')
    grip, target = chip('card_preview').bounding_box(), page.locator(f'.wama-card-part[data-part="{head}"]').bounding_box()
    page.mouse.move(grip['x'] + 12, grip['y'] + 6)
    page.mouse.down()
    page.mouse.move(target['x'] + target['width'] / 2, target['y'] + target['height'] / 2, steps=6)
    page.mouse.move(target['x'] + target['width'] / 2, target['y'] + 3, steps=4)
    page.wait_for_timeout(100)
    settled(page.mouse.up)
    view = page.viewport_size
    page.set_viewport_size({'width': 420, 'height': 1400})
    _open_cards(page, url)
    slim = page.evaluate("""() => { const s = JSON.parse(document.getElementById('wama-card-layout').textContent);
        const ids = n => n.brick !== undefined ? [n.brick] : (n.rows || n.columns).flatMap(ids); return ids(s.tree); }""")
    boxes = cards()[0]['at']
    seen = [key for key in slim if key in boxes]
    verdict(seen == sorted(seen, key=lambda key: boxes[key][1]) and seen.index('card_preview') < seen.index(head) < seen.index(moved),
            f"à l'étroit, les parts sont l'une sous l'autre dans l'ordre choisi ({seen})")
    page.set_viewport_size(view)
    _open_cards(page, url)

    densities()
    page.locator('[data-card-organise]:visible').first.click()
    chip(head).wait_for(state='visible')
    last = settled(lambda: page.locator('.wama-card-organiser-bar button', has_text='Par défaut').click())
    verdict(last[0]['design'] != 'own' and not (stored() or {}).get('nests'), f"« Par défaut » rend sa densité ({last[0]['design']})")
    densities()
    page.locator(f'.wama-design-opt[data-value="{first[0]["design"]}"]:visible').click()
    page.wait_for_timeout(500)
    last = cards()
    verdict(all(near(last[0]['at'][key], start[key]) for key in start), f"la card d'avant, à l'identique ({last[0]['at']})")

    # Une page qui ne laisse rien ranger ne laisse pas davantage ranger ses cards.
    pattern, posed = re.compile(r'^' + re.escape(url) + r'(\?|$)'), []

    def close(route):
        answer = route.fetch()
        body, count = re.subn(r'"may": \{"resize": true, "move": true, "all": true\}',
                              '"may": {"resize": false, "move": false, "all": false}', answer.text())
        posed.append(count)
        route.fulfill(response=answer, body=body)

    page.route(pattern, close)
    _open_cards(page, url)
    page.evaluate("() => window.WamaCardLayout.organise(true)")
    page.wait_for_timeout(700)
    shut = page.locator('.wama-card-organiser').is_visible()
    page.unroute(pattern)
    verdict(posed == [1] and not shut, f"une page qui ne laisse rien ranger ne montre aucune prise sur ses cards (posée {posed})")


#: La partition de l'emplacement `slot` : la note choisie (ses classes de hauteur et de rang, posées
#: par abcjs), ce qui a le focus, l'horloge du transport.
_SCORE_STATE_JS = """(slot) => {
    const zone = document.querySelector('[data-capture-slot="' + slot + '"]');
    const s = zone && zone.querySelector('.abcjs-note_selected');
    const a = document.activeElement;
    return {chosen: s ? (s.getAttribute('class').match(/abcjs-(p-?\\d+|n\\d+)/g) || []).join(',') : null,
            inBrick: !!(zone && a && a !== document.body && zone.contains(a)),
            // Le temps de l'AXE (`_AXIS_SPY_JS`), pas l'horloge affichée : → avance d'un pas de 1/30 s
            // depuis le 2026-11-15, que l'affichage au dixième ne montrait pas (faux rouge du 16/11).
            clock: (window.__wamaAxes || [])[0] ? window.__wamaAxes[0].time().toFixed(4)
                : ((document.querySelector('.wama-transport-clock') || {}).textContent || '')};
}"""


def check_score_keys(page_hook=None):
    """La PARTITION au clavier (2026-10-29, relevé par Fabien : « à chaque fois que je modifiais la
    hauteur d'une note ou sa position rythmique, la sélection s'interrompait ») — (ok, détail).

    Sur la première surface témoin qui porte une partition MODIFIABLE (`score_view` dont une version
    n'est pas lue) : un clic choisit une note ; ↑ trois fois la monte de trois degrés — chaque geste
    regrave la partition, la note choisie et le clavier restent à la brique ; le pas forcé à la
    croche, − puis → la décalent, sans que le transport prenne → ; Échap la quitte, et → revient
    alors au transport. Rien n'est enregistré (les gestes restent des modifications locales), le
    témoin est retiré en sortie. `page_hook(page)` : posé avant l'ouverture (contre-épreuve)."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    def editable_score(slot):
        versions = slot.options.get('versions') or [{'role': slot.options.get('role')}]
        return slot.brick == 'score_view' and any(not v.get('role') for v in versions)

    surfaces, _refused = _witness_surfaces()
    found = sorted(((s, slot) for s in surfaces for slot in s.slots if editable_score(slot)),
                   key=lambda pair: pair[0].id)
    if not found:
        raise SkipScenario("aucune surface témoin ne porte une partition modifiable")
    surface, slot = found[0]
    token, uid = _test_session_key(surface.app), _test_account_id(surface.app)
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    verdicts = []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    sessions_before = _session_keys()
    try:
        with witness_guard(surface, 'score_keys'):
            pk = _in_plain_thread(mount_witness, surface, uid)
            url = BASE_URL.rstrip('/') + reverse('common:surface', args=[surface.app, surface.key, pk])
            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    context.add_cookies(_cookie(token))
                    context.add_init_script(_AXIS_SPY_JS)
                    page = context.new_page()
                    page.set_default_timeout(10000)
                    errors = []
                    page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                    if page_hook:
                        page_hook(page)
                    page.goto(url, wait_until='load', timeout=45000)
                    page.wait_for_selector('.grid-stack-item .abcjs-note', timeout=20000)
                    page.wait_for_timeout(1500)
                    page.evaluate(_TAG_SLOTS_JS)
                    state = lambda: page.evaluate(_SCORE_STATE_JS, slot.id)

                    def press(key, settle=700):
                        page.keyboard.press(key)
                        page.wait_for_timeout(settle)
                        return state()

                    def pitch(s):
                        return int(s['chosen'].split(',')[0][len('abcjs-p'):]) if s['chosen'] else None

                    try:
                        # Les notes sont des chemins SVG sous la gravure : le clic se fait au point.
                        box = page.locator(f'[data-capture-slot="{slot.id}"] .abcjs-note').nth(2).bounding_box()
                        page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
                        page.wait_for_timeout(600)
                        s0 = state()
                        verdict(s0['chosen'] and s0['inBrick'], f"un clic choisit une note, le clavier va à la brique ({s0})")
                        s = s0
                        for _ in range(3):
                            s = press('ArrowUp')
                        verdict(pitch(s0) is not None and pitch(s) == pitch(s0) + 3 and s['inBrick'],
                                f"↑ trois fois : trois degrés, la note reste choisie ({s0['chosen']} → {s['chosen']})")
                        press('4')
                        press('Minus')
                        s1 = press('ArrowRight')
                        verdict(s1['chosen'] and s1['inBrick'] and s1['clock'] == s['clock'],
                                f"pas croche, − puis → : la note reste choisie, le transport n'a pas pris → "
                                f"({s['clock']} → {s1['clock']})")
                        s2 = press('Escape')
                        verdict(not s2['chosen'], f"Échap quitte la note ({s2['chosen']})")
                        s3 = press('ArrowRight')
                        verdict(s3['clock'] != s2['clock'], f"sans note choisie, → revient au transport ({s2['clock']} → {s3['clock']})")
                    except Exception as error:
                        verdict(False, f"geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:200]}")
                    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
                    verdict(not shown, f"aucune erreur JS ({shown[:3]})")
                finally:
                    browser.close()
    finally:
        _drop_new_sessions(sessions_before)
    failed = [text for ok, text in verdicts if not ok]
    detail = f"{surface.id} : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
    return (not failed), detail + (f" — ÉCHECS : {failed}" if failed else '')


#: L'image et ses zones : l'outil actif, la zone choisie et les zones retirées (liste des objets),
#: le zoom affiché.
_IMAGE_STATE_JS = """() => {
    const tool = document.querySelector('.wama-brick-tools [data-tool].active');
    const rows = [...document.querySelectorAll('.wama-object-row')];
    return {tool: tool ? tool.dataset.tool : null,
            selected: rows.findIndex(r => r.classList.contains('is-selected')),
            removed: rows.filter(r => r.classList.contains('is-removed')).length,
            zoom: (document.querySelector('.wama-brick-zoom') || {}).textContent || ''};
}"""


def check_image_boxes_keys(page_hook=None):
    """L'IMAGE ET SES ZONES au clavier (2026-10-29, étape 3 du clavier commun : aucun scénario ne
    rejouait ses touches) — (ok, détail).

    Sur la première surface témoin qui porte l'image et la liste de ses objets : une zone choisie
    dans la liste puis touchée dans l'image ; N passe à l'outil « Ajouter », Échap revient à la
    sélection et quitte la zone ; Suppr retire la zone choisie, R la rétablit ; F rend l'image
    entière ; un clic HORS de l'image lui retire la main (N n'y fait plus rien). Rien n'est
    enregistré (les écritures de la page sont refusées), le témoin est retiré en sortie.
    `page_hook(page)` : contre-épreuve."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from .ui_smoke_layout import BLOCK_WRITES

    surfaces, _refused = _witness_surfaces()
    found = sorted((s for s in surfaces if {'image_boxes', 'object_list'} <= {slot.brick for slot in s.slots}),
                   key=lambda s: s.id)
    if not found:
        raise SkipScenario("aucune surface témoin ne porte l'image et la liste de ses objets")
    surface = found[0]
    image = next(slot for slot in surface.slots if slot.brick == 'image_boxes')
    token, uid = _test_session_key(surface.app), _test_account_id(surface.app)
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    verdicts = []

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    sessions_before = _session_keys()
    try:
        with witness_guard(surface, 'image_keys'):
            pk = _in_plain_thread(mount_witness, surface, uid)
            url = BASE_URL.rstrip('/') + reverse('common:surface', args=[surface.app, surface.key, pk])
            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    context.add_cookies(_cookie(token))
                    context.add_init_script(BLOCK_WRITES)
                    page = context.new_page()
                    page.set_default_timeout(10000)
                    errors = []
                    page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                    if page_hook:
                        page_hook(page)
                    page.goto(url, wait_until='load', timeout=45000)
                    page.wait_for_selector('.wama-object-row', timeout=20000)
                    page.wait_for_timeout(1500)
                    page.evaluate(_TAG_SLOTS_JS)
                    state = lambda: page.evaluate(_IMAGE_STATE_JS)
                    canvas = page.locator(f'[data-capture-slot="{image.id}"] canvas')

                    def press(key):
                        page.keyboard.press(key)
                        page.wait_for_timeout(300)
                        return state()

                    def take_zone():
                        # La liste choisit la zone et la centre ; le clic au centre de l'image la
                        # rechoisit et donne la main à l'image.
                        page.locator('.wama-object-row').first.click()
                        page.wait_for_timeout(400)
                        box = canvas.bounding_box()
                        page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
                        page.wait_for_timeout(300)
                        return state()

                    try:
                        fitted = state()['zoom']
                        s0 = take_zone()
                        verdict(s0['selected'] == 0 and s0['tool'] == 'select', f"une zone choisie, outil Sélection ({s0})")
                        s = press('n')
                        verdict(s['tool'] == 'add', f"N : outil Ajouter ({s['tool']})")
                        s = press('Escape')
                        verdict(s['tool'] == 'select' and s['selected'] < 0,
                                f"Échap : outil Sélection, la zone quittée ({s['tool']}, {s['selected']})")
                        s0 = take_zone()
                        s = press('Delete')
                        verdict(s['removed'] == s0['removed'] + 1, f"Suppr retire la zone ({s0['removed']} → {s['removed']})")
                        s = press('r')
                        verdict(s['removed'] == s0['removed'], f"R la rétablit ({s['removed']})")
                        box = canvas.bounding_box()
                        page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
                        page.mouse.wheel(0, -400)
                        page.wait_for_timeout(300)
                        zoomed = state()['zoom']
                        s = press('f')
                        verdict(zoomed != fitted and s['zoom'] == fitted,
                                f"F : l'image entière ({fitted} → molette {zoomed} → {s['zoom']})")
                        page.locator('.wama-objects-summary').click()
                        page.wait_for_timeout(300)
                        s = press('n')
                        verdict(s['tool'] == 'select', f"un clic hors de l'image lui retire la main : N n'y fait rien ({s['tool']})")
                        # Un bouton de la brique cliqué prend le focus ; le clic dans l'image le lui
                        # reprend (le canvas se focalise), et la main avec.
                        page.locator(f'[data-capture-slot="{image.id}"] [data-act="fit"]').click()
                        box = canvas.bounding_box()
                        page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
                        page.wait_for_timeout(300)
                        focus = page.evaluate("() => document.activeElement.tagName")
                        s = press('n')
                        verdict(s['tool'] == 'add', f"après un bouton (focus : {focus}), un clic dans l'image lui rend la main : N ({s['tool']})")
                        press('Escape')
                        # L'infobulle d'un outil dit SA touche, lue au registre (`Shortcut.targets`,
                        # 2026-10-29) — la brique ne l'écrit plus.
                        add = page.locator(f'[data-capture-slot="{image.id}"] [data-tool="add"]')
                        add.hover()
                        page.wait_for_timeout(200)
                        title = add.get_attribute('title') or ''
                        verdict(title == 'Ajouter une zone (N)',
                                f"l'infobulle de l'outil dit sa touche, lue au registre ({title!r})")
                    except Exception as error:
                        verdict(False, f"geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:200]}")
                    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
                    verdict(not shown, f"aucune erreur JS ({shown[:3]})")
                finally:
                    browser.close()
    finally:
        _drop_new_sessions(sessions_before)
    failed = [text for ok, text in verdicts if not ok]
    detail = f"{surface.id} : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
    return (not failed), detail + (f" — ÉCHECS : {failed}" if failed else '')


#: Les briques qui ATTACHENT un média à l'axe (un transport avec sa source, une vue vidéo) — lues
#: aux emplacements déclarés : le scénario ne nomme aucune app.
def _carries_medium(slot) -> bool:
    if slot.brick == 'video_view':
        return True
    if slot.brick == 'image_boxes' and (slot.options or {}).get('video'):
        return True                   # la brique des zones pose sa vidéo sur l'axe (2026-11-15)
    return slot.brick == 'media_transport' and (slot.options or {}).get('media') is not False


#: L'axe de la page, sans rien ajouter au code servi : `WamaAxis.create` est enveloppé AVANT que
#: le module ne se charge, et chaque axe créé est retenu.
_AXIS_SPY_JS = """(() => { let held;
    Object.defineProperty(window, 'WamaAxis', {configurable: true, get() { return held; },
        set(v) { const create = v.create;
                 v.create = function (o) { const a = create(o); (window.__wamaAxes = window.__wamaAxes || []).push(a); return a; };
                 held = v; }}); })()"""

_AXIS_STATE_JS = """() => { const a = (window.__wamaAxes || [])[0];
    if (!a) return null;
    const legend = document.querySelector('.wama-brick-chart .u-legend .u-series:first-child .u-value');
    return {time: a.time(), playing: a.playing(), duration: a.duration(),
            media: a.medias().map(m => ({tag: m.tagName, t: m.currentTime, paused: m.paused,
                                         ready: m.readyState})),
            legend: legend ? legend.textContent : null}; }"""


#: L'image que montre la brique des zones d'une vidéo (dite par son étiquette), les lignes de la
#: liste des objets et, parmi elles, les zones ajoutées à la main — lues sur la page.
_VIDEO_ZONES_JS = """() => {
    const label = (document.querySelector('.wama-image-tools .wama-brick-zoom') || {}).textContent || '';
    const at = /image (\\d+)/.exec(label);
    return {frame: at ? Number(at[1]) : -1,
            rows: document.querySelectorAll('.wama-object-row').length,
            manual: document.querySelectorAll('.wama-object-row.is-manual').length,
            removed: document.querySelectorAll('.wama-object-row.is-removed').length}; }"""


def check_axis_follow(page_hook=None):
    """L'axe est la SEULE horloge (2026-11-02) : sur chaque surface dont une brique attache un média,
    le média SUIT l'axe — posé au temps de l'axe, audible et à moins d'un seuil de recalage pendant
    la lecture, arrêté au temps de l'axe à la pause, muet et recalé en arrière ; les courbes disent
    l'échantillon le plus proche de l'instant joué ; zéro erreur JS. (ok, détail)"""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    surfaces, refused = _witness_surfaces()
    surfaces = [s for s in surfaces if any(_carries_medium(slot) for slot in s.slots)]
    if not surfaces:
        raise SkipScenario("aucune surface à témoin n'attache de média à l'axe")
    verdicts, sessions_before = [], _session_keys()

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    with ExitStack() as guards:
        for guard in witness_guards(surfaces, 'axis'):
            guards.enter_context(guard)
        plan = []
        for surface in surfaces:
            token, uid = _test_session_key(surface.app), _test_account_id(surface.app)
            if not (token and uid):
                verdict(False, f"{surface.id} : aucun compte de test")
                continue
            plan.append((surface, token, _in_plain_thread(mount_witness, surface, uid)))
        with sync_playwright() as p:
            # Une lecture lancée par la sonde n'est pas un geste : sans ce drapeau, le navigateur
            # la refuserait et l'on mesurerait la politique de lecture automatique.
            browser = p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
            try:
                for surface, token, pk in plan:
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    try:
                        _axis_gestures(context, token, surface, pk, verdict, reverse, page_hook)
                    except Exception as error:
                        verdict(False, f"{surface.id} : {type(error).__name__} — {str(error)[:200]}")
                    finally:
                        context.close()
            finally:
                browser.close()
    _drop_new_sessions(sessions_before)
    failed = [text for ok, text in verdicts if not ok]
    detail = (f"{len(plan)} surface(s) : {', '.join(s.id for s, _t, _p in plan)} — "
              f"{len(verdicts) - len(failed)}/{len(verdicts)} gestes")
    return (not failed), detail + (f" — ÉCHECS : {failed}" if failed else '')


def _axis_gestures(context, token, surface, pk, verdict, reverse, page_hook=None):
    context.add_cookies(_cookie(token))
    context.add_init_script(_AXIS_SPY_JS)
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
    page.on('console', lambda m: errors.append(f'console: {console_text(m)}') if m.type == 'error' else None)
    url = BASE_URL.rstrip('/') + reverse('common:surface', args=[surface.app, surface.key, pk])
    page.goto(url, wait_until='load', timeout=45000)
    page.wait_for_selector('.grid-stack-item .wama-brick-body', timeout=20000)
    page.wait_for_function("() => (window.__wamaAxes || []).length && window.__wamaAxes[0].medias().length",
                           timeout=15000)
    if page_hook:
        page_hook(page)
    state = lambda: page.evaluate(_AXIS_STATE_JS)
    sid = surface.id

    # ① Posé : chaque média va au temps de l'axe.
    page.evaluate("() => window.__wamaAxes[0].seek(0.6)")
    page.wait_for_timeout(1200)
    s = state()
    verdict(all(abs(m['t'] - 0.6) < 0.05 for m in s['media']),
            f"{sid} : chaque média posé au temps de l'axe ({[round(m['t'], 3) for m in s['media']]})")

    # ② La lecture : l'axe avance en temps réel, le média joue et reste à moins d'un seuil.
    page.evaluate("() => window.__wamaAxes[0].seek(0)")
    page.wait_for_timeout(500)
    page.evaluate("() => window.__wamaAxes[0].play()")
    started = page.evaluate("() => performance.now()")
    samples = []
    for _ in range(12):
        page.wait_for_timeout(100)
        sample = state()
        # Un témoin dure 2 s : un échantillon pris après sa fin mesurerait la fin du média.
        if sample['duration'] and sample['time'] > sample['duration'] - 0.3:
            break
        samples.append(sample)
    elapsed = (page.evaluate("() => performance.now()") - started) / 1000
    page.evaluate("() => window.__wamaAxes[0].pause()")
    walked = samples[-1]['time']
    verdict(abs(walked - elapsed) < 0.35 * elapsed,
            f"{sid} : l'axe avance en temps réel ({walked:.2f} s pour {elapsed:.2f} s)")
    settled = samples[4:]
    drifts = [abs(m['t'] - x['time']) for x in settled for m in x['media']]
    verdict(drifts and max(drifts) < 0.15,
            f"{sid} : le média suit l'axe à moins du seuil de recalage (écart max "
            f"{max(drifts or [0]) * 1000:.0f} ms)")
    verdict(all(not m['paused'] for x in settled for m in x['media']),
            f"{sid} : le média JOUE pendant la lecture (audible)")

    # ③ La pause : tout s'arrête, le média au temps de l'axe.
    page.wait_for_timeout(600)
    s = state()
    verdict(not s['playing'] and all(m['paused'] and abs(m['t'] - s['time']) < 0.05 for m in s['media']),
            f"{sid} : à la pause, l'axe s'arrête et le média se pose à son temps "
            f"({s['time']:.3f} / {[round(m['t'], 3) for m in s['media']]})")

    # ④ En arrière : le média se tait et suit l'axe.
    page.evaluate("() => { const a = window.__wamaAxes[0]; a.seek(1.6); a.shuttle(-1); }")
    page.wait_for_timeout(600)
    s = state()
    page.evaluate("() => window.__wamaAxes[0].shuttle(0)")
    verdict(s['time'] < 1.5 and all(m['paused'] and abs(m['t'] - s['time']) < 0.25 for m in s['media']),
            f"{sid} : en arrière, le média se tait et suit ({s['time']:.3f} / "
            f"{[round(m['t'], 3) for m in s['media']]})")

    # ④bis L'onde du lecteur commun, quand la surface la montre (la partition du composer) : un clic
    # PENDANT la lecture, juste après son départ, y amène l'axe (il était recalé là où était l'axe —
    # revérification du 2026-11-02). Le bouton lecture du lecteur n'est pas montré sur une surface
    # (largeur nulle, mesuré) : les commandes sont celles du transport.
    wave = page.locator('.wama-transport-wave canvas')
    if wave.count() and wave.first.is_visible():
        page.evaluate("() => { const a = window.__wamaAxes[0]; a.seek(0); a.play(); }")
        page.wait_for_timeout(250)
        box = wave.first.bounding_box()
        page.mouse.click(box['x'] + box['width'] * 0.6, box['y'] + box['height'] / 2)
        page.wait_for_timeout(300)
        s = state()
        expected = 0.6 * (s['duration'] or 0)
        verdict(s['time'] > expected - 0.05 and all(abs(m['t'] - s['time']) < 0.15 for m in s['media']),
                f"{sid} : un clic dans l'onde pendant la lecture y amène l'axe (≈ {expected:.2f} s → "
                f"{s['time']:.3f} / {[round(m['t'], 3) for m in s['media']]})")
        page.evaluate("() => window.__wamaAxes[0].pause()")

    # ⑤ Les courbes : l'échantillon le plus proche de l'instant joué.
    if page.locator('.wama-brick-chart .u-legend').count():
        page.evaluate("() => window.__wamaAxes[0].seek(1.0)")
        page.wait_for_timeout(500)
        s = state()
        shown = float((s['legend'] or 'nan').split()[0].replace(',', '.'))
        verdict(abs(shown - 1.0) < 0.2, f"{sid} : la légende dit l'échantillon le plus proche de 1,0 s ({s['legend']})")

    # ⑥ Les zones d'une vidéo (2026-11-15, la page de correction d'une vidéo) : la brique montre
    # celles de l'image PRÉSENTÉE, et la liste des objets la suit — lu sur la vidéo témoin, dont
    # le document dit les objets de chaque image (`witness_video_objects`).
    if page.locator('.wama-brick-image.is-video').count():
        from .ui_smoke import (WITNESS_VIDEO_RATE, WITNESS_VIDEO_SECOND_OBJECT_UNTIL,
                               witness_video_objects)
        zones = lambda: page.evaluate(_VIDEO_ZONES_JS)
        early, late = 3, WITNESS_VIDEO_SECOND_OBJECT_UNTIL + 6
        for index in (early, late):
            # Le milieu de l'image : un instant posé sur sa frontière peut montrer la voisine.
            page.evaluate("t => window.__wamaAxes[0].seek(t)", (index + 0.5) / WITNESS_VIDEO_RATE)
            page.wait_for_timeout(900)
            z = zones()
            expected = len(witness_video_objects(index))
            verdict(z['frame'] == index and z['rows'] == expected,
                    f"{sid} : posée sur l'image {index}, la brique montre SES zones et la liste "
                    f"ses {expected} objet(s) (image {z['frame']}, {z['rows']} ligne(s))")
        # Un geste d'édition arrête la lecture : la correction porte l'image arrêtée.
        page.evaluate("() => { const a = window.__wamaAxes[0]; a.seek(0.2); a.play(); }")
        page.wait_for_timeout(400)
        page.locator('.wama-image-tools [data-tool="add"]').click()
        canvas = page.locator('.wama-brick-image.is-video canvas')
        box = canvas.bounding_box()
        page.mouse.move(box['x'] + box['width'] * 0.3, box['y'] + box['height'] * 0.3)
        page.mouse.down()
        page.mouse.move(box['x'] + box['width'] * 0.45, box['y'] + box['height'] * 0.5, steps=4)
        page.mouse.up()
        page.wait_for_timeout(500)
        s, z = state(), zones()
        verdict(not s['playing'] and z['manual'] == 1,
                f"{sid} : tracer une zone arrête la lecture, la zone ajoutée est sur l'image "
                f"arrêtée (lecture : {s['playing']}, image {z['frame']}, {z['manual']} ajout "
                f"montré)")
        page.keyboard.press('Escape')

        # ⑦ TOUTE LA SÉQUENCE (2026-11-15) : la portée prise d'office sur une vidéo, ✕ sur un objet
        # détecté le retire de toutes les images où il est — UN geste, donc UN cran : annuler le
        # rend partout, rétablir le reprend partout ; ↺ le rétablit sur toute la séquence.
        def at(index):
            page.evaluate("t => window.__wamaAxes[0].seek(t)", (index + 0.5) / WITNESS_VIDEO_RATE)
            page.wait_for_timeout(900)
            return zones()

        def history(keys):
            page.locator('.wama-surface-title').click()        # hors de tout champ et de l'image
            page.keyboard.press(keys)
            page.wait_for_timeout(500)

        scope = page.locator('.wama-image-tools [data-scope="sequence"]')
        verdict(scope.count() == 1 and 'active' in (scope.get_attribute('class') or ''),
                f"{sid} : la portée « toute la séquence » est prise d'office sur une vidéo")
        at(early)
        page.locator('.wama-object-row [data-act="remove"]').first.click()
        page.wait_for_timeout(1200)
        here, there = zones()['removed'], at(late)['removed']
        verdict(here == 1 and there == 1,
                f"{sid} : ✕ sur un objet le retire sur toute la séquence (image {early} : {here} "
                f"retiré, image {late} : {there})")
        history('Control+z')
        undone = (zones()['removed'], at(early)['removed'])
        verdict(undone == (0, 0), f"{sid} : annuler rend l'objet sur toutes ses images, en un cran {undone}")
        history('Control+Shift+z')
        redone = (zones()['removed'], at(late)['removed'])
        verdict(redone == (1, 1), f"{sid} : rétablir (historique) le retire de nouveau partout {redone}")
        page.locator('.wama-object-row.is-removed [data-act="restore"]').first.click()
        page.wait_for_timeout(1200)
        restored = (zones()['removed'], at(early)['removed'])
        verdict(restored == (0, 0), f"{sid} : ↺ rétablit l'objet sur toute la séquence {restored}")
        scope.click()
        page.wait_for_timeout(200)
        page.locator('.wama-object-row [data-act="remove"]').first.click()
        page.wait_for_timeout(600)
        alone = (zones()['removed'], at(late)['removed'])
        verdict(alone == (1, 0), f"{sid} : la portée rendue, ✕ ne retire que sur l'image montrée {alone}")

        # ⑧ Les VERSIONS d'une correction (2026-11-16) : chaque enregistrement qui change la couche
        # de corrections en garde une, que la brique « Versions » liste ; « Reprendre » charge une
        # version dans la page — un geste d'édition, que l'annulation défait. Sur la surface qui
        # pose la brique ; le témoin, et ses révisions avec lui, part en sortie.
        versions = page.locator('.wama-brick-revisions')
        if versions.count():
            rows = lambda: page.locator('.wama-revision-row').count()

            def save():
                # Plus de bouton « Enregistrer » (2026-12-21) : chaque geste part en base après une
                # pause — on attend que la page ait fini d'enregistrer.
                page.wait_for_timeout(1000)
                page.wait_for_function(
                    "() => !document.querySelector('.wama-surface-status[data-kind=\"dirty\"],"
                    " .wama-surface-status[data-kind=\"busy\"]')",
                    timeout=15000)
                page.wait_for_timeout(500)
                # Fini ne veut pas dire réussi (relecture du 2026-12-21) : un enregistrement refusé
                # laisse « error », et le scénario lirait l'état d'avant comme celui d'après.
                failed = page.locator('.wama-surface-status[data-kind="error"]')
                if failed.count():
                    raise AssertionError(f"enregistrement refusé : {failed.first.inner_text()}")

            before = rows()
            save()                                 # version 1 : un objet retiré sur l'image `early`
            first = rows()
            scope.click()                                       # la portée reprise : toute la séquence
            page.wait_for_timeout(200)
            at(early)
            page.locator('.wama-object-row:not(.is-removed) [data-act="remove"]').first.click()
            page.wait_for_timeout(1200)
            save()
            second, wide = rows(), zones()['removed']
            verdict((before, first, second) == (0, 1, 2),
                    f"{sid} : chaque enregistrement qui change les corrections garde une version "
                    f"({before} → {first} → {second})")
            page.locator('.wama-revision-row button[data-number="1"]').click()
            page.wait_for_timeout(1200)
            taken = (zones()['removed'], at(late)['removed'])
            verdict(wide == 2 and taken == (1, 0),
                    f"{sid} : « Reprendre » la version 1 rend l'état de son enregistrement "
                    f"(image {early} : {wide} retirés → {taken[0]}, image {late} : {taken[1]})")
            history('Control+z')
            back = at(early)['removed']
            verdict(back == 2, f"{sid} : annuler défait la reprise ({back} retirés sur l'image {early})")

        # ⑨ SUIVRE UN OBJET DÉSIGNÉ (2026-11-16) : « Désigner un objet », un clic dans le média —
        # la brique des zones rend le point, la brique du suivi pose le curseur et lit des
        # PROPOSITIONS ; acceptées, elles entrent dans les corrections en un cran ; refusées, rien.
        # La boucle serveur est tenue par le scénario (les deux routes de geste que la surface
        # déclare, lues à la page) : aucun modèle n'est chargé.
        routes = page.evaluate("() => JSON.parse(document.getElementById('wama-surface-config')"
                               ".textContent).routes || {}")
        if page.locator('.wama-brick-tracking').count() and routes.get('track_cursor'):
            import json as _json
            asked = {'targets': [], 'stopped': 0}

            def cursor(route):
                body = _json.loads(route.request.post_data or '{}')
                if body.get('enabled') is False:
                    asked['stopped'] += 1
                else:
                    asked['targets'] = body.get('targets') or []
                route.fulfill(json={'ok': True, 'running': True, 'started': True})

            def results(route):
                since = int(route.request.url.split('since=')[-1])
                found = [{'id': n, 'target': t['id'], 'done': True,
                          'frames': [{'i': t['i'], 'box': [20, 20, 70, 80]},
                                     {'i': t['i'] + 1, 'box': [22, 20, 72, 80]}]}
                         for n, t in enumerate(asked['targets'])]
                route.fulfill(json={'next': len(found), 'running': False,
                                    'results': found[since:] if since >= 0 else []})

            page.route('**' + routes['track_cursor'], cursor)
            page.route('**' + routes['track_results'] + '*', results)
            # Le bouton est LÀ OÙ ON REGARDE (2026-12-04) : dans les outils de l'image, à l'écran à
            # l'ouverture — Fabien ne trouvait pas celui du panneau, sous la ligne de flottaison.
            pick = page.locator('.wama-image-tools [data-pick="object_tracking"]')
            canvas = page.locator('.wama-brick-image.is-video canvas')
            page.evaluate("() => document.querySelector('.wama-surface-title').scrollIntoView()")
            place = pick.bounding_box() if pick.count() else None
            verdict(place and place['y'] + place['height'] < page.viewport_size['height'] and pick.is_enabled()
                    and 'Désigner' in pick.inner_text(),
                    f"{sid} : « Désigner un objet » est dans les outils de l'image, à l'écran ({place})")
            armed = lambda: ['active' in (b.get_attribute('class') or '') for b in
                             (pick, page.locator('.wama-brick-tracking [data-tracking="pick"]'))]
            pick.click()
            on = armed()
            page.keyboard.press('Escape')
            page.wait_for_timeout(200)
            verdict(on == [True, True] and armed() == [False, False],
                    f"{sid} : désigner se prend aux deux boutons, Échap y renonce des deux côtés ({on} → {armed()})")

            def designate():
                pick.click()
                box = canvas.bounding_box()
                page.mouse.click(box['x'] + box['width'] * 0.5, box['y'] + box['height'] * 0.5)
                page.wait_for_timeout(2600)
                return page.locator('.wama-tracking-row .wama-tracking-text').all_inner_texts()

            base = at(early)['manual']
            rows_said = designate()
            sent = asked['targets'][:1]
            verdict(len(sent) == 1 and sent[0]['i'] == early and len(sent[0]['point']) == 2
                    and rows_said and '2 images' in rows_said[0],
                    f"{sid} : désigner un objet pose le curseur sur l'image montrée et montre sa "
                    f"proposition ({sent}, {rows_said})")
            page.locator('.wama-tracking-row [data-act="accept"]').first.click()
            page.wait_for_timeout(600)
            accepted = (zones()['manual'], at(early + 1)['manual'])
            verdict(accepted[0] == base + 1 and accepted[1] >= 1 and not page.locator('.wama-tracking-row').count(),
                    f"{sid} : accepter ajoute ses zones aux corrections, image par image "
                    f"({base} → {accepted[0]} ajout sur l'image {early}, {accepted[1]} sur la suivante)")
            history('Control+z')
            undone = at(early)['manual']
            verdict(undone == base, f"{sid} : annuler retire l'objet accepté de toutes ses images, en un cran ({undone})")
            designate()
            page.locator('.wama-tracking-row [data-act="refuse"]').first.click()
            page.wait_for_timeout(600)
            verdict(zones()['manual'] == base and asked['stopped'] >= 1,
                    f"{sid} : refuser n'ajoute rien, et le suivi est arrêté quand plus rien n'est attendu "
                    f"({zones()['manual']} ajout, {asked['stopped']} arrêt(s))")
            page.unroute('**' + routes['track_cursor'])
            page.unroute('**' + routes['track_results'] + '*')

    shown = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    verdict(not shown, f"{sid} : aucune erreur JS ({shown[:3]})")


#: La hauteur de chaque panneau de la page (id d'emplacement → pixels), et celle de la page.
_PANEL_HEIGHTS_JS = """() => { const out = {};
    const lay = window.WamaLayout && window.WamaLayout.page(), at = lay ? lay.places() : {};
    document.querySelectorAll('[data-panel]').forEach(el => {
        const id = el.dataset.panel; if (at[id]) out[id] = el.offsetHeight; });
    return out; }"""

#: Au-delà, un panneau du volet n'est plus « à la hauteur de son contenu » : il s'emballe.
PANEL_HEIGHT_LIMIT = 4000


def check_panel_fit(page_hook=None):
    """Un panneau glissé dans le VOLET prend la hauteur de son contenu — ET S'Y TIENT (2026-11-16,
    relevé par Fabien : le panneau « Suivi d'objet », placé dans le volet droit, « s'est mis à
    s'allonger sans fin » — sa liste remplissait le panneau sous une marge basse, chaque mesure
    l'allongeait). (ok, détail).

    Sur CHAQUE surface à témoin, TOUS ses emplacements placés dans la colonne du volet (la
    disposition du compte de test, rendue telle qu'elle était en sortie) : la hauteur de chaque
    panneau est lue deux fois à deux secondes d'écart — elle ne bouge plus, et reste sous
    `PANEL_HEIGHT_LIMIT`. Aucune brique nommée : une brique neuve y passe sans une ligne."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.surfaces import ROW_HEIGHT, clean_layout
    from wama.common.utils.user_settings import (clear_user_app_settings, get_user_app_setting,
                                                 save_user_app_settings)

    surfaces, _refused = _witness_surfaces()
    if not surfaces:
        raise SkipScenario("aucune surface à témoin")
    verdicts, sessions_before = [], _session_keys()

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    def account(uid):
        from django.contrib.auth import get_user_model
        return get_user_model().objects.get(pk=uid)

    def all_in_panel(surface, uid):
        """Pose la disposition « tout dans le volet » ; rend celle d'avant."""
        name = f'surface_layout.{surface.key}'
        before = get_user_app_setting(account(uid), surface.app, name)
        places, row = {}, 0
        for slot in surface.slots:
            places[slot.id] = {'x': 0, 'y': row, 'w': 1, 'h': slot.h, 'zone': 'panel'}
            row += slot.h
        save_user_app_settings(account(uid), surface.app,
                               {name: clean_layout(surface, {'slots': places, 'frozen': True,
                                                             'row_height': ROW_HEIGHT})})
        return name, before

    def put_back(surface, uid, name, before):
        if before is None:
            clear_user_app_settings(account(uid), surface.app, [name])
        else:
            save_user_app_settings(account(uid), surface.app, {name: before})

    with ExitStack() as guards:
        for guard in witness_guards(surfaces, 'panel_fit'):
            guards.enter_context(guard)
        # Le plan AVANT le navigateur : la base ne se lit pas depuis sa boucle.
        plan = []
        for surface in surfaces:
            token, uid = _test_session_key(surface.app), _test_account_id(surface.app)
            if not (token and uid):
                verdict(False, f"{surface.id} : aucun compte de test")
                continue
            pk = _in_plain_thread(mount_witness, surface, uid)
            name, before = _in_plain_thread(all_in_panel, surface, uid)
            plan.append((surface, token, uid, pk, name, before))
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    for surface, token, _uid, pk, _name, _before in plan:
                        context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                        try:
                            context.add_cookies(_cookie(token))
                            page = context.new_page()
                            if page_hook:
                                page_hook(page)
                            url = BASE_URL.rstrip('/') + reverse(
                                'common:surface', args=[surface.app, surface.key, pk])
                            page.goto(url, wait_until='load', timeout=45000)
                            _avatar_here(page)
                            # Les panneaux ARRIVÉS et vus : le premier `.grid-stack-item` de la page est une section
                            # du volet gauche, repliée ou non (2026-12-29 : 0/8, il attendait qu'elle se montre).
                            page.wait_for_function(f"() => Object.values(({_PANEL_HEIGHTS_JS})()).some(h => h > 0)", timeout=20000)
                            page.wait_for_timeout(2500)
                            first = page.evaluate(_PANEL_HEIGHTS_JS)
                            page.wait_for_timeout(2000)
                            second = page.evaluate(_PANEL_HEIGHTS_JS)
                            moving = sorted(k for k in second if second[k] != first.get(k))
                            tall = sorted(k for k, h in second.items() if h > PANEL_HEIGHT_LIMIT)
                            verdict(second and not moving and not tall,
                                    f"{surface.id} : {len(second)} panneau(x) dans le volet, hauteur "
                                    f"stable (qui bouge : {moving or 'aucun'} ; démesuré : "
                                    f"{tall or 'aucun'})")
                        except Exception as error:
                            verdict(False, f"{surface.id} : {type(error).__name__} — {str(error)[:160]}")
                        finally:
                            context.close()
                finally:
                    browser.close()
        finally:
            for surface, _token, uid, _pk, name, before in plan:
                _in_plain_thread(put_back, surface, uid, name, before)
    _drop_new_sessions(sessions_before)
    failed = [text for ok, text in verdicts if not ok]
    detail = f"{len(verdicts)} surface(s) — {len(verdicts) - len(failed)}/{len(verdicts)}"
    return (not failed), detail + (f" — ÉCHECS : {failed}" if failed else '')


def _output_fed(surface) -> list:
    """Les réglages de la page (`Surface.page_settings`) qui se lisent sur la SORTIE de l'élément
    (`options_from`, `variants_from`), dans TOUS les schémas déclarés de l'app — ceux que le scénario
    joue. Aucune app nommée."""
    from wama.common.utils.param_schema import _pget, declared_param_schemas
    names, found = set(surface.page_settings()), {}
    for schema in ((declared_param_schemas(surface.app) or {}).get('schemas') or {}).values():
        for p in schema:
            if _pget(p, 'name') in names and (_pget(p, 'options_from') or _pget(p, 'variants_from')):
                found.setdefault(_pget(p, 'name'), p)
    return list(found.values())


#: Ce que montre la brique des réglages, par réglage lu sur la sortie : sa forme, ses choix (cases,
#: lignes ou repères), l'unité de sa valeur et l'échelle de sa piste (une plage).
_FED_FIELDS_JS = """(names) => { const out = {};
    const host = document.querySelector('.wama-brick-settings');
    if (!host) return null;
    names.forEach(name => {
        const hidden = host.querySelector(`[name="${name}"], [data-param="${name}"]`);
        const id = hidden && hidden.id;
        const interval = id && host.querySelector(`[data-interval-for="${id}"]`);
        const multi = id && host.querySelector(`[data-multiselect-for="${id}"]`);
        const mapping = id && host.querySelector(`[data-mapping-for="${id}"]`);
        out[name] = interval ? {kind: 'interval', choices: interval.querySelectorAll('.wama-interval-marks i').length,
                                unit: interval.getAttribute('data-value-unit') || '',
                                scale: interval.getAttribute('data-scale') || '', id: id}
                  : multi ? {kind: 'multiselect', id: id,
                             choices: multi.querySelectorAll('input[data-multiselect-value]').length}
                  : mapping ? {kind: 'mapping', id: id,
                               choices: mapping.querySelectorAll('[data-mapping-row]').length}
                  : {kind: hidden ? 'other' : 'absent', choices: 0};
    });
    return out; }"""

#: Le GESTE de chaque forme, dit comme un geste : la poignée basse d'une plage posée plus loin sur la
#: piste, la première case changée, le premier curseur d'une correspondance bougé. Rend la valeur du
#: champ avant et après — celle que la brique enregistre.
_FED_GESTURE_JS = """([id, kind]) => {
    const hidden = document.getElementById(id), before = hidden.value;
    const say = (el, name) => el.dispatchEvent(new Event(name, {bubbles: true}));
    if (kind === 'interval') {
        const low = document.querySelector(`[data-interval-for="${id}"] .wama-interval-low`);
        low.value = String(0.6 * Number(low.max)); say(low, 'input'); say(low, 'change');
    } else if (kind === 'multiselect') {
        document.querySelector(`[data-multiselect-for="${id}"] input[data-multiselect-value]`).click();
    } else {
        const input = document.querySelector(`[data-mapping-for="${id}"] [data-mapping-row] input`);
        input.value = String(Number(input.value) === Number(input.max) ? input.min : input.max);
        say(input, 'input'); say(input, 'change');
    }
    return [before, hidden.value]; }"""


def _stored(model, pk, name):
    return getattr(model.objects.get(pk=pk), name)


def _unmetric_depth(model, pk, port):
    """La sortie `port` de l'élément témoin, repassée en profondeur NON métrique — ce que rendrait un
    modèle qui ne mesure pas en mètres (la variante « positions » d'une plage)."""
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.utils import detections
    item = model.objects.get(pk=pk)
    pipeline = pipeline_of(item)
    for spec in pipeline.ordered():
        if spec.outputs and any(o.key == port for o in pipeline._ports(spec)[1]):
            stored = getattr(item, spec.outputs[0], None)
            if stored:
                doc = detections.read(stored.path)
                doc['depth_metric'] = False
                detections.write(stored.path, doc)


#: Comment obtenir l'AUTRE variante d'un réglage, par la propriété de sortie dont elle dépend
#: (`Param.variants_from`). Une propriété sans entrée ici rougit : jamais une variante sautée en silence.
_VARIANT_GESTURES = {'depth_unit': _unmetric_depth}


def _open_fed_page(page, url, names):
    """La page ouverte, sa brique des réglages rendue — ce que montre chaque réglage de `names`."""
    page.goto(url, wait_until='load', timeout=45000)
    page.wait_for_selector('.wama-brick-settings [data-settings]', timeout=20000)
    page.wait_for_timeout(1500)
    return page.evaluate(_FED_FIELDS_JS, names) or {}


def _output_settings_on(context, token, surface, pk, fed, faults, played, reverse):
    """Une surface ouverte sur son témoin. Chaque réglage lu sur la sortie montre ses choix et reçoit
    un GESTE, enregistré par la route commune des réglages tel que la page le lit ; puis, la sortie
    changée, un réglage à variantes se montre dans l'unité de l'autre."""
    from wama.common.surface_views import _settings_url
    context.add_cookies(_cookie(token))
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
    page.on('console', lambda m: errors.append(f'console: {console_text(m)}') if m.type == 'error' else None)
    url = BASE_URL.rstrip('/') + reverse('common:surface', args=[surface.app, surface.key, pk])
    save_path = _settings_url(surface.app, pk)
    names = [p['name'] for p in fed]
    shown = _open_fed_page(page, url, names)
    model = surface.model_class()
    for p in fed:
        field, who = shown.get(p['name']) or {}, f"{surface.id} : « {p['name']} »"
        # Un réglage SANS contrôle (`other`) montre son message vide : aucun choix.
        if not field.get('choices'):
            faults.append(f"{who} ne montre aucun choix de la sortie ({field})")
            continue
        if field['kind'] != p['type']:
            faults.append(f"{who} déclaré {p['type']}, rendu {field['kind']}")
            continue
        if field['kind'] == 'interval' and (field['scale'], field['unit']) != (
                p.get('scale') or '', (p.get('unit') or '') if p.get('variants') else ''):
            faults.append(f"{who} : piste {field}, déclarée {p.get('scale')!r} en {p.get('unit')!r}")
        with page.expect_response(lambda r: r.request.method == 'POST' and save_path in r.url,
                                  timeout=15000) as saved:
            before, after = page.evaluate(_FED_GESTURE_JS, [field['id'], field['kind']])
        stored = _in_plain_thread(_stored, model, pk, p['name'])
        if before == after or not saved.value.ok or stored != json.loads(after):
            faults.append(f"{who} : geste non enregistré tel quel (HTTP {saved.value.status}, avant "
                          f"{before}, posté {after}, en base {stored})")
        played.append(f"{surface.id}:{p['name']}")
    for p in (p for p in fed if p.get('variants')):
        source, who = p['variants_from'], f"{surface.id} : « {p['name']} »"
        change = _VARIANT_GESTURES.get(source['property'])
        if change is None:
            faults.append(f"{who} : aucun geste ne produit la variante de « {source['property']} »")
            continue
        _in_plain_thread(change, model, pk, source['port'])
        again = _open_fed_page(page, url, [p['name']]).get(p['name']) or {}
        expected = {v.get('unit') or '' for v in p['variants'].values()} - {p.get('unit') or ''}
        if again.get('unit') not in expected or not again.get('choices'):
            faults.append(f"{who} ne passe pas à sa variante ({again}, attendu une unité parmi "
                          f"{sorted(expected)})")
        played.append(f"{surface.id}:{p['name']} (variante)")
    errors = [e for e in errors if not any(t in e for t in IGNORED_CONSOLE)]
    if errors:
        faults.append(f"{surface.id} : erreurs JS {errors[:3]}")


def check_surface_output_settings():
    """Sur chaque surface à témoin, les réglages lus sur la SORTIE de l'élément (2026-12-02 : libellés,
    seuils, couleurs, tailles, plage de profondeur de l'anonymizer) — (ok, détail). Le témoin porte le
    document QUALIFIÉ à côté du document brut (`detections:qualified`) ; rien n'est lancé, témoins
    retirés en sortie."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    surfaces, refused = _witness_surfaces()
    targets = [(s, fed) for s in surfaces for fed in [_output_fed(s)] if fed]
    if not targets:
        raise SkipScenario("aucune surface à témoin ne déclare de réglage lu sur la sortie")
    faults, played = list(refused), []
    sessions_before = _session_keys()
    with ExitStack() as guards:
        cleaned = [guards.enter_context(guard)
                   for guard in witness_guards([s for s, _fed in targets], 'output_settings')]
        plan = []
        for surface, fed in targets:
            token, uid = _test_session_key(surface.app), _test_account_id(surface.app)
            if not (token and uid):
                faults.append(f"{surface.id} : aucun compte de test disponible")
                continue
            try:
                plan.append((surface, fed, token, _in_plain_thread(mount_witness, surface, uid)))
            except Exception as error:
                faults.append(str(error))
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                for surface, fed, token, pk in plan:
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    try:
                        _output_settings_on(context, token, surface, pk, fed, faults, played, reverse)
                    except Exception as error:
                        faults.append(f"{surface.id} : {type(error).__name__} — {str(error)[:200]}")
                    finally:
                        context.close()
            finally:
                browser.close()
    _drop_new_sessions(sessions_before)
    if faults:
        return False, ' ; '.join(faults)[:1500]
    return True, (f"{len(played)} geste(s) joués et relus en base : {', '.join(played)} ; "
                  f"{sum(_total_nettoye(c) for c in cleaned)} objet(s) témoin(s) retiré(s)")


def register_surface_scenarios():
    """Les scénarios communs des surfaces (vignettes de briques, disposition, clavier) — aucun GPU."""
    from wama.common.services.nightly_tests import register

    register(
        id='common.surface_output_settings', app='common', stage='ui',
        description=("Surfaces : chaque réglage lu sur la SORTIE de l'élément (libellés, seuils par "
                     "classe, couleurs, tailles, plage de profondeur) montre ses choix et reçoit un "
                     "geste, relu en base tel que la page l'a posté ; la sortie changée, une plage à "
                     "variantes passe à l'autre unité — aucune tâche lancée, témoins retirés"),
        run=lambda ctx: check_surface_output_settings(),
        timeout_s=240, vram_gb=0.0,
    )

    register(
        id='common.ui_bricks_capture', app='common', stage='ui',
        description=("Surfaces : chaque page d'édition déclarée s'ouvre sur son élément témoin "
                     "sans erreur JS, et chaque brique y est capturée — les vignettes du "
                     "catalogue des briques UI (aucune tâche lancée, témoins retirés en sortie)"),
        run=lambda ctx: capture_brick_thumbnails(),
        timeout_s=300, vram_gb=0.0,
    )
    register(
        id='common.axis_follow', app='common', stage='ui',
        description=("Axe de temps, SEULE horloge (2026-11-02) : sur chaque surface dont une brique "
                     "attache un média, le média suit l'axe — posé à son temps, audible et à moins "
                     "du seuil de recalage en lecture, arrêté à son temps à la pause, muet et recalé "
                     "en arrière ; les courbes disent l'échantillon le plus proche ; zéro erreur JS"),
        run=lambda ctx: check_axis_follow(),
        timeout_s=240, vram_gb=0.0,
    )
    register(
        id='common.surface_panel_fit', app='common', stage='ui',
        description=("Surfaces : chaque panneau placé dans le volet droit prend la hauteur de son "
                     "contenu et s'y TIENT — sur chaque surface à témoin, tous ses emplacements "
                     "dans la colonne du volet, hauteurs lues deux fois (aucune qui bouge, aucune "
                     "démesurée)"),
        run=lambda ctx: check_panel_fit(),
        timeout_s=300, vram_gb=0.0,
    )
    register(
        id='common.surface_layout', app='common', stage='ui',
        description=("Surfaces : la disposition s'ouvre verrouillée, se rend modifiable, se garde "
                     "par compte — un panneau passé dans la colonne du volet garde sa zone —, se "
                     "FIGE (deux zones immobiles, rendu fini, survit au rechargement) et revient à "
                     "la disposition déclarée ; une colonne sur téléphone sans rien réécrire"),
        run=lambda ctx: check_surface_layout(),
        timeout_s=240, vram_gb=0.0,
    )
    register(
        id='common.surface_stack', app='common', stage='ui',
        description=("Surfaces : deux panneaux IMBRIQUÉS en une brique composée (les mêmes briques, gardé par compte), "
                     "épinglé en bas puis à gauche (entre l'en-tête et le pied, la page s'en "
                     "écarte), rendu tel quel au rechargement ; la tête descendue garde "
                     "l'épinglage ; détacher rend deux panneaux ; « Dans la page » désépingle ; "
                     "figée, la brique composée reste épinglée sans outils d'atelier ; « Disposition par "
                     "défaut » défait les compositions et garde l'épinglage ; téléphone : la colonne "
                     "reste dans la page ; après CHAQUE geste, rien d'épinglé sous l'en-tête, le "
                     "pied ou un volet, aucune brique écrasée — une brique composée épinglée retouchée garde "
                     "sa bande ; « à côté » sur une ligne ; GLISSER à la souris : au bord, à côté, "
                     "rendu à la page, imbriqué — sur le bord droit d'une brique de la page (côte à "
                     "côte) et en son centre (dessous) —, chacun annoncé avant le lâcher ; les mêmes "
                     "places AU CLAVIER, d'une flèche à l'autre ; tout le centre en une brique composée, "
                     "seul son cadre défile"),
        run=lambda ctx: check_surface_nests(),
        timeout_s=300, vram_gb=0.0,
    )
    register(
        id='common.surface_palette', app='common', stage='ui',
        description=("Palette des briques d'une page d'édition : disposition modifiable, elle propose "
                     "une brique que la page ne déclare pas mais peut porter ; un clic la pose, "
                     "montée et gardée par compte ; elle reste au rechargement ; sa croix la retire "
                     "et la palette la repropose ; un GLISSER sur la page la repose, avec la même "
                     "grammaire qu'un panneau (bord intérieur d'une brique : côte à côte ; son "
                     "centre : dessous ; zone d'un bord : épinglée), annoncée avant le lâcher ; "
                     "« Disposition par défaut » la retire"),
        run=lambda ctx: check_surface_palette(),
        timeout_s=240, vram_gb=0.0,
    )
    register(
        id='common.panel_layout', app='common', stage='ui',
        description=("Volet d'une page en briques : ouvert tel qu'avant (ni grille ni ses "
                     "fichiers), le cadenas en fait une colonne de panneaux gardée par compte ; une "
                     "section masquée retire son panneau sans quitter la page et revient à son rang "
                     "(aperçu puis infos, dans les deux ordres) ; épinglé en bas entre le pied et le "
                     "volet, gardé au rechargement et par « Disposition par défaut » ; « Dans la "
                     "page » le rend ; dans une AUTRE FENÊTRE puis de retour à son rang ; la "
                     "croix d'un titre le RETIRE (garé, gardé), la PALETTE le remet d'un clic puis "
                     "d'un glisser, « Par défaut » le ramène ; figé "
                     "puis rechargé, le volet d'avant"),
        run=lambda ctx: check_panel_layout(),
        timeout_s=240, vram_gb=0.0,
    )
    register(
        id='common.direct_tab', app='common', stage='ui',
        description=("Page « Direct », premier onglet de toute app : la card d'entrée la suit (le même "
                     "élément), la file la récupère ; sur une app à domaines, la card du domaine "
                     "montré seule ; « Ajouter » depuis Direct y reste et sélectionne la card créée ; "
                     "rechargée, la page rouvre Direct"),
        run=lambda ctx: check_direct_tab(),
        timeout_s=240, vram_gb=0.0,
    )
    register(
        id='common.centre_layout', app='common', stage='ui',
        description=("Centre des pages d'apps en briques : ouvert tel qu'avant, le cadenas fait de "
                     "la card d'entrée, de la progression, de la barre de file et de la file des "
                     "panneaux, dans l'ordre de la page ; la recherche garde sa file ; la file en "
                     "tête gardée par compte et au rechargement ; une section du volet passe dans "
                     "la grille ; l'autre onglet de domaine montre ses briques et rend les autres "
                     "à leur rang ; « Disposition par défaut », puis figée : la page d'avant"),
        run=lambda ctx: check_centre_layout(),
        timeout_s=300, vram_gb=0.0,
    )
    from .ui_smoke import discoverable_pages
    for label, path, key in discoverable_pages():
        register(
            id=f'{key}.layout', app=label, stage='ui',
            description=(f"Agencement de la page {label} : les mêmes gestes au centre, dans le volet et de "
                         f"l'un à l'autre — entre deux briques, dedans, à côté selon la LARGEUR de la brique, en "
                         f"onglets, repliée —, annoncés, sans rien perdre ni recouvrir ; « Par défaut » rend la page"),
            run=(lambda a=label, p=path: (lambda ctx: check_page_layout(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )
        register(
            id=f'{key}.card_layout', app=label, stage='ui',
            description=(f"Cards de la file {label} : organisées sur une, toutes suivent — une part glissée, repliée, "
                         f"retirée, remise, une frontière tirée —, gardées par compte ; une densité passe devant "
                         f"sans rien perdre ; la bande des étapes sur une ligne ; « Par défaut » rend la card"),
            run=(lambda a=label, p=path: (lambda ctx: check_card_layout(a, p)))(),
            timeout_s=120, vram_gb=0.0,
        )
    # Les pages du MENU qui se rangent (2026-12-30, étape ② du portage) : chacune est mesurée par le scénario des
    # catalogues ; les gestes de la disposition, qui sont communs, se jouent sur UN catalogue, et sur une page de
    # chaque autre composition du centre (trois minutes chacune : pas dix-sept fois les mêmes).
    register(
        id='common.catalog_layout', app='common', stage='ui',
        description=("Catalogues en briques : sur chaque page du menu qui le déclare, une brique par partie et rien "
                     "dehors, chacune entière ; déplacée, elle se garde au rechargement ; le filtre, l'inspecteur "
                     "et « Par défaut » y marchent encore"),
        run=lambda ctx: check_catalog_layout(),
        timeout_s=700, vram_gb=0.0,
    )
    register(
        id='common.brick_sections', app='common', stage='ui',
        description=("Sections d'une brique : sur deux apps et une page de liste, une poignée, les flèches et la souris les "
                     "rangent, gardées par compte et pour l'élément suivant, aucun réglage perdu ; « Par défaut » les rend"),
        run=lambda ctx: check_brick_sections(),
        timeout_s=300, vram_gb=0.0,
    )
    # Une page par composition : celle qui s'ouvre d'elle-même avant celle qui s'ouvre sur un élément.
    rows = sorted((row for row in _arranged_pages() if row[0]['access'] != 'admin'), key=lambda row: not row[2])
    played = {'catalog_grid' in row[0]['centre'] or row[0]['centre']: row for row in reversed(rows)}
    for page, key, path in played.values():
        register(
            id=f"common.{page['key']}.layout", app='common', stage='ui',
            description=(f"Agencement de la page « {page['label']} » : les mêmes gestes que sur la page d'une app, pour "
                         f"toute page dont la zone centrale contient les mêmes briques"),
            run=(lambda k=key, p=path, e=page: (lambda ctx: check_page_layout(k, p, entry=e)))(),
            timeout_s=420, vram_gb=0.0,
        )
    register(
        id='common.shared_editing', app='common', stage='ui',
        description=("Édition à plusieurs, sur chaque page d'édition déclarée, à deux comptes : la présence de l'autre, "
                     "son écriture qui arrive seule à sa couleur, l'accepter, remettre l'ancien, et le même passage écrit "
                     "par les deux — montré, choisi, jamais écrasé (témoins partagés puis retirés)"),
        run=lambda ctx: check_shared_editing(),
        timeout_s=600, vram_gb=0.0,
    )
    register(
        id='common.page_controls', app='common', stage='ui',
        description=("Contrôles de page de l'en-tête : le cadenas et l'aide ; la bulle du premier "
                     "passage sous le cadenas, une fois par compte ; « ? » ouvre l'aide, "
                     "qui liste les raccourcis des briques de la page (file, inspecteur, "
                     "visionneuse) et la disposition, mais pas tapé dans un champ ; le cadenas "
                     "met son bandeau dans l'en-tête à la place du logo, les gestes dessous sans "
                     "prendre le pointeur ; « Figer » le referme et le garde ; les sections de "
                     "l'explorateur ont une seule allure ; plein écran de la zone centrale et "
                     "disposition par défaut depuis l'en-tête ; une page sans "
                     "volet a le cadenas de son explorateur, et l'aide de ses seules briques"),
        run=lambda ctx: check_page_controls(),
        timeout_s=300, vram_gb=0.0,
    )
    register(
        id='common.brick_keys', app='common', stage='ui',
        description=("Touches d'une brique réglées par un compte, sur la page des briques : un "
                     "clic puis la frappe, gardée au compte et montrée ; Échap annule ; une touche "
                     "qu'une autre brique de la même page prend est dite sur les deux, une autre "
                     "frappe lève le conflit ; « Rétablir » retire le réglage"),
        run=lambda ctx: check_brick_keys(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id='common.score_keys', app='common', stage='ui',
        description=("Partition au clavier : un clic choisit une note, ↑ trois fois la monte de "
                     "trois degrés sans la perdre (chaque geste regrave la partition), − puis → la "
                     "décalent sans que le transport prenne → ; Échap la quitte et → revient au "
                     "transport (rien d'enregistré, témoin retiré)"),
        run=lambda ctx: check_score_keys(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id='common.image_keys', app='common', stage='ui',
        description=("Image et zones au clavier : N (outil Ajouter), Échap (sélection), Suppr "
                     "retire la zone choisie, R la rétablit, F l'image entière après un zoom ; un "
                     "clic hors de l'image lui retire la main, un clic dedans la lui rend ; "
                     "l'infobulle d'un outil dit sa touche, lue au registre "
                     "(écritures refusées, témoin retiré)"),
        run=lambda ctx: check_image_boxes_keys(),
        timeout_s=180, vram_gb=0.0,
    )
