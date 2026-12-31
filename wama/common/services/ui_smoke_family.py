"""Les gestes d'une FAMILLE de cards, dans le navigateur — le lot des cards dérivées d'une card, rangé
SOUS elle, et le lot dérivé d'une de ces cards, rangé sous elle à son tour (2026-11-27).

Demande de Fabien, le jour où il a vu le lot des pistes séparées sous sa card d'origine : « peux-tu
revérifier que tous les gestes sont fonctionnels […] pour un lot sous une card d'origine et une
imbrication multiple ». Les gestes d'un LOT plat sont joués chaque nuit (`<app>.batch_actions`,
`<app>.delete_from_batch`, `<app>.settings`) ; aucun ne les jouait sur un lot RANGÉ (`.wama-derived`),
où un geste peut porter sur le mauvais niveau — les cards du lot de la source avec celles du lot
rangé dessous, un lot rangé qui replie celui qui le tient, un ZIP masqué.

La famille est montée par la brique qui la fait naître en service (`derived_cards.derive_cards`),
sur le TÉMOIN déclaré d'une surface de l'app (`ui_smoke_surfaces.mount_witness`), pour le compte de
test — hors du contexte Playwright, retirée en sortie par la garde de montage. Les apps visées sont
celles dont le modèle d'élément porte le lien (`DerivedCardMixin`) : aucune app nommée. Rien n'est
LANCÉ : ▶ et les étapes du lot sont vérifiés présents, jamais cliqués (un traitement tiendrait le GPU).
"""
from pathlib import Path

from django.conf import settings

from .ui_smoke import (BASE_URL, PAGE_ROOT_JS, console_text, IGNORED_CONSOLE, _exiger_la_page, _garde_de_montage,
                       _card_density, _test_account_id, _test_session_key, _total_nettoye, accept_dialogs,
                       witness_sample)
from .ui_smoke_matching import _cookie

#: L'état d'une famille dans la page : chaque lot rangé, sa source, ses cards à lui, son ⬇.
_FAMILY_JS = """([source, lot, inner]) => {
    const group = id => (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.batch-group[data-batch-id="' + id + '"]');
    const own = g => g ? window.WamaQueueActions.ownCards(g).map(c => c.dataset.id) : [];
    const zip = g => { const z = g && g.querySelector('.batch-group-header [data-batch-zip]');
                       return z ? {hidden: z.hidden, links: [...z.querySelectorAll('a[href]')].map(a => a.getAttribute('href'))} : null; };
    const outer = group(lot), deep = group(inner);
    return {
        source: !!(document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.wama-card[data-id="' + source + '"]'),
        lotUnder: !!(outer && outer.closest('.wama-derived[data-derived-of="' + source + '"]')),
        innerUnder: deep ? (deep.closest('.wama-derived') || {dataset: {}}).dataset.derivedOf : null,
        innerInsideLot: !!(outer && deep && outer.contains(deep)),
        own: own(outer), innerOwn: own(deep), zip: zip(outer), innerZip: zip(deep),
        start: !!(outer && outer.querySelector('.batch-start-btn[data-batch-start-url]')),
        lots: [...document.querySelectorAll('.wama-derived[data-derived-of="' + source + '"] > .batch-group')]
                 .map(g => g.dataset.batchId)};
}"""


#: La page telle qu'elle était AVANT la naissance des cards dérivées — leurs lots retirés du DOM —, puis
#: la réponse du suivi qui les compte (`wama:poll-data`, la forme de `progress_views` : le lot de la
#: card, lu sur SON entrée — le témoin n'est rangé dans un lot qu'à l'ouverture de la page —, et ses
#: cards dérivées) : la brique de file les reprend du rendu serveur. Le repère posé sur `window` ne
#: survit pas à un rechargement. Rend null quand l'entrée de la source est introuvable.
_BORN_JS = """([source, derived]) => {
    window.__wamaSamePage = true;
    const scope = (document.querySelector('.tab-pane[data-domain].active') || document);
    const card = scope.querySelector('.wama-card[data-id="' + source + '"]:not(.is-batch)');
    const holder = card && card.closest('.batch-group, .wama-queue-entry');
    const lot = holder && (holder.dataset.batchId || holder.dataset.entryBatchId);
    if (!lot) return null;
    const total = window.WamaQueueActions.ownCards(holder).length;
    const blocks = [...holder.querySelectorAll('.wama-derived[data-derived-of="' + source + '"]')];
    blocks.forEach(b => b.remove());
    document.dispatchEvent(new CustomEvent('wama:poll-data', {detail: {id: source, sentAt: Date.now(),
        data: {id: source, batch: {id: Number(lot), total: total}, derived: derived}}}));
    return {removed: blocks.length, key: 'wama.queue.reshaped.' + source + '.' + total + '.' + derived};
}"""

#: Après la pose : la même page ? le bloc à sa place du gabarit (à la suite de SA card, sous le même
#: parent — le contrat de `wama-queue-depth.js::sourceOf`) ? son repli suivi ? une marque retenue ?
_SET_JS = """([source, lot, key]) => {
    const scope = (document.querySelector('.tab-pane[data-domain].active') || document);
    const block = scope.querySelector('.wama-derived[data-derived-of="' + source + '"]');
    const before = block && block.previousElementSibling, fold = scope.querySelector('#batchItems' + lot);
    return {same: window.__wamaSamePage === true,
            placed: !!(before && before.matches('.wama-card:not(.is-batch)') && before.dataset.id === String(source)),
            followed: !!(fold && fold._wamaPile), marked: sessionStorage.getItem(key)};
}"""


#: Le repli RETENU du lot du 3ᵉ étage mis à « ouvert » (`wama-queue.js`, clé du lot) : un lot posé
#: retrouve son repli retenu, mais trop profond il ne se déplie jamais sur place. Rend la clé et sa
#: valeur d'avant, que `_UNKEEP_JS` remet.
_KEEP_OPEN_JS = """(deep) => {
    const fold = document.querySelector('#batchItems' + deep);
    if (!fold || !fold.dataset.wamaBatchKey) return null;
    const key = 'wama_batch_' + fold.dataset.wamaBatchKey, was = localStorage.getItem(key);
    localStorage.setItem(key, 'open');
    return {key: key, was: was};
}"""
_UNKEEP_JS = """([key, was]) => { if (was === null) localStorage.removeItem(key); else localStorage.setItem(key, was); }"""

