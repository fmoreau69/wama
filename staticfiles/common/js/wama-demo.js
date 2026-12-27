/**
 * wama-demo.js — LE LECTEUR DE DÉMONSTRATIONS REJOUÉES (`ROADMAP §30.5`, 2026-12-27).
 *
 * Il joue, sur la VRAIE page d'une app, le scénario que l'app déclare (`<app>/demos.py`,
 * `services/demo_replay.py`) : un pointeur qui se déplace, une légende, de vrais clics dans la page.
 * Le temps est l'AXE commun (`WamaAxis`), les commandes le TRANSPORT et son clavier : lecture, pause,
 * étape précédente / suivante, position, vitesse. Rien d'autre n'avance une démonstration.
 *
 * Chargé EN TÊTE de `base.html`, sur une page `?demo=` seulement, parce que son premier geste est un
 * VERROU : aucune requête qui écrit ne part de la page (fetch, XMLHttpRequest, formulaire, balise). Le
 * serveur en refuse autant (`DemoReplayMiddleware`). La page entière est `inert` : les gestes de
 * l'utilisateur ne vont qu'à la barre du lecteur, ceux du scénario passent par script.
 *
 * Une étape a trois instants : son ENTRÉE (refermer, amener la cible à l'écran), son GESTE (le pointeur
 * est arrivé), sa FIN (un texte entièrement tapé, un traitement rejoué jusqu'au bout). La position du
 * pointeur, le texte tapé et la barre d'un traitement se CALCULENT du temps ; une pause ou une vitesse
 * n'a donc rien à prévoir. Revenir en arrière remet la page au départ et rejoue jusque-là.
 *
 * `WamaDemo.state()` dit où l'on en est, ce qui a manqué et ce que le verrou a retenu : c'est ce que
 * lit le passage de la nuit (`services/ui_smoke_demo.py`).
 */
