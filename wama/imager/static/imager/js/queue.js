/**
 * Imager — file de génération (P1 fondation) : polling → refreshCard via l'endpoint
 * card_html (partial serveur _generation_card = SOURCE UNIQUE du markup).
 * Remplace le repaint DOM manuel + le location.reload() au succès de l'ancien index.js.
 *
 * Tout ce qui est générique vient de wama-app-base.js (brique GLOBALE, jamais réécrite) :
 * WamaApp.Poller (boucle résiliente par id), WamaApp.getUrl, WamaApp.csrfFetch, WamaApp.toast.
 *
 * Contrats :
 *   .imager-card[data-id][data-status]  — cards des deux files (image + vidéo)
 *   WamaCycleButton (brique globale)    — ▶/↻ → endpoints start/restart existants,
 *                                         ⏹ → stop (le geste commun : révoquée, en échec)
 *   IMAGER_CONFIG.urls.{start,restart,stop,progress} (gabarits avec /0/),
 *   IMAGER_CARD.urls.cardHtml, IMAGER_CONFIG.csrfToken
 */
(function () {
    'use strict';

    const POLL_MS = 3000;

    function cfg() { return window.IMAGER_CONFIG || { urls: {} }; }
    function cardEl(id) { return document.querySelector('.imager-card[data-id="' + id + '"]'); }

    // ── Rafraîchissement d'UNE card depuis le serveur (source unique du markup) ──
    function refreshCard(id) {
        const tpl = (window.IMAGER_CARD && IMAGER_CARD.urls.cardHtml) || '';
        if (!tpl) return Promise.resolve();
        // Redemandée par la brique commune (WamaApp.fetchCard, portage 2026-09-22) — la vue
        // répond du HTML depuis le 2026-09-15 (ex-JSON `{html, status}`), comme les 9 autres.
        return WamaApp.fetchCard(tpl, id).then(function (fresh) {
            if (!fresh) return;
            const el = cardEl(id);
            if (el) el.replaceWith(fresh);
            sync();          // la card remplacée peut avoir changé d'état
        });
    }
    window.imagerRefreshCard = refreshCard;   // réutilisable (actions, modales)

    // ── Polling : brique commune, un poller par card en vol ──
    const poller = new WamaApp.Poller({
        urlTemplate: cfg().urls.progress,
        interval: POLL_MS,
        onData: function (id, data) {
            const el = cardEl(id);
            if (!el) { poller.stop(id); return; }
            // L'état de l'ÉLÉMENT (`data-element-status`) : `data-status` porte l'état MONTRÉ,
            // qui peut être « périmé » sous un élément terminé — le suivre ferait interroger sans fin.
            const status = (data.status || WamaApp.elementStatus(el)).toUpperCase();
            const prog = String(data.progress != null ? data.progress : '');
            if (status !== WamaApp.elementStatus(el) || prog !== el.dataset.lastProgress) {
                el.dataset.lastProgress = prog;
                refreshCard(id);
            }
            if (!WamaApp.isOpenStatus(status)) poller.stop(id);
        },
    });

    // Aligne l'ensemble des pollers sur le DOM (Poller.has garde de tout doublon).
    // [data-id] EXIGÉ : la card MÈRE de batch porte aussi .imager-card mais n'a pas d'id
    // d'item (data-status="batch") — sans ce filtre on pollait /progress/undefined/.
    function sync() {
        document.querySelectorAll('.imager-card[data-id][data-status]').forEach(function (el) {
            const id = el.dataset.id;
            if (WamaApp.isCardOpen(el)) poller.start(id);
            else poller.stop(id);
        });
    }

    // ── Actions du bouton de cycle (start/restart → endpoints existants, stop → le ⏹ commun) ──
    function post(url) {
        return WamaApp.csrfFetch(url, cfg().csrfToken, { method: 'POST' })
            .then(r => r.json().catch(() => ({})).then(j => ({ ok: r.ok, j: j })));
    }

    function wireCycle(rootId) {
        const root = document.getElementById(rootId);
        if (!root || !window.WamaCycleButton) return;
        WamaCycleButton.wire(root, {
            start: function (id, btn) {
                const action = btn.getAttribute('data-cycle-action');   // 'start' | 'restart'
                // ▶ d'UN process (bande des process, `data-process`) : lancement BORNÉ, route
                // `start/<id>/<process>/` ; sans attribut, le ▶ de la card lance ce qui est dû.
                const process = WamaCycleButton.processOf(btn);
                const tpl = (action === 'restart' && !process) ? cfg().urls.restart : cfg().urls.start;
                post(WamaCycleButton.processUrl(WamaApp.getUrl(tpl, id), process)).then(function (res) {
                    if (!res.ok || res.j.error) WamaApp.toast(res.j.error || 'Lancement impossible', 'error');
                    refreshCard(id);
                });
            },
            stop: function (id) {
                post(WamaApp.getUrl(cfg().urls.stop, id)).then(function () { refreshCard(id); });
            },
        });
    }

    // ── ⚙ de LOT : le cycle commun `WamaParams.batchSettingsModal`, au schéma du domaine ──
    function openBatchSettings(batchId, domain) {
        const video = domain === 'video', urls = (window.IMAGER_CARD || {}).urls;
        WamaParams.batchSettingsModal({
            batchId: batchId,
            schema: (video ? window.IMAGER_VIDEO_SCHEMA : window.IMAGER_IMAGE_SCHEMA) || [],
            groups: (video ? window.IMAGER_VIDEO_GROUPS : window.IMAGER_IMAGE_GROUPS) || [],
            saveUrl: WamaApp.getUrl(urls.batchUpdate, batchId),
            startUrl: WamaApp.getUrl(urls.batchStart, batchId),
            csrf: cfg().csrfToken,
            footerTplId: 'batchSettingsFooterTpl',
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        wireCycle('generationsQueue');
        wireCycle('videoGenerationsQueue');
        sync();

        // ⚙ de LOT : le clic est tenu par la brique commune, un ouvreur par DOMAINE déclaré
        // (`WamaQueueActions.onBatchSettings`, choisi par le `data-domain` du volet — comme
        // l'anonymizer). Un écouteur d'app le doublait, avec « image » en repli écrit ici.
        if (window.WamaQueueActions) {
            // Les domaines de la page : ses volets, rendus depuis la déclaration (`app_modes`).
            Array.from(document.querySelectorAll('.tab-pane[data-domain]'), function (p) {
                return p.dataset.domain;
            }).forEach(function (domain) {
                WamaQueueActions.onBatchSettings(function (batchId) { openBatchSettings(batchId, domain); },
                                                 { domain: domain });
            });
        }
    });
})();
