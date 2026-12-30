"""Scénario `transcriber.editor_parity` — la PARITÉ de l'éditeur du transcriber, geste par geste
(chantier « transport commun », `WAMA_APP_GENERATION_ROUTE.md §F3b`, 2026-10-20).

La règle du chantier (Fabien, 2026-10-01) : *aucune ligne de la matrice de parité ne passe à la
brique commune sans le geste qui l'atteste, joué AVANT et APRÈS sur la même page.* Ce scénario EST
ce geste, pour les lignes « éditeur » de la matrice : il se joue sur l'éditeur tel qu'il est, puis
sur l'éditeur porté, et les deux passages doivent dire la même chose.

D'où sa contrainte de construction : il ne sonde QUE ce qui survit au portage — la position, la
pause et la vitesse de l'`<audio>` de la page, le DOM (libellés, ligne surlignée ou sélectionnée,
champ en saisie, nombre de segments) et le CORPS des écritures. Jamais une variable interne.

DEUX FORMES DE PAGE (2026-10-21, étape 2 : l'éditeur devient une SURFACE déclarée) : la page
d'origine (`/transcriber/edit/<pk>/`) et la surface (`/common/surface/transcriber/correct/<pk>/`).
Les gestes sont les mêmes ; seule change la table `PAGES` — où trouver chaque commande et comment
la page nomme son lecteur. Mesuré le 2026-10-21 : 66/66 sur l'une puis sur l'autre, contre-épreuve
rouge des deux côtés. La page d'origine retirée, sa forme l'est aussi ; une forme de plus se joue
par `WAMA_EDITOR_PARITY_FORM`.

Témoin : UNE transcription du compte de test, une minute de silence, trois segments (« un. »
corrigé, « deux », « trois » ; le dernier s'arrête à 50 s, un silence suit) — retirée en sortie.
⚠ Toute écriture est INTERCEPTÉE et refusée dans la page (`BLOCK_WRITES`), son corps relevé :
l'enregistrement, le recalage et le curseur d'écriture partent dans le vide ; le serveur n'en voit
rien. Seul geste qui écrit hors de la page : une proposition des modes d'écriture SEMÉE dans le
cache (ce que le serveur y déposerait), retirée en sortie.
"""
import json
import os

from .ui_smoke import BASE_URL, _drop_new_sessions, _exiger_la_page, _motif_skip, _session_keys
from .ui_smoke_layout import _collect, _desktop_page, _mount_transcripts, _wait_player

#: Où trouver chaque commande, par forme de page. `player` : l'identifiant du lecteur commun
#: (`{pk}` remplacé) ; `finished` : ce que porte le corps de l'enregistrement « Terminer ».
#: La forme « editor » (la page d'origine, `#gotoTime`, `.t-compact`…) a servi le passage AVANT
#: — 66/66 le 2026-10-21 — et s'est retirée avec la page (REMOVAL_LEDGER R166).
PAGES = {
    # La surface déclarée (`transcriber/surfaces.py`) : les commandes portent un `data-*` de leur
    # brique — le transport commun, la ligne de temps, l'écriture à la lecture, la liste des
    # segments, les réglages, les intervenants. Le 2026-10-21 (redécoupage : l'axe, le transport,
    # les vues, les outils de domaine), l'onde et l'écriture ont quitté le transport : leurs
    # commandes ont changé de `data-*`, pas de geste — 66/66 avant, puis après.
    'surface': {
        'url': ('common:surface', ('transcriber', 'correct')),
        'player': 'surface-{pk}-audio',
        'goto': '[data-transport="goto"]', 'speed_up': '[data-transport="speed-up"]',
        'speed_down': '[data-transport="speed-down"]', 'speed_label': '[data-transport="speed-label"]',
        'skip_fwd': '[data-transport="skip-fwd"]', 'skip_back': '[data-transport="skip-back"]',
        'zoom_label': '[data-timeline="zoom-label"]', 'wave': '[data-timeline="wave"]',
        'mini': '[data-timeline="mini"]', 'heat': '[data-timeline="heat"] .hz',
        'lock': '[data-segments="follow"]', 'tool': '[data-timeline="boundaries"]',
        'write_mode': '[data-writing="mode"]', 'rec': '[data-writing="rec"]',
        'proposal': '[data-writing="proposals"] .wp-item',
        'compact': '[data-segments="compact"]', 'restore_cut': '[data-segments="restore-cut"]',
        'finalize': '[data-act="finish"]',
        'review_count': '[data-segments="review-count"]',
        'title': '[data-settings] [name="title"]', 'speaker_names': '[data-speakers] input[data-mapping-key]',
        'apply_speakers': '[data-speakers="apply"]', 'suggest': '[data-speakers="suggest"]',
        'load_latest': '[data-segments="load-latest"]',
        'source': '[data-transport="source"]',
        'finished': '"finished":true',
    },
}
FORM = 'surface'

#: L'état de l'éditeur tel qu'un utilisateur le voit — rien d'interne à la page.
JS_EDITOR_STATE = """(M) => {
    const a = window.WamaAudioPlayer ? WamaAudioPlayer.getAudio(M.player) : null;
    const q = s => [...document.querySelectorAll(s)].find(e => e.offsetParent !== null) || document.querySelector(s);
    const index = s => { const r = q(s); return r ? Number(r.dataset.i) : -1; };
    const ae = document.activeElement;
    const lock = q(M.lock), tool = q(M.tool), rec = q(M.rec);
    return {
        t: a ? Math.round(a.currentTime * 100) / 100 : null,
        paused: a ? a.paused : null,
        rate: a ? a.playbackRate : null,
        // L'axe est la seule horloge (2026-11-02) : la vitesse de l'audio est celle de l'axe à la
        // correction près de son recalage, dont la borne est déclarée par l'axe.
        nudge: window.WamaAxis ? WamaAxis.SYNC.maxNudge : 0,
        speed: ((q(M.speed_label) || {}).textContent || '').trim(),
        zoom: ((q(M.zoom_label) || {}).textContent || '').trim(),
        active: index('.seg-row.seg-active'),
        selected: index('.seg-row.seg-selected'),
        editing: ae && ae.classList && ae.classList.contains('seg-text') ? Number(ae.dataset.i) : -1,
        rows: document.querySelectorAll('.seg-row').length,
        texts: [...document.querySelectorAll('.seg-text')].map(e => e.textContent),
        speakers: [...document.querySelectorAll('.seg-speaker input')].map(e => e.value),
        names: [...document.querySelectorAll('.seg-spk-name')].map(e => e.textContent),
        reviewed: document.querySelectorAll('.seg-row.seg-reviewed').length,
        review: ((q(M.review_count) || {}).textContent || '').trim(),
        lock: !!(lock && (lock.getAttribute('aria-pressed') === 'true' || lock.classList.contains('btn-info'))),
        tool: tool ? tool.getAttribute('aria-pressed') : null,
        rec: rec ? !rec.classList.contains('d-none') : null,
        proposals: [...document.querySelectorAll(M.proposal)].length,
        posted: (window.__wamaBodies || []).length,
    };
}"""

#: Les écritures refusées depuis la `n`-ième : `[{url, body}]`.
JS_POSTED_SINCE = "(n) => (window.__wamaBodies || []).slice(n)"

SETTLE_MS = 300


def _near(value, target, tolerance=0.4):
    return value is not None and abs(value - target) <= tolerance