#: La card telle que l'AJOUT la laisse dans la page : NUE — les apps la redemandent seule et la posent en
#: tête de file, sans son entrée. Ici : l'enveloppe remplacée par sa card (qui garde l'adresse qui la
#: redemande, comme `WamaApp.fetchCard` la pose), ses lots retirés ; puis la réponse du suivi. Rend ce que
#: l'enveloppe portait, à comparer à celle que la brique reprend du serveur. Null : pas une card seule.
_BARE_JS = """([source, derived]) => {
    const scope = (document.querySelector('.tab-pane[data-domain].active') || document);
    const card = scope.querySelector('.wama-card[data-id="' + source + '"]:not(.is-batch)');
    const entry = card && card.closest('.batch-group, .wama-queue-entry');
    if (!entry || !entry.matches('.wama-queue-entry')) return null;
    const had = {lot: entry.dataset.entryBatchId, url: entry.dataset.cardUrl || '',
                 settings: entry.dataset.settingsUrl || ''};
    entry.querySelectorAll('.wama-derived[data-derived-of="' + source + '"]').forEach(b => b.remove());
    card.dataset.cardUrl = had.url;
    entry.replaceWith(card);
    window.__wamaBareCard = card;
    document.dispatchEvent(new CustomEvent('wama:poll-data', {detail: {id: source, sentAt: Date.now(),
        data: {id: source, batch: {id: Number(had.lot), total: 1}, derived: derived}}}));
    return had;
}"""
_ENTRY_JS = """([source, lot]) => {
    const scope = (document.querySelector('.tab-pane[data-domain].active') || document);
    const card = scope.querySelector('.wama-card[data-id="' + source + '"]:not(.is-batch)');
    const entry = card && card.closest('.batch-group, .wama-queue-entry');
    if (!entry) return null;
    return {entry: entry.matches('.wama-queue-entry'), lot: entry.dataset.entryBatchId, url: entry.dataset.cardUrl || '',
            settings: entry.dataset.settingsUrl || '', first: entry.firstElementChild === card,
            kept: window.__wamaBareCard === card, same: window.__wamaSamePage === true,
            under: !!entry.querySelector('.wama-derived[data-derived-of="' + source + '"] .batch-group[data-batch-id="' + lot + '"]')};
}"""


class _NothingPosed(Exception):
    """Les cards nées ne se sont pas posées : la suite du scénario, qui joue sur leur lot, est sautée."""


def _bare_card(page, source_id, ids, cards) -> list:
    """2026-12-25 — une card AJOUTÉE dans la page y est posée NUE : dès que le suivi lui compte des
    cards dérivées, son entrée revient telle que le serveur la rend (mêmes attributs), la card de la
    page dedans, ses lots dessous — sans recharger. Avant, rien ne se passait : ajouter un morceau,
    le lancer, « séparer » ne montrait aucune piste."""
    what = 'card ajoutée dans la page (posée nue)'
    try:
        had = page.evaluate(_BARE_JS, [source_id, len(cards)])
        if not had:
            return [(False, f"{what} : la source du témoin n'est pas une card seule dans son entrée")]
        try:
            page.wait_for_function(
                """([source, lot]) => !!document.querySelector(
                    '.wama-derived[data-derived-of="' + source + '"] .batch-group[data-batch-id="' + lot + '"]')""",
                arg=[source_id, ids[1]], timeout=45000)
        except Exception:
            pass                            # le verdict ci-dessous le dit
        page.wait_for_timeout(800)
        got = page.evaluate(_ENTRY_JS, [source_id, ids[1]])
    except Exception as exc:
        return [(False, f'{what} : la page a été rechargée ou perdue ({type(exc).__name__})')]
    if not got:
        return [(False, f'{what} : elle est restée sans entrée, ses cards nées ne sont pas montrées')]
    same = {k: got[k] for k in ('lot', 'url', 'settings')} == had
    return [(got['entry'] and same and got['first'] and got['kept'] and got['under'] and got['same'],
             f'{what} : elle reçoit son entrée telle que le serveur la rend et ses cards nées, sans '
             f'recharger (entrée : {got["entry"]}, mêmes attributs : {same}, la card de la page gardée : '
             f'{got["kept"]}, lot dessous : {got["under"]}, même page : {got["same"]})')]


def _born_in_place(page, source_id, ids, stem, cards, deep_id) -> list:
    """2026-12-25 (Fabien, 24/12 : « il faut la tenir à jour en js local, comme pour le reste, pas la
    page ») — les cards NÉES sous une card se posent en place : la page ne se recharge pas, le lot
    revient à la suite de sa source avec le lot rangé sous une de ses cards, son repli est suivi.
    Tout ce que le scénario joue ensuite porte donc sur un lot POSÉ, pas sur celui du chargement.
    Le lot du 3ᵉ étage, dont le repli retenu vaut « ouvert », reste replié (`wama-queue-depth.js`)."""
    try:
        memory = page.evaluate(_KEEP_OPEN_JS, deep_id)
        sent = page.evaluate(_BORN_JS, [source_id, len(cards)])
        if not sent:
            return [(False, "cards nées : l'entrée de la source est introuvable dans la page")]
        try:
            page.wait_for_function(
                """([source, lot]) => !!document.querySelector(
                    '.wama-derived[data-derived-of="' + source + '"] .batch-group[data-batch-id="' + lot + '"]')""",
                arg=[source_id, ids[1]], timeout=45000)
        except Exception:
            pass                            # les verdicts ci-dessous le disent
        page.wait_for_timeout(800)
        state = page.evaluate(_FAMILY_JS, ids)
        kept = page.evaluate(_SET_JS, [source_id, ids[1], sent['key']])
        deep = page.evaluate("""(deep) => { const fold = document.querySelector('#batchItems' + deep);
            return {there: !!fold, followed: !!(fold && fold._wamaPile), open: !!(fold && fold.classList.contains('show'))}; }""",
                             deep_id)
        if memory:
            page.evaluate(_UNKEEP_JS, [memory['key'], memory['was']])
    except Exception as exc:                # la page s'est rechargée pendant la lecture : le repli a joué
        return [(False, f'cards nées : la page a été rechargée ou perdue ({type(exc).__name__})')]
    own = sorted(state['own'])
    return [
        (bool(memory) and deep['there'] and deep['followed'] and not deep['open'],
         f'un lot posé trop profond reste replié, même retenu « ouvert » (repli retenu posé : {bool(memory)}, '
         f'lot du 3ᵉ étage posé : {deep["there"]}, suivi : {deep["followed"]}, ouvert : {deep["open"]})'),
        (sent['removed'] >= 1 and kept['same'] and state['lotUnder'] and own == sorted(str(c.pk) for c in cards),
         f'les cards nées sous une card se posent en place, sans recharger la page (même page : '
         f'{kept["same"]}, lot sous sa source : {state["lotUnder"]}, ses cards : {own})'),
        (kept['placed'], 'le lot posé suit SA card, sous le même parent (la place du gabarit)'),
        (state['innerUnder'] == str(stem.pk) and state['innerInsideLot'] and len(state['innerOwn']) == 2,
         'le lot posé porte le lot rangé sous une de ses cards'),
        (kept['followed'] and kept['marked'] is None,
         f'le repli du lot posé est suivi ({kept["followed"]}), rien n\'est retenu pour un rechargement '
         f'({kept["marked"]})')]


