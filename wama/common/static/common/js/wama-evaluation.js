/**
 * WAMA — onglet « Évaluation » : la mesure d'un résultat contre sa RÉFÉRENCE, et celles de ses
 * sorties SANS référence (`item.checks`, 2026-10-22 — la part de la parole transcrite).
 *
 * Rendu COMMUN (2026-09-23) de ce que rend l'endpoint commun
 * `/common/api/result-reference/<surface>/element/<pk>/` (`result_evaluation.item_evaluation`).
 * Il ne connaît aucune app : une surface qui DÉCLARE son évaluation (`register_evaluation`) a sa
 * face « Évaluation » dans la visionneuse commune, APRÈS la Sortie (`preview_utils._evaluation_face`,
 * dessinée par `renderItem` — 2026-10-13, elle était un onglet de la modale du transcriber).
 * `fill(surface, pk, container, tabButton)` reste pour un conteneur à remplir soi-même.
 *
 * Ce qui est montré, et pourquoi : le TAUX ne suffit pas à juger une mesure. On montre aussi
 * ses comptes (faux négatifs, faux positifs, confusions, longueurs) et ce que la lecture de la
 * référence a ÉCARTÉ (titres, en-têtes d'export) — sans quoi un taux surprenant ne s'explique
 * pas. Le geste pour poser ou retirer la référence est dans le menu de la card (« … »).
 */
