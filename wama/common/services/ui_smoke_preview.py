"""Scénarios nocturnes `ui` — l'APERÇU d'une card : son entrée, puis sa sortie (gestes 11 et 11b).

Né le 2026-10-12 de deux défauts relevés par Fabien le même jour : dans le Describer, ouvrir l'aperçu
de la card disait « No media URL available » ; dans le Reader, un clic sur le fichier d'entrée
n'ouvrait rien. Le geste 11 existait (`<app>.processing`), mais il n'est JOUÉ que là où un
traitement réel tourne sans GPU — le converter seul. Les faces TEXTE (Describer, Reader,
Transcriber) n'étaient donc jamais ouvertes par aucun scénario, et l'ENTRÉE d'aucune card.

CE QU'IL FAIT, sans GPU et sans connaître aucune app :
  1. monte un élément par le dépôt ordinaire (`_monter_un_lot`) ;
  2. lui POSE un résultat en base, comme `<app>.worker_death` pose un état de crash : le champ que
     la spec de détail déclare (`result_text`, sinon `result_file`), avec un témoin de la nature
     que l'app déclare produire (`APP_CATALOG.output_types`) ;
  3. clique le NOM d'entrée de la card (`.preview-media-link`) → la visionneuse doit MONTRER
     quelque chose, puis passer sur sa face Sortie par sa propre bascule ;
  4. double-clique l'aperçu de la card (`.wama-card-preview`) → la visionneuse commune, avec la
     face Entrée dans sa bascule quand la spec en déclare une. Une app qui intercepte
     `wama:card-expand` (transcriber) ouvre sa propre modale : dit en ⚠, elle n'a pas les faces.
     Une card FILLE de lot a son aperçu comme une card seule (enhancer aligné le 2026-10-12).
  4bis. (2026-10-13) sélectionne la card : le bouton d'agrandissement de l'aperçu du VOLET reçoit le
     clic, n'est pas posé sur l'aperçu, et ouvre la visionneuse commune ;
  5. (2026-10-13) passe au clavier de cette card à l'autre élément monté — face gardée — et, la
     visionneuse refermée, exige que le volet sélectionne la card d'arrivée.
Une erreur d'aperçu (le toast que lève `media-preview.js`) est un ÉCHEC, jamais un constat.

Trois matrices COMMUNES, sans élément monté : `common.preview_layout` (la place de la bascule des
faces, par nature de fichier), `common.preview_navigation` (les gestes de navigation : fichiers
d'un élément, cards voisines, face gardée, gestionnaire de fichiers, galerie et surcouche) et
`common.preview_during` (2026-10-20 : un élément EN COURS suivi en direct sur sa face Pendant).

Module à part d'`ui_smoke.py` (même raison qu'`ui_smoke_panel`) ; il en réutilise les briques et
ne redéfinit rien. ⚠ Tout l'ORM est HORS du contexte Playwright (`SynchronousOnlyOperation`).
"""
import os
import re

from .ui_smoke import (BASE_URL, IDS_CARDS_JS, _exiger_la_page, _garde_de_montage, _image_temoin,
                       _in_plain_thread, _monter_un_lot, _motif_skip, _test_session_key,
                       _total_nettoye, _wav_silence, discoverable_apps, discoverable_pages,
                       _element_model, _element_surface, witness_glb)
from .ui_smoke_matching import _cookie

PAGE_TIMEOUT_MS = 90000
RESULT_TEXT = 'Résultat témoin du geste « aperçu » (scénario nocturne).'

#: Pose une sonde sur les deux voies par lesquelles la modale dit son échec (`showPreviewError`) :
#: le toast du gestionnaire de fichiers, sinon le toast global. Lue après chaque geste.
JS_PROBE = """() => {
    window.__previewErrors = [];
    const keep = (m) => window.__previewErrors.push(String(m));
    const wrap = (owner, name) => {
        const original = owner && owner[name];
        if (typeof original !== 'function' || original.__wamaProbe) return;
        const probe = function (message, kind) {
            if (kind === 'danger' || kind === 'error') keep(message);
            return original.apply(this, arguments);
        };
        probe.__wamaProbe = true;
        owner[name] = probe;
    };
    wrap(window.FileManager, 'showToast');
    wrap(window, 'showToast');
}"""

#: Ce que montre la visionneuse commune : un élément de CONTENU dans son conteneur (pas les
#: boutons de navigation ni la bascule des faces), et le texte d'un `<pre>` (une erreur de
#: chargement s'y écrit). `null` : aucune visionneuse commune ouverte.
JS_SHOWN = """() => {
    const modal = document.querySelector('#wamaMediaPreviewModal.show');
    if (!modal) return null;
    const box = modal.querySelector('.preview-container');
    // (Les bascules ne sont plus DANS le conteneur depuis le 2026-10-13 : emplacement dédié sous lui.)
    const parts = box ? Array.from(box.children).filter(e => !e.matches('.wama-preview-nav-btn')) : [];
    const media = box && box.querySelector('video, audio, img, embed, pre, canvas, [data-wama-3d], .wama-audio-player');
    const pre = box && box.querySelector('pre');
    // Le nom d'un contenu : sa balise, sinon (un <div> de lecteur, un conteneur) sa classe.
    const named = (e) => e.tagName === 'DIV' && e.className
        ? String(e.className).split(' ')[0] : e.tagName.toLowerCase();
    return {parts: parts.length,
            media: media ? named(media) : (parts[0] ? named(parts[0]) : ''),
            text: pre ? pre.textContent.slice(0, 80) : '',
            sides: Array.from(modal.querySelectorAll('.wama-modal-sides button'))
                        .map(b => b.textContent.trim())};
}"""


#: La PLACE de la bascule des faces (Entrée | … | Sortie) et des vues dans la visionneuse : sa boîte
#: ne croise pas celle de l'aperçu, elle est AU-DESSUS de lui (des onglets, depuis le 2026-10-14 —
#: sous lui avant), et visible sans défiler. Demande de Fabien (2026-10-13) : posée sur l'aperçu,
#: elle recouvrait la barre d'outils du lecteur PDF, le haut d'un texte, l'image ou la vidéo à tout
#: l'écran. `null` : pas de visionneuse ou pas de bascule.
#: Et les FLÈCHES de navigation (2026-10-15, Fabien : posées sur l'aperçu, elles masquaient le
#: bouton de lecture d'un son) : `nav_cross` = une flèche AFFICHÉE croise le contenu.
JS_SIDES_LAYOUT = """() => {
    const m = document.querySelector('#wamaMediaPreviewModal.show');
    if (!m) return null;
    const box = m.querySelector('.preview-container');
    const content = box && Array.from(box.children).find(e => !e.matches('.wama-preview-nav-btn'));
    const bars = Array.from(m.querySelectorAll('.wama-modal-sides, .wama-modal-variants'));
    if (!content || !bars.length) return null;
    const r = e => e.getBoundingClientRect();
    const c = r(content);
    const media = box.querySelector('img, video, embed, pre');
    // La bande fine sous une vidéo (2026-11-16) a sa ligne : l'image remplit le reste.
    const strip = content.querySelector('.wama-viewer-strip');
    const navs = Array.from(m.querySelectorAll('.wama-preview-nav-btn'))
        .filter(b => getComputedStyle(b).display !== 'none' && r(b).width > 0);
    // Le média et sa bande DANS leur conteneur (2026-12-09 : à tout l'écran, une vidéo 720p gardait
    // sa taille naturelle, débordait des deux côtés et sa bande passait sur la zone temporelle) ; la
    // ligne de Comparer sur toute la hauteur de la référence (elle s'arrêtait au bas de l'enveloppe).
    const k = r(box);
    const out = e => !!e && (r(e).top < k.top - 1 || r(e).bottom > k.bottom + 1);
    const base = box.querySelector('.wama-compare-base'), handle = box.querySelector('.wama-compare-handle');
    // La ligne menée aux DEUX BORDS (2026-12-26, relevé par Fabien : le bouton de la ligne y sortait
    // de la référence et faisait défiler l'hôte de côté) : le bouton — sa largeur est celle que la
    // feuille déclare, `--wama-compare-knob` — reste dans l'enveloppe du composant, et aucun
    // conteneur de la visionneuse n'y gagne un défilement horizontal. Le curseur est rendu ensuite.
    const wrap = box.querySelector('.wama-compare'), range = box.querySelector('.wama-compare-range');
    let knob_out = false;
    if (wrap && handle && range) {
        const half = (parseFloat(getComputedStyle(wrap).getPropertyValue('--wama-compare-knob')) || 26) / 2;
        const scrolls = () => { for (let e = wrap; e && e !== m.parentElement; e = e.parentElement) {
            if (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== 'visible') return true; }
            return false; };
        const before = range.value;
        for (const at of ['0', '100']) {
            range.value = at;
            range.dispatchEvent(new Event('input', {bubbles: true}));
            const h = r(handle), w = r(wrap), centre = (h.left + h.right) / 2;
            if (centre - half < w.left - 1 || centre + half > w.right + 1 || scrolls()) knob_out = true;
        }
        range.value = before;
        range.dispatchEvent(new Event('input', {bubbles: true}));
    }
    return {
        spills: out(media) || out(strip),
        line_short: !!(base && handle) && Math.abs(r(handle).height - r(base).height) > 2,
        knob_out: knob_out,
        navs: navs.length,
        nav_cross: navs.some(b => { const s = r(b);
            return !(s.right <= c.left + 0.5 || s.left >= c.right - 0.5 || s.bottom <= c.top || s.top >= c.bottom); }),
        bars: bars.map(b => { const s = r(b); return {
            cross: !(s.bottom <= c.top || s.top >= c.bottom || s.right <= c.left || s.left >= c.right),
            above: s.bottom <= c.top + 0.5,
            visible: s.top >= 0 && s.bottom <= window.innerHeight}; }),
        fills: media ? r(media).height >= c.height - (strip ? r(strip).height : 0) - 2 : true,
        strip: strip ? {h: r(strip).height, w: r(strip).width, scroll: strip.scrollWidth > strip.clientWidth + 1} : null,
    };
}"""

#: Basculer la visionneuse à tout l'écran (`on`) ou la rendre à sa taille.
JS_FULL = """(on) => {
    const t = document.querySelector('#wamaMediaPreviewModal .wama-preview-full-toggle');
    const d = document.querySelector('#wamaMediaPreviewModal .modal-dialog');
    if (t && d && d.classList.contains('modal-fullscreen') !== on) t.click();
}"""


#: Le bouton d'agrandissement de l'aperçu du VOLET. Relevé par Fabien le 2026-10-13 : visible mais
#: inerte (un décor en `pointer-events:none`), et posé en absolu SUR l'aperçu, par-dessus
#: l'ascenseur d'un texte long. `receives` : au centre du bouton, c'est lui qui reçoit le clic.
JS_PANEL_EXPAND = """() => {
    const host = document.getElementById('preview-container');
    const btn = document.querySelector('.wama-preview-expand');
    if (!host || !btn) return {host: !!host, button: !!btn};
    const b = btn.getBoundingClientRect(), h = host.getBoundingClientRect();
    const hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    return {host: true, button: true, sized: b.width > 4 && b.height > 4,
            receives: !!hit && btn.contains(hit),
            crosses: !(b.bottom <= h.top || b.top >= h.bottom || b.right <= h.left || b.left >= h.right)};
}"""


def panel_expand_fault(state) -> str:
    """'' si le bouton d'agrandissement du volet est un vrai bouton, hors de l'aperçu ; sinon ce
    qui cloche. `None` ou pas d'hôte : la page n'a pas d'aperçu de volet, rien à juger."""
    if not state or not state.get('host'):
        return ''
    if not state.get('button'):
        return "volet : l'aperçu n'a pas de bouton d'agrandissement"
    if not state.get('sized'):
        return "volet : le bouton d'agrandissement n'a pas de taille (masqué)"
    if state.get('crosses'):
        return "volet : le bouton d'agrandissement est posé SUR l'aperçu (il en recouvre l'ascenseur)"
    if not state.get('receives'):
        return "volet : le bouton d'agrandissement ne reçoit pas le clic (décor ou recouvert)"
    return ''


def _check_panel_expand(page, card_sel: str, faults: list, findings: list):
    """La card sélectionnée, son aperçu dans le volet s'agrandit par SON bouton : la visionneuse
    commune s'ouvre (le même geste que le double-clic sur l'aperçu)."""
    page.locator(card_sel).first.click(position={'x': 6, 'y': 6}, timeout=6000)
    try:
        page.wait_for_selector('.wama-preview-expand', state='attached', timeout=10000)
    except Exception:
        pass                         # le verdict ci-dessous dit ce qui manque
    fault = panel_expand_fault(page.evaluate(JS_PANEL_EXPAND))
    if fault:
        faults.append(fault)
        return
    shown, errors = _open_and_read(page, lambda: page.locator('.wama-preview-expand').first.click(timeout=4000))
    fault = _verdict("agrandissement de l'aperçu du volet", shown, errors)
    if fault:
        faults.append(fault)
    else:
        findings.append(f"volet : le bouton d'agrandissement ouvre la visionneuse ({_seen(shown)})")
    _close(page)


def sides_layout_fault(layout, where: str, must_fill: bool = False) -> str:
    """'' si la bascule a SA place (au-dessus de l'aperçu, sans le croiser, visible), sinon ce qui
    cloche. `must_fill` : à tout l'écran, une image ou une vidéo prend la hauteur disponible."""
    if not layout:
        return ''
    for bar in layout['bars']:
        if bar['cross']:
            return f"{where} : la bascule des faces RECOUVRE l'aperçu"
        if not bar['above']:
            return f"{where} : la bascule des faces n'est pas AU-DESSUS de l'aperçu"
        if not bar['visible']:
            return f"{where} : la bascule des faces sort de l'écran"
    if layout.get('nav_cross'):
        return f"{where} : une flèche de navigation recouvre l'aperçu"
    if layout.get('spills'):
        return f"{where} : le média ou sa bande DÉBORDE de l'aperçu (sur les onglets ou la zone temporelle)"
    if layout.get('line_short'):
        return f"{where} : la ligne de Comparer ne couvre pas toute la hauteur de la référence"
    if layout.get('knob_out'):
        return (f"{where} : menée au bord, la ligne de Comparer sort son bouton de la référence "
                "(ou fait défiler l'aperçu de côté)")
    if must_fill and not layout['fills']:
        return f"{where} : le média ne prend pas la hauteur disponible"
    strip = layout.get('strip')
    if strip and (strip['h'] < 20 or strip['scroll']):
        return f"{where} : la bande fine sous la vidéo est écrasée ou coupée ({strip})"
    return ''


def _check_sides_layout(page, where: str, faults: list):
    """La place de la bascule, la visionneuse à sa taille PUIS à tout l'écran (rendue ensuite)."""
    for full in (False, True):
        page.evaluate(JS_FULL, full)
        page.wait_for_timeout(500)
        fault = sides_layout_fault(page.evaluate(JS_SIDES_LAYOUT),
                                   f"{where} ({'tout l’écran' if full else 'modale'})")
        if fault:
            faults.append(fault)
    page.evaluate(JS_FULL, False)


def _check_contrast(page, where: str, faults: list, findings: list, context: str = ''):
    """Le contraste de l'état montré (`ui_smoke_contrast`) : un texte illisible est un défaut ;
    les composants faibles se disent dans les constats."""
    from .ui_smoke_contrast import contrast_verdict, measure_contrast
    try:
        found, weak = contrast_verdict(measure_contrast(page, context), where)
    except Exception as exc:                      # la mesure ne doit pas masquer le geste mesuré
        findings.append(f"contraste ({where}) non mesuré : {type(exc).__name__}")
        return
    faults.extend(found)
    if weak:
        findings.append(f"contraste ({where}) : faibles " + ', '.join(f'{k} ×{v}' for k, v in weak.most_common(4)))


