/**
 * wama-page-controls.js — les CONTRÔLES DE PAGE (2026-10-29, décision de Fabien : « une barre de
 * page », `WAMA_VOLETS §3-ter`).
 *
 * Ce qui vaut pour TOUTE la page vit dans l'en-tête, jamais dans une brique : une brique se
 * déplace, s'empile, part dans une autre fenêtre — le bouton qui défait une mauvaise disposition
 * ne doit pas pouvoir s'y perdre. Deux contrôles :
 *   • le CADENAS (`#wamaLayoutToggle`), montré quand la page offre une disposition : modifier /
 *     figer ; ouverte, un BANDEAU dit les gestes et porte « Disposition par défaut » et « Figer » ;
 *   • l'AIDE de la page (`#wamaPageHelpToggle`, et la touche `?`) : les raccourcis clavier des
 *     briques de CETTE page, lus au registre (`UIBrick.shortcuts`), la disposition et les gestes.
 * Et pour qu'on le DÉCOUVRE sans le deviner : une BULLE au premier passage (une fois par compte,
 * gardé au serveur) ; l'infobulle d'un bouton qu'une touche actionne dit cette touche, lue au
 * registre (`Shortcut.targets`) — jamais écrite à la main dans la brique ; le texte des gestes est
 * celui du serveur (`surfaces.LAYOUT_HELP`), que l'assistant dit aussi.
 *
 * Ce qu'une page apporte, elle le DÉCLARE ici (aucune liste écrite dans ce module) :
 *   WamaPageControls.offerLayout({subject, frozen(), setFrozen(on), reset(),
 *                                 palette, layout(), prepare(entry),     // la palette des briques
 *                                 propose: {url, page},                  // « Proposer » l'agencement
 *                                 resetTo: {url, page}});                // « Par défaut » = un agencement validé
 *   WamaPageControls.layoutChanged();                 // la disposition a changé d'état
 *   WamaPageControls.addShortcuts(function () { return [{title, items}]; });
 *   WamaPageControls.addHelp(function () { return ['un geste', …]; });
 *   WamaPageControls.openHelp();
 * Les briques de PAGE (la file, l'inspecteur, la visionneuse) viennent du serveur
 * (`volet.page_controls_config`, bloc `wama-page-controls`), chacune avec ce qui dit qu'elle est
 * sur la page (`present`).
 */