(function (global) {
    'use strict';

    function escape(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    /** Même écriture que la ligne de lot rendue par le serveur (`floatformat:1`, locale du site) :
     *  la langue et le format d'affichage sont une décision ouverte (ROADMAP §10.A) — on ne la
     *  tranche pas ici en codant une virgule d'un côté seulement. */
    function percent(value) {
        if (value == null) return '—';
        return (value * 100).toFixed(1) + ' %';
    }

    var READING_LABELS = {
        format: 'Format lu',
        turns: 'Tours de parole lus',
        timed: 'Horodatée',
        windows: 'Extraits (fenêtres de temps)',
        outside_speech: 'Lignes écartées (hors parole)',
    };

    function readingRows(reading) {
        return Object.keys(READING_LABELS).filter(function (k) { return k in (reading || {}); })
            .map(function (k) {
                var v = reading[k];
                if (typeof v === 'boolean') v = v ? 'oui' : 'non';
                return '<dt>' + READING_LABELS[k] + '</dt><dd>' + escape(v) + '</dd>';
            }).join('');
    }

    /** Les mesures SANS référence des sorties de l'élément (`item.checks`, `ProcessSpec.checks` —
     *  2026-10-22) : une ligne par mesure, son process, son taux, son message ; une mesure
     *  insuffisante (`short`) en avertissement. '' sans mesure. */
    function checksHtml(checks) {
        if (!checks || !checks.length) return '';
        return '<ul class="list-unstyled wama-evaluation-checks mb-3">' + checks.map(function (c) {
            var icon = c.short ? 'fa-triangle-exclamation text-warning' : 'fa-circle-check text-success';
            return '<li><i class="fas ' + icon + '"></i> <strong>' + escape(c.process_label) + '</strong> — '
                + escape(c.label) + ' : ' + percent(c.value) + ' <span class="text-body-secondary">('
                + escape(c.message) + ')</span></li>';
        }).join('') + '</ul>';
    }

    /** Les erreurs dans les termes COMMUNS à toute mesure contre une référence (`catalog/outcomes`,
     *  2026-12-28) : un oubli, un ajout, un remplacement — d'un mot, d'une seconde de parole, d'un objet. */
    var ERRORS = [['false_negative', 'Faux négatifs', 'attendus par la référence, absents du résultat'],
                  ['false_positive', 'Faux positifs', 'présents dans le résultat, absents de la référence'],
                  ['confusion', 'Confusions', 'attendus, mais rendus autrement (un mot pour un autre)']];

    function errorHeads() {
        return ERRORS.map(function (e) { return '<th title="' + e[2] + '">' + e[1] + '</th>'; }).join('');
    }

    /** Les cellules d'erreurs d'UNE mesure : ses comptes, et au survol ce qu'ils sont dans ses mots. */
    function errorCells(m) {
        var counts = m.outcomes;
        return ERRORS.map(function (e) {
            var word = (m.words || {})[e[0]] || '';
            return '<td data-outcome="' + e[0] + '"' + (word ? ' title="' + escape(word) + '"' : '') + '>'
                + (counts ? escape(counts[e[0]]) + escape(counts.symbol) : '') + '</td>';
        }).join('');
    }

    /** Les taux d'erreur par mot d'une parole transcrite (`item.front`), dans l'ordre de lecture du serveur :
     *  « parole claire » d'abord (2026-12-30), puis celui que demande le réglage « Fidélité » de la card.
     *  Au survol, ce que chacun compte. '' quand la mesure n'en a qu'un. */
    function frontHtml(front) {
        if (!front || !front.length) return '';
        return '<p class="text-body-emphasis mb-2 wama-evaluation-front">Erreurs par mot — ' + front.map(function (r, i) {
            return '<span data-fidelity="' + escape(r.fidelity) + '"' + (r.hint ? ' title="' + escape(r.hint) + '"' : '') + '>'
                + escape(r.label) + ' : '
                + (i ? percent(r.value) : '<strong class="wama-evaluation-rate">' + percent(r.value) + '</strong>') + '</span>';
        }).join(' · ') + '</p>';
    }

    /** Les erreurs d'une nature que compte un taux dérivé, ou null s'il ne la compte pas. */
    function countedIn(nature, rate) {
        if ((nature.counted_in || []).indexOf(rate.key) < 0) return null;
        return nature.errors - (rate.single_voice ? nature.overlapped || 0 : 0);
    }

    /** De quoi sont faites les erreurs par mot d'une transcription (`item.natures`,
     *  `error_nature.error_natures`, 2026-12-28) : une ligne par nature, de la plus bénigne à la plus
     *  grave, avec son taux — ses erreurs rapportées aux mots de la référence, donc une colonne qui
     *  s'additionne jusqu'au verbatim — et ce que chaque autre taux en compte (`rates`, 2026-12-30), son
     *  résultat en dernière ligne. '' quand la mesure n'en porte pas. */
    function naturesHtml(found, rates) {
        if (!found || !(found.natures || []).length) return '';
        var derived = (rates || []).filter(function (r) { return found[r.key] && found.natures[0].counted_in; });
        var sum = function (field) { return found.natures.reduce(function (all, n) { return all + n[field]; }, 0); };
        var total = sum('errors'), words = found.reference_length;
        return '<table class="wama-evaluation-metrics wama-evaluation-natures"><thead><tr>'
            + '<th>De quoi sont faites les erreurs par mot</th><th>Erreurs</th>'
            + '<th title="ses erreurs rapportées aux mots de la référence">Taux</th>' + errorHeads()
            + derived.map(function (r) {
                return '<th data-rate="' + escape(r.key) + '" title="' + escape(r.hint) + '">Comptées en ' + escape(r.short) + '</th>';
            }).join('')
            + '</tr></thead><tbody>' + found.natures.map(function (n) {
                return '<tr data-nature="' + escape(n.key) + '"><td>' + escape(n.label) + '</td><td>' + escape(n.errors)
                    + '</td><td title="' + (total ? percent(n.errors / total) + ' des erreurs' : '') + '">'
                    + percent(words ? n.errors / words : null) + '</td><td>' + escape(n.deletions)
                    + '</td><td>' + escape(n.insertions) + '</td><td>' + escape(n.substitutions) + '</td>'
                    + derived.map(function (r) {
                        var counted = countedIn(n, r);
                        return '<td data-rate="' + escape(r.key) + '">' + (counted == null ? '—' : escape(counted)) + '</td>';
                    }).join('') + '</tr>';
            }).join('') + '</tbody><tfoot><tr><th>Taux d’erreur par mot</th><td>' + escape(total) + '</td><td>'
            + percent(words ? total / words : null) + '</td><td>' + escape(sum('deletions')) + '</td><td>'
            + escape(sum('insertions')) + '</td><td>' + escape(sum('substitutions')) + '</td>'
            + derived.map(function (r) {
                return '<td data-rate="' + escape(r.key) + '" title="' + escape(found[r.key].errors) + ' erreurs sur '
                    + escape(found[r.key].reference_length) + ' mots comptés">' + percent(found[r.key].rate) + '</td>';
            }).join('') + '</tr></tfoot></table>';
    }

    /** Remplit `container` avec la mesure `item` ; rend false s'il n'y a rien à montrer. */
    function renderItem(container, item) {
        if (!container) return false;
        if (!item) { container.innerHTML = ''; return false; }
        var checks = checksHtml(item.checks);
        if (item.pending) {
            container.innerHTML = checks + '<p class="text-body-emphasis py-3 mb-0"><i class="fas fa-hourglass-half"></i> '
                + 'Référence <strong>' + escape(item.reference_name) + '</strong> posée — '
                + 'la mesure suivra le prochain résultat.</p>';
            return true;
        }
        if (!(item.metrics || []).length) {
            // Aucune référence posée : les seules mesures sans référence de ses sorties.
            container.innerHTML = checks;
            return !!checks;
        }
        var rows = (item.metrics || []).map(function (m) {
            return '<tr><td>' + escape(m.label) + '</td>'
                + '<td class="wama-evaluation-rate">' + percent(m.value) + '</td>'
                + errorCells(m) + '<td>' + escape(m.reference_length) + '</td>'
                + '<td>' + escape(m.hypothesis_length) + '</td></tr>';
        }).join('');
        var measured = item.measured_at ? new Date(item.measured_at).toLocaleString() : '';
        container.innerHTML = checks +
            '<p class="text-body-emphasis mb-2"><i class="fas fa-scale-balanced text-info"></i> '
            + '<strong>' + escape(item.model_label) + '</strong> comparé à '
            + '<strong>' + escape(item.reference_name) + '</strong></p>'
            + frontHtml(item.front)
            + '<table class="wama-evaluation-metrics"><thead><tr>'
            + '<th>Mesure</th><th>Taux</th>' + errorHeads()
            + '<th>Longueur de la référence</th><th>Longueur du résultat</th>'
            + '</tr></thead><tbody>' + rows + '</tbody></table>'
            + naturesHtml(item.natures, item.rates)
            + '<dl class="wama-evaluation-meta row mb-0">'
            + readingRows(item.reading)
            + '<dt>Modèle (clé catalogue)</dt><dd>' + escape(item.model_key || '—') + '</dd>'
            + '<dt>Protocole de mesure</dt><dd>' + escape(item.protocol)
            + ' — casse et ponctuation ignorées, hésitations comptées</dd>'
            + '<dt>Mesuré le</dt><dd>' + escape(measured) + '</dd>'
            + '</dl>';
        // `row` de Bootstrap : chaque paire dt/dd sur une ligne lisible.
        container.querySelectorAll('.wama-evaluation-meta dt').forEach(function (dt) {
            dt.className = 'col-sm-5';
        });
        container.querySelectorAll('.wama-evaluation-meta dd').forEach(function (dd) {
            dd.className = 'col-sm-7 mb-1';
        });
        return true;
    }

    /** Charge la mesure d'un élément et remplit l'onglet ; montre le bouton seulement s'il y a
     *  quelque chose à dire (même règle que les onglets Résumé et Cohérence). */
    function fill(surface, pk, container, tabButton) {
        if (tabButton) tabButton.style.display = 'none';
        return fetch('/common/api/result-reference/' + encodeURIComponent(surface)
                     + '/element/' + encodeURIComponent(pk) + '/', { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (d) {
                var shown = renderItem(container, d && d.item);
                if (tabButton) tabButton.style.display = shown ? '' : 'none';
                return shown;
            })
            .catch(function () { return false; });
    }

    global.WamaEvaluation = { renderItem: renderItem, fill: fill };
})(window);
