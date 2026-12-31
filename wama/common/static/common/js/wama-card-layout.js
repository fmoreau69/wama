/*
 * WamaCardLayout — ORGANISER la card d'une file (2026-12-24, `WAMA_VOLETS §3-ter`, marche 6).
 *
 * La card est une brique composée : ses parts s'arrangent aux gestes des briques d'une page — glisser une
 * part par son nom vers un côté d'une autre (ou de la brique mère dont c'est aussi le bord), tirer une
 * frontière, replier, retirer, remettre. On le fait sur UNE card, toutes suivent : l'agencement est rendu par
 * une feuille que le SERVEUR écrit (`card_layout.card_css`), jamais card par card. Les fonctions de
 * composition sont celles de l'interface commune (`WamaLayout`), chargée au premier geste.
 *
 * Les prises sont posées PAR-DESSUS la card survolée : rien n'entre dans ses éléments, qu'une file remplace à
 * chaque mise à jour. Elles se montrent quand la disposition de la page est modifiable (le cadenas), ou par
 * « Organiser les cards » du menu des densités. Une frontière se tire sans cela (`WamaEdgeGrip`), comme tout
 * bord de brique dans WAMA.
 *
 * Ce que la page laisse faire de ses briques vaut pour ses cards (`state.may`, `volet.lets_arrange`) : une app
 * finie, qui ne laisse rien ranger, n'offre aucune de ces prises.
 *
 *   WamaCardLayout.organise(on)      // montrer ou ranger les prises
 *   WamaCardLayout.designed(design)  // la file vient de changer de densité (`wama-queue.js`)
 */