(function (global) {
    'use strict';

    var doc = global.document;
    var declared = doc.getElementById('wama-demo-script');
    if (!declared) return;
    var script = JSON.parse(declared.textContent);

    // ── Le verrou : rien de cette page n'écrit ──────────────────────────────────────────────────
    var blocked = [];
    function writes(method) { return !/^(GET|HEAD|OPTIONS)$/i.test(method || 'GET'); }
    function hold(method, url) { blocked.push(String(method).toUpperCase() + ' ' + url); }

    if (global.fetch) {
        var realFetch = global.fetch;
        global.fetch = function (input, init) {
            var asked = input && typeof input === 'object' && 'url' in input ? input : null;
            var method = (init && init.method) || (asked && asked.method) || 'GET';
            if (!writes(method)) return realFetch.apply(this, arguments);
            hold(method, asked ? asked.url : input);
            // Jamais tenue : ni réussite annoncée à tort, ni erreur affichée pour un refus voulu.
            return new Promise(function () {});
        };
    }
    var realOpen = global.XMLHttpRequest.prototype.open, realSend = global.XMLHttpRequest.prototype.send;
    global.XMLHttpRequest.prototype.open = function (method, url) {
        this.wamaHeld = writes(method) ? [method, url] : null;
        return realOpen.apply(this, arguments);
    };
    global.XMLHttpRequest.prototype.send = function () {
        if (this.wamaHeld) { hold(this.wamaHeld[0], this.wamaHeld[1]); return undefined; }
        return realSend.apply(this, arguments);
    };
    if (global.navigator.sendBeacon) {
        global.navigator.sendBeacon = function (url) { hold('POST', url); return true; };
    }
    function holdForm(form) {
        if (!writes(form.method)) return false;
        hold(form.method, form.action);
        return true;
    }
    doc.addEventListener('submit', function (e) {
        if (holdForm(e.target)) { e.preventDefault(); e.stopImmediatePropagation(); }
    }, true);
    var realSubmit = global.HTMLFormElement.prototype.submit;
    global.HTMLFormElement.prototype.submit = function () { if (!holdForm(this)) realSubmit.call(this); };

    // ── Le déroulé : chaque étape, ses trois instants sur l'axe ─────────────────────────────────
    // Ce qu'on attend avant de dire qu'il manque : une cible, déjà dans la page, peu ; l'EFFET d'un
    // geste, le temps d'un serveur qui vient de démarrer (mesuré : 54 s pour sa première réponse).
    var TARGET_MS = 10000, EFFECT_MS = 90000, SLOW_MS = 1500;
    var steps = [], events = [], total = 0;
    (script.steps || []).forEach(function (declaredStep, n) {
        var step = Object.assign({ n: n, start: total }, declaredStep);
        step.act = step.start + Math.min(1.1, step.seconds * 0.35);
        step.end = step.start + step.seconds;
        step.done = step.act + (step.end - step.act) * 0.7;
        total = step.end;
        steps.push(step);
        events.push({ t: step.start, run: enter, step: step }, { t: step.act, run: act, step: step });
        if (step.gesture === 'type' || step.gesture === 'process') {
            events.push({ t: step.done, run: finish, step: step });
        }
    });

    var axis = null, ui = null;
    var next = 0;                 // le premier instant pas encore joué
    var busy = false, resume = false, ended = false;
    var missing = [];             // [{step, what}] : ce que la page n'a pas montré
    var undo = [];                // ce qu'il faut remettre pour revenir au départ

    // ── Lire la page ────────────────────────────────────────────────────────────────────────────
    function shownOf(selector) {
        if (!selector) return null;
        var seen = [].slice.call(doc.querySelectorAll(selector)).filter(function (node) {
            // Ce qu'on VOIT : un champ d'une section repliée a une place dans la page et ne se voit pas.
            return node.getClientRects().length &&
                (!node.checkVisibility || node.checkVisibility({ visibilityProperty: true }));
        });
        // Dans une modale, la dernière ouverte est la vivante ; sur une card, le PREMIER : ses propres
        // boutons viennent avant ceux de ses process.
        var layered = seen.filter(function (node) { return node.closest('.modal'); });
        return layered.length ? layered[layered.length - 1] : (seen[0] || null);
    }
    function until(test, limit) {
        return new Promise(function (resolve) {
            var since = Date.now();
            (function look() {
                var found = test(), waited = Date.now() - since;
                if (ui) ui.wait.hidden = !!found || waited < SLOW_MS || waited > limit;
                if (found || waited > limit) { resolve(found); return; }
                global.setTimeout(look, 40);
            })();
        });
    }
    function lacks(step, what) {
        if (!missing.some(function (m) { return m.step === step.n + 1 && m.what === what; })) {
            missing.push({ step: step.n + 1, what: what });
        }
    }
    function entryOf(selector) {
        var card = doc.querySelector(selector);
        return card && (card.closest('.wama-queue-entry') || card);
    }
    function show(entry, on) { if (entry) entry.style.display = on ? 'contents' : 'none'; }

    /** La scène de départ : les cards qui n'arrivent qu'en route ne sont pas encore là. */
    function stage() {
        steps.forEach(function (step) { if (step.becomes.length) show(entryOf(step.becomes[1]), false); });
        steps.slice().reverse().forEach(function (step) {
            if (step.becomes.length && !steps.some(function (s) { return s.becomes[1] === step.becomes[0]; })) {
                show(entryOf(step.becomes[0]), true);
            }
        });
    }
    function become(step) {
        show(entryOf(step.becomes[0]), false);
        show(entryOf(step.becomes[1]), true);
    }

    function closeLayers() {
        var open = [].slice.call(doc.querySelectorAll('.modal.show'));
        open.forEach(function (modal) {
            var held = global.bootstrap && global.bootstrap.Modal.getInstance(modal);
            if (held) held.hide();
        });
        return open.length ? until(function () { return !doc.querySelector('.modal.show'); }, TARGET_MS) : Promise.resolve(true);
    }

    function say(element, names) {
        names.forEach(function (name) { element.dispatchEvent(new Event(name, { bubbles: true })); });
    }
    function write(element, value, names) {
        element.value = value;
        say(element, names);
    }

    // ── Les trois instants d'une étape ──────────────────────────────────────────────────────────
    function enter(step) {
        return Promise.resolve(step.closes ? closeLayers() : true).then(function () {
            if (step.gesture === 'point' && step.becomes.length) become(step);
            return until(function () { return shownOf(step.target); }, TARGET_MS);
        }).then(function (target) {
            if (!target) { lacks(step, step.target); return; }
            target.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
        });
    }

    function act(step) {
        var target = shownOf(step.target);
        if (!target) return Promise.resolve();      // déjà dit manquant à l'entrée
        if (step.gesture !== 'point') pulse();
        if (step.gesture === 'choose' || step.gesture === 'type') {
            var before = target.value;
            undo.push(function () { if (target.isConnected) write(target, before, ['input', 'change']); });
        }
        if (step.gesture === 'choose') {
            write(target, step.value, ['input', 'change']);
            if (target.value !== step.value) lacks(step, step.target + ' = ' + step.value);
        } else if (step.gesture === 'click') {
            target.click();
        } else if (step.gesture === 'process') {
            startReplay(step);
        }
        if (step.becomes.length && (step.gesture === 'click' || step.gesture === 'press')) become(step);
        return step.gesture === 'process' ? Promise.resolve() : awaitShown(step);
    }

    function finish(step) {
        if (step.gesture === 'type') {
            var field = shownOf(step.target);
            if (field) write(field, step.value, ['input', 'change']);
        } else {
            become(step);
        }
        return awaitShown(step);
    }

    function awaitShown(step) {
        if (!step.shows) return Promise.resolve();
        return until(function () { return shownOf(step.shows); }, EFFECT_MS).then(function (found) {
            if (!found) lacks(step, step.shows);
        });
    }

    /** Le traitement REJOUÉ : la card prête prend l'allure « en cours », le temps que sa barre se
     *  remplisse ; la vraie card traitée la remplace à la fin. */
    function startReplay(step) {
        var card = doc.querySelector(step.becomes[0]);
        if (!card) return;
        var dot = card.querySelector('.wama-status-dot'), fill = card.querySelector('.wama-progress-fill');
        var label = dot && dot.nextElementSibling;
        var was = [card.dataset.status, dot && dot.dataset.s, label && label.textContent, fill && fill.style.width];
        undo.push(function () {
            card.dataset.status = was[0];
            if (dot) dot.dataset.s = was[1];
            if (label) label.textContent = was[2];
            if (fill) fill.style.width = was[3];
        });
        card.dataset.status = 'RUNNING';
        if (dot) dot.dataset.s = 'RUNNING';
        if (label) label.textContent = 'En cours';
    }

    // ── Avancer avec l'axe ──────────────────────────────────────────────────────────────────────
    /** Joue les instants échus, un par un. L'axe ATTEND la page : il est arrêté tant qu'un geste n'a
     *  pas eu son effet, et repart s'il jouait. */
    function advance() {
        if (busy) return;
        if (next >= events.length || events[next].t > axis.time() + 1e-6) return;
        var event = events[next++];
        busy = true;
        resume = resume || playing();
        axis.pause();
        event.run(event.step).catch(function (error) {
            lacks(event.step, String(error && error.message || error));
        }).then(function () {
            busy = false;
            if (rewound()) { restart(); return; }
            if (next < events.length && events[next].t <= axis.time() + 1e-6) { advance(); return; }
            var goes = resume;
            resume = false;
            if (goes) axis.play();
            settle();
            render();
        });
    }
    var lastState = null;
    function playing() { return !!(lastState && lastState.playing); }
    /** L'axe est-il revenu avant un instant déjà joué ? */
    function rewound() { return next > 0 && events[next - 1].t > axis.time() + 1e-6; }

    /** Revenir en arrière : la page remise au départ, puis rejouée jusqu'où l'axe se trouve. */
    function restart() {
        busy = true;
        resume = resume || playing();
        axis.pause();
        ended = false;
        while (undo.length) {
            try { undo.pop()(); } catch (error) { lacks(steps[0], 'retour au départ : ' + error.message); }
        }
        closeLayers().then(function () {
            var chosen = shownOf('.wama-info-deselect');
            if (chosen) chosen.click();
            stage();
            next = 0;
            busy = false;
            advance();
        });
    }

    function follow(state) {
        lastState = state;
        if (busy) {
            // L'axe est à l'arrêt le temps d'une attente : « lecture / pause » y change ce qui la SUIVRA.
            if (state.playing) { resume = !resume; axis.pause(); }
        } else if (rewound()) {
            restart();
        } else {
            advance();
        }
        settle();
        render();
    }
    /** La fin : le temps au bout ET le dernier instant joué, dans l'ordre où ils arrivent. */
    function settle() {
        if (total && axis.time() >= total - 1e-6 && next >= events.length && !busy) ended = true;
    }
    /** Onglet caché : l'axe compterait ce temps d'un bloc au retour, et des étapes passeraient sans être lues. */
    function pauseWhenHidden() { if (doc.hidden) { resume = false; axis.pause(); } }

    // ── Montrer : le pointeur, le repère, la légende — tout se calcule du temps ─────────────────
    function stepAt(t) {
        for (var i = steps.length - 1; i > 0; i--) if (t >= steps[i].start - 1e-6) return steps[i];
        return steps[0];
    }
    function centreOf(selector) {
        var target = shownOf(selector);
        if (!target) return null;
        var r = target.getBoundingClientRect();
        // Une fenêtre s'est ouverte par-dessus : le repère ne cerne plus ce qu'on ne voit plus.
        var covered = !!doc.querySelector('.modal.show') && !target.closest('.modal');
        return { x: r.left + Math.min(r.width / 2, 240), y: r.top + Math.min(r.height / 2, 60), box: r,
                 covered: covered };
    }
    var from = null, fromStep = -1, at = null;
    function render() {
        if (!ui || !steps.length) return;
        ui.wait.textContent = resume || !busy ? 'La page prépare la suite…' : 'En pause. La page prépare la suite…';
        var t = axis.time(), step = stepAt(t);
        if (fromStep !== step.n) { fromStep = step.n; from = at; }
        if (ui.caption.textContent !== step.caption) {
            ui.caption.textContent = step.caption;
            ui.note.textContent = step.note || '';
            ui.count.textContent = (step.n + 1) + ' / ' + steps.length;
        }
        var goal = centreOf(step.target);
        if (goal) {
            var k = Math.max(0, Math.min(1, (t - step.start) / (step.act - step.start)));
            k = k * k * (3 - 2 * k);
            var origin = from || { x: global.innerWidth / 2, y: global.innerHeight * 0.75 };
            at = { x: origin.x + (goal.x - origin.x) * k, y: origin.y + (goal.y - origin.y) * k };
            ui.pointer.style.transform = 'translate(' + at.x + 'px,' + at.y + 'px)';
            ui.frame.style.cssText = 'left:' + (goal.box.left - 4) + 'px;top:' + (goal.box.top - 4) + 'px;width:' +
                (goal.box.width + 8) + 'px;height:' + (goal.box.height + 8) + 'px';
        }
        ui.pointer.hidden = !at;
        ui.frame.hidden = !goal || goal.covered || t < step.act;
        var share = Math.max(0, Math.min(1, (t - step.act) / (step.done - step.act)));
        if (t < step.act || t >= step.done || busy) return;
        if (step.gesture === 'type') {
            var field = shownOf(step.target), typed = step.value.slice(0, Math.ceil(share * step.value.length));
            if (field && field.value !== typed) write(field, typed, ['input']);
        } else if (step.gesture === 'process') {
            var card = doc.querySelector(step.becomes[0]);
            var fill = card && card.querySelector('.wama-progress-fill');
            if (fill) fill.style.width = Math.round(share * 100) + '%';
        }
    }
    function pulse() {
        if (!ui) return;
        ui.pointer.classList.remove('is-pressed');
        void ui.pointer.offsetWidth;                // relance l'animation d'un appui à l'autre
        ui.pointer.classList.add('is-pressed');
    }

    function leave() { global.location.assign(script.leave); }

    function el(tag, cls, parent) {
        var node = doc.createElement(tag);
        if (cls) node.className = cls;
        if (parent) parent.appendChild(node);
        return node;
    }

    function mount() {
        // Hors de `body` : lui est inerte, le lecteur ne l'est pas.
        var host = el('div', 'wama-demo', doc.documentElement);
        var frame = el('div', 'wama-demo-frame', host);
        var pointer = el('div', 'wama-demo-pointer', host);
        el('i', 'fas fa-arrow-pointer', pointer);
        var bar = el('div', 'wama-demo-bar', host);
        bar.setAttribute('role', 'region');
        bar.setAttribute('aria-label', 'Démonstration : ' + script.title);
        var head = el('div', 'wama-demo-head', bar);
        el('span', 'wama-demo-title', head).textContent = 'Démonstration : ' + script.title;
        var count = el('span', 'wama-demo-count', head);
        var quit = el('button', 'btn btn-sm btn-outline-emphasis wama-demo-leave', head);
        quit.type = 'button';
        quit.title = 'Quitter la démonstration (Échap)';
        quit.innerHTML = '<i class="fas fa-xmark"></i> Quitter';
        quit.addEventListener('click', leave);
        var caption = el('p', 'wama-demo-caption', bar);
        caption.setAttribute('aria-live', 'polite');
        var note = el('p', 'wama-demo-note', bar);
        var wait = el('p', 'wama-demo-note', bar);
        ui = { frame: frame, pointer: pointer, caption: caption, note: note, count: count, wait: wait };
        frame.hidden = pointer.hidden = wait.hidden = true;
        doc.body.inert = true;

        axis = global.WamaAxis.create({ duration: total });
        var keys = axis.keys({});
        global.WamaKeys.register({ owner: 'demo_player', scope: 'layer', open: function () { return true; },
                                   handle: function (e) {
                                       if (e.code === 'Escape') { leave(); return true; }
                                       return steps.length ? keys.handle(e) : false;
                                   } });
        if (!steps.length) {
            caption.textContent = "Cette démonstration n'est pas encore préparée.";
            return;
        }
        // « Pas suivant / précédent » du transport va d'une ÉTAPE à l'autre : elles sont sa grille.
        axis.setBeats(steps.map(function (step) { return { t: step.start, down: true }; }), 'étapes', 'demo_player');
        global.WamaTransport.mount(el('div', '', bar), {
            axis: axis, keys: false,
            options: { strip: true, step: true, position: true, loop: false, metronome: false } });
        stage();
        axis.subscribe(follow);
        doc.addEventListener('visibilitychange', pauseWhenHidden);
        global.addEventListener('resize', render);
        global.addEventListener('scroll', render, true);
        axis.play();
    }

    global.WamaDemo = {
        axis: function () { return axis; },
        leave: leave,
        state: function () {
            var t = axis ? axis.time() : 0;
            return { id: script.id, ready: !!script.ready, steps: steps.length, time: t, duration: total,
                     step: steps.length ? stepAt(t).n + 1 : 0, ended: ended, busy: busy,
                     missing: missing.slice(), blocked: blocked.slice() };
        },
    };
    if (doc.readyState === 'complete') mount(); else global.addEventListener('load', mount);
})(window);
