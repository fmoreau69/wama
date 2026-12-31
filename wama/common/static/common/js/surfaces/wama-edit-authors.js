/**
 * QUI A ÉCRIT QUOI, et suivre ceux qui travaillent sur la même chose (`WAMA_COLLABORATION §6`, 2026-12-31).
 *
 * Un seul module, monté par le noyau des pages d'édition (`wama-surface.js`) : aucune page, aucune app n'a rien à
 * écrire. Le serveur dit qui a écrit quoi (`edit_authors.told`, tiré de l'historique de la card) par CHEMIN dans la
 * valeur ; chaque brique qui montre la valeur dit seulement OÙ elle montre chaque chemin :
 *
 *   mount(…) → { authors: function () { return [
 *       { path: [3, 'text'], node: el, from: 0, to: 42 },   // un texte : la tranche [from, to) que `el` affiche
 *       { path: [3, 'speaker_id'], el: input },              // une autre valeur : l'élément entier se marque
 *       { path: ['added', 2], show: fn },                    // peint par la brique elle-même (`ctx.authorOf`)
 *   ]; } }
 *
 * Le texte se colore par les surlignages du navigateur (`CSS.highlights`) : le texte édité n'est jamais touché, et
 * la couleur suit la frappe. Rien n'est peint sur une valeur qui n'est pas celle que le serveur a lue (`token`).
 *
 * Ce que la page montre, dès qu'un AUTRE (une personne, l'assistant) a écrit ou est présent : une pastille par
 * personne (sa couleur, ce qu'elle a changé, si elle est là), la liste de ses changements (ancien → nouveau,
 * accepter, remettre l'ancien), et ce qui a changé depuis la dernière visite. Seul sur sa card : rien.
 */