(function (global) {
    'use strict';

    var me = document.currentScript, block = document.getElementById('wama-card-layout');
    var state = block && JSON.parse(block.textContent);
    var App = global.WamaApp, OWN = 'own', NARROWEST = 56;            // px : le moins qu'une part garde
    var UNSPLIT = { v2: 1, auto: 1 };                                  // une ligne, ou la densité que la place choisit
    var STEP = 48;                                                     // px : « Plus large », « Moins large »
    if (!state || !App) return;

    var SIDES = { left: 'à gauche de', right: 'à droite de', top: 'au-dessus de', bottom: 'en dessous de' };
    var parts = {};
    state.parts.forEach(function (p) { parts[p.id] = p; });
    var asked = false, unlocked = false;                 // par le menu des densités ; par le cadenas de la page
    var near = null, layer = null, chips = {}, hint = null, bar = null, dragging = null, frame = 0;
    var line = App.sendLine();
    function may(level) { return !state.may || state.may[level] !== false; }

    function lay() { return global.WamaLayout; }
    function ready() { return App.loadScript(me.dataset.interfaceJs, function () { return !!lay(); }); }
    function nameOf(id) { return parts[id].name; }

    // ── La card, et ses parts à l'écran ────────────────────────────────────────────────────────
    function isCard(el) { return !!el && !!el.closest('[data-card-design]') && !!el.querySelector('.wcv3'); }
    /** La card MÈRE d'un lot suit l'agencement mais ne le montre pas entier : elle n'a pas d'aperçu à placer. */
    function isMother(el) { return el.classList.contains('is-batch'); }
    function firstCard() {
        var seen = Array.prototype.filter.call(document.querySelectorAll('[data-card-design] .wama-card'), function (c) {
            return isCard(c) && c.offsetHeight > 0;
        });
        return seen.filter(function (c) { return !isMother(c); })[0] || seen[0] || null;      // une file de lots repliés
    }
    /** La card qu'on organise : la dernière survolée ; remplacée par une mise à jour, celle du même élément. */
    function current() {
        if (near && !near.isConnected) {
            var id = near.dataset.id;
            near = (id && Array.prototype.filter.call(document.querySelectorAll('.wama-card[data-id="' + id + '"]'), isCard)[0]) || null;
        }
        if (!near || !near.offsetHeight || isMother(near)) near = firstCard();
        return near;
    }
    function boxOf(card, id) {
        var el = Array.prototype.filter.call(card.querySelectorAll(parts[id].selector), function (e) {
            return e.closest('.wama-card') === card;
        })[0];
        var r = el && el.getBoundingClientRect();
        return r && r.width && r.height ? r : null;
    }
    function boxesOf(card) {
        var out = {};
        state.parts.forEach(function (p) { var r = boxOf(card, p.id); if (r) out[p.id] = r; });
        return out;
    }
    /** Ce que `id` désigne dans l'arbre : elle-même, ou le groupe d'onglets qui la porte — on se place à côté du
     *  groupe, jamais dans un de ses onglets. */
    function unitOf(tree, id) {
        var path = lay().nestPathOf(tree, [id]) || [], mother = path.length && lay().nestPartAt(tree, path.slice(0, -1));
        return mother && mother.tabs ? lay().nestIds(mother) : [id];
    }
    /** Le rectangle d'une part ou d'une composition : celui de ce qu'elle montre. */
    function around(node, boxes) {
        var seen = lay().nestIds(node).map(function (id) { return boxes[id]; }).filter(Boolean);
        if (!seen.length) return null;
        var left = Math.min.apply(null, seen.map(function (r) { return r.left; }));
        var top = Math.min.apply(null, seen.map(function (r) { return r.top; }));
        return { left: left, top: top,
                 width: Math.max.apply(null, seen.map(function (r) { return r.right; })) - left,
                 height: Math.max.apply(null, seen.map(function (r) { return r.bottom; })) - top };
    }
    function isWide(card) { return card.getBoundingClientRect().width > state.wide_above; }

    // ── L'agencement ───────────────────────────────────────────────────────────────────────────
    /** Une densité est passée DEVANT l'agencement du compte : un geste le remplacerait sans l'avoir montré. */
    function behind() { return (state.arranged === 'stored' || state.arranged === 'chosen') && state.design !== OWN; }
    /** Les parts que la card ne montre pas : celles que l'agencement retire, ou celles que tait la densité. */
    function hidden() { return state.design === OWN ? state.removed : state.hides[state.density] || []; }
    /** D'où part un geste : l'agencement qui se montre ; à défaut la card telle qu'elle se montre — les parts de sa
     *  densité, à la largeur qu'elles ont, pour que rien d'autre ne bouge. */
    function starting(card) {
        if (state.design === OWN) return { tree: state.tree, removed: state.removed, collapsed: state.collapsed };
        var boxes = boxesOf(card), wide = isWide(card);
        function measured(node) {
            if (node.brick !== undefined || node.tabs) return node;
            var way = node.columns ? 'columns' : 'rows', out = { size: node.size };
            var list = node[way].map(function (kid) { return around(kid, boxes); });
            out[way] = node[way].map(function (kid, i) {
                var own = Object.assign({}, measured(kid));
                if (way === 'columns' && wide && list.every(Boolean)) own.size = Math.round(list[i].width);
                return own;
            });
            return out;
        }
        return { tree: measured(state.declared_tree), removed: hidden(), collapsed: {} };
    }
    /** Un geste APRÈS l'autre : `change(départ, card)` ne se calcule qu'une fois le précédent gardé — deux gestes
     *  rapprochés partaient du même état, et le second défaisait le premier. Il rend l'agencement voulu, ou null
     *  si la card a changé entre-temps ; le serveur le garde et rend la feuille de toutes les cards. */
    function keep(change, said) {
        return line(function () {
            var card = current(), next = card && change(starting(card), card);
            if (!next) throw new Error('la card a changé entre-temps, refaites le geste.');
            var tree = lay().nestRoot(next.tree), nests = {};
            nests[lay().nestIds(tree)[0]] = tree;
            return App.csrfFetch(state.url, App.csrfToken(), {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                keepalive: true, body: JSON.stringify({ mark: state.mark, frozen: true, nests: nests, removed: next.removed, collapsed: next.collapsed }),
            }).then(App.jsonOrExplain).then(function (res) {
                if (res.error) throw new Error(res.error);
                adopt(res.card);
                if (bar) bar.said.textContent = said || '';
            });
        }).catch(function (e) { App.toast('Agencement non gardé : ' + (e && e.message || e), 'danger'); });
    }
    function adopt(card) {
        Object.assign(state, card);
        var sheet = document.getElementById('wama-card-arrangement');
        if (sheet) sheet.textContent = card.css;
        show(state.design);
    }
    function show(design) {
        state.design = design;
        document.querySelectorAll('[data-card-own]').forEach(function (li) { li.hidden = !state.arranged; });
        document.querySelectorAll('[data-card-design]').forEach(function (queue) { queue.dataset.cardDesign = design; });
        document.dispatchEvent(new CustomEvent('wama:card-design', { detail: { design: design } }));
        if (global.WamaCardV3) global.WamaCardV3.measure();
    }
    /** « Par défaut » : l'agencement validé pour tous, sinon la densité du compte — le serveur le dit. */
    function reset() {
        return line(function () {
            var body = new FormData();
            body.append('page', 'card');
            return App.csrfFetch(state.reset_url, App.csrfToken(), {
                method: 'POST', body: body, headers: { Accept: 'application/json' },
            }).then(App.jsonOrExplain).then(function (res) {
                if (res.error) throw new Error(res.error);
                adopt(res.card);
                if (bar) bar.said.textContent = 'Les cards ont repris leur disposition.';
            });
        }).catch(function (e) { App.toast('Échec : ' + (e && e.message || e), 'danger'); });
    }

    // ── Les gestes ─────────────────────────────────────────────────────────────────────────────
    /** Le nom de ce que désignent les parts `ids`, sans `id` qu'on place : une part, plusieurs, toute la card. */
    function called(ids, id) {
        var others = ids.filter(function (one) { return one !== id; });
        return others.length > 1 && others.length === state.parts.length - 1 - hidden().length
            ? 'toute la card' : others.map(nameOf).join(' + ');
    }
    /** Placer la part `id` du côté `side` de `beside` — les parts d'une brique, d'une brique mère, de toute la
     *  card. Côte à côte, elle garde sa largeur, et les autres leurs proportions. */
    function place(id, beside, side, said) {
        var others = beside.filter(function (one) { return one !== id; });
        return keep(function (from, card) {
            var rest = lay().nestRoot(from.tree, function (one) { return one !== id; });
            var path = lay().nestPathOf(rest, others);
            if (!path) return null;
            var tree = lay().nestAt(rest, path, { brick: id }, side);
            if (isWide(card) && (side === 'left' || side === 'right')) tree = widthKept(tree, id, side, from.tree, boxesOf(card));
            return Object.assign(from, { tree: tree });
        }, said);
    }
    /** `tree`, où `id` vient d'être posée du côté `side` de sa voisine, à la largeur qu'elle avait dans l'arbre
     *  `was` (au plus la moitié de sa nouvelle rangée) ; la voisine reprend le poids qu'elle lui avait cédé. */
    function widthKept(tree, id, side, was, boxes) {
        tree = JSON.parse(JSON.stringify(tree));
        var path = lay().nestPathOf(tree, [id]), at = path[path.length - 1];
        var row = lay().nestPartAt(tree, path.slice(0, -1)), kids = row.columns, near = kids[at + (side === 'left' ? 1 : -1)];
        var old = lay().nestPartAt(was, lay().nestPathOf(was, [id]).slice(0, -1));
        var others = lay().nestIds(row).filter(function (one) { return one !== id; });
        var stays = old.columns && lay().nestIds(old).indexOf(others[0]) >= 0;          // déjà dans cette rangée
        var whole = around({ rows: others.concat(stays ? id : []).map(function (one) { return { brick: one }; }) }, boxes);
        if (!boxes[id] || !whole) return tree;
        near.size += kids[at].size;
        var share = Math.min(0.5, boxes[id].width / whole.width);
        var sum = kids.reduce(function (total, kid, i) { return i === at ? total : total + kid.size; }, 0);
        kids[at].size = sum * share / (1 - share);
        return tree;
    }
    /** Remettre en onglets les deux parts qui partagent une place (`state.tabs`), quand on les a séparées. */
    function regroup(id) {
        var other = state.tabs.filter(function (one) { return one !== id; })[0];
        return keep(function (from) {
            var rest = lay().nestRoot(from.tree, function (one) { return one !== id; }), path = lay().nestPathOf(rest, [other]);
            var tree = path && lay().nestTab(rest, path, { brick: id }, state.tabs.indexOf(id));
            return tree ? Object.assign(from, { tree: tree }) : null;
        }, nameOf(id) + ' : en onglet avec ' + nameOf(other) + '.');
    }
    function fold(id, on) {
        return keep(function (from) {
            var collapsed = Object.assign({}, from.collapsed);
            if (on) collapsed[id] = true; else delete collapsed[id];
            return Object.assign(from, { collapsed: collapsed });
        }, nameOf(id) + (on ? ' : repliée.' : ' : dépliée.'));
    }
    function remove(id, on) {
        return keep(function (from) {
            var removed = from.removed.filter(function (one) { return one !== id; });
            return Object.assign(from, { removed: on ? removed.concat(id) : removed });
        }, nameOf(id) + (on ? ' : retirée de toutes les cards, lots compris.' : ' : remise dans les cards.'));
    }
    /** Le menu d'une part : les mêmes gestes, sans glisser. */
    function menu(id, chip) {
        var card = current(), from = starting(card), folded = !!from.collapsed[id], entries = [];
        Object.keys(SIDES).forEach(function (side) {
            entries.push({ icone: 'fas fa-arrow-' + ({ top: 'up', bottom: 'down' }[side] || side),
                           libelle: 'Placer ' + SIDES[side] + '…', sous: targets(id, from, side) });
        });
        var other = state.tabs.filter(function (one) { return one !== id; })[0];
        if (state.tabs.indexOf(id) >= 0 && from.removed.indexOf(other) < 0 && unitOf(from.tree, id).length === 1) {
            entries.push({ icone: 'fas fa-folder-tree', libelle: 'En onglet avec ' + nameOf(other), agir: function () { regroup(id); } });
        }
        entries.push({ separateur: true }, { icone: 'fas fa-chevron-' + (folded ? 'down' : 'up'),
                                             libelle: folded ? 'Déplier' : 'Replier à son nom',
                                             agir: function () { fold(id, !folded); } });
        if (isWide(card) && beside(from.tree, id, boxesOf(card), true)) {
            entries.push({ icone: 'fas fa-left-right', libelle: 'Plus large', agir: function () { split(id, STEP, true); } },
                         { icone: 'fas fa-right-left', libelle: 'Moins large', agir: function () { split(id, -STEP, true); } });
        }
        if (parts[id].removable !== false && may('all')) {
            entries.push({ icone: 'fas fa-xmark', libelle: 'Retirer des cards', agir: function () { remove(id, true); } });
        }
        if (state.design === OWN) entries.push({ separateur: true }, { icone: 'fas fa-rotate-left', libelle: 'Par défaut (toute la card)', agir: reset });
        var r = chip.getBoundingClientRect();
        global.WamaCardMenu.ouvrir(r.left, r.bottom + 4, entries, nameOf(id));
    }
    /** Où la part peut aller : chaque autre part, chaque brique mère de plusieurs parts, toute la card. */
    function targets(id, from, side) {
        var rest = lay().nestRoot(from.tree, function (one) { return one !== id && from.removed.indexOf(one) < 0; });
        var all = lay().nestIds(rest), blocks = lay().nestBlocks(rest);
        function entry(ids, label) {
            return { icone: 'fas fa-' + (ids.length > 1 ? 'object-group' : 'square'), libelle: label,
                     agir: function () { place(id, ids, side, nameOf(id) + ' ' + SIDES[side] + ' ' + label + '.'); } };
        }
        return all.filter(function (one) { return unitOf(rest, one).length === 1; }).map(function (one) { return entry([one], nameOf(one)); })
            .concat(blocks.map(function (ids) { return entry(ids, ids.map(nameOf).join(' + ')); }),
                    all.length > 1 ? [entry(all, 'toute la card')] : []);
    }

    /** Les briques mères dont le bord `side` est aussi celui de la part `id`, de la plus extérieure à la plus
     *  proche — celles que ce côté-là distingue de leur propre part. */
    function mothers(tree, id, side, boxes) {
        var path = lay().nestPathOf(tree, unitOf(tree, id)) || [], out = [], axis = side === 'left' || side === 'right' ? 'columns' : 'rows';
        for (var depth = path.length - 1; depth >= 0; depth--) {
            var mother = lay().nestPartAt(tree, path.slice(0, depth)), way = mother.columns ? 'columns' : 'rows';
            if (way !== axis) { out.unshift(lay().nestIds(mother)); continue; }
            var seen = mother[way].map(function (kid, i) { return around(kid, boxes) ? i : -1; }).filter(function (i) { return i >= 0; });
            if (path[depth] !== (side === 'left' || side === 'top' ? seen[0] : seen[seen.length - 1])) break;
        }
        return out;
    }
    /** Ce que vise le pointeur : une part, ou une de ses mères quand leur bord est commun (`levelAt`). */
    function aimed(x, y, id, tree, boxes) {
        var over = Object.keys(boxes).filter(function (one) {
            var r = boxes[one];
            return one !== id && x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
        })[0];
        if (!over) return null;
        var r = boxes[over], best = null;
        var from = { left: x - r.left, right: r.right - x, top: y - r.top, bottom: r.bottom - y };
        Object.keys(SIDES).forEach(function (side) {
            var beside = side === 'left' || side === 'right', dim = beside ? r.width : r.height;
            if (beside && dim / 2 < NARROWEST) return;
            var levels = mothers(tree, over, side, boxes).concat([unitOf(tree, over)]);
            var at = lay().levelAt(from[side], dim, levels.length);
            if (at >= 0 && (!best || from[side] / dim < best.near)) best = { side: side, ids: levels[at], near: from[side] / dim };
        });
        best = best || { side: 'bottom', ids: unitOf(tree, over) };           // au centre : dedans, dessous — comme sur une page
        var whole = best.ids.length > 1 ? around({ rows: best.ids.map(function (one) { return { brick: one }; }) }, boxes) : r;
        var box = { left: whole.left, top: whole.top, width: whole.width, height: whole.height };
        if (best.side === 'left' || best.side === 'right') box.width /= 2; else box.height /= 2;
        if (best.side === 'right') box.left += box.width;
        if (best.side === 'bottom') box.top += box.height;
        return { ids: best.ids, side: best.side, box: box,
                 said: nameOf(id) + ' ' + SIDES[best.side] + ' ' + called(best.ids, id) };
    }

    // ── Les prises, au-dessus de la card ───────────────────────────────────────────────────────
    function put(el, box) {
        el.style.left = box.left + 'px'; el.style.top = box.top + 'px';
        el.style.width = box.width + 'px'; el.style.height = box.height + 'px';
    }
    function button(icon, label, title, act) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn btn-sm btn-outline-secondary py-0';
        b.title = title;
        b.innerHTML = '<i class="fas ' + icon + '" aria-hidden="true"></i> ';
        b.appendChild(document.createTextNode(label));
        b.addEventListener('click', act);
        return b;
    }
    function build() {
        layer = document.createElement('div');
        layer.className = 'wama-card-organiser';
        hint = document.createElement('div');
        hint.className = 'wama-card-drop';
        layer.appendChild(hint);
        state.parts.forEach(function (p) {
            var box = document.createElement('div'), chip = document.createElement('button');
            box.className = 'wama-card-part';
            box.dataset.part = p.id;
            chip.type = 'button';
            chip.className = 'wama-card-chip';
            chip.title = 'Glisser vers un côté d\'une autre part ; cliquer pour les autres gestes';
            chip.innerHTML = '<i class="fas fa-grip-vertical" aria-hidden="true"></i> ';
            chip.appendChild(document.createTextNode(p.name));
            box.appendChild(chip);
            layer.appendChild(box);
            chips[p.id] = box;
            global.WamaGestures.track(chip, {
                start: function () { return { card: current() }; },
                move: function (ev, c) {
                    c.card = current() || c.card;               // la file a pu la remplacer pendant qu'on tire
                    if (!c.tree) { c.tree = starting(c.card).tree; dragging = p.id; box.classList.add('is-dragged'); }
                    c.aim = aimed(ev.clientX, ev.clientY, p.id, c.tree, boxesOf(c.card));
                    hint.classList.toggle('is-shown', !!c.aim);
                    if (c.aim) { put(hint, c.aim.box); hint.textContent = c.aim.said; }
                },
                end: function (ev, c, how) {
                    box.classList.remove('is-dragged');
                    hint.classList.remove('is-shown');
                    dragging = null;
                    if (how.moved && !how.cancelled && c.aim) place(p.id, c.aim.ids, c.aim.side, c.aim.said + '.');
                },
            });
            chip.addEventListener('click', function () { menu(p.id, chip); });
        });
        bar = document.createElement('div');
        bar.className = 'wama-card-organiser-bar';
        bar.said = document.createElement('span');
        bar.said.setAttribute('role', 'status');
        bar.back = document.createElement('span');
        bar.append(bar.back, button('fa-rotate-left', 'Par défaut', 'Rendre aux cards leur disposition', reset),
                   button('fa-check', 'Terminer', 'Ranger les prises', function () { organise(false); }), bar.said);
        layer.appendChild(bar);
        document.body.appendChild(layer);
    }
    /** Les prises suivent la card : la page défile, la file se met à jour, l'agencement change. */
    function follow() {
        frame = 0;
        if (!isOpen()) return;
        var card = current();
        // Pas de card à l'écran (la page remonte ses briques, un autre onglet) : elle est attendue, sans hâte.
        frame = card ? global.requestAnimationFrame(follow) : global.setTimeout(follow, 300);
        if (dragging) return;
        layer.hidden = !card;
        if (!card) return;
        var boxes = boxesOf(card), whole = card.getBoundingClientRect();
        var removed = may('all') ? hidden() : [];
        var now = JSON.stringify([boxes, whole, removed, asked]);
        if (layer.shown === now) return;
        layer.shown = now;
        Object.keys(chips).forEach(function (id) {
            chips[id].hidden = !boxes[id];
            if (boxes[id]) put(chips[id], boxes[id]);
        });
        bar.back.replaceChildren.apply(bar.back, removed.map(function (id) {
            return button('fa-plus', nameOf(id), 'Remettre « ' + nameOf(id) + ' » dans les cards', function () { remove(id, false); });
        }));
        // Ouvert par le cadenas, il se referme là : la barre ne se montre que pour remettre une part retirée.
        bar.lastElementChild.previousElementSibling.hidden = !asked;
        bar.hidden = !asked && !removed.length;
        if (!isWide(card)) bar.said.textContent = whole.width <= state.narrow_below
            ? 'Card étroite : ses parts sont l\'une sous l\'autre, dans l\'ordre choisi.'
            : 'Card de largeur moyenne : la place des parts se voit sur une card plus large ; retirer et replier valent ici.';
        bar.style.left = whole.left + 'px';
        // Sous la card ; au-dessus quand le pied de la page (ou de la fenêtre) la couvrirait.
        var foot = document.querySelector('body > footer'), high = bar.offsetHeight, top = whole.bottom + 2;
        var floor = Math.min(global.innerHeight, foot ? foot.getBoundingClientRect().top : Infinity) - high;
        bar.style.top = (top <= floor ? top : Math.min(whole.top - high - 8, floor)) + 'px';
    }
    /** Par le menu des densités ; ou par le cadenas de la page, sauf derrière une densité (`behind`). */
    function isOpen() { return may('move') && (asked || (unlocked && !behind())); }
    function refresh() {
        if (!isOpen()) { if (layer) layer.hidden = true; return Promise.resolve(); }
        return ready().then(function () {
            if (!isOpen()) return;
            if (!layer) build();
            layer.hidden = false;
            layer.shown = '';
            if (!frame) follow();
        });
    }
    function organise(on) {
        asked = !!on;
        return refresh();
    }

    // ── Une frontière se tire, prises rangées ou non ───────────────────────────────────────────
    /** Les frontières de la card survolée : chaque part qui a une voisine à sa gauche. */
    function borders() {
        if (!may('resize') || !near || !near.isConnected || !isCard(near) || dragging || UNSPLIT[state.design]
            || behind() || !isWide(near) || !lay()) return [];
        var boxes = boxesOf(near), tree = state.design === OWN ? state.tree : state.declared_tree, out = [];
        Object.keys(boxes).forEach(function (id) {
            if (beside(tree, id, boxes)) out.push({ id: id, el: near.querySelector(parts[id].selector), sides: ['w'] });
        });
        return out;
    }
    /** La voisine de la part `id` par son bord gauche — ou, `either`, à défaut par le droit : `{path, other}`, la
     *  part de l'arbre qui touche ce bord et le rang de celle d'à côté. */
    function beside(tree, id, boxes, either) {
        var path = lay().nestPathOf(tree, [id]) || [];
        for (var depth = path.length - 1; depth >= 0; depth--) {
            var mother = lay().nestPartAt(tree, path.slice(0, depth));
            if (!mother.columns) continue;
            for (var step = -1; step <= (either ? 1 : -1); step += 2) {
                for (var other = path[depth] + step; other >= 0 && other < mother.columns.length; other += step) {
                    if (around(mother.columns[other], boxes)) return { path: path.slice(0, depth + 1), other: other };
                }
            }
        }
        return null;
    }
    /** La part `id` prend `px` à sa voisine (ou les lui rend) : tirer la frontière, ou le menu de la part. */
    function split(id, px, either) {
        return keep(function (from, card) {
            var boxes = boxesOf(card), cut = beside(from.tree, id, boxes, either);
            if (!cut) return null;
            var mother = lay().nestPartAt(from.tree, cut.path.slice(0, -1));
            var own = around(mother.columns[cut.path[cut.path.length - 1]], boxes).width, other = around(mother.columns[cut.other], boxes).width;
            var least = Math.min(NARROWEST, own, other);
            var width = Math.max(least, Math.min(own + px, own + other - least));
            return Object.assign(from, { tree: lay().nestSplit(from.tree, cut.path, cut.other, width / (own + other)) });
        }, nameOf(id) + ' : largeur réglée.');
    }

    document.addEventListener('pointerover', function (e) {
        var card = e.target.closest ? e.target.closest('.wama-card') : null;
        if (!dragging && isCard(card) && !isMother(card)) {
            near = card;
            if (!lay()) ready();                    // les frontières se lisent sur l'interface commune
        }
    }, { passive: true });
    document.addEventListener('wama:arranging', function (e) {
        if (unlocked === e.detail.open) return;
        unlocked = e.detail.open;
        refresh();
    });
    document.addEventListener('click', function (e) {
        if (!e.target.closest || !e.target.closest('[data-card-organise]')) return;
        // Un agencement existe, une densité est devant lui : c'est lui qu'on organise.
        var own = behind() && document.querySelector('.wama-design-own');
        if (own) own.click();
        organise(true).then(function () {
            var first = layer && layer.querySelector('.wama-card-part:not([hidden]) .wama-card-chip');
            if (first) first.focus({ preventScroll: true });
        });
    });
    if (global.WamaEdgeGrip) {
        global.WamaEdgeGrip.offer({ bricks: borders, resize: function (id, side, px) { split(id, px); } });
    }

    global.WamaCardLayout = { organise: organise, designed: function (design) {
        state.design = design;
        if (design !== OWN) state.density = design;
        refresh();
    } };
})(window);
