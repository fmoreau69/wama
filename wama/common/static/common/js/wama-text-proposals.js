/**
 * wama-text-proposals.js — retrouver et appliquer une PROPOSITION dans la valeur éditée d'une page
 * (2026-12-04). Le pur : aucun DOM, aucun réseau.
 *
 * JUMELLE de `wama/common/services/text_proposals.py` (`find`, `locate`, `pending`), tenue égale par
 * `tests_text_proposals` : la page et l'assistant doivent retrouver le MÊME passage. Une proposition
 * (`{id, at, passage, replacement}`) se retrouve par son passage exact, l'occurrence la plus proche
 * de sa place d'origine : le texte bouge sous elle, elle n'a donc pas d'état « acceptée » à tenir —
 * annuler l'acceptation la fait revenir.
 *
 * La valeur est un TEXTE (`at` = place du caractère) ou une suite de SEGMENTS (`at` = secondes).
 */
(function (global) {
    'use strict';

    var WORD = '[\\p{L}\\p{N}_]';
    var patterns = {};

    /** Le motif d'un passage : blancs et apostrophes s'équivalent, un mot ne se trouve pas au milieu
     *  d'un autre. Gardé : la page relit les mêmes passages à chaque modification. */
    function pattern(passage) {
        var key = 'p:' + passage;
        if (key in patterns) return patterns[key];
        var trimmed = String(passage || '').trim();
        var words = trimmed ? trimmed.split(/\s+/) : [];
        if (!words.length) return (patterns[key] = null);
        var body = words.map(function (word) {
            return word.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&').replace(/['’]/g, "['’]");
        }).join('\\s+');
        var starts = new RegExp('^' + WORD, 'u').test(trimmed), ends = new RegExp(WORD + '$', 'u').test(trimmed);
        return (patterns[key] = new RegExp((starts ? '(?<!' + WORD + ')' : '') + body +
                                           (ends ? '(?!' + WORD + ')' : ''), 'gu'));
    }

    /** `[début, fin]` de l'occurrence de `passage` la plus proche de `at`, null sinon. */
    function find(text, passage, at) {
        var re = pattern(passage), best = null, m;
        if (!re) return null;
        re.lastIndex = 0;
        while ((m = re.exec(text || ''))) {
            if (!best || Math.abs(m.index - (at || 0)) < Math.abs(best[0] - (at || 0))) {
                best = [m.index, m.index + m[0].length];
            }
        }
        return best;
    }

    /** `{rank, start, end}` d'un passage — `rank` null dans un texte, le segment sinon. */
    function locate(value, passage, at) {
        var span;
        if (typeof value === 'string') {
            span = find(value, passage, at);
            return span ? { rank: null, start: span[0], end: span[1] } : null;
        }
        var best = null, gap = Infinity;
        (value || []).forEach(function (segment, rank) {
            var away = Math.abs((Number(segment.start_time) || 0) - (at || 0));
            if (away >= gap) return;
            span = find(segment.text || '', passage, 0);
            if (span) { gap = away; best = { rank: rank, start: span[0], end: span[1] }; }
        });
        return best;
    }

    /** La place d'une proposition qui reste À DÉCIDER, null sinon : son passage n'y est plus, ou il n'y
     *  est qu'à l'intérieur de son propre remplacement (un ajout accepté garde le passage auquel il
     *  s'accroche). */
    function pending(value, p) {
        var place = locate(value, p.passage, p.at), there = p.replacement || '';
        if (!place || there.indexOf(p.passage) < 0) return place;
        var done = locate(value, there, p.at);
        return done && done.rank === place.rank && done.start <= place.start && place.end <= done.end
            ? null : place;
    }

    /** La valeur avec les propositions `list` appliquées, de la fin vers le début (une place ne bouge
     *  pas sous la suivante) ; `{value, done}` — `done` : celles qui l'ont été. Modifie des COPIES. */
    function apply(value, list) {
        var done = [];
        var next = typeof value === 'string' ? value : (value || []).slice();
        list.filter(function (p) { return p.replacement; })
            .sort(function (a, b) { return b.at - a.at || (b.id || 0) - (a.id || 0); })
            .forEach(function (p) {
                var place = pending(next, p);
                if (!place) return;
                if (place.rank == null) {
                    next = next.slice(0, place.start) + p.replacement + next.slice(place.end);
                } else {
                    var segment = next[place.rank], text = segment.text || '';
                    next[place.rank] = Object.assign({}, segment, {
                        text: text.slice(0, place.start) + p.replacement + text.slice(place.end), reviewed: true });
                }
                done.push(p);
            });
        return { value: next, done: done };
    }

    /** Ce qui change entre un passage et son remplacement, sans ce qu'ils ont en commun aux deux bouts :
     *  `{before, gone, added, after}` — mots entiers, pour un affichage qui montre la différence. */
    function difference(passage, replacement) {
        var a = String(passage || '').match(/\s+|\S+/g) || [], b = String(replacement || '').match(/\s+|\S+/g) || [];
        var head = 0, tail = 0;
        while (head < a.length && head < b.length && a[head] === b[head]) head++;
        while (tail < a.length - head && tail < b.length - head &&
               a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail++;
        return { before: a.slice(0, head).join(''), gone: a.slice(head, a.length - tail).join(''),
                 added: b.slice(head, b.length - tail).join(''), after: a.slice(a.length - tail).join('') };
    }

    /** Ce que « Tout accepter » prend dans `list` : ce qui remplace, sauf ce qui se décide une à une
     *  (`one_by_one`, dit par le serveur : les mots d'une version que le vote a écartés). */
    function whole(list) {
        return list.filter(function (p) { return p.replacement && !p.one_by_one; });
    }

    /** Les TYPES reconnus parmi celles qui remplacent, `[{key, label, list}]` : les petits écarts d'abord,
     *  puis un type par producteur (`source`, `source_label`), dans l'ordre du texte. */
    function kinds(list) {
        var found = {}, order = [];
        list.filter(function (p) { return p.replacement; }).forEach(function (p) {
            var key = p.minor ? 'minor' : p.source;
            if (!found[key]) {
                found[key] = { key: key, label: p.minor ? 'Petits écarts' : p.source_label, list: [] };
                order[p.minor ? 'unshift' : 'push'](found[key]);
            }
            found[key].list.push(p);
        });
        return order;
    }

    global.WamaTextProposals = { find: find, locate: locate, pending: pending, apply: apply,
                                 difference: difference, whole: whole, kinds: kinds };
})(window);