def _carriers():
    """`[(surface, champ d'entrée)]` — une surface à témoin par modèle qui porte le lien de
    dérivation, avec le champ FICHIER de l'entrée que sa spec de détail déclare (`source_file`)."""
    from django.db.models import FileField
    from wama.common.models import DerivedCardMixin
    from wama.common.utils.detail_registry import DetailRegistry
    from .ui_smoke_surfaces import witness_surfaces
    found, seen = [], set()
    for surface in witness_surfaces()[0]:
        model = surface.model_class()
        if model in seen or not issubclass(model, DerivedCardMixin):
            continue
        spec = (DetailRegistry.get(DetailRegistry.surface_of(model) or '') or {}).get('spec') or {}
        form = spec.get('source_file')
        names = form if isinstance(form, (list, tuple)) else [form] if form else []
        field = next((n for n in names if isinstance(model._meta.get_field(n), FileField)), None)
        if field:
            seen.add(model)
            found.append((surface, field))
    return found


def _mount_family(surface, field, user_id):
    """La source (témoin de la surface), le lot de ses deux pistes, le lot de deux cards dérivées de la
    première piste, et un TROISIÈME étage sous la première de celles-ci (2026-12-24, D9). Rend `(source,
    lot, piste, lot rangé dessous, cards du lot, card du 2ᵉ étage, lot du 3ᵉ, cards du 3ᵉ)`."""
    from wama.common.utils.batch_common import batch_of
    from wama.common.utils.derived_cards import derive_cards
    from wama.common.utils.media_paths import app_media_dir
    from .ui_smoke_surfaces import mount_witness
    model = surface.model_class()
    source = model.objects.get(pk=mount_witness(surface, user_id))
    folder = app_media_dir(model._meta.app_label, user_id, 'input')

    def pieces(prefix, roles):
        out = []
        for role in roles:
            content, ext = witness_sample('.wav')
            rel = f'{folder}/wama_temoin_famille_{prefix}_{role}{ext}'
            path = Path(settings.MEDIA_ROOT) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            out.append((role, rel))
        return out
    cards = derive_cards(source, pieces(source.pk, ('drums', 'bass')), field=field)
    inner = derive_cards(cards[0], pieces(cards[0].pk, ('kick', 'snare')), field=field)
    deep = derive_cards(inner[0], pieces(inner[0].pk, ('attack', 'sustain')), field=field)
    return source, batch_of(cards[0]), cards[0], batch_of(inner[0]), cards, inner[0], batch_of(deep[0]), deep


def check_family_gestures(surface, field):
    """Les gestes d'un lot RANGÉ sous sa source, et d'un lot rangé sous une de ses cards (ok, detail)."""
    from django.db.models import Max
    from wama.common.models import InputProvenance, LineageLink
    from wama.common.services.nightly_tests import SkipScenario
    from .ui_smoke import discoverable_pages

    app = surface.app
    path = next((p for label, p, _key in discoverable_pages() if label == app), f'/{app}/')
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario('aucun compte de test disponible')
    # Les traces de provenance que la naissance des pistes écrit (`record_provenance`) : la garde
    # retire les lignes et leurs fichiers, pas ces traces — retirées après elle, celles du passage
    # seulement (au-delà du dernier identifiant d'avant), d'une card qui n'existe plus.
    trace_floor = InputProvenance.objects.aggregate(m=Max('pk'))['m'] or 0
    link_floor = LineageLink.objects.aggregate(m=Max('pk'))['m'] or 0      # et ses liens de filiation
    try:
        with _card_density(app):
            return _played(surface, field, app, path, jeton)
    finally:
        model = surface.model_class()
        alive = set(model.objects.values_list('pk', flat=True))
        stale = [t.pk for t in InputProvenance.objects.filter(pk__gt=trace_floor,
                                                              object_type=model.__name__)
                 if t.object_id not in alive]
        InputProvenance.objects.filter(pk__in=stale).delete()
        LineageLink.objects.filter(pk__in=[
            link.pk for link in LineageLink.objects.filter(pk__gt=link_floor, derived_object_type=model.__name__)
            if int(link.derived_object_id) not in alive]).delete()


def _lineage_told(page, source_id, part_id) -> list:
    """« Filiation » du menu d'une card (`ROUTE §10.7.17` marche ③, 2026-12-26) : la partie dit sa
    source, et le clic y mène, choisie ; la source dit ce qui en est issu."""
    from .ui_smoke_menus import _fermer_menus

    def lines(card_id):
        page.locator(f'.wama-card[data-id="{card_id}"]:not(.is-batch):visible').first.click(
            button='right', position={'x': 6, 'y': 6}, timeout=10000)
        page.wait_for_selector('.wama-card-menu .wama-cm-item', timeout=8000)
        page.hover('.wama-card-menu .wama-cm-item:has-text("Filiation")')
        page.wait_for_function("() => { const s = document.querySelector('.wama-cm-sous'); "
                               "return !!s && !s.querySelector('.fa-spinner') && /Vient de|sont issus|Rien d/.test(s.textContent); }",
                               timeout=10000)
        return page.evaluate("() => [...document.querySelectorAll('.wama-cm-sous .wama-cm-item')].map(b => b.textContent.trim())")
    try:
        issued = lines(source_id)
        _fermer_menus(page)
        origins = lines(part_id)
        verdicts = [(any(t.startswith('Partie : ') for t in issued), f'la source dit ses parties ({issued[:3]})'),
                    (any(t.startswith('Partie de ') for t in origins), f'la partie dit sa source ({origins[:3]})')]
        with page.expect_navigation(wait_until='load', timeout=30000):
            page.locator('.wama-cm-sous .wama-cm-item:has-text("Partie de ")').first.click(timeout=8000)
        page.wait_for_load_state('networkidle', timeout=30000)
        page.wait_for_timeout(1200)
        chosen = page.evaluate("() => WamaQueueDnd.selectedCards(" + PAGE_ROOT_JS + ".querySelector('[data-wama-dnd]'))")
        verdicts.append((str(source_id) in chosen, f'« Partie de » mène à la source, choisie ({chosen})'))
        return verdicts
    except Exception as exc:
        return [(False, f'« Filiation » du menu d\'une card : {type(exc).__name__} {str(exc)[:120]}')]


