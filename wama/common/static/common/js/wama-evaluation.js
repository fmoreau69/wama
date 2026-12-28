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
 * ses comptes (substitutions, suppressions, insertions, longueurs) et ce que la lecture de la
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

    /** De quoi sont faites les erreurs par mot d'une transcription (`item.natures`,
     *  `error_nature.error_natures`, 2026-12-28) : le taux « cohérence », puis une ligne par nature,
     *  de la plus bénigne à la plus grave. '' quand la mesure n'en porte pas. */
    function naturesHtml(found) {
        if (!found || !(found.natures || []).length) return '';
        var total = found.natures.reduce(function (sum, n) { return sum + n.errors; }, 0);
        var coherence = found.coherence || {};
        return '<p class="text-body-emphasis mb-2">' + escape(coherence.label) + ' : <strong class="wama-evaluation-rate">'
            + percent(coherence.rate) + '</strong> — hésitations, onomatopées et répétitions retirées des deux côtés ; '
            + 'les acquiescements y restent comptés.</p>'
            + '<table class="wama-evaluation-metrics wama-evaluation-natures"><thead><tr>'
            + '<th>De quoi sont faites les erreurs par mot</th><th>Erreurs</th><th>Part</th>'
            + '<th title="mots remplacés">Substitutions</th>'
            + '<th title="dits dans la référence, absents du résultat">Suppressions</th>'
            + '<th title="présents dans le résultat, absents de la référence">Insertions</th>'
            + '</tr></thead><tbody>' + found.natures.map(function (n) {
                return '<tr data-nature="' + escape(n.key) + '"><td>' + escape(n.label) + '</td><td>' + escape(n.errors)
                    + '</td><td>' + (total ? percent(n.errors / total) : '—') + '</td><td>' + escape(n.substitutions)
                    + '</td><td>' + escape(n.deletions) + '</td><td>' + escape(n.insertions) + '</td></tr>';
            }).join('') + '</tbody></table>';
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
                + '<td>' + escape(m.substitutions) + '</td><td>' + escape(m.deletions) + '</td>'
                + '<td>' + escape(m.insertions) + '</td><td>' + escape(m.reference_length) + '</td>'
                + '<td>' + escape(m.hypothesis_length) + '</td></tr>';
        }).join('');
        var measured = item.measured_at ? new Date(item.measured_at).toLocaleString() : '';
        container.innerHTML = checks +
            '<p class="text-body-emphasis mb-2"><i class="fas fa-scale-balanced text-info"></i> '
            + '<strong>' + escape(item.model_label) + '</strong> comparé à '
            + '<strong>' + escape(item.reference_name) + '</strong></p>'
            + '<table class="wama-evaluation-metrics"><thead><tr>'
            + '<th>Mesure</th><th>Taux</th><th title="mots remplacés">Substitutions</th>'
            + '<th title="dits dans la référence, absents du résultat">Suppressions</th>'
            + '<th title="présents dans le résultat, absents de la référence">Insertions</th>'
            + '<th>Longueur de la référence</th><th>Longueur du résultat</th>'
            + '</tr></thead><tbody>' + rows + '</tbody></table>'
            + naturesHtml(item.natures)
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