(function (global) {
    'use strict';

    var layoutProvider = null;
    var shortcutProviders = [];
    var helpProviders = [];
    var banner = null, modal = null;
    var me = document.currentScript;

    // ── La PALETTE des briques (2026-12-05, `wama-brick-palette.js`) ─────────────────────────────
    // Ouverte avec la disposition, refermée avec elle ; son module n'est chargé qu'à ce moment-là.
    /** Sous cette largeur la disposition n'a qu'une colonne et ne se garde pas : pas de palette.
     *  Le seuil est celui de la grille (`WamaBrickLayout.narrow`). */
    function narrow() { return (global.WamaBrickLayout || {}).narrow || 0; }
    function withPalette(then) {
        var App = global.WamaApp, src = me && me.dataset.paletteJs;
        if (!layoutProvider || !layoutProvider.palette || !src || global.innerWidth < narrow()) return;
        App.loadScript(src, function () { return !!global.WamaBrickPalette; })
            .then(function () { then(global.WamaBrickPalette); })
            .catch(function (e) { if (App.toast) App.toast('Palette indisponible : ' + e.message, 'warning'); });
    }
    function showPalette(open) {
        if (!open) { if (global.WamaBrickPalette) global.WamaBrickPalette.hide(); return; }
        withPalette(function (palette) { if (isOpen()) palette.show(layoutProvider); });
    }

    function esc(t) {
        var d = document.createElement('div'); d.textContent = t == null ? '' : t;
        return d.innerHTML;
    }
    function call(fn) { try { return typeof fn === 'function' ? fn() : fn; } catch (e) { return null; } }

    function serverConfig() {
        var source = document.getElementById('wama-page-controls');
        if (!source) return { shortcuts: [] };
        try { return JSON.parse(source.textContent) || { shortcuts: [] }; }
        catch (e) { return { shortcuts: [] }; }
    }
    var config = serverConfig();
    // Les touches que le COMPTE a réglées pour les briques de page (`WAMA_VOLETS §3-ter`,
    // 2026-11-15) : données au clavier commun, comme une surface donne les siennes.
    if (global.WamaKeys) Object.keys(config.keys || {}).forEach(function (brick) {
        global.WamaKeys.remap(brick, config.keys[brick]);
    });

    // ── La disposition ───────────────────────────────────────────────────────────────────────
    function isOpen() { return !!layoutProvider && !call(layoutProvider.frozen); }

    function sync() {
        var btn = document.getElementById('wamaLayoutToggle');
        if (btn) {
            var item = btn.closest('[data-page-control]') || btn;
            item.hidden = !layoutProvider;
            var open = isOpen();
            var subject = (layoutProvider && layoutProvider.subject) || 'de la page';
            btn.innerHTML = '<i class="fas ' + (open ? 'fa-lock-open' : 'fa-lock') + '"></i>';
            btn.title = (open ? 'Figer la disposition ' : 'Modifier la disposition ') + subject;
            btn.setAttribute('aria-label', btn.title);
            btn.setAttribute('aria-pressed', open ? 'true' : 'false');
            btn.classList.toggle('active', open);
        }
        showBanner(isOpen());
        showPalette(isOpen());
        // Les cards se rangent aussi quand la disposition est modifiable (`wama-card-layout.js`).
        document.dispatchEvent(new CustomEvent('wama:arranging', { detail: { open: isOpen() } }));
    }

    function setFrozen(on) {
        if (!layoutProvider) return Promise.resolve();
        return Promise.resolve(layoutProvider.setFrozen(on)).then(sync, function (e) {
            if (global.WamaApp && global.WamaApp.toast) {
                global.WamaApp.toast('Disposition indisponible : ' + (e && e.message || e), 'danger');
            }
        });
    }

    /** « Proposer » (2026-12-06, `WAMA_VOLETS §3-ter`) : l'agencement gardé de CETTE page, dont la
     *  promotion est demandée aux administrateurs — la route de la page « Agencements »
     *  (`page_layout_propose`), en JSON ; on reste sur la page, le serveur dit ce qui s'est passé. */
    function propose(button) {
        var App = global.WamaApp, target = layoutProvider && layoutProvider.propose;
        if (!target || !App) return;
        button.disabled = true;
        postPage(target).then(function (res) {
            if (App.toast) App.toast(res.message || res.error || 'Échec', res.ok ? 'success' : 'warning');
        }).catch(function (e) {
            if (App.toast) App.toast('Échec : ' + (e && e.message || e), 'danger');
        }).then(function () { button.disabled = false; });
    }

    /** Une route de la page « Agencements » pour CETTE page (`{url, page}`), en JSON — après le dernier
     *  geste ENREGISTRÉ (`saved()` de la disposition) : le serveur lit la disposition gardée. */
    function postPage(target) {
        var App = global.WamaApp, layout = call(layoutProvider.layout);
        var ready = layout && layout.saved ? layout.saved() : Promise.resolve();
        return ready.then(function () {
            return App.csrfFetch(target.url, App.csrfToken(), {
                method: 'POST', body: new URLSearchParams({ page: target.page }),
                headers: { 'Accept': 'application/json' },
            });
        }).then(function (r) { return r.json(); });
    }

    /** « Par défaut » : la disposition que la page déclare (`reset()` du fournisseur) — sauf quand
     *  son défaut est un AGENCEMENT validé (`resetTo`, servi par le serveur) : le serveur oublie
     *  alors la disposition du compte (« Rétablir » de la page « Agencements »), et la page se recharge sur
     *  ce défaut (2026-12-06). */
    function resetLayout() {
        var App = global.WamaApp, target = layoutProvider.resetTo;
        if (!target || !App) { layoutProvider.reset(); return; }
        postPage(target).then(function (res) {
            if (res.ok) { global.location.reload(); return; }
            if (App.toast) App.toast(res.error || 'Échec', 'warning');
        }).catch(function (e) {
            if (App.toast) App.toast('Échec : ' + (e && e.message || e), 'danger');
        });
    }

    // ── L'AFFICHAGE de la page (2026-12-27, demande de Fabien) : le menu du bouton des volets, `data-page-display`.
    /** « Disposition par défaut » sans ouvrir le cadenas : les volets se déploient (un téléphone garde les siens),
     *  et la disposition gardée, s'il y en a une, s'oublie — après question : ici on ne la modifiait pas. */
    function defaultDisplay() {
        var App = global.WamaApp, layout = layoutProvider && call(layoutProvider.layout), kept = !!layout && !!layout.kept().mark;
        var asked = kept && App && App.ask ? App.ask({ danger: false, okLabel: 'Remettre par défaut',
            text: 'Remettre cette page dans sa disposition par défaut ? Les places et les tailles que vous y avez choisies seront oubliées.' })
            : Promise.resolve({ ok: true });
        return asked.then(function (answer) {
            if (!answer.ok) return;
            var panels = global.WamaPanels;
            if (panels && !panels.isNarrow()) panels.setAll(false);
            if (kept) resetLayout();
        });
    }

    /** Le PLEIN ÉCRAN de la zone centrale : ni en-tête, ni volets, ni pied de page (`body.wama-full-screen`,
     *  `wama-panel-toggle.css`), et celui du navigateur quand il l'accorde (il faut un geste ; un iPhone le refuse).
     *  Rien n'est gardé : les volets reviennent comme ils étaient. Échap ou son bouton en sortent. */
    var leave = null;
    function isFullScreen() { return document.body.classList.contains('wama-full-screen'); }
    function setFullScreen(on) {
        var root = document.documentElement;
        on = !!on;
        if (on === isFullScreen()) return;
        document.body.classList.toggle('wama-full-screen', on);
        if (on && !leave) {
            leave = document.createElement('button');
            leave.type = 'button';
            leave.className = 'wama-full-screen-leave';
            leave.title = 'Quitter le plein écran (Échap)';
            leave.setAttribute('aria-label', leave.title);
            leave.innerHTML = '<i class="fas fa-minimize"></i>';
            leave.addEventListener('click', function () { setFullScreen(false); });
            document.body.appendChild(leave);
        }
        if (on && root.requestFullscreen && !document.fullscreenElement) root.requestFullscreen().catch(function () {});
        if (!on && document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(function () {});
        setTimeout(function () { global.dispatchEvent(new Event('resize')); }, 260);     // la grille reprend la largeur
    }
    // Échap au navigateur en plein écran n'arrive pas à la page : c'est lui qui dit en être sorti.
    document.addEventListener('fullscreenchange', function () { if (!document.fullscreenElement) setFullScreen(false); });

    /** Le BANDEAU de la disposition modifiable. Ses issues (« Disposition par défaut », « Proposer »,
     *  « Figer ») prennent la place du logo DANS l'en-tête : elles ne recouvrent jamais un panneau — posées
     *  sous l'en-tête, elles masquaient les titres qu'on glisse justement (vu au scénario
     *  `common.surface_stack`). Les gestes s'affichent dessous, en texte qui laisse passer le
     *  pointeur et s'efface de lui-même ; ils restent dans l'aide de la page. */
    var hint = null;
    function showBanner(open) {
        var header = document.querySelector('.wama-header');
        if (header) header.classList.toggle('wama-arranging', open);
        if (!open) {
            if (banner) banner.hidden = true;
            if (hint) hint.hidden = true;
            return;
        }
        var host = document.querySelector('.wama-header-container') || document.body;
        if (!banner) {
            banner = document.createElement('div');
            banner.className = 'wama-layout-banner';
            banner.setAttribute('role', 'status');
            // Compact : le cadenas ouvert (coloré) et les gestes dessous disent déjà le mode — le
            // libellé « Disposition modifiable » ne sert qu'au lecteur d'écran (une barre où il se
            // voyait débordait sur le volet, captures du 29/10).
            banner.innerHTML =
                '<span class="visually-hidden">Disposition modifiable</span>' +
                '<button type="button" class="btn btn-sm btn-outline-secondary" data-page-layout="palette" title="Palette des briques : en remettre, en ajouter">' +
                '<i class="fas fa-puzzle-piece me-1"></i><span class="wama-header-label">Briques</span></button>' +
                '<button type="button" class="btn btn-sm btn-outline-secondary" data-page-layout="reset" title="Disposition par défaut">' +
                '<i class="fas fa-table-cells-large me-1"></i><span class="wama-header-label">Par défaut</span></button>' +
                '<button type="button" class="btn btn-sm btn-outline-secondary" data-page-layout="propose" title="Proposer cette disposition par défaut : validée par un administrateur, elle devient celle de la page pour tous ceux qui ne l’ont pas disposée">' +
                '<i class="fas fa-share-from-square me-1"></i><span class="wama-header-label">Proposer</span></button>' +
                '<button type="button" class="btn btn-sm btn-primary" data-page-layout="freeze" title="Figer la disposition">' +
                '<i class="fas fa-lock me-1"></i><span class="wama-header-label">Figer</span></button>';
            banner.addEventListener('click', function (ev) {
                var b = ev.target.closest('[data-page-layout]');
                if (!b || !layoutProvider) return;
                if (b.dataset.pageLayout === 'reset') resetLayout();
                else if (b.dataset.pageLayout === 'propose') propose(b);
                else if (b.dataset.pageLayout === 'palette') {
                    withPalette(function (palette) { palette.toggle(layoutProvider); });
                }
                else setFrozen(true);
            });
            host.appendChild(banner);
            hint = document.createElement('div');
            hint.className = 'wama-layout-hint';
            hint.setAttribute('aria-hidden', 'true');      // l'aide de la page dit les gestes en entier
            document.body.appendChild(hint);
        }
        // La phrase COURTE (2026-12-25 : le texte entier couvrait la page) ; le détail est dans l'aide.
        var text = config.layout_hint || config.layout_help || '';
        banner.title = text;
        banner.querySelector('[data-page-layout="palette"]').hidden =
            !layoutProvider.palette || global.innerWidth < narrow();
        banner.querySelector('[data-page-layout="propose"]').hidden = !layoutProvider.propose;
        banner.hidden = false;
        hint.textContent = text;
        hint.hidden = !text;
        // Rejouer l'effacement à chaque ouverture : la classe retirée puis remise relance l'animation.
        hint.classList.remove('is-fading');
        void hint.offsetWidth;
        hint.classList.add('is-fading');
    }

    // ── L'allure des briques, cadenas fermé (2026-12-26, `_brick_opacity.html`) : le réglage du compte se voit
    // pendant qu'on le glisse, et se garde quand on le lâche. Refusé, il revient à ce qui est gardé.
    function setOpacity(box, value) {
        document.documentElement.style.setProperty('--wama-account-opacity', value + '%');
        box.querySelector('input').value = value;
        box.querySelector('output').textContent = value;
    }
    function keepOpacity(box, value) {
        var App = global.WamaApp, range = box.querySelector('input'), body = new FormData();
        body.append('opacity', value);
        App.csrfFetch(box.dataset.wamaBrickOpacity, App.csrfToken(), { method: 'POST', body: body })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (!d.ok) throw new Error(d.error);
                range.defaultValue = d.opacity;
                setOpacity(box, d.opacity);
            }).catch(function (e) {
                setOpacity(box, range.defaultValue);
                App.toast('Cadre des briques non gardé : ' + (e && e.message || e), 'danger');
            });
    }
    ['input', 'change', 'click'].forEach(function (kind) {
        document.addEventListener(kind, function (ev) {
            var box = ev.target.closest && ev.target.closest('[data-wama-brick-opacity]');
            if (!box) return;
            var back = kind === 'click' && ev.target.closest('[data-default]');
            if (kind === 'input') setOpacity(box, ev.target.value);
            else if (kind === 'change') keepOpacity(box, ev.target.value);
            else if (back) { setOpacity(box, back.dataset.default); keepOpacity(box, ''); }
        });
    });

    // ── Les raccourcis de la page ────────────────────────────────────────────────────────────
    /** Une brique de page est-elle sur la page ? `always` (chargée par la page de base), sinon
     *  un sélecteur que le serveur a dérivé de sa déclaration. */
    function present(group) {
        if (group.present === 'always') return true;
        try { return !!(group.present && document.querySelector(group.present)); }
        catch (e) { return false; }
    }

    function shortcutGroups() {
        var groups = (config.shortcuts || []).filter(present).map(function (g) {
            return { title: g.title, items: g.items };
        });
        shortcutProviders.forEach(function (p) { (call(p) || []).forEach(function (g) { groups.push(g); }); });
        return groups;
    }

    function keysHtml(groups) {
        var mine = config.help_shortcut || {};
        var own = mine.label ? '<div class="wama-keys-group"><b>Cette page</b><ul><li><kbd>' + esc(mine.label) +
            '</kbd> ' + esc(mine.action) + '</li></ul></div>' : '';
        return own + groups.map(function (group) {
            return '<div class="wama-keys-group"><b>' + esc(group.title) + '</b><ul>' +
                (group.items || []).map(function (s) {
                    return '<li title="' + esc(s.where) + '"><kbd>' + esc(s.label) + '</kbd> ' +
                        esc(s.action) + (s.scope === 'field' ? ' <i>(' + esc(s.where) + ')</i>' : '') +
                        '</li>';
                }).join('') + '</ul></div>';
        }).join('');
    }

    // ── L'aide de la page ────────────────────────────────────────────────────────────────────
    function buildModal() {
        modal = document.createElement('div');
        modal.className = 'modal fade wama-page-help';
        modal.id = 'wamaPageHelpModal';
        modal.tabIndex = -1;
        modal.setAttribute('aria-labelledby', 'wamaPageHelpTitle');
        modal.setAttribute('aria-hidden', 'true');
        modal.innerHTML =
            '<div class="modal-dialog modal-lg modal-dialog-scrollable"><div class="modal-content">' +
            '<div class="modal-header"><h5 class="modal-title" id="wamaPageHelpTitle">' +
            '<i class="fas fa-circle-question me-2"></i>Aide de cette page</h5>' +
            '<button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Fermer"></button></div>' +
            // « Écouter » DÉCLARÉ (la voix commune, `wama-assistant-voice.js`) : un bouton par titre de
            // section, le texte lu au clic — donc celui que la fenêtre montre à ce moment-là
            // (2026-12-08, Fabien : l'aide des raccourcis aussi, pour l'accessibilité).
            '<div class="modal-body" data-wama-listen="sections" data-wama-listen-levels="h6">' +
            '<section data-help="keys"><h6><i class="fas fa-keyboard me-1"></i>Raccourcis clavier</h6>' +
            '<div class="wama-help-keys"></div></section>' +
            '<section data-help="layout"><h6><i class="fas fa-table-cells-large me-1"></i>Disposition</h6>' +
            '<p class="wama-help-layout"></p>' +
            '<button type="button" class="btn btn-sm btn-outline-primary" data-page-layout="open">' +
            '<i class="fas fa-lock-open"></i> Modifier la disposition</button></section>' +
            '<section data-help="gestures"><h6><i class="fas fa-hand-pointer me-1"></i>Gestes</h6>' +
            '<ul class="wama-help-gestures"></ul></section>' +
            '</div></div></div>';
        modal.addEventListener('click', function (ev) {
            if (!ev.target.closest('[data-page-layout="open"]')) return;
            hideModal();
            setFrozen(false);
        });
        document.body.appendChild(modal);
    }

    function fillModal() {
        modal.querySelector('.wama-help-keys').innerHTML = keysHtml(shortcutGroups());
        var layoutSection = modal.querySelector('[data-help="layout"]');
        layoutSection.hidden = !layoutProvider;
        if (layoutProvider) {
            modal.querySelector('.wama-help-layout').textContent =
                (config.layout_controls || '') + ' ' + (config.layout_help || '');
            modal.querySelector('[data-page-layout="open"]').hidden = isOpen();
        }
        var gestures = [];
        helpProviders.forEach(function (p) { (call(p) || []).forEach(function (g) { if (g) gestures.push(g); }); });
        modal.querySelector('[data-help="gestures"]').hidden = !gestures.length;
        modal.querySelector('.wama-help-gestures').innerHTML =
            gestures.map(function (g) { return '<li>' + esc(g) + '</li>'; }).join('');
    }

    function hideModal() {
        var Modal = global.bootstrap && global.bootstrap.Modal;
        if (modal && Modal) Modal.getOrCreateInstance(modal).hide();
    }

    function openHelp(section) {
        if (!modal) buildModal();
        fillModal();
        var Modal = global.bootstrap && global.bootstrap.Modal;
        if (Modal) Modal.getOrCreateInstance(modal).show();
        else modal.classList.add('show');
        var target = section && modal.querySelector('[data-help="' + section + '"]');
        if (target) target.scrollIntoView({ block: 'start' });
    }

    // ── La BULLE du premier passage ──────────────────────────────────────────────────────────
    /** Une fois par COMPTE (gardé au serveur, `common:page_hint`), sous le cadenas, sur une page
     *  qui offre une disposition (décision de Fabien, 29/10 : « l'utilisateur ne va pas forcément
     *  comprendre qu'il peut modifier l'interface »). Montrée vaut vue : elle ne revient pas, qu'on
     *  clique ou non — une bulle qui revient à chaque page devient du bruit. */
    var hinted = false;
    function maybeHint() {
        var hintCfg = config.hint;
        if (hinted || !hintCfg || hintCfg.seen || !layoutProvider || isOpen()) return;
        var lock = document.getElementById('wamaLayoutToggle');
        if (!lock || !lock.offsetParent) return;          // barre de téléphone : pas de cadenas
        hinted = true;
        hintCfg.seen = true;
        var helpKey = (config.help_shortcut || {}).label;
        var bubble = document.createElement('div');
        bubble.className = 'wama-page-hint';
        bubble.setAttribute('role', 'dialog');
        bubble.setAttribute('aria-label', 'Réorganiser cette page');
        bubble.innerHTML =
            '<p><b>Cette page se réorganise.</b> Tirez le bord d’un panneau ou d’un volet pour le retailler. ' +
            'Le cadenas rend ses panneaux mobiles : déplacez-les, superposez-les, épinglez-les au bord de la fenêtre.' +
            (helpKey ? ' La touche <kbd>' + esc(helpKey) + '</kbd> liste ses raccourcis clavier.' : '') + '</p>' +
            '<div class="wama-page-hint-actions">' +
            '<button type="button" class="btn btn-sm btn-primary" data-hint="show">Me montrer</button>' +
            '<button type="button" class="btn btn-sm btn-outline-secondary" data-hint="ok">Compris</button></div>';
        var r = lock.getBoundingClientRect();
        bubble.style.left = Math.max(8, r.left + r.width / 2 - 22) + 'px';
        bubble.style.top = (r.bottom + 10) + 'px';
        // Elle ne gêne pas la page : son texte laisse passer le pointeur (seuls ses deux boutons le
        // prennent), et elle s'en va au premier geste ailleurs — un clic, une frappe — ou d'elle-même.
        // Posée au-dessus du haut de la page, elle masquait les outils qu'on venait utiliser (vu au
        // scénario `common.image_keys`).
        // La frappe passe par le clavier commun, en OBSERVATEUR (elle suit sans prendre la touche) :
        // aucune écoute du clavier de toute la page hors du module (`PageKeyListenersTest`).
        var offKeys = null;
        function dismiss() {
            bubble.remove();
            document.removeEventListener('pointerdown', outside, true);
            if (offKeys) { offKeys(); offKeys = null; }
        }
        function outside(ev) { if (!bubble.contains(ev.target)) dismiss(); }
        bubble.addEventListener('click', function (ev) {
            var b = ev.target.closest('[data-hint]');
            if (!b) return;
            dismiss();
            if (b.dataset.hint === 'show') setFrozen(false);
        });
        document.addEventListener('pointerdown', outside, true);
        if (global.WamaKeys) {
            offKeys = global.WamaKeys.register({ owner: 'page_hint', observe: true, handle: dismiss });
        }
        setTimeout(dismiss, 15000);
        document.body.appendChild(bubble);
        var App = global.WamaApp;
        if (App && App.csrfFetch) {
            App.csrfFetch(hintCfg.url, App.csrfToken(), { method: 'POST' }).catch(function () {});
        }
    }

    // ── Les touches dans les INFOBULLES ──────────────────────────────────────────────────────
    /** Le bouton qu'une touche actionne le dit dans son infobulle, lue au registre
     *  (`Shortcut.targets`, des briques de CETTE page) au moment où le pointeur ou le focus
     *  l'atteint — les briques montées tard (une surface) comprises. Une infobulle que la brique
     *  change elle-même reprend sa nouvelle base. */
    function keyTargets() {
        var out = [];
        shortcutGroups().forEach(function (g) {
            (g.items || []).forEach(function (s) { (s.targets || []).forEach(function (t) { out.push(t); }); });
        });
        return out;
    }
    function annotate(ev) {
        var el = ev.target && ev.target.closest ? ev.target.closest('button, a, [role="button"]') : null;
        if (!el) return;
        var labels = [];
        keyTargets().forEach(function (t) {
            try { if (el.matches(t.selector) && labels.indexOf(t.label) < 0) labels.push(t.label); }
            catch (e) { /* un sélecteur invalide ne casse pas la page */ }
        });
        if (!labels.length) return;
        var current = el.getAttribute('title') || '';
        var base = current === el.dataset.wamaKeysTitle ? (el.dataset.wamaTitle || '') : current;
        el.dataset.wamaTitle = base;
        el.title = (base ? base + ' ' : '') + '(' + labels.join(' · ') + ')';
        el.dataset.wamaKeysTitle = el.title;
    }
    document.addEventListener('pointerover', annotate, true);
    document.addEventListener('focusin', annotate, true);

    // ── Branchement ──────────────────────────────────────────────────────────────────────────
    function wire() {
        var lock = document.getElementById('wamaLayoutToggle');
        if (lock) lock.addEventListener('click', function () { setFrozen(isOpen()); });
        var help = document.getElementById('wamaPageHelpToggle');
        if (help) help.addEventListener('click', function () { openHelp('keys'); });
        document.querySelectorAll('[data-page-display]').forEach(function (item) {
            item.addEventListener('click', function () {
                if (item.dataset.pageDisplay === 'reset') defaultDisplay(); else setFullScreen(true);
            });
        });
        sync();
        setTimeout(maybeHint, 600);
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wire);
    else wire();

    // La touche de l'aide (`surfaces.PAGE_HELP_SHORTCUT`, « ? ») l'ouvre partout sur la page — le
    // clavier commun : jamais en saisie ni sous une couche.
    var helpKeyName = ((config.help_shortcut || {}).keys || [])[0];
    if (global.WamaKeys && helpKeyName) {
        global.WamaKeys.register({ owner: 'page_controls', scope: 'page', handle: function (e) {
            if (e.key !== helpKeyName || e.ctrlKey || e.metaKey || e.altKey) return false;
            openHelp('keys');
            return true;
        } });
    }
    if (global.WamaKeys) {
        global.WamaKeys.register({ owner: 'page_controls', scope: 'page', handle: function (e) {
            if (e.key !== 'Escape' || !isFullScreen()) return false;
            setFullScreen(false);
            return true;
        } });
    }

    global.WamaPageControls = {
        offerLayout: function (provider) { layoutProvider = provider; sync(); setTimeout(maybeHint, 600); },
        layoutChanged: sync,
        addShortcuts: function (fn) { shortcutProviders.push(fn); },
        addHelp: function (fn) { helpProviders.push(fn); },
        openHelp: openHelp,
        setFullScreen: setFullScreen,
        /** Les raccourcis que l'aide montrerait maintenant (les scénarios les lisent). */
        shortcutGroups: shortcutGroups,
    };
})(window);