#: L'état d'une card dérivée et de sa source, dans la page ET au serveur (la route commune).
_ACTIVITY_JS = """async ([source, part, label]) => {
    const card = document.querySelector('.wama-derived .wama-card[data-id="' + part + '"]:not(.is-batch)');
    const queue = card && card.closest('[data-wama-dnd][data-card-active-url]');
    const under = card && card.closest('.wama-derived[data-derived-of="' + source + '"]');
    const holder = [...(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card[data-id="' + source + '"]:not(.is-batch)')]
        .filter(c => !(under && under.contains(c)))[0];
    let served = null;
    if (queue) {
        const r = await fetch(queue.dataset.cardActiveUrl + '?ids=' + part, {headers: {Accept: 'application/json'}});
        served = r.ok ? ((await r.json()).inactive || []).includes(String(part)) : null;
    }
    const gear = holder && holder.querySelector('.settings-btn, [data-action="settings"]');
    return {shown: !!(card && card.classList.contains('wama-card-inactive')), served: served,
            probed: !!(holder && holder.__wamaProbe),
            gear: gear ? Object.values(gear.dataset).some(v => String(v).toLowerCase().split(/[,;\\n]+/)
                             .map(s => s.trim()).includes(String(label).toLowerCase())) : null};
}"""


def _turned_off_and_on(page, source_id, part_id, label, composes) -> list:
    """« Désactiver » puis « Réactiver » une card dérivée, par son menu (clic droit) : l'état montré
    sur la card, l'état que le SERVEUR dit, la card SOURCE redemandée (sa ⚙ porte le réglage que le
    geste a écrit — sinon elle l'effacerait à l'enregistrement), puis le retour. Là où la source ne
    compose pas ses parties (`composes` faux), l'état est au LOT et sa ⚙ n'a rien à en dire."""
    args = [source_id, part_id, label]
    card = f'.wama-derived .wama-card[data-id="{part_id}"]:not(.is-batch)'
    verdicts = []
    for entry, off in (('Désactiver', True), ('Réactiver', False)):
        # Un repère sur le NŒUD de la card source : absent après le geste, la card a été remplacée.
        page.evaluate("""([source, part]) => {
            const under = document.querySelector('.wama-derived[data-derived-of="' + source + '"]');
            [...(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card[data-id="' + source + '"]:not(.is-batch)')]
                .filter(c => !(under && under.contains(c))).forEach(c => { c.__wamaProbe = true; });
        }""", [source_id, part_id])
        page.locator(card).first.click(button='right', timeout=10000)
        try:
            page.wait_for_selector('.wama-card-menu:visible', timeout=8000)
            page.locator(f'.wama-card-menu .wama-cm-item:has-text("{entry}")').first.click(timeout=8000)
            page.wait_for_function(
                """([sel, off]) => { const c = document.querySelector(sel);
                                     return !!c && c.classList.contains('wama-card-inactive') === off; }""",
                arg=[card, off], timeout=10000)
        except Exception as exc:
            verdicts.append((False, f'« {entry} » du menu de la card : {type(exc).__name__}'))
            return verdicts
        try:                                # la source redemandée, puis la relecture de l'état
            page.wait_for_function(
                """([source, part]) => {
                    const under = document.querySelector('.wama-derived[data-derived-of="' + source + '"]');
                    return ![...(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card[data-id="' + source + '"]:not(.is-batch)')]
                        .some(c => !(under && under.contains(c)) && c.__wamaProbe); }""",
                arg=[source_id, part_id], timeout=10000)
        except Exception:
            pass                            # le verdict ci-dessous le dit (`probed`)
        page.wait_for_timeout(500)
        seen = page.evaluate(_ACTIVITY_JS, args)
        verdicts.append((seen['shown'] is off and seen['served'] is off,
                         f'« {entry} » : la card le montre ({seen["shown"]}) et le serveur le dit '
                         f'({seen["served"]})'))
        verdicts.append((not seen['probed'] and (not composes or seen['gear'] in (off, None)),
                         f'« {entry} » : la card source est redemandée (remplacée : {not seen["probed"]}), '
                         f'sa ⚙ porte le réglage écrit ({seen["gear"]})'))
    return verdicts


#: Où l'on est dans la file : entré ou non, les cards MONTRÉES (sans les mères), le fil d'Ariane, le
#: retrait et la largeur de la première card, ce que le volet dit de la lignée, et ce que Ctrl+A a pris.
_DEPTH_JS = """([lot, first]) => {
    const group = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.batch-group[data-batch-id="' + lot + '"]');
    const queue = group.closest('[data-wama-queue]'), r = e => e.getBoundingClientRect();
    const card = queue.querySelector('.wama-card[data-id="' + first + '"]:not(.is-batch)');
    const line = document.querySelector('#inspectorInfo > .wama-depth-lineage');
    const on = document.activeElement && document.activeElement.closest('.wama-card'), at = queue.querySelector('.wama-card.inspector-selected, .batch-group.inspector-selected');
    return {focus: on ? on.dataset.id : null, at: at ? (at.dataset.id || 'lot ' + at.dataset.batchId) : null,
        entered: queue.hasAttribute('data-queue-entered'), open: !!group.querySelector(':scope > .collapse.show'),
        shown: [...queue.querySelectorAll('.wama-card[data-id]:not(.is-batch)')].filter(c => c.offsetParent).map(c => c.dataset.id),
        crumbs: [...queue.querySelectorAll('.wama-depth-crumbs > *')].map(e => e.textContent.trim()),
        indent: Math.round(r(card).left - r(queue).left), missing: Math.round(r(queue).width - r(card).width),
        lineage: line ? line.textContent : '',
        picked: [...queue.querySelectorAll('.wama-card.wama-dnd-selected')].map(c => c.dataset.id)};
}"""