class _Editor:
    """Les gestes de l'utilisateur sur la page, et la lecture de ce qu'il voit."""

    def __init__(self, page, selectors):
        self.page = page
        self.m = selectors

    def state(self):
        return self.page.evaluate(JS_EDITOR_STATE, self.m)

    def sel(self, name):
        """Le sélecteur de la commande `name`, restreint à l'exemplaire VISIBLE (l'éditeur
        d'origine en a deux de certaines : barre du haut et volet droit)."""
        return f"{self.m[name]} >> visible=true"

    def key(self, combo, wait=SETTLE_MS):
        self.page.keyboard.press(combo)
        self.page.wait_for_timeout(wait)
        return self.state()

    def release_focus(self):
        """Rend le clavier à la page (un bouton cliqué garderait Espace pour lui)."""
        self.page.evaluate("() => document.activeElement && document.activeElement.blur()")

    def goto(self, timecode):
        """« Aller à » : le champ, Entrée, puis Échap rend le clavier à la navigation."""
        self.page.fill(self.sel('goto'), timecode)
        self.page.press(self.sel('goto'), 'Enter')
        self.page.wait_for_timeout(SETTLE_MS)
        self.page.keyboard.press('Escape')
        self.release_focus()
        self.page.wait_for_timeout(SETTLE_MS)
        return self.state()

    def ensure_paused(self):
        if not self.state()['paused']:
            self.key('Space')

    def click(self, name, wait=SETTLE_MS):
        self.page.click(self.sel(name))
        self.page.wait_for_timeout(wait)
        self.release_focus()
        return self.state()

    def click_at(self, name, fx, fy=0.5, wait=SETTLE_MS):
        box = self.page.locator(self.sel(name)).bounding_box()
        self.page.mouse.click(box['x'] + box['width'] * fx, box['y'] + box['height'] * fy)
        self.page.wait_for_timeout(wait)
        return self.state()

    def drag_on(self, name, fx0, fx1, fy=0.3, wait=SETTLE_MS):
        box = self.page.locator(self.sel(name)).bounding_box()
        y = box['y'] + box['height'] * fy
        self.page.mouse.move(box['x'] + box['width'] * fx0, y)
        self.page.mouse.down()
        for k in range(1, 9):
            self.page.mouse.move(box['x'] + box['width'] * (fx0 + (fx1 - fx0) * k / 8), y)
            self.page.wait_for_timeout(20)
        self.page.mouse.up()
        self.page.wait_for_timeout(wait)
        return self.state()

    def wheel_on(self, name, delta, times=1):
        box = self.page.locator(self.sel(name)).bounding_box()
        self.page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
        for _ in range(times):
            self.page.mouse.wheel(0, delta)
            self.page.wait_for_timeout(80)
        self.page.wait_for_timeout(SETTLE_MS)
        return self.state()

    def write_mode(self, value):
        self.page.select_option(self.sel('write_mode'), value)
        self.release_focus()
        self.page.wait_for_timeout(SETTLE_MS)

    def posted_since(self, n):
        return self.page.evaluate(JS_POSTED_SINCE, n)

    def wait_posted(self, n, needle, timeout_ms=2500):
        """La première écriture refusée depuis la `n`-ième dont le corps contient `needle`."""
        for _ in range(timeout_ms // 100):
            found = [p for p in self.posted_since(n) if needle in (p.get('body') or '')]
            if found:
                return found[0]
            self.page.wait_for_timeout(100)
        return None


def _transport(ed, checks):
    """Aller à, sauts, lecture, vitesse."""
    s = ed.goto('0:30')
    checks.append((_near(s['t'], 30) and s['paused'] and s['selected'] == 1,
                   f"aller à 0:30 → position, pause, segment 2 sélectionné ({s['t']}, {s['paused']}, {s['selected']})"))
    s = ed.key('ArrowRight')
    checks.append((_near(s['t'], 35), f"→ = +5 s ({s['t']})"))
    ed.key('ArrowLeft')
    s = ed.key('ArrowLeft')
    checks.append((_near(s['t'], 25), f"← ← = −10 s ({s['t']})"))
    s = ed.key('Space', wait=900)
    checks.append((s['paused'] is False and s['t'] > 25.3, f"Espace lance la lecture ({s['t']}, en pause : {s['paused']})"))
    s = ed.key('Space')
    checks.append((s['paused'] is True, "Espace remet en pause"))
    ed.click('speed_up')
    s = ed.click('speed_up')
    checks.append((_plays_at(s, 1.5) and s['speed'] == '1.5×', f"+ + = vitesse 1,5 ({s['rate']}, « {s['speed']} »)"))
    ed.click('speed_down')
    s = ed.click('speed_down')
    checks.append((_plays_at(s, 1) and s['speed'] == '1.0×', f"− − = vitesse 1 ({s['rate']}, « {s['speed']} »)"))
    s = ed.click('skip_fwd')
    s2 = ed.click('skip_back')
    checks.append((_near(s['t'] - s2['t'], 5), f"boutons ±5 s ({s['t']} → {s2['t']})"))
    ed.page.fill(ed.sel('goto'), 'abc')
    ed.page.press(ed.sel('goto'), 'Enter')
    ed.page.wait_for_timeout(150)
    invalid = ed.page.locator(ed.sel('goto')).evaluate("e => e.classList.contains('is-invalid')")
    ed.page.keyboard.press('Escape')
    # `goto()` relâche le focus après Échap : ici seul, on mesure qu'Échap rend le clavier (29/10).
    left = ed.page.locator(ed.sel('goto')).evaluate("e => document.activeElement !== e")
    ed.release_focus()
    checks.append((invalid, f"un temps illisible est signalé, la lecture reste ({invalid})"))
    checks.append((left, f"Échap dans « aller à » rend le clavier ({left})"))


def _plays_at(s, speed) -> bool:
    """L'audio joue à `speed` — à la correction près de son recalage sur l'axe (`SYNC.maxNudge`) :
    au départ, il a quelques dizaines de millisecondes de retard, que l'axe rattrape en le
    pressant un peu (2026-11-02)."""
    return s['rate'] is not None and abs(s['rate'] - speed) <= speed * (s.get('nudge') or 0) + 1e-6


def _shuttle(ed, checks):
    """J/K/L : l'échelle, l'arrière silencieux, Espace qui désengage."""
    ed.goto('0:10')
    s = ed.key('l')
    checks.append((s['paused'] is False and _plays_at(s, 1) and s['speed'] == '▶▶ 1×',
                   f"L = avant ×1 ({s['paused']}, {s['rate']}, « {s['speed']} »)"))
    s = ed.key('l')
    checks.append((_plays_at(s, 1.25) and s['speed'] == '▶▶ 1.25×', f"L L = ×1,25 ({s['rate']}, « {s['speed']} »)"))
    s = ed.key('k')
    checks.append((s['paused'] is True and s['speed'] == '1.0×', f"K = arrêt ({s['paused']}, « {s['speed']} »)"))
    ed.goto('0:40')
    s0 = ed.state()
    s = ed.key('j', wait=900)
    checks.append((s['t'] < s0['t'] - 0.4 and s['speed'] == '◀◀ 1×',
                   f"J = arrière silencieux ({s0['t']} → {s['t']}, « {s['speed']} »)"))
    s = ed.key('k')
    s2 = ed.key('Shift', wait=400)
    checks.append((s['speed'] == '1.0×' and _near(s['t'], s2['t'], 0.05),
                   f"K arrête l'arrière ({s['t']} → {s2['t']}, « {s['speed']} »)"))
    ed.goto('0:10')
    ed.key('l')
    ed.key('l')
    s = ed.key('Space')
    checks.append((s['paused'] is True and s['speed'] == '1.0×',
                   f"Espace pendant le shuttle = pause, échelle remise à zéro ({s['paused']}, « {s['speed']} »)"))
    s = ed.key('Space', wait=500)
    checks.append((s['paused'] is False and _plays_at(s, 1), f"puis Espace = lecture à la vitesse réglée ({s['rate']})"))
    ed.ensure_paused()


def _keys_after_click(ed, checks):
    """Le transport est PRIORITAIRE (Fabien, 2026-10-29) : un bouton CLIQUÉ ne lui prend pas ses
    touches — le geste que les autres parties ne jouent pas, puisqu'elles rendent le clavier à la
    page après chaque clic (`release_focus`). Mesuré le 28/10 : L muet et Espace qui refaisait
    « +5 s ». Atteint au clavier, un bouton garde Espace ; en saisie, Ctrl+Espace joue."""
    ed.goto('0:10')
    ed.ensure_paused()
    ed.page.click(ed.sel('skip_fwd'))
    ed.page.wait_for_timeout(SETTLE_MS)
    s = ed.key('l')
    checks.append((s['paused'] is False and s['speed'] == '▶▶ 1×',
                   f"L après un clic sur « +5 s » = avant ×1 ({s['paused']}, « {s['speed']} »)"))
    ed.key('k')
    ed.page.click(ed.sel('skip_fwd'))
    ed.page.wait_for_timeout(SETTLE_MS)
    s0 = ed.state()
    s = ed.key('Space', wait=600)
    checks.append((s['paused'] is False and s0['t'] <= s['t'] < s0['t'] + 2,
                   f"Espace après un clic = lecture, pas un second « +5 s » ({s0['t']} → {s['t']})"))
    ed.ensure_paused()
    ed.release_focus()
    ed.page.focus(ed.sel('skip_fwd'))
    s0 = ed.state()
    s = ed.key('Space')
    checks.append((s['paused'] is True and _near(s['t'], s0['t'] + 5),
                   f"bouton atteint au clavier : Espace l'active ({s0['t']} → {s['t']})"))
    ed.release_focus()
    ed.ensure_paused()
    ed.goto('0:25')
    s0 = ed.key('Enter')
    s = ed.key('Control+Space', wait=600)
    s2 = ed.key('Control+Space')
    checks.append((s0['editing'] == 1 and s['paused'] is False and s['editing'] == 1 and s2['paused'] is True
                   and s2['texts'] == s0['texts'],
                   f"en édition, Ctrl+Espace lance puis arrête sans rien écrire ({s['paused']}, {s2['paused']}, "
                   f"édite {s['editing']})"))
    ed.key('Escape')
    ed.release_focus()
    ed.ensure_paused()


def _navigation(ed, checks):
    """Tab / Maj+Tab, ↑/↓, Navigation ↔ Édition, coupe, annuler/rétablir."""
    ed.goto('0:05')
    s = ed.key('Tab')
    checks.append((_near(s['t'], 20) and s['selected'] == 1 and s['paused'],
                   f"Tab = début du segment suivant, sans lancer ({s['t']}, {s['selected']}, {s['paused']})"))
    s = ed.key('Tab')
    checks.append((_near(s['t'], 40) and s['selected'] == 2, f"Tab = segment 3 ({s['t']}, {s['selected']})"))
    s = ed.key('Shift+Tab')
    checks.append((_near(s['t'], 20) and s['selected'] == 1, f"Maj+Tab = segment 2 ({s['t']}, {s['selected']})"))
    s = ed.key('ArrowDown')
    checks.append((s['selected'] == 2 and _near(s['t'], 20), f"↓ sélectionne sans déplacer la lecture ({s['selected']}, {s['t']})"))
    s = ed.key('ArrowUp')
    checks.append((s['selected'] == 1, f"↑ ({s['selected']})"))
    s = ed.key('Alt+ArrowDown')
    s2 = ed.key('Alt+ArrowUp')
    checks.append((s['selected'] == 2 and s2['selected'] == 1, f"Alt+↓ / Alt+↑ en navigation ({s['selected']}, {s2['selected']})"))
    s = ed.key('Enter')
    checks.append((s['editing'] == 1, f"Entrée = édition du segment sélectionné ({s['editing']})"))
    s2 = ed.key('Alt+ArrowDown')
    ed.key('Alt+ArrowUp')
    checks.append((s2['editing'] == 2, f"Alt+↓ en édition = champ suivant ({s2['editing']})"))
    t_before = s['t']
    ed.key('ArrowLeft')
    s = ed.key('Space')
    checks.append((s['paused'] is True and _near(s['t'], t_before, 0.05) and s['texts'][1] != 'deux',
                   f"en édition, ← et Espace écrivent au lieu de piloter ({s['t']}, « {s['texts'][1]} »)"))
    s = ed.key('Escape')
    checks.append((s['editing'] == -1, f"Échap = retour en navigation ({s['editing']})"))
    s = ed.key('Control+z')
    checks.append((s['texts'][1] == 'deux', f"Ctrl+Z annule la frappe (« {s['texts'][1]} »)"))
    ed.key('Enter')
    ed.key('End')
    ed.key('ArrowLeft')
    ed.key('ArrowLeft')
    s = ed.key('Control+Enter')
    checks.append((s['rows'] == 4 and s['texts'][1:3] == ['de', 'ux'],
                   f"Ctrl+Entrée en édition coupe au curseur ({s['rows']} segments, {s['texts'][1:3]})"))
    ed.key('Escape')
    s = ed.key('Control+z')
    checks.append((s['rows'] == 3 and s['texts'][1] == 'deux', f"Ctrl+Z défait la coupe ({s['rows']})"))
    s = ed.key('Control+Shift+z')
    checks.append((s['rows'] == 4, f"Ctrl+Maj+Z la refait ({s['rows']})"))
    s = ed.key('Control+z')
    checks.append((s['rows'] == 3, "Ctrl+Z, retour à trois segments"))


def _editing(ed, checks):
    """Fusions, compactage, locuteur, relecture, enregistrement, terminer."""
    s = ed.click('compact')
    # « Découpe d'origine » (Fabien, 2026-12-10) : l'inverse de Compacter, un geste de plus.
    s3 = ed.click('restore_cut')
    s4 = ed.key('Control+z')
    s2 = ed.key('Control+z')
    checks.append((s['rows'] == 1 and s2['rows'] == 3,
                   f"Compacter fusionne un même locuteur, Ctrl+Z le défait ({s['rows']}, {s2['rows']})"))
    checks.append((s3['rows'] == 3 and s3['texts'] == s2['texts'] and s4['rows'] == 1,
                   f"« Découpe d'origine » redécoupe comme la transcription, texte gardé, Ctrl+Z le défait "
                   f"({s3['rows']}, {s4['rows']})"))
    ed.goto('0:05')
    ed.key('Enter')
    s = ed.key('Delete')
    ed.key('Escape')
    s2 = ed.key('Control+z')
    checks.append((s['rows'] == 2 and s['texts'][0] == 'un. deux' and s2['rows'] == 3,
                   f"Suppr en fin de texte fusionne avec le suivant ({s['rows']}, {s['texts'][:1]}, puis {s2['rows']})"))
    ed.goto('0:25')
    ed.key('Enter')
    ed.key('Home')
    s = ed.key('Backspace')
    ed.key('Escape')
    s2 = ed.key('Control+z')
    checks.append((s['rows'] == 2 and s['texts'][0] == 'un. deux' and s2['rows'] == 3,
                   f"Retour arrière en début fusionne avec le précédent ({s['rows']}, {s['texts'][:1]}, puis {s2['rows']})"))
    ed.page.drag_and_drop('.seg-drag[data-i="0"]', '.seg-row[data-i="2"]')
    ed.page.wait_for_timeout(SETTLE_MS)
    s = ed.state()
    s2 = ed.key('Control+z')
    checks.append((s['rows'] == 1 and s['texts'][0] == 'un. deux trois' and s2['rows'] == 3,
                   f"glisser la poignée sur un segment fusionne la plage ({s['rows']}, {s['texts'][:1]}, puis {s2['rows']})"))
    n = ed.state()['posted']
    ed.page.click('.seg-row[data-i="2"] .seg-speaker input')
    ed.page.keyboard.press('End')
    ed.page.keyboard.type('B')
    ed.page.keyboard.press('Escape')
    ed.page.wait_for_timeout(SETTLE_MS)
    s = ed.state()
    checks.append((s['speakers'][2] == 'AB' and s['reviewed'] == 1 and s['review'] == '1 / 3',
                   f"le locuteur se corrige, le segment passe « revu » ({s['speakers']}, {s['review']})"))
    saved = ed.wait_posted(n, '"AB"')
    checks.append((saved is not None, f"l'enregistrement part seul après la modification ({(saved or {}).get('url')})"))
    ed.page.click('.seg-row[data-i="1"] .seg-review')
    ed.page.wait_for_timeout(150)
    s = ed.state()
    ed.page.click('.seg-row[data-i="1"] .seg-review')
    ed.page.wait_for_timeout(150)
    s2 = ed.state()
    ed.release_focus()
    checks.append((s['review'] == '2 / 3' and s2['review'] == '1 / 3',
                   f"✓ bascule « revu », la progression suit ({s['review']}, {s2['review']})"))
    s = ed.key('Control+z')
    checks.append((s['speakers'][2] == 'A' and s['reviewed'] == 0,
                   f"Ctrl+Z défait le locuteur et la relecture ({s['speakers']}, {s['reviewed']})"))
    n = ed.state()['posted']
    ed.click('finalize')
    done = ed.wait_posted(n, ed.m['finished'])
    checks.append((done is not None, f"« Terminer » enregistre la correction comme terminée ({(done or {}).get('url')})"))


def _bornes(ed, checks):
    """Outil Bornes : déplacer une borne, couper, créer dans un silence."""
    ed.wheel_on('wave', 400, times=12)
    ed.click('tool')
    n = ed.state()['posted']
    ed.drag_on('wave', 20 / 60, 24 / 60, fy=0.1)
    moved = ed.wait_posted(n, '"op":"move"')
    checks.append((moved is not None, f"glisser une borne demande son déplacement ({(moved or {}).get('url')})"))
    n = ed.state()['posted']
    ed.click_at('wave', 30 / 60, fy=0.6)
    cut = ed.wait_posted(n, '"op":"split"')
    checks.append((cut is not None, f"cliquer dans une section la coupe ({(cut or {}).get('url')})"))
    s = ed.click_at('wave', 55 / 60, fy=0.6)
    checks.append((s['rows'] == 4 and s['editing'] == 3,
                   f"cliquer dans un silence crée un segment à remplir ({s['rows']}, en édition : {s['editing']})"))
    ed.key('Escape')
    s = ed.key('Control+z')
    s2 = ed.key('Escape')
    checks.append((s['rows'] == 3 and s2['tool'] == 'false', f"Ctrl+Z le retire, Échap sort de l'outil ({s['rows']}, {s2['tool']})"))


def _toggles(ed, checks):
    """Alt+L (suivi), C / Échap (outil Bornes), mode d'écriture Touch + R maintenu."""
    lock0 = ed.state()['lock']
    s = ed.key('Alt+l')
    s2 = ed.key('Alt+l')
    checks.append((s['lock'] != lock0 and s2['lock'] == lock0, f"Alt+L bascule le suivi ({lock0} → {s['lock']} → {s2['lock']})"))
    s = ed.key('c')
    s2 = ed.key('Escape')
    checks.append((s['tool'] == 'true' and s2['tool'] == 'false', f"C ouvre l'outil Bornes, Échap le ferme ({s['tool']}, {s2['tool']})"))
    ed.write_mode('touch')
    ed.goto('0:10')
    ed.key('Space', wait=400)
    ed.page.keyboard.down('r')
    ed.page.wait_for_timeout(SETTLE_MS)
    held = ed.state()['rec']
    ed.page.keyboard.up('r')
    ed.page.wait_for_timeout(SETTLE_MS)
    released = ed.state()['rec']
    ed.ensure_paused()
    ed.write_mode('')
    checks.append((held is True and released is False, f"Touch : R maintenu enregistre, relâché s'arrête ({held}, {released})"))
    # Échap rend le clavier quand il est à une saisie de la brique — son choix de mode (29/10).
    ed.page.focus(ed.sel('write_mode'))
    ed.page.keyboard.press('Escape')
    left = ed.page.locator(ed.sel('write_mode')).evaluate("e => document.activeElement !== e")
    ed.release_focus()
    checks.append((left, f"Échap sur le choix du mode d'écriture rend le clavier ({left})"))


def _writing(ed, checks, seed):
    """Modes Latch, Write, Complément ; propositions écoutées, refusées, acceptées."""
    ed.write_mode('latch')
    ed.goto('0:10')
    ed.key('Space', wait=300)
    s = ed.key('r')
    s2 = ed.key('Space')
    checks.append((s['rec'] is True and s2['rec'] is False, f"Latch : R enregistre jusqu'à l'arrêt ({s['rec']}, {s2['rec']})"))
    ed.write_mode('write')
    ed.goto('0:10')
    s = ed.key('Space', wait=1400)
    s2 = ed.key('Space')
    checks.append((s['rec'] is True and s2['rec'] is False, f"Write : toute la lecture enregistre ({s['rec']}, {s2['rec']})"))
    ed.write_mode('complement')
    ed.goto('0:45')
    n = ed.state()['posted']
    ed.key('Space', wait=300)
    asked = ed.wait_posted(n, '"mode":"complement"')
    ed.ensure_paused()
    wanted = json.loads(asked['body']).get('wanted') if asked else None
    checks.append((bool(wanted) and any(a <= 51 and b >= 59 for a, b in wanted),
                   f"Complément demande le silence devant la tête ({wanted})"))
    ed.write_mode('touch')
    # La page ne prend que ce qui arrive APRÈS sa première réponse (`since=-1`), et la première d'un processus
    # web neuf attend le chargement des moteurs (25 à 42 s mesurées le 2026-12-29) : attendre la page, pas une durée.
    with ed.page.expect_response(lambda r: '/write-results/' in r.url and 'since=-1' not in r.url, timeout=90000):
        pass
    seed({'id': 0, 'mode': 'touch', 'start': 5.0, 'end': 8.0,
          'words': [{'word': ' bonjour', 'start': 5.0, 'end': 6.0}], 'text': 'bonjour'})
    with ed.page.expect_response(lambda r: '/write-results/' in r.url and 'since=-1' not in r.url, timeout=20000):
        pass
    ed.page.wait_for_timeout(1600)
    s = ed.state()
    checks.append((s['proposals'] == 1, f"une proposition reçue s'affiche ({s['proposals']})"))
    if s['proposals']:
        ed.page.click(f"{ed.m['proposal']} .wp-time")
        ed.page.wait_for_timeout(500)
        s = ed.state()
        ed.ensure_paused()
        checks.append((5 <= s['t'] < 6.5, f"cliquer la proposition l'écoute ({s['t']})"))
        n = ed.state()['posted']
        ed.page.click(f"{ed.m['proposal']} .wp-accept")
        accepted = ed.wait_posted(n, '"op":"replace"')
        checks.append((accepted is not None, f"✓ demande le remplacement de la plage ({(accepted or {}).get('url')})"))
        ed.page.click(f"{ed.m['proposal']} .wp-reject")
        ed.page.wait_for_timeout(SETTLE_MS)
        checks.append((ed.state()['proposals'] == 0, "✗ retire la proposition"))
    ed.write_mode('')


def _panel(ed, checks):
    """Titre, intervenants, identification, charger la dernière transcription."""
    n = ed.state()['posted']
    ed.page.fill(ed.sel('title'), 'Témoin titre')
    titled = ed.wait_posted(n, 'Témoin titre')
    ed.release_focus()
    checks.append((titled is not None, f"le titre s'enregistre ({(titled or {}).get('url')})"))
    names = ed.page.locator(ed.sel('speaker_names'))
    checks.append((names.count() == 1, f"un champ par intervenant détecté ({names.count()})"))
    if names.count():
        names.first.fill('Alice')
        n = ed.state()['posted']
        ed.click('apply_speakers')
        applied = ed.wait_posted(n, '"Alice"')
        s = ed.state()
        checks.append((applied is not None and s['names'].count('Alice') == 3,
                       f"« Appliquer les noms » enregistre et nomme chaque segment ({s['names']})"))
    n = ed.state()['posted']
    ed.click('suggest')
    ed.page.wait_for_timeout(SETTLE_MS)
    asked = [p['url'] for p in ed.posted_since(n) if 'suggest' in p['url']]
    checks.append((bool(asked), f"« Identifier automatiquement » interroge le serveur ({asked})"))
    ed.page.once('dialog', lambda d: d.accept())
    s = ed.click('load_latest')
    s2 = ed.key('Control+z')
    checks.append((s['texts'][0] == 'un' and s2['texts'][0] == 'un.',
                   f"charger la dernière transcription la remet, Ctrl+Z rend la correction ({s['texts'][:1]}, {s2['texts'][:1]})"))


def _views(ed, checks):
    """L'onde, la minimap, la carte de chaleur, le ▶ d'un segment, le surlignage en lecture."""
    z0 = ed.state()['zoom']
    s = ed.wheel_on('wave', -200, times=4)
    checks.append((s['zoom'] != z0, f"molette sur l'onde zoome ({z0} → {s['zoom']})"))
    ed.goto('0:30')
    s = ed.click_at('wave', 0.5)
    checks.append((_near(s['t'], 30, 3), f"clic au milieu de l'onde ≈ son centre ({s['t']})"))
    ed.click_at('mini', 0.92)
    s = ed.click_at('wave', 0.5)
    checks.append((s['t'] > 40, f"la minimap déplace la fenêtre de l'onde (centre → {s['t']})"))
    s = ed.wheel_on('wave', 400, times=12)
    checks.append((s['zoom'] == '×1.0', f"molette arrière jusqu'à la vue entière (« {s['zoom']} »)"))
    zones = ed.page.locator(ed.m['heat'])
    if zones.count() >= 2:
        zones.nth(1).click()
        ed.page.wait_for_timeout(500)
        s = ed.state()
        checks.append((s['paused'] is False and 20 <= s['t'] < 21.5 and s['selected'] == 1,
                       f"clic sur la carte de chaleur = écouter le segment ({s['t']}, {s['paused']}, {s['selected']})"))
        ed.release_focus()
        ed.ensure_paused()
    else:
        checks.append((False, f"carte de chaleur : {zones.count()} zone(s), 3 attendues"))
    ed.page.click('.seg-play[data-i="2"]')
    ed.page.wait_for_timeout(900)
    s = ed.state()
    ed.release_focus()
    checks.append((s['paused'] is False and 40 <= s['t'] < 42 and s['active'] == 2,
                   f"▶ d'un segment = lecture depuis son début, segment surligné ({s['t']}, {s['active']})"))
    ed.ensure_paused()
    ed.goto('0:19')
    ed.key('Space', wait=1600)
    s = ed.state()
    ed.ensure_paused()
    checks.append((s['active'] == 1, f"en lecture, le segment joué se surligne ({s['t']}, {s['active']})"))


def _versions(ed, checks):
    """La VERSION écoutée (2026-10-21, demande de Fabien : « se rendre compte à l'oreille ») : le
    témoin porte un audio nivelé (la sortie du process `level`) ; le transport propose « Original /
    Nivellement », la bascule garde la position, le retour rend l'original — et le choix tient dans
    l'en-tête de la brique sans le faire passer à la ligne (la barre déclarée du transcriber)."""
    page = ed.page
    options = page.eval_on_selector(ed.m['source'], "s => [...s.options].map(o => [o.value, o.textContent])")
    checks.append((options == [['', 'Original'], ['level', 'Nivellement']],
                   f"versions proposées : {options}"))
    head = page.eval_on_selector(ed.m['source'], """s => {
        const h = s.closest('.wama-brick-head'), t = h && h.querySelector('.wama-brick-title');
        const a = s.getBoundingClientRect(), b = t ? t.getBoundingClientRect() : a;
        return {height: h ? Math.round(h.getBoundingClientRect().height) : 0,
                apart: Math.round(Math.abs((a.top + a.bottom) - (b.top + b.bottom)) / 2)}; }""")
    checks.append((head['apart'] <= 8, f"le choix tient sur la ligne du titre (écart {head['apart']} px, "
                                       f"en-tête {head['height']} px)"))
    source = "(id) => { const a = WamaAudioPlayer.getAudio(id); return a ? (a.currentSrc || a.src) : ''; }"
    ed.ensure_paused()
    ed.goto('0:19')
    page.select_option(ed.sel('source'), 'level')
    page.wait_for_timeout(1500)
    _wait_player(page)
    s = ed.state()
    heard = page.evaluate(source, ed.m['player'])
    checks.append(('_leveled_' in heard, f"le lecteur lit l'audio nivelé (…{heard[-36:]})"))
    checks.append((_near(s['t'], 19.0, 0.6), f"à la même position ({s['t']} s)"))
    page.select_option(ed.sel('source'), '')
    page.wait_for_timeout(1500)
    _wait_player(page)
    heard = page.evaluate(source, ed.m['player'])
    checks.append(('_leveled_' not in heard and heard, "retour à l'original"))
    ed.release_focus()


#: Ce que chaque segment montre de l'accord des versions, et les mots soulignés dans la page.
JS_AGREEMENT = """() => ({
    rows: [...document.querySelectorAll('.seg-row')].map(r => [r.querySelector('.seg-text').textContent.trim(),
        r.dataset.level || '', r.dataset.exact || '', getComputedStyle(r, '::before').backgroundColor]),
    marked: ['divergence', 'attention', 'minor'].map(k => [...(CSS.highlights.get('wama-agreement-' + k) || [])]
        .map(range => range.toString())),
    left: (document.querySelector('[data-segments="review-next"]') || {}).textContent || ''})"""


def _agreement(ed, checks):
    """L'accord des versions DANS le texte corrigé (2026-12-28, Fabien : « guider la correction manuelle ») :
    un liseré par segment, le mot en désaccord souligné, « passage suivant à revoir » ; une correction garde
    la couleur du passage. La page est rechargée : les gestes d'avant n'ont rien enregistré."""
    page = ed.page
    page.reload(wait_until='networkidle', timeout=45000)
    page.wait_for_selector('.seg-row[data-level]', timeout=30000)
    _wait_player(page)
    seen = page.evaluate(JS_AGREEMENT)
    checks.append(([r[1:3] for r in seen['rows']] == [['accord', 'true'], ['accord', 'false'], ['divergence', 'false']],
                   f"identique, petit écart, divergence ({seen['rows']})"))
    checks.append((page.evaluate("() => [document.querySelectorAll('.wama-segments').length, "
                                 "document.querySelectorAll('[data-segments=\"source\"]').length]") == [1, 0],
                   "sans autre version, une seule liste et aucun choix de source"))
    checks.append((len({r[3] for r in seen['rows']}) == 3 and 'rgba(0, 0, 0, 0)' not in [r[3] for r in seen['rows']],
                   "trois couleurs de liseré, dont deux verts"))
    checks.append((seen['marked'] == [['trois'], [], []], f"mots soulignés ({seen['marked']})"))
    checks.append(('(2)' in seen['left'], f"un verbatim compte le petit écart ({seen['left'].strip()})"))
    page.click('.seg-row[data-i="2"] .seg-text')
    page.keyboard.press('End')
    page.keyboard.type('x')
    page.keyboard.press('Backspace')                # annulée avant que l'accord soit relu (700 ms)
    page.wait_for_timeout(1500)
    checks.append((page.evaluate(JS_AGREEMENT)['rows'] == seen['rows'], "une frappe annulée aussitôt garde les couleurs"))
    ed.key('Escape')
    page.click('.seg-row[data-i="2"] .seg-review')   # la frappe l'a marqué revu : le remettre à revoir
    ed.release_focus()
    ed.goto('0:01')
    first, second, third = ed.key('n'), ed.key('n'), ed.key('Shift+N')
    checks.append(([s['selected'] for s in (first, second, third)] == [1, 2, 1] and _near(second['t'], 40, 0.6),
                   f"N, N, Maj+N : segments {[s['selected'] for s in (first, second, third)]}, à {second['t']} s"))
    page.click('.seg-row[data-i="2"] .seg-text')
    page.keyboard.press('End')
    page.keyboard.type(' chats')
    page.wait_for_timeout(1500)
    after = page.evaluate(JS_AGREEMENT)
    checks.append((after['rows'][2][:2] == ['trois chats', 'divergence'] and after['marked'][0] == ['trois'],
                   f"corrigé, le passage garde sa couleur, le mot ajouté n'en a pas ({after['rows'][2]}, {after['marked'][0]})"))
    checks.append(('(1)' in after['left'], f"corrigé vaut revu ({after['left'].strip()})"))
    ed.key('Escape')
    ed.release_focus()


#: Les deux listes côte à côte, chacune telle qu'on la voit.
JS_TWO_LISTS = """() => {
    const marked = [].concat(...['divergence', 'attention', 'minor'].map(k =>
        [...(CSS.highlights.get('wama-agreement-' + k) || [])]));
    const lists = [...document.querySelectorAll('.wama-segments')]
        .sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
    return lists.map((l, i) => {
        l.dataset.list = i;
        const brick = l.closest('.wama-brick-section, .grid-stack-item-content') || l;
        const pick = brick.querySelector('[data-segments="source"]');
        if (pick) pick.dataset.list = i;
        const box = l.getBoundingClientRect();
        const rank = c => { const r = l.querySelector('.seg-row.' + c); return r ? Number(r.dataset.i) : -1; };
        const seen = s => [...brick.querySelectorAll(s)].filter(e => e.offsetParent !== null).length;
        return {left: Math.round(box.left), right: Math.round(box.right),
                texts: [...l.querySelectorAll('.seg-text')].map(e => e.textContent),
                edits: l.querySelectorAll('.seg-text[contenteditable="true"]').length,
                levels: [...l.querySelectorAll('.seg-row')].map(r => r.dataset.level || ''),
                offered: pick ? [...pick.options].map(o => o.value) : [], source: pick ? pick.value : null,
                facing: rank('seg-facing'), selected: rank('seg-selected'), active: rank('seg-active'),
                tools: seen('[data-segments="compact"]') + seen('[data-segments="review-next"]'),
                marked: marked.filter(r => l.contains(r.startContainer)).map(r => r.toString())}; }); }"""


def _side_by_side(ed, checks, version):
    """Deux listes de segments côte à côte (2026-12-29, Fabien) : la correction à gauche, une autre version à
    droite ; chacune ses couleurs, la droite en lecture ; le passage choisi d'un côté se montre de l'autre ;
    la source se choisit, et ce qu'on a tapé reste quand on y revient. `version` : la clé de l'autre version."""
    page = ed.page

    def lists(wait=SETTLE_MS):
        page.wait_for_timeout(wait)
        return page.evaluate(JS_TWO_LISTS)
    seen = lists(1500)
    checks.append((len(seen) == 2 and seen[0]['right'] <= seen[1]['left'],
                   f"deux listes côte à côte ({[(s['left'], s['right']) for s in seen]})"))
    if len(seen) != 2:
        return
    left, right = seen
    checks.append((left['source'] == '' and right['source'] == version and
                   left['offered'] == right['offered'] == ['', version, 'output'],
                   f"chacune choisit sa source ({left['source']!r}, {right['source']!r}, {left['offered']})"))
    checks.append((left['texts'] == ['un.', 'deux', 'trois'] and right['texts'] == ['un', 'deux euh', 'treize'],
                   f"ce que chacune montre ({left['texts']} / {right['texts']})"))
    checks.append(((left['edits'], right['edits'], right['tools']) == (3, 0, 0) and left['tools'] == 2,
                   f"la gauche s'édite, la droite se lit, sans outils ({left['edits']}, {right['edits']}, {right['tools']})"))
    checks.append((left['marked'] == ['trois'] and right['marked'] == ['treize', 'euh']
                   and left['levels'] == right['levels'] == ['accord', 'accord', 'divergence'],
                   f"le mot en désaccord souligné des deux côtés ({left['marked']} / {right['marked']})"))
    page.click('.wama-segments[data-list="1"] .seg-row[data-i="2"] .seg-text')
    left, right = lists()
    checks.append(((left['facing'], right['selected']) == (2, 2) and _near(ed.state()['t'], 40, 0.6),
                   f"un passage choisi à droite se montre à gauche ({left['facing']}), la lecture y va"))
    page.click('.wama-segments[data-list="0"] .seg-row[data-i="1"] .seg-text')
    page.keyboard.press('End')
    page.keyboard.type(' chats')
    left, right = lists(1500)
    checks.append((right['facing'] == 1 and left['texts'][1] == 'deux chats' and right['texts'][1] == 'deux euh',
                   f"un passage édité à gauche se montre à droite ({right['facing']}), qui ne change pas"))
    ed.key('Escape')
    ed.release_focus()
    before = lists()[0]['selected']
    after = ed.key('ArrowDown')
    checks.append((lists()[0]['selected'] == before + 1 and after['paused'],
                   f"une seule liste écoute le clavier ({before} → {lists()[0]['selected']})"))
    source = '[data-segments="source"][data-list="%d"]'
    page.select_option(source % 1, 'output')
    checks.append((lists(1200)[1]['texts'] == ['un', 'deux', 'trois'], "la droite montre l'original"))
    page.select_option(source % 0, version)
    left = lists(1200)[0]
    checks.append((left['texts'] == ['un', 'deux euh', 'treize'] and left['edits'] == 0 and left['tools'] == 1,
                   f"une autre version à gauche ne s'édite pas ({left['texts']}, {left['edits']}, {left['tools']})"))
    page.select_option(source % 0, '')
    left = lists(1200)[0]
    checks.append((left['texts'] == ['un.', 'deux chats', 'trois'] and left['edits'] == 3,
                   f"de retour, la correction en cours est intacte ({left['texts']})"))


def _with_another_version(source, other):
    """`other` devient une variation de `source` : la même entrée, transcrite par un autre modèle."""
    from wama.common.utils.derived_cards import variation_role
    value = [dict(s, text={'deux': 'deux euh', 'trois': 'treize'}.get(s['text'], s['text']))
             for s in source.segments_json]
    type(other).objects.filter(pk=other.pk).update(
        derived_from=source, derived_role=variation_role('transcriber:temoin', []), segments_json=value,
        corrected_segments_json=None)
    type(source).objects.filter(pk=source.pk).update(language='fr', fidelity='verbatim')


#: Une page ÉTROITE : ce qui dépasse des outils des segments, et si « À revoir » se clique là où il est.
JS_REVIEW_TOOLS = """() => {
    const next = document.querySelector('[data-segments="review-next"]'), tools = next.closest('.wama-segments-tools');
    next.scrollIntoView({block: 'center'});
    const frame = tools.closest('.wama-brick-section, .grid-stack-item-content').getBoundingClientRect();
    const at = next.getBoundingClientRect(), hit = document.elementFromPoint((at.left + at.right) / 2, (at.top + at.bottom) / 2);
    return {out: [...tools.children].filter(e => e.offsetWidth).filter(e => { const r = e.getBoundingClientRect();
                return r.right > frame.right + 1 || r.left < frame.left - 1; }).map(e => e.dataset.segments || e.className),
            reached: !!hit && next.contains(hit), width: Math.round(frame.width)}; }"""


#: La vraie ligne de temps, montée le temps de la mesure, avec UNE marque de petit écart (de 10 à 50 s sur 60).
JS_LEVEL_LANE = """() => {
    const host = document.createElement('div');
    host.id = 'wamaLevelProbe';
    host.style.cssText = 'position:fixed;left:40px;top:120px;width:600px;z-index:99999;background:var(--wama-edit-grid)';
    document.body.appendChild(host);
    const track = Object.assign({key: 'probe', label: 'Accord', entries: [
        {mark: {start: 10, end: 50, level: 'accord', exact: false}, rank: 0}]},
        {color_by: 'level', scale: 'severity', steps: WamaAgreement.LEVELS, shade_by: 'exact'});
    WamaTimeline.mount(host, {axis: WamaAxis.create({duration: 60}), options: {wave: false, window: 'all'},
                              tracks: () => [track]}).redraw();
    const bar = host.querySelector('.wama-timeline-lane-bar').getBoundingClientRect();
    return {x: Math.round(bar.left + bar.width / 6) - 6, y: Math.round(bar.bottom) - 4}; }"""


def _edge_contrast(page, x, y):
    """Le contraste (WCAG) d'un liseré ou d'un bord de marque contre ce qui le précède à gauche, lu sur les
    PIXELS : le fond d'une page est un dégradé."""
    import io
    from PIL import Image
    shot = page.screenshot(clip={'x': x, 'y': y, 'width': 11, 'height': 1})
    image = Image.open(io.BytesIO(shot)).convert('RGB')

    def light(pixel):
        parts = [c / 255 / 12.92 if c / 255 <= .03928 else ((c / 255 + .055) / 1.055) ** 2.4 for c in pixel]
        return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]
    ground, *others = [light(image.getpixel((x, 0))) for x in range(image.width)]
    return round(max((max(ground, o) + .05) / (min(ground, o) + .05) for o in others), 2)


