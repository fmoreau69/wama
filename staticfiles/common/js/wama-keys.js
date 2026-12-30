/**
 * wama-keys.js — LE CLAVIER DES BRIQUES : une touche, UN propriétaire (2026-10-29, étape 2 du
 * chantier des raccourcis, `WAMA_VOLETS §3-ter` ; règle décidée par Fabien le même jour).
 *
 * Avant lui, chaque module écoutait le document de son côté et « tout le monde réagissait » — le
 * modèle de BIND que `WAMA_DATA_WORLD §4.4` écarte. Mesuré au navigateur le 29/10 : ↓ dans le
 * panneau des notifications déplaçait aussi la card choisie, Échap qui le fermait désélectionnait
 * la card et vidait la sélection multiple, et Échap qui fermait une modale vidait cette sélection.
 *
 * Une frappe, dans cet ordre — la première étape qui la prend l'arrête :
 *   −1. dans un MENU de l'en-tête inscrit par `ahead` (ses sous-menus, sa recherche), le menu :
 *      Bootstrap capte sur le document le clavier de ses menus, il faut passer avant lui ;
 *   0. déjà PRISE (`defaultPrevented`) plus près du focus — un champ, un panneau qui écoute sur
 *      son propre élément (les notifications), une note gravée de la partition (le clavier
 *      d'abcjs) ;
 *   1. une COUCHE ouverte au moment de la frappe — une modale, un panneau en dialogue — garde le
 *      clavier : rien n'est distribué, SAUF au clavier propre d'une couche inscrite (`scope:
 *      'layer'`, avec `open()` qui dit si elle est ouverte — la visionneuse). Une couche inscrite
 *      ouverte compte comme couche même hors d'une modale. Relevé en CAPTURE : Bootstrap ferme une
 *      modale sur Échap avant que la frappe ne remonte jusqu'ici. Une couche NON BLOQUANTE
 *      (`modal: false` — un encart, pas un dialogue) passe d'abord et laisse le reste à la page ;
 *   2. pendant une SAISIE, seules les touches qu'un inscrit déclare `typing` (Ctrl+Espace) — une
 *      liste de noms, ou une fonction de la frappe pour une touche qui se lit au CARACTÈRE produit
 *      (Ctrl+Z : `KeyW` en AZERTY, l'historique lit `e.key`) ;
 *      un CONTRÔLE garde les siennes : atteint au clavier, Espace et Entrée ; une liste, un curseur
 *      leurs flèches et Début/Fin ; cliqué à la souris, rien d'autre (règle de l'étape 0) ;
 *   3. la brique qui A LA MAIN (`scope: 'brick'` — son `root` contient le focus, ou le dernier
 *      clic quand rien n'a le focus) — de deux briques imbriquées, l'INTÉRIEURE d'abord ;
 *   4. les briques PRIORITAIRES (`scope: 'page'` — le transport, la sélection de la file), dans
 *      l'ordre d'inscription.
 * Le premier `handle(e)` qui rend vrai PREND la touche (`preventDefault`), personne d'autre.
 * Un inscrit `observe: true` ne la prend jamais : il SUIT ce qui s'est passé (`handle(e, owner)`,
 * appelé après) — la pile de la file suit la sélection, la sélection multiple se relâche avec
 * l'abandon de l'inspecteur ; il n'est appelé que si la frappe a franchi les étapes 0 à 2.
 *
 *   var off = WamaKeys.register({owner: 'media_transport', scope: 'page', typing: ['Ctrl+Space'],
 *                                handle: function (e) { … return true si prise ; }});
 */
(function (global) {
    'use strict';

    var TEXT_ENTRY = 'textarea, input:not([type="button"]):not([type="submit"]):not([type="reset"])' +
                     ':not([type="checkbox"]):not([type="radio"]):not([type="range"])';
    var CONTROL = 'button, select, summary, a[href], [role="button"], input[type="button"], ' +
                  'input[type="submit"], input[type="reset"], input[type="checkbox"], ' +
                  'input[type="radio"], input[type="range"]';
    /** Ces contrôles se servent eux-mêmes des flèches et de Début/Fin. */
    var OWN_ARROWS = 'select, input[type="range"], input[type="radio"]';
    var SCOPE_RANK = { layer: -1, brick: 0, page: 1 };

    var entries = [];
    var pointerFocus = null, lastPointer = null, captured = null;
    var doc = global.document;

    function typing(t) {
        return !!(t && (t.isContentEditable || (t.matches && t.matches(TEXT_ENTRY))));
    }
    function inLayer(t) {
        return !!((doc.querySelector && doc.querySelector('.modal.show'))
                  || (t && t.closest && t.closest('[role="dialog"]')));
    }
    /** `Ctrl+Shift+KeyZ` — le nom que déclarent les briques (`surfaces.Shortcut`). */
    function combo(e) {
        return (e.ctrlKey || e.metaKey ? 'Ctrl+' : '') + (e.altKey ? 'Alt+' : '') +
               (e.shiftKey ? 'Shift+' : '') + e.code;
    }
    /** Le contrôle qui a le focus garde-t-il cette touche ? */
    function controlKeeps(t, e) {
        if (!t || !t.matches || !t.matches(CONTROL)) return false;
        if (/^(Arrow|Home$|End$)/.test(e.code) && t.matches(OWN_ARROWS)) return true;
        return (e.code === 'Space' || e.code === 'Enter') && t !== pointerFocus;
    }
    function handElement() {
        var a = doc.activeElement;
        return (a && a !== doc.body && a !== doc.documentElement) ? a : lastPointer;
    }
    /** Deux briques qui ont la main sont IMBRIQUÉES (leurs racines contiennent le même élément) :
     *  la plus proche du focus passe d'abord, comme une touche prise plus près (étape 0) — ce
     *  qu'elle ne prend pas va ensuite à celle qui la contient (2026-12-07 : la zone temporelle
     *  montée DANS l'aperçu, dont le magnéto a la main aussi ; l'ordre d'inscription décidait).
     *  Négatif si `a` passe avant `b`, 0 hors des briques ou à racines égales. */
    function nearer(a, b) {
        if (a.scope !== 'brick' || b.scope !== 'brick') return 0;
        var ra = rootOf(a), rb = rootOf(b);
        if (!ra || !rb || ra === rb) return 0;
        if (rb.contains(ra)) return -1;
        if (ra.contains(rb)) return 1;
        return 0;
    }
    function rootOf(entry) {
        return typeof entry.root === 'function' ? entry.root() : entry.root;
    }

    /** Une couche INSCRITE (`scope: 'layer'`) est-elle ouverte ? */
    function layerOpen(entry) {
        if (entry.scope !== 'layer') return false;
        try { return !!(entry.open && entry.open()); }
        catch (err) { console.error('[keys]', entry.owner, err); return false; }
    }

    function dispatch(e) {
        var layer = captured && captured.event === e ? captured.layer : inLayer(e.target);
        captured = null;
        if (e.defaultPrevented) return;
        var layers = entries.filter(layerOpen);      // ouvertes : elles passent d'abord
        if (layer && !layers.length) return;
        // Une couche NON BLOQUANTE (`modal: false`, 2026-12-12 — l'encart « lecture seule » d'une
        // card reçue) passe d'abord, et laisse le reste à la page : ouverte seule, hors d'une
        // modale, elle ne retient aucune touche qu'elle ne prend pas. Une couche bloquante ouverte,
        // ou une modale, garde tout (elles seules reçoivent la frappe).
        var keeping = layer || layers.some(function (x) { return x.modal !== false; });
        var t = e.target, isTyping = typing(t), name = combo(e);
        if (!isTyping && controlKeeps(t, e)) return;
        var hand = handElement();
        function eligible(entry) {
            if (keeping ? layers.indexOf(entry) < 0
                        : entry.scope === 'layer' && layers.indexOf(entry) < 0) return false;
            var allowed = typeof entry.typing === 'function' ? entry.typing(e)
                : (entry.typing || []).indexOf(name) >= 0;
            if (isTyping && !allowed) return false;
            if (entry.scope !== 'brick') return true;
            var root = rootOf(entry);
            return !!(root && hand && root.contains(hand));
        }
        var live = entries.filter(eligible);
        var claimers = live.filter(function (x) { return !x.observe; }).map(function (x, i) { return [x, i]; })
            .sort(function (a, b) {
                return (SCOPE_RANK[a[0].scope] - SCOPE_RANK[b[0].scope]) || nearer(a[0], b[0]) || (a[1] - b[1]);
            });
        var owner = null;
        for (var i = 0; i < claimers.length && !owner; i++) {
            try { if (claimers[i][0].handle(e)) owner = claimers[i][0]; }
            catch (err) { console.error('[keys]', claimers[i][0].owner, err); }
        }
        if (owner) { e.preventDefault(); taken[e.code] = owner; }
        live.forEach(function (x) {
            if (!x.observe) return;
            try { x.handle(e, owner ? owner.owner : null); }
            catch (err) { console.error('[keys]', x.owner, err); }
        });
    }

    /** Le RELÂCHÉ d'une touche (2026-11-12) va à celui qui a PRIS son appui (`up(e)` de son
     *  inscription), et à personne d'autre — un mode tenu tant qu'une touche est enfoncée (le
     *  Touch de l'écriture à la lecture), Espace relâché sur un bouton cliqué (le transport). Une
     *  frappe que nul n'a prise n'a pas de relâché. */
    var taken = {};
    function released(e) {
        var owner = taken[e.code];
        if (!owner) return;
        delete taken[e.code];
        if (entries.indexOf(owner) < 0 || typeof owner.up !== 'function') return;
        try { owner.up(e); } catch (err) { console.error('[keys]', owner.owner, err); }
    }

    /** LE REPÈRE DE LA MAIN (2026-12-08, décision de Fabien : la cascade de proche en proche, et
     *  « voir » qui a la main plutôt qu'une main qui expire) : la racine de chaque brique qui A LA
     *  MAIN porte `data-wama-keys-hand` — de dix aperçus, celui qu'on vient de toucher, à qui vont
     *  J/K/L ; la feuille commune ne souligne que la plus proche (`app_modern.css`). Recalculé
     *  quand la main bouge (clic, focus) et quand une brique s'inscrit ou part. */
    var HAND_ATTR = 'data-wama-keys-hand', marked = [], markPending = false;
    function markHand() {
        markPending = false;
        var hand = handElement(), roots = [];
        entries.forEach(function (x) {
            if (x.scope !== 'brick' || x.observe) return;
            var root = rootOf(x);
            if (root && hand && root.contains && root.contains(hand) && roots.indexOf(root) < 0) roots.push(root);
        });
        marked.forEach(function (r) { if (roots.indexOf(r) < 0 && r.removeAttribute) r.removeAttribute(HAND_ATTR); });
        roots.forEach(function (r) { if (r.setAttribute) r.setAttribute(HAND_ATTR, ''); });
        marked = roots;
    }
    /** Après que le clic a posé le focus : la main se lit comme à la frappe (`handElement`). */
    function remarkHand() {
        if (markPending) return;
        if (typeof global.setTimeout !== 'function') { markHand(); return; }
        markPending = true;
        global.setTimeout(markHand, 0);
    }

    /** EN AVANCE sur Bootstrap (2026-12-30) : `handle(e)` reçoit la frappe quand le focus est DANS `root`, et rend
     *  vrai s'il l'a prise — Bootstrap ni personne d'autre ne la voit alors. Bootstrap écoute en CAPTURE sur le
     *  document le clavier de tout `.dropdown-menu` : écouter sur l'élément, « plus près du focus », vient après lui
     *  (mesuré le 2026-09-14). UNE écoute pour toute la page, au lieu d'une par menu. Rend la désinscription. */
    var menus = [];
    function ahead(root, handle) {
        var entry = { root: root, handle: handle };
        menus.push(entry);
        return function () {
            var at = menus.indexOf(entry);
            if (at >= 0) menus.splice(at, 1);
        };
    }
    function dispatchAhead(e) {
        for (var i = 0; i < menus.length; i++) {
            if (!menus[i].root.contains(e.target)) continue;
            var took = false;
            try { took = menus[i].handle(e); }
            catch (err) { console.error('[keys]', err); }
            if (!took) continue;
            e.preventDefault();
            e.stopPropagation();
            return;
        }
    }
    if (global.addEventListener) global.addEventListener('keydown', dispatchAhead, true);

    if (doc && doc.addEventListener) {
        doc.addEventListener('keyup', released);
        doc.addEventListener('pointerdown', function (e) {
            lastPointer = e.target || null;
            pointerFocus = e.target && e.target.closest ? e.target.closest(CONTROL) : null;
            remarkHand();
        }, true);
        doc.addEventListener('focusin', function (e) {
            if (e.target !== pointerFocus) pointerFocus = null;     // venu au clavier ou par script
            remarkHand();
        }, true);
        doc.addEventListener('focusout', function (e) {
            if (e.target === pointerFocus) pointerFocus = null;     // quitté : y revenir n'est plus un clic
            remarkHand();
        }, true);
        doc.addEventListener('keydown', function (e) { captured = { event: e, layer: inLayer(e.target) }; }, true);
        doc.addEventListener('keydown', dispatch);
    }

    // ── TOUCHE → ACTION (2026-11-12, `WAMA_VOLETS §3-ter` « raccourcis surchargeables ») ────────
    // Une brique ne teste plus une touche : elle demande l'ACTION d'une frappe, d'après SA table
    // (`{touche: action}`, ses défauts — les mêmes que sa déclaration au registre, tenus égaux par
    // `BrickShortcutsTest`). Une SURCHARGE (`remap` — le préréglage d'une application, le réglage
    // d'un utilisateur, quand la page les servira) redonne ses touches à une action, par son
    // nom ; les autres actions gardent les leurs. Une touche se dit par sa
    // POSITION (`KeyJ`, `Shift+ArrowLeft` — `combo`) ou par le CARACTÈRE qu'elle produit (`,`,
    // `?` — la disposition du clavier décide alors où elle est, Maj comprise).
    var overrides = {}, resolvedTables = [];

    /** Le caractère produit, avec Ctrl / Alt : `,`, `Ctrl+a` ; null pour une touche nommée. Une
     *  lettre se dit en minuscule : Maj et le verrouillage des majuscules ne la changent pas. */
    function charCombo(e) {
        var k = e.key;
        if (typeof k !== 'string' || k.length !== 1 || k === ' ') return null;
        return (e.ctrlKey || e.metaKey ? 'Ctrl+' : '') + (e.altKey ? 'Alt+' : '') + k.toLowerCase();
    }
    /** Le NOM à donner à une frappe qu'on ENREGISTRE comme touche (le réglage d'un compte,
     *  `wama-key-settings.js`), tel que le registre l'écrirait : le caractère produit quand ce
     *  n'est ni une lettre ni un chiffre (`,`, `?`), sinon la position (`KeyJ`,
     *  `Shift+ArrowLeft`) ; null pour un modificateur seul. L'inverse de `action`, ici pour que
     *  les deux lectures d'une frappe restent ensemble. */
    function nameOf(e) {
        if (['Shift', 'Control', 'Alt', 'Meta', 'AltGraph'].indexOf(e.key) >= 0) return null;
        var k = e.key;
        if (typeof k === 'string' && k.length === 1 && k !== ' ' && !/[a-z0-9]/i.test(k)) return charCombo(e);
        return combo(e);
    }
    /** La table d'un propriétaire, ses surcharges appliquées : `{touche: action}`. */
    function tableOf(owner, defaults) {
        for (var i = 0; i < resolvedTables.length; i++) {
            if (resolvedTables[i].owner === owner && resolvedTables[i].defaults === defaults) return resolvedTables[i].table;
        }
        var table = resolve(defaults, overrides[owner]);
        resolvedTables.push({ owner: owner, defaults: defaults, table: table });
        return table;
    }
    /** LA règle d'une surcharge (`{action: [touches]}`) sur une table `{touche: action}` : une
     *  action surchargée prend ses touches de la surcharge (aucune : elle se tait), une touche
     *  donnée quitte l'action qui l'avait — celle de `surfaces.resolve_shortcuts`, côté serveur. */
    function resolve(defaults, over) {
        var table = {};
        over = over || {};
        Object.keys(defaults || {}).forEach(function (key) {
            if (!Object.prototype.hasOwnProperty.call(over, defaults[key])) table[key] = defaults[key];
        });
        Object.keys(over).forEach(function (name) {
            (over[name] || []).forEach(function (key) { table[key] = name; });
        });
        return table;
    }
    /** L'action de la frappe `e` pour `owner`, d'après ses défauts et ses surcharges ; null.
     *  MAJ ne retire pas une touche que la table ne distingue pas (Maj+J recule, Maj+C prend
     *  l'outil, Alt+Maj+L suit la lecture, comme chaque brique le faisait) ; une table qui nomme
     *  `Shift+…` l'emporte. Ctrl et Alt, eux, font toujours une autre touche. */
    function action(e, owner, defaults) {
        var table = tableOf(owner, defaults);
        var mods = (e.ctrlKey || e.metaKey ? 'Ctrl+' : '') + (e.altKey ? 'Alt+' : '');
        var shift = e.shiftKey ? 'Shift+' : '';
        // Une touche NOMMÉE se lit aussi à ce qu'elle PRODUIT (`e.key`) : l'Entrée et les flèches
        // du pavé numérique ont une autre place (`NumpadEnter`, `Numpad4`) et le même nom — les
        // briques qui lisaient `e.key` les prenaient.
        var named = typeof e.key === 'string' && e.key.length > 1 ? e.key : null;
        var byChar = charCombo(e);
        // Une lettre dite par son CARACTÈRE peut nommer Maj elle aussi (`Ctrl+Shift+z`, rétablir).
        var shifted = byChar && e.shiftKey ? mods + shift + e.key.toLowerCase() : null;
        var found = table[combo(e)] || (named && table[mods + shift + named])
            || (shifted && table[shifted]) || (byChar && table[byChar]) || null;
        if (found || !e.shiftKey) return found;
        return table[mods + e.code] || (named && table[mods + named]) || null;
    }
    /** Surcharge les touches de `owner` : `{action: [touches]}` (une liste vide la tait). */
    function remap(owner, table) {
        if (table) overrides[owner] = table; else delete overrides[owner];
        resolvedTables = [];
    }

    /** Inscrit un propriétaire de touches ; rend la fonction qui le désinscrit. */
    function register(entry) {
        entry = Object.assign({ scope: 'page' }, entry);
        entries.push(entry);
        if (entry.scope === 'brick') remarkHand();
        return function () {
            var at = entries.indexOf(entry);
            if (at >= 0) entries.splice(at, 1);
            if (entry.scope === 'brick') remarkHand();
        };
    }

    global.WamaKeys = {
        register: register,
        ahead: ahead,
        typing: typing,
        combo: combo,
        action: action,
        remap: remap,
        resolve: resolve,
        nameOf: nameOf,
        /** La frappe RESTE-t-elle à l'élément `t` qui a le focus (une saisie, ou un contrôle qui se
         *  sert de cette touche) ? La règle des étapes 0 et 1, lue par qui relaie le clavier d'une
         *  autre fenêtre vers la page (`WamaLayout.popup`). */
        focusKeeps: function (t, e) { return typing(t) || controlKeeps(t, e); },
        /** Le contrôle `t` a-t-il été CLIQUÉ (et non atteint au clavier) ? */
        clicked: function (t) { return !!t && t === pointerFocus; },
    };
})(window);
