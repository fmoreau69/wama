/**
 * WAMA — LE moteur de recherche des listes, côté navigateur (`WamaSearch`).
 *
 * Demande de Fabien (2026-12-29) : *« un seul moteur de recherche commun partout dans wama qui s'adapte au
 * contenu de la brique UI qui porte la recherche »*, branché sur le service de traduction. Avant lui, la barre
 * commune, les modèles, les fonctions, l'explorateur et les listes de choix comparaient chacun à leur façon, et
 * aucun ne traduisait.
 *
 * CE QU'IL DÉCIDE — la règle du serveur, mot pour mot (`common/utils/search_terms.py`, jumeau gardé par
 * `tests_search_engine`) : ce qui est TAPÉ répond par morceaux (chaque mot est quelque part dans le texte, sans
 * casse ni accents, dans n'importe quel ordre) ; ce qui en est TRADUIT répond par mots ENTIERS, au pluriel près.
 *
 * CE QU'IL NE FAIT PAS — montrer, masquer, charger : c'est la brique qui porte la recherche. Elle tient une
 * `session` :
 *     var asked = WamaSearch.session({ onTerms: redraw });   // redessiner quand la traduction arrive
 *     asked.set(field.value);                                // à chaque frappe
 *     if (asked.answers(text)) …                             // pour chaque élément (vrai si rien n'est cherché)
 *     asked.said()                                           // « aussi : tree », à montrer près du champ
 * La réponse aux mots tapés est immédiate ; la traduction S'AJOUTE à la fin de la frappe, elle ne retire rien.
 * `translate: false` : une liste de personnes ne part pas à la traduction.
 */
(function (global) {
    'use strict';

    var TERMS_URL = '/common/api/search-terms/';
    var ASK_AFTER_MS = 600;            // la fin de la frappe : une traduction coûte un appel à un modèle
    var MIN_CHARS = 3;
    var KEPT = 'wama.search.terms', KEPT_MAX = 200;

    /** Un texte COMPARABLE à ce qu'on tape, sans casse ni accents (`text_fold.fold`). */
    function fold(text) {
        return String(text == null ? '' : text).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
    }
    function words(text) { return fold(text).match(/\p{L}+|\p{Nd}+/gu) || []; }

    /** `text` répond-il à ce qui est TAPÉ ? Chaque mot y est, n'importe où. Faux pour une requête vide. */
    function answers(text, query) {
        var folded = fold(text), asked = fold(query).split(/\s+/).filter(Boolean);
        return !!asked.length && asked.every(function (word) { return folded.indexOf(word) !== -1; });
    }

    function sameWord(a, b) {
        var small = a.length <= b.length ? a : b, large = small === a ? b : a;
        return large === small || large === small + 's' || large === small + 'es' || large === small + 'x';
    }
    /** `text` dit-il ce qui a été TRADUIT ? Chaque mot y est un mot entier, au pluriel près. */
    function says(text, translated) {
        var said = words(text), asked = words(translated);
        return !!asked.length && asked.every(function (word) {
            return said.some(function (held) { return sameWord(word, held); });
        });
    }
    /** LA règle : la requête tapée, ou l'une de ses traductions. */
    function matches(text, query, also) {
        return answers(text, query) || (also || []).some(function (other) { return says(text, other); });
    }

    /** À quel point `name` désigne ce qui est demandé : 0 le nom même, 1 son début, 2 le début d'un de ses mots,
     *  3 un morceau, 4 ses mots dans un autre ordre, 5 une traduction, null rien. */
    function rank(name, query, also) {
        var folded = fold(name), asked = fold(query), at = asked ? folded.indexOf(asked) : -1;
        if (at >= 0) {
            return folded === asked ? 0 : at === 0 ? 1 : (' ' + folded).indexOf(' ' + asked) >= 0 ? 2 : 3;
        }
        if (answers(name, query)) { return 4; }
        return (also || []).some(function (other) { return says(name, other); }) ? 5 : null;
    }

    // ── Les traductions ──────────────────────────────────────────────────────────────────────────
    // Gardées le temps de l'onglet : revenir sur un mot, ou changer de page d'une liste, ne redemande rien.
    // Sans prototype : « constructor » est un mot qu'on cherche, pas une propriété héritée.
    var known = Object.create(null);
    try { Object.assign(known, JSON.parse(global.sessionStorage.getItem(KEPT))); } catch (e) { /* onglet privé */ }
    function remember(query, also) {
        known[fold(query)] = also;
        var keys = Object.keys(known);
        if (keys.length > KEPT_MAX) { delete known[keys[0]]; }
        try { global.sessionStorage.setItem(KEPT, JSON.stringify(known)); } catch (e) { /* idem */ }
    }

    var asking = Object.create(null);
    /** Ce que la recherche cherche EN PLUS de `query` — promesse d'une liste, vide si rien ne s'ajoute. */
    function terms(query) {
        var key = fold(query), app = global.WamaApp;
        if (known[key]) { return Promise.resolve(known[key]); }
        if (key.length < MIN_CHARS || !app || !app.csrfFetch) { return Promise.resolve([]); }
        if (!asking[key]) {
            asking[key] = app.csrfFetch(TERMS_URL, app.csrfToken ? app.csrfToken() : '', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ q: String(query).trim() }),
            }).then(function (r) { return r.ok ? r.json() : null; }).then(function (said) {
                delete asking[key];
                if (!said || said.unanswered) { return []; }          // échec : rien n'est retenu, la prochaine recherche redemande
                remember(query, said.also || []);
                return said.also || [];
            }).catch(function () { delete asking[key]; return []; });
        }
        return asking[key];
    }

    /** Une recherche en cours : ce qui est tapé, ses traductions, et la réponse d'un élément. */
    function session(options) {
        var opts = options || {}, timer = null;
        var self = {
            q: '', also: [],
            /** Pose la requête. Rend `true` si elle a changé. */
            set: function (query) {
                var q = String(query == null ? '' : query).trim();
                if (fold(q) === fold(self.q)) { self.q = q; return false; }      // même mot : la graphie du moment
                self.q = q;
                self.also = (opts.translate !== false && known[fold(q)]) || [];
                clearTimeout(timer);
                if (opts.translate === false || known[fold(q)] || fold(q).length < MIN_CHARS) { return true; }
                timer = setTimeout(function () {
                    if (opts.wanted && !opts.wanted()) { return; }
                    terms(q).then(function (also) {
                        if (fold(q) !== fold(self.q) || !also.length) { return; }     // une frappe plus récente l'emporte
                        self.also = also;
                        if (opts.onTerms) { opts.onTerms(also); }
                    });
                }, ASK_AFTER_MS);
                return true;
            },
            answers: function (text) { return !self.q || matches(text, self.q, self.also); },
            rank: function (name) { return rank(name, self.q, self.also); },
            said: function () { return saidAlso(self.also); },
        };
        return self;
    }

    /** Une traduction ne se fait jamais en silence : le mot à montrer près du champ, '' s'il n'y en a pas. */
    function saidAlso(also) { return also && also.length ? 'aussi : ' + also.join(', ') : ''; }

    global.WamaSearch = {
        fold: fold, answers: answers, says: says, matches: matches, rank: rank,
        terms: terms, remember: remember, session: session, saidAlso: saidAlso,
    };
})(window);