def _entered(page, lot, stem, inner, piece, deep, deepest) -> list:
    """D9 (2026-12-24) : ouvrir un lot du TROISIÈME étage y fait entrer — lui seul se voit, à pleine
    taille, sous un fil d'Ariane ; un rechargement y laisse ; un étage du fil ramène à sa card. Et la
    mosaïque, où aucun retrait ne dit la profondeur : la ligne porte l'étage, la source est reliée."""
    from .ui_smoke_layout import _MOSAIC_LOT_JS, mosaic_lot_checks
    args, wanted = [deep.pk, deepest[0].pk], sorted(str(c.pk) for c in deepest)
    look = lambda: page.evaluate(_DEPTH_JS, args)
    layout = lambda grid: page.evaluate("""([lot, grid]) => { const q = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector(
        '.batch-group[data-batch-id="' + lot + '"]').closest('[data-wama-queue]');
        q.classList.toggle('wama-queue-grid', grid); q.classList.toggle('wama-queue-list', !grid); }""", [deep.pk, grid])
    before = look()
    verdicts = [(not before['entered'] and not before['open'], 'deux étages ouverts sur place, sans entrer')]
    layout(True)
    grid = page.evaluate(_MOSAIC_LOT_JS)
    faults = [text for ok, text in mosaic_lot_checks(grid) if not ok]
    levels = {str(l['lot']): l['level'] for l in (grid or {}).get('lots', [])}
    verdicts.append((not faults and levels.get(str(lot.pk)) == 1 and levels.get(str(inner.pk)) == 2,
                     f'mosaïque : la ligne dit les étages {levels}, chaque lot est relié à sa source {faults[:2]}'))
    layout(False)
    opener = page.locator(f'.batch-group[data-batch-id="{deep.pk}"] > .batch-group-header '
                          f'[data-bs-toggle="collapse"]').first
    chosen = lambda: page.evaluate("() => WamaQueueDnd.selectedCards(" + PAGE_ROOT_JS + ".querySelector('[data-wama-dnd]'))")
    page.locator(f'.wama-card[data-id="{piece.pk}"]:not(.is-batch)').first.click(position={'x': 6, 'y': 6}, timeout=10000)
    picked_before = chosen()
    opener.click(timeout=10000)
    page.wait_for_timeout(800)
    seen = look()
    verdicts += [
        (picked_before == [str(piece.pk)] and not chosen(),
         f'une card choisie avant d\'entrer n\'est plus prise par un geste ({picked_before} → {chosen()})'),
        (seen['entered'] and seen['open'] and sorted(seen['shown']) == wanted,
         f'ouvrir le 3ᵉ étage y ENTRE : ses seules cards sont montrées ({seen["shown"]})'),
        (len(seen['crumbs']) == 4 and all(seen['crumbs']), f'le fil d\'Ariane dit le chemin ({seen["crumbs"]})'),
        (seen['indent'] < before['indent'] or before['indent'] <= 0 and seen['indent'] <= 40,
         f'à pleine taille : retrait {seen["indent"]} px, {seen["missing"]} px de moins que la file')]
    card = page.locator(f'.wama-card[data-id="{deepest[0].pk}"]:not(.is-batch)').first
    card.click(position={'x': 6, 'y': 6}, timeout=10000)
    try:                                    # l'identité de la card vient du serveur
        page.wait_for_selector('#inspectorInfo > .wama-depth-lineage', state='attached', timeout=10000)
    except Exception:
        pass                                # le verdict ci-dessous le dit
    said = look()['lineage']
    page.keyboard.press('Control+a')
    page.wait_for_timeout(300)
    picked = sorted(look()['picked'])
    verdicts += [(said.count('›') == 3, f'le volet dit la lignée de la card choisie (« {said} »)'),
                 (picked == wanted, f'Ctrl+A ne prend que les cards montrées ({picked})')]
    page.keyboard.press('Escape')
    layout(True)
    faults = [text for ok, text in mosaic_lot_checks(page.evaluate(_MOSAIC_LOT_JS)) if not ok]
    verdicts.append((not faults, f'entré, en mosaïque : le lot se déplie dans la continuité {faults[:2]}'))
    page.reload(wait_until='networkidle', timeout=45000)
    page.wait_for_timeout(1200)
    again = look()
    verdicts.append((again['entered'] and sorted(again['shown']) == wanted, 'un rechargement laisse dans le lot'))
    if len(again['crumbs']) != 4:
        return verdicts                     # rien à cliquer : ce qui précède dit déjà pourquoi
    # Le suivi remplace une card entière : l'étage du fil doit viser la card du moment.
    page.evaluate("""(id) => { const c = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector(
                                    '.wama-card[data-id="' + id + '"]:not(.is-batch)');
                                c.replaceWith(c.cloneNode(true)); }""", str(stem.pk))
    # Les flèches SORTENT du lot où l'on est entré (2026-12-29) : ↑ depuis sa première card passe par la mère du lot
    # (elle se voit), puis mène à ce qui la précède dans la file, en liste comme en mosaïque.
    for grid in (False, True):
        layout(grid)
        card.click(position={'x': 6, 'y': 6}, timeout=10000)
        page.wait_for_timeout(300)
        for _press in range(2):
            page.keyboard.press('ArrowUp')
            page.wait_for_timeout(700)
            out = look()
            if not out['entered']:
                break
        verdicts.append((not out['entered'] and out['at'] not in (None, *wanted, f'lot {deep.pk}'),
                         f'↑ sort du lot où l\'on est entré ({"mosaïque" if grid else "liste"} : arrivé sur {out["at"]})'))
        if out['entered']:
            break
        opener.click(timeout=10000)                 # il est resté ouvert : le replier, puis y entrer
        page.wait_for_timeout(700)
        if not look()['entered']:
            opener.click(timeout=10000)
            page.wait_for_timeout(800)
    layout(False)
    page.locator('.wama-depth-crumbs > button').nth(2).click(timeout=10000)
    page.wait_for_timeout(1000)
    back = look()
    verdicts.append((back['focus'] == str(stem.pk), f'le clavier est sur la card où le fil ramène ({back["focus"]})'))
    verdicts.append((not back['entered'] and str(stem.pk) in back['shown'] and not back['crumbs'],
                     f'un étage du fil ramène à sa card, dans la file entière ({back["shown"]})'))
    # Vider le lot où l'on est, card après card (ce que la page fait des réponses du serveur, sans rien
    # supprimer) : la file entière revient, et le lot AUTOUR reste.
    page_key = page.locator(f'.batch-group[data-batch-id="{deep.pk}"] > .collapse').first.get_attribute('data-wama-batch-key')
    opener.click(timeout=10000)
    page.wait_for_timeout(800)
    for left, gone in enumerate(reversed(deepest)):
        page.evaluate("([id, lot, total]) => WamaQueueActions.removeCard(id, null, {id: lot, total: total})",
                      [str(gone.pk), deep.pk, len(deepest) - 1 - left])
        page.wait_for_timeout(1500)
    kept = page.evaluate("""([parent, piece]) => { const q = (document.querySelector('.tab-pane[data-domain].active') || document);
        return {parent: !!q.querySelector('.batch-group[data-batch-id="' + parent + '"]'),
                piece: !!q.querySelector('.wama-card[data-id="' + piece + '"]:not(.is-batch)'),
                entered: !!q.querySelector('[data-queue-entered]')}; }""", [inner.pk, piece.pk])
    verdicts.append((kept == {'parent': True, 'piece': True, 'entered': False},
                     f'vider le lot où l\'on est rend la file entière, le lot autour reste ({kept})'))
    # Un repli retenu « ouvert » ne s'annonce pas ouvert quand le lot profond est rendu replié.
    page.evaluate("""(key) => localStorage.setItem('wama_batch_' + key, 'open')""",
                  page_key)
    page.reload(wait_until='networkidle', timeout=45000)
    page.wait_for_timeout(1200)
    told = opener.get_attribute('aria-expanded')
    verdicts.append((told == 'false', f'un lot profond replié s\'annonce replié (aria-expanded {told})'))
    return verdicts


def _played(surface, field, app, path, jeton):
    """Le passage lui-même : montage gardé, gestes, verdict."""
    from playwright.sync_api import sync_playwright

    from .card_activity import composing_setting
    verdicts = []
    with _garde_de_montage(app, 'family', model=surface.model_class()) as cleaned:
        # Le compte QUI OUVRE la page (`_test_account_id`, le routage de `_test_session_key`) : une
        # jumelle s'ouvre sous le compte dev — montée sous le compte standard, sa file était vide.
        source, lot, stem, inner, cards, piece, deep, deepest = _mount_family(surface, field, _test_account_id(app))
        ids = [source.pk, lot.pk, inner.pk]
        composes = bool(composing_setting(cards[1])[1])
        part_label = cards[1].derived_label or cards[1].derived_role     # lu AVANT le navigateur
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_context(viewport={'width': 1500, 'height': 1100}).new_page()
                page.context.add_cookies(_cookie(jeton))
                accept_dialogs(page)
                errors, failed = [], []
                page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
                page.on('response', lambda r: failed.append(f'{r.status} {r.url.split("?")[0]}')
                        if r.request.method == 'POST' and r.status >= 400 else None)
                resp = page.goto(BASE_URL + path, wait_until='networkidle', timeout=45000)
                wrong = _exiger_la_page(page, resp, path)
                if wrong:
                    return wrong
                page.wait_for_timeout(1500)
                state = page.evaluate(_FAMILY_JS, ids)
                own = sorted(state['own'])
                verdicts += [
                    (state['source'] and state['lotUnder'], 'le lot des pistes est rangé sous sa source'),
                    (state['innerUnder'] == str(stem.pk) and state['innerInsideLot'],
                     'le lot dérivé d\'une piste est rangé sous elle, dans le lot (2 niveaux)'),
                    (own == sorted(str(c.pk) for c in cards),
                     f'le lot lit SES cards, pas celles du lot rangé dessous ({own})'),
                    (len(state['innerOwn']) == 2, f'le lot rangé lit ses 2 cards ({state["innerOwn"]})'),
                    (state['start'], '▶ du lot rangé présent (non cliqué : aucun traitement lancé)')]
                z = state['zip'] or {}
                verdicts.append((z and not z['hidden'] and any('content=inputs' in h for h in z['links'])
                                 and any('content=all' in h for h in z['links']),
                                 'le ⬇ du lot des pistes est montré, avec « Tout » et « Les entrées »'))
                # L'archive servie : un vrai ZIP, ses deux pistes dedans.
                got = page.evaluate("""async (url) => { const r = await fetch(url);
                    const b = new Uint8Array(await r.arrayBuffer());
                    return {status: r.status, zip: b[0] === 0x50 && b[1] === 0x4b, size: b.length}; }""",
                                    next((h for h in z.get('links', []) if 'content=inputs' in h), ''))
                verdicts.append((got['status'] == 200 and got['zip'],
                                 f'« Les entrées » sert un ZIP ({got["status"]}, {got["size"]} o)'))
                # Les cards NÉES se posent en place : la suite du scénario joue sur ce lot posé.
                posed = _born_in_place(page, source.pk, ids, stem, cards, deep.pk)
                posed += _bare_card(page, source.pk, ids, cards)
                verdicts += posed
                if not all(ok for ok, _detail in posed):
                    # Sans le lot posé, la suite n'a rien sur quoi jouer : le scénario s'arrête sur
                    # ses verdicts, au lieu de tomber sur son premier clic (une exception ne nomme
                    # pas le défaut).
                    raise _NothingPosed()
                # Ouvrir le lot rangé, puis le lot rangé DANS lui : le premier reste ouvert.
                for target in (lot.pk, inner.pk):
                    page.locator(f'.batch-group[data-batch-id="{target}"] > .batch-group-header '
                                 f'[data-bs-toggle="collapse"]').first.click(timeout=10000)
                    page.wait_for_timeout(700)
                opened = page.evaluate("""(ids) => ids.map(i => !!document.querySelector(
                    '#batchItems' + i + '.show'))""", [lot.pk, inner.pk])
                verdicts.append((opened == [True, True],
                                 f'ouvrir le lot rangé dans un lot ne replie pas son parent ({opened})'))
                verdicts += _entered(page, lot, stem, inner, piece, deep, deepest)
                # ⚙ du lot rangé, puis ⚙ d'une de ses cards : chacun ouvre sa modale.
                for label, selector in (('du lot rangé', f'.batch-settings-btn[data-batch-id="{lot.pk}"]'),
                                        ("d'une card du lot rangé", f'.settings-btn[data-id="{cards[1].pk}"]')):
                    button = page.locator(f'{selector}:visible').first
                    shown = False
                    if button.count():
                        button.click(timeout=10000)
                        try:
                            page.wait_for_selector('.modal.show', timeout=8000)
                            shown = True
                        except Exception:
                            pass
                        # Refermée par son bouton, comme un utilisateur (Échap ne suffit pas à
                        # toutes les modales : la suivante ne recevait plus le clic).
                        close = page.locator('.modal.show [data-bs-dismiss="modal"]').first
                        if close.count():
                            close.click(timeout=8000)
                            page.wait_for_selector('.modal.show', state='detached', timeout=8000)
                        page.wait_for_timeout(500)
                    verdicts.append((shown, f'⚙ {label} ouvre sa modale'))
                # « Désactiver » puis « Réactiver » une card du lot rangé (2026-12-02) — là où la
                # file l'offre (un process de l'app compose ses cards dérivées).
                if page.evaluate("() => !!(document.querySelector('.tab-pane[data-domain].active') || document).querySelector('[data-wama-dnd][data-card-active-url]')"):
                    verdicts += _turned_off_and_on(page, source.pk, cards[1].pk, part_label, composes)
                verdicts += _lineage_told(page, source.pk, cards[1].pk)
                # ⧉ du lot rangé puis 🗑 du doublon : la source et son lot restent.
                before = state['lots']
                with page.expect_navigation(wait_until='load', timeout=30000):
                    page.locator(f'.batch-duplicate-btn[data-batch-id="{lot.pk}"]').first.click(timeout=10000)
                page.wait_for_load_state('networkidle', timeout=30000)
                page.wait_for_timeout(1200)
                after = page.evaluate(_FAMILY_JS, ids)['lots']
                copies = [i for i in after if i not in before]
                verdicts.append((len(copies) == 1, f'⧉ du lot rangé : un lot de plus sous la source '
                                                   f'({before} → {after})'))
                if copies:
                    # Replié, le pied d'un lot ne montre que ▶ : ses autres gestes viennent avec ses cards.
                    page.locator(f'.batch-group[data-batch-id="{copies[0]}"] > .batch-group-header .wama-foot-toggle').first.click(timeout=10000)
                    page.wait_for_timeout(700)
                    try:
                        with page.expect_navigation(wait_until='load', timeout=30000):
                            page.locator(f'.batch-delete-btn[data-batch-id="{copies[0]}"]').first.click(timeout=10000)
                    except Exception:
                        pass
                    page.wait_for_load_state('networkidle', timeout=30000)
                    page.wait_for_timeout(1200)
                    final = page.evaluate(_FAMILY_JS, ids)
                    verdicts.append((copies[0] not in final['lots'] and final['source']
                                     and str(lot.pk) in final['lots'],
                                     f'🗑 du doublon : retiré, la source et son lot restent ({final["lots"]})'))
                keep = [e for e in errors if not any(tok in e for tok in IGNORED_CONSOLE)]
                verdicts.append((not keep and not failed,
                                 f'console : {len(keep)} erreur(s) {keep[:1]} ; POST en échec : {failed[:2]}'))
            except _NothingPosed:
                pass
            finally:
                browser.close()
    ko = [d for ok, d in verdicts if not ok]
    detail = ' ; '.join(d for _ok, d in verdicts)
    if cleaned:
        detail += f' ; {_total_nettoye(cleaned)} objet(s) de montage nettoyé(s)'
    return (not ko), (f'ÉCHEC : {" | ".join(ko)} — ' if ko else '') + detail


#: Ce que la card SOURCE d'un plan d'essais dit des étapes que son lot joue, et ce que dit le pied de ce lot.
_ON_LOT_JS = """source => {
    const scope = document.querySelector('.tab-pane[data-domain].active') || document;
    const card = scope.querySelector('.wama-card[data-id="' + source + '"]:not(.is-batch)');
    const steps = [...card.querySelectorAll('.wcv3-proc[data-lot-step]')], run = steps.map(s => s.querySelector('.batch-proc-run'));
    const foot = scope.querySelector('.wama-derived[data-derived-of="' + source + '"] > .batch-group > .is-lot-foot');
    return {said: [...new Set([...card.querySelectorAll('.wcv3-proc-lot-said')].map(e => e.textContent.trim()))],
            steps: steps.length, runs: run.filter(b => b && !b.hidden).length,
            asks: run.filter(b => b && !b.hidden).map(b => b.dataset.confirm),
            varies: steps.some(s => s.querySelector('[data-plan-varies="1"]')),
            foot: foot ? foot.querySelector('[data-foot-count]').textContent.trim() : null};
}"""


def _planners():
    """`[(surface, réglage)]` — une surface à témoin par modèle dont un réglage de CATALOGUE tient plusieurs
    valeurs (`Param.several`) : ses cards portent un plan d'essais, donc un lot de variations."""
    from wama.common.models import DerivedCardMixin
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.param_schema import _pget, schema_for_app
    from .ui_smoke_surfaces import witness_surfaces
    found, seen = [], set()
    for surface in witness_surfaces()[0]:
        model = surface.model_class()
        if model in seen or not issubclass(model, DerivedCardMixin):
            continue
        name = next((_pget(p, 'name') for p in schema_for_app(DetailRegistry.surface_of(model) or surface.app) or ()
                     if _pget(p, 'several') and _pget(p, 'options_source') == 'catalog'), None)
        if name:
            seen.add(model)
            found.append((surface, name))
    return found


def check_lot_on_source(surface, setting):
    """La CHAÎNE ENTIÈRE sur la card source d'un plan d'essais (2026-12-29) : les étapes que son lot joue, encadrées
    et comptées sur ses cards actives, qui suivent sans recharger une card qui avance, une card désactivée, une card
    supprimée ; et, d'une card du lot, le chemin vers la source. Aucun ▶ cliqué (ok, detail)."""
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.derived_cards import derive_cards, derive_variations, segment_role
    from .ui_smoke import discoverable_pages
    from .ui_smoke_surfaces import mount_witness
    app = surface.app
    path = next((p for label, p, _key in discoverable_pages() if label == app), f'/{app}/')
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario('aucun compte de test disponible')
    verdicts, errors = [], []
    with _garde_de_montage(app, 'lot_on_source', model=surface.model_class()) as cleaned, _card_density(app):
        model = surface.model_class()
        source = model.objects.get(pk=mount_witness(surface, _test_account_id(app)))
        model.objects.filter(pk=source.pk).update(**{setting: [f'{app}:temoin-{n}' for n in 'abc']})
        source.refresh_from_db()
        cards = [card.pk for card in derive_variations(source)]
        # Un extrait de la même source vit dans le même lot (une famille garde UNE place) : le cadre ne le compte pas.
        extract = derive_cards(source, [(segment_role(0, 1), None)], field=None)[0].pk
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_context(viewport={'width': 1500, 'height': 1100}).new_page()
                page.context.add_cookies(_cookie(jeton))
                accept_dialogs(page)
                page.on('console', lambda m: errors.append(console_text(m)) if m.type == 'error' else None)
                resp = page.goto(BASE_URL + path, wait_until='networkidle', timeout=45000)
                wrong = _exiger_la_page(page, resp, path)
                if wrong:
                    return wrong
                lot = f'.wama-derived[data-derived-of="{source.pk}"]'

                def told(what, text, foot):
                    try:
                        page.wait_for_function(f"([id, text]) => ({_ON_LOT_JS})(id).said.join() === text",
                                               arg=[source.pk, text], timeout=10000)
                    except Exception:
                        pass                                    # le verdict le dit
                    seen = page.evaluate(_ON_LOT_JS, source.pk)
                    verdicts.append((seen['said'] == [text] and seen['foot'] == foot,
                                     f'{what} : la source dit {seen["said"]}, le pied « {seen["foot"]} »'))
                    return seen
                seen = told('trois variations', 'sur le lot, 0 card sur 3', '0 sur 4')
                verdicts.append((seen['steps'] and seen['runs'] == seen['steps'] and seen['varies'],
                                 f'{seen["steps"]} étape(s) encadrée(s), chacune son ▶ ({seen["runs"]}), ce qui varie est repéré'))
                page.locator(f'{lot} > .batch-group > .is-lot-foot .wama-foot-toggle').first.click(timeout=10000)
                page.wait_for_selector(f'{lot} .wama-card[data-id="{cards[0]}"]:not(.is-batch)', timeout=10000)
                state = page.get_attribute(f'{lot} > .batch-group > .is-lot-foot .wama-foot-toggle', 'aria-expanded')
                verdicts.append((state == 'true', f'le bouton du pied dit le lot ouvert ({state})'))
                # Une card avance : ses points d'état changent en place, comme au suivi.
                for advanced, whole in ((extract, 0), (cards[0], 1)):
                    page.evaluate("""id => document.querySelectorAll('.wama-derived .wama-card[data-id="' + id + '"] '
                        + '.wcv3-proc[data-state="active"] .wama-status-dot').forEach(d => { d.dataset.s = 'SUCCESS'; })""", advanced)
                    page.wait_for_timeout(300)
                    told(f'{"une card" if whole else "l'extrait"} avance', f'sur le lot, {whole} card sur 3', '0 sur 4')
                page.reload(wait_until='networkidle', timeout=45000)
                card = f'{lot} .wama-card[data-id="{cards[1]}"]:not(.is-batch)'
                page.locator(card).first.click(button='right', position={'x': 6, 'y': 6}, timeout=10000)
                page.locator('.wama-card-menu .wama-cm-item:has-text("Désactiver")').first.click(timeout=8000)
                told('une card désactivée', 'sur le lot, 0 card sur 2', '0 sur 3')
                card = f'{lot} .wama-card[data-id="{cards[2]}"]:not(.is-batch)'
                page.locator(f'{card} .delete-btn').first.click(timeout=10000)
                seen = told('une card active supprimée', 'sur le lot, 0 card sur 1', '0 sur 2')
                verdicts.append((all('la seule card' in ask for ask in seen['asks']) and bool(seen['asks']),
                                 f'le ▶ demande pour les cards du compte ({seen["asks"][:1]})'))
                page.wait_for_function('sel => !document.querySelector(sel)', arg=card, timeout=10000)
                gone = page.locator(card).count()
                verdicts.append((gone == 0, f'la card supprimée a quitté le lot ({gone})'))
                after = page.locator(f'{lot} .wama-card[data-id="{cards[0]}"] [data-processes-elsewhere] > summary')
                if after.count():
                    after.first.click(timeout=10000)
                    wide = page.evaluate("""sel => { const card = document.querySelector(sel), edge = card.getBoundingClientRect().right;
                        return Math.max(...[...card.querySelectorAll('.wcv3-proc-more[open] *')].map(e => e.getBoundingClientRect().right)) - edge; }""",
                                         f'{lot} .wama-card[data-id="{cards[0]}"]:not(.is-batch)')
                    verdicts.append((wide <= 0, f'les étapes de la source, dépliées, tiennent dans la card ({wide:.0f} px)'))
                    link = page.locator(f'{lot} .wama-card[data-id="{cards[0]}"] [data-show-card]').first
                    link.evaluate("e => e.scrollIntoView({block: 'center'})")        # l'en-tête collant d'une page
                    link.click(timeout=10000)
                    page.wait_for_timeout(600)
                    chosen = page.evaluate("() => [...document.querySelectorAll('.wama-card.inspector-selected')].map(c => c.dataset.id)")
                    verdicts.append((chosen == [str(source.pk)], f'« Voir la card source » la choisit ({chosen})'))
                shown = [e for e in errors if not any(k in e for k in IGNORED_CONSOLE)]
                verdicts.append((not shown, f'console sans erreur ({shown[:2]})'))
            finally:
                browser.close()
    ko = [d for ok, d in verdicts if not ok]
    detail = ' ; '.join(d for _ok, d in verdicts)
    if cleaned:
        detail += f' ; {_total_nettoye(cleaned)} objet(s) de montage nettoyé(s)'
    return (not ko), (f'ÉCHEC : {" | ".join(ko)} — ' if ko else '') + detail


def register_family_scenarios():
    """Un scénario `<app>.family_gestures` par app dont les cards peuvent dériver d'une autre."""
    from wama.common.services.nightly_tests import register
    for surface, field in _carriers():
        register(
            id=f'{surface.app}.family_gestures', app=surface.app, stage='ui',
            description=(f'File {surface.app} : les gestes d\'un lot rangé sous sa source et d\'un lot '
                         f'rangé sous une de ses cards (posé en place, ZIP, ⚙, ouverture, filiation, ⧉, 🗑 — rien '
                         f'n\'est lancé)'),
            run=(lambda s=surface, f=field: (lambda ctx: check_family_gestures(s, f)))(),
            timeout_s=300, vram_gb=0.0,
        )
    for surface, setting in _planners():
        register(
            id=f'{surface.app}.lot_on_source', app=surface.app, stage='ui',
            description=(f'File {surface.app} : les étapes qu\'un lot de variations joue, encadrées et comptées sur sa card '
                         f'source (une card avance, est désactivée, est supprimée), et le chemin vers la source — rien '
                         f'n\'est lancé'),
            run=(lambda s=surface, n=setting: (lambda ctx: check_lot_on_source(s, n)))(),
            timeout_s=180, vram_gb=0.0,
        )