(function (global) {
    'use strict';

    var SHOW_KEY = 'wama.edit.authors';
    var COLOURS = 8;
    var TOGETHER_MS = 5000, ALONE_MS = 20000;
    var LISTED = 60;

    // ── Pures (V8) ───────────────────────────────────────────────────────────────────────────────
    function starts(path, prefix) {
        return prefix.length <= path.length && prefix.every(function (step, i) { return String(step) === String(path[i]); });
    }

    /** Les passages à peindre d'une place : `[{id, from, to}]` dans SES positions, `[{id}]` pour un élément. */
    function hits(marks, place) {
        var out = [];
        (marks || []).forEach(function (mark) {
            if (!starts(mark.path, place.path)) return;
            if (!mark.runs) { out.push({ id: mark.id }); return; }
            var exact = mark.path.length === place.path.length && place.from != null;
            mark.runs.forEach(function (run) {
                if (!exact) { out.push({ id: run[2] }); return; }
                var from = Math.max(run[0], place.from), to = Math.min(run[1], place.to);
                if (from < to || (run[0] === run[1] && run[0] >= place.from && run[0] <= place.to)) {
                    out.push({ id: run[2], from: from - place.from, to: to - place.from });
                }
            });
        });
        return out;
    }

    /** Où le curseur se remet dans un texte relu : décalé de ce qui a changé avant lui. */
    function movedOffset(before, after, offset) {
        if (before === after) return offset;
        var head = 0, max = Math.min(before.length, after.length);
        while (head < max && before[head] === after[head]) head++;
        if (offset <= head) return offset;
        var tail = 0;
        while (tail < max - head && before[before.length - 1 - tail] === after[after.length - 1 - tail]) tail++;
        if (offset >= before.length - tail) return offset + after.length - before.length;
        return Math.min(offset, after.length - tail);
    }

    /** Ce qui a changé depuis la dernière visite, en une phrase : « Camille : 3 changements ». '' sans rien. */
    function sinceSaid(told) {
        var by = {}, changes = told.changes || {};
        apart(changes, Object.keys(changes).filter(function (id) { return changes[id].fresh && !changes[id].quiet; })).forEach(function (id) {
            by[changes[id].by] = (by[changes[id].by] || 0) + 1;
        });
        return (told.people || []).filter(function (p) { return by[p.key]; }).map(function (p) {
            return p.name + ' : ' + by[p.key] + ' changement' + (by[p.key] > 1 ? 's' : '');
        }).join(' · ');
    }

    /** Les personnes de la barre : celles qui ont écrit, puis celles qui sont là sans avoir écrit. */
    function shownPeople(told, present) {
        var here = {}, out = [];
        (present || []).forEach(function (p) { here[p.key] = p; });
        ((told || {}).people || []).forEach(function (p) {
            out.push(Object.assign({}, p, { here: !!here[p.key] }));
            delete here[p.key];
        });
        (present || []).forEach(function (p) { if (here[p.key]) out.push({ key: p.key, name: p.name, me: false, count: 0, here: true }); });
        return out;
    }
    function involved(people) { return people.some(function (p) { return !p.me; }); }

    /** `ids` sans ceux qui vont avec un changement déjà dit : ils se lisent dans sa ligne. */
    function apart(changes, ids) {
        var told = {};
        return ids.filter(function (id) {
            if (told[id]) return false;
            (changes[id].mates || []).forEach(function (mate) { told[mate] = true; });
            return true;
        });
    }
    function when(iso) {
        var d = new Date(iso);
        return isNaN(d) ? '' : d.toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
    }

    function make(tag, cls, text) {
        var el = document.createElement(tag);
        if (cls) el.className = cls;
        if (text != null) el.textContent = text;
        return el;
    }
    function button(text, icon, fn) {
        var b = make('button', 'btn btn-sm btn-outline-secondary py-0');
        b.type = 'button';
        b.innerHTML = '<i class="fas ' + icon + '"></i> ';
        b.appendChild(document.createTextNode(text));
        b.addEventListener('click', fn);
        return b;
    }

    /** La place [décalage] dans les nœuds de texte de `el` : `[nœud, décalage]`, null au-delà. */
    function textPoint(el, offset) {
        var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), node, last = null;
        while ((node = walker.nextNode())) {
            if (offset <= node.length) return [node, offset];
            offset -= node.length;
            last = node;
        }
        return last && offset === 0 ? [last, last.length] : null;
    }

    /** Garder le curseur pendant `fn`, qui redessine : le même champ (même brique, même classe, même rang — ou le
     *  rang voisin qui porte le même texte, quand une ligne est née ou partie avant lui). */
    function keepCaret(root, fn) {
        var el = document.activeElement;
        var field = el && root.contains(el) && (el.isContentEditable || /^(INPUT|TEXTAREA)$/.test(el.tagName)) ? el : null;
        if (!field) { fn(); return; }
        var body = field.closest('.wama-brick-body') || root, cls = field.classList[0] || '', tag = field.tagName;
        var input = !field.isContentEditable, before = input ? field.value : field.textContent, offset = null;
        try {
            if (input) offset = field.selectionStart;
            else {
                var sel = global.getSelection(), r = sel.getRangeAt(0).cloneRange();
                r.selectNodeContents(field);
                r.setEnd(sel.getRangeAt(0).endContainer, sel.getRangeAt(0).endOffset);
                offset = r.toString().length;
            }
        } catch (_) { /* sans sélection lisible : le champ seul */ }
        function twins() {
            return Array.prototype.filter.call(body.querySelectorAll(tag + (cls ? '.' + cls : '')), function (one) {
                return one.dataset.i != null;
            });
        }
        var rank = twins().indexOf(field);
        fn();
        var now = twins(), said = function (one) { return one && (input ? one.value : one.textContent); };
        var at = field.isConnected ? field : now[rank];
        if (at && said(at) !== before) {
            var near = now.map(function (one, i) { return [Math.abs(i - rank), one]; })
                .filter(function (pair) { return said(pair[1]) === before; })
                .sort(function (a, b) { return a[0] - b[0]; })[0];
            if (near) at = near[1];
        }
        if (!at) return;
        if (document.activeElement !== at) at.focus({ preventScroll: true });
        if (offset == null) return;
        var to = movedOffset(before, said(at) || '', offset);
        try {
            if (input) at.setSelectionRange(to, to);
            else {
                var point = textPoint(at, to);
                if (!point) return;
                var range = document.createRange();
                range.setStart(point[0], point[1]);
                range.collapse(true);
                var s = global.getSelection();
                s.removeAllRanges();
                s.addRange(range);
            }
        } catch (_) { /* le champ garde au moins le clavier */ }
    }

    /**
     * Monte la barre et le suivi d'une page. `host` (le noyau) :
     *   root, head, url (`authors_url`), dataUrl, bricks() → les briques montées, field(), token(), dirty(), busy(),
     *   canEdit(), adopt(données) — la valeur d'un autre, prise telle quelle —, wrote(réponse), banner, status, on.
     */
    function create(host) {
        var App = global.WamaApp || {};
        var told = null, present = [], mark = null, on = localStorage.getItem(SHOW_KEY) !== '0';
        var places = [], timer = null, loading = null, stopped = false;
        var bar = make('span', 'wama-authors');
        bar.hidden = true;
        host.head.insertBefore(bar, host.head.querySelector('.wama-surface-status'));
        var panel = make('div', 'wama-authors-panel');
        panel.hidden = true;
        document.body.appendChild(panel);

        function changeOf(id) { return ((told || {}).changes || {})[id] || null; }
        function personOf(key) { return ((told || {}).people || []).filter(function (p) { return p.key === key; })[0] || {}; }
        function fresh() { return !!told && told.token === host.token() && !host.dirty(); }
        function visible() { return on && !bar.hidden; }

        // ── Peindre ──────────────────────────────────────────────────────────────────────────────
        function clear() {
            if (global.CSS && CSS.highlights) for (var i = 1; i <= COLOURS; i++) CSS.highlights.delete('wama-author-' + i);
            host.root.ownerDocument.querySelectorAll('.wama-by').forEach(function (el) {
                el.classList.remove('wama-by');
                el.style.removeProperty('--wama-author');
                delete el.dataset.author;
            });
            places = [];
        }
        function colourVar(n) { return 'var(--wama-author-' + n + ')'; }

        function paint() {
            if (!fresh()) return;
            clear();
            var ranges = {};
            host.bricks().forEach(function (brick) {
                if (!brick.authors) return;
                (brick.authors() || []).forEach(function (place) {
                    hits(told.marks, place).forEach(function (hit) {
                        var change = changeOf(hit.id);
                        if (!change) return;
                        var seen = { id: hit.id, place: place, range: null };
                        places.push(seen);
                        if (place.node && hit.from != null && place.node.textContent.length === place.to - place.from) {
                            var a = textPoint(place.node, hit.from), b = textPoint(place.node, hit.to);
                            if (!a || !b) return;
                            seen.range = document.createRange();
                            seen.range.setStart(a[0], a[1]);
                            seen.range.setEnd(b[0], b[1]);
                        }
                        if (!visible() || change.accepted) return;
                        var colour = personOf(change.by).colour;
                        if (seen.range) (ranges[colour] = ranges[colour] || []).push(seen.range);
                        else if (place.el) {
                            place.el.classList.add('wama-by');
                            place.el.style.setProperty('--wama-author', colourVar(colour));
                            place.el.dataset.author = hit.id;
                        }
                    });
                });
            });
            if (global.CSS && CSS.highlights && global.Highlight) Object.keys(ranges).forEach(function (colour) {
                var marks = new Highlight();
                ranges[colour].forEach(function (r) { marks.add(r); });
                CSS.highlights.set('wama-author-' + colour, marks);
            });
            host.emit('authors', {});                 // les briques qui peignent elles-mêmes se redessinent
        }

        /** Pour une brique qui peint elle-même : `{id, colour}` de ce qui est à ce chemin, null sans couleur. */
        function authorOf(path) {
            if (!visible() || !fresh()) return null;
            var found = null;
            hits(told.marks, { path: path }).forEach(function (hit) {
                var c = changeOf(hit.id);
                if (c && !c.accepted && (!found || c.at > changeOf(found).at)) found = hit.id;
            });
            if (!found) return null;
            var n = personOf(changeOf(found).by).colour;
            return { id: found, colour: getComputedStyle(document.documentElement).getPropertyValue('--wama-author-' + n).trim() };
        }

        /** La couleur de chacun, partout où sa pastille paraît (la liste de l'historique) — par une feuille, pas par
         *  un passage sur le document : la liste se redessine d'elle-même. */
        var sheet = null;
        function sayColours() {
            if (!document.adoptedStyleSheets || !global.CSSStyleSheet) return;
            if (!sheet) {
                sheet = new CSSStyleSheet();
                document.adoptedStyleSheets = document.adoptedStyleSheets.concat(sheet);
            }
            sheet.replaceSync(on && !bar.hidden ? ((told || {}).people || []).map(function (p) {
                return '.wama-gesture-row .wama-author-dot[data-by="' + p.key + '"] { display: inline-block; --wama-author: ' + colourVar(p.colour) + '; }';
            }).join('\n') : '');
        }

        // ── La barre ─────────────────────────────────────────────────────────────────────────────
        function drawBar() {
            var people = shownPeople(told, present);
            bar.hidden = !involved(people);
            bar.textContent = '';
            sayColours();
            if (bar.hidden) { close(); return; }
            var eye = button('', on ? 'fa-eye' : 'fa-eye-slash', function () {
                on = !on;
                localStorage.setItem(SHOW_KEY, on ? '1' : '0');
                drawBar();
                if (on) paint(); else { clear(); host.emit('authors', {}); }
            });
            eye.dataset.authors = 'toggle';
            eye.title = on ? 'Masquer les couleurs « qui a écrit quoi »' : 'Montrer en couleur qui a écrit quoi';
            eye.setAttribute('aria-label', eye.title);
            eye.setAttribute('aria-pressed', String(on));
            bar.appendChild(eye);
            people.forEach(function (p) {
                var chip = make('button', 'wama-author-chip' + (p.here ? ' is-here' : ''));
                chip.type = 'button';
                chip.dataset.author = p.key;
                if (p.colour) chip.style.setProperty('--wama-author', colourVar(p.colour));
                chip.appendChild(make('i', 'wama-author-dot'));
                chip.appendChild(make('span', '', p.me ? 'Vous' : p.name));
                if (p.count) chip.appendChild(make('b', '', String(p.count)));
                chip.title = (p.me ? 'Vous' : p.name) + (p.here ? ' — sur cette page en ce moment' : '') +
                    (p.count ? ' — ' + p.count + ' changement' + (p.count > 1 ? 's' : '') + ' à relire (clic : la liste)' : '');
                if (p.colour) chip.addEventListener('click', function () {
                    if (!panel.hidden && panel.dataset.of === p.key) { close(); return; }
                    openList(chip.getBoundingClientRect(), p.key);
                });
                bar.appendChild(chip);
            });
        }

        // ── La liste des changements, et la bulle d'un seul ──────────────────────────────────────
        function close() { panel.hidden = true; delete panel.dataset.of; }

        function row(id) {
            var c = changeOf(id), box = make('div', 'wama-author-change' + (c.accepted ? ' is-accepted' : ''));
            box.dataset.change = id;
            // Ce qui va ensemble (un segment coupé, un cadre déplacé) se lit et se tranche ensemble.
            var group = [c].concat((c.mates || []).map(changeOf)).filter(Boolean);
            group.forEach(function (one) {
                if (!one.old && !one.new && group.length > 1) return;
                var said = make('div', 'wama-author-said');
                if (one.old) said.appendChild(make('del', '', one.old));
                if (one.old && one.new) said.appendChild(document.createTextNode(' → '));
                if (one.new) said.appendChild(make('ins', '', one.new));
                if (!one.old && !one.new) said.textContent = 'Mise en place ou état changé';
                box.appendChild(said);
            });
            box.appendChild(make('small', '', when(c.at) + (c.fresh ? ' · nouveau' : '') +
                (c.accepted ? ' · accepté par ' + c.accepted.by + ', ' + when(c.accepted.at) : '')));
            var acts = make('div', 'wama-author-acts');
            if (spot(id)) acts.appendChild(button('Voir', 'fa-location-crosshairs', function () { go(id); }));
            if (host.canEdit()) {
                if (c.accepted) acts.appendChild(button('Rouvrir', 'fa-rotate-left', function () { act({ action: 'reopen', ids: [id] }); }));
                else {
                    acts.appendChild(button('Accepter', 'fa-check', function () { act({ action: 'accept', ids: [id] }); }));
                    var back = button('Remettre l’ancien', 'fa-arrow-rotate-left', function () { act({ action: 'put_back', id: id }); });
                    back.disabled = !c.whole;
                    if (!c.whole) back.title = 'Quelqu’un a écrit depuis à l’intérieur de ce passage : reprenez-le à la main';
                    acts.appendChild(back);
                }
            }
            box.appendChild(acts);
            return box;
        }

        function open(rect, title, ids, of) {
            ids = apart(told.changes, ids);
            panel.textContent = '';
            var head = make('div', 'wama-authors-panel-head');
            head.appendChild(make('b', '', title));
            var pending = ids.slice(0, LISTED).filter(function (id) { return !changeOf(id).accepted; });
            if (host.canEdit() && of && pending.length > 1) {
                head.appendChild(button(ids.length > LISTED ? 'Accepter ceux-ci' : 'Tout accepter', 'fa-check-double', function () { act({ action: 'accept', ids: pending }); }));
            }
            var shut = button('', 'fa-xmark', close);
            shut.setAttribute('aria-label', 'Fermer');
            head.appendChild(shut);
            panel.appendChild(head);
            ids.slice(0, LISTED).forEach(function (id) { panel.appendChild(row(id)); });
            if (ids.length > LISTED) panel.appendChild(make('small', '', 'Et ' + (ids.length - LISTED) + ' autres, plus anciens.'));
            if (!ids.length) panel.appendChild(make('small', '', 'Rien à relire.'));
            if (of) panel.dataset.of = of; else delete panel.dataset.of;
            panel.hidden = false;
            var w = panel.offsetWidth, h = panel.offsetHeight;
            // Entre l'en-tête et le pied de page, jamais dessous.
            var top = edge('--fm-header-height') + 4, bottom = global.innerHeight - edge('--fm-footer-height') - 4;
            panel.style.left = Math.max(8, Math.min(rect.left, global.innerWidth - w - 8)) + 'px';
            panel.style.top = Math.max(top, rect.bottom + 4 + h > bottom ? Math.min(rect.top - 4, bottom) - h : rect.bottom + 4) + 'px';
        }
        function edge(name) { return parseFloat(getComputedStyle(document.body).getPropertyValue(name)) || 0; }
        function idsOf(key) {
            return Object.keys(told.changes).filter(function (id) { return told.changes[id].by === key && !told.changes[id].quiet; })
                .sort(function (a, b) {
                    var x = told.changes[a], y = told.changes[b];
                    return (x.accepted ? 1 : 0) - (y.accepted ? 1 : 0) || (x.at < y.at ? 1 : -1);
                });
        }
        function openList(rect, key) {
            var p = personOf(key);
            open(rect, p.me ? 'Vos changements' : 'Changements de ' + p.name, idsOf(key), key);
        }
        /** La bulle d'UN passage, là où on l'a touché. */
        function showAuthor(id, rect) {
            var c = changeOf(id);
            if (c) open(rect, personOf(c.by).me ? 'Vous' : personOf(c.by).name, [id]);
        }

        function spot(id) { return places.filter(function (one) { return one.id === id; })[0] || null; }
        function go(id) {
            var one = spot(id);
            if (!one) return;
            if (one.place.show) { one.place.show(); return; }
            var el = one.place.node || one.place.el;
            el.scrollIntoView({ block: 'center' });
            el.classList.add('wama-author-flash');
            setTimeout(function () { el.classList.remove('wama-author-flash'); }, 1600);
        }

        // Un clic (sans sélectionner) sur un passage en couleur : qui, quand, et ce qu'il remplaçait.
        host.page.addEventListener('click', function (ev) {
            if (!visible() || !fresh() || ev.target.closest('.wama-authors')) return;
            var sel = global.getSelection();
            if (sel && !sel.isCollapsed) return;
            var marked = ev.target.closest('.wama-by');
            if (marked) { showAuthor(marked.dataset.author, marked.getBoundingClientRect()); return; }
            var hit = places.filter(function (one) {
                return one.range && !changeOf(one.id).accepted && Array.prototype.some.call(one.range.getClientRects(), function (r) {
                    return ev.clientX >= r.left && ev.clientX <= r.right && ev.clientY >= r.top && ev.clientY <= r.bottom;
                });
            })[0];
            if (hit) showAuthor(hit.id, hit.range.getBoundingClientRect());
        });
        document.addEventListener('mousedown', function (ev) {
            if (!panel.hidden && !panel.contains(ev.target) && !bar.contains(ev.target)) close();
        });
        // La touche « refermer » des menus, par le clavier commun : la bulle ne prend qu'elle.
        if (global.WamaKeys) global.WamaKeys.register({ owner: 'card_menu', scope: 'layer', modal: false,
            open: function () { return !panel.hidden; },
            handle: function (ev) {
                if (panel.hidden || global.WamaKeys.action(ev, 'card_menu', { Escape: 'close' }) !== 'close') return false;
                close();
                return true;
            } });

        // ── Trancher ─────────────────────────────────────────────────────────────────────────────
        function act(payload) {
            close();
            return host.settled().then(function (ok) {
                if (!ok) return false;
                return App.csrfFetch(host.url, App.csrfToken(), {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(Object.assign({ field: host.field() }, payload)),
                }).then(App.jsonOrExplain).then(function (res) {
                    if (res.error) throw new Error(res.error);
                    if (res.missed && App.toast) App.toast(res.missed + ' passage(s) ont changé depuis : relisez-les avant d’en décider.', 'warning');
                    return (payload.action === 'put_back' ? follow(true) : load()).then(function () { return true; });
                });
            }).catch(function (e) {
                if (App.toast) App.toast(e.message, 'danger');
                return load().then(function () { return false; });
            });
        }

        // ── Lire ─────────────────────────────────────────────────────────────────────────────────
        function load(visit) {
            if (loading) return loading.then(function () { return load(visit); });
            var asked = host.field();
            loading = fetch(host.url + '?field=' + encodeURIComponent(asked) + (visit ? '&visit=1' : ''), { credentials: 'same-origin' })
                .then(App.jsonOrExplain).then(function (res) {
                    loading = null;
                    if (res.error || asked !== host.field()) return;
                    told = res;
                    if (mark === null) mark = res.mark;
                    drawBar();
                    if (involved(shownPeople(told, present))) paint();
                    if (visit) sayVisit();
                    // Écrit entre la lecture de la page et celle-ci : la page le prend tout de suite.
                    if (visit && res.token !== host.token()) return follow(true);
                }).catch(function () { loading = null; });
            return loading;
        }
        function sayVisit() {
            var text = sinceSaid(told);
            if (!text) return;
            var box = host.banner('visit', 'alert-info', '<i class="fas fa-clock-rotate-left me-1"></i>Depuis votre dernière visite — <span></span> ' +
                '<button type="button" class="btn btn-sm btn-light py-0 ms-2" data-visit="see">Voir</button> ' +
                '<button type="button" class="btn btn-sm btn-light py-0" data-visit="close">Fermer</button>');
            box.querySelector('span').textContent = text;
            box.querySelector('[data-visit="close"]').addEventListener('click', function () { host.banner('visit', '', null); });
            box.querySelector('[data-visit="see"]').addEventListener('click', function (ev) {
                open(ev.target.getBoundingClientRect(), 'Depuis votre dernière visite',
                     Object.keys(told.changes).filter(function (id) { return told.changes[id].fresh && !told.changes[id].quiet; }));
            });
        }

        // Un geste en cours à la souris (une zone qu'on déplace, une ligne qu'on glisse) désigne ce qu'il a pris au
        // départ : rien ne bouge dessous avant qu'il finisse.
        var held = '';
        function hold(by) { return function () { held = by; }; }
        host.page.addEventListener('pointerdown', hold('pointer'), true);
        host.page.addEventListener('dragstart', hold('drag'), true);
        // Au doigt, faire défiler reprend le pointeur ; un glisser le reprend aussi, mais il continue.
        global.addEventListener('pointercancel', function () { if (held === 'pointer') held = ''; }, true);
        ['pointerup', 'mouseup', 'dragend', 'drop'].forEach(function (name) {
            global.addEventListener(name, hold(''), true);
        });
        function free() { return !held && !host.dirty() && !host.busy(); }

        // ── Suivre en direct ─────────────────────────────────────────────────────────────────────
        /** Prend l'état du serveur s'il a bougé (`force` : même sans marque neuve). Jamais sous une frappe. */
        function follow(force, next) {
            if (!free()) return Promise.resolve(false);
            var asked = host.field(), from = host.token();
            return fetch(host.dataUrl + (asked ? '?field=' + encodeURIComponent(asked) : ''), { credentials: 'same-origin' })
                .then(App.jsonOrExplain).then(function (data) {
                    // Une frappe commencée pendant la lecture passe d'abord : son enregistrement réunira les deux.
                    // Et un enregistrement fait entre-temps est plus neuf que cette lecture.
                    if (data.error || !free() || asked !== host.field() || from !== host.token()) return false;
                    if (next != null) mark = next;
                    var moved = data.token !== host.token();
                    if (moved) keepCaret(host.page, function () { host.adopt(data); });
                    return load().then(function () {
                        if (moved && !force) sayMoved();
                        return true;
                    });
                }).catch(function () { return false; });
        }
        function sayMoved() {
            var last = null;
            Object.keys(told.changes).forEach(function (id) {
                var c = told.changes[id];
                if (!personOf(c.by).me && (!last || c.at > last.at)) last = c;
            });
            host.status(last ? personOf(last.by).name + ' vient de modifier cette page' : 'Mis à jour', 'ok');
        }
        function beat() {
            clearTimeout(timer);
            if (stopped) return;
            timer = setTimeout(pulse, present.length ? TOGETHER_MS : ALONE_MS);
        }
        function pulse() {
            if (document.hidden) { beat(); return Promise.resolve(); }
            return fetch(host.dataUrl + '?only=pulse&poll=1', { credentials: 'same-origin' }).then(App.jsonOrExplain).then(function (res) {
                if (res.error) return;
                here(res.people);
                if (mark !== null && res.mark !== mark) return follow(false, res.mark);
            }).catch(function () { /* WAMA relancé : au prochain battement */ }).then(beat, beat);
        }
        function here(people) {
            var before = JSON.stringify(present);
            present = people || [];
            if (JSON.stringify(present) === before) return;
            var hidden = bar.hidden;
            drawBar();
            if (hidden && !bar.hidden) paint();
        }
        document.addEventListener('visibilitychange', function () { if (!document.hidden) pulse(); });
        global.addEventListener('pagehide', function () { stopped = true; clearTimeout(timer); });

        host.on('change', function () { if (fresh() && !bar.hidden) paint(); });
        ['settings', 'authors-repaint'].forEach(function (name) { host.on(name, function () { if (!bar.hidden) paint(); }); });
        host.on('history', function () { load(); });
        host.on('target', function () { load(); });

        return {
            start: function () { return load(true).then(beat); },
            /** Un enregistrement d'ICI vient d'être pris : sa marque est la nôtre. */
            saved: function (res) {
                if (res.mark != null) mark = res.mark;
                if (!bar.hidden || res.merged) load();
            },
            here: here, authorOf: authorOf, showAuthor: showAuthor, pulse: pulse,
        };
    }

    /**
     * Deux enregistrements se TOUCHENT : ce qui se touche se montre, passage par passage, et la personne choisit.
     * `box` : le bandeau ; `conflicts` : la réponse du serveur ; `done(choix)` quand tout est choisi. Rien n'est
     * écrit d'ici là.
     */
    function choose(box, by, conflicts, done) {
        var chosen = {};
        box.textContent = '';
        var head = make('div', 'wama-conflict-head');
        head.appendChild(make('b', '', 'Le même passage a aussi été changé par ' + (by || 'une autre personne') + '. Que garder ?'));
        function all(side) {
            conflicts.forEach(function (c) { chosen[c.id] = side; });
            done(chosen);
        }
        if (conflicts.length > 1) {
            head.appendChild(button('Tout le mien', 'fa-user', function () { all('mine'); }));
            head.appendChild(button('Tout le sien', 'fa-user-group', function () { all('theirs'); }));
        }
        box.appendChild(head);
        conflicts.forEach(function (c) {
            var line = make('div', 'wama-conflict');
            line.dataset.conflict = c.id;
            var pick = function (side) {
                return function () {
                    chosen[c.id] = side;
                    line.dataset.chosen = side;
                    if (conflicts.every(function (one) { return chosen[one.id]; })) done(chosen);
                };
            };
            {
                if (c.old) line.appendChild(make('del', '', c.old));
                line.appendChild(make('span', 'wama-conflict-mine', 'Vous : ' + (c.mine || '(retiré)')));
                line.appendChild(make('span', 'wama-conflict-theirs', (by || 'L’autre') + ' : ' + (c.theirs || '(retiré)')));
            }
            line.appendChild(button('Garder le mien', 'fa-user', pick('mine')));
            line.appendChild(button('Garder le sien', 'fa-user-group', pick('theirs')));
            if (c.both) line.appendChild(button('Garder les deux', 'fa-layer-group', pick('both')));
            box.appendChild(line);
        });
    }

    /** L'élément CHOISI, une fois l'état d'un autre pris : son rang dans une liste (`3`, un segment), ou celui d'un
     *  ajout (`'a3'`, `WamaDetections`). null quand il n'est plus là ; tout autre nom ne dépend pas du rang. Pure. */
    function followed(before, after, id) {
        var many = Array.isArray(before), m = /^(a?)(\d+)$/.exec(id == null ? '' : String(id));
        if (!m || many === !!m[1]) return id;
        var was = (many ? before : (before || {}).added) || [], now = (many ? after : (after || {}).added) || [];
        var rank = Number(m[2]), held = JSON.stringify(was[rank]);
        if (JSON.stringify(now[rank]) !== held) {
            var there = now.map(function (one) { return JSON.stringify(one); }).indexOf(held);
            if (there < 0 && was.length !== now.length) return null;
            if (there >= 0) rank = there;
        }
        return many ? rank : 'a' + rank;
    }

    global.WamaEditAuthors = { create: create, choose: choose, keepCaret: keepCaret, followed: followed,
                               // Pures, pour les gardes (V8).
                               hits: hits, apart: apart, movedOffset: movedOffset, sinceSaid: sinceSaid, shownPeople: shownPeople, involved: involved };
})(window);