def _store_a_witness_result(app: str, item_id) -> tuple:
    """Pose sur l'élément le résultat que sa spec DÉCLARE, et SUCCESS. Rend (ce qui a été posé,
    fichier témoin à retirer ou None) — ou (None, raison) si la spec ne nomme aucun champ."""
    from django.conf import settings
    from django.db.models import FileField

    from wama.common.app_registry import _result_natures
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.media_paths import app_media_dir
    from wama.common.utils.preview_registry import PreviewRegistry

    model = _element_model(app)
    spec = (DetailRegistry.get(_element_surface(app)) or {}).get('spec') or {}
    fields = {f.name: f for f in model._meta.fields}
    changes = {'status': 'SUCCESS'} if 'status' in fields else {}
    text_field = spec.get('result_text')
    if isinstance(text_field, str) and text_field in fields:
        model.objects.filter(pk=item_id).update(**changes, **{text_field: RESULT_TEXT})
        return f'texte posé dans `{text_field}`', None
    declared = spec.get('result_file')
    names = [declared] if isinstance(declared, str) else list(declared or [])
    file_field = next((n for n in names if isinstance(fields.get(n), FileField)), None)
    if not file_field:
        return None, "la spec de détail ne nomme aucun champ de résultat (texte ou fichier)"
    natures = _result_natures(app) or ['image']
    nature = next((n for n in natures if n in ('audio', 'image', 'document', '3d')), None)
    if nature is None:
        return None, f"aucun témoin pour la nature déclarée {natures} (vidéo seule)"
    ext, data = {'audio': ('.wav', _wav_silence()), 'image': ('.png', _image_temoin('.png')),
                 'document': ('.txt', RESULT_TEXT.encode('utf-8')),
                 '3d': ('.glb', witness_glb(animated=False))}[nature]
    owner = model.objects.values_list('user_id', flat=True).get(pk=item_id)
    rel = f"{app_media_dir(app, owner, 'output')}/smoke_preview_{item_id}{ext}"
    path = os.path.join(str(settings.MEDIA_ROOT), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as out:
        out.write(data)
    model.objects.filter(pk=item_id).update(**changes, **{file_field: rel})
    return f'fichier {nature} posé dans `{file_field}`', path


def _entry_declared(app: str) -> bool:
    """La spec déclare-t-elle une entrée (`source_file` ou `source_text`) ?"""
    from wama.common.utils.detail_registry import DetailRegistry
    spec = (DetailRegistry.get(_element_surface(app)) or {}).get('spec') or {}
    return bool(spec.get('source_file') or spec.get('source_text'))


def _open_and_read(page, opener, timeout_ms=20000):
    """Joue `opener` (le geste), attend une visionneuse, rend (ce qu'elle montre, erreurs d'aperçu).
    Ce qu'elle montre vaut `{'own': True}` quand la modale ouverte est celle de l'app."""
    page.evaluate(JS_PROBE)
    opener()
    try:
        page.wait_for_selector('#wamaMediaPreviewModal.show, .modal.show', timeout=timeout_ms)
    except Exception:
        return None, page.evaluate('() => window.__previewErrors || []')
    page.wait_for_timeout(800)          # le contenu se construit après l'ouverture
    shown = page.evaluate(JS_SHOWN) or {'own': True}
    return shown, page.evaluate('() => window.__previewErrors || []')


def _verdict(what: str, shown, errors) -> str:
    """'' si la visionneuse montre un contenu sans erreur, sinon ce qui manque."""
    if errors:
        return f"{what} : erreur d'aperçu « {' | '.join(errors)} »"
    if shown is None:
        return f"{what} : aucune visionneuse ne s'ouvre"
    if shown.get('own'):
        return ''
    if not shown.get('parts'):
        return f"{what} : la visionneuse s'ouvre VIDE"
    if shown.get('text', '').startswith(('Erreur', 'Aperçu indisponible')):
        return f"{what} : « {shown['text']} »"
    return ''


def _seen(shown) -> str:
    """Ce que la visionneuse a montré, en clair : la modale PROPRE à l'app, ou le premier
    élément de contenu de la visionneuse commune (balise, sinon classe — un lecteur WaveSurfer)."""
    if shown.get('own'):
        return "modale propre à l'app"
    return shown.get('media') or 'contenu'


def _close(page):
    """Referme la visionneuse ET attend la fin de son fondu : le fond Bootstrap qui reste une
    fraction de seconde intercepte le geste suivant (mesuré le 2026-10-12 : le double-clic sur
    l'aperçu expirait derrière le fond de la visionneuse d'entrée, refermée par Échap).
    ⚠ Et pas PENDANT son ouverture : Bootstrap ignore Échap et `hide()` tant que le fondu d'entrée
    court — un geste qui referme aussitôt ouvert laissait la visionneuse ouverte (2026-10-13)."""
    page.wait_for_timeout(400)
    page.keyboard.press('Escape')
    page.evaluate("""() => document.querySelectorAll('.modal.show').forEach(m => {
        const i = window.bootstrap && bootstrap.Modal.getInstance(m); if (i) i.hide(); })""")
    page.wait_for_function("() => !document.querySelector('.modal.show, .modal-backdrop')",
                           timeout=8000)


def _check_card_navigation(page, card: str, ident, other, faults: list, findings: list):
    """La visionneuse ouverte sur l'entrée de `ident` passe, au clavier, à la card `other` (↑/↓ —
    deux cards au résultat posé), en GARDANT la face regardée ; refermée sur `other`, le volet la
    sélectionne. Mesuré le 2026-10-13 avant le correctif : les flèches ne faisaient rien dans la
    visionneuse, et ↓ déplaçait la sélection du volet DERRIÈRE elle."""
    seq = page.evaluate("""(sel) => { const c = document.querySelector(sel), P = window.WamaMediaPreview;
        return c && P && P.cardSequence ? P.cardSequence(c).map(e => e.dataset.id) : null; }""",
                        card.format(ident))
    if not seq or ident not in seq or other not in seq:
        faults.append(f"navigation : #{ident} et #{other} absentes de la séquence de la visionneuse ({seq})")
        return
    i, j = seq.index(ident), seq.index(other)
    key = 'ArrowDown' if j > i else 'ArrowUp'
    link = page.locator(card.format(ident) + ' .preview-media-link[data-preview-url]').first
    if link.count():
        opener = lambda: link.click(timeout=6000)             # noqa: E731
    else:
        preview = page.locator(card.format(ident) + ' .wama-card-preview').first
        opener = lambda: preview.dblclick(timeout=6000)       # noqa: E731
    shown, errors = _open_and_read(page, opener)
    if shown is None or shown.get('own') or errors:
        _close(page)
        return                       # l'ouverture elle-même est jugée par les gestes ci-dessus
    before = page.evaluate(JS_NAV_STATE) or {}
    for _ in range(abs(j - i)):
        page.keyboard.press(key)
        page.wait_for_timeout(250)
    want = f'{j + 1} / {len(seq)}'
    try:
        page.wait_for_function(
            """(w) => { const m = document.querySelector('#wamaMediaPreviewModal.show');
                const c = m && m.querySelector('.wama-preview-counter');
                const t = c ? c.textContent.trim() : '';
                return t === w || t.startsWith(w + ' ·'); }""", arg=want, timeout=8000)
    except Exception:
        faults.append(f"navigation : {key} ne mène pas à la card #{other} (vu {page.evaluate(JS_NAV_STATE)})")
        _close(page)
        return
    after = page.evaluate(JS_NAV_STATE) or {}
    if before.get('face') and after.get('face') != before.get('face'):
        faults.append(f"navigation : la face « {before['face']} » n'est pas gardée (« {after.get('face')} »)")
    _close(page)
    try:
        page.wait_for_function(
            "(id) => !!document.querySelector('[data-id=\"' + id + '\"].inspector-selected')",
            arg=str(other), timeout=6000)
    except Exception:
        faults.append(f"navigation : refermée sur la card #{other}, le volet ne la sélectionne pas")
        return
    # Les flèches DU VOLET (visionneuse fermée) : la sélection repart vers `ident` et l'aperçu du
    # volet est REFAIT (marqué avant, il doit avoir été remplacé) — l'autre lecture du défaut.
    back = 'ArrowUp' if key == 'ArrowDown' else 'ArrowDown'
    page.evaluate("() => { const h = document.getElementById('preview-container');"
                  " if (h && h.firstElementChild) h.firstElementChild.dataset.navProbe = 'old'; }")
    page.keyboard.press(back)
    try:
        page.wait_for_function(
            """([id, pos]) => { const sel = document.querySelector('.inspector-selected[data-id]');
                const h = document.getElementById('preview-container');
                return sel && sel.dataset.id === id && h && !h.querySelector('[data-nav-probe]')
                    && h.children.length > 0; }""",
            arg=[str(seq[j - 1 if back == 'ArrowUp' else j + 1]), j], timeout=8000)
    except Exception:
        faults.append(f"volet : {back} ne sélectionne pas la card voisine ou ne refait pas son aperçu")
        return
    findings.append(f"navigation #{ident} → #{other} ({key}, face « {before.get('face') or '—'} » "
                    f"gardée), volet resynchronisé, {back} du volet refait son aperçu")


def check_app_preview(app: str, url_path: str):
    """Entrée puis sortie d'une card, ouvertes comme le fait l'utilisateur. (ok, détail)."""
    from playwright.sync_api import sync_playwright

    from wama.common.sandbox import twins_with_copied_views
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.preview_registry import PreviewRegistry

    if _element_model(app) is None:
        raise SkipScenario("aucun modèle d'élément déclaré (PreviewRegistry) — rien à prévisualiser")
    if app in twins_with_copied_views():
        # Même règle que les contrats génériques : une COPIE figée ne suit pas le code réel.
        raise SkipScenario("jumelle aux vues COPIÉES (`sandbox.twins_with_copied_views`) — ses "
                           "gabarits datent de la copie, le geste mesure le code réel")
    url = f"{BASE_URL.rstrip('/')}{url_path}"
    token = _test_session_key(app)
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    card = '.wama-card[data-id="{}"]:not(.is-batch)'
    witness = witness2 = None
    detail = ''
    with _garde_de_montage(app, 'preview') as cleaned:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1600, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                resp = page.goto(url, wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
                wrong_page = _exiger_la_page(page, resp, url)
                if wrong_page:
                    return wrong_page
                page.wait_for_timeout(1200)
                before = set(page.evaluate(IDS_CARDS_JS))
                _monter_un_lot(page, app, n=2)
                page.goto(url, wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
                new_ids = [i for i in page.evaluate(IDS_CARDS_JS) if i not in before]
                if not new_ids:
                    raise SkipScenario("aucun élément créé par le montage — rien à prévisualiser")
                ident = new_ids[0]
                posed, witness = _in_plain_thread(_store_a_witness_result, app, ident)
                if posed is None:
                    raise SkipScenario(f"élément #{ident} : {witness}")
                # Le second élément a aussi son résultat : la visionneuse passe de l'un à l'autre.
                other = new_ids[1] if len(new_ids) > 1 else None
                if other:
                    _posed, witness2 = _in_plain_thread(_store_a_witness_result, app, other)
                page.goto(url, wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
                page.wait_for_timeout(1500)
                page.evaluate("() => document.querySelectorAll('.batch-group .collapse')"
                              ".forEach(c => c.classList.add('show'))")
                findings, faults = [posed], []
                if page.evaluate("(sel) => !!document.querySelector(sel + '.wcv3--batch-child')",
                                 card.format(ident)):
                    findings.append('card fille de lot')
                entry_opened = False

                # ── ENTRÉE : le nom d'entrée de la card ─────────────────────────────────
                link = page.locator(card.format(ident) + ' .preview-media-link[data-preview-url]').first
                if link.count():
                    link.scroll_into_view_if_needed(timeout=3000)
                    shown, errors = _open_and_read(page, lambda: link.click(timeout=6000))
                    fault = _verdict('entrée', shown, errors)
                    if fault:
                        faults.append(fault)
                    else:
                        entry_opened = not shown.get('own')
                        findings.append(f"entrée → {_seen(shown)}")
                        # Le NOM d'entrée ouvre la face Entrée — pas la face par défaut d'un élément
                        # terminé, la Sortie (relevé par Fabien sur le Describer le 2026-10-13 : cinq
                        # cards ne demandaient pas `?side=input`, et ce geste ne regardait pas la face).
                        face = (page.evaluate(JS_NAV_STATE) or {}).get('face', '')
                        if entry_opened and 'Entrée' in shown.get('sides', []) and face != 'Entrée':
                            faults.append(f"entrée : le nom d'entrée ouvre la face « {face} », pas l'Entrée")
                        if entry_opened:
                            _check_sides_layout(page, 'entrée', faults)
                        # La bascule de la VISIONNEUSE vers la face Sortie (ses propres faces).
                        if 'Sortie' in (shown or {}).get('sides', []):
                            page.evaluate(JS_PROBE)
                            page.locator('#wamaMediaPreviewModal .wama-modal-sides button',
                                         has_text='Sortie').first.click(timeout=4000)
                            page.wait_for_timeout(1500)
                            fault = _verdict('bascule vers la Sortie dans la visionneuse',
                                             page.evaluate(JS_SHOWN),
                                             page.evaluate('() => window.__previewErrors || []'))
                            if fault:
                                faults.append(fault)
                            else:
                                findings.append('bascule Entrée → Sortie')
                    _close(page)
                elif _in_plain_thread(_entry_declared, app):
                    faults.append("la card n'offre AUCUN accès à son entrée (`.preview-media-link`) "
                                  "alors que la spec en déclare une")
                else:
                    findings.append("pas d'entrée déclarée (spec) — rien à ouvrir")

                # ── SORTIE : l'aperçu de la card ────────────────────────────────────────
                # `.wama-card-preview` SEUL porte le geste : `data-preview-url` n'est requis que
                # pour l'overlay commun — une app qui intercepte `wama:card-expand` ouvre sa
                # propre modale sans lui (transcriber, contrat de `media-preview.js`).
                preview = page.locator(card.format(ident) + ' .wama-card-preview').first
                if not preview.count():
                    # Fille de lot comprise : l'enhancer l'en privait jusqu'au 2026-10-12.
                    faults.append("résultat posé, mais la card n'a aucun aperçu `.wama-card-preview`")
                else:
                    try:
                        page.wait_for_function(
                            "(sel) => { const e = document.querySelector(sel); if (!e) return false;"
                            " const r = e.getBoundingClientRect(); return r.height > 4 && r.width > 4; }",
                            arg=card.format(ident) + ' .wama-card-preview', timeout=15000)
                    except Exception:
                        faults.append("aperçu de la card JAMAIS hydraté (hauteur nulle)")
                    else:
                        preview.scroll_into_view_if_needed(timeout=3000)
                        shown, errors = _open_and_read(page, lambda: preview.dblclick(timeout=6000))
                        fault = _verdict('sortie', shown, errors)
                        if not fault and not shown.get('own') and entry_opened \
                                and 'Entrée' not in shown.get('sides', []):
                            # L'entrée s'ouvre (ci-dessus), la visionneuse de l'élément doit donc
                            # porter sa face Entrée : sans elle, on ne voit que la sortie.
                            fault = "sortie : la visionneuse s'ouvre SANS sa face Entrée"
                        if fault:
                            faults.append(fault)
                        elif shown.get('own'):
                            findings.append("⚠ sortie → modale propre à l'app (sans les faces "
                                            "Entrée | Sortie de la visionneuse commune)")
                        else:
                            findings.append(f"sortie → {_seen(shown)}")
                            _check_sides_layout(page, 'sortie', faults)
                            _check_contrast(page, 'visionneuse', faults, findings,
                                            context='#wamaMediaPreviewModal')
                        _close(page)

                # ── VOLET : l'aperçu de la card sélectionnée s'agrandit par son bouton ──────
                _check_panel_expand(page, card.format(ident), faults, findings)
                # La file HABITÉE et le volet de la card sélectionnée : les états que la page vide
                # de `common.contrast` ne montre pas (2026-10-16).
                _check_contrast(page, 'file et volet', faults, findings)

                # ── NAVIGATION : d'une card à l'autre, la face gardée, le volet resynchronisé ──
                if other:
                    _check_card_navigation(page, card, ident, other, faults, findings)
                if js_errors:
                    faults.append(f"JS en erreur : {' | '.join(js_errors)}")
                if faults:
                    return False, f"élément #{ident} : " + ' ; '.join(faults)
                detail = f"élément #{ident} : " + ' ; '.join(findings)
            except SkipScenario:
                raise
            except Exception as exc:
                if 'Timeout' in type(exc).__name__ and 'goto' in str(exc):
                    raise SkipScenario(_motif_skip(exc))
                raise
            finally:
                browser.close()
                for path in (witness, witness2):
                    if path and os.path.isfile(str(path)):
                        os.remove(path)
    if cleaned:
        detail += f" ; {_total_nettoye(cleaned)} objet(s) de montage nettoyé(s)"
    return True, detail


#: Les natures de fichier que la visionneuse rend différemment — chacune pose ses onglets au-dessus d'elle.
LAYOUT_CASES = (('image', 'w.png', 'image/png'), ('vidéo', 'w.webm', 'video/webm'),
                ('audio', 'w.wav', 'audio/wav'), ('pdf', 'w.pdf', 'application/pdf'),
                ('texte', None, 'text/plain'))
LAYOUT_VIEWPORTS = ((1600, 1000), (1280, 700))
_LAYOUT_SIDES = {'has_input': True, 'has_output': True, 'comparable': True,
                 'faces': [{'key': 'detect', 'label': 'Détection', 'icon': 'fa-eye'}]}
#: Une adresse d'élément que le test SERT lui-même (Comparer y demande ses deux faces).
_LAYOUT_ITEM = '/common/preview/none/0/'


def _layout_payload(url: str, base: str) -> dict:
    """La face que sert `page.route` à Comparer : l'image témoin ; l'ENTRÉE porte des détections,
    comme celle de l'anonymizer — sa référence est alors dans le conteneur de la surcouche, où la
    ligne de Comparer s'arrêtait à tout l'écran (2026-12-09)."""
    face = {'url': base + 'w.png', 'mime_type': 'image/png', 'name': 'témoin',
            'side': 'input' if 'side=input' in url else 'output', 'sides': _LAYOUT_SIDES}
    if face['side'] == 'input':
        face['overlay'] = {'doc': {'version': 1, 'media': 'image', 'width': 640, 'height': 360,
                                   'frames': [{'i': 0, 'd': [{'box': [8, 8, 120, 60], 'label': 'témoin'}]}]}}
    return face


def _layout_witnesses(folder: str):
    """Les fichiers témoins de la matrice — de vraies tailles (une image 1×1 ne dit rien d'une
    mise en page). La vidéo aussi : elle était un fichier VIDE, jugé sans effet (« la géométrie
    d'un `<video>` ne dépend pas de son contenu ») — sans métadonnées, une vidéo vaut 300×150, et le
    débordement d'une 720p à tout l'écran passait inaperçu (2026-12-09). Une seconde 1280×720 en VP9,
    que décode le Chromium du banc, par le ffmpeg de WAMA (comme `ui_smoke_preview_sync`)."""
    import subprocess

    from fpdf import FPDF
    from PIL import Image

    from wama.common.utils.ffmpeg_utils import adapt_path_for_ffmpeg, get_ffmpeg_exe
    os.makedirs(folder, exist_ok=True)
    Image.new('RGB', (640, 360), (40, 90, 160)).save(os.path.join(folder, 'w.png'))
    with open(os.path.join(folder, 'w.wav'), 'wb') as out:
        out.write(_wav_silence(2.0))
    ffmpeg = get_ffmpeg_exe()
    subprocess.run([ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x285aa0:s=1280x720:r=25:d=1',
                    '-c:v', 'libvpx-vp9', '-b:v', '0', '-crf', '40', '-deadline', 'realtime', '-cpu-used', '8',
                    adapt_path_for_ffmpeg(os.path.join(folder, 'w.webm'), ffmpeg)], check=True, timeout=120)
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font('Helvetica', size=14)
    pdf.cell(0, 10, 'Temoin de mise en page')
    pdf.output(os.path.join(folder, 'w.pdf'))
    with open(os.path.join(folder, 'w.html'), 'w', encoding='utf-8') as out:
        out.write('<!doctype html><title>t</title><p>Document rendu témoin</p>'
                  '<script>parent.__wamaFrameScript = true;</script>')


#: Le CADRE ISOLÉ d'un document rendu (`WamaMediaPreview.documentFrameHtml`, 2026-10-29), vu là où
#: il se monte : la visionneuse et l'aperçu en ligne d'une card. Rendu : le `sandbox` de chaque
#: cadre (vide = aucune permission), l'inertie du cadre de card, et si le script du témoin a tourné.
JS_DOCUMENT_FRAMES = """async (url) => {
    window.__wamaFrameScript = false;
    const host = document.createElement('div');
    host.className = 'wama-card-preview';
    document.body.appendChild(host);
    window.WamaMediaPreview.renderInline(host, {url: url, mime_type: 'text/html', name: 'témoin'});
    const inline = host.querySelector('iframe');
    const out = {inline: inline && inline.getAttribute('sandbox'),
                 inert: inline && inline.style.pointerEvents};
    window.showPreviewModal({url: url, mime_type: 'text/html', name: 'témoin'});
    for (let i = 0; i < 40 && !document.querySelector('#wamaMediaPreviewModal.show iframe'); i++)
        await new Promise(r => setTimeout(r, 100));
    const viewer = document.querySelector('#wamaMediaPreviewModal.show iframe');
    out.viewer = viewer && viewer.getAttribute('sandbox');
    await new Promise(r => setTimeout(r, 800));
    out.script = window.__wamaFrameScript;
    host.remove();
    return out;
}"""


def document_frames_fault(seen: dict) -> str:
    """Le défaut du cadre isolé, '' s'il n'y en a pas."""
    if not seen or seen.get('inline') != '' or seen.get('viewer') != '':
        return f"document rendu : cadre non isolé ({seen})"
    if seen.get('inert') != 'none':
        return "document rendu : le cadre d'une card prend les gestes (le double-clic n'atteint plus la page)"
    if seen.get('script'):
        return 'document rendu : le script du document a tourné'
    return ''


def check_preview_layout():
    """La bascule des faces de la visionneuse a SA place pour chaque nature de fichier (image,
    vidéo, audio, PDF, texte, et Comparer), visionneuse à sa taille et à tout l'écran, sur deux
    tailles d'écran. Pilote la visionneuse COMMUNE directement (`showPreviewModal`) : aucun
    élément monté, aucune tâche. (ok, détail)."""
    import json
    import shutil

    from django.conf import settings
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    apps = list(discoverable_apps())
    token = _test_session_key(apps[0][0]) if apps else None
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    folder, base = _witness_folder(token, 'smoke_preview_layout')
    _in_plain_thread(_layout_witnesses, folder)
    # Une SÉQUENCE de deux éléments : les flèches de navigation s'affichent, leur place se mesure.
    opened = """([data, sides, item]) => { const face = Object.assign({}, data,
        {name: 'témoin', side: 'output', sides: sides, _baseUrl: item});
        window.showPreviewModalWithNav(face, [face, face], 0); }"""
    faults, measured, arrows = [], 0, 0
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                for width, height in LAYOUT_VIEWPORTS:
                    context = browser.new_context(viewport={'width': width, 'height': height})
                    context.add_cookies(_cookie(token))
                    page = context.new_page()
                    js_errors = []
                    page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                    page.route(f'**{_LAYOUT_ITEM}**', lambda route: route.fulfill(
                        content_type='application/json', body=json.dumps(_layout_payload(route.request.url, base))))
                    page.goto(f"{BASE_URL.rstrip('/')}{apps[0][1]}", wait_until='networkidle',
                              timeout=PAGE_TIMEOUT_MS)
                    screen = f'{width}×{height}'
                    for name, file_name, mime in LAYOUT_CASES:
                        data = ({'url': base + file_name, 'mime_type': mime} if file_name
                                else {'content': 'Ligne de texte\n' * 80, 'mime_type': mime})
                        page.evaluate(opened, [data, _LAYOUT_SIDES, _LAYOUT_ITEM])
                        page.wait_for_selector('#wamaMediaPreviewModal.show', timeout=8000)
                        for full in (False, True):
                            page.evaluate(JS_FULL, full)
                            page.wait_for_timeout(600)
                            layout = page.evaluate(JS_SIDES_LAYOUT)
                            fault = sides_layout_fault(
                                layout, f"{name}, {'tout l’écran' if full else 'modale'}, {screen}",
                                must_fill=full and name in ('image', 'vidéo'))
                            measured += 1
                            # Une séquence est ouverte : sans flèche affichée, leur place n'est
                            # pas mesurée — le contrôle passerait à vide.
                            if layout and not layout.get('navs'):
                                fault = fault or f"{name}, {screen} : aucune flèche de navigation affichée"
                            # Une vidéo a sa bande fine (2026-11-16) : sans elle, rien ne la pilote.
                            if layout and name == 'vidéo' and not layout.get('strip'):
                                fault = fault or f"vidéo, {screen} : aucune bande fine sous la vidéo"
                            arrows += bool(layout and layout.get('navs'))
                            if fault:
                                faults.append(fault)
                        page.evaluate(JS_FULL, False)
                    # COMPARER : ses deux faces sont servies par la route ci-dessus.
                    for full in (False, True):
                        page.evaluate(JS_FULL, full)
                        page.locator('#wamaMediaPreviewModal .wama-modal-sides button',
                                     has_text='Comparer').first.click(timeout=4000)
                        page.wait_for_selector('#wamaMediaPreviewModal .wama-modal-compare',
                                               timeout=8000)
                        page.wait_for_timeout(600)
                        fault = sides_layout_fault(
                            page.evaluate(JS_SIDES_LAYOUT),
                            f"comparer, {'tout l’écran' if full else 'modale'}, {screen}")
                        measured += 1
                        if fault:
                            faults.append(fault)
                    page.evaluate(JS_FULL, False)
                    _close(page)
                    # Le document rendu : le cadre isolé, dans la visionneuse et dans une card.
                    fault = document_frames_fault(page.evaluate(JS_DOCUMENT_FRAMES, base + 'w.html'))
                    measured += 1
                    if fault:
                        faults.append(f'{fault}, {screen}')
                    _close(page)
                    if js_errors:
                        faults.append(f"{screen} : JS en erreur : {' | '.join(js_errors)}")
                    context.close()
            finally:
                browser.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if faults:
        return False, ' ; '.join(faults)
    return True, (f"{measured} mises en page mesurées ({len(LAYOUT_CASES)} natures + Comparer, "
                  f"modale et tout l'écran, {len(LAYOUT_VIEWPORTS)} tailles d'écran) : la bascule "
                  f"est au-dessus de l'aperçu, sans le recouvrir ; les flèches ({arrows} mesures) "
                  "ne le recouvrent pas ; une vidéo a sa bande fine, entière ; le document rendu "
                  "s'ouvre dans un cadre isolé (visionneuse et card)")


#: L'état de la visionneuse que lisent les gestes de navigation : le fichier montré (titre), le
#: compteur (« 2 / 3 · fichier 1 / 4 »), la face active de la bascule, Comparer affiché ou non.
JS_NAV_STATE = """() => {
    const m = document.querySelector('#wamaMediaPreviewModal.show');
    if (!m) return null;
    const active = m.querySelector('.wama-modal-sides .is-active');
    const counter = m.querySelector('.wama-preview-counter');
    return {title: m.querySelector('.modal-title').textContent.trim(),
            counter: counter && counter.style.display !== 'none' ? counter.textContent.trim() : '',
            face: active ? active.textContent.trim() : '',
            compare: !!m.querySelector('.wama-modal-compare')};
}"""

#: Trois éléments FICTIFS servis par la page elle-même (`page.route`), la sortie du premier en
#: TROIS fichiers et celle du troisième en deux — la sortie multiple d'une génération d'images.
_NAV_FILES = {1: ['o1a', 'o1b', 'o1c'], 2: ['o2'], 3: ['o3a', 'o3b']}
_NAV_SIDES = {'has_input': True, 'has_output': True, 'comparable': True}
_NAV_ITEM = '/common/preview/none/'

#: Les cards fictives, dans un ONGLET actif (la séquence d'une card est celle de son onglet : les
#: cards réelles de la page n'y entrent pas). Leur aperçu est hydraté par la brique commune.
JS_NAV_CARDS = """([ids, item]) => {
    const pane = document.createElement('div');
    pane.className = 'tab-pane active';
    pane.id = 'wamaNavProbe';
    // Sous l'en-tête et hors du volet droit : en tête de page et sur toute la largeur, les onglets
    // de face de la card passaient sous l'un et l'autre, qui prenaient leur clic (2026-12-09).
    const head = document.querySelector('.wama-header');
    pane.style.marginTop = Math.ceil(head ? head.getBoundingClientRect().bottom : 0) + 'px';
    pane.style.maxWidth = '900px';
    ids.forEach(id => {
        const c = document.createElement('div');
        c.className = 'wama-card';
        c.dataset.id = 'nav' + id;
        c.dataset.status = 'SUCCESS';
        c.innerHTML = `<a href="#" class="preview-media-link" data-preview-url="${item}${id}/?side=input">entrée ${id}</a>`
            + `<div class="wama-card-preview" style="min-height:60px" data-preview-url="${item}${id}/?side=output"`
            + ` data-card-preview="${item}${id}/?side=output"></div>`;
        pane.appendChild(c);
    });
    document.body.prepend(pane);
}"""


def _nav_payload(url: str, base: str) -> dict:
    """La face que sert `page.route` pour un élément fictif : l'entrée, ou la sortie (multiple)."""
    import re
    ident = int(re.search(r'/none/(\d+)/', url).group(1))
    if 'side=input' in url:
        return {'url': f'{base}i{ident}.png', 'mime_type': 'image/png', 'name': f'i{ident}.png',
                'side': 'input', 'sides': _NAV_SIDES}
    names = _NAV_FILES[ident]
    files = [{'url': f'{base}{n}.png', 'mime_type': 'image/png', 'name': f'{n}.png'} for n in names]
    face = dict(files[0], side='output', sides=_NAV_SIDES)
    if len(files) > 1:
        face.update(name=f'{len(files)} fichiers', files=files)
    return face


def _nav_witnesses(folder: str):
    from PIL import Image
    os.makedirs(folder, exist_ok=True)
    names = [n for group in _NAV_FILES.values() for n in group] + [f'i{i}' for i in _NAV_FILES]
    for k, name in enumerate(names):
        Image.new('RGB', (320, 180), (30 + 20 * k, 90, 160)).save(os.path.join(folder, f'{name}.png'))


def _session_user_folder(token: str, sub: str) -> str:
    """Un dossier du gestionnaire de fichiers du compte de la session (`users/<id>/temp/<sub>`)."""
    from importlib import import_module

    from django.conf import settings
    store = import_module(settings.SESSION_ENGINE).SessionStore(session_key=token)
    folder = os.path.join(str(settings.MEDIA_ROOT), 'users', str(store.get('_auth_user_id')), 'temp', sub)
    return folder


def _witness_folder(token: str, sub: str) -> tuple:
    """`(dossier, URL)` des témoins d'un scénario, DANS l'arbre du compte de la session.

    Ils vivaient à la racine de `media/` (`smoke_preview_*`) jusqu'au 2026-11-08 : `/media/` est
    désormais servi sous la règle de lecture (`common/utils/media_serving.py`), et un fichier
    hors de l'arbre du compte de test lui serait refusé (403) — l'aperçu ne montrerait rien."""
    from django.conf import settings
    folder = _in_plain_thread(_session_user_folder, token, sub)
    rel = os.path.relpath(folder, str(settings.MEDIA_ROOT)).replace('\\', '/')
    return folder, f'{settings.MEDIA_URL}{rel}/'


def _expect(page, title: str, counter: str = None, face: str = None, compare: bool = None,
            timeout_ms: int = 8000):
    """Attend que la visionneuse montre `title` (et le compteur, la face, Comparer demandés) ;
    rend '' ou ce qu'elle montre à la place."""
    want = {'title': title, 'counter': counter, 'face': face, 'compare': compare}
    try:
        page.wait_for_function(
            """(w) => { const m = document.querySelector('#wamaMediaPreviewModal.show');
                if (!m) return false;
                const c = m.querySelector('.wama-preview-counter');
                const a = m.querySelector('.wama-modal-sides .is-active');
                return m.querySelector('.modal-title').textContent.trim() === w.title
                    && (w.counter == null || (c && c.style.display !== 'none' ? c.textContent.trim() : '') === w.counter)
                    && (w.face == null || (a ? a.textContent.trim() : '') === w.face)
                    && (w.compare == null || !!m.querySelector('.wama-modal-compare') === w.compare)
                    // Comparer : les médias AFFICHÉS sont ceux que nomme le titre (« réf ↔ sortie »).
                    && (w.compare !== true || (() => {
                        const [ref, out] = w.title.split(' ↔ ');
                        const base = m.querySelector('.wama-compare-base');
                        const top = m.querySelector('.wama-compare-top img, .wama-compare-top video');
                        return base && top && base.src.includes(ref) && top.src.includes(out); })()); }""",
            arg=want, timeout=timeout_ms)
        return ''
    except Exception:
        return f"attendu {', '.join(f'{k}={v!r}' for k, v in want.items() if v is not None)} — " \
               f"vu {page.evaluate(JS_NAV_STATE)}"


def check_preview_navigation():
    """La navigation de la visionneuse, geste par geste, sur la brique COMMUNE (`media-preview.js`) :
    les fichiers d'un élément puis l'élément voisin (←/→, boutons ‹ ›), d'élément en élément (↑/↓),
    la face regardée gardée d'une card à l'autre (Entrée, Comparer), à tout l'écran, la vignette
    d'une grille ouverte sur SON fichier ; les fichiers d'un dossier du gestionnaire de fichiers ;
    une galerie et sa surcouche plein écran ; et aucune flèche détournée d'une visionneuse à
    l'autre. Éléments fictifs servis par la page (`page.route`), aucun traitement. (ok, détail)."""
    import json
    import shutil

    from django.conf import settings
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    apps = list(discoverable_apps())
    token = _test_session_key(apps[0][0]) if apps else None
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    # Les témoins à part des quatre fichiers que le scénario lit dans l'arbre (`fm_folder`).
    folder, base = _witness_folder(token, 'smoke_preview_nav_witnesses')
    fm_folder = _in_plain_thread(_session_user_folder, token, 'smoke_preview_nav')
    _in_plain_thread(_nav_witnesses, folder)
    os.makedirs(fm_folder, exist_ok=True)
    for i in range(4):
        shutil.copyfile(os.path.join(folder, 'o1a.png'), os.path.join(fm_folder, f'f{i}.png'))
    faults, steps = [], 0

    def check(fault, what):
        nonlocal steps
        steps += 1
        if fault:
            faults.append(f"{what} : {fault}")

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1600, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                page.route(f'**{_NAV_ITEM}**', lambda route: route.fulfill(
                    content_type='application/json', body=json.dumps(_nav_payload(route.request.url, base))))
                page.goto(f"{BASE_URL.rstrip('/')}{apps[0][1]}", wait_until='networkidle',
                          timeout=PAGE_TIMEOUT_MS)
                page.evaluate(JS_NAV_CARDS, [list(_NAV_FILES), _NAV_ITEM])
                page.wait_for_selector('#wamaNavProbe .wama-preview-tile', timeout=8000)
                keys = page.keyboard
                modal = '#wamaMediaPreviewModal'

                def gesture(what, action, *expected, **kw):
                    """Un geste puis ce que la visionneuse doit montrer ; une panne du geste lui-même
                    (élément absent, visionneuse fermée) est un DÉFAUT nommé, jamais une exception."""
                    try:
                        action()
                    except Exception as exc:
                        check(f"geste impossible ({type(exc).__name__} : {str(exc).splitlines()[0][:120]})", what)
                        return
                    check(_expect(page, *expected, **kw) if expected else '', what)

                def press(key):
                    return lambda: keys.press(key)

                def click(selector, text=None, nth=0):
                    loc = page.locator(selector, has_text=text) if text else page.locator(selector)
                    return lambda: loc.nth(nth).click(timeout=4000)

                def dblclick(selector):
                    return lambda: page.locator(selector).first.dblclick(timeout=4000)

                def close():
                    try:
                        _close(page)
                    except Exception:
                        check('la visionneuse ne se referme pas', 'fermeture')
                        page.evaluate("() => document.querySelectorAll('.modal.show').forEach(m => "
                                      "bootstrap.Modal.getOrCreateInstance(m).hide())")
                        page.wait_for_timeout(600)

                card1 = '#wamaNavProbe .wama-card[data-id="nav1"]'
                # ── CARDS : fichiers puis card voisine, d'une card à l'autre ──────────────────
                gesture("ouverture d'une card (double-clic sur son aperçu)",
                        dblclick(card1 + ' .wama-card-preview small'), 'o1a.png', '1 / 3 · fichier 1 / 3', 'Sortie')
                for title, counter in (('o1b.png', '1 / 3 · fichier 2 / 3'), ('o1c.png', '1 / 3 · fichier 3 / 3'),
                                       ('o2.png', '2 / 3'), ('o3a.png', '3 / 3 · fichier 1 / 2')):
                    gesture(f'→ vers {title}', press('ArrowRight'), title, counter)
                gesture('← vers la card précédente', press('ArrowLeft'), 'o2.png', '2 / 3')
                gesture('← arrive sur le DERNIER fichier de la card précédente', press('ArrowLeft'),
                        'o1c.png', '1 / 3 · fichier 3 / 3')
                gesture('↓ saute à la card suivante', press('ArrowDown'), 'o2.png', '2 / 3')
                gesture('↓', press('ArrowDown'))
                gesture('↓ puis ↑', press('ArrowUp'), 'o2.png', '2 / 3')
                # ── la FACE regardée est gardée d'une card à l'autre ──────────────────────────
                gesture('bascule vers la face Entrée', click(modal + ' .wama-modal-sides button', 'Entrée'),
                        'i2.png', '2 / 3', 'Entrée')
                gesture('la face Entrée gardée à la card suivante', press('ArrowDown'), 'i3.png', '3 / 3', 'Entrée')
                gesture('bouton ‹', click(modal + ' .wama-preview-nav-prev'), 'i2.png', '2 / 3', 'Entrée')
                # ── à TOUT L'ÉCRAN (la modale agrandie) ───────────────────────────────────────
                page.evaluate(JS_FULL, True)
                gesture('bouton › à tout l’écran', click(modal + ' .wama-preview-nav-next'), 'i3.png', '3 / 3', 'Entrée')
                page.evaluate(JS_FULL, False)
                # ── COMPARER suit la navigation : le titre nomme les DEUX fichiers confrontés, une
                #    sortie multiple se compare fichier par fichier (2026-10-13) ────────────────
                gesture('Comparer', click(modal + ' .wama-modal-sides button', 'Comparer'),
                        'i3.png ↔ o3a.png', '3 / 3 · fichier 1 / 2', 'Comparer', compare=True)
                gesture('Comparer gardé à la card précédente', press('ArrowUp'),
                        'i2.png ↔ o2.png', '2 / 3', 'Comparer', compare=True)
                gesture('Comparer : ← arrive sur la DERNIÈRE image de la card précédente', press('ArrowLeft'),
                        'i1.png ↔ o1c.png', '1 / 3 · fichier 3 / 3', 'Comparer', compare=True)
                gesture('Comparer : ← parcourt les images sans quitter Comparer', press('ArrowLeft'),
                        'i1.png ↔ o1b.png', '1 / 3 · fichier 2 / 3', 'Comparer', compare=True)
                gesture('Comparer : →', press('ArrowRight'),
                        'i1.png ↔ o1c.png', '1 / 3 · fichier 3 / 3', 'Comparer', compare=True)
                gesture('Comparer : → après la dernière image, la card suivante', press('ArrowRight'),
                        'i2.png ↔ o2.png', '2 / 3', 'Comparer', compare=True)
                close()
                # ── la VIGNETTE d'une grille ouvre la visionneuse sur SON fichier ────────────
                gesture('clic sur la 2ᵉ vignette', click(card1 + ' .wama-preview-tile', nth=1),
                        'o1b.png', '1 / 3 · fichier 2 / 3', 'Sortie')
                gesture('→ depuis la vignette', press('ArrowRight'), 'o1c.png', '1 / 3 · fichier 3 / 3')
                gesture('Comparer confronte l’image MONTRÉE (la 3ᵉ)',
                        click(modal + ' .wama-modal-sides button', 'Comparer'),
                        'i1.png ↔ o1c.png', '1 / 3 · fichier 3 / 3', 'Comparer', compare=True)
                gesture('de Comparer à la Sortie : la même image', click(modal + ' .wama-modal-sides button', 'Sortie'),
                        'o1c.png', '1 / 3 · fichier 3 / 3', 'Sortie', compare=False)
                close()
                # ── la face de la CARD suit dans la visionneuse (2026-12-09, Fabien : « si je suis
                #    en comparer, ça me passe en sortie ») — l'adresse servie ne peut pas dire
                #    Comparer, la card le dit à part (`data-preview-face`) ────────────────────────
                gesture('la card passe sur Comparer', click(card1 + ' .wama-face-tab[data-side="compare"]'))
                # (un coin : le centre est la poignée de la ligne, qui garde ses gestes)
                gesture('la card en Comparer ouvre la visionneuse sur Comparer',
                        lambda: page.locator(card1 + ' .wama-compare').first.dblclick(
                            timeout=4000, position={'x': 8, 'y': 8}),
                        'i1.png ↔ o1a.png', '1 / 3 · fichier 1 / 3', 'Comparer', compare=True)
                close()
                gesture('la card rendue à sa Sortie', click(card1 + ' .wama-face-tab[data-side="output"]'))
                page.wait_for_selector(card1 + ' .wama-preview-tile', timeout=8000)

                # ── GESTIONNAIRE DE FICHIERS : les fichiers du dossier ─────────────────────────
                opened = page.evaluate("""() => new Promise(res => {
                    const t = window.FileManager && FileManager.tree;
                    if (!t) return res(false);
                    t.open_node('section_user', () => t.open_node('section_user', () => {
                        const f = (t.get_node('section_user').children || []).find(id => /smoke_preview_nav/.test(id));
                        if (!f) return res(false);
                        t.open_node(f, () => res(true)); })); })""")
                if not opened:
                    faults.append("gestionnaire de fichiers : le dossier témoin n'apparaît pas dans l'arbre")
                else:
                    gesture('gestionnaire : ouverture',
                            lambda: page.locator('#filemanager-tree a.jstree-anchor', has_text='f0.png')
                            .first.dblclick(timeout=4000), 'f0.png', '1 / 4')
                    gesture('gestionnaire : →', press('ArrowRight'), 'f1.png', '2 / 4')
                    gesture('gestionnaire : ↓', press('ArrowDown'), 'f2.png', '3 / 4')
                    gesture('gestionnaire : bouton ›', click(modal + ' .wama-preview-nav-next'), 'f3.png', '4 / 4')
                    gesture('gestionnaire : ←', press('ArrowLeft'), 'f2.png', '3 / 4')
                    # L'arbre ne bouge pas DERRIÈRE la visionneuse (2026-10-29) : son focus restait
                    # sur le fichier double-cliqué, et ses flèches y déplaçaient l'élément actif.
                    behind = page.evaluate("""() => { const a = document.querySelector('#filemanager-tree a.jstree-anchor:focus');
                        return a ? a.textContent.trim() : null; }""")
                    if behind:
                        faults.append(f"gestionnaire : l'arbre a gardé le focus derrière la visionneuse ({behind})")
                    close()
                    # Une flèche dans la visionneuse d'une CARD ne montre plus un fichier du dossier.
                    gesture('card rouverte après le gestionnaire', dblclick(card1 + ' .wama-card-preview small'),
                            'o1a.png', '1 / 3 · fichier 1 / 3')
                    gesture('aucune flèche détournée vers le gestionnaire', press('ArrowRight'),
                            'o1b.png', '1 / 3 · fichier 2 / 3')
                    close()

                # ── GALERIE (liste en main, médiathèque) et sa SURCOUCHE plein écran ─────────
                gesture('galerie : ouverture', lambda: page.evaluate(
                    """(b) => window.showPreviewModalWithNav(
                        {url: b + 'o2.png', name: 'g1', mime_type: 'image/png'},
                        ['o2', 'o3a', 'o3b'].map((n, i) => ({url: b + n + '.png', name: 'g' + (i + 1),
                                                           mime_type: 'image/png'})), 0)""", base), 'g1', '1 / 3')
                gesture('galerie : →', press('ArrowRight'), 'g2', '2 / 3')
                gesture('galerie : surcouche plein écran', click(modal + ' .preview-fullscreen-btn'))
                try:
                    keys.press('ArrowRight')
                    page.wait_for_function("""() => { const o = document.getElementById('wamaFullscreenOverlay');
                        return o && /o3b\\.png/.test(o.querySelector('img').src)
                            && o.querySelector('.wama-preview-counter').textContent.trim() === '3 / 3'; }""",
                                           timeout=5000)
                    check('', 'surcouche plein écran : →')
                    keys.press('Escape')
                    page.wait_for_function("() => !document.getElementById('wamaFullscreenOverlay')", timeout=4000)
                except Exception:
                    check('la surcouche ne suit pas la flèche (ou ne se ferme pas à Échap)', 'surcouche plein écran')
                    page.evaluate("() => window.closeWamaFullscreen && window.closeWamaFullscreen()")
                close()
                if js_errors:
                    faults.append(f"JS en erreur : {' | '.join(js_errors)}")
                context.close()
            finally:
                browser.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        shutil.rmtree(fm_folder, ignore_errors=True)
    if faults:
        return False, f"{steps} gestes : " + ' ; '.join(faults)
    return True, (f"{steps} gestes de navigation : fichiers d'un élément puis card voisine (←/→, "
                  "boutons), d'une card à l'autre (↑/↓), face gardée (Entrée, Comparer), tout l'écran, "
                  "vignette, gestionnaire de fichiers, galerie et sa surcouche — aucune flèche détournée")


#: L'élément FICTIF de la zone temporelle (2026-11-28) : une vidéo témoin de 6 s et les pistes que sa
#: face nomme — trois « parties » (la principale), des « repères » (des événements, à déplier) et
#: trois « mesures » (`bars`, 2026-12-06 : montrées, l'axe les tient comme ce qu'on y entend).
_ZONE_ITEM = '/common/preview/zone_probe/1/'
_ZONE_MARKS = '/common/marks/zone_probe/1/'
_ZONE_EDIT = '/common/api/marks/zone_probe/1/edit/'
#: L'historique de l'élément fictif (`common:api_card_history`, 2026-12-09).
_ZONE_HISTORY = '/common/api/card/zone_probe/1/history/'
_ZONE_SECONDS = 6
#: Les gestes que la piste « parties » déclare (ceux que l'écran sait poser), et sa clé.
#: EXTRAIRE (2026-12-10) : un geste du menu d'un segment, qui ne change pas la piste.
_ZONE_PARTS, _ZONE_GESTURES = 'work.parts', ('extract', 'label', 'mask', 'merge', 'split')
#: La card que le serveur fictif dit NÉE d'une extraction (`media_marks.extract_segments`).
_ZONE_EXTRACTED = 987654
_ZONE_TRACKS = {
    'work.parts': {'label': 'Parties', 'kind': 'segments', 'color_by': 'label', 'scale': 'category', 'shade_by': '',
                   'steps': [], 'status': 'ready', 'count': 3, 'start': 0.0, 'end': 6.0, 'main': True, 'bars': False,
                   'gestures': sorted(_ZONE_GESTURES), 'edits': 'derived', 'editable': True,
                   'marks': [{'start': 0.0, 'end': 2.0, 'label': 'intro'},
                             {'start': 2.0, 'end': 4.0, 'label': 'couplet'},
                             {'start': 4.0, 'end': 6.0, 'label': 'refrain'}]},
    # Des INSTANTS où un geste se pose (comme les images clés d'un réglage) : un repère se CHOISIT
    # d'un clic, bien qu'il n'ait aucune plage sur l'axe (2026-12-09).
    'work.cues': {'label': 'Repères', 'kind': 'events', 'color_by': '', 'scale': '', 'shade_by': '', 'steps': [],
                  'status': 'ready', 'count': 2, 'start': 1.0, 'end': 5.0, 'main': False, 'bars': False,
                  'gestures': ['delete'], 'edits': 'derived', 'editable': True,
                  'marks': [{'time': 1.0}, {'time': 5.0}]},
    'work.bars': {'label': 'Mesures', 'kind': 'segments', 'color_by': 'meter', 'scale': 'category', 'shade_by': '',
                  'steps': [], 'status': 'ready', 'count': 3, 'start': 0.5, 'end': 6.0, 'main': False,
                  'bars': True,
                  'marks': [{'start': 0.5, 'end': 2.5, 'number': 1, 'meter': '4/4', 'beats': 4},
                            {'start': 2.5, 'end': 4.5, 'number': 2, 'meter': '4/4', 'beats': 4},
                            {'start': 4.5, 'end': 6.0, 'number': 3, 'meter': '3/4', 'beats': 3}]},
}

JS_ZONE_CARD = """(item) => {
    const pane = document.createElement('div');
    pane.className = 'tab-pane active';
    pane.id = 'wamaZoneProbe';
    // Au premier plan, hors des volets de la page : les gestes du scénario y arrivent.
    pane.style.cssText = 'position:fixed;top:70px;left:440px;z-index:5000;width:420px;padding:12px;'
        + 'background:var(--bs-body-bg);border:1px solid var(--bs-border-color);border-radius:6px';
    pane.innerHTML = `<div class="wama-card" data-id="zone1" data-status="SUCCESS">`
        + `<div class="wama-card-preview" style="min-height:60px" data-preview-url="${item}?side=input"`
        + ` data-card-preview="${item}"></div></div>`;
    document.body.prepend(pane);
}"""

#: L'état de la zone : repliée ou non, ses lignes, et ce que tient l'AXE du média (sélection en
#: secondes, boucle, temps) — c'est lui que la boucle parcourt.
JS_ZONE_STATE = """() => {
    const zone = document.querySelector('#wamaZoneProbe [data-time-zone]');
    if (!zone) return null;
    const holder = document.querySelector('#wamaZoneProbe [data-wama-axis]');
    const axis = holder && holder._wamaAxis;
    const box = (sel) => { const e = zone.querySelector(sel); if (!e) return null;
        const r = e.getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; };
    const media = document.querySelector('#wamaZoneProbe video');
    return {
        open: zone.querySelector('.wama-time-zone-head').getAttribute('aria-expanded') === 'true',
        title: zone.querySelector('.wama-time-zone-head').textContent.trim(),
        lanes: Array.from(zone.querySelectorAll('.wama-timeline-lane')).map(l => ({
            key: l.dataset.lane, label: l.querySelector('.wama-timeline-lane-label').textContent.trim() })),
        chips: Array.from(zone.querySelectorAll('.wama-time-zone-chip')).map(c => c.textContent.trim()),
        tools: Array.from(zone.querySelectorAll('.wama-timeline-tools [data-timeline]')).map(b => b.dataset.timeline),
        // Les gestes OFFERTS à cet instant : les boutons montrés et actifs, hors zoom et boucle — et
        // hors de l'historique de la card (tout défaire / tout rétablir), lu à part (`card_offers`).
        offered: Array.from(zone.querySelectorAll('.wama-timeline-tools button[data-timeline]'))
            .filter(b => !b.hidden && !b.disabled && !/^(zoom|loop|card-)/.test(b.dataset.timeline))
            .map(b => b.dataset.timeline),
        // Les outils au bout de la ligne de chaque piste (2026-12-09) : ceux qui sont MONTRÉS, et la
        // ligne que la barre sert (`aimed`).
        laneTools: Object.fromEntries(Array.from(zone.querySelectorAll('.wama-timeline-lane')).map(l => [
            l.dataset.lane, Array.from(l.querySelectorAll('[data-lane-tool]')).filter(b => !b.hidden)
                .map(b => b.dataset.laneTool)])),
        served: (zone.querySelector('.wama-timeline-lane.aimed') || {dataset: {}}).dataset.lane || '',
        axis: !!axis, selection: axis ? axis.selection() : null, looping: axis ? axis.looping() : null,
        time: axis ? Math.round(axis.time() * 100) / 100 : null,
        // La COUPE : ce que l'axe saute, et ce que la zone en dit ('' quand rien n'est masqué).
        cut: axis && axis.cut ? axis.cut() : null,
        // Les MESURES que l'axe tient pour entendues (une piste `bars` montrée les y pose).
        measures: axis && axis.measures ? axis.measures('') : null,
        cutSaid: (function (line) { return line && !line.hidden ? line.textContent.trim() : ''; })(
            zone.querySelector('[data-time-zone-cut]')),
        // La FENÊTRE du zoom sur la ligne complète, en secondes (bornes arrondies au dixième).
        view: (function () { const all = box('.wama-timeline-axis'), part = box('.wama-timeline-axis-window');
            if (!all || !part || !all.w) return null;
            return [part.x - all.x, part.x - all.x + part.w].map(x => Math.round(x / all.w * SECONDS * 10) / 10); })(),
        cursor: (zone.querySelector('.wama-timeline-axis') || {style: {}}).style.cursor,
        overview: box('.wama-timeline-axis'), ranges: zone.querySelectorAll('.wama-timeline-axis-range').length,
        main: box('.wama-timeline-lane-bar'), media: media ? media.getBoundingClientRect().bottom : null,
        top: zone.getBoundingClientRect().top,
    };
}""".replace('SECONDS', str(_ZONE_SECONDS))


#: La PISTE DE VITESSE de lecture de l'élément fictif (2026-12-10, les modes de la courbe) : de 1× à
#: 2× sur ses 6 s — 1,5× à 3 s.
_ZONE_SPEED = 'setting:playback_speed'
_ZONE_SPEED_KEYS = ({'time': 0.0, 'value': 1.0, 'shape': 'linear'},
                    {'time': 6.0, 'value': 2.0, 'shape': 'linear'})

#: Ce que l'axe joue et ce que le transport en dit — la vitesse de la ligne de temps, pas la consigne.
JS_ZONE_SPEED = """() => {
    const axis = document.querySelector('#wamaZoneProbe [data-wama-axis]')._wamaAxis;
    const rate = document.querySelector('#wamaZoneProbe [data-transport="rate"]');
    const video = document.querySelector('#wamaZoneProbe video');
    return {leads: axis.curveLeads(), played: Math.round(axis.playedSpeed() * 100) / 100,
            chosen: axis.speed(), time: Math.round(axis.time() * 100) / 100,
            said: rate ? rate.textContent.trim() : null,
            rate: video ? Math.round(video.playbackRate * 100) / 100 : null,
            toasts: Array.from(document.querySelectorAll('.wama-toast')).map(t => t.textContent.trim())};
}"""


def _zone_speed_entry(speed: dict) -> dict:
    """La piste de vitesse de l'élément fictif dans l'index de sa face, construite par le vrai
    serveur (`setting_tracks.face_entry`) — `speed` : ses images clés et son mode."""
    from wama.common.services import setting_tracks
    name = setting_tracks.PLAYBACK_SPEED
    (track,) = setting_tracks.marks_tracks('zone_probe', {name: speed['keys']}, offered=True,
                                           allowed={name: setting_tracks.PLAYBACK})
    return setting_tracks.face_entry(track, setting_tracks.playback_param(), speed, 1.0, False,
                                     setting_tracks.PLAYBACK, True)


def _zone_speed_clip(url: str, speed: dict) -> dict:
    """La COPIE de la piste de vitesse de l'élément fictif (2026-12-13), de la forme de
    `setting_tracks.clip_of`, faite par la brique du vrai serveur (`excerpt`) — toute la piste, ou
    la plage que la page demande (`start`, `end`)."""
    from urllib.parse import parse_qs, urlparse

    from wama.common.services import setting_tracks
    from wama.common.utils import setting_tracks as brick
    asked = parse_qs(urlparse(url).query)
    start, end = (asked.get('start') or [None])[0], (asked.get('end') or [None])[0]
    cut = brick.excerpt(speed['keys'], start, end, base=1.0)
    return {'kind': setting_tracks.CLIP_KIND, 'app': 'zone_probe', 'name': setting_tracks.PLAYBACK_SPEED,
            'label': 'Vitesse de lecture',
            'start': 0.0 if start is None and end is None else float(start or 0.0), **cut}


def _zone_parts_track():
    """La piste « parties » de l'élément fictif, DÉCLARÉE comme celle d'un fichier : c'est par
    elle que le serveur fictif rejoue les gestes, avec le corps du vrai (`media_marks`)."""
    from wama.common.catalog import marks
    return marks.Track(_ZONE_PARTS, 'Parties', attributes=('label',), color_by='label',
                       scale=marks.CATEGORY, gestures=_ZONE_GESTURES, edits=marks.DERIVED, main=True)


def _zone_payload(url: str, video_url: str, edits: list = None, undone: list = None,
                  speed: dict = None) -> dict:
    """Ce que sert `page.route` pour l'élément fictif : sa face (une vidéo et l'index de ses pistes,
    forme de `media_marks.card_face_marks`), ou les lignes d'une piste (forme de
    `media_marks.marks_answer`, marques allégées) — celles des « parties » REJOUÉES par les gestes
    que la page a posés (`edits`), par le lecteur du vrai serveur (`catalog/marks.apply_edits`).
    Chaque piste à gestes dit ce qu'elle peut défaire et rétablir (`history`) : les « parties »,
    leurs gestes faits (`edits`) et défaits (`undone`). `speed` : une piste de vitesse de lecture
    (ses images clés et son mode, `_zone_speed_entry`), pour le scénario des modes de la vitesse."""
    from urllib.parse import parse_qs, urlparse

    from wama.common.catalog.marks import apply_edits, hidden_ranges
    from wama.common.utils.media_marks import light_mark
    asked = parse_qs(urlparse(url).query)
    # La piste « parties » telle que l'élément la montre, et la COUPE qu'elle fait de son fichier
    # (`hidden_ranges`, la lecture du vrai serveur) — reçue par son traitement, dit l'élément fictif.
    shown = (apply_edits(_zone_parts_track(), _ZONE_TRACKS[_ZONE_PARTS]['marks'], edits)[0]
             if edits else _ZONE_TRACKS[_ZONE_PARTS]['marks'])
    cut = {'hidden': hidden_ranges([shown]), 'received': True}
    if '/marks/' in url:
        key = (asked.get('track') or [''])[0]
        marks = list(speed['keys']) if speed and key == _ZONE_SPEED else _ZONE_TRACKS[key]['marks']
        said = {}
        if key == _ZONE_PARTS and edits:
            marks, said = shown, {'edited': len(edits)}
        return {'track': key, 'total': len(marks), 'returned': len(marks), **said, 'cut': cut,
                'marks': [{'rank': rank, 'mark': light_mark(mark)} for rank, mark in enumerate(marks)]}
    steps = _zone_counts(edits, undone)
    index = [{'key': key, **{name: value for name, value in said.items() if name != 'marks'},
              **({'history': steps.get(key) or {'undo': 0, 'redo': 0}} if said.get('editable') else {})}
             for key, said in _ZONE_TRACKS.items()] + ([_zone_speed_entry(speed)] if speed else [])
    return {'url': video_url, 'mime_type': 'video/mp4', 'name': 'zone.mp4', 'side': 'input',
            'duration': _ZONE_SECONDS, 'sides': {'has_input': True, 'has_output': False},
            'marks': {'file': 'zone.mp4', 'main': 'work.parts', 'held': True, 'tracks': index,
                      'url': _ZONE_MARKS, 'edit_url': _ZONE_EDIT, 'history_url': _ZONE_HISTORY,
                      # L'app de l'élément range des cards FILLES : le menu offre les deux.
                      'extract_children': True,
                      **({'cut': cut} if cut['hidden'] else {})}}


def _zone_counts(edits, undone) -> dict:
    """`{piste: {'undo', 'redo'}}` de l'élément fictif — la forme de `card_history.counts`."""
    return {_ZONE_PARTS: {'undo': len(edits or ()), 'redo': len(undone or ())}} if edits or undone else {}


def _zone_step(body: dict, edits: list, undone: list) -> tuple:
    """La réponse du serveur fictif à un pas de l'historique (`{action, target, count, every}`) —
    `(statut, réponse)` ; `edits` et `undone` changés sur place, comme `card_history.step` : défaire
    porte le dernier geste fait vers les défaits, rétablir l'inverse ; rien à faire, un 400."""
    redo = body.get('action') == 'redo'
    source, sink = (undone, edits) if redo else (edits, undone)
    if body.get('target') not in ('', _ZONE_PARTS) or not source:
        return 400, {'error': 'Rien à rétablir.' if redo else 'Rien à défaire.'}
    count = len(source) if body.get('every') else max(1, int(body.get('count') or 1))
    moved = 0
    while source and moved < count:
        sink.append(source.pop())
        moved += 1
    return 200, {'action': body.get('action'), 'count': moved, 'targets': [_ZONE_PARTS],
                 'counts': _zone_counts(edits, undone)}


def _zone_edit(body: dict, edits: list) -> tuple:
    """La réponse du serveur fictif à un geste posté par la page — `(statut, réponse, la liste
    d'après)` — par le corps du vrai serveur (`media_marks.revised_edits`) : un geste refusé y est
    refusé pour la même raison."""
    from wama.common.catalog.marks import EXTRACT
    from wama.common.utils import media_marks
    if body.get('gesture') == EXTRACT:
        # Une card NÉE, la piste inchangée : la forme d'`extract_segments`.
        return 200, {'track': body.get('track'), 'gesture': 'extract', 'card': _ZONE_EXTRACTED,
                     'child': bool((body.get('set') or {}).get('child')), 'existing': False,
                     'masked': 2, 'uncovered': []}, edits
    details = {name: body[name] for name in media_marks.EDIT_FIELDS if name in body}
    try:
        kept = media_marks.revised_edits(
            _zone_parts_track(), _ZONE_TRACKS[_ZONE_PARTS]['marks'], edits,
            str(body.get('gesture')), body.get('mark'), **details)
    except media_marks.EditRefused as refused:
        return 400, {'error': str(refused)}, edits
    return 200, {'track': body.get('track'), 'gesture': body.get('gesture'), 'edits': len(kept)}, kept


def time_zone_fault(step: str, state, **want) -> str:
    """'' si l'état de la zone (`JS_ZONE_STATE`) est celui qu'on attend après `step`, sinon ce qui
    diffère. Pure (gardée par `tests_preview_navigation`)."""
    if not state:
        return f"{step} : aucune zone temporelle sous l'aperçu"
    wrong = [f"{name} = {state.get(name)!r} (attendu {value!r})"
             for name, value in want.items() if state.get(name) != value]
    return f"{step} : " + ', '.join(wrong) if wrong else ''


def check_preview_time_zone(shot: str = '', mutations: dict = None, speed: bool = False):
    """La ZONE TEMPORELLE sous l'aperçu d'une card (`wama-time-zone.js`, 2026-11-28), geste par
    geste : repliée elle ne lit rien et ne crée rien ; dépliée, la ligne complète et la ligne de la
    piste principale, SOUS le média ; une autre piste se déplie d'un geste, et la principale se
    masque du même (2026-12-03) ; la fenêtre du zoom se RÉTRÉCIT par un bord, se déplace par son
    corps, et le curseur dit lequel (2026-12-03) ; un clic choisit un
    segment et y place la lecture, Ctrl+clic ou sa CASE en ajoute un, Maj+clic prend la plage, un
    clic sur la ligne complète lève la sélection ; la boucle est celle de l'axe. Puis les GESTES
    de la card sur la piste (2026-11-29) : la vue n'offre que ce que la sélection permet ; masquer,
    lever le masque, scinder à la tête de lecture, fusionner, nommer sont POSTÉS à l'adresse que
    l'aperçu a dite et la ligne RELUE — le serveur fictif rejoue la liste par le corps du vrai
    (`_zone_edit`) ; défaire, rétablir, tout défaire (2026-12-09) se font au bout de la ligne de la
    piste (↶ ↷ ⋯) et au clavier (Ctrl+Y, Alt+Z), postés à l'historique de la card (`_zone_step`),
    les outils montrés selon ce qu'il dit. Et la COUPE : un segment masqué, l'axe du média
    le saute (la lecture qui y arrive passe de l'autre côté, l'image suit), la zone dit ce qui
    est masqué et qui en tient compte ; le masque levé, plus rien. Élément fictif servi par la
    page (`page.route`), aucun traitement. `shot` : où garder une capture. `mutations` : la
    CONTRE-ÉPREUVE — `{fin du nom d'un script: (ancien, nouveau)}`, le script servi à la page avec
    ce texte remplacé, rien n'étant changé sur le disque. `speed` : le scénario des MODES DE LA
    VITESSE (`speed_gestures`) sur le même élément, qui porte alors une piste de vitesse. (ok, détail)."""
    import json
    import shutil

    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.services.ui_smoke import _witness_video
    from wama.common.services.ui_smoke_layout import JS_PAST_ITS_HOST

    apps = list(discoverable_apps())
    token = _test_session_key(apps[0][0]) if apps else None
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    folder, base = _witness_folder(token, 'smoke_preview_time_zone')
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, 'zone.mp4'), 'wb') as out:
        out.write(_in_plain_thread(_witness_video, _ZONE_SECONDS))
    faults, steps, asked = [], 0, []
    posted, edits = [], []          # les gestes que la page poste ; la liste que le serveur garde
    stepped, undone = [], []        # les pas d'historique que la page poste ; les gestes défaits
    # La piste de vitesse que sert l'élément (son mode suit les gestes `mode`), et ses gestes postés.
    speeding = {'keys': list(_ZONE_SPEED_KEYS), 'mode': 'read'} if speed else None
    sped, clipped = [], []          # …et les copies qu'elle demande (`clip=1`)

    def check(fault):
        nonlocal steps
        steps += 1
        if fault:
            faults.append(fault)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1600, 'height': 1000})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                # Une zone qui ne se monte pas le DIT à la console (elle ne vide pas l'aperçu).
                said = []
                page.on('console', lambda m: said.append(m.text[:200]) if 'zone temporelle' in m.text else None)

                def serve(route):
                    if speeding is not None and 'clip=1' in route.request.url:
                        # La COPIE de la piste de vitesse (2026-12-13), par la brique du vrai serveur.
                        clipped.append(route.request.url)
                        route.fulfill(content_type='application/json', body=json.dumps(
                            {'track': _ZONE_SPEED, 'clip': _zone_speed_clip(route.request.url, speeding)}))
                        return
                    if '/marks/' in route.request.url:
                        asked.append(route.request.url.split('track=')[-1])
                    route.fulfill(content_type='application/json', body=json.dumps(
                        _zone_payload(route.request.url, f'{base}zone.mp4', edits, undone, speeding)))

                def edit(route):
                    try:
                        body = json.loads(route.request.post_data or '{}')
                    except ValueError:
                        body = {}
                    if speeding is not None and body.get('track') == _ZONE_SPEED:
                        sped.append(body)
                        if body.get('gesture') == 'mode':
                            speeding['mode'] = (body.get('set') or {}).get('mode') or 'read'
                        route.fulfill(content_type='application/json', body=json.dumps(
                            {'track': _ZONE_SPEED, 'gesture': body.get('gesture')}))
                        return
                    posted.append(body)
                    before = len(edits)
                    status, answer, edits[:] = _zone_edit(body, list(edits))
                    if len(edits) > before:
                        undone.clear()          # un geste neuf efface les défaits de sa piste
                    route.fulfill(status=status, content_type='application/json', body=json.dumps(answer))

                def history(route):
                    if route.request.method == 'GET':
                        # La forme de `card_history.entries` : les totaux de la card, piste par piste.
                        status, answer = 200, {'entries': [], 'undo': len(edits), 'redo': len(undone),
                                               'targets': _zone_counts(edits, undone)}
                    else:
                        try:
                            body = json.loads(route.request.post_data or '{}')
                        except ValueError:
                            body = {}
                        stepped.append(body)
                        status, answer = _zone_step(body, edits, undone)
                    route.fulfill(status=status, content_type='application/json', body=json.dumps(answer))
                page.route(f'**{_ZONE_ITEM}**', serve)
                page.route(f'**{_ZONE_MARKS}**', serve)
                page.route(f'**{_ZONE_EDIT}**', edit)
                page.route(f'**{_ZONE_HISTORY}**', history)
                for script, (old, new) in (mutations or {}).items():
                    def mutated(route, _request, old=old, new=new, script=script):
                        body = route.fetch().text()
                        if old not in body:
                            faults.append(f"contre-épreuve : motif absent de {script}")
                        route.fulfill(content_type='application/javascript', body=body.replace(old, new))
                    page.route(f'**/{script}*', mutated)
                page.goto(f"{BASE_URL.rstrip('/')}{apps[0][1]}", wait_until='networkidle',
                          timeout=PAGE_TIMEOUT_MS)
                # Le repli et les pistes choisies se retiennent par navigateur : on part de rien.
                page.evaluate("() => { try { ['open', 'tracks'].forEach(name => "
                              "localStorage.removeItem('wama.timeZone.' + name)); } catch (e) {} }")
                page.evaluate(JS_ZONE_CARD, _ZONE_ITEM)
                try:
                    page.wait_for_selector('#wamaZoneProbe [data-time-zone]', timeout=10000)
                except Exception:
                    loaded = page.evaluate("() => [!!window.WamaTimeZone, !!window.WamaTimeline, "
                                           "(document.querySelector('#wamaZoneProbe .wama-card-preview') "
                                           "|| {}).innerHTML || '']")
                    return False, ("aucune zone temporelle sous l'aperçu d'une card dont la face porte "
                                   f"des pistes — briques chargées : {loaded[:2]}, console : {said}, "
                                   f"aperçu : {loaded[2][:200]!r}")
                state = lambda: page.evaluate(JS_ZONE_STATE)       # noqa: E731

                def gestures():
                    first = state()
                    check(time_zone_fault('zone repliée', first, open=False, lanes=[],
                                          title='Ligne de temps — Parties · 3 · + 2 pistes'))
                    check('' if not asked else f"zone repliée : des marques déjà lues ({asked})")
                    check('' if first and first['media'] and first['top'] >= first['media'] - 1
                          else "la zone n'est pas SOUS le média")

                    page.click('#wamaZoneProbe .wama-time-zone-head')
                    page.wait_for_function("() => document.querySelectorAll('#wamaZoneProbe "
                                           ".wama-timeline-lane').length === 1", timeout=8000)
                    page.wait_for_function("() => /Parties · 3$/.test(document.querySelector('#wamaZoneProbe "
                                           ".wama-timeline-lane-label').textContent.trim())", timeout=8000)
                    opened = state()
                    check(time_zone_fault('zone dépliée', opened, open=True, axis=True, chips=['Parties 3', 'Repères 2', 'Mesures 3'],
                                          lanes=[{'key': 'work.parts', 'label': 'Parties · 3'}],
                                          # Ni boucle ni métronome : ceux de la bande de la
                                          # vidéo, juste au-dessus (2026-12-08).
                                          # Les outils des images clés (2026-12-06) sont dans la barre,
                                          # cachés sur une piste de segments.
                                          # Défaire / rétablir une PISTE : au bout de sa ligne ; la
                                          # barre garde tout défaire / tout rétablir de la CARD
                                          # (2026-12-09), et copier / coller ses automations
                                          # (2026-12-13), cachés ici : aucune piste de réglage.
                                          tools=['zoom-out', 'zoom-label', 'zoom-in', 'mask', 'split',
                                                 'merge', 'label', 'add', 'move', 'shape', 'delete',
                                                 'earlier', 'later', 'card-undo', 'card-redo', 'card-copy', 'card-paste'],
                                          offered=['split'], laneTools={'work.parts': []},
                                          served='work.parts'))
                    shown_clip = page.evaluate("() => Array.from(document.querySelectorAll('#wamaZoneProbe "
                                               "[data-timeline=\"card-copy\"], #wamaZoneProbe "
                                               "[data-timeline=\"card-paste\"]')).filter(b => !b.hidden).length")
                    check('' if shown_clip == 0 else f"copier / coller montrés sans piste de réglage ({shown_clip})")
                    # La touche d'un bouton vient du registre au survol (`UIBrick.also_at`, 2026-12-30), une fois.
                    tip = page.evaluate("() => { const b = document.querySelector('#wamaZoneProbe "
                                        "[data-timeline=\"card-copy\"]'); b.dispatchEvent(new PointerEvent("
                                        "'pointerover', { bubbles: true })); return b.title; }")
                    check('' if tip.endswith('(Ctrl+C)') and tip.count('Ctrl+C') == 1
                          else f"infobulle de « Copier » sans la touche du registre ({tip})")
                    check('' if asked == ['work.parts'] else f"dépliée : pistes lues {asked} (attendu la principale)")
                    check('' if opened['overview'] and opened['main'] and opened['overview']['y'] < opened['main']['y']
                          else 'la ligne complète manque, ou n’est pas au-dessus de la piste principale')

                    def chip(key, count):
                        page.click(f'#wamaZoneProbe [data-track="{key}"]')
                        page.wait_for_function("(count) => document.querySelectorAll('#wamaZoneProbe "
                                               ".wama-timeline-lane').length === count", arg=count, timeout=8000)

                    chip('work.cues', 2)
                    check('' if asked == ['work.parts', 'work.cues'] else f"piste dépliée : lues {asked}")
                    # Un INSTANT se choisit d'un clic et le reste — il n'a aucune plage sur l'axe
                    # (une image clé : sans quoi rien ne s'offrait sur elle, vu le 2026-12-09) ;
                    # un second clic le lâche.
                    cues = page.locator('#wamaZoneProbe .wama-timeline-lane[data-lane="work.cues"] '
                                        '.wama-timeline-lane-bar').bounding_box()
                    cue = (cues['x'] + cues['width'] * 1.0 / _ZONE_SECONDS, cues['y'] + cues['height'] / 2)
                    page.mouse.click(*cue)
                    check(time_zone_fault('un repère choisi', state(), offered=['delete'], time=1))
                    page.mouse.click(*cue)
                    check(time_zone_fault('le repère lâché', state(), offered=[]))
                    chip('work.parts', 1)
                    check(time_zone_fault('la principale masquée', state(),
                                          lanes=[{'key': 'work.cues', 'label': 'Repères · 2'}]))
                    chip('work.parts', 2)
                    # Les MESURES montrées : l'axe du média les tient pour entendues (le métronome,
                    # la consigne de tempo les suivent) ; masquées, il ne les tient plus.
                    chip('work.bars', 3)
                    page.wait_for_function("() => { const h = document.querySelector('#wamaZoneProbe "
                                           "[data-wama-axis]'); return !!(h && h._wamaAxis "
                                           "&& h._wamaAxis.measures('')); }", timeout=8000)
                    check(time_zone_fault('les mesures montrées : sur l’axe', state(), measures={
                        'from': 'les mesures « Mesures »', 'times': [0.5, 2.5, 4.5], 'bars': [0, 1, 2]}))
                    chip('work.bars', 2)
                    check(time_zone_fault('les mesures masquées : l’axe les perd', state(), measures=None))

                    bar = state()['main']

                    def at(seconds):
                        return bar['x'] + bar['w'] * seconds / _ZONE_SECONDS, bar['y'] + bar['h'] / 2

                    page.mouse.click(*at(3))
                    check(time_zone_fault('clic sur « couplet »', state(), selection=[[2, 4]], time=2, ranges=1))
                    # Le CLIC DROIT sur un segment (2026-12-09) : le menu de ses gestes, celui de la
                    # card n'en vient pas ; Échap le referme, la sélection reste.
                    page.mouse.click(*at(3), button='right')
                    menu = page.evaluate("""() => { const m = document.querySelector('.wama-card-menu');
                        return m && {title: (m.querySelector('.wama-cm-titre') || {}).textContent || '',
                                     items: Array.from(m.querySelectorAll('.wama-cm-item span'))
                                                 .map(s => s.textContent.trim())}; }""")
                    check('' if menu and menu['title'].startswith('Parties · ')
                          and menu['items'][:1] == ['Lire depuis ce segment']
                          and 'Masquer les segments choisis' in menu['items']
                          # Extraire ce segment, ou les segments actifs (2026-12-14).
                          and 'Extraire ce segment en card' in menu['items']
                          and any(re.fullmatch(r'Extraire les \d+ segments actifs en card', one)
                                  for one in menu['items'])
                          else f"clic droit sur un segment : menu {menu}")
                    page.keyboard.press('Escape')
                    check(time_zone_fault('menu du segment refermé', state(), selection=[[2, 4]]))
                    check('' if not page.evaluate("() => !!document.querySelector('.wama-card-menu')")
                          else 'le menu du segment ne se referme pas à Échap')
                    page.keyboard.down('Control')
                    page.mouse.click(*at(5))
                    page.keyboard.up('Control')
                    check(time_zone_fault('Ctrl+clic sur « refrain »', state(), selection=[[2, 6]], time=2))
                    page.keyboard.down('Control')
                    page.mouse.click(*at(3))
                    page.keyboard.up('Control')
                    check(time_zone_fault('Ctrl+clic qui retire « couplet »', state(), selection=[[4, 6]]))
                    page.keyboard.down('Shift')
                    page.mouse.click(*at(1))
                    page.keyboard.up('Shift')
                    # Maj+clic : du dernier segment cliqué (« couplet ») jusqu'à celui-ci.
                    check(time_zone_fault('Maj+clic jusqu’à « intro »', state(), selection=[[0, 4]]))
                    # La CASE d'un segment (à son bord gauche) l'ajoute ou le retire, sans clavier.
                    box = lambda seconds: (at(seconds)[0] + 7, at(seconds)[1])       # noqa: E731
                    page.mouse.click(*box(4))
                    check(time_zone_fault('case de « refrain » : il s’ajoute', state(), selection=[[0, 6]]))
                    page.mouse.click(*box(0))
                    check(time_zone_fault('case de « intro » : il se retire', state(), selection=[[2, 6]]))
                    # La boucle de la BANDE de la vidéo parcourt la sélection faite sur la zone :
                    # un seul axe (2026-12-08 — la zone ne répète plus le bouton).
                    page.click('#wamaZoneProbe [data-transport="loop"]')
                    check(time_zone_fault('bouton de boucle', state(), looping=True))
                    page.click('#wamaZoneProbe [data-transport="loop"]')
                    overview = state()['overview']

                    def seek(seconds):      # un clic sur la ligne complète : y aller, sélection levée
                        page.mouse.click(overview['x'] + overview['w'] * seconds / _ZONE_SECONDS,
                                         overview['y'] + overview['h'] / 2)

                    seek(1.5)
                    check(time_zone_fault('clic sur la ligne complète', state(), selection=[], time=1.5, ranges=0))

                    def drag(start, stop):
                        """Un glissé sur la ligne complète, en secondes ; rend le curseur vu au départ."""
                        place = lambda t: (overview['x'] + overview['w'] * t / _ZONE_SECONDS,     # noqa: E731
                                           overview['y'] + overview['h'] / 2)
                        page.mouse.move(*place(start))
                        seen = state()['cursor']
                        page.mouse.down()
                        page.mouse.move(*place((start + stop) / 2), steps=4)
                        page.mouse.move(*place(stop), steps=4)
                        page.mouse.up()
                        return seen

                    check(time_zone_fault('fenêtre du zoom entière', state(), view=[0, 6]))
                    cursor = drag(5.98, 2.98)
                    check('' if cursor == 'ew-resize' else f"bord de la fenêtre : curseur {cursor!r}")
                    check(time_zone_fault('bord droit tiré', state(), view=[0, 3], time=1.5))
                    cursor = drag(1.5, 3.5)
                    check('' if cursor == 'grab' else f"corps de la fenêtre : curseur {cursor!r}")
                    check(time_zone_fault('fenêtre déplacée', state(), view=[2, 5], time=1.5))
                    drag(2.02, 0.02)
                    drag(4.98, 5.99)
                    check(time_zone_fault('fenêtre rouverte par ses deux bords', state(), view=[0, 6]))

                    # ── Les GESTES de la card sur la piste ──
                    read_before = [0]

                    def tool(name, force=False):
                        # `force` : un bouton ÉTEINT (`aria-disabled`) que Playwright refuserait de
                        # cliquer — un utilisateur, lui, le peut.
                        read_before[0] = len(asked)
                        page.click(f'#wamaZoneProbe [data-timeline="{name}"]', force=force)

                    def lane_tool(name, key=_ZONE_PARTS):
                        """Un outil du bout de la ligne d'une piste (2026-12-09) : ↶ ↷ ⋯."""
                        read_before[0] = len(asked)
                        page.click(f'#wamaZoneProbe .wama-timeline-lane[data-lane="{key}"] '
                                   f'[data-lane-tool="{name}"]')

                    def keys(combo):
                        """Une touche de l'historique, la zone ayant la main (le dernier clic y était)."""
                        read_before[0] = len(asked)
                        page.keyboard.press(combo)

                    def shows(tools):
                        """Les outils MONTRÉS au bout de la ligne des « parties » — l'historique se
                        recompte après le geste : on attend qu'il le dise."""
                        try:
                            page.wait_for_function(
                                "(want) => { const l = document.querySelector('#wamaZoneProbe "
                                ".wama-timeline-lane[data-lane=\"work.parts\"]'); if (!l) return false; "
                                "return JSON.stringify(Array.from(l.querySelectorAll('[data-lane-tool]'))"
                                ".filter(b => !b.hidden).map(b => b.dataset.laneTool)) === JSON.stringify(want); }",
                                arg=tools, timeout=5000)
                            return ''
                        except Exception:
                            return f"outils de la piste : {state()['laneTools'].get(_ZONE_PARTS)} (attendu {tools})"

                    def settled(label, count, steps_=None):
                        """Le geste est posté et la ligne RELUE (une lecture de plus), son titre le dit.
                        `count` : les gestes postés ; `steps_` : les pas d'historique postés."""
                        for _ in range(200):
                            if len(asked) > read_before[0]:
                                break
                            page.wait_for_timeout(40)
                        page.wait_for_function(
                            "(want) => document.querySelector('#wamaZoneProbe .wama-timeline-lane-label')"
                            ".textContent.trim() === want", arg=label, timeout=8000)
                        if steps_ is not None and len(stepped) != steps_:
                            return f"{len(stepped)} pas d'historique posté(s), attendu {steps_}"
                        return '' if len(posted) == count else f"{len(posted)} geste(s) posté(s), attendu {count}"

                    def answer(value=None):
                        """Répond à la question commune (`WamaApp.ask`) : un nom, ou une confirmation."""
                        # La boîte est OUVERTE quand elle a posé le curseur (`shown.bs.modal`) : une
                        # réponse donnée pendant son ouverture ne la refermerait pas.
                        page.wait_for_function(
                            "() => document.activeElement && document.activeElement.matches("
                            "'.wama-confirm [data-confirm-input], .wama-confirm [data-confirm-ok]')",
                            timeout=5000)
                        if value is not None:
                            page.fill('.wama-confirm [data-confirm-input]', value)
                        page.evaluate("() => document.querySelector('.wama-confirm [data-confirm-ok]').click()")

                    page.mouse.click(*at(3))
                    check(time_zone_fault('« couplet » choisi : ce qui s’offre', state(), selection=[[2, 4]],
                                          offered=['mask', 'split', 'label']))
                    tool('mask')
                    check(settled('Parties · 3 · retouchée', 1))
                    check('' if posted[-1] == {'track': _ZONE_PARTS, 'gesture': 'mask', 'mark': 1}
                          else f"masquer : posté {posted[-1]}")
                    # Masqué, il reste choisi mais ne se joue plus ; « Masquer » le lèvera. Le geste
                    # se défait au bout de la ligne de la piste (↶), rien à rétablir encore.
                    check(time_zone_fault('« couplet » masqué', state(), selection=[],
                                          offered=['mask', 'split', 'label']))
                    check(shows(['undo']))
                    # La COUPE (2026-11-29) : ce qui est masqué, l'axe du média le SAUTE et la zone
                    # le dit. La lecture qui y arrive passe de l'autre côté ; l'image suit.
                    check(time_zone_fault(
                        'la coupe posée sur l’axe', state(), cut=[[2, 4]],
                        cutSaid="Coupe : 0:02 masqué — l'aperçu le saute, le traitement ne le reçoit pas."))
                    page.evaluate("""() => {
                        const axis = document.querySelector('#wamaZoneProbe [data-wama-axis]')._wamaAxis;
                        axis.seek(1.8); axis.play(); }""")
                    try:
                        page.wait_for_function(
                            "() => document.querySelector('#wamaZoneProbe [data-wama-axis]')"
                            "._wamaAxis.time() >= 4", timeout=1500)
                        skipped = ''
                    except Exception:
                        skipped = "la lecture n'a pas sauté le segment masqué"
                    played = page.evaluate("""() => {
                        const axis = document.querySelector('#wamaZoneProbe [data-wama-axis]')._wamaAxis;
                        axis.pause();
                        return [axis.time(), document.querySelector('#wamaZoneProbe video').currentTime]; }""")
                    check(skipped or ('' if played[0] < 5.5 and abs(played[1] - played[0]) < 0.5
                                      else f"après le saut : axe {played[0]:.2f} s, image {played[1]:.2f} s"))
                    # LEVER le masque est un geste (2026-12-09) : « Masquer » sur un segment déjà
                    # masqué ; défaire, c'est le DERNIER geste de la piste, jamais celui d'un segment.
                    tool('mask')
                    check(settled('Parties · 3 · retouchée', 2))
                    check('' if posted[-1] == {'track': _ZONE_PARTS, 'gesture': 'mask', 'mark': 1,
                                               'set': {'masked': False}}
                          else f"lever le masque : posté {posted[-1]}")
                    check(time_zone_fault('le masque levé : plus de coupe', state(), cut=[], cutSaid=''))
                    check(shows(['undo', 'more']))
                    # DÉFAIRE, à l'historique de la card (2026-12-09) : le dernier geste de la piste,
                    # gardé pour être rétabli.
                    lane_tool('undo')
                    check(settled('Parties · 3 · retouchée', 2, 1))
                    check('' if stepped[-1] == {'target': _ZONE_PARTS, 'action': 'undo', 'count': 1,
                                                'every': False}
                          else f"défaire le dernier geste de la piste : posté {stepped[-1]}")
                    check(time_zone_fault('le masque levé, défait : la coupe revient', state(), cut=[[2, 4]]))
                    check(shows(['undo', 'redo']))
                    lane_tool('undo')
                    check(settled('Parties · 3', 2, 2))
                    check(time_zone_fault('le masque défait : plus de coupe', state(), cut=[], cutSaid=''))
                    check(shows(['redo', 'more']))
                    # RÉTABLIR au clavier, la zone ayant la main : Ctrl+Y — le dernier geste de la
                    # CARD ; puis Alt+Z, le dernier de la piste en main, le défait de nouveau.
                    keys('Control+y')
                    check(settled('Parties · 3 · retouchée', 2, 3))
                    check('' if stepped[-1] == {'target': '', 'action': 'redo', 'count': 1, 'every': False}
                          else f"Ctrl+Y : posté {stepped[-1]}")
                    check(time_zone_fault('le masque rétabli : la coupe revient', state(), cut=[[2, 4]]))
                    keys('Alt+z')
                    check(settled('Parties · 3', 2, 4))
                    check('' if stepped[-1] == {'target': _ZONE_PARTS, 'action': 'undo', 'count': 1,
                                                'every': False}
                          else f"Alt+Z : posté {stepped[-1]}")

                    seek(3)
                    tool('split')
                    check(settled('Parties · 4 · retouchée', 3))
                    # Un geste NEUF efface ce qui était défait sur sa piste : plus rien à rétablir.
                    check(shows(['undo']))
                    cut = posted[-1]
                    check('' if (cut.get('gesture'), cut.get('mark')) == ('split', 1)
                          and abs((cut.get('at') or 0) - 3) < 0.05
                          else f"scinder à la tête de lecture : posté {cut}")
                    check(time_zone_fault('après la coupe', state(),
                                          title='Ligne de temps — Parties · 4 · + 2 pistes'))
                    page.mouse.click(*at(2.5))
                    page.keyboard.down('Control')
                    page.mouse.click(*at(3.5))
                    page.keyboard.up('Control')
                    check(time_zone_fault('les deux moitiés choisies', state(), selection=[[2, 4]],
                                          offered=['mask', 'split', 'merge', 'label']))
                    tool('merge')
                    check(settled('Parties · 3 · retouchée', 4))
                    check('' if posted[-1] == {'track': _ZONE_PARTS, 'gesture': 'merge', 'mark': 1, 'count': 2}
                          else f"fusionner : posté {posted[-1]}")
                    check(time_zone_fault('après la fusion : la sélection ne désigne plus rien', state(),
                                          selection=[]))

                    page.mouse.click(*at(5))
                    tool('label')
                    answer('final')
                    check(settled('Parties · 3 · retouchée', 5))
                    check('' if posted[-1] == {'track': _ZONE_PARTS, 'gesture': 'label', 'mark': 2,
                                               'set': {'label': 'final'}}
                          else f"nommer : posté {posted[-1]}")
                    shown = _zone_payload(f'{_ZONE_MARKS}?track={_ZONE_PARTS}', '', edits)['marks']
                    check('' if [one['mark'].get('label') for one in shown] == ['intro', 'couplet', 'final']
                          else f"la piste relue : {shown}")
                    if shot:
                        page.locator('#wamaZoneProbe').screenshot(path=shot)

                    # « ⋯ » : tout défaire (2026-12-09 — l'ex-« Tout retirer » de la barre) ; les
                    # gestes restent, à rétablir.
                    check(shows(['undo', 'more']))
                    lane_tool('more')
                    page.click('.wama-card-menu button.wama-cm-item:has-text("Tout défaire (3)")')
                    check(settled('Parties · 3', 5, 5))
                    check('' if stepped[-1] == {'target': _ZONE_PARTS, 'action': 'undo', 'count': 1,
                                                'every': True} and not edits and len(undone) == 3
                          else f"tout défaire : posté {stepped[-1]}, {len(edits)} fait(s), {len(undone)} défait(s)")
                    check(time_zone_fault('piste du fichier retrouvée', state(), offered=['split']))
                    check(shows(['redo', 'more']))
                    # Le menu refermé, la zone garde la main : Ctrl+Y lui arrive encore (le menu
                    # commun rend le focus à ce qui l'avait, 2026-12-09 — sans cela, plus rien).
                    keys('Control+y')
                    check(shows(['undo', 'redo', 'more']))
                    check('' if len(stepped) == 6 and stepped[-1] == {'target': '', 'action': 'redo', 'count': 1,
                                                                      'every': False} and len(undone) == 2
                          else f"Ctrl+Y après le menu « ⋯ » : {len(stepped)} pas posté(s), {len(undone)} défait(s)")

                    # TOUT DÉFAIRE / TOUT RÉTABLIR sur la CARD (barre, 2026-12-09) : toutes pistes,
                    # cible vide ; éteints (sans perdre le focus) quand il n'y a rien à faire.
                    def card_offers(want):
                        try:
                            page.wait_for_function(
                                "(want) => ['undo', 'redo'].every((n, i) => { const b = document.querySelector("
                                "'#wamaZoneProbe [data-timeline=\"card-' + n + '\"]'); "
                                "return b && !b.hidden && (b.getAttribute('aria-disabled') !== 'true') === want[i]; })",
                                arg=want, timeout=5000)
                            return ''
                        except Exception:
                            return f"tout défaire / tout rétablir de la card : attendu {want}"

                    check(card_offers([True, True]))
                    tool('card-redo')
                    check(settled('Parties · 3 · retouchée', 5, 7))
                    check('' if stepped[-1] == {'target': '', 'action': 'redo', 'count': 1, 'every': True}
                          and len(edits) == 3 and not undone
                          else f"tout rétablir (card) : posté {stepped[-1]}, {len(undone)} défait(s)")
                    check(card_offers([True, False]))
                    tool('card-undo')
                    check(settled('Parties · 3', 5, 8))
                    check('' if stepped[-1] == {'target': '', 'action': 'undo', 'count': 1, 'every': True}
                          and not edits and len(undone) == 3
                          else f"tout défaire (card) : posté {stepped[-1]}, {len(edits)} fait(s)")
                    check(card_offers([False, True]))
                    # Éteint, il ne poste rien — et la zone garde la main : Ctrl+Y lui arrive.
                    tool('card-undo', force=True)
                    page.wait_for_timeout(300)
                    check('' if len(stepped) == 8 else f"« tout défaire » éteint a posté : {stepped[-1]}")
                    keys('Control+y')
                    check(card_offers([True, True]))
                    check('' if len(stepped) == 9 and len(undone) == 2
                          else f"Ctrl+Y après « tout défaire » : {len(stepped)} pas posté(s)")

                    page.click('#wamaZoneProbe .wama-time-zone-head')
                    check(time_zone_fault('zone repliée de nouveau', state(), open=False))

                    # EXTRAIRE un segment en card (2026-12-10, `ROUTE §10.7.14 ⑳`) : au menu du
                    # segment, une card fille ou unitaire ; le geste est POSTÉ, la piste ne change
                    # pas, et la file recharge la page pour montrer la card née (comme ⧉).
                    page.click('#wamaZoneProbe .wama-time-zone-head')
                    page.wait_for_selector('#wamaZoneProbe .wama-timeline-lane[data-lane="work.parts"]',
                                           timeout=8000)
                    lane = state()['main']
                    spot = (lane['x'] + lane['w'] * 5 / _ZONE_SECONDS, lane['y'] + lane['h'] / 2)
                    shown = _zone_payload(f'{_ZONE_MARKS}?track={_ZONE_PARTS}', '', edits)['marks']
                    rank = [one['rank'] for one in shown
                            if one['mark'].get('start', 0) <= 5 < one['mark'].get('end', 0)]
                    page.mouse.click(*spot, button='right')
                    # Ce segment — ou la sélection où il est déjà (2026-12-14) : les segments choisis.
                    page.locator('.wama-card-menu button.wama-cm-item',
                                 has_text=re.compile(r'Extraire (ce segment|les \d+ segments choisis) en card')
                                 ).first.click()
                    item = page.locator('.wama-card-menu button.wama-cm-item:has-text("Card unitaire (seule)")')
                    if shot:        # le menu du segment, sous-menu ouvert
                        item.wait_for(state='visible', timeout=5000)
                        page.screenshot(path=shot.replace('.png', '_extract.png'))
                    count = len(posted)
                    # La card que la page met en avant, retenue au travers du rechargement.
                    page.evaluate("""() => { const queue = window.WamaQueue, own = queue.markFocus;
                        queue.markFocus = (id, select) => { window.name = 'focus:' + id; return own(id, select); }; }""")
                    with page.expect_navigation(timeout=8000):
                        item.click()
                    sent = posted[-1] if len(posted) == count + 1 else {}
                    ranks = (sent.get('set') or {}).get('ranks') or []
                    check('' if sent.get('track') == _ZONE_PARTS and sent.get('gesture') == 'extract'
                          and rank[0] in ranks and sent.get('mark') == ranks[0]
                          and sent['set'].get('child') is False
                          else f"extraire en card unitaire : posté {posted[count:]} (segment {rank})")
                    focus = page.evaluate("() => window.name")
                    check('' if focus == f'focus:{_ZONE_EXTRACTED}'
                          else f"la card née n'est pas mise en avant par la file ({focus!r})")

                def speed_gestures():
                    """Les MODES de la piste de vitesse (2026-12-10, décision de Fabien) : en Lecture la
                    courbe MÈNE et le transport dit la vitesse qu'elle donne ; toucher la vitesse du
                    transport prend la consigne et la piste passe en Off (posté, dit) ; en Offset la
                    consigne multiplie la courbe entière, rien n'est posté ; en Touch, une passe en
                    lecture ÉCRIT la vitesse du transport dans la courbe."""
                    holder = "document.querySelector('#wamaZoneProbe [data-wama-axis]')._wamaAxis"

                    def until(label, test, timeout=5000):
                        seen = None
                        for _ in range(timeout // 50):
                            seen = page.evaluate(JS_ZONE_SPEED)
                            if test(seen):
                                return ''
                            page.wait_for_timeout(50)
                        return f"{label} : {seen}"

                    def posted_speed(count, label):
                        for _ in range(100):
                            if len(sped) >= count:
                                return ''
                            page.wait_for_timeout(50)
                        return f"{label} : {len(sped)} geste(s) posté(s) sur la piste de vitesse ({sped})"

                    def mode(wanted):
                        page.select_option(f'#wamaZoneProbe .wama-timeline-lane[data-lane="{_ZONE_SPEED}"] '
                                           '[data-lane-tool="mode"]', wanted)

                    def rate(value):
                        # La vitesse d'un lecteur vidéo (2026-12-14) : le bouton ouvre son panneau, un
                        # ÉTAT s'y choisit.
                        preset = f'#wamaZoneProbe [data-transport="rate-preset"][data-rate="{value}"]'
                        if not page.is_visible(preset):
                            page.click('#wamaZoneProbe [data-transport="rate"]')
                            page.wait_for_selector(preset, state='visible', timeout=4000)
                        page.click(preset)

                    def fine(position):
                        # Le curseur FIN du même panneau, glissé à `position` (0…FINE_SPAN).
                        page.evaluate("(p) => { const k = document.querySelector('#wamaZoneProbe "
                                      "[data-transport=\"rate-fine\"]'); k.value = String(p); "
                                      "k.dispatchEvent(new Event('input')); k.dispatchEvent(new Event('change')); }",
                                      position)

                    # LECTURE : la courbe mène, le transport dit la vitesse qu'elle donne (1,5× à 3 s).
                    check(until('la courbe posée sur l’axe', lambda s: s['leads']))
                    page.evaluate(f"() => {holder}.seek(3)")
                    check(until('Lecture : le transport dit la vitesse de la courbe',
                                lambda s: s['played'] == 1.5 and s['said'] == '∿ 1.5×'))
                    page.evaluate(f"() => {holder}.play()")
                    page.wait_for_timeout(500)
                    check(until('Lecture : le média joue à la vitesse de la courbe',
                                lambda s: s['rate'] and abs(s['rate'] - s['played']) < 0.2
                                and 1.5 <= s['played'] <= 1.8))
                    page.evaluate(f"() => {holder}.pause()")
                    # La zone dépliée : une piste de réglage qui VARIE s'y montre d'office (la courbe en
                    # transparence en Off, en tirets en Offset).
                    page.click('#wamaZoneProbe .wama-time-zone-head')
                    page.wait_for_selector(f'#wamaZoneProbe .wama-timeline-lane[data-lane="{_ZONE_SPEED}"] '
                                           '[data-lane-tool="mode"]', timeout=8000)
                    page.evaluate(f"() => {holder}.seek(3)")
                    # TOUCHER la vitesse du transport : la consigne prend la main, la piste passe en Off.
                    rate('2')
                    check(posted_speed(1, 'la consigne prise'))
                    check('' if sped[:1] == [{'track': _ZONE_SPEED, 'gesture': 'mode', 'set': {'mode': 'off'}}]
                          else f"la consigne prise : posté {sped[:1]}")
                    check(until('Off : la consigne seule',
                                lambda s: not s['leads'] and s['played'] == 2 and s['said'] == '2.0×'
                                and any('consigne du transport prend la main' in t for t in s['toasts'])))
                    # Le curseur FIN (2026-12-14) : de 1/100 à 100, hors de ce qu'un son tient — l'axe
                    # suit, le panneau le dit ; puis l'état ×2 revient d'un clic.
                    fine(0)
                    check(until('le curseur fin à gauche : ×1/100', lambda s: s['chosen'] == 0.01 and s['said'] == '0.01×'))
                    fine(1000)
                    check(until('le curseur fin à droite : ×100', lambda s: s['chosen'] == 100 and s['said'] == '100×'))
                    rate('2')
                    check(until('un état après le curseur fin', lambda s: s['chosen'] == 2 and s['said'] == '2.0×'))
                    if shot:
                        page.locator('#wamaZoneProbe').screenshot(path=shot.replace('.png', '_off.png'))
                    # OFFSET : la consigne multiplie la courbe entière ; y toucher ne poste rien.
                    mode('offset')
                    check(posted_speed(2, 'le mode Offset'))
                    check(until('Offset : la consigne × la courbe',
                                lambda s: not s['leads'] and s['played'] == 3 and '→' in (s['said'] or '')))
                    rate('1')
                    check(until('Offset : la courbe décalée par la consigne',
                                lambda s: s['played'] == 1.5 and not s['leads']))
                    page.wait_for_timeout(300)
                    check('' if len(sped) == 2 else f"Offset : la consigne touchée a posté {sped[2:]}")
                    if shot:
                        page.locator('#wamaZoneProbe').screenshot(path=shot.replace('.png', '_offset.png'))
                    # TOUCH : une passe en lecture écrit la vitesse du transport dans la courbe.
                    mode('touch')
                    check(posted_speed(3, 'le mode Touch'))
                    check(until('Touch : la courbe mène hors d’une passe', lambda s: s['leads']))
                    page.evaluate(f"() => {{ {holder}.seek(1); {holder}.play(); }}")
                    page.wait_for_timeout(300)
                    rate('0.5')
                    check(posted_speed(4, 'une passe Touch'))
                    page.evaluate(f"() => {holder}.pause()")
                    wrote = sped[3] if len(sped) > 3 else {}
                    check('' if wrote.get('track') == _ZONE_SPEED and (
                        (wrote.get('gesture') == 'write' and wrote['set'].get('origin') == 'touch'
                         and any(sample[1] == 0.5 for sample in wrote['set'].get('samples') or ()))
                        or (wrote.get('gesture') == 'add' and wrote['set'].get('value') == 0.5))
                        else f"une passe Touch : posté {wrote}")
                    # COPIER / COLLER l'automation (2026-12-13) : « Copier » au bout de la piste demande
                    # la copie au serveur, le presse-papier commun la garde, « Coller » se montre et
                    # pose le geste `paste` ; Ctrl+V colle les automations de la card.
                    before = len(sped)
                    mode('read')
                    check(posted_speed(before + 1, 'retour en Lecture'))
                    lane = f'#wamaZoneProbe .wama-timeline-lane[data-lane="{_ZONE_SPEED}"] '
                    page.wait_for_selector(lane + '[data-lane-tool="copy"]', timeout=8000)
                    check('' if page.is_hidden(lane + '[data-lane-tool="paste"]')
                          else 'Coller montré avant toute copie')
                    page.click(lane + '[data-lane-tool="copy"]')
                    try:
                        page.wait_for_selector(lane + '[data-lane-tool="paste"]', state='visible', timeout=8000)
                    except Exception:
                        check(f"Coller jamais montré après la copie (copies demandées : {clipped})")
                    held = page.evaluate("() => window.WamaClipboard.get('automation')")
                    check('' if clipped and held and [c['name'] for c in held['tracks']] == ['playback_speed']
                          else f"la copie : demandée {clipped}, gardée {held}")
                    before = len(sped)
                    page.click(lane + '[data-lane-tool="paste"]')
                    check(posted_speed(before + 1, 'le collage'))
                    pasted = sped[before] if len(sped) > before else {}
                    check('' if pasted.get('gesture') == 'paste' and pasted.get('track') == _ZONE_SPEED
                          and 'start' not in pasted and (pasted.get('set') or {}).get('clip', {}).get('name')
                          == 'playback_speed' else f"le collage : posté {pasted}")
                    page.wait_for_timeout(300)
                    before = len(sped)
                    page.keyboard.press('Control+v')
                    check(posted_speed(before + 1, 'Ctrl+V'))
                    check('' if len(sped) > before and sped[before].get('gesture') == 'paste'
                          else f"Ctrl+V : posté {sped[before:]}")
                    if shot:
                        page.locator('#wamaZoneProbe').screenshot(path=shot.replace('.png', '_clip.png'))
                    narrow_gestures()

                def narrow_gestures():
                    """Du large à l'étroit (le volet droit, une card de grille), TOUS les outils montrés : la bande de
                    lecture et la barre de la zone passent à la ligne, rien ne sort de la card (2026-12-31)."""
                    page.evaluate("() => document.querySelectorAll('#wamaZoneProbe [data-timeline]').forEach("
                                  "b => { b.hidden = false; })")
                    for width in (460, 360, 330, 280, 230):
                        page.evaluate("w => { document.getElementById('wamaZoneProbe').style.width = w + 'px'; }", width)
                        page.wait_for_timeout(250)
                        past = page.evaluate(JS_PAST_ITS_HOST, '#wamaZoneProbe .wama-card-preview')
                        check(f"à {width} px, sort de la card : {past}" if past else '')

                try:
                    (speed_gestures if speed else gestures)()
                except Exception as error:
                    faults.append(f"gestes interrompus après {steps} : "
                                  f"{str(error).splitlines()[0][:160]}")
                if js_errors:
                    faults.append(f"JS en erreur : {' | '.join(js_errors)}")
                context.close()
            finally:
                browser.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if faults:
        return False, f"{steps} gestes : " + ' ; '.join(faults)
    if speed:
        return True, (f"{steps} gestes : en Lecture la courbe mène et le transport dit sa vitesse "
                      "(∿ 1,5× à 3 s), le média la joue ; la vitesse du transport touchée prend la "
                      "consigne, la piste passe en Off (posté, dit) ; en Offset la consigne multiplie la "
                      "courbe sans rien poster ; en Touch une passe en lecture écrit la vitesse du transport ; "
                      "« Copier » au bout de la piste garde la copie au presse-papier commun, « Coller » "
                      "se montre et pose le geste, Ctrl+V colle les automations de la card ; "
                      "de 460 à 230 px, rien ne sort de la card")
    return True, (f"{steps} gestes : zone repliée sans lecture, dépliée sous le média (ligne complète, "
                  "piste principale), piste dépliée à la demande et principale masquée, fenêtre du zoom "
                  "redimensionnée par ses bords et déplacée, clic / Ctrl+clic / Maj+clic / case du "
                  "segment, boucle de l'axe, sélection levée par la ligne complète ; gestes offerts selon "
                  "la sélection, masquer / scinder / fusionner / nommer postés puis la ligne relue ; "
                  "défaire / rétablir / tout défaire au bout de la ligne et au clavier (Ctrl+Y, Alt+Z), "
                  "tout défaire / tout rétablir sur la card depuis la barre, à l'historique de la card ; "
                  "un segment masqué sauté par la lecture, la coupe dite "
                  "par la zone et levée avec le masque")


#: L'élément FICTIF « en cours » du geste de la face Pendant, servi par la page (`page.route`).
_DURING_ITEM = '/common/preview/during_probe/1/'
_DURING_FRAMES = ('p1', 'p2', 'p3')

JS_DURING_CARD = """([item, host]) => {
    const pane = document.createElement('div');
    pane.className = 'tab-pane active';
    pane.id = 'wamaDuringProbe';
    // Au centre, au premier plan : les volets fixes de la page ne la recouvrent pas.
    pane.style.cssText = 'position:fixed;left:45%;top:45%;z-index:1040;background:#fff;padding:8px;';
    // L'hôte que chaque card pose (`common/_card_preview.html`, rendu par le serveur), dans une
    // card EN ATTENTE : elle montre son entrée, puis, lancée, ce qui se construit.
    pane.innerHTML = `<div class="wama-card" data-id="during1" data-status="PENDING">`
        + `<a href="#" class="preview-media-link" data-preview-url="${item}">en cours</a>`
        + host + `</div>`;
    document.body.prepend(pane);
}"""


def _card_host_html(surface: str, pk: int) -> str:
    """L'hôte d'aperçu d'une card, tel que le gabarit COMMUN le rend (`common/_card_preview.html`) :
    le geste joue la vraie card, pas une copie de son balisage."""
    from django.template.loader import render_to_string
    return render_to_string('common/_card_preview.html',
                            {'surface': surface, 'id': pk, 'mode': 'excerpt'})


def _during_payload(url: str, base: str, state: dict) -> dict:
    """Ce que sert l'aperçu commun d'un élément qui calcule : sa face Pendant CHANGE à chaque
    tour (un nouveau partiel), puis, l'élément terminé, sa Sortie."""
    running = state['running']
    sides = {'has_input': True, 'has_output': not running, 'during_capable': True,
             'has_during': running}
    if 'side=during' in url and running:
        state['turns'] += 1
        name = _DURING_FRAMES[state['turns'] % len(_DURING_FRAMES)]
        # Les détections de CETTE image, en donnée (2026-11-28) : la surcouche commune les dessine,
        # avec ses options d'affichage — rien n'est peint dans l'image.
        return {'url': f'{base}{name}.png', 'mime_type': 'image/png', 'name': f'pendant {name}',
                'side': 'during', 'partial': True, 'sides': sides, 'overlay': _DURING_OVERLAY}
    if 'side=output' in url and not running:
        return {'url': f'{base}o.png', 'mime_type': 'image/png', 'name': 'o.png', 'side': 'output',
                'sides': sides}
    return {'url': f'{base}i.png', 'mime_type': 'image/png', 'name': 'i.png', 'side': 'input',
            'sides': sides}


#: Ce que la face Pendant donne à dessiner par-dessus son image (`publish_partial(overlay=)`).
_DURING_OVERLAY = {'kind': 'detections', 'doc': {
    'kind': 'detections', 'media': 'image', 'width': 320, 'height': 180,
    'frames': [{'i': 0, 'd': [{'box': [40, 30, 140, 110], 'label': 'face', 'conf': 0.9}]}]}}

#: La surcouche de la visionneuse : ses couches (2026-12-19 — celles que le document PORTE : boîtes,
#: libellés, confiance), et ce que son calque porte de dessiné (pixels non transparents) — lus, puis
#: les couches éteintes une à une, relues, puis « tout montrer » (le compte du témoin reprend ses
#: défauts : un geste ne laisse rien derrière lui).
JS_OVERLAY_DISPLAY = """() => {
    const m = document.querySelector('#wamaMediaPreviewModal.show');
    const holder = m && m.querySelector('.preview-container .wama-preview-overlay');
    const canvas = holder && holder.querySelector('canvas');
    function inked() {
        if (!canvas || !canvas.width || !canvas.height) return -1;
        const data = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
        let n = 0;
        for (let k = 3; k < data.length; k += 4) if (data[k]) n += 1;
        return n;
    }
    const buttons = holder ? Array.from(holder.querySelectorAll('.wama-overlay-display button[data-display]')) : [];
    const everything = holder && holder.querySelector('.wama-overlay-display button[title="Tout montrer"]');
    const before = inked();
    const pressed = buttons.map(b => b.getAttribute('aria-pressed'));
    buttons.forEach(b => b.click());
    const L = window.WamaOverlayLayers;
    const seen = {buttons: buttons.map(b => b.getAttribute('data-display')), pressed: pressed,
                  before: before, after: inked(),
                  off: buttons.map(b => b.getAttribute('aria-pressed')),
                  kept: L ? ['boxes', 'labels', 'confidence'].map(k => L.on(k)) : null};
    if (everything) everything.click();
    seen.restored = inked();
    return seen;
}"""


#: Le panneau « Affichage » ouvert depuis la barre d'une surcouche (2026-12-26) : ce qu'il montre, ce
#: que son calque porte de dessiné, et le choix tenu pour la famille du document (des visages).
JS_OVERLAY_SHEET = """() => {
    const m = document.querySelector('#wamaMediaPreviewModal.show');
    const sheet = m && m.querySelector('.wama-overlay-sheet');
    const canvas = m && m.querySelector('.preview-container .wama-preview-overlay canvas');
    const L = window.WamaOverlayLayers;
    let ink = -1;
    if (canvas && canvas.width && canvas.height) {
        const data = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
        ink = 0;
        for (let k = 3; k < data.length; k += 4) if (data[k]) ink += 1;
    }
    const box = sheet ? sheet.getBoundingClientRect() : null;
    return {open: !!(sheet && sheet.matches(':popover-open')), ink: ink,
            inside: !!(box && box.width > 0 && box.left >= 0 && box.top >= 0
                       && box.right <= innerWidth && box.bottom <= innerHeight),
            columns: sheet ? Array.from(sheet.querySelectorAll('input[data-column]'))
                .map(c => c.getAttribute('data-column')) : [],
            labels: L ? [L.on('labels'), L.on('labels', 'face')] : null};
}"""


def overlay_sheet_fault(page) -> str:
    """Le panneau « Affichage » depuis l'aperçu d'une card, joué à la souris : son bouton l'ouvre dans la
    fenêtre, avec la colonne des visages que porte le document ; éteindre leurs libellés les retire du
    dessin sans toucher au choix de la couche, les rallumer les rend ; il reste ouvert quand le partiel
    suivant refait l'aperçu ; le bouton le referme. '' quand tout y est."""
    modal = page.locator('#wamaMediaPreviewModal.show')
    opener = modal.locator('.wama-overlay-display button[data-overlay-panel]')
    if opener.count() != 1:
        return f"la barre de la surcouche n'a pas son bouton « Affichage » ({opener.count()} trouvé)"
    before = page.evaluate(JS_OVERLAY_SHEET)
    opener.click(timeout=4000)
    page.wait_for_timeout(150)
    opened = page.evaluate(JS_OVERLAY_SHEET)
    if not (opened['open'] and opened['inside']) or opened['columns'] != ['face']:
        return f"le panneau « Affichage » de l'aperçu ne s'ouvre pas dans la page avec ses visages (vu {opened})"
    cell = modal.locator('.wama-overlay-sheet input[data-layer="labels"][data-family="face"]')
    if not cell.is_visible():
        modal.locator('.wama-overlay-sheet details > summary').first.click(timeout=4000)
    cell.click(timeout=4000)
    page.wait_for_timeout(150)
    hidden = page.evaluate(JS_OVERLAY_SHEET)
    if hidden['labels'] != [True, False] or not 0 < hidden['ink'] < before['ink']:
        return f"les libellés des visages éteints, leur dessin ou leur choix ne suit pas (avant {before}, vu {hidden})"
    cell.click(timeout=4000)
    page.wait_for_timeout(150)
    shown = page.evaluate(JS_OVERLAY_SHEET)
    if shown['labels'] != [True, True] or shown['ink'] != before['ink']:
        return f"les libellés des visages rallumés, le dessin n'est pas celui d'avant (avant {before}, vu {shown})"
    try:
        page.wait_for_function(
            """(first) => document.querySelector('#wamaMediaPreviewModal.show .modal-title')
                .textContent.trim() !== first""", arg=modal.locator('.modal-title').text_content().strip(),
            timeout=8000)
        page.wait_for_timeout(300)
    except Exception:
        return "aucun partiel suivant pendant que le panneau « Affichage » est ouvert"
    kept = page.evaluate(JS_OVERLAY_SHEET)
    if not kept['open'] or kept['columns'] != ['face']:
        return f"le partiel suivant ferme le panneau « Affichage » (vu {kept})"
    opener.click(timeout=4000)
    page.wait_for_timeout(150)
    if page.evaluate(JS_OVERLAY_SHEET)['open']:
        return "le bouton « Affichage » ne referme pas le panneau qu'il a ouvert"
    return ''


def _overlay_choice_back_to_defaults(token: str) -> dict:
    """Rend au compte de la session les couches de surcouche de ses DÉFAUTS, et rend ce qu'il
    avait posé. Le geste de la surcouche éteint ses couches puis les rallume par quatre envois
    partis dans le même instant : la route fond chaque envoi dans le choix du compte (lire, fondre,
    écrire — `overlay_layers.save_user_layers`), deux envois simultanés se recouvrent, et le compte
    de test restait avec une couche éteinte (2026-12-24 : rouge à chaque passage suivant, « tout
    n'est pas montré par défaut »)."""
    from importlib import import_module

    from django.conf import settings
    from django.contrib.auth import get_user_model

    from wama.common.utils.overlay_layers import save_user_layers, user_family_layers, user_layers
    store = import_module(settings.SESSION_ENGINE).SessionStore(session_key=token)
    user = get_user_model().objects.filter(pk=store.get('_auth_user_id')).first()
    if user is None:
        return {}
    had = user_layers(user)
    if had:
        save_user_layers(user, {key: None for key in had})
    for family, choices in user_family_layers(user).items():
        save_user_layers(user, {key: None for key in choices}, family=family)
    return had


def overlay_display_fault(seen) -> str:
    """Ce qu'une surcouche d'aperçu doit montrer de ses couches (2026-11-28, couches déclarées
    depuis le 2026-12-19) : celles que le document porte, allumées, des détections dessinées, puis
    plus rien une fois éteintes — le choix du compte —, et tout revient sur « tout montrer ». ''
    quand tout y est."""
    if not seen or seen.get('buttons') != ['boxes', 'labels', 'confidence']:
        return f"la surcouche de la face Pendant n'a pas les couches que son document porte (vu {seen})"
    if seen.get('pressed') != ['true'] * 3 or (seen.get('before') or 0) <= 0:
        return f"tout n'est pas montré par défaut sur la surcouche (vu {seen})"
    if seen.get('off') != ['false'] * 3 or seen.get('after') != 0:
        return f"les couches éteintes, la surcouche dessine encore (vu {seen})"
    if seen.get('kept') != [False] * 3:
        return f"le choix des couches n'est pas tenu par le module commun (vu {seen})"
    if (seen.get('restored') or 0) <= 0:
        return f"« tout montrer » ne redessine pas la surcouche (vu {seen})"
    return ''


def _during_witnesses(folder: str):
    from PIL import Image
    os.makedirs(folder, exist_ok=True)
    for k, name in enumerate(_DURING_FRAMES + ('i', 'o')):
        Image.new('RGB', (320, 180), (40 + 40 * k, 120, 90)).save(os.path.join(folder, f'{name}.png'))


def check_preview_during():
    """La face PENDANT dans la visionneuse, de bout en bout dans le navigateur (2026-10-20 :
    « dans Composer, la preview est censée se charger au fur et à mesure »). Un élément fictif EN
    ATTENTE : sa CARD montre son ENTRÉE (2026-11-18, Fabien : « à partir du moment où on a une
    entrée, on devrait avoir accès à la preview ») ; lancé (`data-status`), elle montre ce qui se
    construit, sans geste (l'hôte commun `common/_card_preview.html`, monté par l'afficheur de
    faces) ; ouvert, la visionneuse le montre (onglet Pendant) ; chaque nouveau partiel la met à
    jour sans geste ; l'élément terminé, elle passe d'elle-même à sa Sortie.
    Le suiveur commun (`followDuring`), l'afficheur de la card et sa reprise de lecture sont tenus
    en V8 (`tests_cap_from_js`) ; ce geste tient le câblage dans une vraie page. (ok, détail)."""
    import json
    import shutil

    from django.conf import settings
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    apps = list(discoverable_apps())
    token = _test_session_key(apps[0][0]) if apps else None
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    folder, base = _witness_folder(token, 'smoke_preview_during')
    _in_plain_thread(_during_witnesses, folder)
    host_html = _card_host_html('during_probe', 1)
    state = {'running': True, 'turns': 0}
    faults, seen = [], []
    # Le compte part de ses défauts, et ce que le geste éteint ne dure que la page : ses envois
    # sont reçus ICI (comptés — le choix est bien posté au compte), jamais écrits au compte de test.
    _in_plain_thread(_overlay_choice_back_to_defaults, token)
    layer_posts = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1400, 'height': 900})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                page.route(f'**{_DURING_ITEM}**', lambda route: route.fulfill(
                    content_type='application/json',
                    body=json.dumps(_during_payload(route.request.url, base, state))))

                def layers_kept_in_the_page(route):
                    layer_posts.append(route.request.post_data or '')
                    route.fulfill(content_type='application/json', body='{"ok": true}')
                page.route('**/common/bricks/overlay/**', layers_kept_in_the_page)
                page.goto(f"{BASE_URL.rstrip('/')}{apps[0][1]}", wait_until='networkidle',
                          timeout=PAGE_TIMEOUT_MS)
                page.evaluate(JS_DURING_CARD, [_DURING_ITEM, host_html])
                shown = ("(part) => { const h = document.querySelector('#wamaDuringProbe [data-card-preview]');"
                         " const img = h && h.querySelector('img');"
                         " return !!(img && img.src.indexOf('/smoke_preview_during/' + part) >= 0); }")
                card_js = """() => { const h = document.querySelector('#wamaDuringProbe [data-card-preview]');
                    const img = h && h.querySelector('img');
                    return {src: img ? img.src : '', card: !!(h && h.classList.contains('wama-card-preview'))}; }"""
                # La card EN ATTENTE montre son entrée.
                try:
                    page.wait_for_function(shown, arg='i.png', timeout=8000)
                except Exception:
                    faults.append(f"la card en attente ne montre pas son entrée (vu {page.evaluate(card_js)})")
                # Lancée (son `data-status`, que toutes les apps écrivent) : ce qui se construit,
                # sans geste.
                page.evaluate("() => document.querySelector('#wamaDuringProbe .wama-card')"
                              ".setAttribute('data-status', 'RUNNING')")
                try:
                    page.wait_for_function(shown, arg='p', timeout=8000)
                    if not page.evaluate(card_js)['card']:
                        faults.append("la card montre la face Pendant mais son hôte n'a pas le geste commun")
                except Exception:
                    faults.append(f"la card en cours ne montre pas sa face Pendant (vu {page.evaluate(card_js)})")
                page.locator('#wamaDuringProbe .preview-media-link').first.click(timeout=4000)
                state_js = """() => { const m = document.querySelector('#wamaMediaPreviewModal.show');
                    if (!m) return null; const a = m.querySelector('.wama-modal-sides .is-active');
                    const img = m.querySelector('.preview-container img');
                    return {title: m.querySelector('.modal-title').textContent.trim(),
                            face: a ? a.textContent.trim() : '', src: img ? img.src : ''}; }"""
                try:
                    page.wait_for_function(
                        "() => { const m = document.querySelector('#wamaMediaPreviewModal.show');"
                        " const a = m && m.querySelector('.wama-modal-sides .is-active');"
                        " return a && a.textContent.trim() === 'Pendant'; }", timeout=8000)
                    seen.append(page.evaluate(state_js)['title'])
                except Exception:
                    faults.append(f"ouverture d'un élément en cours : la visionneuse ne montre pas sa face "
                                  f"Pendant (vu {page.evaluate(state_js)})")
                if not faults:
                    try:
                        page.wait_for_function(
                            """(first) => { const m = document.querySelector('#wamaMediaPreviewModal.show');
                                const t = m && m.querySelector('.modal-title').textContent.trim();
                                return t && t !== first && t.indexOf('pendant ') === 0; }""",
                            arg=seen[0], timeout=8000)
                        now = page.evaluate(state_js)
                        seen.append(now['title'])
                        if now['face'] != 'Pendant' or '/smoke_preview_during/p' not in now['src']:
                            faults.append(f"partiel suivant : la visionneuse a quitté la face Pendant ({now})")
                    except Exception:
                        faults.append(f"le partiel suivant n'est pas montré sans geste (vu {page.evaluate(state_js)})")
                    # La face Pendant porte ses détections en DONNÉE : la surcouche commune les
                    # dessine, et ses trois bascules décident de ce qu'on affiche (2026-11-28).
                    try:
                        page.wait_for_function(
                            """() => { const c = document.querySelector('#wamaMediaPreviewModal.show '
                                + '.preview-container .wama-preview-overlay canvas');
                                return !!(c && c.width > 0 && c.height > 0); }""", timeout=8000)
                        fault = (overlay_display_fault(page.evaluate(JS_OVERLAY_DISPLAY))
                                 or overlay_sheet_fault(page))
                    except Exception as error:
                        fault = f"la face Pendant n'a pas de surcouche dessinée ({str(error)[:120]})"
                    if not fault:
                        page.wait_for_timeout(300)
                        if not any('"boxes"' in body for body in layer_posts):
                            fault = (f"les bascules de la surcouche ne postent pas le choix au compte "
                                     f"({len(layer_posts)} envoi(s) reçus)")
                    if fault:
                        faults.append(fault)
                    else:
                        seen.append('surcouche, ses bascules et son panneau « Affichage »')
                    # L'élément se termine : partiels retirés, card terminée.
                    state['running'] = False
                    page.evaluate("() => document.querySelector('#wamaDuringProbe .wama-card')"
                                  ".setAttribute('data-status', 'SUCCESS')")
                    try:
                        page.wait_for_function(
                            """() => { const m = document.querySelector('#wamaMediaPreviewModal.show');
                                const a = m && m.querySelector('.wama-modal-sides .is-active');
                                return a && a.textContent.trim() === 'Sortie'
                                    && m.querySelector('.modal-title').textContent.trim() === 'o.png'; }""",
                            timeout=8000)
                    except Exception:
                        faults.append(f"l'élément terminé, la visionneuse ne passe pas à sa Sortie "
                                      f"(vu {page.evaluate(state_js)})")
                _close(page)
                if js_errors:
                    faults.append(f"JS en erreur : {' | '.join(js_errors)}")
                context.close()
            finally:
                browser.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if faults:
        return False, ' ; '.join(faults)
    return True, (f"face Pendant montrée par la CARD en cours, puis suivie en direct dans la "
                  f"visionneuse ({' → '.join(seen)}, {state['turns']} tours servis), puis la Sortie "
                  "d'elle-même à la fin")


#: L'élément FICTIF à ÉTAPES du geste « l'aperçu avance à chaque fin d'étape » : trois étapes, une
#: surface qui ne publie rien pendant son calcul.
_STEP_ITEM = '/common/preview/step_probe/1/'
_STEP_ROWS = (('detect', 'Détection'), ('track', 'Suivi'), ('blur', 'Floutage'))

JS_STEP_CARD = """([host, band, quiet]) => {
    const pane = document.createElement('div');
    pane.className = 'tab-pane active';
    pane.id = 'wamaStepProbe';
    pane.style.cssText = 'position:fixed;left:40%;top:30%;z-index:1040;background:#fff;padding:8px;';
    // Une card EN COURS : son hôte d'aperçu et sa bande d'étapes, tels que les gabarits communs
    // les rendent. Et une VOISINE en cours que personne ne touche (aucun onglet cliqué) : son
    // aperçu ne tient que par l'état de sa card.
    pane.innerHTML = `<div class="wama-card" data-id="step1" data-status="RUNNING">` + host + band + `</div>`
        + `<div class="wama-card" data-id="step2" data-status="RUNNING">` + quiet + `</div>`;
    document.body.prepend(pane);
}"""

JS_STEP_QUIET = """() => {
    const h = document.querySelector('#wamaStepProbe .wama-card[data-id="step2"] [data-card-preview]');
    const img = h && h.querySelector('img');
    return img ? img.src.split('/').pop() : '';
}"""

