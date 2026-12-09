/**
 * wama-queue.js — Comportements communs à toutes les files d'attente WAMA
 *
 * Auto-initialisé sur DOMContentLoaded. Opère uniquement sur les éléments
 * portant les attributs data-wama-* correspondants — sans effet de bord
 * sur les pages qui n'ont pas de file d'attente.
 *
 * Convention §9.7 de WAMA_APP_CONVENTIONS.md
 */

(function () {
    'use strict';

    // ── Batch collapse — persistance localStorage ────────────────────────────
    // Multi-batches repliés par défaut. L'état replié/déplié est mémorisé par
    // batch via localStorage (clé : "wama_batch_{app}_{id}").
    //
    // Prérequis template :
    //   - Bloc collapsible : <div class="collapse" id="batchItemsXX"
    //                             data-wama-batch-key="{app}_{id}">
    //   - Bouton toggle    : <div data-bs-toggle="collapse"
    //                             data-bs-target="#batchItemsXX"
    //                             aria-expanded="false">
    function initBatchCollapse() {
        document.querySelectorAll('.collapse[data-wama-batch-key]').forEach(function (collapseEl) {
            const key = 'wama_batch_' + collapseEl.dataset.wamaBatchKey;
            const stored = localStorage.getItem(key);

            // Restaurer l'état sauvegardé (défaut : replié)
            if (stored === 'open') {
                collapseEl.classList.add('show');
                const toggleEl = document.querySelector('[data-bs-target="#' + collapseEl.id + '"]');
                if (toggleEl) toggleEl.setAttribute('aria-expanded', 'true');
            }

            // Sauvegarder à chaque changement d'état — le SIEN : l'événement d'un lot rangé dedans
            // (les cards dérivées d'une de ses filles, `.wama-derived`) remonte jusqu'ici.
            collapseEl.addEventListener('show.bs.collapse', function (e) {
                if (e.target === collapseEl) localStorage.setItem(key, 'open');
            });
            collapseEl.addEventListener('hide.bs.collapse', function (e) {
                if (e.target === collapseEl) localStorage.setItem(key, 'closed');
            });
        });
    }

    // Les piles qu'OUVRIR `opened` doit refermer : les autres piles ouvertes, SAUF celles de sa
    // lignée — le lot qui la contient, et ceux qu'elle contient (2026-11-24 : le lot des cards
    // dérivées d'une fille se range sous elle, DANS le lot ; l'ouvrir ne referme pas son parent).
    // Pure : `all` et `opened` n'ont besoin que de `contains` et de `classList.contains`.
    function pilesToClose(all, opened) {
        return all.filter(function (other) {
            return other !== opened && other.classList.contains('show')
                && !other.contains(opened) && !opened.contains(other);
        });
    }

    // ── Solitaire : UNE pile ouverte à la fois (accordéon) ───────────────────────
    // Quand on ouvre un batch, les autres piles ouvertes se replient. No-op si <2 batchs
    // ou si Bootstrap Collapse indisponible. La persistance localStorage reste cohérente
    // (la fermeture déclenche hide.bs.collapse → 'closed').
    function initOnePileOpen() {
        const all = Array.prototype.slice.call(document.querySelectorAll('.collapse[data-wama-batch-key]'));
        if (all.length < 2 || !window.bootstrap || !bootstrap.Collapse) return;
        all.forEach(function (collapseEl) {
            collapseEl.addEventListener('show.bs.collapse', function (e) {
                if (e.target !== collapseEl) return;    // l'ouverture d'un lot rangé dedans
                pilesToClose(all, collapseEl).forEach(function (other) {
                    const inst = bootstrap.Collapse.getInstance(other)
                        || new bootstrap.Collapse(other, { toggle: false });
                    inst.hide();
                });
            });
        });
    }

    // Files de la page. Plusieurs apps en affichent DEUX (enhancer média+audio, imager
    // image+vidéo) : tout ce qui pilote « la file » doit les traiter TOUTES, sinon le geste
    // ne s'applique qu'à l'onglet visible au moment du clic.
    function allQueues() {
        return Array.prototype.slice.call(
            document.querySelectorAll('.wama-queue-list, .wama-queue-grid'));
    }

    // ── Toggle d'affichage Ligne / Mosaïque (générique) ──────────────────────────
    // Boutons `.wama-layout-btn[data-layout=list|grid]` ; conteneur de file = élément portant
    // `.wama-queue-list`/`.wama-queue-grid`. Persiste sur le profil (endpoint commun). No-op si absent.
    //
    // Les tuiles de REGISTRE prennent le même geste (2026-12-08, CARD_DESIGN §4bis) : l'outil porte
    // la préférence qu'il bascule (`data-layout-pref`) ; pour un registre, la disposition est un
    // attribut du `<body>` (`data-registry-layout`, posé par `base.html`) que `wama-catalog.css`
    // lit — aucune page de registre n'a rien à porter. Seul le défaut diffère (mosaïque).
    function initLayoutToggle() {
        const groups = Array.prototype.slice.call(document.querySelectorAll('[data-layout-pref]'));
        // Une barre plus ancienne (gabarit servi avant ce changement) : ses boutons sont ceux des files.
        const legacy = groups.length ? [] : Array.prototype.slice.call(document.querySelectorAll('.wama-layout-btn'));
        if (legacy.length) wireLayout(legacy, 'card_layout', []);
        // UN jeu par préférence, toutes barres confondues (revérification du 2026-12-08) : une page à
        // deux files porte deux barres, et le bouton actif de l'une doit suivre un clic dans l'autre
        // — comme quand tous les `.wama-layout-btn` de la page formaient un seul jeu.
        const byPref = {};
        groups.forEach(function (group) {
            (byPref[group.dataset.layoutPref] = byPref[group.dataset.layoutPref] || []).push(group);
        });
        Object.keys(byPref).forEach(function (pref) {
            const btns = [];
            byPref[pref].forEach(function (group) {
                Array.prototype.push.apply(btns, group.querySelectorAll('.wama-layout-btn'));
            });
            wireLayout(btns, pref, byPref[pref]);
        });
    }

    function wireLayout(btns, pref, groups) {
        if (!btns.length) return;
        function csrf() { const m = document.cookie.match(/csrftoken=([^;]+)/); return m ? m[1] : ''; }
        let current, set;
        if (pref === 'registry_layout') {
            if (!document.querySelector('.wama-cat-grid')) return;     // un registre en tableau
            groups.forEach(function (group) { group.hidden = false; });
            current = function () { return document.body.dataset.registryLayout === 'list' ? 'list' : 'grid'; };
            set = function (layout) { document.body.dataset.registryLayout = layout; };
        } else {
            // TOUTES les files de la page, pas seulement la première : plusieurs apps en ont
            // deux (enhancer média + audio, imager image + vidéo, files scopées par onglet).
            // Avec un `querySelector` singulier, la bascule n'agissait que sur la première et
            // la seconde ne s'alignait qu'au rechargement suivant — mécanisme à moitié vivant,
            // invisible tant qu'on ne regarde pas l'onglet d'à côté.
            const queues = allQueues();
            if (!queues.length) return;
            current = function () { return queues[0].classList.contains('wama-queue-grid') ? 'grid' : 'list'; };
            set = function (layout) {
                queues.forEach(function (queue) {
                    queue.classList.toggle('wama-queue-grid', layout === 'grid');
                    queue.classList.toggle('wama-queue-list', layout === 'list');
                });
            };
        }
        function mark() { btns.forEach(function (b) { b.classList.toggle('active', b.dataset.layout === current()); }); }
        function apply(layout) {
            set(layout);
            mark();
            const body = {};
            body[pref] = layout;
            fetch('/accounts/profile/layout/', {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
                body: JSON.stringify(body),
            }).catch(function () {});
        }
        btns.forEach(function (b) { b.addEventListener('click', function () { apply(b.dataset.layout); }); });
        mark();
    }

    // ── DESIGN de card — 3 densités coexistantes (CARD_DESIGN §11.4) ─────────────
    // Le design ne change QUE la mise en page : les 3 densités lisent la même source générée
    // (schéma → chips). D'où un simple attribut sur la file, que 3 feuilles de style
    // interprètent — et surtout aucun rendu conditionnel côté serveur, qui rouvrirait la porte
    // à ce que les designs divergent fonctionnellement.
    function initDesignSelect() {
        // Le design est un réglage de PROFIL (card_design) : comme le toggle Ligne/Mosaïque,
        // il s'applique à TOUTES les files de la page et tous les sélecteurs (un par toolbar,
        // les apps à deux files en incluent deux) se marquent ensemble.
        const sels = Array.prototype.slice.call(document.querySelectorAll('.wama-design-select'));
        const queues = allQueues();
        if (!sels.length || !queues.length) return;

        function csrf() { const m = document.cookie.match(/csrftoken=([^;]+)/); return m ? m[1] : ''; }

        function apply(design, persist) {
            queues.forEach(function (queue) { queue.dataset.cardDesign = design; });
            if (persist === false) return;
            fetch('/accounts/profile/layout/', {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
                body: JSON.stringify({ card_design: design }),
            }).catch(function () {});
            // Les pistes se remesurent : changer de densité change ce que les sections contiennent.
            if (window.WamaCardV3) window.WamaCardV3.measure();
        }

        function mark(design) {
            sels.forEach(function (sel) {
                sel.querySelectorAll('.wama-design-opt').forEach(function (o) {
                    o.classList.toggle('active', o.dataset.value === design);
                });
            });
        }
        sels.forEach(function (sel) {
            sel.querySelectorAll('.wama-design-opt').forEach(function (opt) {
                opt.addEventListener('click', function () {
                    apply(opt.dataset.value, true);
                    mark(opt.dataset.value);
                });
            });
        });
        const initial = sels[0].dataset.design || 'v3';
        mark(initial);
        apply(initial, false);   // état venu du profil : ne pas re-persister
    }

    // ── Modificateur PILE (CARD_DESIGN §11 v3.5) ─────────────────────────────────
    // Orthogonal au layout : c'est un on/off, PAS une 3e disposition — d'où un bouton séparé
    // et un booléen de profil distinct de card_layout. Les cards se compressent selon leur
    // DISTANCE à la card focalisée ; seule celle-ci reste entière.
    //
    // La distance est posée en attribut par le JS plutôt que déduite en CSS : les sélecteurs
    // de fratrie ne portent qu'à un ou deux crans, et la file contient des groupes de lot
    // intercalés — la fratrie DOM ne reflète pas l'ordre visible.
    //
    // Réservé à l'affichage en ligne : pile × mosaïque reste un point ouvert du §11, on ne le
    // tranche pas ici. Le focus lui-même réutilise focusCard() ci-dessous — rien de réinventé.
    function initStackToggle() {
        // Comme layout et design : l'ÉTAT (pile on/off = réglage de profil `card_stacked`) est
        // global à la page — toutes les files basculent ensemble et tous les boutons (un par
        // toolbar, les apps à deux files en incluent deux) se marquent ensemble. Le FOCUS de
        // pile, lui, reste propre à chaque file : `_pileFor()` ferme la machinerie (focusKey,
        // distances, navigation) sur UNE file.
        const btns = Array.prototype.slice.call(document.querySelectorAll('.wama-stack-btn'));
        const queues = allQueues();
        if (!btns.length || !queues.length) return;

        function csrf() { const m = document.cookie.match(/csrftoken=([^;]+)/); return m ? m[1] : ''; }
        function on() { return queues[0].classList.contains('wama-queue-stacked'); }

        // Les VOISINES LISIBLES (2026-12-09, décision de Fabien) : un réglage du compte, porté par
        // le groupe du bouton (`_pile.html`), commun à toutes les files de la page comme la pile.
        const groups = Array.prototype.slice.call(document.querySelectorAll('.wama-stack-group'));
        const pile = { neighbours: stackNeighbours(groups[0] && groups[0].dataset.neighbours) };
        const piles = queues.map(function (q) { return _pileFor(q, pile); });

        function markNeighbours() {
            groups.forEach(function (g) {
                g.dataset.neighbours = String(pile.neighbours);
                g.querySelectorAll('.wama-stack-neighbours-opt').forEach(function (o) {
                    o.classList.toggle('active', Number(o.dataset.value) === pile.neighbours);
                });
            });
        }
        groups.forEach(function (g) {
            g.querySelectorAll('.wama-stack-neighbours-opt').forEach(function (o) {
                o.addEventListener('click', function () {
                    pile.neighbours = stackNeighbours(o.dataset.value);
                    markNeighbours();
                    piles.forEach(function (p) { p.refit(); });
                    fetch('/accounts/profile/layout/', {
                        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
                        body: JSON.stringify({ pile_neighbours: pile.neighbours }),
                    }).catch(function () {});
                });
            });
        });
        markNeighbours();
        // La place de la card de premier plan dépend de la hauteur de l'écran.
        if (window.addEventListener) {
            window.addEventListener('resize', function () { piles.forEach(function (p) { p.refit(); }); });
        }

        function apply(state, persist) {
            piles.forEach(function (p) { p.apply(state); });
            btns.forEach(function (b) {
                b.classList.toggle('active', state);
                b.setAttribute('aria-pressed', state ? 'true' : 'false');
            });
            if (persist === false) return;
            fetch('/accounts/profile/layout/', {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
                body: JSON.stringify({ card_stacked: state }),
            }).catch(function () {});
        }

        btns.forEach(function (b) { b.addEventListener('click', function () { apply(!on(), true); }); });

        // false = ne pas re-persister ce qui vient justement du profil.
        if (btns[0].dataset.stacked === '1') apply(true, false);
    }

    /** Les voisines lisibles choisies, bornées à 0–3 (`UserProfile.PILE_NEIGHBOURS`) ; une valeur
     *  absente ou illisible rend le défaut, 2 — le comportement d'avant le réglage. */
    function stackNeighbours(value) {
        const n = parseInt(value, 10);
        return (n >= 0 && n <= 3) ? n : 2;
    }

    /** Le CRAN d'une card à `dist` cards du premier plan : 0 entière, 1 et 2 lisibles (nom et état),
     *  3 lamelle. Une voisine est lisible tant qu'elle est parmi les `neighbours` plus proches. */
    function stackLevel(dist, neighbours) {
        if (dist === 0) return 0;
        return dist <= neighbours ? Math.min(2, dist) : 3;
    }

    /** La hauteur laissée à la card de premier plan : l'écran, moins l'en-tête collant, moins ce
     *  qu'il faut aux cards qu'on doit voir autour d'elle — jamais moins de `floor`. */
    function stackRoom(view, top, around, floor) {
        return Math.max(floor, Math.floor(view - top - around));
    }

    /** Le conteneur où DÉFILE la file (`WamaGestures.scrollerOf`, la brique des gestes) ; null
     *  quand c'est la page elle-même qui défile. */
    function queueScroller(queue) {
        const g = window.WamaGestures;
        const s = g && g.scrollerOf ? g.scrollerOf(queue) : null;
        return s && s !== document.scrollingElement && s !== document.documentElement ? s : null;
    }

    // Machinerie de pile d'UNE file — retourne { apply(state), refit() }. Tout l'état est fermé
    // sur `queue` : deux files gardent chacune leur card focalisée. `pile.neighbours` (les voisines
    // lisibles) est commun aux files de la page.
    function _pileFor(queue, pile) {
        pile = pile || { neighbours: 2 };
        const ROOM_FLOOR = 160;     // en deçà, la card de premier plan ne se lit plus
        function on() { return queue.classList.contains('wama-queue-stacked'); }

        // Identifiant de la card focalisée — survit au remplacement du nœud par le rendu serveur.
        let focusKey = null;

        // Cards empilables, dans l'ordre DOM — qui est l'ordre de lecture, mère de lot puis ses
        // filles. La card « nouvel élément » n'en fait jamais partie : elle est le point
        // d'entrée, la comprimer priverait du geste de dépôt (§11 : jamais compressée).
        //
        // ⚠ On n'exclut PAS les cards masquées. Une première version filtrait sur la visibilité
        // (offsetParent) : les filles d'un lot REPLIÉ sortaient de la liste, donc la navigation
        // sautait le lot entier et ses cards étaient injoignables au clavier — la pile n'avait
        // plus d'usage. Les cards d'un lot font partie de la file : on les traverse, et c'est le
        // lot qui s'ouvre pour les laisser passer (voir syncBatch).
        // Une card écartée par un FILTRE (`.wama-f-hors-filtre`, sur elle ou son enrobage), elle,
        // n'est plus dans la file affichée : on ne la traverse pas (2026-09-23).
        function cards() {
            return Array.prototype.slice
                .call(queue.querySelectorAll('.wama-card'))
                .filter(function (c) {
                    return !c.classList.contains('wama-new-item-card') &&
                           !c.classList.contains('wama-new-card') &&
                           !c.closest('.wama-f-hors-filtre');
                });
        }

        function batchOf(card) { return card.closest('.collapse[data-wama-batch-key]'); }

        /**
         * Ouvre le lot de la card focalisée, replie celui qu'on vient de quitter.
         *
         * L'accordéon « une seule pile ouverte » est déjà tenu par initOnePileOpen() : ouvrir
         * ici suffit à refermer les autres, on ne réimplémente pas cette règle. Ne reste que le
         * cas qu'il ne couvre pas : sortir d'un lot pour une card qui n'appartient à aucun lot.
         */
        function syncBatch(card) {
            if (!window.bootstrap || !bootstrap.Collapse) return;
            const target = batchOf(card);
            if (target && !target.classList.contains('show')) {
                bootstrap.Collapse.getOrCreateInstance(target, { toggle: false }).show();
                return;
            }
            if (!target) {
                queue.querySelectorAll('.collapse[data-wama-batch-key].show').forEach(function (el) {
                    bootstrap.Collapse.getOrCreateInstance(el, { toggle: false }).hide();
                });
            }
        }

        /**
         * Pose la distance au focus sur chaque card.
         *
         * La NAVIGATION porte sur toutes les cards (lots repliés compris), mais la COMPRESSION
         * se calcule sur les seules cards visibles : sinon un lot replié de 8 items compterait
         * pour 8 crans, et la card qui le suit serait déjà en lamelle alors qu'elle est
         * visuellement la voisine immédiate. Deux listes, deux rôles.
         */
        function spread() {
            const all = cards();
            if (!all.length) return;
            if (!all.some(function (c) { return c.classList.contains('is-stack-focus'); })) {
                // Le focus a disparu : soit c'est le premier passage, soit la card focalisée
                // vient d'être REMPLACÉE par le rendu serveur (upsertCard remplace le nœud
                // entier, la classe part avec). On le rétablit par son identifiant, sinon la
                // pile se replie sur sa première card à chaque tour de polling — ce qui rendait
                // la navigation inutilisable dès qu'un traitement tournait.
                let back = focusKey && all.find(function (c) { return c.dataset.id === focusKey; });
                if (!back) back = all.find(function (c) { return c.classList.contains('selected'); });
                (back || all[0]).classList.add('is-stack-focus');
            }
            const cur = all.find(function (c) { return c.classList.contains('is-stack-focus'); });
            focusKey = cur && cur.dataset.id ? cur.dataset.id : focusKey;
            const shown = all.filter(function (c) { return c.offsetParent !== null; });
            let focusIdx = shown.findIndex(function (c) { return c.classList.contains('is-stack-focus'); });
            if (focusIdx < 0) focusIdx = 0;
            shown.forEach(function (c, i) {
                // 0 = entière · 1 et 2 = lisibles (les `pile.neighbours` plus proches) · 3 = lamelle
                c.dataset.stack = String(stackLevel(Math.abs(i - focusIdx), pile.neighbours));
            });
            fit(shown, focusIdx);
        }

        /** La card de premier plan se borne à ce que l'écran laisse une fois ses voisines lisibles
         *  posées — et une lamelle de chaque côté où la file continue, qui dit qu'il y a encore des
         *  cards. Les hauteurs des crans sont celles de la feuille (`--wama-pile-*`), jamais la
         *  hauteur mesurée d'une card en pleine transition. */
        function fit(shown, focusIdx) {
            if (!window.getComputedStyle || !queue.style) return;
            const css = window.getComputedStyle(queue);
            const level = { 1: css.getPropertyValue('--wama-pile-near'), 2: css.getPropertyValue('--wama-pile-far'),
                            3: css.getPropertyValue('--wama-pile-thin') };
            const sides = { '-1': 0, '1': 0 };
            const gap = function (c) { return parseFloat(window.getComputedStyle(c).marginBottom) || 0; };
            [-1, 1].forEach(function (side) {
                for (let d = 1; ; d++) {
                    const c = shown[focusIdx + side * d];
                    if (!c) break;
                    const cran = stackLevel(d, pile.neighbours);
                    // L'écart d'une voisine est la marge de la card AU-DESSUS d'elle : la sienne en
                    // haut de la pile, celle de la card précédente en dessous (la card au premier
                    // plan garde la sienne, plus large qu'une lamelle — 3 px manquaient, mesuré).
                    sides[side] += (parseFloat(level[cran]) || 0)
                        + gap(side < 0 ? c : shown[focusIdx + side * (d - 1)]);
                    if (cran === 3) break;      // une seule lamelle compte : elle dit « la file continue »
                }
            });
            const around = sides['-1'] + sides['1'];
            // Ce qu'on VOIT de la file : le conteneur où elle défile (entre l'en-tête et le pied de
            // page fixes de WAMA — mesuré le 2026-12-09, 470 px d'une fenêtre de 560), sinon la
            // fenêtre moins son en-tête collant.
            const scroller = queueScroller(queue);
            const view = scroller ? scroller.clientHeight : window.innerHeight;
            const top = parseFloat(css.getPropertyValue('--wama-sticky-top')) || (scroller ? 0 : 84);
            // Ses voisines de chaque côté, en MARGES DE DÉFILEMENT de la card au premier plan : le
            // centrage de `focusCard` (`scrollIntoView`) centre alors le bloc entier — la card en tête
            // de file garde ses voisines du dessous dans ce qu'on voit (mesuré le 2026-12-09). En
            // haut, l'en-tête collant s'y ajoute (`CARD_DESIGN §8.1`, `scroll-margin-top`).
            queue.style.setProperty('--wama-pile-above', Math.ceil(sides['-1'] + top) + 'px');
            queue.style.setProperty('--wama-pile-below', Math.ceil(sides['1']) + 'px');
            queue.style.setProperty('--wama-pile-room', stackRoom(view, top, around + 8, ROOM_FLOOR) + 'px');
        }

        function clear() {
            cards().forEach(function (c) {
                c.classList.remove('is-stack-focus');
                delete c.dataset.stack;
            });
            if (queue.style) ['--wama-pile-room', '--wama-pile-above', '--wama-pile-below']
                .forEach(function (v) { queue.style.removeProperty(v); });
        }

        function apply(state) {
            queue.classList.toggle('wama-queue-stacked', state);
            if (state) spread(); else clear();
        }

        // Clic sur une card comprimée = la déplier (elle prend le focus de la pile).
        queue.addEventListener('click', function (ev) {
            if (!on()) return;
            const card = ev.target.closest('.wama-card');
            if (!card || card.classList.contains('is-stack-focus')) return;
            cards().forEach(function (c) { c.classList.remove('is-stack-focus'); });
            card.classList.add('is-stack-focus');
            focusKey = card.dataset.id || focusKey;
            syncBatch(card);
            spread();
        }, true);

        // Flèches ↑/↓ : la pile SUIT la sélection (2026-10-29, clavier commun `wama-keys.js`).
        // L'inspecteur possède ↑/↓ (il déplace la card choisie) ; la pile, qui réagissait de son
        // côté à la même frappe, l'OBSERVE : sa card de premier plan devient la card choisie — les
        // deux ne peuvent plus diverger. Sans card choisie, elle avance seule, comme avant. Saisie,
        // modale et panneau ouverts : le clavier commun ne lui transmet rien.
        window.WamaKeys.register({ owner: 'queue', observe: true, handle: function (ev, owner) {
            if (!on() || (ev.key !== 'ArrowUp' && ev.key !== 'ArrowDown')) return;
            // Deux files empilées à la fois (page à onglets) : seule la file VISIBLE répond
            // aux flèches, sinon chaque frappe déplacerait aussi le focus de l'onglet caché.
            if (queue.offsetParent === null) return;
            const list = cards();
            if (!list.length) return;
            let i = list.findIndex(function (c) { return c.classList.contains('is-stack-focus'); });
            if (i < 0) i = 0;
            const chosen = owner ? queue.querySelector('.inspector-selected') : null;
            const at = chosen ? list.indexOf(chosen) : -1;
            const next = at >= 0 ? at
                : Math.max(0, Math.min(list.length - 1, i + (ev.key === 'ArrowDown' ? 1 : -1)));
            if (next === i) return;
            if (!owner) ev.preventDefault();
            list.forEach(function (c) { c.classList.remove('is-stack-focus'); });
            list[next].classList.add('is-stack-focus');
            focusKey = list[next].dataset.id || focusKey;
            // Le lot s'ouvre AVANT le scroll : viser une card encore repliée centrerait sur
            // une hauteur nulle.
            syncBatch(list[next]);
            spread();
            focusCard(list[next], { scroll: 'center' });
        } });

        // Les cards sont remplacées entières par le rendu serveur : réattribuer les distances.
        new MutationObserver(function () { if (on()) spread(); })
            .observe(queue, { childList: true, subtree: true });

        return { apply: apply, refit: function () { if (on()) spread(); } };
    }

    // ── Focus d'une card : scroll centré + halo pulse + (option) sélection ───────
    // Usage commun à l'AJOUT (card unique ou mère de batch) ET à la navigation clavier :
    //   WamaQueue.focusCard('cardId', { scroll:'center', pulse:true, select:true });
    // Évite d'avoir à « chercher » une card qui n'atterrit pas en tête. Le bug « card du haut
    // masquée par un header collant » est traité par `scroll-margin-top` (CSS injecté ci-dessous,
    // surchargeable via --wama-sticky-top sur l'app).
    var _styleInjected = false;
    function injectStyle() {
        if (_styleInjected || document.getElementById('wama-queue-style')) { _styleInjected = true; return; }
        var st = document.createElement('style');
        st.id = 'wama-queue-style';
        st.textContent =
            '@keyframes wama-focus-pulse{0%{box-shadow:0 0 0 0 rgba(13,202,240,.55)}70%{box-shadow:0 0 0 9px rgba(13,202,240,0)}100%{box-shadow:0 0 0 0 rgba(13,202,240,0)}}' +
            '.wama-focus-pulse{animation:wama-focus-pulse 1.2s ease-out 1;border-radius:.7rem}' +
            '[data-wama-card],.synthesis-card,.wama-card,.wama-new-item-card{scroll-margin-top:var(--wama-sticky-top,84px)}';
        document.head.appendChild(st);
        _styleInjected = true;
    }

    // Une card rangée dans un lot REPLIÉ n'a pas de boîte : on ne la centre ni ne la voit. Le lot
    // s'ouvre d'abord (2026-11-17, relevé par Fabien : une card devenue lot par ses pistes séparées
    // revenait, après le rechargement, en lot FERMÉ — sans son contenu ; mesuré au navigateur sur un
    // lot témoin). Par Bootstrap quand il est là : l'ouverture passe par `show.bs.collapse`, donc la
    // mémoire de l'état (`initBatchCollapse`) et « une pile ouverte à la fois » la suivent ; la mise
    // au point attend que le lot soit ouvert (`shown`).
    function revealInLot(el, then) {
        var fold = el.closest ? el.closest('.collapse[data-wama-batch-key]') : null;
        if (!fold || fold.classList.contains('show')) { then(); return; }
        if (window.bootstrap && bootstrap.Collapse && fold.addEventListener) {
            fold.addEventListener('shown.bs.collapse', function opened() {
                fold.removeEventListener('shown.bs.collapse', opened);
                then();
            });
            bootstrap.Collapse.getOrCreateInstance(fold, { toggle: false }).show();
            return;
        }
        fold.classList.add('show');
        then();
    }

    function focusCard(idOrEl, opts) {
        opts = opts || {};
        injectStyle();
        var el = (typeof idOrEl === 'string')
            ? (document.getElementById(idOrEl) || document.querySelector(idOrEl))
            : idOrEl;
        if (!el) return null;
        revealInLot(el, function () { bringIntoView(el, opts); });
        return el;
    }

    function bringIntoView(el, opts) {
        if (opts.scroll !== false) {
            var block = (typeof opts.scroll === 'string') ? opts.scroll : 'center';
            try { el.scrollIntoView({ block: block, behavior: opts.smooth === false ? 'auto' : 'smooth' }); }
            catch (e) { el.scrollIntoView(); }
        }
        if (opts.pulse !== false) {
            el.classList.remove('wama-focus-pulse');
            void el.offsetWidth;               // reflow → rejoue l'animation
            el.classList.add('wama-focus-pulse');
            setTimeout(function () { el.classList.remove('wama-focus-pulse'); }, 1300);
        }
        if (opts.select) {
            // Sélection = clic sur la card (design card-centric : le clic remplit l'inspecteur).
            // Best-effort : sans effet si l'app ne gère pas la sélection.
            try { el.click(); } catch (e) {}
        }
    }

    // Reprise après rechargement : une app peut poser sessionStorage['wama_focus_card'] = id avant
    // un reload (cas d'ajout qui recharge la page) ; on met au point la card au chargement suivant.
    // `wama_focus_select` (ajouté 2026-08-20) : demander en plus la SÉLECTION de la card, donc
    // le remplissage de l'inspecteur. Sans lui, on arrive sur une card centrée et pulsée mais
    // NON sélectionnée — retour de Fabien depuis le journal transversal : « on est un peu perdu
    // en arrivant ». Le pulse dure 1,3 s et ne laisse aucune trace ; la sélection, si.
    // Additif et rétrocompatible : une app qui ne pose que `wama_focus_card` garde exactement
    // le comportement d'avant.
    function focusFromSession() {
        var id, select;
        try {
            id = sessionStorage.getItem('wama_focus_card');
            select = sessionStorage.getItem('wama_focus_select') === '1';
        } catch (e) { return; }
        if (!id) return;
        try {
            sessionStorage.removeItem('wama_focus_card');
            sessionStorage.removeItem('wama_focus_select');
        } catch (e) {}
        // léger délai : laisser le layout/le prepend de la card « nouveau » se stabiliser
        setTimeout(function () {
            focusCard(id, { scroll: 'center', pulse: true, select: select });
        }, 120);
    }

    // L'écriture que lit `focusFromSession`, à côté d'elle : la card `id` sera mise au point au
    // prochain chargement (et sélectionnée si `select`). Seul écrivain de ces deux clés.
    function markFocus(id, select) {
        if (id == null || id === '') return;
        try {
            sessionStorage.setItem('wama_focus_card', '.wama-card[data-id="' + id + '"]');
            if (select) sessionStorage.setItem('wama_focus_select', '1');
        } catch (e) { /* stockage indisponible : pas de mise au point, rien d'autre ne change */ }
    }

    // Retire une mise au point posée pour un rechargement qui n'a pas eu lieu (2026-11-28 : un ajout
    // dont l'app insère la card sans recharger) — sinon un chargement plus tard la rejouerait.
    function unmarkFocus() {
        try {
            sessionStorage.removeItem('wama_focus_card');
            sessionStorage.removeItem('wama_focus_select');
        } catch (e) { /* stockage indisponible */ }
    }

    // Le pendant de `focusFromSession` : ALLER à une card dans la file de son app, sélectionnée à
    // l'arrivée — le geste des pages qui montrent des éléments hors de leur app (journal,
    // calendrier), écrit une fois à côté de sa lecture (2026-10-18 ; il était recopié dans chacune).
    function openCard(url, id) {
        if (!url) return;
        markFocus(id, true);
        window.location.href = url;
    }

    // ── Vider la file À L'ÉCRAN ──────────────────────────────────────────────
    //
    // Après un « Tout effacer », le serveur a tout supprimé ; l'app, elle, retire les cards
    // à la main. Or une file contient DEUX natures d'éléments — les cards d'élément
    // (`[data-id]`) et les cards MÈRES de lot (`[data-batch-id]`, partial commun
    // `_batch_card.html`) — et un sélecteur qui n'en vise qu'une laisse l'autre à l'écran :
    // le lot survivait à l'enhancer jusqu'au rechargement (mesuré le 2026-08-28 par
    // `enhancer.clear_all`, qui compare l'écran juste après le clic ET après rechargement).
    // Ce n'est pas cosmétique : un lot affiché sans membre est une file qui MENT.
    // Rendu commun parce que chaque app en écrivait sa variante — reload complet (describer),
    // sélecteur d'app (transcriber `.synthesis-card`), `[data-id]` (enhancer) : trois façons
    // d'avoir raison à moitié.
    function clearCards(root) {
        var scope = root || document;
        var n = 0;
        ['[data-id]', '[data-batch-id]', '.wama-card.is-batch'].forEach(function (sel) {
            Array.prototype.slice.call(scope.querySelectorAll(sel)).forEach(function (el) {
                if (el.isConnected) { el.remove(); n++; }
            });
        });
        return n;
    }

    // ── État vide de la file (2026-10-20, `common/_queue.html`) ─────────────────
    //
    // La pièce commune REND toujours son état vide (`.empty-queue`, caché par `hidden` quand la
    // file a des cards) ; ici on le montre ou le cache quand des cards arrivent ou partent. Avant,
    // chaque app réécrivait cette bascule — et le markup de l'état vide avec elle, en cinq
    // idiomes : supprimer la dernière card laissait parfois une file muette, ajouter la première
    // laissait parfois le message à côté d'elle.
    function initEmptyState() {
        document.querySelectorAll('[data-wama-queue]').forEach(function (queue) {
            const empty = queue.querySelector(':scope > .empty-queue');
            if (!empty) return;
            function sync() { empty.hidden = !!queue.querySelector('.wama-card'); }
            sync();
            new MutationObserver(sync).observe(queue, { childList: true, subtree: true });
        });
    }

    // ── Init ─────────────────────────────────────────────────────────────────

    function init() { injectStyle(); initBatchCollapse(); initOnePileOpen(); initLayoutToggle(); initDesignSelect(); initStackToggle(); initEmptyState(); focusFromSession(); }

    // API publique
    window.WamaQueue = window.WamaQueue || {};
    window.WamaQueue.focusCard = focusCard;
    window.WamaQueue.clearCards = clearCards;
    window.WamaQueue.openCard = openCard;
    window.WamaQueue.markFocus = markFocus;
    window.WamaQueue.unmarkFocus = unmarkFocus;
    window.WamaQueue.pilesToClose = pilesToClose;
    window.WamaQueue.initLayoutToggle = initLayoutToggle;   // la bascule Ligne / Mosaïque, rejouable
    window.WamaQueue.stackLevel = stackLevel;               // la pile : le cran d'une card,
    window.WamaQueue.stackRoom = stackRoom;                 // la place du premier plan,
    window.WamaQueue.stackNeighbours = stackNeighbours;     // les voisines lisibles choisies

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

})();