def _narrow_and_light(ed, checks):
    """Les mêmes repères sur une page étroite et sur un thème clair (2026-12-29) : « À revoir » reste dans sa
    brique et se clique ; le liseré vert clair, cerné, se voit (3 pour 1, le seuil d'un élément d'interface)."""
    page = ed.page
    page.wait_for_selector('.seg-row[data-level]', timeout=30000)
    was = page.viewport_size
    for width in (1000, 700, 390):
        page.set_viewport_size({'width': width, 'height': was['height']})
        page.wait_for_timeout(700)
        seen = page.evaluate(JS_REVIEW_TOOLS)
        checks.append((not seen['out'] and seen['reached'], f"page de {width} px : « À revoir » atteint ({seen})"))
    page.set_viewport_size(was)
    page.wait_for_timeout(700)
    theme = page.evaluate("() => document.documentElement.getAttribute('data-wama-theme')")
    for key in ('light', 'dark'):
        page.evaluate("k => document.documentElement.setAttribute('data-wama-theme', k)", key)
        page.wait_for_timeout(600)
        box = page.locator('.seg-row[data-level="accord"][data-exact="false"]').first.bounding_box()
        seen = _edge_contrast(page, box['x'] - 11, box['y'] + box['height'] / 2)
        checks.append((seen >= 3, f"thème « {key} » : liseré vert clair à {seen} pour 1"))
        lane = page.evaluate(JS_LEVEL_LANE)
        page.wait_for_timeout(200)
        seen = _edge_contrast(page, lane['x'], lane['y'])
        page.evaluate("() => document.getElementById('wamaLevelProbe').remove()")
        checks.append((seen >= 3, f"thème « {key} » : marque de la ligne de temps à {seen} pour 1"))
    page.evaluate("k => k == null ? document.documentElement.removeAttribute('data-wama-theme')"
                  " : document.documentElement.setAttribute('data-wama-theme', k)", theme)


#: La brique Propositions telle qu'on la voit : ses lignes, le cran de son filtre et ce que chacun dit.
JS_PROPOSALS = """() => {
    const f = document.querySelector('.wama-proposals-filter');
    return {rows: [...document.querySelectorAll('.wama-proposal')].map(r => {
                const n = r.querySelector('.wama-proposal-text ins'); return n ? n.textContent.trim() : ''; }),
            offered: f && !f.classList.contains('d-none') ? [...f.options].map(o => o.textContent) : [],
            filter: f ? f.value : null,
            kinds: [...document.querySelectorAll('.wama-proposals-accept [data-kind]')].map(k => k.textContent)}; }"""


def _proposals(ed, checks):
    """Le FILTRE des propositions et la FIDÉLITÉ de la card (2026-12-28) : un verbatim montre tout ; un cran
    plus haut laisse les petits écarts, « les rouges » n'en garde aucune ici ; « Cohérence », choisie dans
    « Document », masque les petits écarts SANS recharger et s'enregistre ; « Tout accepter » n'applique que
    ce qui se voit et laisse les mots d'une autre version, que le menu accepte par type (2026-12-30). Joué
    en dernier : la page se recharge."""
    page, box = ed.page, '.wama-proposals-filter'

    def read():
        page.wait_for_timeout(SETTLE_MS)
        return page.evaluate(JS_PROPOSALS)
    seen = read()
    checks.append((len(seen['rows']) == 3 and seen['filter'] == 'all' and [t[-3:] for t in seen['offered']]
                   == ['(0)', '(2)', '(3)'], f"verbatim : tout est montré ({seen})"))
    page.select_option(box, 'doubts')
    hidden = read()
    checks.append((len(hidden['rows']) == 2 and hidden['filter'] == 'doubts', f"petit écart masqué ({hidden})"))
    page.select_option(box, 'errors')
    checks.append((not read()['rows'], "« les rouges » : rien ici"))
    page.select_option(box, 'all')
    checks.append((read() == seen, "remontrées par le même filtre"))
    page.reload(wait_until='networkidle', timeout=45000)
    page.wait_for_selector('.wama-proposal', timeout=30000)
    n = ed.state()['posted']
    page.select_option('[data-settings] [name="fidelity"]', 'coherence')
    saved = ed.wait_posted(n, '"fidelity":"coherence"')
    opened = read()
    checks.append((len(opened['rows']) == 2 and opened['filter'] == 'doubts',
                   f"« Cohérence » choisie sur la page : masqué sans recharger ({opened})"))
    checks.append((saved is not None, f"le choix part à l'enregistrement ({(saved or {}).get('url')})"))
    page.click('.wama-proposals-accept .btn:not(.dropdown-toggle)')
    page.wait_for_timeout(SETTLE_MS)
    texts = ' '.join(ed.state()['texts'])
    checks.append(('euh' not in texts and 'treize' not in texts and 'premier' in texts,
                   f"« Tout accepter » laisse le masqué et l'autre version ({texts})"))
    page.select_option(box, 'all')
    page.wait_for_timeout(SETTLE_MS)
    offered = read()['kinds']
    for kind in ('minor', 'variation'):
        page.click('.wama-proposals-accept .dropdown-toggle')
        page.click(f'.wama-proposals-accept [data-kind="{kind}"]')
        page.wait_for_timeout(SETTLE_MS)
    texts = ' '.join(ed.state()['texts'])
    checks.append((len(offered) == 2 and 'euh' in texts and 'treize' in texts,
                   f"le menu accepte un type à la fois ({offered} ; {texts})"))
    try:                                  # la liste suit l'édition à distance : attendre l'état, pas une durée
        page.wait_for_function("() => !document.querySelector('.wama-proposal')", timeout=8000)
    except Exception:
        pass                              # le contrôle ci-dessous dira ce qui reste
    left = read()
    checks.append((not left['rows'] and len(left['offered']) == 3,
                   f"tout décidé, le filtre reste : « À revoir » suit son cran ({left})"))


def _with_proposals(transcript):
    """Deux désaccords entre versions sur le témoin — une hésitation, et un mot qui change le sens — et une
    correction du contrôle de cohérence."""
    from wama.common.services import text_proposals
    type(transcript).objects.filter(pk=transcript.pk).update(language='fr', fidelity='verbatim')
    transcript.refresh_from_db()
    value = transcript.corrected_segments_json or transcript.segments_json
    text_proposals.replace(transcript, 'variation', [
        text_proposals.proposal(s['start_time'], word, other) for s in value
        for word, other in (('deux', 'euh deux'), ('trois', 'treize')) if word in s['text']])
    text_proposals.replace(transcript, 'coherence', [text_proposals.proposal(value[0]['start_time'], 'un', 'premier')])


def _with_a_fusion(transcript):
    """Le témoin porte la fusion de deux versions : « un » identique, une hésitation sur « deux », un autre
    mot pour « trois ». Rend le chemin de l'analyse, à retirer."""
    import json
    from django.conf import settings
    from django.utils import timezone
    from wama.common.models import JOB_SUCCESS, ProcessRun
    from wama.common.services.fusion_process import FUSION_KEY
    from wama.common.services.process_runs import address
    from wama.common.utils.media_paths import app_media_dir
    from wama_data.functions.fusion.versions import vote_timed_text
    value = transcript.segments_json
    other = [dict(s, text={'deux': 'deux euh', 'trois': 'treize'}.get(s['text'], s['text'])) for s in value]
    rel = f"{app_media_dir('transcriber', transcript.user_id, 'output')}/wama_temoin_fusion_{transcript.pk}.json"
    target = os.path.join(settings.MEDIA_ROOT, rel)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'w', encoding='utf-8') as handle:
        json.dump(vote_timed_text({'a': value, 'b': other}), handle)
    ProcessRun.objects.create(**address(transcript), node_id=FUSION_KEY, process_key=FUSION_KEY,
                              status=JOB_SUCCESS, output_ref=rel, finished_at=timezone.now())
    return target


def _with_a_leveled_version(transcript):
    """Le témoin reçoit la sortie du process `level` : une copie de son audio, rangée comme une
    sortie de la card (`leveled_audio`), le nivellement demandé. Rend le chemin à retirer."""
    import shutil
    from django.conf import settings
    from wama.common.utils.media_paths import app_media_dir
    rel_dir = app_media_dir('transcriber', transcript.user_id, 'output')
    os.makedirs(os.path.join(settings.MEDIA_ROOT, rel_dir), exist_ok=True)
    rel = f"{rel_dir}/wama_temoin_leveled_{transcript.pk}.wav"
    target = os.path.join(settings.MEDIA_ROOT, rel)
    shutil.copyfile(transcript.audio.path, target)
    type(transcript).objects.filter(pk=transcript.pk).update(level_speech=True, leveled_audio=rel)
    return target


def check_editor_parity(form=None):
    """Les lignes « éditeur » de la matrice de parité, chacune par son geste."""
    from django.core.cache import cache
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services import process_runs, text_proposals
    from wama.common.services.fusion_process import FUSION_KEY
    from wama.common.services.nightly_tests import SkipScenario
    from wama.transcriber.workers import WRITE_TTL, write_channel
    from .ui_smoke import _garde_de_montage, _test_account_id, _test_session_key, _total_nettoye

    form = form or os.environ.get('WAMA_EDITOR_PARITY_FORM') or FORM
    selectors = dict(PAGES[form])
    sessions_before = _session_keys()
    token, uid = _test_session_key('transcriber'), _test_account_id('transcriber')
    if not (token and uid):
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    faults, steps = [], [f"forme « {form} »"]
    with _garde_de_montage('transcriber', 'editor_parity') as cleaned:
        # Le premier témoin est seul de son entrée ; le troisième est une autre version du deuxième.
        made = _mount_transcripts(uid, count=3, gap=True, corrected=True)
        pk = made[0].pk
        leveled = _with_a_leveled_version(made[0])
        _with_proposals(made[0])
        fused = _with_a_fusion(made[0])
        _with_another_version(made[1], made[2])
        compared = _with_a_fusion(made[1])
        name, extra = selectors.pop('url')
        url = BASE_URL.rstrip('/') + reverse(name, args=[*extra, pk])
        facing_url = BASE_URL.rstrip('/') + reverse(name, args=[*extra, made[1].pk])
        facing = dict(selectors, player=selectors['player'].format(pk=made[1].pk))
        selectors['player'] = selectors['player'].format(pk=pk)
        results_key = write_channel(pk).key('results')

        def seed(result):
            """Ce que la boucle serveur des modes d'écriture déposerait (`workers.live_write`)."""
            cache.set(results_key, (cache.get(results_key) or []) + [result], WRITE_TTL)

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
                try:
                    ctx, page, resp, errors = _desktop_page(browser, token, url)
                    try:
                        wrong = _exiger_la_page(page, resp, url)
                        if wrong:
                            faults.append(f"éditeur : {wrong[1]}")
                        else:
                            page.wait_for_selector('.seg-row[data-i="2"]', timeout=30000)
                            _wait_player(page)
                            page.wait_for_timeout(800)
                            ed = _Editor(page, selectors)
                            parts = (_transport, _shuttle, _keys_after_click, _navigation, _editing, _bornes,
                                     _toggles, lambda e, c: _writing(e, c, seed), _panel, _views, _versions,
                                     _agreement, _narrow_and_light, _proposals)
                            labels = ('Transport', 'Shuttle', 'Clavier après un clic', 'Navigation', 'Édition',
                                      'Bornes', 'Bascules',
                                      "Modes d'écriture", 'Volet', 'Vues', 'Versions', 'Accord',
                                      'Page étroite, thème clair', 'Propositions')
                            for part, label in zip(parts, labels):
                                checks = []
                                try:
                                    part(ed, checks)
                                except Exception as exc:          # un geste qui casse n'arrête pas les autres
                                    checks.append((False, f"geste interrompu : {str(exc)[:160]}"))
                                _collect(f"éditeur · {label}", checks, [], faults, steps)
                            if errors:
                                faults.append(f"éditeur : erreurs JS {errors}")
                    finally:
                        ctx.close()
                    ctx, page, resp, errors = _desktop_page(browser, token, facing_url)
                    checks = []
                    try:
                        page.wait_for_selector('.seg-row[data-i="2"]', timeout=30000)
                        _wait_player(page)
                        _side_by_side(_Editor(page, facing), checks, f'card:{made[2].pk}')
                    except Exception as exc:
                        checks.append((False, f"geste interrompu : {str(exc)[:160]}"))
                    finally:
                        ctx.close()
                    _collect("éditeur · Deux versions côte à côte", checks, [], faults, steps)
                    if errors:
                        faults.append(f"deux versions : erreurs JS {errors}")
                finally:
                    browser.close()
        except SkipScenario:
            raise
        except Exception as exc:
            raise SkipScenario(_motif_skip(exc))
        finally:
            cache.delete(results_key)
            _drop_new_sessions(sessions_before)
            for t in made:
                text_proposals.forget(t)
                process_runs.lines(t).filter(node_id=FUSION_KEY).delete()
                try:
                    t.audio.delete(save=False)
                except Exception:
                    pass
            for own in (leveled, fused, compared):
                if os.path.exists(own):
                    os.remove(own)
    if cleaned:
        steps.append(f"{_total_nettoye(cleaned)} objet(s) de montage retiré(s)")
    if faults:
        return False, ' ; '.join(faults)
    return True, ' → '.join(steps)


def register_editor_scenarios():
    """Enregistre `transcriber.editor_parity`."""
    from wama.common.services.nightly_tests import register
    register(
        id="transcriber.editor_parity", app="transcriber", stage="ui",
        description=("Parité de l'éditeur du transcriber, geste par geste (ROUTE §F3b) : aller à, sauts, "
                     "vitesse, shuttle J/K/L et arrière silencieux, clavier après un clic et Ctrl+Espace "
                     "en saisie, Tab, modes Navigation/Édition, coupe, "
                     "fusions, compactage, locuteur, relecture, enregistrement, terminer, outil Bornes, "
                     "modes d'écriture et propositions, titre, intervenants, dernière transcription, "
                     "onde, minimap, carte de chaleur, ▶ de segment, surlignage, accord des versions "
                     "dans le texte et passage suivant à revoir, petits écarts "
                     "entre versions masqués ou montrés, deux versions côte à côte — sondé par l'audio, "
                     "le DOM et le corps des écritures refusées"),
        run=lambda ctx: check_editor_parity(),
        timeout_s=480, vram_gb=0.0,
    )