JS_STEP_SHOWN = """() => {
    const h = document.querySelector('#wamaStepProbe [data-card-preview]');
    const img = h && h.querySelector('img');
    const bars = h ? h.querySelectorAll('.wama-face-tabs') : [];
    return {src: img ? img.src.split('/').pop() : '',
            tabs: h ? Array.from(h.querySelectorAll('.wama-face-tab')).map(b => b.getAttribute('data-side')) : [],
            bars: bars.length};
}"""

#: Ce que la progression commune rend d'une card (`processes`), posé par LA brique qui met la bande
#: à jour en place (`WamaApp.updateProcessRows`) — aucun point d'état n'est écrit à la main.
JS_STEP_ROWS = """(rows) => window.WamaApp.updateProcessRows(
    document.querySelector('#wamaStepProbe .wama-card'), rows)"""


def _step_band_html() -> str:
    """La bande d'étapes d'une card, telle que le gabarit COMMUN la rend (`_card_processes.html`)."""
    from django.template.loader import render_to_string
    rows = [{'key': key, 'label': label, 'status': 'RUNNING' if index == 0 else 'PENDING',
             'state': 'active', 'degree': 'required', 'column': index}
            for index, (key, label) in enumerate(_STEP_ROWS)]
    return render_to_string('common/_card_processes.html', {'processes': rows})


def _step_payload(url: str, base: str, state: dict) -> dict:
    """Ce que sert l'aperçu commun d'un élément à étapes : `?side=latest` rend la face de sa
    dernière étape FINIE (l'Entrée tant qu'aucune ne l'est) et la NOMME, comme le serveur
    (`preview_utils._latest_side`) ; ses onglets sont les étapes finies ; rien n'est publié pendant
    le calcul (`during_capable` faux)."""
    done, finished = list(state['done']), state['finished']
    faces = [{'key': key, 'label': dict(_STEP_ROWS)[key], 'icon': 'fa-eye'}
             for key in done if key != 'blur']
    sides = {'has_input': True, 'has_output': finished, 'during_capable': False,
             'has_during': False, 'faces': faces}
    asked = url.split('side=')[-1].split('&')[0] if 'side=' in url else 'input'
    state['asked'].append(asked)
    side = (faces[-1]['key'] if faces else 'input') if asked == 'latest' else asked
    if side == 'output' and finished:
        name = 'o'
    elif any(face['key'] == side for face in faces):
        name = side
    else:
        side, name = 'input', 'i'
    return {'url': f'{base}{name}.png', 'mime_type': 'image/png', 'name': f'{name}.png',
            'side': side, 'sides': sides}


def _step_witnesses(folder: str):
    from PIL import Image
    os.makedirs(folder, exist_ok=True)
    for k, name in enumerate(('i', 'detect', 'track', 'o')):
        Image.new('RGB', (320, 180), (60 + 45 * k, 90, 150)).save(os.path.join(folder, f'{name}.png'))


#: Les règles que la contre-épreuve retire de la brique servie (`neutralize`).
_STEP_RULES = {
    'advance': ('} else if (stepped && _isOpen(_cardStatus(card))) viewer.advance();', '}'),
    'following': ('following: function () { return !!during && during.alive(); }',
                  'following: function () { return !!during; }'),
}


def check_preview_step_end(neutralize: str = ''):
    """L'aperçu d'une card AVANCE à chaque fin d'étape (2026-12-24, `ROUTE §10.6` 4.5 : « l'aperçu
    d'une card se rafraîchit à chaque fin d'étape »). Une card fictive EN COURS, à trois étapes,
    d'une surface qui ne publie rien : elle montre son Entrée ; sa première étape finit (la bande
    commune, mise à jour par `WamaApp.updateProcessRows`) → l'aperçu montre la face de cette étape,
    qui a son onglet ; l'Entrée CHOISIE à la main reste quand l'étape suivante finit, seuls les
    onglets se complètent ; la card finie, sa Sortie — et celle d'une voisine que personne n'a
    touchée, dont le suiveur s'était arrêté de lui-même.
    `neutralize` : la brique servie SANS la règle nommée — `advance` (l'étape finie n'avance plus
    l'aperçu) ou `following` (le suiveur arrêté de lui-même reste tenu pour vivant : la Sortie ne
    vient plus) —, les contre-épreuves, qui doivent échouer. (ok, détail)."""
    import json
    import shutil

    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    apps = list(discoverable_apps())
    token = _test_session_key(apps[0][0]) if apps else None
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    folder, base = _witness_folder(token, 'smoke_preview_steps')
    _in_plain_thread(_step_witnesses, folder)
    host_html = _card_host_html('step_probe', 1)
    quiet_html = _card_host_html('step_probe', 2)
    band_html = _in_plain_thread(_step_band_html)
    state = {'done': [], 'finished': False, 'asked': []}
    faults, seen = [], []

    def served(route):
        response = route.fetch()
        body = response.text()
        old, new = _STEP_RULES[neutralize]
        if old not in body:
            faults.append(f"contre-épreuve « {neutralize} » : la règle à retirer n'est plus dans la brique")
        route.fulfill(response=response, body=body.replace(old, new))

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1400, 'height': 900})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                page.route('**/common/preview/step_probe/**', lambda route: route.fulfill(
                    content_type='application/json',
                    body=json.dumps(_step_payload(route.request.url, base, state))))
                if neutralize:
                    page.route('**/common/js/media-preview.js*', served)
                page.goto(f"{BASE_URL.rstrip('/')}{apps[0][1]}", wait_until='networkidle',
                          timeout=PAGE_TIMEOUT_MS)
                page.evaluate(JS_STEP_CARD, [host_html, band_html, quiet_html])

                def shows(name: str, what: str, tab: str = '') -> bool:
                    """Attend que l'aperçu montre le témoin `name` (et l'onglet `tab`) ; sinon le dit."""
                    try:
                        page.wait_for_function(
                            """([name, tab]) => { const h = document.querySelector('#wamaStepProbe [data-card-preview]');
                                const img = h && h.querySelector('img');
                                return !!(img && img.src.split('/').pop() === name + '.png'
                                          && (!tab || h.querySelector('.wama-face-tab[data-side="' + tab + '"]'))); }""",
                            arg=[name, tab], timeout=8000)
                        return True
                    except Exception:
                        faults.append(f"{what} (vu {page.evaluate(JS_STEP_SHOWN)}, demandé {state['asked']})")
                        return False

                # En cours, aucune étape finie : son Entrée, demandée comme la face la plus avancée.
                if shows('i', "la card en cours ne montre pas son entrée"):
                    if 'latest' not in state['asked']:
                        faults.append(f"une card en cours ne demande pas sa face la plus avancée "
                                      f"(demandé {state['asked']})")
                    seen.append('entrée')
                # Sa première étape finit — la bande commune le dit : l'aperçu montre sa face.
                state['done'] = ['detect']
                page.evaluate(JS_STEP_ROWS, [{'key': 'detect', 'status': 'SUCCESS', 'duration_text': '3 s'},
                                             {'key': 'track', 'status': 'RUNNING'}])
                if shows('detect', "la première étape finie, l'aperçu ne montre pas sa face", 'detect'):
                    seen.append('Détection')
                if not faults:
                    # L'Entrée choisie à la main : l'étape suivante finit, elle reste, ses onglets
                    # se complètent.
                    page.locator('#wamaStepProbe [data-card-preview] .wama-face-tab[data-side="input"]'
                                 ).first.click(timeout=4000)
                    if shows('i', "l'onglet Entrée ne montre pas l'entrée"):
                        state['done'] = ['detect', 'track']
                        page.evaluate(JS_STEP_ROWS, [{'key': 'track', 'status': 'SUCCESS', 'duration_text': '5 s'},
                                                     {'key': 'blur', 'status': 'RUNNING'}])
                        if shows('i', "l'étape suivante finie, la face choisie n'a pas son onglet", 'track'):
                            now = page.evaluate(JS_STEP_SHOWN)
                            if now['bars'] != 1 or now['tabs'] != ['input', 'detect', 'track']:
                                faults.append(f"les onglets de la face choisie ne sont pas ceux des "
                                              f"étapes finies, une seule fois (vu {now})")
                            else:
                                seen.append('Entrée gardée, onglet Suivi')
                # La card finit : sa Sortie — d'une surface qui n'a rien publié pendant son calcul.
                state['done'], state['finished'] = ['detect', 'track', 'blur'], True
                page.evaluate("() => document.querySelectorAll('#wamaStepProbe .wama-card')"
                              ".forEach(card => card.setAttribute('data-status', 'SUCCESS'))")
                if shows('o', "la card finie ne montre pas sa Sortie"):
                    seen.append('Sortie')
                # … et la voisine, que personne n'a touchée : son suiveur s'était arrêté de lui-même
                # (rien de publié) — son état qui change rejoue quand même son aperçu.
                try:
                    page.wait_for_function(
                        "() => { const h = document.querySelector('#wamaStepProbe .wama-card[data-id=\"step2\"] "
                        "[data-card-preview]'); const img = h && h.querySelector('img');"
                        " return !!(img && img.src.split('/').pop() === 'o.png'); }", timeout=8000)
                    seen.append('Sortie de la voisine')
                except Exception:
                    faults.append("une card finie dont la surface n'a rien publié ne montre pas sa "
                                  f"Sortie sans geste (vu « {page.evaluate(JS_STEP_QUIET)} »)")
                if js_errors:
                    faults.append(f"JS en erreur : {' | '.join(js_errors)}")
                context.close()
            finally:
                browser.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if faults:
        return False, ' ; '.join(faults)
    return True, (f"l'aperçu d'une card en cours avance à chaque fin d'étape ({' → '.join(seen)}), "
                  f"faces demandées : {', '.join(state['asked'])}")


#: La ligne de job FICTIVE de l'échange, celle que la brique du chat bâtit d'un `job_progress`.
JS_CHAT_JOB = """(item) => {
    const root = document.querySelector('[data-wama-chat]');
    const chat = root && root._wamaChat;
    if (!chat || !chat.appendJobs) return false;
    chat.appendJobs([{family: 'during_probe', id: 1, status: 'RUNNING', progress: 12,
                      terminal: false, ok: false, label: 'élément témoin', preview_url: item,
                      page_url: '/smoke/app/'}]);
    return true;
}"""

JS_CHAT_JOB_FACES = """() => {
    const host = document.querySelector('.wama-assistant-job .wama-assistant-job-preview');
    if (!host) return null;
    const img = host.querySelector('img');
    const tabs = Array.from(host.querySelectorAll('.wama-face-tab')).map(b => b.getAttribute('data-side'));
    return {src: img ? img.src : '', tabs: tabs};
}"""

#: Où MÈNE la ligne d'un job de l'échange (2026-12-26, Fabien : « à la fin du process, il n'y a
#: jamais de lien pour rediriger vers la card ou télécharger le fichier ») : son nom, lien vers la
#: page de sa card ; sous son aperçu, ce que son ⬇ offre puis cette page — `under` : la zone des liens
#: est SOUS l'aperçu, dans la même ligne (tout groupé au même endroit).
JS_CHAT_JOB_LINKS = """() => {
    const row = document.querySelector('.wama-assistant-job');
    if (!row) return null;
    const path = a => a.getAttribute('href') || '';
    const name = row.querySelector('.wama-assistant-job-name a');
    const zone = row.querySelector('.wama-assistant-job-links');
    const host = row.querySelector('.wama-assistant-job-preview');
    const links = zone ? Array.from(zone.querySelectorAll('a')).map(
        a => ({text: a.textContent.trim(), href: path(a), file: a.hasAttribute('download')})) : [];
    return {name: name ? path(name) : '', links: links, shown: !!zone && !zone.hidden,
            under: !!(zone && host) && zone.getBoundingClientRect().top >= host.getBoundingClientRect().bottom - 1};
}"""


def chat_job_links_fault(state, done: bool) -> str:
    """'' si la ligne d'un job mène où elle doit, sinon ce qui cloche. En cours : son nom et « Ouvrir
    dans l'app » mènent à la page de sa card, aucun téléchargement. Terminée : ce que son ⬇ offre
    d'abord (un vrai téléchargement), puis la page — sous l'aperçu."""
    if not state:
        return "la ligne de job n'est pas à l'écran"
    page_links = [link for link in state['links'] if not link['file']]
    files = [link for link in state['links'] if link['file']]
    if state['name'] != '/smoke/app/':
        return f"le nom de la ligne ne mène pas à la page de sa card (vu « {state['name']} »)"
    if [link['href'] for link in page_links] != ['/smoke/app/'] or not state['shown']:
        return f"la ligne n'offre pas d'ouvrir la page de sa card (vu {state['links']})"
    if not done:
        return f"un téléchargement est offert avant la fin ({files})" if files else ''
    if [link['href'] for link in files] != ['/smoke/item/1/download/']:
        return f"terminée, la ligne n'offre pas le téléchargement de son résultat (vu {state['links']})"
    if state['links'][0] is not files[0]:
        return "le téléchargement ne vient pas avant le lien de la page"
    if not state['under']:
        return "les liens ne sont pas sous l'aperçu de la ligne"
    return ''


def check_chat_job_faces(neutralize: bool | str = False):
    """Les FACES d'un élément dans l'ÉCHANGE de l'assistant (2026-10-28, Fabien : « intégrer la
    preview dans l'échange avec l'assistant pour avoir le rendu preview — entrée/during/
    comparaison/sortie »). Sur l'accueil, la brique du chat bâtit la ligne d'un job fictif EN COURS
    (`appendJobs`, la même que pour un vrai tour) ; son aperçu et son suivi sont servis par la page.
    La ligne doit montrer la face Pendant avec ses onglets, sans geste, puis la Sortie quand le
    suivi dit l'élément terminé. Et elle MÈNE quelque part (2026-12-26) : son nom et « Ouvrir dans
    l'app » à la page de sa card, puis, terminée, le téléchargement de son résultat sous l'aperçu
    (`chat_job_links_fault`). `neutralize` : la brique du chat servie SANS le montage des faces
    (`True`), ou sans ses liens (`'links'`) — les contre-épreuves, qui doivent échouer. (ok, détail)."""
    import json
    import shutil

    from django.conf import settings
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    apps = list(discoverable_apps())
    token = _test_session_key(apps[0][0]) if apps else None
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    folder, base = _witness_folder(token, 'smoke_preview_during')
    _in_plain_thread(_during_witnesses, folder)
    state = {'running': True, 'turns': 0}
    faults, seen = [], []

    def jobs(route):
        done = not state['running']
        route.fulfill(content_type='application/json', body=json.dumps({'jobs': [{
            'family': 'during_probe', 'id': 1, 'status': 'SUCCESS' if done else 'RUNNING',
            'progress': 100 if done else 40, 'terminal': done, 'ok': done,
            'label': 'élément témoin', 'preview_url': _DURING_ITEM, 'page_url': '/smoke/app/',
            **({'downloads': [{'label': 'Résultat', 'url': '/smoke/item/1/download/'}]} if done else {})}]}))

    def chat_script(route):
        response = route.fetch()
        body = response.text()
        # Une contre-épreuve dont la règle n'est plus dans la brique ne retire rien : elle le DIT
        # (comme `check_preview_step_end`), au lieu de rendre un vert ou un rouge qui ne prouve rien.
        rule = ('paintJobLinks(row, job);' if neutralize == 'links'
                else 'this.mountFaces(row, job);' if neutralize else '')
        if rule and rule not in body:
            faults.append(f"contre-épreuve « {neutralize} » : la règle à retirer n'est plus dans la brique")
        if rule:
            body = body.replace(rule, '')
        route.fulfill(response=response, body=body)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1400, 'height': 900})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                page.route(f'**{_DURING_ITEM}**', lambda route: route.fulfill(
                    content_type='application/json',
                    body=json.dumps(_during_payload(route.request.url, base, state))))
                page.route('**/api/ai-chat/jobs/**', jobs)
                page.route('**/wama-assistant-chat.js*', chat_script)
                page.goto(f"{BASE_URL.rstrip('/')}/", wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
                if not page.evaluate(JS_CHAT_JOB, _DURING_ITEM):
                    faults.append("l'accueil n'a pas de chat de l'assistant monté")
                else:
                    try:
                        page.wait_for_function(
                            "() => { const h = document.querySelector('.wama-assistant-job-preview');"
                            " const img = h && h.querySelector('img');"
                            " return !!(img && img.src.indexOf('/smoke_preview_during/p') >= 0); }",
                            timeout=8000)
                        now = page.evaluate(JS_CHAT_JOB_FACES)
                        seen.append(f"Pendant {now['tabs']}")
                        if 'input' not in now['tabs'] or 'during' not in now['tabs']:
                            faults.append(f"la face Pendant de l'échange n'a pas ses onglets ({now})")
                        fault = chat_job_links_fault(page.evaluate(JS_CHAT_JOB_LINKS), done=False)
                        if fault:
                            faults.append(f"en cours : {fault}")
                    except Exception:
                        faults.append(f"la ligne de job ne montre pas sa face Pendant "
                                      f"(vu {page.evaluate(JS_CHAT_JOB_FACES)})")
                    if not faults:
                        state['running'] = False
                        try:
                            page.wait_for_function(
                                "() => { const h = document.querySelector('.wama-assistant-job-preview');"
                                " const img = h && h.querySelector('img');"
                                " return !!(img && img.src.indexOf('/smoke_preview_during/o.png') >= 0); }",
                                timeout=12000)
                            now = page.evaluate(JS_CHAT_JOB_FACES)
                            seen.append(f"Sortie {now['tabs']}")
                            if 'output' not in now['tabs']:
                                faults.append(f"la Sortie de l'échange n'a pas son onglet ({now})")
                            fault = chat_job_links_fault(page.evaluate(JS_CHAT_JOB_LINKS), done=True)
                            if fault:
                                faults.append(f"terminée : {fault}")
                            else:
                                seen.append('téléchargement et page de la card sous l’aperçu')
                        except Exception:
                            faults.append(f"l'élément terminé, la ligne ne passe pas à sa Sortie "
                                          f"(vu {page.evaluate(JS_CHAT_JOB_FACES)})")
                if js_errors:
                    faults.append(f"JS en erreur : {' | '.join(js_errors)}")
                context.close()
            finally:
                browser.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if faults:
        return False, ' ; '.join(faults)
    return True, (f"la ligne de job de l'échange montre les faces de son élément : "
                  f"{' → '.join(seen)}, {state['turns']} tours servis")


#: Les lignes de l'échange, dans l'ordre où elles se LISENT : question, outils, réponse, attente.
JS_CHAT_LINES = """() => {
    const root = document.querySelector('[data-wama-chat]');
    const chat = root && root._wamaChat;
    if (!chat) return null;
    return Array.from(chat.feed.children).filter(e => e.offsetParent).map(e => {
        const waiting = e.querySelector('.wama-assistant-waiting');
        const kind = waiting ? 'attente' : e.classList.contains('wama-assistant-steps') ? 'outil'
            : e.classList.contains('wama-assistant-line-user') ? 'question' : 'réponse';
        return kind + ' : ' + e.textContent.trim().replace(/\\s+/g, ' ');
    });
}"""


def check_chat_reopened(neutralize: bool = False):
    """Une discussion ROUVERTE pendant une réponse remontre ce que l'assistant a déjà écrit
    (2026-12-26, Fabien : « je change de page, je perds le dernier message qu'il m'a envoyé »). Le fil
    est relu par la voie des autres pages (`loadThread` sur la route du fil), servie ici : un tour
    qui court, avec son premier message et un outil joué ; il écrit la suite ; il finit. À chaque
    temps, l'échange se lit dans l'ordre, sans rien répéter. `neutralize` : la brique servie sans ce
    rappel — la contre-épreuve, qui doit échouer. (ok, détail)."""
    import json

    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    apps = list(discoverable_apps())
    token = _test_session_key(apps[0][0]) if apps else None
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    question = {'type': 'user', 'content': 'question témoin'}

    def running(said, tools):
        return [{'type': 'running', 'content': question['content'], 'doing': 'depuis 2 min', 'said': said,
                 'steps': [{'tool': tool, 'ok': True, 'result': {}} for tool in tools]}]

    served = {'entries': running('Je regarde.', ['outil_un'])}
    faults, seen = [], []

    def chat_script(route):
        response = route.fetch()
        body = response.text()
        if neutralize:
            if 'showShown(running);' not in body:
                faults.append("contre-épreuve : la règle à retirer n'est plus dans la brique")
            body = body.replace('showShown(running);', '').replace('showShown(still);', '')
        route.fulfill(response=response, body=body)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1400, 'height': 900})
            context.add_cookies(_cookie(token))
            page = context.new_page()
            js_errors = []
            page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
            page.route('**/wama-assistant-chat.js*', chat_script)
            page.route('**/api/ai-chat/thread/**', lambda route: route.fulfill(
                content_type='application/json',
                body=json.dumps({'thread': '', 'title': 'témoin', **served})))
            page.goto(f"{BASE_URL.rstrip('/')}/", wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
            if not page.evaluate("() => { const r = document.querySelector('[data-wama-chat]');"
                                 " const chat = r && r._wamaChat; if (!chat) return false;"
                                 " chat.cfg.threadEl = ''; chat.loadThread(); return true; }"):
                faults.append("l'accueil n'a pas de chat de l'assistant monté")

            def expect(what, kinds, text):
                if faults:
                    return
                try:
                    page.wait_for_function(
                        "([kinds, text]) => { const lines = (" + JS_CHAT_LINES + ")() || [];"
                        " return lines.map(l => l.split(' : ')[0]).join() === kinds.join()"
                        "   && lines.join('|').includes(text); }", arg=[kinds, text], timeout=9000)
                    seen.append(what)
                except Exception:
                    faults.append(f"{what} : vu {page.evaluate(JS_CHAT_LINES)}")

            expect("rouverte, le premier message y est", ['question', 'outil', 'réponse', 'attente'],
                   'Je regarde.')
            served['entries'] = running('Je regarde. Trois photos.', ['outil_un', 'outil_deux'])
            expect("la suite s'y écrit", ['question', 'outil', 'outil', 'réponse', 'attente'],
                   'Trois photos.')
            served['entries'] = [question, {'type': 'assistant', 'content': 'Voici le résultat.'}]
            expect("finie, le fil la remplace", ['question', 'réponse'], 'Voici le résultat.')
            if js_errors:
                faults.append(f"JS en erreur : {' | '.join(js_errors)}")
            context.close()
        finally:
            browser.close()
    if faults:
        return False, ' ; '.join(faults)
    return True, f"une discussion rouverte pendant une réponse : {' → '.join(seen)}"


#: Les cards filles FICTIVES d'un lot lancé, et l'aperçu commun de chacune.
_BATCH_CHILD = '/common/preview/during_probe/{}/'


def _chat_batch(state) -> dict:
    """Le lot fictif tel que le sert `tool_api.batch_progress` : ses deux filles, la barre de sa
    card mère (terminées / total), le ZIP dès un résultat."""
    items = [{'id': k, 'label': f'fille {k}', 'status': 'SUCCESS' if k in state['done'] else 'RUNNING',
              'progress': 100 if k in state['done'] else 30, 'terminal': k in state['done'],
              'ok': k in state['done'], 'error': None, 'preview_url': _BATCH_CHILD.format(k)}
             for k in (1, 2)]
    done = len(state['done'])
    return {'kind': 'batch', 'family': 'during_probe', 'id': 7, 'label': 'lot témoin',
            'status': 'SUCCESS' if done == 2 else 'RUNNING', 'terminal': done == 2, 'ok': done == 2,
            'total': 2, 'counts': {'success': done, 'running': 2 - done, 'failure': 0, 'pending': 0},
            'progress': 50 * done, 'items': items,
            'download_url': '/smoke/batch/7/download/' if done else '', 'page_url': '/'}


def _chat_batch_face(url: str, base: str, state: dict) -> dict:
    """La face d'une fille : sa Sortie une fois finie, son Entrée avant."""
    child = int(url.split('/during_probe/')[1].split('/')[0])
    done = child in state['done']
    sides = {'has_input': True, 'has_output': done}
    if 'side=output' in url and done or ('side=' not in url and done):
        return {'url': f'{base}o.png', 'mime_type': 'image/png', 'name': f'sortie {child}',
                'side': 'output', 'sides': sides}
    return {'url': f'{base}i.png', 'mime_type': 'image/png', 'name': f'entrée {child}',
            'side': 'input', 'sides': sides}


JS_CHAT_BATCH = """(row) => {
    const root = document.querySelector('[data-wama-chat]');
    const chat = root && root._wamaChat;
    if (!chat || !chat.appendJobs) return false;
    chat.appendJobs([row]);
    return true;
}"""

JS_CHAT_BATCH_STATE = """() => {
    const row = document.querySelector('.wama-assistant-batch');
    if (!row) return null;
    const host = row.querySelector('.wama-assistant-job-preview');
    const img = host && host.querySelector('img');
    const zip = row.querySelector('.wama-assistant-batch-zip');
    return {child: row.querySelector('.wama-assistant-batch-child').value,
            progress: row.querySelector('.progress-text').textContent,
            src: img ? img.src : '',
            tabs: Array.from(host.querySelectorAll('.wama-face-tab')).map(b => b.getAttribute('data-side')),
            follow: !row.querySelector('.wama-assistant-batch-follow').hidden,
            zip: zip.hidden ? '' : zip.getAttribute('href')};
}"""


def check_chat_batch(neutralize: bool = False):
    """Un LOT lancé dans l'ÉCHANGE de l'assistant (2026-11-05, Fabien : « mettre à jour la barre de
    progression de lot et à la fin de chaque card fille remplacer la preview par la suivante, en
    laissant un lien de téléchargement et d'accès aux cards […] sans surcharger le fil »). Sur
    l'accueil, la brique du chat bâtit la ligne d'un lot fictif (`appendJobs`) ; son suivi et
    l'aperçu de ses filles sont servis par la page. Une fille finit : l'aperçu UNIQUE passe sur sa
    Sortie (onglets compris), la barre avance ; la visionneuse ouverte d'un double-clic passe d'une
    fille à l'autre (←), la liste du chat la suit et le suivi s'arrête ; le lot fini, son ZIP.
    `neutralize` : la brique servie SANS le remplacement par la dernière fille finie — la
    contre-épreuve, qui doit échouer. (ok, détail)."""
    import json
    import shutil

    from django.conf import settings
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    apps = list(discoverable_apps())
    token = _test_session_key(apps[0][0]) if apps else None
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    folder, base = _witness_folder(token, 'smoke_preview_during')
    _in_plain_thread(_during_witnesses, folder)
    state = {'done': set()}
    faults, seen = [], []

    def chat_script(route):
        response = route.fetch()
        body = response.text()
        if neutralize:
            body = body.replace('this.showChild(row, latestChild(batch), true);', '')
        route.fulfill(response=response, body=body)

    def wait_state(test: str, what: str, timeout=12000):
        try:
            page.wait_for_function(f"() => {{ const s = ({JS_CHAT_BATCH_STATE})(); return !!(s && ({test})); }}",
                                   timeout=timeout)
            now = page.evaluate(JS_CHAT_BATCH_STATE)
            seen.append(f"{what} {now['progress']}")
            return now
        except Exception:
            faults.append(f"{what} (vu {page.evaluate(JS_CHAT_BATCH_STATE)})")
            return None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1400, 'height': 900})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)[:160]))
                page.route('**/common/preview/during_probe/**', lambda route: route.fulfill(
                    content_type='application/json',
                    body=json.dumps(_chat_batch_face(route.request.url, base, state))))
                page.route('**/api/ai-chat/jobs/**', lambda route: route.fulfill(
                    content_type='application/json', body=json.dumps({'jobs': [_chat_batch(state)]})))
                page.route('**/wama-assistant-chat.js*', chat_script)
                page.goto(f"{BASE_URL.rstrip('/')}/", wait_until='networkidle', timeout=PAGE_TIMEOUT_MS)
                if not page.evaluate(JS_CHAT_BATCH, _chat_batch(state)):
                    faults.append("l'accueil n'a pas de chat de l'assistant monté")
                else:
                    wait_state("s.child === '1' && s.src.indexOf('/smoke_preview_during/i.png') >= 0",
                               "rien de fini : la première fille qui tourne, sur son Entrée")
                    state['done'].add(2)
                    now = wait_state("s.child === '2' && s.src.indexOf('/smoke_preview_during/o.png') >= 0"
                                     " && s.progress === '1/2'",
                                     "une fille finit : l'aperçu passe sur SA Sortie, la barre avance")
                    if now and 'output' not in now['tabs']:
                        faults.append(f"la Sortie de la fille n'a pas ses onglets ({now})")
                    if not faults:
                        page.dblclick('.wama-assistant-batch .wama-assistant-job-preview img', timeout=4000)
                        counter = "document.querySelector('#wamaMediaPreviewModal.show .wama-preview-counter')"
                        try:
                            page.wait_for_function(f"() => {{ const c = {counter}; return c && c.textContent.trim() === '2 / 2'; }}",
                                                   timeout=8000)
                            page.keyboard.press('ArrowLeft')
                            page.wait_for_function(f"() => {{ const c = {counter}; return c && c.textContent.trim() === '1 / 2'; }}",
                                                   timeout=8000)
                            seen.append('visionneuse 2 / 2 → 1 / 2')
                        except Exception:
                            faults.append("la visionneuse ouverte du lot ne passe pas d'une fille à l'autre")
                        wait_state("s.child === '1' && s.follow",
                                   "la liste du chat suit la visionneuse, le suivi s'arrête", timeout=6000)
                        _close(page)
                    state['done'].add(1)
                    wait_state("s.progress === '2/2' && s.zip", "le lot fini : sa barre pleine et son ZIP")
                if js_errors:
                    faults.append(f"JS en erreur : {' | '.join(js_errors)}")
                context.close()
            finally:
                browser.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if faults:
        return False, ' ; '.join(faults)
    return True, f"le lot de l'échange : {' → '.join(seen)}"


#: L'onglet d'une étape dans l'APERÇU d'une card : les briques que la page y pose, telles qu'on les voit.
_FACE_BRICKS_JS = """([pk, step]) => {
    const card = [.../* every pane */ document.querySelectorAll('.wama-card[data-id="' + pk + '"]:not(.is-batch)')]
        .find(c => c.offsetParent);
    if (!card) return null;
    const tab = card.querySelector('.wama-face-tab[data-side="' + step + '"]');
    const face = card.querySelector('.wama-bricks-face');
    const stage = face && face.querySelector('.wama-bricks-face-stage');
    const slots = face ? [...face.querySelectorAll('.wama-bricks-face-slot')] : [];
    return {tab: !!tab, active: !!(tab && tab.classList.contains('is-active')), face: !!face,
            slots: slots.length,
            filled: slots.filter(s => s.childElementCount || s.textContent.trim()).length,
            said: stage ? stage.textContent.trim().slice(0, 140) : ''};
}"""


def face_brick_surfaces() -> list:
    """`[(surface, {étape: [briques]})]` — les surfaces à témoin qui posent des briques dans l'onglet
    d'une étape (`BrickSlot.face`). Lu des déclarations : aucune app nommée."""
    from .ui_smoke_surfaces import witness_surfaces
    found = []
    for surface in witness_surfaces()[0]:
        faces = {}
        for slot in surface.slots:
            if slot.face:
                faces.setdefault(slot.face, []).append(slot.brick)
        if faces:
            found.append((surface, faces))
    return found


def check_face_bricks(surface, faces, page_hook=None):
    """Les briques qu'une page pose dans l'onglet d'une étape se montent dans l'APERÇU de la card
    (2026-12-24, Fabien : « je ne comprends pas l'onglet séparation des pistes qui ne montre rien.
    Ouvrir, ouvre un json ») — (ok, détail).

    Le témoin de la surface, avec le fichier de sortie de chaque étape concernée (un témoin, posé
    ici s'il manque : c'est lui qui fait exister l'onglet). Dans la page de l'app : le clic sur
    l'onglet de l'étape, dans la card, monte les briques déclarées (une zone par brique, remplie) à
    la place du fichier de l'étape — la route de données de la page est lue pour de bon.
    `page_hook(page)` : posé avant l'ouverture (la contre-épreuve y réécrit un fichier servi)."""
    from django.core.files.base import ContentFile
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.services.process_pipeline import pipeline_of
    from .ui_smoke import _deplier_autour, _drop_new_sessions, _session_keys, _test_account_id
    from .ui_smoke_surfaces import mount_witness, witness_guard

    app = surface.app
    path = next((p for label, p, _key in discoverable_pages() if label == app), f'/{app}/')
    token, uid = _test_session_key(app), _test_account_id(app)
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible")
    sessions_before = _session_keys()
    steps, faults = [], []
    with witness_guard(surface, 'face_bricks') as cleaned:
        try:
            item = surface.model_class().objects.get(pk=mount_witness(surface, uid))
            pipeline = pipeline_of(item)
            for step in faces:
                spec = pipeline.spec(step) if pipeline is not None else None
                field = next(iter(spec.outputs), None) if spec is not None else None
                if field is None:
                    raise SkipScenario(f"« {step} » : aucune sortie déclarée, l'onglet n'existe pas")
                if not getattr(getattr(item, field), 'name', ''):
                    getattr(item, field).save(f'wama_temoin_face_{surface.key}_{step}.json',
                                              ContentFile(b'{}'), save=False)
                    item.save(update_fields=[field])
            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    context.add_cookies(_cookie(token))
                    page = context.new_page()
                    page.set_default_timeout(15000)
                    errors = []
                    page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                    if page_hook:
                        page_hook(page)
                    page.goto(BASE_URL.rstrip('/') + path, wait_until='load', timeout=PAGE_TIMEOUT_MS)
                    selector = f'.wama-card[data-id="{item.pk}"]'
                    page.wait_for_selector(selector, state='attached', timeout=30000)
                    _deplier_autour(page, selector)
                    for step, bricks in faces.items():
                        tab = f'{selector} .wama-face-tab[data-side="{step}"]'
                        try:
                            page.wait_for_selector(tab, timeout=20000)
                        except Exception:
                            faults.append(f"« {step} » : la card n'a pas l'onglet de l'étape "
                                          f"({page.evaluate(_FACE_BRICKS_JS, [item.pk, step])})")
                            continue
                        page.locator(tab).first.click()
                        try:
                            page.wait_for_function(
                                """([pk, step, n]) => { const c = [...document.querySelectorAll(
                                       '.wama-card[data-id="' + pk + '"]:not(.is-batch)')].find(e => e.offsetParent);
                                   const s = c ? [...c.querySelectorAll('.wama-bricks-face .wama-bricks-face-slot')] : [];
                                   return s.length >= n && s.every(e => e.childElementCount || e.textContent.trim()); }""",
                                arg=[item.pk, step, len(bricks)], timeout=20000)
                        except Exception:
                            pass
                        seen = page.evaluate(_FACE_BRICKS_JS, [item.pk, step])
                        if not (seen and seen['face'] and seen['slots'] == len(bricks)
                                and seen['filled'] == len(bricks) and seen['active']
                                and 'indisponible' not in seen['said']):
                            faults.append(f"« {step} » : l'onglet de la card ne monte pas "
                                          f"{', '.join(bricks)} ({seen})")
                        else:
                            steps.append(f"onglet « {step} » de la card : {', '.join(bricks)} "
                                         f"monté{'s' if len(bricks) > 1 else ''}")
                    if errors:
                        faults.append(f"erreurs JS {errors[:3]}")
                finally:
                    browser.close()
        finally:
            _drop_new_sessions(sessions_before)
    if cleaned:
        steps.append(f"{_total_nettoye(cleaned)} objet(s) de montage retiré(s)")
    if faults:
        return False, ' ; '.join(faults)
    return True, ' → '.join(steps)


#: Les objets témoins du geste 3D : nom de fichier → type. Trois sont lus par la visionneuse, le
#: quatrième (USD) ne l'est pas — il garde le lien « Ouvrir ». Le premier porte un TITRE qui finit par un point et
#: un chiffre : « Renard - TRELLIS.2 » ne s'ouvrait pas (2026-12-31).
_OBJECT_TITLES = {1: 'Cube - TRELLIS.2'}
_OBJECT_FILES = {1: ('cube.glb', 'model/gltf-binary'), 2: ('cube.stl', 'model/stl'),
                 3: ('nuage.ply', 'model/ply'), 4: ('objet.usdz', 'model/vnd.usdz+zip')}
_OBJECT_ITEM = '/common/preview/object_probe/'

JS_OBJECT_CARDS = """(hosts) => {
    const pane = document.createElement('div');
    pane.className = 'tab-pane active';
    pane.id = 'wamaObjectProbe';
    pane.style.cssText = 'position:fixed;left:25%;top:70px;width:420px;z-index:1040;background:#234;padding:8px;';
    pane.innerHTML = hosts.map((h, i) =>
        `<div class="wama-card" data-id="object${i + 1}" data-status="SUCCESS">${h}</div>`).join('');
    document.body.prepend(pane);
}"""

#: Ce que montre chaque card : son image (les pixels ÉCLAIRÉS — plus clairs que la grille du sol, sinon
#: un objet noir ou absent passerait pour dessiné), ses vues vivantes, son lien.
JS_OBJECT_STATE = """async () => {
    const out = {};
    for (const card of document.querySelectorAll('#wamaObjectProbe .wama-card')) {
        const img = card.querySelector('.wama-object3d > img');
        let painted = 0;
        if (img && img.src) {
            await img.decode();
            const c = document.createElement('canvas');
            c.width = img.naturalWidth; c.height = img.naturalHeight;
            const g = c.getContext('2d');
            g.drawImage(img, 0, 0);
            const px = g.getImageData(0, 0, c.width, c.height).data;
            for (let i = 0; i < px.length; i += 4)
                if (px[i + 3] > 200 && Math.min(px[i], px[i + 1], px[i + 2]) > 110) painted += 1;
        }
        const frame = card.querySelector('.wama-object3d');
        out[card.dataset.id] = {painted: painted, src: img ? img.src.length + img.src.slice(-60) : '',
            live: card.querySelectorAll('.wama-object3d canvas').length,
            link: !!card.querySelector('.wama-object3d a'), height: frame ? frame.clientHeight : 0,
            selected: card.dataset.clicked || ''};
    }
    return out;
}"""


def object_cards_fault(state: dict, live=()) -> str:
    """Le défaut des cards d'objets 3D, '' s'il n'y en a pas ; `live` : celles qui doivent vivre."""
    for card in ('object1', 'object2', 'object3'):
        seen = state.get(card) or {}
        if (seen.get('painted') or 0) < 10:
            return f"{card} : objet absent ou noir dans la card ({seen})"
        if seen.get('live') != (1 if card in live else 0):
            return f"{card} : {seen.get('live')} vue(s) vivante(s), attendu {int(card in live)}"
    if not (state.get('object4') or {}).get('link'):
        return "format non lu : le lien « Ouvrir » a disparu"
    return ''


def check_preview_object3d(shot: str = ''):
    """L'objet 3D se voit DANS la card (2026-12-27) : une image par card, un seul objet vivant à la
    fois, sous la souris ; on l'oriente sans sélectionner la card ; le double-clic ouvre toujours la
    visionneuse. Éléments fictifs servis par la page. (ok, détail)."""
    import json
    import re
    import shutil

    from playwright.sync_api import sync_playwright

    from .nightly_tests import SkipScenario
    from .ui_smoke import witness_geometry
    from .ui_smoke_accounts import GL_ARGS

    apps = list(discoverable_apps())
    token = _test_session_key(apps[0][0]) if apps else None
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    folder, base = _witness_folder(token, 'smoke_preview_object3d')
    os.makedirs(folder, exist_ok=True)
    contents = {'cube.glb': witness_glb(animated=False), 'cube.stl': witness_geometry('.stl'),
                'nuage.ply': witness_geometry('.points.ply'), 'objet.usdz': b'PK'}
    for name, data in contents.items():
        with open(os.path.join(folder, name), 'wb') as out:
            out.write(data)

    def served(route):
        pk = int(re.search(r'object_probe/(\d+)/', route.request.url).group(1))
        name, mime = _OBJECT_FILES[pk]
        route.fulfill(content_type='application/json', body=json.dumps(
            {'url': base + name, 'mime_type': mime, 'name': _OBJECT_TITLES.get(pk, name), 'side': 'output',
             'sides': {'has_input': False, 'has_output': True}}))

    faults = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=GL_ARGS)
            try:
                context = browser.new_context(viewport={'width': 1400, 'height': 1200})
                context.add_cookies(_cookie(token))
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)[:160]))
                page.route(f'**{_OBJECT_ITEM}**', served)
                page.goto(f"{BASE_URL.rstrip('/')}{apps[0][1]}", wait_until='networkidle',
                          timeout=PAGE_TIMEOUT_MS)
                page.mouse.move(5, 5)
                hosts = [_in_plain_thread(_card_host_html, 'object_probe', pk) for pk in _OBJECT_FILES]
                page.evaluate(JS_OBJECT_CARDS, hosts)

                def state_of(live=(), wait_ms=15000):
                    for _ in range(wait_ms // 300):
                        state = page.evaluate(JS_OBJECT_STATE)
                        fault = object_cards_fault(state, live)
                        if not fault:
                            break
                        page.wait_for_timeout(300)
                    return state, fault

                def step(what, fault):
                    if fault:
                        faults.append(f'{what} : {fault}')

                drawn, fault = state_of()
                step('à l’arrivée', fault)
                if shot:
                    page.screenshot(path=shot)
                if not faults:
                    first = page.locator('[data-id="object1"] .wama-object3d')
                    second = page.locator('[data-id="object2"] .wama-object3d')
                    first.hover()
                    step('sous la souris', state_of(('object1',))[1])
                    page.evaluate("""() => { const c = document.querySelector('[data-id="object1"]');
                        c.addEventListener('click', () => { c.dataset.clicked = 'oui'; }); }""")
                    box = first.bounding_box()
                    x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
                    page.mouse.move(x, y)
                    page.mouse.down()
                    page.mouse.move(x + 90, y + 10, steps=6)
                    page.mouse.up()
                    if shot:
                        page.screenshot(path=shot.replace('.png', '_live.png'))
                    if page.evaluate(JS_OBJECT_STATE)['object1']['selected']:
                        faults.append("orienter l'objet sélectionne la card")
                    second.hover()
                    state, fault = state_of(('object2',))
                    step('d’une card à l’autre', fault)
                    if state['object1']['src'] == drawn['object1']['src']:
                        faults.append("l'image ne garde pas l'angle laissé")
                    if state['object1']['height'] != drawn['object1']['height']:
                        faults.append("la card change de hauteur quand l'objet s'anime")
                    page.mouse.move(5, 5)
                    step('souris partie', state_of()[1])
                    first.dblclick()
                    try:
                        page.wait_for_selector('#wamaMediaPreviewModal.show [data-wama-3d] canvas', timeout=15000)
                    except Exception:
                        faults.append("le double-clic n'ouvre pas la visionneuse sur l'objet")
                    _close(page)
                if errors:
                    faults.append(f"JS en erreur : {' | '.join(errors)}")
            finally:
                browser.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if faults:
        return False, ' ; '.join(faults)
    return True, ("GLB, STL et nuage de points dessinés dans leur card, un format non lu garde son lien ; "
                  "sous la souris un seul objet vivant, d'une card à l'autre ; orienter ne sélectionne pas ; "
                  "l'image garde l'angle laissé, la card sa hauteur ; double-clic → visionneuse")


def register_preview_scenarios():
    """Enregistre un scénario `<app>.preview` par app disposant d'un index, la matrice de mise
    en page de la visionneuse (`common.preview_layout`) et ses gestes de navigation
    (`common.preview_navigation`) — aucun GPU."""
    from wama.common.services.nightly_tests import register

    register(
        id="common.preview_layout", app="common", stage="ui",
        description=("Visionneuse : la bascule des faces (Entrée | … | Sortie) est AU-DESSUS de l'aperçu, "
                     "sans le recouvrir, pour chaque nature de fichier (image, vidéo, audio, PDF, "
                     "texte, Comparer), à sa taille et à tout l'écran, sur deux tailles d'écran ; "
                     "les flèches de navigation ne le recouvrent pas non plus"),
        run=lambda ctx: check_preview_layout(),
        timeout_s=240, vram_gb=0.0,
    )
    register(
        id="common.preview_object3d", app="common", stage="ui",
        description=("Card : un objet 3D s'y voit sans ouvrir la visionneuse — une image par card, un seul "
                     "objet vivant à la fois, sous la souris ; l'orienter ne sélectionne pas la card ; un "
                     "format non lu garde son lien — éléments fictifs servis par la page"),
        run=lambda ctx: check_preview_object3d(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="common.preview_navigation", app="common", stage="ui",
        description=("Visionneuse : ←/→ parcourent les fichiers d'un élément puis passent à la card "
                     "voisine, ↑/↓ sautent de card en card, la face regardée est gardée ; idem au "
                     "gestionnaire de fichiers et dans une galerie (surcouche plein écran comprise), "
                     "sans flèche détournée d'une visionneuse à l'autre"),
        run=lambda ctx: check_preview_navigation(),
        timeout_s=240, vram_gb=0.0,
    )
    register(
        id="common.preview_time_zone", app="common", stage="ui",
        description=("Zone temporelle sous l'aperçu d'une card : repliée elle ne lit rien ; dépliée, "
                     "la ligne complète et la piste principale sous le média, une autre piste à la "
                     "demande — des mesures montrées, l'axe les tient pour entendues ; clic, Ctrl+clic, Maj+clic et la case d'un segment posent la "
                     "sélection de l'axe, que la boucle parcourt ; la ligne complète la lève ; les "
                     "gestes de la card (masquer, scinder, fusionner, nommer) s'offrent selon la "
                     "sélection, sont postés et la ligne relue ; défaire, rétablir et tout défaire "
                     "se font au bout de la ligne de la piste et au clavier ; la lecture "
                     "saute un segment masqué et la zone dit la coupe ; un segment s'extrait en "
                     "card fille ou unitaire depuis son menu — "
                     "élément fictif servi par la page, aucun traitement"),
        run=lambda ctx: check_preview_time_zone(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="common.preview_speed_modes", app="common", stage="ui",
        description=("Modes de la piste de vitesse sous l'aperçu d'une card (2026-12-10) : en Lecture "
                     "la courbe mène, le transport dit la vitesse qu'elle donne et le média la joue ; "
                     "toucher la vitesse du transport prend la consigne et passe la piste en Off "
                     "(posté, dit) ; en Offset la consigne multiplie la courbe, rien n'est posté ; en "
                     "Touch une passe en lecture écrit la vitesse du transport ; puis copier et coller "
                     "l'automation (2026-12-13 : bouton de la piste, presse-papier commun, Ctrl+V) — "
                     "élément fictif servi par la page, aucun traitement"),
        run=lambda ctx: check_preview_time_zone(speed=True),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="common.preview_during", app="common", stage="ui",
        description=("Card et visionneuse : une card EN ATTENTE montre son entrée, lancée elle montre "
                     "ce qui se construit ; la visionneuse s'ouvre sur la face Pendant, chaque nouveau "
                     "partiel s'y affiche sans geste, et l'élément terminé elle passe d'elle-même à "
                     "sa Sortie — élément fictif servi par la page, aucun traitement"),
        run=lambda ctx: check_preview_during(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="common.preview_step_end", app="common", stage="ui",
        description=("Card : l'aperçu AVANCE à chaque fin d'étape — une card en cours montre son "
                     "entrée, puis la face de l'étape qui vient de finir (bande d'étapes commune) ; "
                     "une face choisie à la main reste, ses onglets se complètent ; finie, sa Sortie "
                     "— élément fictif servi par la page, aucun traitement"),
        run=lambda ctx: check_preview_step_end(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="common.preview_chat_job", app="common", stage="ui",
        description=("Échange de l'assistant : la ligne d'un job EN COURS montre la face Pendant de son "
                     "élément avec ses onglets, sans geste, puis sa Sortie quand il se termine — "
                     "job et élément fictifs servis par la page, aucun traitement"),
        run=lambda ctx: check_chat_job_faces(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="common.chat_reopened", app="common", stage="ui",
        description=("Échange de l'assistant : une discussion rouverte pendant une réponse remontre ce "
                     "que l'assistant a déjà écrit et les outils joués, au-dessus de l'attente ; la "
                     "suite s'y ajoute, puis le fil la remplace — fil fictif servi par la page, aucun "
                     "modèle appelé"),
        run=lambda ctx: check_chat_reopened(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="common.preview_chat_batch", app="common", stage="ui",
        description=("Échange de l'assistant : un LOT lancé est une ligne — à la fin de chaque fille, "
                     "l'aperçu unique passe sur sa Sortie et la barre avance ; la visionneuse passe "
                     "d'une fille à l'autre, la liste du chat la suit ; le lot fini, son ZIP — lot et "
                     "filles fictifs servis par la page, aucun traitement"),
        run=lambda ctx: check_chat_batch(),
        timeout_s=180, vram_gb=0.0,
    )

    for surface, faces in face_brick_surfaces():
        register(
            id=f"{surface.app}.{surface.key}.face_bricks", app=surface.app, stage="ui",
            description=(f"Aperçu de la card ({surface.label}) : l'onglet d'une étape "
                         f"({', '.join(faces)}) monte les briques que la page y pose, à la place "
                         f"du fichier de l'étape — témoin posé en base, aucun traitement"),
            run=(lambda s=surface, f=faces: (lambda ctx: check_face_bricks(s, f)))(),
            timeout_s=180, vram_gb=0.0,
        )

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.preview", app=label, stage="ui",
            description=(f"Aperçu {label} : le nom d'entrée de la card ouvre son entrée (puis la "
                         f"Sortie par la bascule), l'aperçu de la card ouvre sa sortie — résultat "
                         f"posé en base, aucun traitement"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_preview(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )
