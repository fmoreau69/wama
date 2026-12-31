"""Scénarios nocturnes `ui` — le VOLET de réglages reflète la card sélectionnée, puis la FILE.

Né du portage du 2026-10-11 (volets de l'avatarizer, du synthesizer et de l'enhancer rendus du
schéma, `WamaParams.render(context:'panel')`). La règle du volet droit est celle de Fabien :
aucune sélection = réglages de la FILE, card sélectionnée = réglages de la CARD. Aucun test Python
ne la voit — elle vit dans le navigateur, entre le rendu du volet, ses options chargées après coup
et l'applicateur de l'inspecteur. Et elle casse SANS erreur : le 2026-10-11, une liste du
catalogue liée deux fois retombait sur « auto » au lieu de la valeur mémorisée (corrigé à la
brique, `wama-params.js`), et rien ne l'a dit avant une sonde.

CE QU'IL MESURE, sans connaître aucun schéma : les champs GÉNÉRÉS du volet (`[data-param]`).
  1. relevé du volet avant toute sélection (réglages de file) ;
  2. sélection d'une card : chaque champ qui a son pendant dans le ⚙ de la card (lecteur commun
     `WamaInspector.gearValues`) en montre la valeur ;
  3. désélection par le ✕ : le volet revient à son relevé ;
  4. la même card choisie AVANT que les listes de modèles arrivent (page rechargée, leur réponse
     retenue — 2026-12-26) : elle est choisie aussitôt, les réglages du volet attendent, inertes,
     puis montrent les siens ; Échap rend le relevé ;
  5. la même card quand les listes ÉCHOUENT (2026-12-27) : chaque menu garde sa valeur enregistrée, montrée
     et renvoyée telle quelle ;
  6. un réglage touché puis une AUTRE card choisie aussitôt (2026-12-27) : elle n'attend pas ; la première,
     re-choisie, attend sa réponse, si longue soit-elle ; les boutons du volet agissent encore, sa card rendue à
     neuf, et un menu qu'on y avait ouvert le reste ; et le modèle qu'un mode remplace part à la bonne card ;
  7. un LOT choisi après une card montre les réglages de ses cards, pas ceux d'avant (2026-12-27).

Un second scénario, `<app>.setting_history` (2026-12-27), change POUR DE VRAI un réglage de la card témoin :
l'historique du volet dit « avant → après » ; l'étape qui le lit, déjà faite, dit pourquoi elle est périmée ; ↶ rend
la valeur, au volet aussi, et l'étape est de nouveau à jour.
⚠ Le premier ne MODIFIE aucun réglage : changer un champ du volet écrirait les préférences du compte de
test chez les apps qui enregistrent au geste. La card témoin porte donc les réglages de file —
la mesure dit qu'une valeur est APPLIQUÉE et RENDUE, pas qu'elle diffère. Le cas « card ≠ file »
a été mesuré au portage par une sonde qui posait les colonnes en base.

Module à part d'`ui_smoke.py` (même raison qu'`ui_smoke_states`) ; il en réutilise les briques et
ne redéfinit rien. ⚠ Tout l'ORM est HORS du contexte Playwright (`SynchronousOnlyOperation`).
"""
from .ui_smoke import (BASE_URL, PAGE_ROOT_JS, _clic_de_deselection, _exiger_la_page, _garde_de_montage, _in_plain_thread,
                       _monter_un_lot, _motif_skip, _test_session_key, _total_nettoye,
                       discoverable_apps, discoverable_pages)
from .ui_smoke_matching import _cookie

#: Les champs générés du volet droit et leur valeur, normalisée (case → 'true'/'false').
JS_PANEL = """() => {
    const host = document.getElementById('wama-right-panel');
    if (!host) return null;
    const out = {};
    host.querySelectorAll('[data-param]').forEach(el => {
        // Les réglages d'un AUTRE domaine de la page (`[data-domain-settings]` masqué par
        // `WamaModes.showDomain`) ne sont pas montrés : deux domaines nomment leurs champs pareil,
        // le dernier du document écrasait celui qu'on regarde (imager_01, 2026-11-16).
        const scope = el.closest('[data-domain-settings]');
        if (scope && scope.style.display === 'none') return;
        const name = el.getAttribute('data-param');
        if (el.type === 'radio') { if (el.checked) out[name] = el.value; return; }
        out[name] = el.type === 'checkbox' ? String(el.checked) : String(el.value);
    });
    return out;
}"""

#: Les multi-sélections COMPACTES du volet (longue liste, 2026-12-03) dont les étiquettes ne sont pas
#: exactement ce que porte leur champ : l'écran dirait autre chose que ce qui sera enregistré.
JS_COMPACT_DRIFT = """() => Array.from(
    document.querySelectorAll('#wama-right-panel [data-multiselect-for].is-compact')).map(box => {
        const field = document.getElementById(box.getAttribute('data-multiselect-for'));
        const kept = JSON.parse((field && field.value) || '[]').slice().sort();
        const shown = Array.from(box.querySelectorAll('[data-multiselect-remove]')).map(b =>
            document.getElementById(b.getAttribute('data-multiselect-remove'))
                .getAttribute('data-multiselect-value')).sort();
        return JSON.stringify(kept) === JSON.stringify(shown) ? null
            : (field && field.getAttribute('data-param')) + ' : montre ' + shown + ', porte ' + kept;
    }).filter(Boolean)"""

#: Sélectionne la première card visible (lot déplié comme le ferait son chevron) par un clic DOM
#: sur la card elle-même — la délégation remonte par `closest`, la card n'est pas une zone ignorée.
#: Rend l'id et ce que le ⚙ de la card dit des champs du volet.
JS_SELECT = """(names) => {
    document.querySelectorAll('.batch-group .collapse').forEach(c => c.classList.add('show'));
    const visible = e => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4; };
    const card = Array.from((document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card[data-id]:not(.is-batch)'))
                      .find(visible);
    if (!card) return null;
    const gear = window.WamaInspector && window.WamaInspector.gearValues
        ? window.WamaInspector.gearValues(card, names) : {};
    card.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
    return {id: card.dataset.id, gear: gear};
}"""


#: Le live sert en DEBUG depuis `/mnt/d` : une page de file y dépasse 45 s (mesuré le 11/10, 9 délais
#: sur 23 au premier passage). La mesure porte sur le volet, pas sur la vitesse de la page.
PAGE_TIMEOUT_MS = 90000


def _evaluate(page, script, arg=None):
    """`page.evaluate`, relu (trois fois au plus) si la page s'est rechargée sous la mesure — le montage d'un
    lot et certaines files rechargent la page (« Execution context was destroyed », 7 sur 23 au
    premier passage). Ce n'est pas un défaut du volet : on attend la page neuve et on relit."""
    for attempt in range(3):
        try:
            return page.evaluate(script, arg) if arg is not None else page.evaluate(script)
        except Exception as exc:
            if not _reloaded(exc) or attempt == 2:
                raise
            page.wait_for_load_state('networkidle', timeout=PAGE_TIMEOUT_MS)
            page.wait_for_timeout(2000)


def _reloaded(exc) -> bool:
    """La page s'est-elle rechargée sous la mesure ? (et non : le volet est-il faux)."""
    return 'context was destroyed' in str(exc)


def _same(shown, expected) -> bool:
    """Même valeur, à la forme près : `1` / `1.0`, `True` / `true`."""
    a, b = str(shown).strip().lower(), str(expected).strip().lower()
    if a == b:
        return True
    try:
        return float(a) == float(b)
    except ValueError:
        return False


#: Clique la card `id`, son lot déplié ; faux si elle n'est pas là (ou pas encore chargée).
JS_CLICK_CARD = """(id) => {
    const card = """ + PAGE_ROOT_JS + """.querySelector('.wama-card[data-id="' + id + '"]:not(.is-batch):not(.wama-card-shell)');
    if (!card) return false;
    const fold = card.closest('.batch-group .collapse');
    if (fold) fold.classList.add('show');
    card.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
    return true;
}"""

JS_CHOSEN = """(id) => { const c = document.querySelector('.inspector-selected');
                       return !!(c && c.dataset.id === id); }"""
#: Un menu du volet attend-il encore sa liste ? (`_wpSole` se pose à chaque remplissage)
JS_LISTS_AWAITED = """() => Array.from(document.querySelectorAll('#wama-right-panel select'))
    .some(s => s._wpOptionsBound && s._wpSole === undefined)"""
JS_INERT = "() => !!document.querySelector('#wama-right-panel [inert]')"


def _early_selection(page, url, card_id, gear, before):
    """(faute, mesuré) — la card choisie pendant que les listes de modèles arrivent. `mesuré` : faux si
    la page n'en demande aucune."""
    from django.urls import reverse
    options = reverse('model_manager:api_model_options')
    held, freed = [], []

    def asked(address):
        return address.split('?')[0].endswith(options)

    page.route(asked, lambda route: route.continue_() if freed else held.append(route))
    try:
        page.goto(url, wait_until='load', timeout=PAGE_TIMEOUT_MS)
        for _ in range(40):
            clicked = held and _evaluate(page, JS_CLICK_CARD, card_id)
            if clicked:
                break
            page.wait_for_timeout(250)
        if not held:
            return '', False
        if not clicked:
            return f"card #{card_id} pas encore dans la file après 10 s (page rechargée)", True
        page.wait_for_timeout(300)
        if not _evaluate(page, JS_CHOSEN, card_id):
            return f"card #{card_id} cliquée avant ses listes : elle n'est pas choisie aussitôt", True
        awaited, inert = _evaluate(page, JS_LISTS_AWAITED), _evaluate(page, JS_INERT)
    finally:
        freed.append(True)             # relâchées AVANT `unroute`, qui les relâcherait lui-même (« already handled »)
        for route in held:
            route.continue_()
        page.unroute(asked)
    if not awaited:                    # les menus attendus ne sont pas ceux du volet (dépôt, assistant)
        return '', False
    if not inert:
        return f"card #{card_id} choisie avant ses listes : le volet se laisse modifier sans montrer ses réglages", True
    page.wait_for_function(f"() => !({JS_INERT})()", timeout=PAGE_TIMEOUT_MS)
    page.wait_for_timeout(1500)
    shown = _evaluate(page, JS_PANEL)
    wrong = {k: (shown.get(k), v) for k, v in gear.items() if not _same(shown.get(k), v)}
    if wrong:
        return f"card #{card_id} choisie avant ses listes : {wrong} (affiché, réglage de la card)", True
    page.keyboard.press('Escape')
    page.wait_for_timeout(1200)
    after = _evaluate(page, JS_PANEL)
    drift = {k: (after.get(k), v) for k, v in before.items() if not _same(after.get(k), v)}
    return (f"refermée : {drift} (affiché, réglages de file)" if drift else ''), True


#: Donne à la card `id`, DANS CE NAVIGATEUR, une valeur qu'aucune liste ne propose en premier, pour chaque menu
#: du volet qui attend sa liste ; rend {réglage: valeur}. Le témoin vaut souvent « auto », la première option :
#: sans cela, un menu retombé dessus paraîtrait juste.
JS_MARK_CARD = """(id) => {
    const card = """ + PAGE_ROOT_JS + """.querySelector('.wama-card[data-id="' + id + '"]:not(.is-batch):not(.wama-card-shell)');
    if (!card) return null;
    const gear = Array.from(card.querySelectorAll('.settings-btn, [data-action="settings"]')).find(b => !b.dataset.process);
    const out = {};
    document.querySelectorAll('#wama-right-panel select[data-param]').forEach(s => {
        const scope = s.closest('[data-domain-settings]');
        if (!s._wpOptionsBound || s._wpSole !== undefined || (scope && scope.style.display === 'none')) return;
        const name = s.getAttribute('data-param'), camel = name.replace(/_([a-z])/g, (_, c) => c.toUpperCase());
        [card, gear].filter(Boolean).forEach(e => [name, camel].forEach(k => {
            if (e.dataset[k] !== undefined) { e.dataset[k] = 'temoin:' + name; out[name] = 'temoin:' + name; }
        }));
    });
    return out;
}"""
#: Change UN réglage du volet hors de `marked` ; rend son nom, vide s'il n'y en a aucun. Seul ce que la personne
#: change part à la card (`WamaParams.touched`, 2026-12-27).
JS_CHANGE_ONE = """(marked) => {
    const free = Array.from(document.querySelectorAll('#wama-right-panel [data-param]')).filter(f => {
        const scope = f.closest('[data-domain-settings]');
        return !f.disabled && f.getClientRects().length && !(scope && scope.style.display === 'none')
            && !(marked || []).includes(f.getAttribute('data-param'));
    });
    const box = free.find(f => f.type === 'checkbox');
    const list = free.find(f => f.tagName === 'SELECT' && !f.multiple
                           && Array.from(f.options).some(o => !o.disabled && o.value !== f.value));
    const field = box || list;
    if (!field) return '';
    if (box) box.checked = !box.checked;
    else list.value = Array.from(list.options).find(o => !o.disabled && o.value !== list.value).value;
    field.dispatchEvent(new CustomEvent('wama:user-edit', {bubbles: true}));
    return field.getAttribute('data-param');
}"""


def _failed_lists(page, url, card_id):
    """(faute, mesuré) — les listes de modèles échouent : la card garde son modèle, montré, et un AUTRE réglage
    changé au volet ne l'emporte pas."""
    from django.urls import reverse
    options = reverse('model_manager:api_model_options')

    def asked(address):
        return address.split('?')[0].endswith(options)

    page.route(asked, lambda route: route.fulfill(status=500, json={'error': 'liste coupée par le scénario'}))
    try:
        # Au repos : les AUTRES listes (voix) sont là, seules celles qu'on coupe manquent.
        page.goto(url, wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
        for _ in range(40):
            marked = _evaluate(page, JS_MARK_CARD, card_id)
            if marked is not None:
                break
            page.wait_for_timeout(250)
        if not marked:                     # card pas encore là, ou aucun menu du volet n'attend de liste
            return '', False
        _evaluate(page, JS_CLICK_CARD, card_id)
        page.wait_for_timeout(1500)
        shown = _evaluate(page, JS_PANEL)
        wrong = {k: (shown.get(k), v) for k, v in marked.items() if shown.get(k) != v}
        if wrong:
            return f"card #{card_id}, listes en échec : {wrong} (affiché, réglage de la card)", True
        touched = []
        sent = _sent_to_card(page, card_id, lambda: touched.append(_evaluate(page, JS_CHANGE_ONE, list(marked)))
                             or touched[0])
        if touched[0] and not any(f'"{touched[0]}"' in body for body in sent):
            return (f"card #{card_id}, listes en échec : « {touched[0]} » changé au volet n'est pas parti "
                    f"({len(sent)} envoi(s))"), True
        lost = [k for k, v in marked.items() if any(f'"{k}"' in body and v not in body for body in sent)]
        if lost:
            return f"card #{card_id}, listes en échec : {lost} renvoyé(s) à une autre valeur", True
        page.keyboard.press('Escape')
        page.wait_for_timeout(1200)
        left = _evaluate(page, JS_PANEL)
        kept = [k for k, v in marked.items() if left.get(k) == v]
        return (f"card #{card_id} refermée, listes en échec : {kept} reste(nt) au volet du compte" if kept else ''), True
    finally:
        page.unroute(asked)


#: Tire une graine au volet par son 🎲, et la rend ; vide si aucun n'est offert sous le modèle de la card.
JS_DRAW_SEED = """() => {
    const hidden = b => { const s = b.closest('[data-domain-settings]'); return !!s && s.style.display === 'none'; };
    const draw = Array.from(document.querySelectorAll('#wama-right-panel .wama-seed-draw:not([disabled])')).find(b => !hidden(b));
    const field = draw && draw.parentNode.querySelector('.wama-seed-value');
    if (!field || field.disabled) return '';
    draw.click();
    return field.value;
}"""


def _sent_to_card(page, card_id, gesture):
    """Ce que `gesture()` fait envoyer à la card, intercepté : la card témoin garde ses réglages. Un geste qui
    rend faux n'a rien fait : rien n'est attendu."""
    sent = []

    def answer(route):
        if route.request.method != 'POST':
            return route.fallback()
        sent.append(route.request.post_data or '')
        route.fulfill(json={'success': True})

    def of_the_card(address):
        return f'/{card_id}/' in address

    page.route(of_the_card, answer)
    try:
        for _ in range(20 if gesture() else 0):
            if sent:
                break
            page.wait_for_timeout(250)
    finally:
        page.unroute(of_the_card)
    return sent


#: Une autre card que `id`, visible, dans l'onglet à l'écran.
JS_OTHER_CARD = """(id) => {
    const root = (document.querySelector('.tab-pane[data-domain].active') || document);
    const other = Array.from(root.querySelectorAll('.wama-card[data-id]:not(.is-batch):not(.wama-card-shell)'))
        .find(c => c.dataset.id !== id && c.getBoundingClientRect().height > 4);
    return other ? other.dataset.id : '';
}"""
#: Choisit au volet un modèle qu'aucun mode n'a ; rend l'AUTRE mode, à cliquer pour de vrai (`isTrusted`) — vide
#: si le volet n'a pas de mode qui borne une liste.
JS_OTHER_MODE = """() => {
    const panel = document.getElementById('wama-right-panel');
    const menu = Array.from(panel.querySelectorAll('select')).find(s => s._wpModeBound);
    const now = panel.querySelector('.wm-param');
    const mode = now && Array.from(panel.querySelectorAll('.wm-mode')).find(b => b.offsetParent && b.dataset.mode !== now.value);
    if (!menu || !mode) return '';
    menu.add(new Option('temoin', 'temoin:mode'));
    menu.value = 'temoin:mode';
    return mode.dataset.mode;
}"""
#: Le premier bouton d'Actions du volet atteint-il celui de la card ? Arrêté à la page : il ne lance rien.
JS_ACTION_REACHES = """() => {
    const panel = document.getElementById('wama-right-panel');
    const button = panel.querySelector('.btn-group-actions button:not([data-bs-toggle]):not(:disabled)');
    if (!button) return null;
    let reached = false;
    const stop = e => { if (panel.contains(e.target)) return; reached = true; e.preventDefault(); e.stopImmediatePropagation(); };
    window.addEventListener('click', stop, true);
    button.click();
    window.removeEventListener('click', stop, true);
    return reached;
}"""
#: Donne à la card `id`, DANS CE NAVIGATEUR, un menu déroulant dans ses boutons, et à celles que le serveur rend :
#: une card témoin n'a pas de résultat, donc pas de ⬇ ▾.
JS_GIVE_MENU = """(id) => {
    const give = card => {
        const actions = card && card.querySelector('.btn-group-actions');
        if (actions && !actions.querySelector('[data-temoin-menu]')) actions.insertAdjacentHTML('beforeend',
            '<div class="btn-group btn-group-sm" data-temoin-menu><button type="button" class="btn btn-outline-info dropdown-toggle" '
            + 'data-bs-toggle="dropdown">témoin</button><ul class="dropdown-menu"><li><a class="dropdown-item" href="#">témoin</a></li></ul></div>');
        return card;
    };
    const fetchCard = WamaApp.fetchCard;
    WamaApp.fetchCard = function () { return fetchCard.apply(this, arguments).then(give); };
    return !!give(""" + PAGE_ROOT_JS + """.querySelector('.wama-card[data-id="' + id + '"]:not(.is-batch):not(.wama-card-shell)'));
}"""
#: Le menu témoin du volet : marqué avant que la card soit rendue à neuf, relu après.
JS_MARK_MENU = "() => { document.querySelector('#wama-right-panel [data-temoin-menu]').dataset.avant = '1'; }"
JS_MENU_REPLACED = "() => !!document.querySelector('#wama-right-panel [data-temoin-menu]:not([data-avant])')"
#: Un lot dont les cards partagent un réglage (curseur, nombre, case) que le volet montre : {batch, card, field, value}.
JS_BATCH_FIELD = """() => {
    const panel = document.getElementById('wama-right-panel');
    // Un champ de l'AUTRE domaine de la page peut porter le même nom, sans être montré (`JS_PANEL`).
    const fields = Array.from(panel.querySelectorAll('input[data-param]')).filter(f => ['range', 'number', 'checkbox'].includes(f.type)
        && !(f.closest('[data-domain-settings]') || {style: {}}).style.display);
    for (const group of """ + PAGE_ROOT_JS + """.querySelectorAll('.batch-group[data-batch-id]')) {
        if (group.getBoundingClientRect().height < 4 || !group.querySelector('.batch-group-header')) continue;
        const shared = WamaInspector.sharedGearValues(group, fields.map(f => f.dataset.param));
        const field = fields.find(f => shared[f.dataset.param]);
        const card = field && group.querySelector('.wama-card[data-id]:not(.is-batch)');
        if (card) return {batch: group.dataset.batchId, card: card.dataset.id, field: field.dataset.param,
                          value: shared[field.dataset.param]};
    }
    return null;
}"""
#: Le volet montre autre chose (posé par script : rien n'est enregistré), puis le lot est choisi.
JS_BATCH_AFTER = """(at) => {
    const field = Array.from(document.querySelectorAll('#wama-right-panel input[data-param="' + at.field + '"]'))
        .find(f => !(f.closest('[data-domain-settings]') || {style: {}}).style.display);
    if (field.type === 'checkbox') field.checked = !field.checked;
    else field.value = field.value === field.min ? field.max : field.min;
    """ + PAGE_ROOT_JS + """.querySelector('.batch-group[data-batch-id="' + at.batch + '"] .batch-group-header').click();
}"""


def _batch_shows_its_cards(page):
    """(faute, mesuré) — le volet d'un lot part des réglages de ses cards, jamais de ceux qu'il montrait."""
    at = _evaluate(page, JS_BATCH_FIELD)
    if not at or not _evaluate(page, JS_CLICK_CARD, at['card']):
        return '', False
    page.wait_for_timeout(1000)
    _evaluate(page, JS_BATCH_AFTER, at)
    page.wait_for_timeout(1000)
    shown = (_evaluate(page, JS_PANEL) or {}).get(at['field'])
    if not _same(shown, at['value']):
        return (f"lot #{at['batch']} choisi : « {at['field']} » montre {shown}, la valeur d'avant, quand ses cards "
                f"ont {at['value']}"), True
    return '', True


def _menu_stays_open(page, card_id, other):
    """La faute — un menu ouvert dans les Actions du volet pendant qu'un réglage s'enregistre : la card rendue à
    neuf, il reste ouvert, sur les nouveaux boutons, et le clavier y est encore."""
    if not _evaluate(page, JS_GIVE_MENU, card_id):
        return ''
    _evaluate(page, JS_CLICK_CARD, other)          # ses boutons sont repris au volet quand on la choisit
    _evaluate(page, JS_CLICK_CARD, card_id)
    page.wait_for_timeout(500)
    menu = page.locator('#wama-right-panel [data-temoin-menu]')
    if not menu.count():
        return f"card #{card_id} : le volet ne reprend pas tous ses boutons"
    held, freed = [], []

    def of_the_card(address):
        return f'/{card_id}/' in address

    def hold(route):
        if route.request.method != 'POST':
            return route.fallback()
        return route.fulfill(json={'success': True}) if freed else held.append(route)

    page.route(of_the_card, hold)
    try:
        _evaluate(page, JS_CHANGE_ONE)
        for _ in range(20):
            if held:
                break
            page.wait_for_timeout(250)
        if not held:
            return f"card #{card_id} : un réglage touché au volet ne part pas"
        menu.locator('button').click()
        _evaluate(page, JS_MARK_MENU)
        freed.append(True)
        for route in held:
            route.fulfill(json={'success': True})
        page.wait_for_function(JS_MENU_REPLACED, timeout=PAGE_TIMEOUT_MS)
        page.wait_for_timeout(500)
        if not menu.locator('.dropdown-item').is_visible():
            return f"card #{card_id} rendue à neuf : le menu ouvert dans les Actions du volet s'est refermé"
        if not menu.locator('button').evaluate('b => b === document.activeElement'):
            return f"card #{card_id} rendue à neuf : le clavier a quitté le menu ouvert du volet"
        menu.locator('button').click()             # refermé comme on l'a ouvert
        if menu.locator('.dropdown-item').is_visible():
            return f"card #{card_id} rendue à neuf : le menu du volet ne se referme plus"
        return ''
    finally:
        page.unroute(of_the_card)


def _left_for_another(page, url, card_id):
    """(faute, mesuré) — ce qu'on quitte en choisissant une autre card : un enregistrement lent, un mode dont la
    liste n'est pas arrivée. Les envois sont interceptés, les cards témoins gardent leurs réglages."""
    from django.urls import reverse
    options = reverse('model_manager:api_model_options')
    page.goto(url, wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
    page.wait_for_timeout(1500)
    if not _evaluate(page, JS_CLICK_CARD, card_id):
        return '', False
    page.wait_for_timeout(1000)
    other = _evaluate(page, JS_OTHER_CARD, card_id)
    if not other:
        return '', False
    saves, unanswered, lists, freed = [], [], [], []

    def of_the_cards(address):
        return f'/{card_id}/' in address or f'/{other}/' in address

    def asked(address):
        return address.split('?')[0].endswith(options)

    def keep(route):
        if route.request.method != 'POST':
            return route.fallback()
        saves.append((card_id if f'/{card_id}/' in route.request.url else other, route.request.post_data or ''))
        if freed:
            return route.fulfill(json={'success': True})
        unanswered.append(route)

    page.route(of_the_cards, keep)
    try:
        _evaluate(page, JS_CHANGE_ONE)
        for _ in range(20):
            if saves:
                break
            page.wait_for_timeout(250)
        if not saves:                              # un volet qui n'enregistre pas au geste
            return '', False
        _evaluate(page, JS_CLICK_CARD, other)
        page.wait_for_timeout(300)
        if _evaluate(page, JS_INERT):
            return f"card #{other} choisie pendant que #{card_id} s'enregistre : son volet attend pour rien", True
        _evaluate(page, JS_CLICK_CARD, card_id)
        page.wait_for_timeout(6000)
        early = not _evaluate(page, JS_INERT)
        freed.append(True)
        for route in unanswered:
            route.fulfill(json={'success': True})
        if early:
            return f"card #{card_id} re-choisie avant la réponse : ses réglages d'avant se laissent modifier", True
        page.wait_for_function(f"() => !({JS_INERT})()", timeout=PAGE_TIMEOUT_MS)
        if _evaluate(page, JS_ACTION_REACHES) is False:
            return f"card #{card_id} rendue à neuf après un réglage : les boutons d'Actions du volet n'agissent plus", True
        fault = _menu_stays_open(page, card_id, other)
        if fault:
            return fault, True
        saves.clear()
        page.route(asked, lambda route: lists.append(route))
        try:
            mode = _evaluate(page, JS_OTHER_MODE)
            if mode:
                page.locator(f'#wama-right-panel .wm-mode[data-mode="{mode}"]').first.click()
                _evaluate(page, JS_CLICK_CARD, other)
                page.wait_for_timeout(800)
                for route in lists:
                    route.continue_()
                page.wait_for_function(f"() => !({JS_INERT})()", timeout=PAGE_TIMEOUT_MS)
                page.wait_for_timeout(800)
                if any(who == other for who, _ in saves):
                    return f"mode changé sur #{card_id} : enregistré sur #{other}", True
                if not saves or 'temoin:mode' in saves[-1][1]:
                    return (f"mode changé sur #{card_id}, #{other} choisie avant la liste : le modèle d'avant reste "
                            f"enregistré ({len(saves)} envoi(s))"), True
        finally:
            page.unroute(asked)
    finally:
        page.unroute(of_the_cards)
    return '', True


def _seed_drawn_is_saved(page, card_id):
    """(faute, mesuré) — un choix fait par un BOUTON du volet part à la card (2026-12-26 : le 🎲 montrait une
    graine qu'elle ne recevait pas)."""
    if not _evaluate(page, JS_CLICK_CARD, card_id):
        return '', False
    page.wait_for_timeout(1500)
    drawn = []
    sent = _sent_to_card(page, card_id, lambda: drawn.append(_evaluate(page, JS_DRAW_SEED)) or drawn[0])
    seed = drawn[0]
    if not seed:
        return '', False
    if not any(seed in body for body in sent):
        return f"card #{card_id} : graine {seed} tirée au volet, jamais envoyée ({len(sent)} envoi(s))", True
    return '', True


#: Change un réglage du volet : le premier des `names` (sinon n'importe lequel) qu'on puisse faire varier sans rien
#: choisir d'autre — une case, un nombre, une liste courte écrite au schéma. `host` : une ⚙ ouverte. Rend `{name, was}`.
JS_CHANGE = """([names, host]) => {
    host = host || '#wama-right-panel'; const named = e => e.dataset.param || e.name;
    const seen = e => e.type === 'hidden' ? false : !!(e.offsetParent && !e.disabled);
    const fields = Array.from(document.querySelectorAll(host + ' [data-param], ' + host + ' [name]')).filter(e => seen(e) && !e.closest('[inert]'));
    const mine = fields.filter(e => names.includes(named(e)));
    for (const e of mine.length ? mine : fields) {
        const name = named(e), was = e.type === 'checkbox' ? String(e.checked) : e.value;
        if (e.type === 'checkbox') e.checked = !e.checked;
        else if (e.type === 'range' || e.type === 'number') {
            const step = Number(e.step) || 1, low = e.min === '' ? 0 : Number(e.min);
            e.value = Number(e.value || low) - step >= low ? Number(e.value) - step : Number(e.value || low) + step;
        } else if (e.tagName === 'SELECT' && !e.multiple && !/model|voice|language/.test(name)) {
            const other = Array.from(e.options).find(o => o.value && !o.disabled && o.value !== e.value);
            if (!other) continue;
            e.value = other.value;
        } else continue;
        if ((e.type === 'checkbox' ? String(e.checked) : e.value) === was) continue;
        ['input', 'change'].forEach(t => e.dispatchEvent(new Event(t, {bubbles: true})));
        e.dispatchEvent(new CustomEvent('wama:user-edit', {bubbles: true}));      // un geste, pas un remplissage
        return {name: name, was: was};
    }
    return null;
}"""

JS_STEPS = """(id) => Array.from((document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card[data-id="' + id + '"] .wcv3-proc[data-process]'))
    .map(e => ({key: e.dataset.process, state: e.querySelector('.wama-status-dot').dataset.s,
                why: (e.querySelector('.wcv3-proc-why') || {}).textContent || ''}))"""


#: Le dernier geste que dit l'historique affiché au volet ('' : aucun).
JS_SAID = """(section) => { const e = document.querySelector(section + ' .wama-gesture-said');
    return e && e.offsetParent ? e.textContent : ''; }"""


#: La surface où vit la card (`enhancer.audio` a sa table), lue sur elle.
JS_SURFACE = """(id) => { const cards = Array.from((document.querySelector('.tab-pane[data-domain].active') || document)
        .querySelectorAll('.wama-card[data-id="' + id + '"]')), at = cards.map(c => WamaShare.coordonnees(c)).find(Boolean);
    return at ? at.surface : ''; }"""


def _finished_steps(app, card_id):
    """Les étapes de la card témoin, faites — comme si elle venait d'être traitée. Rend les réglages qu'elles
    lisent, et ses lignes d'avant (rendues à la fin par `_former_steps`) ; `(…, None)` sans étape."""
    from wama.common.services import process_runs
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.utils.preview_registry import PreviewRegistry
    item = PreviewRegistry.get_model(app).objects.get(pk=card_id)
    pipeline = pipeline_of(item)
    if pipeline is None:
        return [], None
    former = list(process_runs.lines(item))
    specs = pipeline.steps_to_run(item)
    for spec in specs:
        process_runs.start(item, spec.key, settings_snapshot=pipeline.snapshot(spec, item))
        process_runs.succeed(item, spec.key)
    return sorted({name for spec in specs for name in pipeline.watched_of(spec)}), former


def _former_steps(app, card_id, former):
    from wama.common.services import process_runs
    from wama.common.utils.preview_registry import PreviewRegistry
    item = PreviewRegistry.get_model(app).objects.filter(pk=card_id).first()
    if item is None or former is None:
        return
    process_runs.lines(item).delete()
    process_runs.lines(item).model.objects.bulk_create(former)


def _settled(page, url):
    """La page, chargée et à peu près au repos — une requête qui dure ne retient pas la mesure."""
    resp = page.goto(url, wait_until='load', timeout=PAGE_TIMEOUT_MS)
    try:
        page.wait_for_load_state('networkidle', timeout=20000)
    except Exception:
        pass
    return resp


def _setting_said_and_undone(page, url, app, card_id):
    """(faute, ce qui a été vu) — un réglage de la card, changé pour de vrai puis défait par ↶."""
    app = _evaluate(page, JS_SURFACE, card_id) or app
    watched, former = _in_plain_thread(_finished_steps, app, card_id)
    section = '#history-section'
    try:
        _settled(page, url)
        page.wait_for_timeout(1500)
        if not _evaluate(page, JS_CLICK_CARD, card_id):
            return '', ''
        # Ses réglages au volet : INERTE tant que ses listes n'y sont pas (un script, lui, y écrirait), puis son
        # historique d'avant, relu au serveur (2026-12-27 : 1,5 s ne suffisait pas sur un serveur qui démarre).
        page.wait_for_function("() => !(" + JS_INERT + ")()", timeout=30000)
        page.wait_for_load_state('networkidle', timeout=20000)
        known = _evaluate(page, JS_SAID, section)               # un geste d'avant ne répond pas pour celui-ci
        changed = _evaluate(page, JS_CHANGE, [watched, ''])
        if not changed:
            return '', ''
        try:
            page.wait_for_function("([s, known]) => { const said = (" + JS_SAID + ")(s); return said !== known && said.includes('→'); }",
                                   arg=[section, known], timeout=30000)
            page.wait_for_function("([id, named]) => { const steps = (" + JS_STEPS + ")(id);"
                                   " return !named || !steps.length || steps.some(s => s.state === 'STALE'); }",
                                   arg=[card_id, changed['name'] in watched], timeout=15000)     # la card se redemande après
        except Exception:
            return f"card #{card_id} : « {changed['name']} » changé au volet, l'historique ne dit pas de quoi à quoi", ''
        stale = [s for s in _evaluate(page, JS_STEPS, card_id) if s['state'] == 'STALE']
        if changed['name'] in watched and stale and not any('→' in s['why'] for s in stale):
            return f"card #{card_id} : « {changed['name']} » changé, aucune étape ne dit pourquoi elle est périmée ({stale})", ''
        page.locator(f'{section} [data-step="undo"]').click()
        try:
            page.wait_for_function("([n, was]) => { const e = Array.from(document.querySelectorAll('#wama-right-panel [data-param=\"' + n"
                                   " + '\"], #wama-right-panel [name=\"' + n + '\"]')).find(x => x.type !== 'hidden' && x.offsetParent);"
                                   " return e && (e.type === 'checkbox' ? String(e.checked) : e.value) === was; }",
                                   arg=[changed['name'], changed['was']], timeout=20000)
        except Exception:
            return f"card #{card_id} : « {changed['name']} » défait par ↶, le volet montre encore la valeur défaite", ''
        page.wait_for_timeout(1000)
        late = [s for s in _evaluate(page, JS_STEPS, card_id) if s['state'] == 'STALE' or s['why']]
        if late:
            return f"card #{card_id} : « {changed['name']} » revenu à sa valeur, l'étape reste périmée ({late})", ''
        return '', (f"« {changed['name']} » changé : dit dans l'historique"
                    + (f", {len(stale)} étape(s) disent pourquoi" if stale else '') + ', défait par ↶')
    finally:
        _in_plain_thread(_former_steps, app, card_id, former)


def check_app_panel_reflect(app: str, url_path: str, page_hook=None):
    """Card sélectionnée → ses réglages au volet ; ✕ → les réglages de file ; puis la même card choisie
    avant l'arrivée des listes. (ok, détail). `page_hook(page)` : contre-épreuve, dans ce navigateur."""
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    token = _test_session_key(app)
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    detail = ''
    with _garde_de_montage(app, 'panel_reflect') as cleaned:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1600, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                if page_hook:
                    page_hook(page)
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                resp = page.goto(url, wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
                wrong_page = _exiger_la_page(page, resp, url)
                if wrong_page:
                    return wrong_page
                page.wait_for_timeout(2000)       # options du catalogue, arrivées après coup
                before = _evaluate(page, JS_PANEL)
                if not before:
                    raise SkipScenario("aucun champ GÉNÉRÉ (`data-param`) dans le volet droit : "
                                       "volet écrit à la main, rien à mesurer ici")
                selection = _evaluate(page, JS_SELECT, list(before))
                if not selection:
                    _monter_un_lot(page, app, n=2)
                    page.goto(url, wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
                    page.wait_for_timeout(2000)
                    before = _evaluate(page, JS_PANEL)
                    selection = _evaluate(page, JS_SELECT, list(before))
                if not selection:
                    raise SkipScenario("aucune card à sélectionner, même après le montage")
                page.wait_for_timeout(1500)
                shown = _evaluate(page, JS_PANEL)
                # Une valeur VIDE du ⚙ ne porte rien à refléter : colonne nullable (le curseur de
                # qualité — vide = hériter de la cascade) ou réglage que la card ne pose pas. Le
                # volet montre alors son défaut, et c'est juste (composer, enhancer_01, 11/10).
                gear = {k: v for k, v in (selection.get('gear') or {}).items()
                        if v not in (None, '') and k in shown}
                if not gear:
                    raise SkipScenario(f"le ⚙ de la card #{selection['id']} ne porte aucun des "
                                       f"{len(before)} champs générés du volet")
                wrong = {k: (shown[k], v) for k, v in gear.items() if not _same(shown[k], v)}
                if wrong:
                    return False, (f"card #{selection['id']} sélectionnée : le volet ne montre pas "
                                   f"ses réglages — {wrong} (affiché, réglage de la card)")
                drifted = _evaluate(page, JS_COMPACT_DRIFT)
                if drifted:
                    return False, f"card #{selection['id']} sélectionnée : {' | '.join(drifted)}"
                mode, why = _clic_de_deselection(page)
                if mode is None:
                    return False, f"card #{selection['id']} : désélection impossible ({why})"
                page.wait_for_timeout(1200)
                after = _evaluate(page, JS_PANEL)
                drift = {k: (after.get(k), v) for k, v in before.items()
                         if not _same(after.get(k), v)}
                if drift:
                    return False, (f"✕ après la card #{selection['id']} : le volet ne revient pas "
                                   f"aux réglages de file — {drift} (affiché, avant sélection)")
                drifted = _evaluate(page, JS_COMPACT_DRIFT)
                if drifted:
                    return False, f"✕ : {' | '.join(drifted)}"
                fault, measured = _early_selection(page, url, selection['id'], gear, before)
                if fault:
                    return False, fault
                fault, drawn = _seed_drawn_is_saved(page, selection['id'])
                if fault:
                    return False, fault
                fault, failed = _failed_lists(page, url, selection['id']) if measured else ('', False)
                if fault:
                    return False, fault
                fault, left = _left_for_another(page, url, selection['id'])
                if fault:
                    return False, fault
                fault, batch = _batch_shows_its_cards(page)
                if fault:
                    return False, fault
                if js_errors:
                    return False, f"volet juste mais JS en erreur : {' | '.join(js_errors)}"
                detail = (f"card #{selection['id']} : {len(gear)}/{len(before)} champ(s) du volet "
                          f"reflètent son ⚙, puis ✕ → réglages de file retrouvés"
                          + ('' if mode == 'clic réel' else f" [{mode}]")
                          + (' ; de même choisie avant ses listes' if measured else '')
                          + (' ; graine tirée au volet → envoyée à la card' if drawn else '')
                          + (' ; listes en échec → réglages gardés' if failed else '')
                          + (' ; quittée pour une autre : chaque réglage à sa card' if left else '')
                          + (' ; un lot montre ses cards' if batch else ''))
            except SkipScenario:
                raise
            except Exception as exc:
                # Rechargé sous une brique partagée (montage d'un lot, désélection) : la mesure
                # n'a pas eu lieu — le DIRE, jamais le compter comme un verdict sur le volet.
                if _reloaded(exc):
                    raise SkipScenario("page rechargée par l'app pendant la mesure (montage ou "
                                       "rafraîchissement de la file) — volet NON mesuré ce passage")
                # Page jamais au repos réseau : le motif COMMUN, qui nomme l'adresse en vol.
                if 'Timeout' in type(exc).__name__ and 'goto' in str(exc):
                    raise SkipScenario(_motif_skip(exc))
                raise
            finally:
                browser.close()
    if cleaned:
        detail += f" ; {_total_nettoye(cleaned)} objet(s) de montage nettoyé(s)"
    return True, detail


def check_setting_history(app: str, url_path: str, page_hook=None):
    """(ok, détail) — un réglage de la card témoin changé, dit, puis défait (`_setting_said_and_undone`)."""
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    url = f"{BASE_URL.rstrip('/')}{url_path}"
    token = _test_session_key(app)
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    with _garde_de_montage(app, 'setting_history') as cleaned:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1600, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                if page_hook:
                    page_hook(page)
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                resp = _settled(page, url)
                wrong_page = _exiger_la_page(page, resp, url)
                if wrong_page:
                    return wrong_page
                selection = _evaluate(page, JS_SELECT, [])
                if not selection:
                    _monter_un_lot(page, app, n=2)
                    page.wait_for_timeout(2500)              # l'app recharge sa page d'elle-même
                    _settled(page, url)
                    selection = _evaluate(page, JS_SELECT, [])
                if not selection:
                    raise SkipScenario("aucune card à sélectionner, même après le montage")
                fault, seen = _setting_said_and_undone(page, url, app, selection['id'])
                if fault or js_errors:
                    return False, fault or f"JS en erreur : {' | '.join(js_errors)}"
                if not seen:
                    raise SkipScenario("aucun réglage du volet à faire varier sans rien choisir d'autre")
            except SkipScenario:
                raise
            except Exception as exc:
                if 'Timeout' in type(exc).__name__ and 'goto' in str(exc):
                    raise SkipScenario(_motif_skip(exc))
                raise
            finally:
                browser.close()
    return True, f"card #{selection['id']} : {seen} ; {_total_nettoye(cleaned)} objet(s) de montage nettoyé(s)"


def register_setting_history_scenarios():
    """Enregistre un scénario `<app>.setting_history` par app disposant d'un index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.setting_history", app=label, stage="ui",
            description=(f"Réglage d'une card {label} : dit « avant → après » dans son historique et sur l'étape qu'il "
                         f"périme, défait par ↶"),
            run=(lambda p=path, a=label: (lambda ctx: check_setting_history(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )


def register_panel_reflect_scenarios():
    """Enregistre un scénario `<app>.panel_reflect` par app disposant d'un index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.panel_reflect", app=label, stage="ui",
            description=(f"Volet {label} : la card sélectionnée y montre ses réglages, le ✕ y "
                         f"remet ceux de la file (champs générés du schéma)"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_panel_reflect(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )
