/**
 * WAMA Common — Media Preview : LA brique d'aperçu de WAMA, une seule pour toutes les surfaces.
 *
 * Ce qu'elle porte, et qui la tire (window.WamaMediaPreview) :
 *   • le RENDU EN LIGNE d'une face (`renderInline` : image, vidéo, lecteur audio commun, PDF, HTML
 *     isolé, texte, grille d'une sortie multiple) — l'aperçu DANS les cards, le VOLET droit
 *     (`wama-inspector.js`), la fenêtre de sélection de la médiathèque (`media-picker.js`), la page
 *     du synthesizer ;
 *   • l'AFFICHEUR DE FACES d'un élément (`faceViewer`), monté dans le volet, chaque ligne de job de
 *     l'échange de l'assistant et, depuis le 2026-11-18, l'aperçu de CHAQUE card (`mountCardFaces`,
 *     hôte commun `common/_card_preview.html`) ;
 *   • les FACES d'un élément : la bascule Entrée | <process> | Pendant | Comparer | Sortie
 *     (`sidesBar`, la MÊME au volet et dans la visionneuse), Comparer (`compareFaces` +
 *     `compareView`), la face Pendant suivie en direct (`followDuring`, `variantToggle`, `duringUrl`) ;
 *   • la VISIONNEUSE (modale `#wamaMediaPreviewModal`) et son PLEIN ÉCRAN — la modale agrandie pour
 *     un élément ; la surcouche image (`#wamaFullscreenOverlay`) ne sert qu'aux galeries sans élément ;
 *   • la NAVIGATION, une seule : une SÉQUENCE d'éléments (les cards de la file, les fichiers d'un
 *     dossier du gestionnaire, les éléments de la médiathèque) et, dans un élément, ses FICHIERS
 *     (les N images d'une génération). ←/→ (et les boutons ‹ ›) vont fichier par fichier puis à
 *     l'élément voisin ; ↑/↓ sautent d'élément en élément. La face regardée (Entrée, Sortie…) est
 *     gardée d'une card à l'autre.
 *
 * Jusqu'au 2026-10-13 la brique était en deux morceaux : le rendu en ligne, Comparer et la face
 * Pendant vivaient dans `wama-inspector.js` (la visionneuse les empruntait à `WamaInspector`), et le
 * volet RECOPIAIT la bascule des faces (sans Pendant). `WamaInspector` garde leurs anciens noms en
 * renvois vers ceux-ci (`renderInlinePreview`, `compareView`…) : aucun appelant ne casse.
 *
 * Gestes communs (délégués sur le document — ils survivent au re-rendu des cards) :
 *   • clic sur `.preview-media-link[data-preview-url]` → la visionneuse, sur l'ÉLÉMENT ;
 *   • double-clic sur `.wama-card-preview` → idem (une app peut ouvrir SON détail en écoutant
 *     `wama:card-expand` et en appelant preventDefault()).
 * Ouvert depuis une card, la séquence est celle des cards de sa file (filtre et onglet respectés) ;
 * refermée sur une autre card, la visionneuse la désigne (`wama:preview-card`) et le volet la
 * sélectionne.
 *
 * Appels directs : `showPreviewModal(data)` (une face seule), `showPreviewModalWithNav(data, items,
 * index)` (une liste de faces), `WamaMediaPreview.openSequence({count, index, load, data, onMove})`
 * (une liste chargée à la demande — le gestionnaire de fichiers), `WamaMediaPreview.openForCard(data,
 * card, fichier)`. Une face = le JSON de `common:unified_preview` : {name, url | content, mime_type,
 * files?, side?, sides?, duration?, resolution?, properties?}.
 */

(function() {
    'use strict';

    // SVG icons — pas de dépendance Font Awesome
    const _SVG_PREV  = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"/></svg>`;
    const _SVG_NEXT  = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>`;
    const _SVG_CLOSE = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`;
    const _SVG_EXPAND = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>`;

    // L'emplacement DÉDIÉ des bascules (faces en onglets, vues) de la modale — AU-DESSUS de
    // l'aperçu depuis le 2026-10-14 (sous lui avant), hors de la zone qui défile, jamais superposé
    // au contenu (`_sidesSlot`). Masqué tant qu'il est vide ; sa mise en forme est dans la feuille.
    const SLOT_CLASS = 'wama-modal-sides-slot';
    const SLOT_STYLE = 'display:none;';

    /** Une card d'élément de la file (la card mère d'un lot n'en est pas une). */
    const CARD_SEL = '.wama-card[data-id]:not(.is-batch)';

    // La face montrée par la visionneuse (le payload ENTIER : une sortie multiple garde ses `files`).
    let currentPreviewData = null;

    // ── Navigation : UNE séquence d'éléments, et les fichiers de l'élément montré ──────────────
    // `_seq` = {count, index, load(i, face) → face|Promise, onMove(i, face)?, cards?, origin?}, ou
    // null (une face seule). `_sub` = le fichier montré d'une sortie multiple (`files`).
    let _seq = null;
    let _sub = 0;
    let _navToken = 0;      // une réponse arrivée après un pas plus récent est ignorée

    function init() {
        initMediaPreview();
        setupKeyboardHandlers();
        _watchCardPreviews();
    }

    function escapeHtml(text) {
        return String(text == null ? '' : text).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    function _sepQS(u) { return u.indexOf('?') === -1 ? '?' : '&'; }

    /** Une image que le NAVIGATEUR sait dessiner (2026-12-15) : TIFF et HEIC/HEIF sont des images
     *  pour WAMA (`app_registry.IMAGE_EXTENSIONS`, la médiathèque) mais ni Chrome ni Firefox ne les
     *  affichent — un `<img>` y rendait une image cassée. Elles prennent l'icône de leur famille. */
    function isDrawableImage(mime) {
        const m = String(mime || '').toLowerCase();
        return m.indexOf('image/') === 0 && ['image/tiff', 'image/heic', 'image/heif'].indexOf(m) === -1;
    }

    /** L'adresse d'une FACE d'un élément (`?side=`). */
    function faceUrl(base, side) { return base + _sepQS(base) + 'side=' + side; }

    function _json(url) {
        return fetch(url).then(function (r) { return r.ok ? r.json() : null; });
    }

    /** L'adresse d'aperçu d'un élément, sans face ni vue (`?side=`, `&variant=`) — pure. */
    function _itemAddress(endpoint) {
        const parts = String(endpoint || '').split('?');
        const kept = (parts[1] || '').split('&').filter(function (p) {
            return p && !/^(side|variant)=/.test(p);
        });
        return parts[0] + (kept.length ? '?' + kept.join('&') : '');
    }

    /** L'ÉLÉMENT qu'une adresse d'aperçu désigne : `{surface, pk}`, lu sur
     *  `/common/preview/<surface>/<pk>/` (`common:unified_preview`) ; null sinon — pure.
     *  La lecture qu'écrivaient à leur main l'inspecteur (son détail) et, depuis le 2026-10-19,
     *  la recherche de la file par contenu (`wama-filter-bar.js`). */
    function elementOf(endpoint) {
        const m = /\/preview\/([^/?#]+)\/(\d+)(?:[/?#]|$)/.exec(String(endpoint || ''));
        return m ? { surface: m[1], pk: Number(m[2]) } : null;
    }

    /** La modale sait-elle montrer ce payload ? Deux VERSIONS d'une card en regard (`versions`,
     *  2026-12-04), un fichier (`url`) ou un TEXTE servi inline
     *  (`content`) — la clé que rend le serveur pour toute face texte (`preview_utils.file_face`,
     *  sortie `result_text`, entrée `source_text`) et que lit le volet. Pure (gardée en V8,
     *  `tests_preview_entry`). ⚠ La modale lisait `text_content` jusqu'au 2026-10-12 : toute face
     *  TEXTE ouverte d'une card (Describer, Reader, Transcriber) tombait sur « No media URL ». */
    function showable(data) {
        return !!(data && (data.url || typeof data.content === 'string' || data.versions));
    }

    /** « N mots » d'un texte, '' s'il est vide — compté par la brique commune
     *  (`WamaApp.wordCount`, repli identique). Ce que portaient les onglets des modales de
     *  résultat du describer et du transcriber ; toute face TEXTE l'affiche (2026-10-13). Pure. */
    function wordsLabel(text) {
        const count = (window.WamaApp && window.WamaApp.wordCount)
            ? window.WamaApp.wordCount(String(text || ''))
            : String(text || '').trim().split(/\s+/).filter(Boolean).length;
        return count ? count + ' mot' + (count > 1 ? 's' : '') : '';
    }

    /** Le RAPPORT DE COHÉRENCE d'une face (`ProcessSpec.result_format='coherence'`, forme de
     *  `llm_utils.build_coherence_report`) en HTML : score coloré par son niveau, remarques,
     *  version proposée EN REGARD du texte vérifié — ce que montraient les modales propres du
     *  describer et du transcriber (2026-10-13 : « on ne doit rien perdre, on complète le
     *  commun »). `compact` (volet) : les deux textes l'un sous l'autre. Tout texte est échappé ;
     *  un niveau inconnu prend la couleur neutre. Pure (gardée en V8, `tests_pipeline_faces`). */
    function coherenceHtml(report, compact) {
        const r = report || {};
        const level = ['success', 'warning', 'danger'].indexOf(r.level) >= 0 ? r.level : 'secondary';
        const notes = (r.notes || []).map(function (note) {
            return '<li class="text-body-emphasis small">' + escapeHtml(note) + '</li>';
        }).join('');
        const column = function (title, text, kind) {
            return '<div class="' + (compact ? 'mb-2' : 'col-md-6') + '"><div class="card wama-coherence-' + kind + '">' +
                '<div class="card-header py-1 small text-muted">' + title + '</div>' +
                '<div class="card-body p-2"><pre class="wama-coherence-text">' + escapeHtml(text) + '</pre></div></div></div>';
        };
        const sides = r.suggestion
            ? column('Texte original', r.original || '', 'original') + column('Correction proposée', r.suggestion, 'proposed')
            : '';
        return '<div class="wama-coherence">' +
            '<div class="d-flex align-items-center mb-2">' +
            '<span class="badge bg-' + level + (compact ? '' : ' fs-5') + ' me-3">' + escapeHtml(r.score) + '/100</span>' +
            '<span class="text-body-emphasis">Score de cohérence</span></div>' +
            (notes ? '<ul class="mt-2">' + notes + '</ul>' : '') +
            // Une proposition s'applique dans la page d'édition, une à une (2026-12-04) : le rapport
            // seul ne disait pas où, et l'on croyait devoir recopier la version proposée.
            (notes || sides ? '<div class="small text-body-emphasis mt-2">Chaque passage s’accepte ou s’écarte dans la ' +
                'page d’édition : bouton <i class="fas fa-pen-to-square"></i> de la card, panneau « Propositions ».</div>' : '') +
            (sides ? (compact ? '<div class="mt-2">' + sides + '</div>' : '<div class="row mt-3">' + sides + '</div>') : '') +
            '</div>';
    }

    /** Couleurs des locuteurs, attribuées dans l'ordre d'apparition — la palette de la modale du
     *  transcriber (2026-10-13). */
    const SPEAKER_COLORS = ['#4e79a7', '#f28e2b', '#e15759', '#76b7b2', '#59a14f',
                            '#edc948', '#b07aa1', '#ff9da7', '#9c755f', '#bab0ac'];

    /** Des TOURS DE PAROLE (`ProcessSpec.result_format='segments'`, `[{speaker, time_range,
     *  text}]`) en HTML : le locuteur dans sa couleur, sa plage, ses mots — la diarisation de la
     *  modale du transcriber. `compact` (volet) : les mots sous le locuteur. Tout texte échappé.
     *  Pure (gardée en V8, `tests_pipeline_faces`). */
    function segmentsHtml(segments, compact) {
        const colors = {};
        let next = 0;
        return '<div class="wama-segments">' + (segments || []).map(function (s) {
            const who = String((s && s.speaker) || '');
            if (!(who in colors)) colors[who] = SPEAKER_COLORS[next++ % SPEAKER_COLORS.length];
            // Un tour sans locuteur (des paroles horodatées, 2026-11-18) : sa plage seule.
            return '<div class="d-flex align-items-start mb-2 px-1' + (compact ? ' flex-column' : '') + '">' +
                '<div class="wama-segment-who">' + (who ? '<span class="badge me-1" style="background-color:' + colors[who] +
                ';color:#fff;font-size:.75rem;">' + escapeHtml(who) + '</span>' : '') +
                '<small class="text-muted">' + escapeHtml(s && s.time_range) + '</small></div>' +
                '<div class="' + (compact ? '' : 'ms-2 ') + 'text-body-emphasis wama-segment-text">' +
                escapeHtml(s && s.text) + '</div></div>';
        }).join('') + '</div>';
    }

    /** Les TÉLÉCHARGEMENTS de l'élément (`sides.downloads` : les formats que l'app déclare,
     *  `preview_utils._downloads`) en liens — ceux du bouton ⬇ de la card (la modale du
     *  transcriber avait TXT et SRT, 2026-10-13). Pure (gardée en V8). */
    function downloadsHtml(downloads) {
        return (downloads || []).map(function (d) {
            return '<a class="btn btn-sm btn-outline-info py-0" href="' + escapeHtml(d.url) + '" download ' +
                'title="Télécharger ' + escapeHtml(d.label) + '"><i class="' + escapeHtml(d.icon) + '"></i> ' +
                escapeHtml(d.label) + '</a>';
        }).join('');
    }

    /** Le DESSIN d'une face à résultat structuré — rapport de cohérence, tours de parole,
     *  évaluation contre la référence (rendu commun `WamaEvaluation.renderItem`) — ou null :
     *  la face se lit alors comme son texte (`content`). */
    function _structured(data, compact) {
        const el = document.createElement('div');
        if (data && data.coherence && typeof data.coherence === 'object') {
            el.innerHTML = coherenceHtml(data.coherence, compact);
        } else if (data && Array.isArray(data.segments)) {
            el.innerHTML = segmentsHtml(data.segments, compact);
        } else if (data && data.evaluation && typeof data.evaluation === 'object' && window.WamaEvaluation) {
            if (!window.WamaEvaluation.renderItem(el, data.evaluation)) return null;
        } else {
            return null;
        }
        return el;
    }

    /** Le texte dont une face structurée compte les mots : la version proposée (sinon l'original)
     *  d'un rapport, les mots des tours ; '' pour une évaluation (des taux, pas un texte). */
    function _structuredWords(data) {
        if (data.coherence) return data.coherence.suggestion || data.coherence.original || '';
        if (Array.isArray(data.segments)) return data.segments.map(function (s) { return (s && s.text) || ''; }).join(' ');
        return '';
    }

    // ════════════════════════════════════════════════════════════════════════════════════════
    // RENDU EN LIGNE — cards, volet, fenêtre de sélection (déplacé de wama-inspector.js le 2026-10-13)
    // ════════════════════════════════════════════════════════════════════════════════════════

    // ── DENSITÉ d'un aperçu texte, DÉCLARÉE par l'hôte (2026-08-22) ───────────────────────
    // Un volet et une CARD n'ont pas la même densité : le volet peut dérouler 3000 caractères
    // dans un <pre> scrollable, une card veut un extrait NU de quelques centaines de signes.
    // Cette différence était jusqu'ici résolue en RÉÉCRIVANT l'extrait dans chaque gabarit —
    // describer 400 (.result-preview), reader 400 (.reader-preview + filtre compact_preview),
    // transcriber 160 (.wama-card-preview) : trois longueurs, trois classes, trois bouts de
    // markup pour un seul et même geste. L'hôte la DÉCLARE désormais, le commun la rend.
    //   data-preview-mode="excerpt"     → extrait nu (pas de <pre>, pas de légende)
    //   data-preview-max-chars="400"    → longueur, propre à la card
    // Absent = comportement d'AVANT, à l'identique (volet et adoptants du 18/08 intacts).
    const TEXT_MAX_PANEL = 3000, TEXT_MAX_CARD = 400;

    function _previewDensity(host) {
        const d = (host && host.dataset) || {};
        const mode = d.previewMode || 'rich';
        let max = parseInt(d.previewMaxChars, 10);
        if (!(max > 0)) max = (mode === 'excerpt') ? TEXT_MAX_CARD : TEXT_MAX_PANEL;
        return { mode: mode, max: max };
    }

    // Compactage pour extrait de card : syntaxe markdown retirée, blancs écrasés. MIROIR CLIENT
    // du filtre `compact_preview` de reader (reader_tags.py:8) — même traitement, mêmes étapes,
    // dans le même ordre. Il devient inutile dans les gabarits : un extrait rendu par le commun
    // ne peut plus dépendre d'un filtre que seul reader possède.
    function _compactText(t) {
        return String(t == null ? '' : t)
            .replace(/^#{1,6}\s+/gm, '')
            .replace(/\*{1,3}|_{1,3}/g, '')
            .replace(/^\s*[-*+]\s+/gm, '')
            .replace(/\|/g, ' ')
            .replace(/`+/g, '')
            .replace(/\s+/g, ' ')
            .trim();
    }

    // ── VIGNETTE d'un fichier (2026-10-28) ────────────────────────────────────────────────
    // Ce qu'un fichier MONTRE en petit — l'image, la 1ʳᵉ image d'une vidéo (`#t=0.1`, métadonnées
    // seules) —, sinon une ICÔNE. Décidée par son TYPE (`mime_type`, celui que le serveur résout),
    // jamais par un nom ni par une nature : la médiathèque montrait une image pour tout asset de
    // nature « avatar », même un objet 3D. Trois surfaces l'écrivaient à leur main : la grille d'une
    // sortie multiple (ci-dessous), la fenêtre de sélection (`media-picker.js`) et la médiathèque
    // (`media-library.js`). Rend un BALISAGE, la surface y met son cadre : `className` / `style`
    // sur l'image ou la vidéo, `icon` (repli : l'icône de la famille du type) et `iconClass` sur
    // l'icône, `iconBox` ({className, style}) pour l'envelopper. Pure (gardée en V8).
    function tileIcon(mime) {
        const m = String(mime || '').toLowerCase();
        if (m.indexOf('audio/') === 0) return 'fa-music';
        if (m === 'application/pdf') return 'fa-file-pdf';
        if (m.indexOf('text/') === 0) return 'fa-file-lines';
        if (m.indexOf('model/') === 0) return 'fa-cube';
        return 'fa-file';
    }

    // Le CADRE ISOLÉ d'un document rendu (HTML) : `<iframe sandbox>` SANS AUCUNE permission — ni
    // script, ni navigation, ni formulaire. La règle s'écrivait trois fois (l'aperçu en ligne, la
    // visionneuse, la brique `html_preview` des surfaces) ; elle vit ici seule (2026-10-29,
    // passation de la session « Aperçu »). Ce qui varie est une OPTION : `className`, `style`,
    // `inert` (le cadre ne prend pas les gestes — dans une card, le double-clic doit remonter à la
    // page), `referrerPolicy`, `title`. Rend un BALISAGE, comme `tileHtml` ; `documentFrame` en fait
    // l'élément. Pure (gardée en V8).
    function documentFrameHtml(url, opts) {
        const o = opts || {};
        const style = (o.style || '') + (o.inert ? 'pointer-events:none;' : '');
        return '<iframe' + (url ? ' src="' + escapeHtml(url) + '"' : '') + ' sandbox=""' +
            (o.referrerPolicy ? ' referrerpolicy="' + escapeHtml(o.referrerPolicy) + '"' : '') +
            (o.className ? ' class="' + escapeHtml(o.className) + '"' : '') +
            (style ? ' style="' + escapeHtml(style) + '"' : '') +
            (o.title ? ' title="' + escapeHtml(o.title) + '"' : '') + '></iframe>';
    }

    function documentFrame(url, opts) {
        const holder = document.createElement('div');
        holder.innerHTML = documentFrameHtml(url, opts);
        return holder.firstChild;
    }

    function tileHtml(data, opts) {
        const o = opts || {};
        const mime = String((data && data.mime_type) || '').toLowerCase();
        const u = escapeHtml((data && data.url) || '');
        const frame = (o.className ? ' class="' + escapeHtml(o.className) + '"' : '') +
            (o.style ? ' style="' + escapeHtml(o.style) + '"' : '');
        if (u && isDrawableImage(mime)) {
            return '<img src="' + u + '"' + frame + ' alt="' + escapeHtml(o.alt || '') + '" loading="lazy">';
        }
        if (u && mime.indexOf('video/') === 0) {
            return '<video src="' + u + '#t=0.1" preload="metadata" muted playsinline' + frame + '></video>';
        }
        const icon = '<i class="fas ' + escapeHtml(o.icon || tileIcon(mime)) +
            (o.iconClass ? ' ' + escapeHtml(o.iconClass) : '') + '"></i>';
        const box = o.iconBox;
        if (!box) return icon;
        return '<div' + (box.className ? ' class="' + escapeHtml(box.className) + '"' : '') +
            (box.style ? ' style="' + escapeHtml(box.style) + '"' : '') + '>' + icon + '</div>';
    }

    // ── L'aperçu RAPIDE, dans la tuile même (2026-12-29) ─────────────────────────────────────────
    // Demande de Fabien sur la médiathèque : *« avoir la preview rapide directement dans la card, sans avoir
    // besoin d'ouvrir la modale »*. Une vignette ne montre qu'une image : ce qui se JOUE (son, vidéo), se TOURNE
    // (objet 3D) ou se LIT (texte, PDF) reçoit un bouton qui rend l'aperçu EN LIGNE commun (`renderInline`) à la
    // place de la vignette ; ✕ la rend. Un seul ouvert à la fois : jouer le suivant ferme le précédent, et une
    // grille qui se redessine appelle `closeQuick()` — un lecteur vit hors du DOM, il jouerait encore.
    const QUICK = [[/^audio\//, 'fa-play', 'Écouter ici'], [/^video\//, 'fa-play', 'Lire ici'],
                   [/^model\//, 'fa-cube', 'Tourner l’objet ici'],
                   [/^(application\/pdf$|text\/)/, 'fa-eye', 'Lire ici']];
    let _quickOpen = null, _quickCount = 0;
    function closeQuick() { if (_quickOpen) _quickOpen(); }
    /** Pose le bouton d'aperçu rapide sur la vignette `host` de `data` (`{url, mime_type…}`) ; rend le bouton,
     *  ou null quand la vignette suffit (une image) ou que rien ne se montre en ligne. */
    function quickPreview(host, data) {
        const kind = data && data.url && QUICK.find(function (k) { return k[0].test(data.mime_type || ''); });
        if (!host || !kind) return null;
        const button = function (icon, title, className, act) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = className;
            b.title = title;
            b.setAttribute('aria-label', title + (data.name ? ' : ' + data.name : ''));
            b.innerHTML = '<i class="fas ' + icon + '"></i>';
            b.addEventListener('click', function (e) { e.stopPropagation(); act(); });
            return b;
        };
        const open = button(kind[1], kind[2], 'wama-quick-open', function () {
            closeQuick();
            const tile = Array.from(host.childNodes);
            const stage = document.createElement('div');
            stage.className = 'wama-quick-stage';
            stage.dataset.playerId = 'quick' + (++_quickCount);
            const close = _quickOpen = function () {
                _quickOpen = null;
                _releaseHost(stage);
                host.classList.remove('is-quick');
                host.replaceChildren.apply(host, tile);
            };
            host.classList.add('is-quick');
            host.replaceChildren(stage, button('fa-xmark', 'Refermer', 'wama-quick-close', close));
            renderInline(stage, data, true);
            // Le geste a demandé à ENTENDRE : la lecture automatique en ligne est muette, celle-ci non.
            const video = stage.querySelector('video'), sound = stage.querySelector('.wama-play-btn');
            if (video) video.muted = false;
            else if (sound) sound.click();
        });
        host.classList.add('wama-quick-host');
        host.appendChild(open);
        return open;
    }

    // ── Sortie MULTIPLE : grille de vignettes (2026-08-22) ────────────────────────────────
    // Rend la clé canonique `result_files` (N fichiers issus d'UN traitement — imager génère N
    // images). Remplace les boucles d'<img> écrites par app. La liste vient de la DONNÉE, jamais
    // d'un balayage du DOM (imager collectait un sélecteur qui rendait 0, constaté 22/08).
    // Clic sur une vignette (2026-10-13) : la visionneuse de l'ÉLÉMENT, sur CE fichier — ses faces,
    // ses autres fichiers et les cards voisines au clavier ; sans élément (`_baseUrl`), la liste seule.
    function _renderPreviewGrid(host, data) {
        const files = data.files;
        host.innerHTML = '';
        const grid = document.createElement('div');
        grid.className = 'wama-preview-grid d-flex flex-wrap gap-2';
        const TILE = 'wama-preview-tile img-thumbnail bg-body border-secondary';
        files.forEach(function (f, i) {
            // La vignette commune ; un fichier qui ne se montre pas (ni image ni vidéo) a son
            // icône dans le même cadre, au lieu d'une image cassée.
            const holder = document.createElement('div');
            holder.innerHTML = tileHtml(f, { className: TILE, alt: f.name || '',
                                             iconClass: 'fa-2x text-secondary',
                                             iconBox: { className: TILE + ' d-flex align-items-center justify-content-center' } });
            const tile = holder.firstElementChild;
            tile.title = f.name || '';
            tile.setAttribute('data-file-index', String(i));
            tile.addEventListener('click', function (e) {
                e.preventDefault();
                e.stopPropagation();          // ne pas voler le clic de sélection de la card
                if (data._baseUrl) openForCard(data, _cardOf(host) || _cardOfBase(data._baseUrl), i);
                else showPreviewModalWithNav(f, files, i);
            });
            grid.appendChild(tile);
        });
        host.appendChild(grid);
        _previewCaption(host, files.length + ' fichiers');
    }

    // ── La LECTURE suit le changement de face (2026-10-15, demande de Fabien) ────────────────
    // Passer de l'Entrée à la Détection puis à la Sortie d'une vidéo la faisait repartir de 0 ; et
    // l'audio d'un lecteur commun (hors DOM) continuait de jouer, invisible, une fois sa face
    // quittée. `takeClock` relève la position et l'état du média montré, puis l'ARRÊTE ;
    // `giveClock` les rend au média de la face d'arrivée — s'il y en a un, et pour le MÊME élément
    // seulement (`base`). Une face sans média (texte) garde l'horloge : y revenir reprend à la
    // position, en pause.

    // ── L'AXE DE TEMPS de l'aperçu (2026-11-05, demande de Fabien : « aligner parfaitement la
    // lecture du monde Data et la preview ») : une vidéo montrée par l'aperçu SUIT un axe de temps
    // commun (`wama-axis.js`), la seule horloge, comme une vidéo du monde Data (`video_view`) — la
    // vidéo seule, et les DEUX vidéos de Comparer sur le même axe. Ses contrôles natifs restent :
    // un geste dessus (lecture, pause, position, vitesse) est une COMMANDE à l'axe. Une surcouche
    // suit l'image montrée par SA vidéo (`WamaPreviewOverlay`), jamais l'axe. La visionneuse passe
    // à l'axe les touches du magnéto qu'elle ne prend pas (`setupKeyboardHandlers`).
    const AXIS_ATTR = 'data-wama-axis';

    /** Un axe posé sur `holder`, `medias` ([{el, opts}]) attachés ; null sans le module. */
    function playOnAxis(holder, medias) {
        const Axis = window.WamaAxis;
        if (!Axis || !holder) return null;
        const axis = Axis.create();
        (medias || []).forEach(function (m) { if (m && m.el) axis.attach(m.el, m.opts); });
        holder._wamaAxis = axis;
        holder.setAttribute(AXIS_ATTR, '');
        return axis;
    }

    /** Le son du lecteur commun `playerId`, une fois dans la page, posé sur un axe tenu par
     *  `holder` — comme le transport d'une surface (`brick-media-transport.js`) : la lecture
     *  EXCLUSIVE et la position reposée restent au lecteur. Il garde le temps et l'état qu'il
     *  avait (la face d'avant a pu les lui rendre, `giveClock`). `held` : l'axe que `holder` tient
     *  déjà (celui de la bande d'un son, `_soundWithStrip`) — sinon un axe posé à cet instant. */
    function _soundOnAxis(holder, playerId, held) {
        const P = window.WamaAudioPlayer;
        const audio = P && P.follow ? P.getAudio(playerId) : null;
        if (!audio || !holder || !holder.isConnected) return null;
        const at = audio.currentTime || 0, playing = !audio.paused && !audio.ended;
        const axis = held || playOnAxis(holder, []);
        if (!axis) return null;
        P.follow(playerId, axis);
        if (at > 0) axis.seek(at);
        if (playing) axis.play();
        return axis;
    }

    /** Les commandes de la BANDE FINE d'une vidéo montrée (2026-11-16, marche ③ de `ROUTE §F3b`) :
     *  celles des contrôles natifs qu'elle remplace — lecture, position, temps, vitesse, volume —
     *  plus ce que le magnéto commun a de plus (pas, arrière, arrêt). */
    const VIDEO_STRIP = { strip: true, step: true, reverse: true, stop: true, position: true,
                          volume: true };
    /** Les mêmes, à la largeur d'une card ou du volet (2026-12-03) : lecture, position, temps, vitesse,
     *  volume — ce qu'y montraient les contrôles natifs. */
    const VIDEO_STRIP_INLINE = { strip: true, position: true, volume: true };

    /** La BANDE FINE posée sur `axis` : le transport commun, ses touches laissées à l'hôte, et les
     *  outils qu'on lui ajoute (`tool`). Elle garde ses gestes : un double-clic sur un bouton n'ouvre
     *  pas la visionneuse. null sans le transport. */
    function _stripOn(axis, options) {
        if (!axis || !window.WamaTransport) return null;
        const strip = document.createElement('div');
        strip.className = 'wama-viewer-strip';
        const host = document.createElement('div');
        strip.appendChild(host);
        window.WamaTransport.mount(host, { axis: axis, keys: false, options: options });
        strip.addEventListener('dblclick', function (e) { e.stopPropagation(); });
        strip.tool = function (icon, title, act) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'btn btn-sm btn-outline-emphasis';
            b.title = title;
            b.innerHTML = '<i class="fas ' + icon + '"></i>';
            b.addEventListener('click', act);
            strip.appendChild(b);
            return b;
        };
        return strip;
    }

    /** Le bouton ⛶ d'une bande : son icône dit l'état de la visionneuse (`_syncFullTools`). */
    const FULL_TOOL = 'wama-strip-full';

    /** ⛶ sous le média d'un ÉLÉMENT : la visionneuse à TOUT L'ÉCRAN, sur la face montrée — ses
     *  onglets, sa bande et sa zone temporelle comprises (« le plein écran d'un élément est la modale
     *  agrandie », 2026-10-05 ; 2026-12-09, Fabien : « que l'onglet suive en card, modale et plein
     *  écran » — le plein écran du navigateur ne montrait que la vidéo et sa bande). Dans la
     *  visionneuse : elle s'agrandit ou reprend sa taille. Rend faux hors d'un élément (galerie,
     *  fichier seul, page nue) : le plein écran du navigateur reste à l'appelant. */
    function _fullViewer(box) {
        const modal = box && box.closest ? box.closest('#wamaMediaPreviewModal') : null;
        if (modal) {
            const dialog = modal.querySelector('.modal-dialog');
            _setModalFull(modal, !(dialog && dialog.classList.contains('modal-fullscreen')));
            return true;
        }
        for (let n = box && box.parentNode; n; n = n.parentNode) {
            if (!n._wamaFaceViewer) continue;
            n._wamaFaceViewer.open();
            _setModalFull(document.getElementById('wamaMediaPreviewModal'), true);
            return true;
        }
        return false;
    }

    /** Une vidéo de l'aperçu (la visionneuse ; `inline` : une card, le volet, l'échange), SANS ses contrôles natifs : sur un axe tenu par sa boîte, la
     *  bande fine du transport commun dessous (`WamaTransport`, ses touches restant celles de la
     *  visionneuse). Le reste des contrôles natifs, à parité : un clic sur l'image lit ou arrête,
     *  un double-clic et ⛶ passent à tout l'écran (la bande y reste), l'image dans l'image quand
     *  le navigateur l'offre. En ligne, le double-clic reste celui de l'aperçu : il ouvre la
     *  visionneuse. Sans le transport (banc sans le module) : les contrôles natifs. */
    function _videoWithStrip(video, inline) {
        const box = document.createElement('div');
        box.className = 'wama-viewer-video' + (inline ? ' is-inline' : '');
        box.appendChild(video);
        // Le clic sur l'image (lecture/pause) est porté par l'attache ; il se tait quand la vidéo
        // retombe sur ses contrôles natifs.
        const axis = playOnAxis(box, [{ el: video, opts: { toggle: true } }]);
        const strip = _stripOn(axis, inline ? VIDEO_STRIP_INLINE : VIDEO_STRIP);
        if (!strip) {
            video.controls = true;
            return box;
        }
        const full = function () {
            if (_fullViewer(box)) return;
            if (document.fullscreenElement === box) document.exitFullscreen();
            else if (box.requestFullscreen) box.requestFullscreen().catch(function () {});
        };
        if (document.pictureInPictureEnabled && !inline) {
            strip.tool('fa-clone', "Image dans l'image", function () {
                if (document.pictureInPictureElement === video) document.exitPictureInPicture();
                else video.requestPictureInPicture().catch(function () {});
            });
        }
        const fullBtn = strip.tool('fa-expand', inline ? 'Tout l’écran' : 'Tout l’écran (double-clic sur l’image)', full);
        fullBtn.classList.add(FULL_TOOL);
        // L'icône dit l'état, comme celle des contrôles natifs (sortie par Échap aussi).
        box.addEventListener('fullscreenchange', function () {
            fullBtn.querySelector('i').className = 'fas '
                + (document.fullscreenElement === box ? 'fa-compress' : 'fa-expand');
        });
        if (!inline) video.addEventListener('dblclick', full);
        box.appendChild(strip);
        return box;
    }

    /** Un SON de l'aperçu (la visionneuse ; `inline` : une card, le volet, l'échange) a la même
     *  bande fine qu'une vidéo, juste sous son onde (2026-12-08, règle de Fabien : sous un média
     *  temporel, toujours le transport, puis la zone temporelle — le même ordre dans chaque onglet,
     *  en ligne, dans la visionneuse et à tout l'écran ; le son n'avait que le bouton de lecture
     *  de son lecteur). L'axe est tenu par la boîte, la bande posée dessus (`_stripOn`) ; le son
     *  n'y est ATTACHÉ (`_soundOnAxis`, qui prépare le lecteur) qu'au premier départ — par la
     *  bande, les touches, un départ du lecteur — ou quand une vue le demande (`_faceAxis`) :
     *  monter une file de sons ne télécharge toujours aucun fichier. Le lecteur garde son onde
     *  (un clic y va) ; sa rangée lecture / temps cède à la bande, comme sous le transport d'une
     *  surface (`.wama-transport-wave`, wama-surface.css). Rend la boîte, ou null sans le
     *  transport (banc sans le module) : le lecteur seul, posé sur un axe comme avant. */
    function _soundWithStrip(player, playerId, data, inline) {
        if (!window.WamaTransport || !window.WamaAxis) return null;
        const box = document.createElement('div');
        box.className = 'wama-viewer-sound' + (inline ? ' is-inline' : '');
        box.appendChild(player);
        const axis = playOnAxis(box, []);
        // La durée que dit le serveur : la bande la montre, et la lecture lancée par elle ne
        // s'arrête pas à 0 s avant que le fichier ne dise la sienne.
        if (/^\d+(\.\d+)?$/.test(String(data && data.duration))) axis.setDuration(Number(data.duration));
        const strip = _stripOn(axis, inline ? VIDEO_STRIP_INLINE : VIDEO_STRIP);
        let joined = false;
        box._wamaJoinSound = function () {
            // Tenu AVANT l'attache : l'axe avertit ses abonnés pendant qu'il attache le son, et
            // l'abonné ci-dessous rappellerait ce geste en boucle.
            if (joined) return axis;
            joined = true;
            joined = !!_soundOnAxis(box, playerId, axis);
            return axis;
        };
        axis.subscribe(function (st) { if (st.playing && !joined) box._wamaJoinSound(); });
        // Un départ du lecteur lui-même (l'horloge rendue par la face d'avant, `giveClock`) : le
        // geste commun de la page (`wama:audio-started`) se tait sous un axe tenu — on le prend ici.
        box.addEventListener('wama:audio-started', function () { box._wamaJoinSound(); });
        box.appendChild(strip);
        return box;
    }

    /** Le lecteur commun que montre `host` se prépare sans jouer : son onde se dessine. */
    function _wakeSound(host) {
        const P = window.WamaAudioPlayer;
        const box = host.querySelector ? host.querySelector('.wama-audio-player[id^="audioPlayer_"]') : null;
        if (box && P && P.ensureInit) P.ensureInit(box.id.replace('audioPlayer_', ''));
    }

    /** L'axe de ce que montre `host` (lui-même ou ce qu'il contient), ou null. */
    function axisOf(host) {
        if (!host) return null;
        if (host._wamaAxis) return host._wamaAxis;
        const el = host.querySelector && host.querySelector('[' + AXIS_ATTR + ']');
        return (el && el._wamaAxis) || null;
    }

    /** L'axe du média que montre `host`, pour une VUE qui s'y abonne (la zone temporelle, quand on
     *  la déplie) : celui qu'il tient déjà (une vidéo, la bande d'un son — le son y est attaché à
     *  cet instant), sinon celui du son du lecteur commun, posé à cet instant (sans le transport)
     *  — une file montée ne prépare toujours aucun son. null sans média sur un axe. */
    function _faceAxis(host) {
        // Un son à sa bande (`_soundWithStrip`) : son axe, le son attaché à cet instant.
        const sound = host && (host._wamaJoinSound ? host
            : (host.querySelector && host.querySelector('.wama-viewer-sound')));
        if (sound && sound._wamaJoinSound) return sound._wamaJoinSound();
        const held = axisOf(host);
        if (held) return held;
        const box = host && host.querySelector
            ? host.querySelector('.wama-audio-player[id^="audioPlayer_"]') : null;
        return box ? _soundOnAxis(box, box.id.replace('audioPlayer_', '')) : null;
    }

    /** La ZONE TEMPORELLE d'une face (2026-11-28, décisions de Fabien : une brique autonome,
     *  repliée par défaut, le transport reste à l'aperçu) : les pistes que la face nomme (`marks` :
     *  celles du média montré et, sur l'axe de l'élément, celles que son app déclare) —
     *  `wama-time-zone.js`, montée dans `slot`, sur l'axe du média que montre `mediaHost`. Repliée,
     *  elle ne crée ni axe ni lecture de marques. Avant elle, la COUPE de la face (2026-11-29,
     *  `ROUTE §10.7.14 ⑱`) : ce que la card MASQUE du fichier montré (`marks.cut.hidden`), l'axe
     *  de son média le saute — zone dépliée ou non. UNE fonction pour l'aperçu de la card et pour
     *  la visionneuse, plein écran compris (2026-12-01, Fabien : elle n'apparaissait que sous
     *  l'aperçu). De même la PISTE DE VITESSE de la card (2026-12-07, `axis.setSpeedTrack`) : les
     *  images clés que l'index dit (`setting.keys` de la ligne que lit l'axe), posées par le PILOTE
     *  de la vitesse (`WamaTimeZone.speedDriver` : le mode de la piste, la consigne du transport),
     *  que la zone reprend — un média se lit à la même vitesse, zone dépliée ou non. Rend la zone
     *  (son `destroy`), ou null. */
    function mountTimeZone(mediaHost, slot, d) {
        const cut = (d.marks && d.marks.cut) || {};
        if ((cut.hidden && cut.hidden.length) || (cut.montage && cut.montage.length)) {
            // Et l'ORDRE où l'axe enchaîne ce que la coupe garde (`montage`, 2026-12-14).
            const held = _faceAxis(mediaHost);
            if (held && held.setCut) held.setCut(cut.hidden || [], cut.montage);
        }
        const Zone = window.WamaTimeZone;
        const lane = Zone && Zone.speedLaneOf && d.marks ? Zone.speedLaneOf(d.marks.tracks) : null;
        let speedDriver = null;
        if (lane) {
            const held = _faceAxis(mediaHost);
            if (held && held.setSpeedTrack) {
                speedDriver = Zone.speedDriver({ axis: held, editUrl: d.marks.edit_url || '' });
                speedDriver.update(lane, Zone.speedKeysOf(d.marks.tracks));
            }
        }
        // L'adresse des lignes vient du SERVEUR avec l'index (`marks.url`) : sans elle (un serveur
        // d'avant la zone), rien ne se monte.
        if (!Zone || !d.marks || !d.marks.url) return null;
        return Zone.mount(slot, {
            marks: d.marks, url: d.marks.url, speedDriver: speedDriver,
            duration: /^\d+(\.\d+)?$/.test(String(d.duration)) ? Number(d.duration) : null,
            axis: function () { return _faceAxis(mediaHost); },
            // Le média a sa bande (vidéo, son, Comparer) : la zone n'en répète ni la boucle ni le
            // métronome (2026-12-08).
            transport: function () {
                return !!(mediaHost.querySelector && mediaHost.querySelector('.wama-viewer-strip'));
            },
        });
    }

    /** L'axe de `host` s'arrête et lâche ses médias : son contenu va être remplacé. */
    function _dropAxes(host) {
        if (!host || !host.querySelectorAll) return;
        const held = host._wamaAxis ? [host] : [];
        host.querySelectorAll('[' + AXIS_ATTR + ']').forEach(function (n) { held.push(n); });
        held.forEach(function (n) {
            const axis = n._wamaAxis;
            n._wamaAxis = null;
            n.removeAttribute(AXIS_ATTR);
            if (axis) { axis.pause(); axis.detach(); }
        });
    }

    /** Le média que montre `host` : la référence de Comparer, une vidéo ou un son du DOM, sinon
     *  l'identifiant du lecteur audio commun. */
    function _hostMedia(host) {
        if (!host || !host.querySelector) return null;
        const base = host.querySelector('.wama-compare-base');
        if (base) return { el: base };
        // Le lecteur audio COMMUN avant tout `<audio>` du DOM (2026-11-19) : il joue sa copie de
        // lecture (`WamaAudioPlayer.current`), l'élément posé dans la page n'est pas celui qu'on
        // entend — mesuré : 1,5 s au lecteur, 0,999 s à l'élément, et c'est lui qu'on reprenait.
        const player = host.querySelector('.wama-audio-player[id^="audioPlayer_"]');
        if (player) return { player: player.id.replace('audioPlayer_', '') };
        const el = host.querySelector('video, audio');
        return el ? { el: el } : null;
    }

    /** {base, time, playing} du média montré par `host` (il est arrêté), ou `previous` quand la
     *  face montrée n'en a pas (on revient d'un texte : l'horloge d'avant reste valable). */
    function takeClock(host, base, previous) {
        // Sur l'axe : son temps et son état. L'axe EST l'horloge, média posé ou pas encore (la face
        // « Partition » attache son lecteur une fois ses briques chargées).
        const axis = axisOf(host);
        if (axis) {
            const held = { base: base, time: axis.time(), playing: axis.playing() };
            // La SÉLECTION et la boucle suivent comme le temps (2026-12-09, Fabien : « tout ce qui se
            // passe dans la preview doit se suivre d'où qu'on y accède ») : ses plages et ce qui les a
            // produites (`selectionPicks`, les segments d'une ligne de temps).
            if (axis.selection) {
                held.selection = axis.selection();
                held.picks = axis.selectionPicks ? axis.selectionPicks() : null;
                held.looping = axis.looping ? axis.looping() : false;
            }
            axis.pause();
            return held;
        }
        const m = _hostMedia(host);
        let media = m && m.el;
        if (m && m.player && window.WamaAudioPlayer && window.WamaAudioPlayer.current) {
            media = window.WamaAudioPlayer.current(m.player);
        }
        if (!media) return (previous && previous.base === base) ? Object.assign({}, previous, { playing: false }) : null;
        const clock = { base: base, time: media.currentTime || 0, playing: !media.paused && !media.ended };
        try { media.pause(); } catch (e) { /* déjà arrêté */ }
        return clock;
    }

    /** Rend l'horloge au média de la face montrée par `host`, s'il s'agit du même élément. */
    function giveClock(host, clock, base) {
        const chose = !!(clock && clock.selection && clock.selection.length);
        if (!clock || clock.base !== base || !(clock.time > 0 || clock.playing || chose || clock.looping)) return;
        // Sur l'axe : une commande. Avant les métadonnées, le média garde la position demandée
        // et l'axe l'y repose quand elles arrivent ; un média plus court s'arrête à sa fin. Un
        // média attaché plus tard part au temps de l'axe.
        const axis = axisOf(host);
        if (axis) {
            if (axis.setSelection && clock.selection) axis.setSelection(clock.selection, clock.picks || null);
            if (axis.setLoop && clock.looping != null) axis.setLoop(clock.looping);
            axis.seek(clock.time);
            if (clock.playing) axis.play();
            return;
        }
        const m = _hostMedia(host);
        if (!m) return;
        if (m.player) {
            if (window.WamaAudioPlayer && window.WamaAudioPlayer.seek) {
                window.WamaAudioPlayer.seek(m.player, clock.time, clock.playing);
            }
            return;
        }
        const el = m.el;
        const apply = function () {
            try { el.currentTime = Math.min(clock.time, Math.max(0, (el.duration || clock.time) - 0.05)); } catch (e) {}
            if (clock.playing && el.play) el.play().catch(function () {});
        };
        if (el.readyState >= 1) apply();
        else el.addEventListener('loadedmetadata', apply, { once: true });
    }

    /** Arrête ce que joue `host` avant que son contenu soit remplacé : un lecteur audio commun vit
     *  HORS du DOM et jouait encore après avoir disparu (2026-10-15). */
    function _releaseHost(host) {
        if (!host || !host.querySelectorAll) return;
        _faceArrived(host);
        _dropAxes(host);
        _dropObjects(host);
        host.querySelectorAll('video, audio').forEach(function (m) { try { m.pause(); } catch (e) {} });
        const player = host.querySelector('.wama-audio-player[id^="audioPlayer_"]');
        if (player && window.WamaAudioPlayer && window.WamaAudioPlayer.release
                && window.WamaAudioPlayer.current && window.WamaAudioPlayer.current(player.id.replace('audioPlayer_', ''))) {
            window.WamaAudioPlayer.release(player.id.replace('audioPlayer_', ''));
        }
    }

    // ── L'onglet cliqué RÉPOND tout de suite (2026-12-03, Fabien : « soit on débloque, soit on
    // affiche l'onglet avec l'information du chargement ») : il devient l'onglet actif et tourne, la
    // face d'avant s'efface derrière « Chargement… » ; un échec se dit et rend l'onglet d'avant. Le
    // même pour la card, le volet, l'échange et la visionneuse.
    /** Marque l'onglet `side` de `bar` (la rangée `sidesBar`) actif — `busy` : en chargement. */
    function _markTab(bar, side, busy) {
        if (!bar || !bar.querySelectorAll) return '';
        let label = '';
        bar.querySelectorAll('.wama-face-tab').forEach(function (b) {
            const on = b.getAttribute('data-side') === side;
            if (on) label = b.getAttribute('data-label') || '';
            b.classList.toggle('is-active', on);
            b.classList.toggle('is-busy', on && !!busy);
            b.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        return label;
    }
    function _faceNote(stage, text, failed) {
        let note = stage.querySelector('.wama-face-note');
        if (!note) {
            note = document.createElement('div');
            note.className = 'wama-face-note';
            note.setAttribute('role', 'status');
            const bar = stage.querySelector('.wama-face-tabs');
            stage.insertBefore(note, bar ? bar.nextSibling : stage.firstChild);
        }
        note.classList.toggle('is-failed', !!failed);
        note.innerHTML = '<i class="fas ' + (failed ? 'fa-triangle-exclamation' : 'fa-spinner fa-spin') + '"></i> ';
        const words = document.createElement('span');
        words.textContent = text;
        note.appendChild(words);
    }
    function _faceLoading(bar, stage, side) {
        const label = _markTab(bar, side, true);
        if (!stage) return;
        stage.classList.add('is-face-loading');
        _faceNote(stage, 'Chargement' + (label ? ' de « ' + label + ' »' : '') + '…', false);
    }
    /** La face demandée n'est pas venue : c'est dit, et l'onglet de la face encore montrée revient. */
    function _faceFailed(bar, stage, back) {
        const asked = bar && bar.querySelector ? bar.querySelector('.wama-face-tab.is-busy') : null;
        const label = asked ? asked.getAttribute('data-label') : '';
        _markTab(bar, back, false);
        if (!stage) return;
        stage.classList.remove('is-face-loading');
        _faceNote(stage, (label ? '« ' + label + ' » : ' : '') + 'aperçu indisponible pour le moment.', true);
    }
    /** Une face arrive dans `stage` : plus rien n'y charge. */
    function _faceArrived(stage) {
        if (stage.classList) stage.classList.remove('is-face-loading');
        const note = stage.querySelector && stage.querySelector('.wama-face-note');
        if (note && note.remove) note.remove();
    }

    // ── L'ONDE d'un son que le SERVEUR dessine (`data.peaks`, un long fichier) ───────────────────
    /** Le lecteur commun de la face son `data` : il sait d'avance si ses pics se calculent encore. */
    function _soundPlayer(data, playerId, options) {
        return window.WamaAudioPlayer.create(data.url, playerId,
            Object.assign({ wave: data.peaks_status || '' }, options));
    }
    /** Dessine l'onde de la face son `data`, son lecteur une fois dans la page — tout de suite si les
     *  pics sont là ; sinon la page les REDEMANDE tant que le lecteur y est (`?poll=1` : sans relancer
     *  un calcul en échec). Le son se lit en attendant. */
    const PEAKS_EVERY_MS = 3000, PEAKS_TRIES = 200;
    function _drawSound(data, playerId) {
        const P = window.WamaAudioPlayer, App = window.WamaApp;
        if (!P || !P.setPeaks) return;
        if (Array.isArray(data.peaks) && data.peaks.length) { P.setPeaks(playerId, data.peaks); return; }
        if (data.peaks_status !== 'pending' || !data._baseUrl || !App || !App.Poller) return;
        const box = document.getElementById('audioPlayer_' + playerId);
        let tries = 0;
        // Le volet et la visionneuse reprennent le même identifiant pour chaque son : on ne dessine
        // que sur CE lecteur.
        const here = function () { return document.getElementById('audioPlayer_' + playerId) === box; };
        const gone = function () { if (here() && P.waveSaid) P.waveSaid(playerId, 'failed'); };
        const poller = new App.Poller({
            urlTemplate: function () {
                if (box && here() && tries++ < PEAKS_TRIES) return faceUrl(data._baseUrl, data.side || 'input') + '&poll=1';
                poller.stop('peaks');
                gone();
                return null;
            },
            interval: PEAKS_EVERY_MS,
            onData: function (id, d) {
                if (d && d.peaks_status === 'pending') return;
                poller.stop('peaks');
                if (!here()) return;
                if (d && d.peaks) P.setPeaks(playerId, d.peaks); else gone();
            },
        });
        poller.start('peaks');
    }

    /** Un OBJET 3D quitte `container` : son contexte WebGL se rend (un navigateur n'en accorde
     *  qu'une poignée). La même sortie pour la visionneuse et l'aperçu en ligne. */
    function _dropObjects(container) {
        container.querySelectorAll('[data-wama-3d]').forEach(function (h) { h._gone = true; if (h._dispose) h._dispose(); });
    }

    /** L'extension d'un fichier montré, sans point — ce qui choisit le lecteur d'un objet 3D. Lue sur le
     *  FICHIER d'abord : le nom est un titre (« Renard - TRELLIS.2 » se lisait comme un format « 2 »). */
    function _formatOf(data) {
        const m = String(data.url || '').match(/\.([a-z0-9]+)(?:[?#]|$)/i) || String(data.name || '').match(/\.([a-z0-9]+)$/i);
        return m ? m[1].toLowerCase() : '';
    }

    /** L'OBJET 3D dans une card ou un volet (2026-12-27, demande de Fabien : « que la preview
     *  puisse montrer l'objet 3D directement sur la card ») : son image, vivante sous la souris
     *  (`wama-3d-viewer.js`, `mountInline`). Un format que la visionneuse ne lit pas, ou un
     *  navigateur sans WebGL : le lien « Ouvrir » d'avant. */
    function _objectInline(data) {
        const frame = document.createElement('div');
        frame.className = 'wama-object3d';
        frame.setAttribute('data-wama-3d', '');
        frame.innerHTML = '<i class="fas ' + tileIcon(data.mime_type) + ' wama-object3d-mark"></i>';
        import('wama/3d-viewer')
            .then(function (mod) {
                return mod.mountInline(frame, data.url, { format: _formatOf(data), alt: data.name || '' });
            })
            .then(function (shown) {
                if (!shown) return;
                frame._dispose = shown.dispose;
                if (frame._gone) shown.dispose();
                else frame.classList.add('is-drawn');
            })
            .catch(function () {
                frame.innerHTML = '<a href="' + escapeHtml(data.url || '') + '" target="_blank" rel="noopener" ' +
                    'class="btn btn-sm btn-outline-info"><i class="fas fa-external-link-alt"></i> Ouvrir</a>';
                frame.classList.add('is-link');
            });
        return frame;
    }

    // Rendu INLINE compact d'un aperçu média (≠ visionneuse). Données = JSON de
    // common:unified_preview {name, url, mime_type, …}. autoplay gated par le profil (jamais de
    // génération : on n'affiche que l'existant — CARD_DESIGN §10.6 / décision Fabien).
    function renderInline(host, data, autoplay) {
        if (!host) return;
        _releaseHost(host);
        // Collection AVANT l'aiguillage par mime : `files` décrit N sorties, `mime_type` ne décrit
        // que le représentant — trancher sur le mime ferait rendre une seule vignette.
        if (Array.isArray(data.files) && data.files.length > 1) {
            _renderPreviewGrid(host, data);
            return;
        }
        // Une PARTITION se grave et se joue, partout où une face se montre (2026-11-18 — Fabien :
        // dans l'aperçu d'une card, l'onglet « Partition » montrait la source ABC) : la face
        // « Partition » de la visionneuse, la même — gravure justifiée, écoute, calage de la page.
        if (data.score && typeof data.score.abc === 'string') {
            host.innerHTML = '';
            host.appendChild(_scoreFace(data));
            return;
        }
        // Les BRIQUES que la page pose dans l'onglet d'une étape (`data.bricks`, 2026-11-19) se
        // montent partout où une face se montre, comme la partition (2026-12-24 — Fabien : « je ne
        // comprends pas l'onglet séparation des pistes qui ne montre rien. Ouvrir, ouvre un json ») :
        // seule la visionneuse les montait ; l'aperçu d'une card et le volet rendaient le FICHIER de
        // l'étape — l'index JSON des pistes, donc un lien « Ouvrir » — à la place du mixeur.
        if (data.bricks) {
            host.innerHTML = '';
            host.appendChild(_bricksFace(data));
            return;
        }
        const mime = (data.mime_type || '').toLowerCase();
        const url = data.url || '';
        const name = escapeHtml(data.name || '');
        let media = '';
        const u = escapeHtml(url);  // sécurise l'attribut src/href (guillemets, noms spéciaux)
        if (isDrawableImage(mime)) {
            media = '<img src="' + u + '" alt="" class="wama-inspector-preview-media" style="max-width:100%;max-height:220px;border-radius:6px;">';
        } else if (mime.indexOf('video/') === 0) {
            media = '<video src="' + u + '" playsinline ' + (autoplay ? 'autoplay muted ' : '') +
                'class="wama-inspector-preview-media" style="max-width:100%;max-height:220px;border-radius:6px;"></video>';
        } else if (mime.indexOf('audio/') === 0) {
            const player = window.WamaAudioPlayer;
            if (player && player.create) {
                // playerId : data-player-id de l'hôte si fourni (previews DANS les cards — N players
                // simultanés), repli 'insp' (volet inspecteur, hôte unique). 18/08.
                const pid = (host.dataset && host.dataset.playerId) || 'insp';
                host.innerHTML = '';
                try {
                    const sound = _soundPlayer(data, pid, { autoplay: !!autoplay });
                    // Sa bande fine dessous, comme une vidéo en ligne (`_soundWithStrip`).
                    host.appendChild(_soundWithStrip(sound, pid, data, true) || sound);
                    // Pics serveur (common/utils/waveform.compute_peaks) : onde dessinée SANS décoder
                    // (fichiers longs) ou qui se CONSTRUIT (streaming « pendant »). setPeaks normalise
                    // l'échelle uint8→0-1. Additif : sans data.peaks, comportement inchangé.
                    _drawSound(data, pid);
                }
                catch (e) { host.innerHTML = '<audio src="' + u + '" controls ' + (autoplay ? 'autoplay ' : '') + 'style="width:100%;"></audio>'; }
                _previewCaption(host, name);
                return;
            }
            media = '<audio src="' + u + '" controls ' + (autoplay ? 'autoplay ' : '') + 'style="width:100%;"></audio>';
        } else if (mime === 'application/pdf') {
            media = '<embed src="' + u + '" type="application/pdf" style="width:100%;height:220px;border-radius:6px;">';
        } else if (mime.indexOf('model/') === 0) {
            host.innerHTML = '';
            host.appendChild(_objectInline(data));
            _previewCaption(host, name, data);
            return;
        } else if (mime === 'text/html') {
            // HTML : le cadre isolé (`documentFrameHtml`). Dans une CARD, le cadre ne prend pas les
            // gestes (2026-10-13) : un double-clic tombait dans le document encadré, qui ne le rend
            // jamais à la page — l'aperçu ne s'agrandissait pas.
            media = documentFrameHtml(url, {
                className: 'wama-inspector-preview-media',
                style: 'width:100%;height:220px;border:0;background:#fff;border-radius:6px;',
                inert: !!(host.classList && host.classList.contains('wama-card-preview')),
            });
        } else if (mime.indexOf('text/') === 0) {
            const density = _previewDensity(host);
            if (density.mode === 'excerpt') {
                // EXTRAIT de card : texte nu dans l'hôte lui-même — ni <pre> scrollable ni légende,
                // qui sont la densité du volet. On écrit dans l'hôte SANS toucher à ses classes ni à
                // ses attributs : c'est ce qui préserve les gestes déjà posés par les apps dessus
                // (reader = data-action="expand" + double-clic texte intégral, transcriber = double-clic
                // overlay via .wama-card-preview, describer = .result-preview où son polling écrit le
                // texte partiel pendant le RUN). Tous ces contrats portent sur l'ÉLÉMENT, aucun sur son
                // contenu — vérifié consommateur par consommateur avant le portage.
                // L'extrait vit dans SON élément (2026-11-18) : chargé après coup, il écrivait tout
                // l'hôte et emportait les onglets des faces posés entre-temps (relevé par Fabien sur
                // l'aperçu d'une card) — et un extrait en retard n'écrase plus la face suivante.
                host.textContent = '';
                const holder = document.createElement('div');
                holder.className = 'wama-preview-excerpt';
                host.appendChild(holder);
                const excerpt = function (t) {
                    const c = _compactText(t);
                    holder.textContent = c ? (c.length > density.max ? c.slice(0, density.max) + ' …' : c) : '(vide)';
                };
                if (typeof data.content === 'string') {
                    excerpt(data.content);
                } else {
                    fetch(url).then(function (r) { return r.ok ? r.text() : ''; }).then(excerpt)
                        .catch(function () { /* best-effort : la card reste lisible sans extrait */ });
                }
                return;
            }
            // Résultat STRUCTURÉ (rapport de cohérence, tours de parole, évaluation) : son dessin, à
            // la densité du volet.
            const drawn = _structured(data, true);
            if (drawn) {
                host.innerHTML = '<div class="wama-inspector-preview"><div class="small text-start mb-1" ' +
                    'style="max-height:200px;overflow:auto;"></div></div>';
                host.querySelector('.wama-inspector-preview > div').appendChild(drawn);
                _previewCaption(host, name, data);
                return;
            }
            // Résultat MIS EN FORME par le serveur (`ProcessSpec.result_format`, 2026-10-13) : son
            // HTML neutralisé à la source, à la densité du volet.
            if (typeof data.html === 'string') {
                host.innerHTML = '<div class="wama-inspector-preview"><div class="small text-body-secondary text-start mb-1 wama-result-formatted" ' +
                    'style="max-height:200px;overflow:auto;word-break:break-word;"></div></div>';
                host.querySelector('.wama-result-formatted').innerHTML = data.html;
                _previewCaption(host, name, data);
                return;
            }
            // Texte (plain/markdown/csv… ; ex. le PROMPT en entrée). Contenu inline si fourni
            // (data.content, cas prompt sans fichier), sinon chargé en async depuis l'URL.
            host.innerHTML = '<div class="wama-inspector-preview"><pre class="small text-body-secondary text-start mb-1" ' +
                'style="max-height:200px;overflow:auto;white-space:pre-wrap;word-break:break-word;">…</pre></div>';
            const pre = host.querySelector('pre');
            const renderText = function (t) {
                if (pre) pre.textContent = (t && t.length > TEXT_MAX_PANEL) ? t.slice(0, TEXT_MAX_PANEL) + '\n…' : (t || '(vide)');
            };
            if (typeof data.content === 'string') {
                renderText(data.content);
            } else {
                fetch(url).then(function (r) { return r.ok ? r.text() : ''; }).then(renderText)
                    .catch(function () { if (pre) pre.textContent = '(aperçu indisponible)'; });
            }
            _previewCaption(host, name, data);
            return;
        } else {
            media = '<a href="' + u + '" target="_blank" rel="noopener" class="btn btn-sm btn-outline-info">' +
                '<i class="fas fa-external-link-alt"></i> Ouvrir</a>';
        }
        host.innerHTML = '<div class="wama-inspector-preview text-center">' + media + '</div>';
        // Une VIDÉO en ligne a la bande fine de la visionneuse (2026-12-03, Fabien : « est-ce que
        // tout est bien aligné au niveau des outils de preview ? ») — elle gardait les contrôles du
        // navigateur, seule de tout l'aperçu avec Comparer.
        const video = host.querySelector('video.wama-inspector-preview-media');
        if (video) {
            const mark = document.createComment('');
            video.parentNode.replaceChild(mark, video);
            mark.parentNode.replaceChild(_videoWithStrip(video, true), mark);
        }
        // Une face qui porte une SURCOUCHE (la « Détection » de l'anonymizer, 2026-10-05) : les
        // détections dessinées par-dessus le média, sur l'image qu'il montre.
        if (data.overlay && window.WamaPreviewOverlay) {
            window.WamaPreviewOverlay.attach(host.querySelector('.wama-inspector-preview-media'), data.overlay);
        }
        _previewCaption(host, name, data);
    }

    // Légende : nom + métadonnées DÉJÀ présentes dans la réponse unified_preview
    // (durée/résolution/propriétés) — sans nouvel endpoint.
    /** Une durée de média telle que la carte la montre (2026-11-19) : un nombre de secondes passe
     *  par l'horloge commune (`WamaDurations.duration`) ; une durée déjà écrite par le serveur
     *  (« 1:35 ») reste telle quelle — `duration` arrive sous les deux formes. */
    function _durationText(value) {
        if (value == null || value === '') return '';
        return /^\d+(\.\d+)?$/.test(String(value)) ? window.WamaDurations.duration(value) : String(value);
    }

    function _previewMeta(data) {
        const bits = [];
        const duration = _durationText(data.duration);
        if (duration) bits.push(duration);
        if (data.resolution) bits.push(String(data.resolution));
        if (data.properties) bits.push(String(data.properties));
        return bits;
    }

    function _previewCaption(host, name, data) {
        if (name) {
            const cap = document.createElement('small');
            cap.className = 'text-body-secondary d-block text-truncate mt-1';
            cap.textContent = name;            // entier au survol s'il est coupé : WamaFullText
            host.appendChild(cap);
        }
        (data ? _previewMeta(data) : []).forEach(function (t) {
            const el = document.createElement('small');
            el.className = 'text-muted d-block text-truncate';
            el.style.fontSize = '.7rem';
            el.textContent = t;
            host.appendChild(el);
        });
    }

    // ── L'APERÇU des CARDS : l'afficheur de faces commun (2026-11-18, demande de Fabien) ─────────
    // « La preview est censée afficher entrée / during (selon le modèle) / sortie / etc. selon les
    // sous-process que porte la card. À partir du moment où on a une entrée, on devrait avoir accès
    // à la preview. » Chaque card pose UN hôte (`common/_card_preview.html`) dont
    // `data-card-preview` est l'adresse de son ÉLÉMENT ; il est monté par L'AFFICHEUR DE FACES
    // (`faceViewer`), celui du volet et de l'échange de l'assistant : la Sortie d'un élément fini,
    // l'Entrée sinon, la face Pendant suivie tant qu'il tourne puis la Sortie, les onglets des faces
    // (Entrée, process du pipeline, Pendant, Comparer, Sortie) quand il y en a plusieurs. Rendu par
    // le MÊME `renderInline`, à la densité que l'hôte déclare (`data-preview-mode`, `-max-chars`).
    // Jusque-là, DEUX chemins : un hydrateur de la Sortie seule — l'hôte n'était posé qu'une fois le
    // résultat produit, une card en attente ne montrait rien de son entrée — et un suiveur de la
    // face Pendant sur un hôte d'attente (`data-card-during`, 2026-10-20). Le double-clic reste le
    // geste COMMUN de la page (`.wama-card-preview`, `wama:card-expand`) : l'hôte porte en
    // `data-preview-url` la face qu'il montre, que la visionneuse ouvre.
    const PREVIEW_HOST = '[data-card-preview]';
    function _cardOf(host) { return host.closest ? host.closest('[data-status]') : null; }
    function _cardStatus(card) { return (card && card.dataset && card.dataset.status) || ''; }
    // Ce qui fait REJOUER l'aperçu : l'état de la card, et celui de son ENTRÉE quand elle se
    // télécharge encore (`[data-ingest-pending]`, posé par la bande commune `_card_processes.html`)
    // — une card créée avec une URL reste « en attente » quand son fichier arrive : sans cela,
    // l'aperçu gardé au remplacement (`_keepMountedHosts`) montrait encore « Téléchargement en
    // cours… » jusqu'au rechargement (2026-12-09, card du composer ajoutée par une URL YouTube).
    // Pour la détection seulement : `status()` de l'afficheur reste l'état de la card.
    function _cardShown(card) {
        const ingest = card && card.querySelector && card.querySelector('[data-ingest-pending]');
        return _cardStatus(card) + (ingest ? '|' + ingest.getAttribute('data-ingest-pending') : '');
    }
    // Les ÉTAPES FINIES d'une card, lues de SA bande commune (`common/_card_processes.html` : le
    // point d'état de chaque étape, `data-s`) — celles d'une fille de lot ne sont pas celles de sa
    // mère. Ce qui fait AVANCER l'aperçu d'une card en vol (2026-12-24, `ROUTE §10.6` 4.5 :
    // « l'aperçu d'une card se rafraîchit à chaque fin d'étape »).
    const STEP_DONE = '[data-processes] .wcv3-proc[data-process] > .wama-status-dot[data-s="SUCCESS"]';
    function _cardStepsDone(card) {
        const dots = card && card.querySelectorAll ? card.querySelectorAll(STEP_DONE) : [];
        const keys = [];
        Array.prototype.forEach.call(dots, function (dot) {
            if (_cardOf(dot) === card) keys.push(dot.parentNode.getAttribute('data-process'));
        });
        return keys.join(',');
    }
    function mountCardFaces(host) {
        if (!host || host._wamaFaces) return host ? host._wamaFaces : null;
        const base = _itemAddress(host.getAttribute('data-card-preview'));
        if (!base) return null;
        host.setAttribute('data-preview-hydrated', '1');
        // La card se lit À CHAQUE FOIS, jamais retenue au montage : un aperçu monté survit au
        // remplacement de sa card (`_keepMountedHosts`) et suit alors la card qui l'a reçu.
        const viewer = faceViewer(host, base, {
            compact: true,
            get card() { return _cardOf(host); },
            pageGesture: true,
            status: function () { return _cardStatus(_cardOf(host)); },
            onShown: function (d) {
                host.setAttribute('data-preview-url', d.side === 'during'
                    ? duringUrl(base, null) : faceUrl(base, d.side));
                // La face que l'aperçu MONTRE, quand l'adresse ne peut pas la dire (Comparer).
                if (d._face) host.setAttribute('data-preview-face', d._face);
                else host.removeAttribute('data-preview-face');
            },
            // Rien à montrer (ni entrée ni sortie lisibles) : la zone se vide, la CSS la replie.
            onEmpty: function () { _releaseHost(host); host.innerHTML = ''; },
        });
        host._wamaFaces = viewer;
        host._wamaFacesStatus = _cardShown(_cardOf(host));
        host._wamaFacesSteps = _cardStepsDone(_cardOf(host));
        viewer.refresh();
        return viewer;
    }
    function hydrateCardPreviews(root) {
        const scope = root || document;
        const self = scope.matches && scope.matches(PREVIEW_HOST) ? [scope] : [];
        self.concat(Array.prototype.slice.call(scope.querySelectorAll(PREVIEW_HOST)))
            .forEach(mountCardFaces);
    }
    // Une card qui CHANGE d'état (en attente → en cours → finie, relancée) : l'afficheur de SON
    // aperçu rejoue la face par défaut — sauf pendant qu'il suit la face Pendant, qui passe d'elle-
    // même à la Sortie quand le calcul finit. L'aperçu d'une fille de lot appartient à la fille :
    // l'état de la mère n'y touche pas.
    // Une ÉTAPE qui finit sans que l'état de la card change (un traitement à plusieurs étapes, ou
    // une card qui attend son tour dans un lot joué étape par étape) : l'aperçu AVANCE
    // (`viewer.advance`) — tant que la card est en vol ; finie, c'est son état qui le rejoue.
    function _cardStatusChanged(card) {
        const status = _cardShown(card);
        const steps = _cardStepsDone(card);
        const hosts = card && card.querySelectorAll ? card.querySelectorAll(PREVIEW_HOST) : [];
        Array.prototype.forEach.call(hosts, function (host) {
            if (_cardOf(host) !== card) return;
            const viewer = host._wamaFaces;
            if (!viewer) { mountCardFaces(host); return; }
            const stepped = host._wamaFacesSteps !== steps;
            host._wamaFacesSteps = steps;
            if (host._wamaFacesStatus !== status) {
                host._wamaFacesStatus = status;
                if (!viewer.following()) viewer.refresh();
            } else if (stepped && _isOpen(_cardStatus(card))) viewer.advance();
        });
    }

    // Auto : au chargement + sur toute mutation de la page (refreshCard remplace des nœuds,
    // les batchs se déplient…). Le déclencheur regarde si les nœuds AJOUTÉS portent (ou
    // contiennent) un hôte de preview, au lieu de re-scanner tout le document à chaque lot : sur
    // une page à fort brassage DOM et SANS card (filemanager et son arbre jstree, polling des
    // stats), chaque ajout de nœud déclenchait un `querySelectorAll` sur tout le document, pour
    // rien (2026-08-20, préalable au chargement global demandé par Fabien).
    function _holdsHost(n) {
        if (!n || n.nodeType !== 1) return false;
        return (n.matches && n.matches(PREVIEW_HOST)) ||
               (n.querySelector && !!n.querySelector(PREVIEW_HOST));
    }
    // Une card REMPLACÉE par son nouveau rendu serveur (le suivi d'une tâche la redemande à chaque
    // tour : `WamaApp.fetchCard` puis `replaceWith`, dans chaque app) garde SON aperçu (2026-12-07,
    // demande de Fabien : « la card clignote, l'aperçu de l'entrée se rafraîchit en boucle » — lot
    // #1990 du Reader, et déjà vu dans une autre app). Le nouveau rendu porte un hôte vierge à la même
    // adresse : il était monté à neuf, l'aperçu redemandé et redessiné à chaque tour. Ici, dans le
    // même tour de mutations (avant que la page ne se repeigne), l'hôte DÉJÀ MONTÉ de l'ancienne card
    // prend la place de l'hôte vierge — face montrée, onglet choisi, lecture en cours compris — et
    // l'état de la nouvelle card lui est rejoué s'il a changé (`_cardStatusChanged`). Aucune app
    // n'écrit rien : c'est la page qui voit le remplacement.
    function _mountedHostsIn(node, into) {
        if (!node || node.nodeType !== 1) return into;
        const found = node.matches && node.matches(PREVIEW_HOST) ? [node] : [];
        Array.prototype.push.apply(found, node.querySelectorAll ? node.querySelectorAll(PREVIEW_HOST) : []);
        found.forEach(function (h) {
            if (h._wamaFaces && !h.isConnected) into[h.getAttribute('data-card-preview')] = h;
        });
        return into;
    }
    function _keepMountedHosts(muts) {
        const removed = {};
        muts.forEach(function (m) {
            Array.prototype.forEach.call(m.removedNodes || [], function (n) { _mountedHostsIn(n, removed); });
        });
        if (!Object.keys(removed).length) return;
        const cards = new Set();
        Array.prototype.forEach.call(document.querySelectorAll(PREVIEW_HOST), function (fresh) {
            if (fresh._wamaFaces) return;
            const kept = removed[fresh.getAttribute('data-card-preview')];
            if (!kept) return;
            delete removed[fresh.getAttribute('data-card-preview')];
            fresh.replaceWith(kept);
            const card = _cardOf(kept);
            if (card) cards.add(card);
        });
        cards.forEach(_cardStatusChanged);
    }

    function _watchCardPreviews() {
        hydrateCardPreviews(document);
        try {
            new MutationObserver(function (muts) {
                _keepMountedHosts(muts);
                let added = false;
                for (let i = 0; i < muts.length; i++) {
                    const m = muts[i];
                    // L'état d'une card (`data-status`, que toutes les apps écrivent) a changé — ou le
                    // point d'état d'une de ses ÉTAPES (`data-s`, que `WamaApp.updateProcessRows`
                    // change en place pendant le traitement).
                    if (m.type === 'attributes') {
                        if (m.attributeName === 'data-s') {
                            if (m.oldValue !== m.target.getAttribute('data-s')) _cardStatusChanged(_cardOf(m.target));
                        } else if (m.oldValue !== _cardStatus(m.target)) _cardStatusChanged(m.target);
                        continue;
                    }
                    for (let j = 0; !added && m.addedNodes && j < m.addedNodes.length; j++) {
                        added = _holdsHost(m.addedNodes[j]);
                    }
                }
                if (added) hydrateCardPreviews(document);
            }).observe(document.body, { childList: true, subtree: true, attributes: true,
                                        attributeOldValue: true, attributeFilter: ['data-status', 'data-s'] });
        } catch (e) { /* très vieux navigateur (ou banc V8) : hydratation au chargement seulement */ }
    }

    // ════════════════════════════════════════════════════════════════════════════════════════
    // FACES d'un élément — communes au volet et à la visionneuse
    // ════════════════════════════════════════════════════════════════════════════════════════

    /** Les boutons de la bascule des faces, dans l'ordre CHRONOLOGIQUE : Entrée → faces des process
     *  du pipeline (`preview_utils._process_faces` : l'anonymizer « Détection », le transcriber
     *  « Résumé »…) → Pendant → Comparer → Sortie → ce qui MESURE la Sortie (`sides.after` :
     *  l'Évaluation contre la référence, 2026-10-13). Chaque bouton n'existe que si sa face existe.
     *  Pure (gardée en V8, `tests_preview_navigation`). */
    function faceButtons(d) {
        const s = (d && d.sides) || {};
        const out = [];
        if (s.has_input) out.push({ key: 'input', label: 'Entrée', icon: 'fa-right-to-bracket' });
        (s.faces || []).forEach(function (f) {
            out.push({ key: f.key, label: f.label, icon: f.icon || 'fa-layer-group' });
        });
        if (s.has_during || (d && d.side === 'during')) out.push({ key: 'during', label: 'Pendant', icon: 'fa-hourglass-half' });
        if (s.comparable && s.has_output) out.push({ key: 'compare', label: 'Comparer', icon: 'fa-left-right' });
        if (s.has_output) out.push({ key: 'output', label: 'Sortie', icon: 'fa-flag-checkered' });
        (s.after || []).forEach(function (f) {
            out.push({ key: f.key, label: f.label, icon: f.icon || 'fa-layer-group' });
        });
        return out;
    }

    /** La bascule des FACES — UNE construction pour le volet et la visionneuse (le volet en avait
     *  sa copie, sans Pendant, jusqu'au 2026-10-13). `d` = la face montrée ; `opts.go(face)` ouvre
     *  une face, `opts.compare()` lance Comparer ; `opts.compact` = la densité du volet, sinon celle
     *  de la visionneuse. null quand il n'y a pas deux faces entre lesquelles basculer.
     *
     *  Des ONGLETS posés AU-DESSUS du contenu (2026-10-14, demande de Fabien : l'aspect des
     *  anciennes modales du transcriber, sans revenir en arrière) — une rangée de boutons sous
     *  l'aperçu, qui débordait du volet (« Résumé » coupé, mesuré à 280 px). Quand les noms ne
     *  tiennent pas, la rangée se RESSERRE (`_fitFaceTabs`) : les onglets inactifs gardent leur
     *  icône, l'onglet actif garde son nom, le survol (ou le focus) montre le nom d'une icône. */
    function sidesBar(d, opts) {
        opts = opts || {};
        const buttons = faceButtons(d);
        if (buttons.length < 2) return null;
        const bar = document.createElement('div');
        bar.className = 'wama-face-tabs wama-preview-sides' + (opts.compact ? ' is-compact' : '');
        bar.setAttribute('role', 'tablist');
        buttons.forEach(function (f) {
            const active = f.key === d.side;
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'wama-face-tab' + (active ? ' is-active' : '');
            b.setAttribute('role', 'tab');
            b.setAttribute('aria-selected', active ? 'true' : 'false');
            b.setAttribute('aria-label', f.label);
            b.setAttribute('data-label', f.label);
            b.setAttribute('data-side', f.key);
            b.innerHTML = '<i class="fas ' + f.icon + '" aria-hidden="true"></i>'
                + '<span class="wama-face-tab-label">' + escapeHtml(f.label) + '</span>';
            b.addEventListener('click', function () {
                if (f.key === 'compare') { if (opts.compare) opts.compare(); }
                else if (opts.go) opts.go(f.key);
            });
            bar.appendChild(b);
        });
        _fitFaceTabs(bar);
        return bar;
    }

    /** Resserre la rangée d'onglets quand leurs noms ne tiennent pas dans sa largeur, et la
     *  desserre quand ils tiennent de nouveau (volet élargi, modale à tout l'écran) : `is-condensed`
     *  = icônes seules sauf l'onglet actif ; `is-scrolling` = même ainsi elle déborde, elle défile
     *  (l'onglet actif amené en vue). Mesuré à chaque changement de LARGEUR seulement : basculer
     *  les classes ne change pas la largeur de la rangée, donc pas de boucle. */
    function _fitFaceTabs(bar) {
        if (!window.ResizeObserver) return;
        let width = -1;
        new window.ResizeObserver(function () {
            const w = bar.clientWidth;
            if (!w || w === width) return;
            width = w;
            bar.classList.remove('is-condensed', 'is-scrolling');
            if (bar.scrollWidth <= w + 1) return;
            bar.classList.add('is-condensed');
            if (bar.scrollWidth <= w + 1) return;
            bar.classList.add('is-scrolling');
            const on = bar.querySelector('.is-active');
            if (on) bar.scrollLeft = Math.max(0, on.offsetLeft - (w - on.offsetWidth) / 2);
        }).observe(bar);
    }

    /** Les deux faces de Comparer : la RÉFÉRENCE déclarée par le serveur (`compare_base`, la
     *  dernière face qui montre l'entrée), sinon l'entrée — contre la sortie. Rend une promesse de
     *  {din, dout, baseLabel}, ou null si l'une manque. Commune au volet et à la visionneuse. */
    function compareFaces(base, sides) {
        const s = sides || {};
        const baseSide = s.compare_base || 'input';
        const baseLabel = baseSide === 'input' ? 'Entrée'
            : ((s.faces || []).filter(function (f) { return f.key === baseSide; })[0] || {}).label || baseSide;
        return Promise.all([_json(faceUrl(base, baseSide)), _json(faceUrl(base, 'output'))])
            .then(function (a) {
                const din = a[0], dout = a[1];
                return (din && dout && din.url && dout.url) ? { din: din, dout: dout, baseLabel: baseLabel } : null;
            });
    }

    // ── Aperçu « pendant » : ses VARIANTES (2026-10-04) ──────────────────────────────────────
    // L'adresse de la face PENDANT, avec la vue choisie — pure (gardée en V8, `tests_cap_from_js`).
    function duringUrl(baseUrl, variant) {
        const u = baseUrl + (baseUrl.indexOf('?') === -1 ? '?' : '&') + 'side=during';
        return variant ? u + '&variant=' + encodeURIComponent(variant) : u;
    }

    // Le bouton [Détection | Floutage] : une entrée par vue publiée, l'active en plein.
    function variantToggle(variants, active, onPick) {
        const bar = document.createElement('div');
        bar.className = 'btn-group btn-group-sm wama-preview-variants mt-1 w-100';
        (variants || []).forEach(function (v) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'btn py-0 px-2 flex-fill ' + (v.key === active ? 'btn-info' : 'btn-outline-info');
            b.textContent = v.label || v.key;
            b.setAttribute('data-variant', v.key);
            b.addEventListener('click', function () { onPick(v.key); });
            bar.appendChild(b);
        });
        return bar;
    }

    // ── Comparer : la SORTIE superposée à la RÉFÉRENCE, un curseur (2026-10-06) ──────────────
    // Commun au volet et à la modale (la modale juxtaposait deux vidéos ; Fabien : « une
    // superposition avec le slider comme dans le volet »). Images ou vidéos : le calque Sortie est
    // rogné depuis la gauche, les deux médias ont la même géométrie ; deux vidéos jouent ensemble,
    // commandées par la bande fine commune posée dessous (2026-12-03) ; la référence porte sa surcouche (détections dessinées).
    // Les deux vidéos SUIVENT un même axe (2026-11-05) : jusque-là la sortie suivait la référence,
    // recalée au-delà de 120 ms seulement — mesuré sur le banc de l'aperçu, une image d'écart
    // pouvait durer toute la lecture, et rester à l'arrêt.
    // `topLabel` : ce que montre le calque quand ce n'est pas la Sortie (deux versions d'une card).
    //
    // La LIGNE se glisse (2026-12-08, Fabien : « pouvoir la faire glisser directement à la souris,
    // sans avoir besoin d'utiliser le curseur ») : une poignée posée sur elle, seule partie du calque
    // qui capte le pointeur — un clic sur l'image reste à la référence (lecture / pause). Elle règle
    // le curseur, qui reste (clavier ; son retrait se décidera ensuite).
    // `compareSplitAt` : la part (%) de la référence que couvre le calque quand le pointeur est à
    // `x` (écran) sur la boîte `rect` du composant, bornée à [0, 100] ; null sans boîte mesurée.
    function compareSplitAt(x, rect) {
        const width = rect && rect.width;
        if (!width) return null;
        return Math.max(0, Math.min(100, (x - rect.left) / width * 100));
    }
    function compareView(inD, outD, baseLabel, topLabel) {
        const view = document.createElement('div');
        view.className = 'wama-compare-view';
        const wrap = document.createElement('div');
        wrap.className = 'wama-compare';
        // Les deux vidéos jouent ENSEMBLE : échappatoire de la lecture exclusive (wama-app-base).
        wrap.setAttribute('data-wama-multiplay', '');
        const isVideo = (inD.mime_type || '').indexOf('video/') === 0;
        const label = escapeHtml(baseLabel || 'Entrée');
        const over = escapeHtml(topLabel || 'Sortie');
        if (isVideo) {
            wrap.innerHTML =
                '<video class="wama-compare-base" src="' + escapeHtml(inD.url) + '" muted playsinline></video>' +
                '<div class="wama-compare-top"><video src="' + escapeHtml(outD.url) + '" muted playsinline></video></div>' +
                '<span class="wama-compare-badge in">' + label + '</span>' +
                '<span class="wama-compare-badge out">' + over + '</span>';
        } else {
            wrap.innerHTML =
                '<img class="wama-compare-base" src="' + escapeHtml(inD.url) + '" alt="' + label + '">' +
                '<div class="wama-compare-top"><img src="' + escapeHtml(outD.url) + '" alt="' + over + '"></div>' +
                '<span class="wama-compare-badge in">' + label + '</span>' +
                '<span class="wama-compare-badge out">' + over + '</span>';
        }
        view.appendChild(wrap);
        const range = document.createElement('input');
        range.type = 'range';
        range.min = 0; range.max = 100; range.value = 50;
        range.className = 'form-range wama-compare-range';
        range.step = 'any';                       // la ligne glissée ne saute pas d'un pour cent
        view.appendChild(range);
        const handle = document.createElement('span');
        handle.className = 'wama-compare-handle';
        handle.setAttribute('aria-hidden', 'true');   // le curseur est la commande au clavier
        wrap.appendChild(handle);
        const base = wrap.querySelector('.wama-compare-base');
        const top = wrap.querySelector('.wama-compare-top');
        const topMedia = top.querySelector('img, video');
        function sync() {
            topMedia.style.width = base.clientWidth + 'px';
            topMedia.style.height = base.clientHeight + 'px';
            top.style.width = range.value + '%';
            // La position de la LIGNE, que la feuille borne pour la poignée (`--wama-compare-at`) : son
            // bouton reste entier dans la référence, sans déborder au bord ni faire défiler l'hôte.
            wrap.style.setProperty('--wama-compare-at', range.value + '%');
        }
        base.addEventListener(isVideo ? 'loadedmetadata' : 'load', sync);
        range.addEventListener('input', sync);
        // Le pointeur par la brique commune (souris, stylet, doigt ; suivi hors de la poignée).
        if (window.WamaGestures) {
            window.WamaGestures.track(handle, {
                threshold: 0,
                start: function () { return { rect: wrap.getBoundingClientRect() }; },
                move: function (ev, ctx) {
                    const at = compareSplitAt(ev.clientX, ctx.rect);
                    if (at == null) return;
                    range.value = String(at);
                    sync();
                },
            });
        }
        // La taille de la référence change (plein écran, volet redimensionné) : le calque suit.
        if (window.ResizeObserver) new window.ResizeObserver(sync).observe(base);
        if (base.complete || (isVideo && base.readyState >= 1)) sync();
        const overlay = window.WamaPreviewOverlay;
        if (isVideo) {
            // Le calque ne capte aucun clic : celui qui tombe sur l'image va à la référence.
            const strip = _stripOn(playOnAxis(view, [{ el: base, opts: { toggle: true } }, { el: topMedia }]),
                                   VIDEO_STRIP_INLINE);
            if (strip) {
                // ⛶ comme sous toute vidéo de l'aperçu (2026-12-09 : Comparer n'en avait pas) —
                // la visionneuse à tout l'écran, Comparer gardé ; hors d'un élément, le navigateur.
                strip.tool('fa-expand', 'Tout l’écran', function () {
                    if (_fullViewer(view)) return;
                    if (document.fullscreenElement === view) document.exitFullscreen();
                    else if (view.requestFullscreen) view.requestFullscreen().catch(function () {});
                }).classList.add(FULL_TOOL);
                view.insertBefore(strip, range);
            }
            // Sans le transport : les contrôles natifs, sur les DEUX — le calque couvre ceux de la
            // référence sur toute la partie rognée, on voit les siens et on clique dessous.
            else [base, topMedia].forEach(function (m) { m.controls = true; });
        }
        if (inD.overlay && overlay) {
            overlay.attach(base, inD.overlay);
            const holder = base.parentNode;
            holder.style.display = 'block';
            wrap.insertBefore(holder, wrap.firstChild);
        }
        return view;
    }

    // Une card est-elle EN COURS (son `data-status`) ? Le volet a la card ; la modale la retrouve
    // par l'adresse d'aperçu de l'élément (`data-preview-url` commence par elle). « En cours » =
    // EN VOL, attente de VRAM comprise (`WamaApp.isOpenStatus`, l'ensemble du serveur) : entre deux
    // process, une card en attente de ressources n'est pas finie (2026-12-01).
    function _isOpen(status) {
        const App = window.WamaApp;
        return App && App.isOpenStatus ? App.isOpenStatus(status)
            : ['RUNNING', 'PROCESSING', 'AWAITING_RESOURCES'].indexOf(status) >= 0;
    }
    function isRunningCard(card) {
        return _isOpen(card && card.dataset && card.dataset.status);
    }
    function cardOfPreview(baseUrl) {
        const all = document.querySelectorAll('[data-preview-url]');
        for (let i = 0; i < all.length; i++) {
            if ((all[i].getAttribute('data-preview-url') || '').indexOf(baseUrl) === 0) {
                return all[i].closest ? all[i].closest('[data-status]') : null;
            }
        }
        return null;
    }

    // ── Suivre la face PENDANT (2026-10-06) : UN suiveur, pour le volet ET la modale ──────────
    // Il interroge `?side=during` (vue choisie gardée), ne rend que ce qui a CHANGÉ (sans quoi un
    // média partiel recréait son lecteur et redémarrait toutes les 1,3 s — 2026-08-13), et dit la
    // fin : élément plus en cours (`isRunning`), ou partiels retirés après en avoir montré. Une app
    // qui ne publie rien, ou une réponse en erreur : arrêt, sans fin annoncée (`onNone`). La modale en avait sa copie (2026-10-05,
    // retirée le lendemain à la question de Fabien « rien réinventé ? »).
    //   opts = { variant, isRunning(), onFrame(données), onEnd(données|null), every, host() }
    //   rend { stop(), choose(variante), alive() } — `alive` : il interroge encore (ni arrêté, ni
    //   fini, ni « rien à suivre »).
    // `host()` : l'élément où `onFrame` rend la face. Un son ou une vidéo qui GRANDIT y reprend, d'un
    // partiel au suivant, la position et l'état de lecture du précédent (`takeClock`/`giveClock`,
    // 2026-10-20) — chaque tour le faisait repartir de 0.
    function followDuring(baseUrl, opts) {
        opts = opts || {};
        const state = { variant: opts.variant || null, sig: '', stopped: false };
        // Boucle commune `WamaApp.Poller` : tour suivant après la réponse, pause en onglet caché.
        const poller = new window.WamaApp.Poller({
            urlTemplate: function () {
                if (opts.isRunning && !opts.isRunning()) { end(null); return null; }
                return duringUrl(baseUrl, state.variant);
            },
            interval: opts.every || 1300,
            immediate: true,
            maxFails: Infinity,
            // Une réponse HTTP en erreur dit « rien à suivre » (arrêt) ; une coupure réseau, un tour perdu.
            onError: function (id, err) { if (/^HTTP /.test((err && err.message) || '')) none(); },
            onData: function (id, d) {
                if (state.stopped) return;
                if (!d || !d.sides || !d.sides.during_capable) { none(); return; }   // ne publie rien
                // Rien de publié À CET INSTANT : pas encore, ou entre deux process (l'anonymizer retire
                // ses partiels entre la détection et le floutage). La fin se lit à l'état de l'élément
                // (`isRunning`) ; sans lui, la disparition des partiels après en avoir montré la dit.
                if (!d.sides.has_during) { if (!opts.isRunning && state.sig) end(d); return; }
                const sig = JSON.stringify([d.url || '', d.mime_type || '', (d.peaks || []).length,
                                            (typeof d.content === 'string') ? d.content.length : -1,
                                            d.variant || '', (d.variants || []).length]);
                if (sig === state.sig) return;
                state.sig = sig;
                const host = opts.host ? opts.host() : null;
                const clock = host ? takeClock(host, baseUrl, null) : null;
                if (opts.onFrame) opts.onFrame(d);
                if (clock) giveClock(host, clock, baseUrl);
            },
        });
        function stop() { state.stopped = true; poller.stop('during'); }
        function end(d) { stop(); if (opts.onEnd) opts.onEnd(d || null); }
        function none() { stop(); if (opts.onNone) opts.onNone(); }
        poller.start('during');
        return {
            stop: stop,
            choose: function (variant) { state.variant = variant; state.sig = ''; poller.poke('during'); },
            alive: function () { return !state.stopped; },
        };
    }

    // ── L'AFFICHEUR DE FACES d'un élément, dans N'IMPORTE QUEL hôte (2026-10-28) ─────────────────
    // Ce que le volet faisait seul, pour son hôte unique (`wama-inspector.js` jusqu'au 2026-10-28) :
    // la face par défaut (Sortie d'un élément fini, Entrée sinon), la face Pendant suivie tant qu'il
    // tourne puis la Sortie, la bascule des faces (`sidesBar`), Comparer (`compareFaces` +
    // `compareView`), la lecture reprise d'une face à l'autre (`takeClock`/`giveClock`) et le
    // double-clic vers la visionneuse (`openForCard`). Extrait pour l'échange de l'assistant
    // (Fabien : « intégrer la preview dans l'échange […] entrée/during/comparaison/sortie »), où
    // chaque ligne de job a le sien ; le volet l'emprunte — une seule construction. Depuis le
    // 2026-11-18, l'aperçu de chaque CARD aussi (`mountCardFaces`).
    //   opts = { compact, status() → l'état de l'élément ('RUNNING'…), card (les voisines de la
    //            visionneuse), sequence() → {urls, index, onMove(i)} (les voisines quand elles
    //            n'ont pas de card dans la page : les filles d'un lot dans l'échange, 2026-11-05),
    //            autoplay, pageGesture (le double-clic est celui de la page : une card),
    //            onShown(données), onEmpty() }
    //   rend { refresh(), advance(), show(face), open(), stop(), following() } — `refresh` rejoue la
    //   face par défaut, à appeler quand l'élément CHANGE d'état (un élément en attente qui démarre,
    //   ou qui finit) ; `advance`, quand une de ses ÉTAPES finit sans que lui ait fini ; `following`
    //   dit s'il suit la face Pendant.
    function faceViewer(host, baseUrl, opts) {
        opts = opts || {};
        _previewKeys(host);         // le clavier du magnéto, quand l'aperçu a la main
        // `turn` : la demande en cours. Une réponse qui arrive après une autre (un onglet quitté
        // pendant qu'il chargeait, une Entrée derrière le premier partiel) n'écrase plus la face.
        // `chosen` : la face montrée a été CHOISIE à la main (un onglet) — une étape qui finit ne
        // la remplace pas ; l'état de l'élément qui change la rend au choix par défaut (`refresh`).
        let during = null, clock = null, last = null, turn = 0, chosen = false, tabsBar = null;
        function status() { return (opts.status && opts.status()) || ''; }
        // Un hôte qui a quitté la page (fil de l'échange effacé) ne suit plus rien.
        function running() {
            return host.isConnected !== false && _isOpen(status());
        }
        function stopDuring() { if (during) { during.stop(); during = null; } }
        function open() {
            if (!last) return;
            try {
                const m = Object.assign({}, last);
                m._baseUrl = baseUrl; m.sides = last.sides; m.side = last.side;
                // Ce que tient l'aperçu (position, lecture, audio écouté) passe à la visionneuse.
                _openHeld(m, _heldBy(host, baseUrl), function (m) {
                    const walk = addressSequence(opts.sequence && opts.sequence(), m);
                    if (walk) openSequence(walk);
                    else openForCard(m, opts.card || null, 0);
                });
            } catch (err) { /* no-op */ }
        }
        // Double-clic sur l'aperçu → la visionneuse, sur la face montrée. Une vignette de la grille
        // l'ouvre déjà sur SON fichier (au clic), et un double-clic sur les onglets change de face.
        // Une CARD (`pageGesture`) garde le geste COMMUN de la page (`.wama-card-preview`), qui
        // laisse une app ouvrir son détail (`wama:card-expand`) : l'afficheur n'en pose pas un second.
        function attach(d) {
            last = d;
            if (!opts.pageGesture) {
                host.title = 'Double-clic : plein écran';
                host.ondblclick = function (e) {
                    if (e && e.target && e.target.closest
                        && e.target.closest('.wama-preview-tile, .wama-face-tabs, .wama-preview-variants')) return;
                    open();
                };
            }
            if (opts.onShown) opts.onShown(d);
        }
        // Les onglets des faces AU-DESSUS de l'aperçu ; changer de face arrête le suivi en direct.
        function sides(d) {
            const bar = sidesBar(d, {
                compact: !!opts.compact,
                go: function (side) {
                    chosen = true;
                    stopDuring();
                    clock = takeClock(host, baseUrl, clock);
                    _faceLoading(bar, host, side);
                    if (side === 'during') { turn++; follow(missing); }
                    else fetchSide(side, missing);
                },
                compare: function () {
                    chosen = true;
                    stopDuring();
                    clock = takeClock(host, baseUrl, clock);
                    _faceLoading(bar, host, 'compare');
                    compare(d.sides, missing);
                },
            });
            // La face demandée n'est pas venue : c'est dit, et celle d'avant reprend où elle en était.
            const missing = function () {
                _faceFailed(bar, host, d.side);
                giveClock(host, clock, baseUrl);
            };
            if (bar) host.insertBefore(bar, host.firstChild);
            tabsBar = bar;
        }
        // `failed` : un onglet qu'on vient de cliquer et qui ne vient pas le DIT, l'hôte garde sa face
        // (sans lui — la face par défaut —, `onEmpty` vide la zone).
        function fetchSide(side, failed) {
            const mine = ++turn;
            const nothing = function () {
                if (mine !== turn) return;
                if (failed) failed(); else if (opts.onEmpty) opts.onEmpty();
            };
            _json(faceUrl(baseUrl, side)).then(function (d) {
                if (mine !== turn) return;
                // une face à URL (média), à CONTENU inline (texte) OU à PICS (son en cours)
                if (!d || (!d.url && !d.content && !(d.peaks && d.peaks.length))) { nothing(); return; }
                d._baseUrl = baseUrl;      // une vignette de la grille ouvre l'élément sur son fichier
                // `latest` : le serveur dit la face qu'il a retenue ; sans réponse de sa part, l'Entrée.
                if (!d.side) d.side = side === 'latest' ? 'input' : side;
                renderInline(host, d, !!opts.autoplay);
                // Un son qu'on a DEMANDÉ dessine son onde sans attendre la lecture.
                if (failed) _wakeSound(host);
                giveClock(host, clock, baseUrl);
                sides(d);
                attach(d);
                // Hors de la chaîne : une zone qui ne se monte pas ne vide pas l'aperçu.
                try { mountTimeZone(host, host, d); } catch (e) { if (window.console) console.warn('[aperçu] zone temporelle', e); }
            }).catch(nothing);
        }
        // La face PENDANT : le suiveur commun ; à la fin du calcul, la SORTIE. Les VUES d'un même
        // instant (détections / floutage de l'anonymizer) sous l'aperçu, la vue choisie gardée.
        function follow(failed) {
            stopDuring();
            // DÉCLARÉ avant l'appel : la boucle commune lit son premier tour À LA CONSTRUCTION
            // (`immediate`), et un élément déjà fini y appelle `onEnd` avant que `followDuring` ne
            // rende — `const follower = …` le laissait alors en zone morte (« Cannot access
            // 'follower' before initialization », mesuré le 2026-11-19 sur la page de reader_01).
            let follower = null;
            follower = followDuring(baseUrl, {
                isRunning: running,
                // Fin du suivi : le calcul est fini → la Sortie. Encore en cours, c'est que la
                // surface ne publie rien (`sides.during_capable`) : ce qui est montré reste, et
                // la Sortie viendra du `refresh` de la fin (l'état de l'élément qui change).
                onEnd: function () {
                    if (during === follower) during = null;
                    if (host.isConnected !== false && !running()) fetchSide('output');
                },
                onNone: failed,                        // un onglet cliqué qui ne vient pas le dit
                host: function () { return host; },   // la lecture reprend d'un partiel au suivant
                onFrame: function (d) {
                    d._baseUrl = baseUrl;
                    if (!d.side) d.side = 'during';
                    turn++;                    // une Entrée encore en route n'écrase pas ce partiel
                    renderInline(host, d, false);
                    sides(d);
                    if (d.variants && d.variants.length > 1) {
                        host.appendChild(variantToggle(d.variants, d.variant, function (key) {
                            follower.choose(key);
                        }));
                    }
                    attach(d);
                },
            });
            during = follower;
        }
        // Comparer : la SORTIE rognée par le curseur, superposée à la référence.
        function compare(s, failed) {
            const mine = ++turn;
            s = s || { has_input: true, has_output: true, comparable: true };
            compareFaces(baseUrl, s).then(function (pair) {
                if (mine !== turn) return;
                if (!pair) { failed(); return; }
                _releaseHost(host);
                host.innerHTML = '';
                host.appendChild(compareView(pair.din, pair.dout, pair.baseLabel));
                giveClock(host, clock, baseUrl);
                sides({ side: 'compare', sides: s });
                // La face MONTRÉE est Comparer : la visionneuse ouverte d'ici s'ouvre sur Comparer
                // (2026-12-09, Fabien : « si je suis en comparer, ça me passe en sortie »). Le serveur
                // ne sert pas `side=compare` (`RESERVED_SIDES`) : l'adresse tenue est celle de la
                // Sortie, la face est dite à part (`_face`, lue par `_openHeld`).
                attach(Object.assign({}, pair.dout, { side: 'output', _baseUrl: baseUrl, sides: s,
                                                      _face: 'compare' }));
                // La zone temporelle de la RÉFÉRENCE (2026-12-08 : Comparer n'en avait aucune) :
                // ses pistes, sur l'axe que suivent les deux médias — sous la bande, comme partout.
                try { mountTimeZone(host, host, pair.din); } catch (e) { if (window.console) console.warn('[aperçu] zone temporelle', e); }
            }).catch(function () { if (mine === turn) failed(); });
        }
        function show(side) {
            if (side === 'during') follow(); else fetchSide(side);
        }
        // La face par défaut : la Sortie d'un élément fini ; d'un élément EN VOL, la face la plus
        // avancée qu'il porte à jour (`?side=latest` — sa dernière étape finie, l'Entrée tant
        // qu'aucune ne l'est ; 2026-12-24, `ROUTE §10.6` 4.5) ; l'Entrée sinon. Et la face Pendant
        // suivie si l'élément tourne (elle prend la place dès son premier partiel ; une app qui ne
        // publie rien garde ce qui est montré).
        function refresh() {
            chosen = false;
            stopDuring();
            fetchSide(status() === 'SUCCESS' ? 'output' : running() ? 'latest' : 'input');
            if (running()) follow();
        }
        // Une ÉTAPE de l'élément vient de finir, lui non : la face la plus avancée qu'il porte — la
        // face Pendant, si elle est suivie, reprend la main à son prochain partiel. Une face CHOISIE
        // à la main reste où elle est : seuls ses onglets se complètent (l'étape finie y a le sien).
        function advance() {
            if (!chosen) {
                // Un média écouté reprend, sur la face qui arrive, où il en était (comme d'un onglet
                // à l'autre).
                clock = takeClock(host, baseUrl, clock);
                fetchSide('latest');
                return;
            }
            const mine = turn;
            _json(faceUrl(baseUrl, 'latest')).then(function (d) {
                if (mine !== turn || !last || !d || !d.sides) return;
                if (tabsBar && tabsBar.parentNode === host) host.removeChild(tabsBar);
                last.sides = d.sides;
                sides({ side: last._face || last.side, sides: d.sides });
            }).catch(function () { /* les onglets restent ceux d'avant */ });
        }
        // `following` : un suiveur qui s'est ARRÊTÉ de lui-même (une surface qui ne publie rien :
        // `onNone`) ne suit plus rien — il restait tenu pour vivant, et l'état d'une telle card qui
        // changeait ne rejouait pas son aperçu (sa Sortie n'arrivait qu'au rechargement de la page ;
        // relevé le 2026-12-24).
        const api = { refresh: refresh, advance: advance, show: show, open: open, stop: stopDuring,
                      following: function () { return !!during && during.alive(); } };
        host._wamaFaceViewer = api;     // le ⛶ d'un média de l'hôte ouvre la visionneuse (`_fullViewer`)
        return api;
    }

    // ════════════════════════════════════════════════════════════════════════════════════════
    // GESTES qui ouvrent la visionneuse
    // ════════════════════════════════════════════════════════════════════════════════════════

    /** La face d'un élément à son adresse (`endpoint`), son adresse d'ÉLÉMENT jointe (`_baseUrl`,
     *  sans elle la visionneuse n'a pas ses faces). Un élément EN COURS qui publie son aperçu : la
     *  face qui se construit. Rejette si l'aperçu est indisponible. */
    function _fetchItem(endpoint) {
        const base = _itemAddress(endpoint);
        return fetch(endpoint)
            .then(function (response) {
                if (!response.ok) throw new Error('Preview unavailable');
                return response.json();
            })
            .then(function (data) {
                data._baseUrl = base;
                // Une ouverture SANS face suit ce qui se construit (« Pendant ») ; une face NOMMÉE par
                // l'adresse — celle que la card montrait au double-clic (`data-preview-url`) — est
                // gardée (2026-12-01, Fabien : « il faut que l'onglet suive »).
                const named = /[?&]side=/.test(String(endpoint));
                if (!named && data.sides && data.sides.has_during && data.side !== 'during') {
                    return _json(duringUrl(base, null)).then(function (d) {
                        if (d && d.side === 'during') { d._baseUrl = base; return d; }
                        return data;
                    });
                }
                return data;
            });
    }

    /**
     * Fetch a preview endpoint and show the viewer. Shared by the click trigger
     * (.preview-media-link) and the double-click trigger on card previews (.wama-card-preview).
     * Depuis une card : la séquence des cards de sa file (←/→, ↑/↓).
     */
    /** Ce que tient l'aperçu EN LIGNE `host` au moment où il ouvre la visionneuse (2026-11-19,
     *  Fabien : « l'aperçu ouvert en modale ne garde pas les sélections de l'aperçu de la card ») :
     *  sa position et sa lecture en cours (`takeClock`, qui l'arrête), et l'audio qu'écoute une
     *  partition. Ce que la visionneuse fait passer d'une face à l'autre (`_goSide`), de la card à
     *  elle. La face montrée, elle, passait déjà (`data-preview-url`). */
    function _heldBy(host, base) {
        host = _previewHolder(host, base);
        if (!host || !host.querySelector) return null;
        const scoreFace = host.querySelector('.wama-score-face');
        return { clock: takeClock(host, base, null), from: scoreFace ? (scoreFace.dataset.listened || '') : '',
                 host: host, base: base };
    }
    /** L'aperçu qui TIENT l'élément d'adresse `base` quand on ouvre depuis `el` : `el` s'il en est un,
     *  sinon l'aperçu de SA card pour le même élément — le nom du fichier d'entrée
     *  (`.preview-media-link`) ouvrait la même visionneuse sans rien de ce que tenait l'aperçu juste
     *  au-dessus (2026-12-09, Fabien). */
    function _previewHolder(el, base) {
        if (!el || !el.closest || el.matches(PREVIEW_HOST)) return el;
        const card = el.closest('[data-status]');
        const hosts = card ? card.querySelectorAll(PREVIEW_HOST) : [];
        for (let i = 0; i < hosts.length; i++) {
            if (hosts[i].closest('[data-status]') !== card) continue;          // celui d'une fille de lot
            if (_itemAddress(hosts[i].getAttribute('data-card-preview')) === base) return hosts[i];
        }
        return el;
    }
    // L'aperçu d'où la visionneuse a été ouverte : il RETROUVE à la fermeture ce qu'on y a fait
    // (position, sélection, boucle), s'il s'agit encore du même élément.
    let _modalSource = null;
    /** Ouvre la visionneuse sur `data` (`opener(data)`), ce que tenait l'aperçu repris. */
    function _openHeld(data, held, opener) {
        if (held && held.from && !data._fromSide) data._fromSide = held.from;
        opener(data);
        _modalSource = held && held.host ? { host: held.host, base: held.base } : null;
        if (held && held.clock) {
            _modalClock = held.clock;
            giveClock(_modalContainer(), held.clock, data._baseUrl);
        }
        // L'aperçu montrait COMPARER (`_face`) : la visionneuse, ouverte sur la Sortie, compare —
        // comme elle le fait en passant à une card voisine (`_navigate`). L'onglet suit de la card à
        // la visionneuse, puis à tout l'écran, qui est la même modale (2026-12-09).
        if (data._face === 'compare' && data._baseUrl && data.sides && data.sides.comparable) {
            const modal = document.getElementById('wamaMediaPreviewModal');
            if (modal) _modalCompare(modal, data._baseUrl, data.sides, _sub);
        }
    }

    function openPreview(endpoint, indicatorEl) {
        if (!endpoint) {
            console.warn('[MediaPreview] No preview URL specified');
            return;
        }
        if (indicatorEl) indicatorEl.style.opacity = '0.5';
        const held = _heldBy(indicatorEl, _itemAddress(endpoint));
        // La face que l'aperçu dit à part de son adresse (Comparer, `mountCardFaces`) — celle de
        // l'aperçu qui tient l'élément ; un lien qui NOMME sa face (le nom du fichier d'entrée,
        // `?side=input`) garde la sienne : c'est elle qu'on a cliquée.
        const holder = /[?&]side=/.test(String(endpoint)) ? indicatorEl : ((held && held.host) || indicatorEl);
        const face = holder && holder.getAttribute ? holder.getAttribute('data-preview-face') : null;
        _fetchItem(endpoint)
            .then(function (data) {
                if (face) data._face = face;
                const card = _cardOf(indicatorEl);
                _openHeld(data, held, function (d) {
                    if (card) openForCard(d, card, 0);
                    else showPreviewModal(d);
                });
            })
            .catch(function(err) {
                showPreviewError(err.message);
            })
            .finally(function() {
                if (indicatorEl) indicatorEl.style.opacity = '1';
            });
    }

    // ══ DÉLÉGATION, et non N liaisons — corrigé le 2026-09-06 ═══════════════════════════
    //
    // ⚠⚠ DÉFAUT RÉEL, trouvé par le scénario nocturne `<app>.processing` : l'aperçu MOURAIT
    // dès qu'une card était re-rendue. Les écouteurs étaient posés NŒUD PAR NŒUD à
    // `DOMContentLoaded` ; or le polling remplace la card entière quand son statut change —
    // c'est-à-dire précisément au moment où un résultat devient consultable. Le nouveau nœud
    // n'était lié par personne, et le double-clic ne faisait plus RIEN. Sans erreur, sans
    // journal.
    //
    // Trois apps s'en tiraient en rappelant `initMediaPreview()` après leur re-rendu
    // (anonymizer, enhancer, reader) ; **les neuf autres ne le faisaient pas**. Un mécanisme
    // dont la survie dépend de ce que chaque app pense à le ré-armer n'est pas un mécanisme
    // commun — c'est une convention, et une convention se perd. `queue-actions.js` documente
    // le remède en tête de fichier : UNE délégation posée sur le document, qui re-résout la
    // cible à chaque événement et se moque de savoir quand les nœuds ont été remplacés.
    //
    // Même famille que la sélection du drag&drop (`wama-queue-dnd.js::stateOf`), trouvée le
    // même jour : *tout ce qui s'accroche à une card doit survivre au rendu serveur.*
    let _delegated = false;

    function _delegate() {
        if (_delegated) return;
        _delegated = true;

        document.addEventListener('click', function (event) {
            const btn = event.target.closest('.preview-media-link');
            if (!btn) return;
            event.preventDefault();
            event.stopPropagation();
            openPreview(btn.dataset.previewUrl, btn);
        });

        // Le son d'une card ou du volet : posé sur un axe à son PREMIER départ (le lecteur commun
        // l'annonce, `wama:audio-started`, et se tait pour un son déjà sur un axe — une surface,
        // la visionneuse). Monter une file ne crée donc aucun axe.
        document.addEventListener('wama:audio-started', function (event) {
            const box = event.target;
            if (!box || !event.detail || (box.closest && box.closest('[' + AXIS_ATTR + ']'))) return;
            _soundOnAxis(box, event.detail.id);
        });

        document.addEventListener('dblclick', function (event) {
            const el = event.target.closest('.wama-card-preview');
            if (!el) return;
            event.preventDefault();
            event.stopPropagation();
            // Une VIGNETTE de la grille a déjà ouvert la visionneuse sur SON fichier au premier
            // clic : le double-clic ne la rouvre pas sur le premier.
            if (event.target.closest('.wama-preview-tile')) return;
            // L'app peut ouvrir SON détail (ex. modal de résultat transcriber)
            // en écoutant 'wama:card-expand' et en appelant preventDefault().
            const ev = new CustomEvent('wama:card-expand', {
                bubbles: true, cancelable: true,
                detail: { id: el.dataset.id || null, url: el.dataset.previewUrl || null, el: el }
            });
            const notHandled = el.dispatchEvent(ev);
            // Sinon (apps média) : overlay commun via data-preview-url.
            if (notHandled && el.dataset.previewUrl) {
                openPreview(el.dataset.previewUrl, el);
            }
        });
    }

    /**
     * Pose la délégation (une fois) et DÉCORE les aperçus présents (curseur, infobulle).
     *
     * Reste exporté et idempotent : trois apps l'appellent après leur re-rendu et doivent
     * continuer de fonctionner. Ce qu'elles gagnent est que ce rappel n'est plus NÉCESSAIRE
     * au comportement — il ne fait plus que rafraîchir la décoration.
     */
    function initMediaPreview() {
        _delegate();
        document.querySelectorAll('.wama-card-preview').forEach(function (el) {
            if (el.dataset.previewBound === '1') return;
            el.dataset.previewBound = '1';
            el.style.cursor = 'zoom-in';
            if (!el.title) el.title = 'Double-cliquez pour agrandir';
        });
    }

    // ════════════════════════════════════════════════════════════════════════════════════════
    // NAVIGATION — une séquence d'éléments, et les fichiers de l'élément montré
    // ════════════════════════════════════════════════════════════════════════════════════════

    /** Où mène un pas : `pos` = {index, count, sub, files} (élément montré sur `count`, fichier
     *  montré sur `files`), `dir` = ±1, `byCard` = d'élément en élément (↑/↓) plutôt que fichier par
     *  fichier (←/→). Rend {index, sub} — `sub` = -1 : le DERNIER fichier de l'élément d'arrivée
     *  (on recule : on arrive par la fin) —, ou null au bord. Sans séquence, ↑/↓ parcourent les
     *  fichiers. Pure (gardée en V8, `tests_preview_navigation`). */
    function stepTarget(pos, dir, byCard) {
        const count = pos.count || 1, files = pos.files || 1, sub = pos.sub || 0;
        if (count < 2) byCard = false;
        if (!byCard && files > 1) {
            const next = sub + dir;
            if (next >= 0 && next < files) return { index: pos.index, sub: next };
        }
        const index = pos.index + dir;
        if (count < 2 || index < 0 || index >= count) return null;
        return { index: index, sub: (dir < 0 && !byCard) ? -1 : 0 };
    }

    /** Les fichiers d'une sortie MULTIPLE montrés un par un (la visionneuse n'en montrait que le
     *  représentant). Comparer en porte aussi : la référence confrontée au fichier montré
     *  (2026-10-13 — Comparer prenait toujours le premier). */
    function _filesOf(data) {
        return (data && Array.isArray(data.files) && data.files.length > 1) ? data.files : null;
    }

    /** Le titre de Comparer : les DEUX fichiers confrontés (« source.jpg ↔ floutee.jpg ») — il
     *  gardait celui de la face d'avant, l'entrée ou « 4 fichiers » selon le chemin pris. Pure
     *  (gardée en V8, `tests_preview_navigation`). */
    function compareTitle(reference, output) {
        return ((reference && reference.name) || 'Entrée') + ' ↔ ' + ((output && output.name) || 'Sortie');
    }

    function _position() {
        const files = _filesOf(currentPreviewData);
        return { count: _seq ? _seq.count : 1, index: _seq ? _seq.index : 0,
                 sub: _sub, files: files ? files.length : 1 };
    }

    /** « 2 / 5 · fichier 3 / 4 » : l'élément dans la séquence, puis le fichier dans l'élément. */
    function _counterText(pos) {
        const parts = [];
        if (pos.count > 1) parts.push((pos.index + 1) + ' / ' + pos.count);
        if (pos.files > 1) parts.push((pos.count > 1 ? 'fichier ' : '') + (pos.sub + 1) + ' / ' + pos.files);
        return parts.join(' · ');
    }

    function _setSequence(seq) {
        _seq = (seq && seq.count > 1) ? seq : null;
        _navToken++;
    }

    /** La card d'un élément d'interface (un geste, l'hôte d'un aperçu), ou null. */
    function _cardOf(el) {
        return (el && el.closest) ? el.closest(CARD_SEL) : null;
    }

    /** La card d'un élément désigné par son adresse d'aperçu (le volet ne tient que l'adresse). */
    function _cardOfBase(base) {
        if (!base) return null;
        const all = document.querySelectorAll('[data-preview-url]');
        for (let i = 0; i < all.length; i++) {
            if ((all[i].getAttribute('data-preview-url') || '').indexOf(base) === 0) {
                const card = _cardOf(all[i]);
                if (card) return card;
            }
        }
        return null;
    }

    /** L'adresse d'aperçu d'une card : son aperçu de résultat, sinon son entrée. */
    function _cardPreviewUrl(card) {
        const el = card.querySelector('.wama-card-preview[data-preview-url]')
            || card.querySelector('.preview-media-link[data-preview-url]')
            || (card.matches('[data-preview-url]') ? card : card.querySelector('[data-preview-url]'));
        return el ? el.getAttribute('data-preview-url') : null;
    }

    /** L'élément d'une card — `{surface, pk}` de son aperçu commun, null si elle n'en a pas. */
    function cardElement(card) {
        const url = card && _cardPreviewUrl(card);
        return url ? elementOf(url) : null;
    }

    /** Les cards entre lesquelles navigue la visionneuse ouverte depuis `card` : celles de sa file,
     *  dans l'ordre de la page, qui ont un aperçu — ni celles qu'un FILTRE écarte
     *  (`.wama-f-hors-filtre`, comme les flèches du volet), ni celles d'un autre ONGLET (l'imager
     *  et l'enhancer ont une file par domaine). Une card d'un lot REPLIÉ reste joignable.
     *  Sa FILE d'abord (`[data-wama-queue]`) : disposée en briques (étape ④), elle a quitté son
     *  onglet pour la grille du centre. */
    function cardSequence(card) {
        const pane = card.closest('[data-wama-queue]') || card.closest('.tab-pane');
        const scope = pane || document;
        return Array.prototype.filter.call(scope.querySelectorAll(CARD_SEL), function (c) {
            if (c.closest('.wama-f-hors-filtre')) return false;
            if (window.WamaQueue && WamaQueue.masked && WamaQueue.masked(c)) return false;
            if (!pane && c.closest('.tab-pane:not(.active)')) return false;
            return !!_cardPreviewUrl(c);
        });
    }

    /** La card telle qu'elle est À PRÉSENT dans la page (le suivi la remplace entière quand son
     *  état change — on la retrouve par son identifiant). */
    function _liveCard(card) {
        if (!card || card.isConnected) return card;
        return document.querySelector('.wama-card[data-id="' + card.dataset.id + '"]:not(.is-batch)') || card;
    }

    /** La face d'une card voisine : la MÊME que celle qu'on regardait (le serveur replie sur
     *  l'entrée ou la sortie si elle n'existe pas là) ; Comparer → la sortie, comparée ensuite ;
     *  Pendant → la face que la card voisine MONTRE (son adresse d'aperçu nomme sa face depuis le
     *  2026-12-01 ; sans face nommée, sa face Pendant si elle en publie une — `_fetchItem`). */
    function _loadCard(card, face) {
        const live = _liveCard(card);
        return _loadAddress(live && _cardPreviewUrl(live), face);
    }

    /** La face d'un élément voisin désigné par son ADRESSE d'aperçu (une card fille d'un lot dans
     *  l'échange de l'assistant, qui n'a pas de card dans la page) — même règle que `_loadCard`. */
    function _loadAddress(url, face) {
        if (!url) return Promise.resolve(null);
        const base = _itemAddress(url);
        if (!face || face === 'during') return _fetchItem(url);
        return _json(faceUrl(base, face === 'compare' ? 'output' : face)).then(function (d) {
            if (!showable(d)) return _fetchItem(url);
            d._baseUrl = base;
            return d;
        });
    }

    /** La visionneuse d'un ÉLÉMENT ouvert depuis sa card : ←/→ et ↑/↓ passent aux cards voisines
     *  de la file ; `sub` = le fichier montré d'une sortie multiple. */
    function openForCard(data, card, sub) {
        const cards = card ? cardSequence(card) : [];
        const index = cards.indexOf(card);
        _setSequence(index >= 0 ? {
            count: cards.length, index: index, origin: index, cards: cards,
            load: function (i, face) { return _loadCard(cards[i], face); },
        } : null);
        _sub = sub || 0;
        _display(data);
    }

    /** La séquence de la visionneuse pour une suite d'ADRESSES d'aperçu (`{urls, index, onMove}`,
     *  les filles d'un lot dans l'échange de l'assistant, 2026-11-05) : `openSequence` chargeant le
     *  voisin par son adresse (`_loadAddress`), la face regardée gardée ; null pour moins de deux
     *  éléments — gardée en V8. */
    function addressSequence(seq, data) {
        if (!seq || !seq.urls || seq.urls.length < 2) return null;
        return { count: seq.urls.length, index: seq.index || 0, data: data, onMove: seq.onMove,
                 load: function (i, face) { return _loadAddress(seq.urls[i], face); } };
    }

    /** Une séquence chargée À LA DEMANDE (le gestionnaire de fichiers : un aperçu par fichier du
     *  dossier). `load(i)` rend la face du i-ème, ou sa promesse ; `onMove(i, face)` dit à
     *  l'appelant où l'on est. `data` = la face déjà en main pour `index`, sinon chargée. */
    function openSequence(opts) {
        _setSequence({ count: opts.count, index: opts.index || 0, load: opts.load, onMove: opts.onMove });
        _sub = 0;
        if (opts.data) { _display(opts.data); return; }
        Promise.resolve(opts.load(opts.index || 0)).then(function (d) { if (d) _display(d); });
    }

    /** Une liste de faces déjà en main (médiathèque, fichiers d'une grille sans élément). */
    function showPreviewModalWithNav(data, items, currentIndex) {
        items = items || [];
        _setSequence({ count: items.length, index: (typeof currentIndex === 'number') ? currentIndex : 0,
                       load: function (i) { return items[i]; } });
        _sub = 0;
        _display(data);
    }

    /** Un pas de navigation : un autre fichier du même élément, ou l'élément voisin (chargé, la
     *  face regardée gardée). Une réponse arrivée après un pas plus récent est ignorée. */
    function _navigate(dir, byCard) {
        const target = stepTarget(_position(), dir, byCard);
        if (!target) return;
        const modal = document.getElementById('wamaMediaPreviewModal');
        if (!_seq || target.index === _seq.index) {
            _sub = target.sub;
            if (currentPreviewData && currentPreviewData.side === 'compare') {
                if (modal) _showCompare(modal, currentPreviewData);    // le fichier suivant, comparé
            } else if (currentPreviewData) {
                _display(currentPreviewData);
            }
            return;
        }
        const seq = _seq;
        const face = currentPreviewData && currentPreviewData.side;
        seq.index = target.index;
        if (modal) updateNavigationUI(modal);
        const token = ++_navToken;
        Promise.resolve(seq.load(target.index, face)).then(function (d) {
            if (token !== _navToken || seq !== _seq || !d) return;
            const n = Array.isArray(d.files) ? d.files.length : 0;
            _sub = target.sub < 0 ? Math.max(0, n - 1) : 0;
            if (seq.onMove) seq.onMove(target.index, d);
            _display(d);
            if (face === 'compare' && modal && d._baseUrl && d.sides && d.sides.comparable) {
                _modalCompare(modal, d._baseUrl, d.sides, _sub);      // le fichier d'arrivée, comparé
            }
        }).catch(function () { /* l'élément voisin n'a pas d'aperçu : on reste sur celui-ci */ });
    }

    /** Refermée sur une AUTRE card que celle d'où on l'a ouverte, la visionneuse la désigne : le
     *  volet la sélectionne (`wama-inspector.js`), et ses flèches reprennent de là. */
    function _announceCard() {
        if (!_seq || !_seq.cards || _seq.index === _seq.origin) return;
        const card = _liveCard(_seq.cards[_seq.index]);
        if (card && card.isConnected) {
            card.dispatchEvent(new CustomEvent('wama:preview-card',
                { bubbles: true, detail: { id: card.dataset.id } }));
        }
    }

    /**
     * Le clavier de la visionneuse et de la surcouche plein écran : ←/→ fichier par fichier puis
     * élément voisin, ↑/↓ d'élément en élément, Échap ferme la surcouche. SEUL propriétaire de ces
     * touches quand la visionneuse est ouverte : c'est une COUCHE du clavier commun (`WamaKeys`,
     * `scope: 'layer'`, 2026-10-29) — ouverte, elle seule reçoit les frappes ; le volet et la file
     * n'en reçoivent aucune, et le gestionnaire de fichiers n'a plus les siennes (il détournait la
     * navigation d'une card vers ses fichiers — mesuré le 2026-10-13).
     */
    /** Les touches de la navigation PAR DÉFAUT, `{touche: action}` — celles que la brique déclare
     *  au registre (`surfaces.py`, `media_viewer.shortcuts`, tenues égales par `tests_surfaces`). */
    const VIEWER_KEYS = {
        'ArrowLeft': 'previous_file', 'ArrowRight': 'next_file',
        'ArrowUp': 'previous_card', 'ArrowDown': 'next_card',
    };
    /** Le PRÉRÉGLAGE de la visionneuse pour les touches qu'elle passe au magnéto (décision de
     *  Fabien, 2026-11-15) : pendant la lecture, ←/→ gardent un saut (5 s) et Maj six — un pas de
     *  1/30 s n'y sert à rien. DÉCLARÉ au registre (`media_viewer.part_keys`), servi par la page
     *  (`volet.page_controls_config`, bloc `wama-page-controls`) et lu ici à l'ouverture — la copie
     *  qui vivait ici est retirée (revérification du 2026-12-08). Sans le bloc : aucun préréglage,
     *  les touches du transport. */
    function viewerTransportPreset() {
        const source = document.getElementById('wama-page-controls');
        try {
            return ((JSON.parse(source.textContent).part_keys || {}).media_viewer || {}).media_transport || null;
        } catch (e) { return null; }
    }
    const VIEWER_MOVES = {
        previous_file: { dir: -1, byCard: false }, next_file: { dir: 1, byCard: false },
        previous_card: { dir: -1, byCard: true }, next_card: { dir: 1, byCard: true },
    };

    function viewerOpen() {
        const modal = document.getElementById('wamaMediaPreviewModal');
        return !!(document.getElementById('wamaFullscreenOverlay') || (modal && modal.classList.contains('show')));
    }

    // Le MAGNÉTO de la visionneuse (2026-11-05) : les touches de l'axe de ce qu'elle montre — Espace,
    // J/K/L, Début/Fin, Ctrl+Espace —, celles d'une surface du monde Data (`WamaAxis.keys`, le même
    // shuttle). ←/→ restent à la navigation à l'arrêt ; pendant la lecture elles sautent de 5 s
    // (`viewerTransportPreset` — sur une surface, elles font un pas de l'axe). Recréé quand
    // l'axe change (une autre face, un autre élément).
    let _viewerKeys = null;

    function _releaseViewerKeys() {
        if (_viewerKeys) { _viewerKeys.keys.release(); _viewerKeys = null; }
    }

    function _viewerTransport() {
        const axis = axisOf(_modalContainer());
        if (!axis || !axis.medias().length) { _releaseViewerKeys(); return null; }
        if (_viewerKeys && _viewerKeys.axis === axis) return _viewerKeys.keys;
        _releaseViewerKeys();
        const shuttle = window.WamaShuttle ? window.WamaShuttle.forAxis(axis) : null;
        // Sous le nom du TRANSPORT (2026-12-08, décision de Fabien : « les raccourcis appartiennent
        // aux briques fondamentales ») : la visionneuse CONTIENT le transport (`surfaces.py`,
        // `media_viewer.contains`), le réglage des touches d'un compte le suit donc jusqu'ici ; son
        // préréglage à elle passe d'abord (`part_keys` au registre, `viewerTransportPreset`).
        _viewerKeys = { axis: axis, keys: axis.keys({ shuttle: shuttle, preset: viewerTransportPreset() }) };
        return _viewerKeys.keys;
    }

    /** Le MAGNÉTO d'un aperçu posé DANS la page — card, volet, échange de l'assistant (2026-12-07,
     *  Fabien : « tous les raccourcis du transport utilisables dans n'importe quelle preview
     *  temporelle » ; J/K/L n'y répondaient pas, la bande fine montant le transport sans ses touches
     *  pour que dix cards ne se les disputent pas). Les touches de l'axe de ce qu'il montre — celles
     *  de la visionneuse et d'une surface (`axis.keys`, le même shuttle, la même table et ses
     *  surcharges) —, quand l'aperçu A LA MAIN : `scope: 'brick'` du clavier commun, le focus ou le
     *  dernier clic chez lui. De dix aperçus, seul celui qu'on vient de toucher répond ; ↑/↓ ne sont
     *  pas au magnéto, la file les garde. Une fois par hôte : il change de face, pas de clavier. */
    const _previewKeyHosts = [];

    function _previewKeys(host) {
        if (!window.WamaKeys || !window.WamaAxis || !host || host._wamaPreviewKeys) return;
        // Les hôtes partis de la page (card re-rendue, fil effacé) lâchent leur inscription ici.
        for (let i = _previewKeyHosts.length - 1; i >= 0; i--) {
            if (!_previewKeyHosts[i].isConnected) { _previewKeyHosts[i]._wamaPreviewKeys(); _previewKeyHosts.splice(i, 1); }
        }
        let held = null;            // {axis, keys} : le magnéto de l'axe montré, refait s'il change
        function transport() {
            // L'axe que tient la face, sinon celui du son du lecteur commun, posé à la frappe.
            const axis = _faceAxis(host);
            if (held && held.axis !== axis) { held.keys.release(); held = null; }
            if (!axis) return null;
            if (!held) {
                const shuttle = window.WamaShuttle ? window.WamaShuttle.forAxis(axis) : null;
                held = { axis: axis, keys: axis.keys({ shuttle: shuttle }) };
            }
            return held.keys;
        }
        const off = window.WamaKeys.register({ owner: 'media_transport', scope: 'brick', root: host,
                                               typing: ['Ctrl+Space'],
            handle: function (e) {
                // Une frappe qui n'est pas au magnéto ne pose aucun axe.
                if (!window.WamaKeys.action(e, 'media_transport', window.WamaAxis.TRANSPORT_KEYS)) return false;
                const keys = transport();
                return !!(keys && keys.handle(e));
            },
            up: function (e) { if (held) held.keys.up(e); },
        });
        host._wamaPreviewKeys = function () { off(); if (held) held.keys.release(); held = null; };
        _previewKeyHosts.push(host);
    }

    function setupKeyboardHandlers() {
        // Le banc V8 charge ce fichier sans le module.
        if (!window.WamaKeys) return;
        window.WamaKeys.register({ owner: 'media_viewer', scope: 'layer', open: viewerOpen, typing: ['Ctrl+Space'],
                                   handle: function (e) {
            const t = e.target;
            // Une saisie (champ, curseur de Comparer, zone éditable) garde ses touches.
            if (t && t.closest && t.closest('input, textarea, select, [contenteditable="true"]')
                && window.WamaKeys.combo(e) !== 'Ctrl+Space') return false;
            if (document.getElementById('wamaFullscreenOverlay') && e.key === 'Escape') {
                closeFullscreen();
                return true;
            }
            // L'ACTION de la frappe, lue à la table de la visionneuse (`WamaKeys.action`, 2026-11-14)
            // — sans ses modificateurs : la navigation les a toujours ignorés.
            const bare = { code: e.code, key: e.key };
            const move = VIEWER_MOVES[window.WamaKeys.action(bare, 'media_viewer', VIEWER_KEYS)];
            const transport = _viewerTransport();
            // Pendant la LECTURE, ←/→ sont au transport (décision de Fabien, 2026-11-12 : « ne
            // laisser que haut / bas pour la navigation lorsque le transport est en cours
            // d'utilisation ») ; ↑/↓ restent à la navigation ; à l'arrêt, les quatre naviguent.
            // Ce que le transport ne prend pas (un compte lui a retiré la touche) revient à la
            // navigation : la cascade, ici entre la visionneuse et ce qu'elle contient.
            if (move && !move.byCard && transport && _viewerKeys.axis.playing() && transport.handle(e)) {
                return true;
            }
            if (move) {
                _navigate(move.dir, move.byCard);
                return true;
            }
            return !!(transport && transport.handle(e));
        },
        // Le relâché d'une touche prise : au magnéto de ce qu'elle montre, comme l'appui.
        up: function (e) {
            const transport = _viewerKeys && _viewerKeys.keys;
            if (transport && transport.up) transport.up(e);
        } });
    }

    // ════════════════════════════════════════════════════════════════════════════════════════
    // VISIONNEUSE
    // ════════════════════════════════════════════════════════════════════════════════════════

    /** Une face seule, sans navigation. */
    function showPreviewModal(data) {
        _setSequence(null);
        _sub = 0;
        _display(data);
    }

    /** La face d'une sortie multiple réellement montrée : son fichier courant, qui garde l'élément
     *  (adresse, faces) pour la bascule et le plein écran. */
    function _shownFile(data) {
        const files = _filesOf(data);
        if (!files) return data;
        _sub = Math.min(Math.max(0, _sub), files.length - 1);
        return Object.assign({}, files[_sub], { _baseUrl: data._baseUrl, sides: data.sides, side: data.side });
    }

    /** Ce que montrait la visionneuse s'arrête et se libère avant d'être remplacé. */
    function _releaseContent(container) {
        if (!container) return;
        _faceArrived(container);
        _dropAxes(container);
        container.querySelectorAll('video, audio').forEach(function (m) { try { m.pause(); } catch (e) {} });
        if (window.WamaAudioPlayer) window.WamaAudioPlayer.destroy('modal-audio');
        _dropObjects(container);
    }

    function _display(data) {
        if (!showable(data)) {
            showPreviewError((data && data.error) || 'Aperçu indisponible pour cet élément');
            return;
        }
        // Une autre face que celle qui se CONSTRUIT : le suivi en direct s'arrête.
        if (!data._duringTick) _stopModalDuring();

        _modalTurn++;                  // une face demandée avant celle-ci ne la remplacera pas
        currentPreviewData = data;
        const shown = _shownFile(data);

        let modal = document.getElementById('wamaMediaPreviewModal');
        if (!modal) {
            modal = createPreviewModal();
            document.body.appendChild(modal);
        }

        const title = modal.querySelector('.modal-title');
        const container = modal.querySelector('.preview-container');
        const meta = modal.querySelector('.preview-meta');

        // Le nom entier au survol, s'il est coupé : brique commune `WamaFullText` (base.html).
        title.textContent = shown.name || data.name || 'Preview';
        // Le fichier montré, dans un nouvel onglet (les liens sous le PDF et le HTML, et « Ouvrir »
        // de la barre d'un texte, réunis ici le 2026-10-14).
        const open = modal.querySelector('.wama-preview-open');
        if (open) {
            open.hidden = !shown.url;
            open.href = shown.url || '#';
        }

        // La zone temporelle de la face d'avant part avec elle (ses minuteries comprises).
        _dropModalZone();
        // Clear previous content (keep nav buttons)
        _releaseContent(container);
        container.querySelectorAll(':scope > :not(.wama-preview-nav-btn)').forEach(function(el) { el.remove(); });
        _setKind(modal, viewerKind(shown));
        container.appendChild(buildPreviewContent(shown));
        // Un son : son onde par les pics que le serveur joint (comme le volet) — tout de suite, ou dès
        // qu'ils sont calculés.
        if (container.querySelector('#audioPlayer_modal-audio')) _drawSound(shown, 'modal-audio');
        // La ZONE TEMPORELLE de la face, sous le média, comme sous l'aperçu de la card (2026-12-01,
        // Fabien : elle manquait à la visionneuse et au plein écran) — sauf sur une face qui se
        // construit (`_duringTick` : son média change à chaque tour), et pas sur un AUTRE fichier
        // d'une face qui en montre plusieurs (`_shownFile` : ses marques et sa coupe sont celles du
        // fichier de la face — revérification du 2026-12-01). Hors de la chaîne : une zone qui ne
        // se monte pas ne vide pas la visionneuse.
        if (!data._duringTick && (shown === data || shown.url === data.url)) _modalTimeZone(modal, container, data);

        const metaParts = [];
        [shown, data].some(function (src) {
            if (!(src.duration || src.resolution || src.properties)) return false;
            if (src.duration) metaParts.push(_durationText(src.duration));
            if (src.resolution) metaParts.push(src.resolution);
            if (src.properties) metaParts.push(src.properties);
            return true;
        });
        meta.textContent = metaParts.join(' · ');

        // Les faces de l'élément (Entrée | … | Sortie), dans leur emplacement dédié.
        _renderModalSides(modal, data);
        _renderModalDownloads(modal, data);
        _syncFooter(modal);
        // La face PENDANT se suit EN DIRECT dans la modale comme dans le volet (2026-10-05,
        // demande de Fabien : voir les détections de l'anonymizer en grand pendant le traitement).
        if (data.side === 'during' && data._baseUrl && !data._duringTick) _startModalDuring(modal, data);

        updateNavigationUI(modal);
        // Si la surcouche plein écran (galeries) est ouverte, la synchroniser.
        syncFullscreenIfOpen(shown);

        // Mettre en pause les players inline
        if (window.WamaAudioPlayer) window.WamaAudioPlayer.pauseAll();

        // Ce qui a le focus DERRIÈRE la visionneuse le rend tout de suite : Bootstrap ne le met dans
        // la modale qu'après son animation, et entre-temps une flèche allait à l'élément d'où on l'a
        // ouverte — l'arbre du gestionnaire de fichiers (jsTree) déplaçait sa sélection derrière la
        // modale, et prenait la touche à la visionneuse (mesuré le 29/10, clavier commun).
        const behind = document.activeElement;
        if (behind && behind !== document.body && !modal.contains(behind) && behind.blur) behind.blur();
        // getOrCreateInstance : réutilise l'instance existante (évite l'empilement de backdrops)
        bootstrap.Modal.getOrCreateInstance(modal).show();
    }

    // ── Face PENDANT suivie en direct (2026-10-05) ─────────────────────────────────────────────
    // Par le suiveur COMMUN (`followDuring` : même adresse, même cadence que le volet, vue choisie
    // gardée, fin lue à l'état de la card). L'élément terminé → sa SORTIE, comme dans le volet.
    let _modalDuring = null;   // le suiveur en cours

    function _stopModalDuring() {
        if (_modalDuring) _modalDuring.stop();
        _modalDuring = null;
    }

    function _startModalDuring(modal, data) {
        _stopModalDuring();
        if (!window.WamaApp || !window.WamaApp.Poller) return;
        const base = data._baseUrl;
        const card = cardOfPreview(base);
        _modalDuring = followDuring(base, {
            variant: data.variant || null,
            isRunning: card ? function () { return isRunningCard(card); } : null,
            host: _modalContainer,
            onFrame: function (d) {
                d._baseUrl = base;
                d._duringTick = true;
                _display(d);
            },
            onEnd: function () {
                _json(faceUrl(base, 'output'))
                    .then(function (o) { if (o && o.side === 'output') { o._baseUrl = base; _display(o); } });
            },
        });
    }

    /** L'emplacement DÉDIÉ des bascules de la modale, hors de la zone qui défile (2026-10-13,
     *  demande de Fabien) : la barre des faces était posée en `position:absolute` DANS l'aperçu —
     *  elle recouvrait la barre d'outils du lecteur PDF, le haut d'un texte, et l'image ou la vidéo
     *  à tout l'écran. AU-DESSUS de l'aperçu depuis le 2026-10-14 : les faces sont des onglets.
     *  Visible seulement quand il porte une bascule. Une modale créée avant cette version (page
     *  restée ouverte) reçoit son emplacement à la volée. */
    function _sidesSlot(modal) {
        let slot = modal.querySelector('.wama-modal-sides-slot');
        if (!slot) {
            slot = document.createElement('div');
            slot.className = SLOT_CLASS;
            slot.style.cssText = SLOT_STYLE;
            const body = modal.querySelector('.modal-body');
            body.parentNode.insertBefore(slot, body);
        }
        return slot;
    }

    /** La NATURE de ce que montre la visionneuse — elle règle sa largeur et son fond (feuille) :
     *  `media` (image, vidéo, PDF, HTML, 3D) prend la place, `text` garde une largeur de lecture,
     *  `audio` reste étroit. Pure (gardée en V8, `tests_preview_navigation`). */
    function viewerKind(data) {
        const mime = String((data && data.mime_type) || '').toLowerCase();
        if (data && (data.side === 'compare' || data.versions)) return 'media';
        if (data && data.score) return 'media';           // une partition gravée prend la largeur
        if (mime.indexOf('audio/') === 0) return 'audio';
        if (/^(image|video|model)\//.test(mime) || mime === 'application/pdf' || mime.indexOf('text/html') === 0) return 'media';
        if (mime.indexOf('text/') === 0 || (data && typeof data.content === 'string')) return 'text';
        return 'media';
    }

    function _setKind(modal, kind) {
        modal.setAttribute('data-kind', kind);
        const dialog = modal.querySelector('.modal-dialog');
        dialog.classList.toggle('modal-xl', kind === 'media');
        dialog.classList.toggle('modal-lg', kind !== 'media');
    }

    /** Le pied (propriétés du fichier, téléchargements) se retire quand il n'a rien à dire. */
    function _syncFooter(modal) {
        _syncFullTools(modal);      // la face qu'on vient de rendre a sa bande : son ⛶ dit l'état
        const footer = modal && modal.querySelector('.modal-footer');
        if (!footer) return;
        const meta = footer.querySelector('.preview-meta');
        const downloads = footer.querySelector('.wama-preview-downloads');
        const said = (meta && meta.textContent.trim()) || (downloads && downloads.style.display !== 'none');
        footer.style.display = said ? '' : 'none';
    }

    function _syncSidesSlot(modal) {
        const slot = _sidesSlot(modal);
        slot.style.display = slot.children.length ? 'flex' : 'none';
    }

    /** La bascule des faces de la visionneuse (et de son plein écran) — la brique commune
     *  `sidesBar`, celle du volet. Il faut l'adresse de l'élément (`_baseUrl`) pour changer de
     *  face. Posée dans l'emplacement dédié (`_sidesSlot`). */
    function _renderModalSides(modal, data) {
        const slot = _sidesSlot(modal);
        const old = slot.querySelector('.wama-modal-sides');
        if (old) old.remove();
        const base = data._baseUrl, s = data.sides;
        const bar = base ? sidesBar(data, {
            go: function (side) { _goSide(base, s, side); },
            compare: function () { _modalCompare(modal, base, s); },
        }) : null;
        if (bar) {
            bar.classList.add('wama-modal-sides');
            slot.insertBefore(bar, slot.firstChild);
        }
        _renderModalVariants(modal, data);
    }

    /** Les TÉLÉCHARGEMENTS de l'élément, au pied de la visionneuse (là où la modale du
     *  transcriber avait « Télécharger TXT / SRT ») : les formats que l'app déclare, quelle que
     *  soit la face montrée. Rien sans élément (un fichier du gestionnaire, une galerie). */
    function _renderModalDownloads(modal, data) {
        const footer = modal.querySelector('.modal-footer');
        if (!footer) return;
        let holder = footer.querySelector('.wama-preview-downloads');
        if (!holder) {
            holder = document.createElement('div');
            holder.className = 'wama-preview-downloads';
            footer.appendChild(holder);
        }
        const list = (data.sides && data.sides.downloads) || [];
        holder.innerHTML = list.length ? '<i class="fas fa-download wama-preview-downloads-icon" title="Télécharger"></i>'
            + downloadsHtml(list) : '';
        holder.style.display = list.length ? '' : 'none';
    }

    // L'horloge de lecture de l'élément montré par la visionneuse (`takeClock`) : elle passe d'une
    // face à l'autre, jamais d'un élément à l'autre.
    let _modalClock = null;
    // La face demandée en dernier par la visionneuse (le `turn` de `faceViewer`).
    let _modalTurn = 0;
    // La zone temporelle de la face montrée par la visionneuse (`mountTimeZone`) : détruite à chaque
    // face, pour qu'une zone ne survive pas au média qu'elle suivait.
    let _modalZone = null;
    // La réserve de hauteur de cette zone (`_reserveZone`) : son observateur, arrêté avec elle.
    let _zoneReserve = null;

    /** La zone temporelle de la face `data` dans la visionneuse : dans son emplacement, SOUS
     *  l'aperçu (`.wama-modal-time-zone`, posé une fois), sur l'axe du média que montre `container`
     *  — pour une face (`_display`) comme pour Comparer (`_showCompare`, 2026-12-08 : il n'en avait
     *  aucune). Hors de la chaîne : une zone qui ne se monte pas ne vide pas la visionneuse. */
    function _modalTimeZone(modal, container, data) {
        let slot = modal.querySelector('.wama-modal-time-zone');
        if (!slot) {
            slot = document.createElement('div');
            slot.className = 'wama-modal-time-zone';
            container.insertAdjacentElement('afterend', slot);
        }
        try { _modalZone = mountTimeZone(container, slot, data); }
        catch (e) { if (window.console) console.warn('[visionneuse] zone temporelle', e); }
        _reserveZone(modal, slot);
    }

    /** La place de la zone, RÉSERVÉE à l'ouverture (2026-12-08, Fabien : « à l'ouverture de la
     *  modale de la preview, sa hauteur doit être adaptée à son contenu. Le scroll ne doit intervenir
     *  que si l'utilisateur a agrandi le contenu par geste volontaire ») : la hauteur de la zone,
     *  repliée ou dépliée comme elle s'ouvre, est ôtée de celle du média (`--wv-zone`, lue par
     *  `media-preview.css`) — elle la suit tant qu'elle se monte (pistes lues au serveur). Au premier
     *  geste DANS la zone, la réserve se fige : ce que l'utilisateur déplie fait défiler l'aperçu au
     *  lieu de rétrécir le média sous ses yeux. `slot` null : plus de zone, plus de réserve. */
    function _reserveZone(modal, slot) {
        const dialog = modal && modal.querySelector('.modal-dialog');
        if (!dialog) return;
        if (_zoneReserve) { _zoneReserve.stop(); _zoneReserve = null; }
        if (!slot) { dialog.style.removeProperty('--wv-zone'); return; }
        let frozen = false;
        const set = function () {
            if (!frozen) dialog.style.setProperty('--wv-zone', zoneReserve(slot.offsetHeight) + 'px');
        };
        const freeze = function () { frozen = true; };
        const observer = window.ResizeObserver ? new window.ResizeObserver(set) : null;
        if (observer) observer.observe(slot);
        slot.addEventListener('pointerdown', freeze, true);
        slot.addEventListener('keydown', freeze, true);
        set();
        _zoneReserve = { stop: function () {
            if (observer) observer.disconnect();
            slot.removeEventListener('pointerdown', freeze, true);
            slot.removeEventListener('keydown', freeze, true);
        } };
    }

    /** La réserve en px pour une zone haute de `height` (0 sans zone, jamais négative). */
    function zoneReserve(height) {
        return Math.max(0, Math.round(Number(height) || 0));
    }

    /** La zone de la face quittée : détruite, et sa réserve rendue au média. */
    function _dropModalZone() {
        if (_modalZone) { _modalZone.destroy(); _modalZone = null; }
        _reserveZone(document.getElementById('wamaMediaPreviewModal'), null);
    }

    function _modalContainer() {
        const modal = document.getElementById('wamaMediaPreviewModal');
        return modal && modal.querySelector('.preview-container');
    }

    /** L'onglet `side` de la visionneuse CHARGE (`_faceLoading`, comme dans une card) ; rend
     *  `{current(), failed()}` : est-ce encore la face attendue, et le dire si elle ne vient pas. */
    function _modalLoading(side) {
        const modal = document.getElementById('wamaMediaPreviewModal');
        const bar = modal && modal.querySelector('.wama-modal-sides'), stage = _modalContainer();
        const back = (currentPreviewData && currentPreviewData.side) || 'input', mine = ++_modalTurn;
        _faceLoading(bar, stage, side);
        const current = function () { return mine === _modalTurn; };
        return { current: current, failed: function () {
            if (!current()) return;
            _faceFailed(bar, stage, back);
            if (_modalClock) giveClock(stage, _modalClock, _modalClock.base);
        } };
    }

    function _goSide(base, sides, side) {
        const container = _modalContainer();
        _modalClock = takeClock(container, base, _modalClock);
        // Ce qu'on ÉCOUTAIT (2026-11-15) : la face audio quittée, ou la version écoutée d'une face
        // partition — la face suivante, une partition, continue sur le même audio.
        const scoreFace = container && container.querySelector('.wama-score-face');
        const from = scoreFace ? scoreFace.dataset.listened : (currentPreviewData && currentPreviewData.side);
        const load = _modalLoading(side);
        _json(faceUrl(base, side)).then(function (nd) {
            if (!load.current()) return;
            if (!nd || !showable(nd)) { load.failed(); return; }
            nd._baseUrl = base;
            nd._fromSide = from || '';
            nd.sides = nd.sides || sides;
            // De Comparer (ou de la Sortie) vers la Sortie : le MÊME fichier ; ailleurs, le premier.
            if (side !== 'output') _sub = 0;
            _display(nd);
            giveClock(_modalContainer(), _modalClock, base);
        }).catch(load.failed);
    }

    /** Les VUES publiées pendant le traitement (l'anonymizer : Détection | Floutage) — la barre
     *  COMMUNE `variantToggle`, posée À PART sous celle des faces : une vue de la face Pendant
     *  n'est pas une face (la face « Détection » porte le même nom). */
    function _renderModalVariants(modal, data) {
        const slot = _sidesSlot(modal);
        let holder = slot.querySelector('.wama-modal-variants');
        const variants = data.side === 'during' ? (data.variants || []) : [];
        if (variants.length < 2) {
            if (holder) holder.remove();
            _syncSidesSlot(modal);
            return;
        }
        if (!holder) {
            holder = document.createElement('div');
            holder.className = 'wama-modal-variants';
            slot.appendChild(holder);          // SOUS la barre des faces, dans le même emplacement
        }
        holder.innerHTML = '';
        holder.appendChild(variantToggle(variants, data.variant, function (key) {
            if (_modalDuring) _modalDuring.choose(key);
        }));
        _syncSidesSlot(modal);
    }

    /** Comparer dans la modale et son plein écran : la SORTIE superposée à la référence, un
     *  curseur — la fabrique COMMUNE `compareView`, sur les faces de `compareFaces` (celles du
     *  volet). La modale juxtaposait deux médias jusqu'au 2026-10-06 (Fabien : « une
     *  superposition avec le slider »). Une sortie MULTIPLE est comparée fichier par fichier
     *  (2026-10-13) : `sub` = le fichier montré au clic (par défaut celui de la vue courante) ;
     *  ←/→ passent aux autres fichiers EN RESTANT dans Comparer, puis à la card voisine. */
    function _modalCompare(modal, base, s, sub) {
        _modalClock = takeClock(_modalContainer(), base, _modalClock);
        const load = _modalLoading('compare');
        compareFaces(base, s).then(function (pair) {
            if (!load.current()) return;
            if (!pair) { load.failed(); return; }
            const files = _filesOf(pair.dout);
            _sub = files ? Math.min(Math.max(0, sub == null ? _sub : sub), files.length - 1) : 0;
            _showCompare(modal, { side: 'compare', sides: s, _baseUrl: base,
                                  files: files || undefined, _pair: pair });
            giveClock(_modalContainer(), _modalClock, base);
        }).catch(load.failed);
    }

    /** Rend Comparer pour la face `face` (ses deux faces chargées, `_pair`) sur le fichier `_sub`. */
    function _showCompare(modal, face) {
        const container = modal.querySelector('.preview-container');
        const pair = face._pair;
        if (!container || !pair) return;
        const files = _filesOf(face);
        const output = files ? Object.assign({}, pair.dout, files[_sub]) : pair.dout;
        _stopModalDuring();
        // La zone temporelle de la face d'avant part avec elle, comme à `_display`.
        _dropModalZone();
        _releaseContent(container);
        Array.prototype.forEach.call(container.querySelectorAll(':scope > :not(.wama-preview-nav-btn)'),
            function (el) { el.remove(); });
        _setKind(modal, 'media');
        const view = compareView(pair.din, output, pair.baseLabel);
        view.classList.add('wama-modal-compare');
        container.appendChild(view);
        // Celle de la RÉFÉRENCE, sur l'axe que suivent les deux médias (comme dans une card).
        _modalTimeZone(modal, container, pair.din);
        currentPreviewData = face;
        modal.querySelector('.modal-title').textContent = compareTitle(pair.din, output);
        const open = modal.querySelector('.wama-preview-open');
        if (open) open.hidden = true;           // deux fichiers confrontés : aucun à ouvrir seul
        // Le pied disait les propriétés de la face d'AVANT : il se tait plutôt que de mentir.
        const meta = modal.querySelector('.preview-meta');
        if (meta) meta.textContent = '';
        _syncFooter(modal);
        _renderModalSides(modal, face);
        updateNavigationUI(modal);
    }

    /** Les natures de texte qui se lisent en police à chasse fixe (colonnes, code) ; tout autre
     *  texte (transcription, description, markdown) se lit en police de texte. */
    const CODE_TEXT = /^text\/(csv|tab-separated-values|x-|xml|javascript|css)|json/;

    /** Une face TEXTE dans son cadre (2026-10-14, l'aspect des anciennes modales de résultat du
     *  transcriber et du describer) : une barre (le nombre de mots, Copier) et un corps qui défile
     *  seul, à la hauteur que laisse l'écran. Le corps est le texte NU (`<pre>`), le HTML mis en
     *  forme par le serveur (`ProcessSpec.result_format`, neutralisé à la source par
     *  `docs_catalog.render_markdown`) ou le dessin d'un résultat STRUCTURÉ (`_structured` :
     *  rapport de cohérence, tours de parole, évaluation). Copier garde le texte d'origine.
     *  Remplace deux branches à styles en ligne (fond #1e1e1e, 13 px, 65vh). */
    function _textPane(data, mimeType) {
        const pane = document.createElement('div');
        pane.className = 'wama-text-pane';

        const toolbar = document.createElement('div');
        toolbar.className = 'wama-text-toolbar';
        // Le nombre de mots de la face (les onglets des anciennes modales de résultat le portaient).
        const words = document.createElement('span');
        words.className = 'wama-preview-words';
        const setWords = (text) => {
            words.textContent = wordsLabel(text);
            words.style.display = words.textContent ? '' : 'none';
        };
        setWords('');
        const copyBtn = document.createElement('button');
        copyBtn.type = 'button';
        copyBtn.className = 'wama-text-action';
        const copyLabel = '<i class="fas fa-copy" aria-hidden="true"></i><span>Copier</span>';
        copyBtn.innerHTML = copyLabel;
        toolbar.appendChild(words);
        toolbar.appendChild(copyBtn);

        const drawn = _structured(data, false);
        const formatted = !drawn && typeof data.html === 'string';
        const body = document.createElement((formatted || drawn) ? 'div' : 'pre');
        body.className = 'wama-text-body'
            + (drawn ? ' is-structured' : formatted ? ' wama-result-formatted' : ' is-plain')
            + (!drawn && !formatted && CODE_TEXT.test(mimeType || '') ? ' is-code' : '');
        body.textContent = 'Chargement…';

        // Le TEXTE de la face — celui d'origine pour un résultat mis en forme ou dessiné — : ce que
        // Copier copie et ce qu'Écouter lit.
        const textOf = () => (formatted || drawn) ? data.content : body.textContent;
        // Le geste commun (`WamaApp.copyText`) : la coche, le repli hors https, l'échec dit.
        copyBtn.addEventListener('click', () => {
            window.WamaApp.copyText(textOf(), copyBtn);
        });
        // « Écouter » (2026-11-18, Fabien : « rajouter dans la preview commune une lecture via le
        // service de vocalisation, avec un bouton de lecture à côté du bouton copier ») : LA voix
        // commune (`WamaAssistantVoice.speak`, montée par `base.html` sur toute page) — la voix et le
        // modèle du compte, le texte préparé par le serveur (`text_for_speech`), lue même en muet :
        // c'est un geste explicite (`force`, la règle du bouton « Écouter » d'un message de
        // l'assistant). Pendant SA lecture, le bouton l'arrête, puis la relance du début : le geste
        // commun de la voix (`bindListenButton`), le même que sous un message de l'assistant.
        // Toute face texte de toute app en profite : transcription, résumé, description, document
        // lu, traduction.
        const voice = window.WamaAssistantVoice;
        const listenBtn = voice && voice.bindListenButton ? document.createElement('button') : null;
        if (listenBtn) {
            listenBtn.type = 'button';
            listenBtn.className = 'wama-text-action';
            listenBtn.innerHTML = '<i class="fas fa-volume-up" aria-hidden="true"></i><span>Écouter</span>';
            voice.bindListenButton(listenBtn, textOf, { title: 'Lire ce texte à voix haute' });
            toolbar.appendChild(listenBtn);
        }

        pane.appendChild(toolbar);
        pane.appendChild(body);

        if (drawn) {
            body.textContent = '';
            body.appendChild(drawn);
            setWords(_structuredWords(data));
        } else if (formatted) {
            body.innerHTML = data.html;
            setWords(data.content);
        } else if (typeof data.content === 'string') {
            // Texte servi inline (sortie/entrée texte, docx/odt/rtf extrait) — pas de fetch
            body.textContent = data.content;
            setWords(data.content);
        } else if (data.url) {
            fetch(data.url)
                .then(r => r.ok ? r.text() : Promise.reject(r.status))
                .then(text => { body.textContent = text; setWords(text); })
                .catch(err => { body.textContent = `Erreur lors du chargement (${err}).`; });
        } else {
            body.textContent = data.error ? `Aperçu indisponible : ${data.error}` : 'Aperçu indisponible.';
        }
        copyBtn.hidden = !(typeof data.content === 'string' || data.url);
        if (listenBtn) listenBtn.hidden = copyBtn.hidden;
        return pane;
    }

    // ── La face PARTITION (2026-11-15, demande de Fabien : « on lance la lecture, on bascule sur la
    // partition, la lecture se poursuit sans s'arrêter, montrant le défilement de la partition avec
    // les notes jouées comme dans la page d'édition ») ─────────────────────────────────────────────
    // Ce que le serveur dit d'une partition (`preview_utils._score_face`) : son texte, les audios de
    // l'élément et celui dont elle est TIRÉE (`follows`), la page qui l'édite, les scripts à charger.
    // La face monte les BRIQUES de la page d'édition (2026-11-16, Fabien : « on ne laisse pas deux
    // fonctionnements parallèles ») par le noyau des surfaces (`WamaSurface.view`) : la partition
    // (`score_view`, en lecture seule — gravure, notes jouées, calage, lectures MIDI, export) et le
    // transport (`media_transport` — le choix « Écouter », le rendu MIDI, le lecteur commun) — sur
    // l'axe de la face, qui reçoit le temps de la face d'avant.

    function _scoreFace(data) {
        const sc = data.score;
        const face = document.createElement('div');
        face.className = 'wama-score-face';
        const tools = document.createElement('div');
        tools.className = 'wama-score-face-tools';
        // Les outils des briques (ce qu'on écoute, puis ceux de la partition), avant ceux de la face.
        const listenTools = document.createElement('span');
        const scoreTools = document.createElement('span');
        const transportHost = document.createElement('div');
        const stage = document.createElement('div');
        stage.className = 'wama-score-face-stage';
        stage.textContent = 'Chargement de la partition…';
        const source = document.createElement('pre');
        source.className = 'wama-text-body is-plain is-code wama-score-face-source';
        source.textContent = sc.abc;
        source.hidden = true;
        face.append(tools, transportHost, stage, source);
        // L'axe de la face : il reçoit le temps de la face d'avant (`giveClock`) avant même que le
        // transport y attache son lecteur, qui part alors au temps de l'axe.
        const axis = playOnAxis(face, []);

        // Ce qu'on écoute d'abord : l'audio de la face d'où l'on vient, sinon celui dont la
        // partition est tirée, sinon le premier ; les lectures MIDI, la partition les ajoute.
        // Quand la page d'édition s'ouvre sur l'élément (`sc.page`, 2026-11-18 — Fabien : « il faut
        // réutiliser tous les mécanismes de resynchro de la page ») : SES versions de l'audio, son
        // rôle et son adresse de données, donc son calage (repères, sinon attaques de l'audio
        // écouté) ; une face (Entrée, Sortie) y est la version qui montre le même fichier.
        const page = sc.page || {};
        const role = page.role || 'audio';
        const sideKey = function (side) {
            return page.keys && Object.prototype.hasOwnProperty.call(page.keys, side) ? page.keys[side] : side;
        };
        const audios = (page.role ? page.sources : sc.audios || []).map(function (a) {
            return { key: a.key, label: 'Audio — ' + a.label, url: a.url, peaks: a.peaks, axis_of: a.axis_of };
        });
        const keys = audios.map(function (a) { return a.key; });
        const playable = function (key) {
            return key != null && (keys.indexOf(key) >= 0 || (key === '' && !!page.read));
        };
        const follows = sc.follows ? sideKey(sc.follows) : '';
        const from = data._fromSide ? sideKey(data._fromSide) : null;
        const listened = playable(from) ? from
            : (sc.follows && playable(follows) ? follows : (keys[0] || ''));
        // La face (Entrée, Sortie) d'une version, quand elle en est une : ce qui passe d'une face à
        // l'autre (`_goSide`).
        const sideOf = function (key) {
            const side = Object.keys(page.keys || {}).filter(function (s) { return page.keys[s] === key; })[0];
            return side || key;
        };
        face.dataset.listened = sideOf(listened);

        const sourceBtn = document.createElement('button');
        sourceBtn.type = 'button';
        sourceBtn.className = 'btn btn-sm btn-outline-secondary';
        sourceBtn.innerHTML = '<i class="fas fa-code" aria-hidden="true"></i> Source ABC';
        sourceBtn.setAttribute('aria-pressed', 'false');
        sourceBtn.addEventListener('click', function () {
            const showing = source.hidden;
            source.hidden = !showing;
            stage.hidden = showing;
            sourceBtn.setAttribute('aria-pressed', String(showing));
            sourceBtn.classList.toggle('active', showing);
        });
        const status = document.createElement('span');
        status.className = 'small text-body-secondary';
        tools.append(listenTools, scoreTools, sourceBtn);
        if (sc.edit_url) {
            const edit = document.createElement('a');
            edit.className = 'btn btn-sm btn-outline-primary';
            edit.href = sc.edit_url;
            edit.innerHTML = '<i class="fas fa-pen" aria-hidden="true"></i> Éditer';
            edit.title = 'Ouvrir la page d’édition de la partition';
            tools.appendChild(edit);
        }
        tools.appendChild(status);

        // Les feuilles des briques montées (le transport) : celles de la page des surfaces.
        (sc.styles || []).forEach(function (href) { window.WamaApp.loadStyle(href); });
        window.WamaApp.loadScripts(sc.scripts).then(function () {
            if (!face.isConnected && !document.body.contains(face)) return;     // face déjà remplacée
            stage.textContent = '';
            const reads = { score: sc.abc };
            if (page.read) reads[role] = page.read;
            const sources = {}, chosen = {};
            if (audios.length) sources[role] = audios;
            if (listened) chosen[role] = listened;
            const ctx = window.WamaSurface.view({
                config: { pk: sc.pk, sound_banks: sc.sound_banks, data_url: page.data_url || '' },
                reads: reads,
                sources: sources,
                chosen: chosen,
                axis: axis,
                hostKeys: true,                 // la visionneuse donne les touches du temps à l'axe
                status: function (text) { status.textContent = text || ''; },
                slots: [
                    { brick: 'media_transport', body: transportHost, head: listenTools,
                      options: { role: role } },
                    { brick: 'score_view', body: stage, head: scoreTools,
                      options: { role: 'score', media: role, follows: follows } },
                ],
            });
            // Ce qu'on écoute passe à la face suivante (`_goSide`).
            ctx.on('source', function (p) { if (p && p.role === role) face.dataset.listened = sideOf(p.key); });
            // Aucun audio : la première lecture MIDI d'office, plutôt qu'un lecteur muet.
            const first = !listened && !reads[role] && (ctx.sources()[role] || [])[0];
            if (first) ctx.setSource(role, first.key);
        }).catch(function (e) {
            stage.textContent = 'Partition non gravée : ' + (e && e.message || e);
        });
        return face;
    }

    // ── Les BRIQUES qu'un onglet monte (2026-11-19, décision de Fabien : « pas d'objection pour
    // ouvrir la preview en écriture là où c'est justifié ») ────────────────────────────────────────
    // Ce que le serveur dit de l'onglet d'une étape dont la page d'édition pose aussi des briques
    // (`preview_utils._brick_face`, `BrickSlot.face`) : lesquelles, la route de données de la page,
    // leurs scripts. Le noyau des surfaces les monte (`WamaSurface.view` avec `edit`) : elles lisent
    // l'élément comme dans la page (`?only=face`), écrivent ses réglages et lancent ses étapes par
    // les gestes de la page ; le transport joue sur l'axe de l'onglet ce qu'elles font entendre. Le
    // mixeur des pistes séparées du composer, dans l'onglet « Pistes séparées ».
    function _bricksFace(data) {
        const b = data.bricks;
        const face = document.createElement('div');
        face.className = 'wama-score-face wama-bricks-face';
        const tools = document.createElement('div');
        tools.className = 'wama-score-face-tools';
        const listenTools = document.createElement('span');
        const status = document.createElement('span');
        status.className = 'small text-body-secondary';
        tools.append(listenTools, status);
        const transportHost = document.createElement('div');
        const stage = document.createElement('div');
        stage.className = 'wama-bricks-face-stage';
        stage.textContent = 'Chargement…';
        face.append(tools, transportHost, stage);
        const axis = playOnAxis(face, []);

        (b.styles || []).forEach(function (href) { window.WamaApp.loadStyle(href); });
        window.WamaApp.loadScripts(b.scripts).then(function () {
            return fetch(b.data_url + '?only=face', { credentials: 'same-origin' })
                .then(window.WamaApp.jsonOrExplain);
        }).then(function (res) {
            if (!face.isConnected && !document.body.contains(face)) return;     // face déjà remplacée
            if (!res || res.error) throw new Error((res && res.error) || 'réponse vide');
            stage.textContent = '';
            const slots = [];
            if (b.role) {
                slots.push({ brick: 'media_transport', body: transportHost, head: listenTools,
                             options: { role: b.role } });
            }
            (b.slots || []).forEach(function (slot) {
                const body = document.createElement('div');
                body.className = 'wama-bricks-face-slot';
                stage.appendChild(body);
                slots.push({ brick: slot.brick, body: body, options: slot.options || {} });
            });
            const config = Object.assign({ pk: b.pk, data_url: b.data_url }, res.config || {});
            window.WamaSurface.view({
                config: config,
                reads: res.reads, media: res.media, sources: res.sources,
                context: res.context, processes: res.processes,
                settings: res.settings || undefined,
                edit: true, canEdit: !!config.can_edit,
                axis: axis,
                hostKeys: true,                 // la visionneuse donne les touches du temps à l'axe
                status: function (text) { status.textContent = text || ''; },
                slots: slots,
            });
        }).catch(function (e) {
            stage.textContent = 'Onglet indisponible : ' + (e && e.message || e);
        });
        return face;
    }

    // ── Deux VERSIONS d'une card en regard (2026-12-04) ──────────────────────────────────────────
    // Ce que rend `common:api_card_versions_compare` : ce qui change de l'une à l'autre, et leurs deux
    // Sorties. Chaque nature garde son dessin : deux images ou deux vidéos au curseur de Comparer, deux
    // textes ligne à ligne, le reste (son, PDF, partition…) côte à côte par `renderInline`.
    const FOLDED_ROWS = 4;        // au-delà, une suite de lignes identiques se replie

    function _versionColumns(first, second) {
        const row = document.createElement('div');
        row.className = 'wama-versions-row';
        row.append(first, second);
        return row;
    }

    function _changesTable(d) {
        const said = (d.changes || []).map(function (c) {
            return '<tr><th scope="row">' + escapeHtml(c.label) + '</th><td>' + escapeHtml(c.before) + '</td><td>'
                + escapeHtml(c.after) + '</td></tr>';
        }).join('');
        const note = d.same ? 'Les deux résultats sont identiques.'
            : said || !d.first.face || !d.second.face ? '' : 'Mêmes réglages : seul le résultat change.';
        const block = document.createElement('div');
        block.innerHTML = (said ? '<table class="table table-sm wama-versions-changes"><thead><tr><th scope="col">Ce qui change</th>'
                + '<th scope="col">' + escapeHtml(d.first.label) + '</th><th scope="col">' + escapeHtml(d.second.label)
                + '</th></tr></thead><tbody>' + said + '</tbody></table>' : '')
            + (note ? '<p class="small text-body-secondary mb-2">' + note + '</p>' : '');
        return block;
    }

    function _textCell(pieces) {
        const cell = document.createElement('div');
        cell.className = 'wama-versions-text';
        cell.innerHTML = (pieces || []).map(function (p) {
            return p[1] ? '<mark>' + escapeHtml(p[0]) + '</mark>' : escapeHtml(p[0]);
        }).join('');
        return cell;
    }

    function _versionsText(rows) {
        const block = document.createElement('div');
        let run = [];
        const line = function (r) { return _versionColumns(_textCell(r.first), _textCell(r.second)); };
        const flush = function () {
            let into = block;
            if (run.length > FOLDED_ROWS) {
                into = document.createElement('details');
                into.className = 'wama-versions-same';
                into.innerHTML = '<summary>' + run.length + ' passages identiques</summary>';
                block.appendChild(into);
            }
            run.forEach(function (r) { into.appendChild(line(r)); });
            run = [];
        };
        rows.forEach(function (r) {
            if (r.same) { run.push(r); return; }
            flush();
            block.appendChild(line(r));
        });
        flush();
        return block;
    }

    // Leurs PARTITIONS l'une au-dessus de l'autre (2026-12-05, Fabien : « deux partitions, l'une
    // au-dessus de l'autre, qui défilent en continu dans la largeur […] lancer la lecture et
    // visualiser les pistes alignées sur le temps ») : la brique `score_view` de chaque version, sur une
    // ligne, et un seul transport (`media_transport`) sur un seul axe — le noyau des surfaces les monte
    // (`WamaSurface.view`), comme la face « Partition ». « Écouter » propose l'Entrée, la Sortie de
    // chaque version et les lectures MIDI de chaque partition ; chacune est calée sur l'audio dont elle
    // est tirée (ses repères), au tempo écrit sur un autre. Le choix « Partition » de chaque vue passe
    // d'une partition à l'autre de la version (réduite, complète…).
    function _versionsScores(d) {
        const sc = d.scores, sides = [d.first, d.second], which = ['first', 'second'];
        const block = document.createElement('div');
        block.className = 'wama-versions-scores';
        const tools = document.createElement('div');
        tools.className = 'wama-score-face-tools';
        const listenTools = document.createElement('span');
        const status = document.createElement('span');
        status.className = 'small text-body-secondary';
        tools.append(listenTools, status);
        const transportHost = document.createElement('div');
        block.append(tools, transportHost);
        const axis = playOnAxis(block, []);

        // Les audios des deux versions, un par FICHIER : l'Entrée qu'elles partagent n'est proposée
        // qu'une fois ; ce qui n'est qu'à l'une porte son nom.
        const audios = [], keyOf = {};
        // Ceux de TOUTES les partitions comparées : celle qu'une autre paire suit doit être écoutable.
        sides.forEach(function (side, s) {
            sc.pairs.forEach(function (pair) {
                (pair[which[s]].audios || []).forEach(function (a) {
                    if (keyOf[s + ':' + a.key]) return;
                    let entry = audios.filter(function (e) { return e.url === a.url; })[0];
                    if (!entry) {
                        entry = { key: 'a' + audios.length, url: a.url, label: a.label, of: [] };
                        audios.push(entry);
                    }
                    if (entry.of.indexOf(side.label) < 0) entry.of.push(side.label);
                    keyOf[s + ':' + a.key] = entry.key;
                });
            });
        });
        const listen = audios.map(function (e) {
            return { key: e.key, url: e.url,
                     label: 'Audio — ' + e.label + (e.of.length === 1 ? ' · ' + e.of[0] : '') };
        });
        const reads = {}, slots = [{ brick: 'media_transport', body: transportHost, head: listenTools,
                                     options: { role: 'audio' } }];
        sides.forEach(function (side, s) {
            const head = document.createElement('div');
            head.className = 'wama-versions-score-head';
            const title = document.createElement('b');
            title.textContent = side.label;
            const scoreTools = document.createElement('span');
            head.append(title, scoreTools);
            const body = document.createElement('div');
            body.className = 'wama-versions-score';
            block.append(head, body);
            slots.push({ brick: 'score_view', body: body, head: scoreTools, options: {
                media: 'audio', title: side.label, line: true,
                versions: sc.pairs.map(function (p) {
                    const role = 'score:' + s + ':' + p.key;
                    reads[role] = p[which[s]].abc;
                    return { label: p.label, role: role, follows: keyOf[s + ':' + p[which[s]].follows] || '' };
                }),
            } });
        });
        const chosen = {};
        const first = slots[1].options.versions[0].follows || (listen[0] || {}).key;
        if (first) chosen.audio = first;

        (sc.styles || []).forEach(function (href) { window.WamaApp.loadStyle(href); });
        window.WamaApp.loadScripts(sc.scripts).then(function () {
            if (!block.isConnected && !document.body.contains(block)) return;   // fenêtre refermée
            const ctx = window.WamaSurface.view({
                config: { pk: '', sound_banks: sc.sound_banks, data_url: '' },
                reads: reads,
                sources: listen.length ? { audio: listen } : {},
                chosen: chosen,
                axis: axis,
                hostKeys: true,
                status: function (text) { status.textContent = text || ''; },
                slots: slots,
            });
            // Aucun audio : la première lecture MIDI d'office, plutôt qu'un lecteur muet.
            const midi = !listen.length && (ctx.sources().audio || [])[0];
            if (midi) ctx.setSource('audio', midi.key);
        }).catch(function (e) {
            status.textContent = 'Partitions non gravées : ' + (e && e.message || e);
        });
        return block;
    }

    function _versionsFace(d) {
        const face = document.createElement('div');
        face.className = 'wama-versions-face';
        face.appendChild(_changesTable(d));
        const a = d.first, b = d.second;
        if (d.scores) face.appendChild(_versionsScores(d));
        if (d.text) {
            const title = function (side) {
                const el = document.createElement('b');
                el.textContent = side.label;
                return el;
            };
            face.append(_versionColumns(title(a), title(b)), _versionsText(d.text));
            return face;
        }
        // Une Sortie qui EST une partition est déjà gravée au-dessus ; deux sons, déjà dans « Écouter ».
        if (d.scores && d.scores.output) return face;
        const filesOf = function (side) { return side.face ? (_filesOf(side.face) || [side.face]) : []; };
        const left = filesOf(a), right = filesOf(b);
        const nature = function (file) {
            return (/^(image|video)\//.exec((file && file.mime_type) || '') || [])[1] || '';
        };
        const heard = function (file) { return /^audio\//.test((file && file.mime_type) || ''); };
        for (let i = 0; i < Math.max(left.length, right.length, 1); i++) {
            const one = left[i], two = right[i];
            // Avec leurs partitions au-dessus : deux sons sont déjà dans « Écouter », et rien à montrer
            // ne se dit pas une seconde fois.
            if (d.scores && ((heard(one) && heard(two)) || (!one && !two))) continue;
            if (one && two && nature(one) && nature(one) === nature(two)) {
                // La plus ancienne à gauche du curseur, comme dans le tableau.
                face.appendChild(compareView(two, one, b.label, a.label));
                continue;
            }
            const column = function (file, side) {
                const cell = document.createElement('div');
                cell.innerHTML = '<b>' + escapeHtml(side.label) + '</b>';
                const host = document.createElement('div');
                host.dataset.playerId = 'version-' + side.number + '-' + i;
                cell.appendChild(host);
                // Une fois la face dans la page : un lecteur de son se dessine à sa largeur.
                setTimeout(function () {
                    if (file) renderInline(host, file, false);
                    else host.innerHTML = '<p class="small text-body-secondary">Aucun résultat à montrer.</p>';
                }, 0);
                return cell;
            };
            face.appendChild(_versionColumns(column(one, a), column(two, b)));
        }
        return face;
    }

    /**
     * Build the preview content element based on MIME type.
     */
    function buildPreviewContent(data) {
        const mimeType = data.mime_type || '';

        if (data.versions) return _versionsFace(data.versions);

        // Une PARTITION se grave et se joue (2026-11-15), quel que soit son type de fichier.
        if (data.score && typeof data.score.abc === 'string') return _scoreFace(data);
        // Les briques que la page pose aussi dans l'onglet de cette étape (2026-11-19).
        if (data.bricks) return _bricksFace(data);
        if (mimeType.startsWith('video/')) {
            // Taille : la place que laisse l'écran (`--wv-stage`, media-preview.css), proportions
            // gardées — plus de hauteur figée en ligne (70vh débordait sur un écran bas).
            const video = document.createElement('video');
            video.src = data.url;
            video.autoplay = false;
            video.className = 'wama-viewer-media';
            // Une face à SURCOUCHE (détections) : posée une fois la vidéo dans la page.
            if (data.overlay && window.WamaPreviewOverlay) {
                setTimeout(function () { window.WamaPreviewOverlay.attach(video, data.overlay); }, 0);
            }
            return _videoWithStrip(video);
        } else if (mimeType.startsWith('audio/')) {
            if (window.WamaAudioPlayer) {
                const wrapper = document.createElement('div');
                wrapper.className = 'p-3 w-100';
                const sound = _soundPlayer(data, 'modal-audio', { height: 80 });
                // Sa bande fine dessous, comme une vidéo de la visionneuse (`_soundWithStrip`).
                const withStrip = _soundWithStrip(sound, 'modal-audio', data, false);
                wrapper.appendChild(withStrip || sound);
                // Le SON suit l'axe, comme la vidéo (2026-11-16, marche ③ de `ROUTE §F3b`) : les
                // touches du magnéto de la visionneuse valent pour lui — attaché dès qu'il est dans
                // la page, sur l'axe de sa bande quand il en a une.
                setTimeout(function () {
                    if (withStrip) withStrip._wamaJoinSound(); else _soundOnAxis(wrapper, 'modal-audio');
                }, 0);
                return wrapper;
            }
            // Fallback si WaveSurfer non chargé
            const audioContainer = document.createElement('div');
            audioContainer.className = 'wama-audio-preview text-center w-100 p-4';
            const audio = document.createElement('audio');
            audio.src = data.url;
            audio.controls = true;
            audio.className = 'w-100';
            audioContainer.appendChild(audio);
            return audioContainer;
        } else if (isDrawableImage(mimeType)) {
            // Create wrapper with fullscreen button
            const wrapper = document.createElement('div');
            wrapper.className = 'preview-image-wrapper wama-reveal-host';   // bouton révélé au survol (wama-touch.css)
            wrapper.ondblclick = function() {
                _expand(data);
            };

            const img = document.createElement('img');
            img.src = data.url;
            img.className = 'wama-viewer-media';
            img.alt = data.name || 'Image preview';
            wrapper.appendChild(img);
            if (data.overlay && window.WamaPreviewOverlay) {
                setTimeout(function () { window.WamaPreviewOverlay.attach(img, data.overlay); }, 0);
            }

            const fullscreenBtn = document.createElement('button');
            fullscreenBtn.className = 'preview-fullscreen-btn wama-reveal';
            fullscreenBtn.title = 'Plein écran (double-clic)';
            fullscreenBtn.innerHTML = _SVG_EXPAND;
            fullscreenBtn.onclick = function(e) {
                e.stopPropagation();
                _expand(data);
            };
            wrapper.appendChild(fullscreenBtn);

            return wrapper;
        } else if (mimeType.startsWith('model/')) {
            // Objet 3D (glTF/GLB, FBX) — visionneuse three.js chargée À LA DEMANDE par l'importmap
            // commune (`wama/3d-viewer`). Une page sans importmap n'a pas déclaré savoir rendre du
            // 3D : l'import échoue et l'on retombe sur le téléchargement, sans erreur console.
            const wrapper = document.createElement('div');
            wrapper.className = 'w-100 position-relative wama-viewer-frame';
            wrapper.setAttribute('data-wama-3d', '');
            const status = document.createElement('div');
            status.className = 'text-muted small text-center p-3';
            status.textContent = 'Chargement de l’objet 3D…';
            wrapper.appendChild(status);
            import('wama/3d-viewer')
                .then((mod) => mod.mount(wrapper, data.url, { format: _formatOf(data) }))
                .then((viewer) => {
                    status.remove();
                    wrapper._dispose = viewer.dispose;
                    const modal = document.getElementById('wamaMediaPreviewModal');
                    const meta = modal?.querySelector('.preview-meta');
                    if (meta && viewer.info) {
                        const parts = [viewer.info.format.toUpperCase(), viewer.info.meshes + ' maillage(s)'];
                        if (viewer.info.animations.length) parts.push(viewer.info.animations.length + ' animation(s)');
                        meta.textContent = [meta.textContent, parts.join(' • ')].filter(Boolean).join(' · ');
                        _syncFooter(modal);
                    }
                })
                .catch((err) => {
                    status.innerHTML = '<i class="fas fa-cube fa-3x text-secondary mb-3 d-block"></i>'
                        + '<p class="mb-3">Aperçu 3D indisponible ici (' + escapeHtml(String(err && err.message || err)) + ')</p>'
                        + (data.url ? '<a href="' + escapeHtml(data.url) + '" class="btn btn-primary" download><i class="fas fa-download"></i> Télécharger</a>' : '');
                });
            return wrapper;
        } else if (mimeType === 'application/pdf') {
            // Use <embed> instead of <iframe> — X-Frame-Options: deny does not apply to <embed>.
            // « Ouvrir dans un nouvel onglet » est dans l'en-tête de la visionneuse (2026-10-14).
            const embed = document.createElement('embed');
            embed.src = data.url;
            embed.type = 'application/pdf';
            embed.className = 'wama-viewer-frame';
            return embed;
        } else if (mimeType.startsWith('text/html')) {
            // HTML (2026-10-13) : le document RENDU, dans un cadre sans aucune permission — la
            // règle de l'aperçu inline, de l'inspecteur et de la brique `html_preview` des
            // surfaces. La visionneuse n'avait pas ce cas : un double-clic sur l'aperçu d'un
            // document du Writer ouvrait « Preview not available ».
            return documentFrame(data.url, { className: 'wama-viewer-frame wama-viewer-frame--page' });
        } else if (mimeType.startsWith('text/') || typeof data.content === 'string') {
            return _textPane(data, mimeType);
        } else {
            // Fallback: show download link (only if URL available)
            const fallback = document.createElement('div');
            fallback.className = 'text-center p-4';
            const downloadLink = data.url
                ? `<a href="${escapeHtml(data.url)}" class="btn btn-primary" download><i class="fas fa-download"></i> Download</a>`
                : '';
            fallback.innerHTML = `
                <i class="fas fa-file fa-5x text-secondary mb-4"></i>
                <p class="mb-3">Preview not available for this file type</p>
                ${downloadLink}
            `;
            return fallback;
        }
    }

    /**
     * Sync the open fullscreen overlay (galleries) to the shown face: its image, name, counter
     * and the state of its buttons. A non-image leaves the overlay so the modal shows it.
     */
    function syncFullscreenIfOpen(item) {
        const fullscreenOverlay = document.getElementById('wamaFullscreenOverlay');
        if (!fullscreenOverlay || !item) return;
        if (!item.mime_type || !item.mime_type.startsWith('image/')) {
            closeFullscreen();
            return;
        }
        if (!item.url) return;
        const fsImg = fullscreenOverlay.querySelector('img');
        const fsName = fullscreenOverlay.querySelector('.filename');
        const fsCounter = fullscreenOverlay.querySelector('.wama-preview-counter');
        if (fsImg) fsImg.src = item.url;
        if (fsName) fsName.textContent = item.name || 'Image';
        const pos = _position();
        if (fsCounter) fsCounter.textContent = _counterText(pos);
        _syncNavButtons(fullscreenOverlay, pos);
        // Réinitialiser le mode zoom à chaque changement d'image
        fullscreenOverlay.classList.remove('wama-fs-actual');
    }

    function _syncNavButtons(root, pos) {
        const hasNav = pos.count > 1 || pos.files > 1;
        const prevBtn = root.querySelector('.wama-preview-nav-prev');
        const nextBtn = root.querySelector('.wama-preview-nav-next');
        if (prevBtn) {
            prevBtn.style.display = hasNav ? '' : 'none';
            prevBtn.classList.toggle('disabled', !stepTarget(pos, -1, false));
        }
        if (nextBtn) {
            nextBtn.style.display = hasNav ? '' : 'none';
            nextBtn.classList.toggle('disabled', !stepTarget(pos, 1, false));
        }
        // Les flèches ont leurs MARGES, de part et d'autre de l'aperçu (2026-10-15, Fabien : posées
        // sur lui, elles masquaient le bouton de lecture d'un son, le bord d'une image).
        const body = root.querySelector && root.querySelector('.modal-body');
        if (body) body.classList.toggle('has-nav', hasNav);
        return hasNav;
    }

    /**
     * Update the navigation buttons and counter visibility/state.
     */
    function updateNavigationUI(modal) {
        const pos = _position();
        const counter = modal.querySelector('.wama-preview-counter');
        const hasNav = _syncNavButtons(modal, pos);
        if (counter) {
            counter.textContent = hasNav ? _counterText(pos) : '';
            counter.style.display = hasNav ? '' : 'none';
        }
    }

    /**
     * Create the preview modal element.
     */
    function createPreviewModal() {
        const modal = document.createElement('div');
        modal.id = 'wamaMediaPreviewModal';
        modal.className = 'modal fade';
        modal.tabIndex = -1;
        // Mise en forme : `media-preview.css` (§ VISIONNEUSE) — la largeur suit la nature montrée
        // (`_setKind`), la hauteur de l'aperçu celle que laisse l'écran (`--wv-stage`).
        modal.innerHTML = `
            <div class="modal-dialog modal-xl modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <div class="wama-viewer-heading">
                            <h6 class="modal-title"></h6>
                            <span class="wama-preview-counter" style="display:none;"></span>
                        </div>
                        <div class="wama-viewer-actions">
                            <a class="wama-viewer-icon wama-preview-open" href="#" target="_blank" rel="noopener" title="Ouvrir dans un nouvel onglet" hidden><i class="fas fa-arrow-up-right-from-square"></i></a>
                            <button type="button" class="wama-viewer-icon wama-preview-full-toggle" title="Plein écran"><i class="fas fa-expand"></i></button>
                            <button type="button" class="wama-viewer-icon" data-bs-dismiss="modal" aria-label="Fermer" title="Fermer"><i class="fas fa-xmark"></i></button>
                        </div>
                    </div>
                    <!-- Emplacement DÉDIÉ des bascules (faces en onglets, vues) — AU-DESSUS de
                         l'aperçu, hors de la zone qui défile : jamais superposé au contenu
                         (2026-10-13 sous l'aperçu, au-dessus depuis le 2026-10-14, cf. _sidesSlot). -->
                    <div class="${SLOT_CLASS}" style="${SLOT_STYLE}"></div>
                    <div class="modal-body">
                        <!-- Boutons nav FRÈRES du container (pas dedans) — évite tout conflit z-index/flex -->
                        <button class="wama-preview-nav-btn wama-preview-nav-prev" style="display:none;" title="Précédent">${_SVG_PREV}</button>
                        <button class="wama-preview-nav-btn wama-preview-nav-next" style="display:none;" title="Suivant">${_SVG_NEXT}</button>
                        <div class="preview-container"></div>
                    </div>
                    <div class="modal-footer">
                        <small class="preview-meta"></small>
                    </div>
                </div>
            </div>
        `;

        modal.querySelector('.wama-preview-full-toggle').addEventListener('click', function (e) {
            e.stopPropagation();
            const dialog = modal.querySelector('.modal-dialog');
            _setModalFull(modal, !dialog.classList.contains('modal-fullscreen'));
        });
        modal.querySelector('.wama-preview-nav-prev').addEventListener('click', function(e) {
            e.stopPropagation();
            _navigate(-1, false);
        });
        modal.querySelector('.wama-preview-nav-next').addEventListener('click', function(e) {
            e.stopPropagation();
            _navigate(1, false);
        });
        // Fermeture : UN écouteur, posé avec la modale (il était reposé à chaque ouverture et
        // s'accumulait). La card sur laquelle on referme est désignée au volet.
        modal.addEventListener('hidden.bs.modal', function() {
            _modalTurn++;                  // une face encore en route ne rouvrira pas la visionneuse
            _stopModalDuring();
            _setModalFull(modal, false);
            // L'aperçu d'où l'on venait retrouve ce qu'on a fait ici, à l'arrêt.
            const source = _modalSource;
            _modalSource = null;
            if (source && source.host.isConnected && currentPreviewData
                    && currentPreviewData._baseUrl === source.base) {
                const back = takeClock(modal.querySelector('.preview-container'), source.base, _modalClock);
                if (back) giveClock(source.host, Object.assign({}, back, { playing: false }), source.base);
            }
            _releaseContent(modal.querySelector('.preview-container'));
            // La zone temporelle part avec la visionneuse : ses relectures s'arrêtent.
            _dropModalZone();
            _releaseViewerKeys();
            _announceCard();
            currentPreviewData = null;
            _modalClock = null;
            _setSequence(null);
            _sub = 0;
        });

        return modal;
    }

    /** La modale à TOUT l'écran, ou rendue à sa taille (2026-10-05) : elle garde ses faces, sa
     *  comparaison et le suivi en direct — le plein écran d'un élément est la modale agrandie. */
    function _setModalFull(modal, on) {
        const dialog = modal && modal.querySelector('.modal-dialog');
        if (!dialog) return;
        dialog.classList.toggle('modal-fullscreen', !!on);
        const toggle = modal.querySelector('.wama-preview-full-toggle');
        if (toggle) {
            toggle.title = on ? 'Quitter le plein écran' : 'Plein écran';
            toggle.innerHTML = '<i class="fas ' + (on ? 'fa-compress' : 'fa-expand') + '"></i>';
        toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
        }
        _syncFullTools(modal);
    }

    /** Le ⛶ des bandes de la visionneuse dit son état, comme le bouton de l'en-tête — y compris sur
     *  une face rendue APRÈS le passage à tout l'écran (`_display`, `_showCompare`). */
    function _syncFullTools(modal) {
        const dialog = modal && modal.querySelector('.modal-dialog');
        if (!dialog) return;
        const on = dialog.classList.contains('modal-fullscreen');
        modal.querySelectorAll('.' + FULL_TOOL + ' i').forEach(function (i) {
            i.className = 'fas ' + (on ? 'fa-compress' : 'fa-expand');
        });
    }

    /** Agrandir une image : un ÉLÉMENT (il a des faces) → la modale à tout l'écran ; une image
     *  de galerie sans élément → la surcouche image (zoom taille réelle, navigation). */
    function _expand(data) {
        if (data && data._baseUrl && data.sides) {
            _setModalFull(document.getElementById('wamaMediaPreviewModal'), true);
            return;
        }
        openFullscreen(data.url, data.name);
    }

    /**
     * Open fullscreen overlay for an image (galleries without an item).
     */
    function openFullscreen(imageUrl, imageName) {
        closeFullscreen();

        const overlay = document.createElement('div');
        overlay.id = 'wamaFullscreenOverlay';
        overlay.onclick = function(e) {
            if (e.target === overlay) closeFullscreen();
        };

        overlay.innerHTML = `
            <button class="fullscreen-close-btn" title="Fermer">${_SVG_CLOSE}</button>
            <button class="wama-preview-nav-btn wama-preview-nav-prev" title="Précédent">${_SVG_PREV}</button>
            <button class="wama-preview-nav-btn wama-preview-nav-next" title="Suivant">${_SVG_NEXT}</button>
            <img src="${escapeHtml(imageUrl)}" alt="${escapeHtml(imageName || 'Image')}" title="Cliquer pour basculer taille réelle / adapté">
            <div class="fullscreen-info">
                <span class="filename">${escapeHtml(imageName || 'Image')}</span>
                <span class="wama-preview-counter"></span>
            </div>
        `;

        overlay.querySelector('.fullscreen-close-btn').addEventListener('click', function(e) {
            e.stopPropagation();
            closeFullscreen();
        });

        // Clic sur l'image → toggle taille réelle / adapté à l'écran
        overlay.querySelector('img').addEventListener('click', function(e) {
            e.stopPropagation();
            overlay.classList.toggle('wama-fs-actual');
        });

        overlay.querySelector('.wama-preview-nav-prev').addEventListener('click', function(e) {
            e.stopPropagation();
            _navigate(-1, false);
        });
        overlay.querySelector('.wama-preview-nav-next').addEventListener('click', function(e) {
            e.stopPropagation();
            _navigate(1, false);
        });
        const pos = _position();
        overlay.querySelector('.wama-preview-counter').textContent = _counterText(pos);
        _syncNavButtons(overlay, pos);

        document.body.appendChild(overlay);
        document.body.style.overflow = 'hidden';
    }

    /**
     * Close fullscreen overlay.
     */
    function closeFullscreen() {
        const overlay = document.getElementById('wamaFullscreenOverlay');
        if (overlay) {
            overlay.remove();
            document.body.style.overflow = '';
        }
    }

    /**
     * Show an error message in the preview.
     */
    function showPreviewError(message) {
        // Try to use toast if available
        if (window.FileManager && window.FileManager.showToast) {
            window.FileManager.showToast(message, 'danger');
            return;
        }

        // Try Bootstrap toast
        if (typeof showToast === 'function') {
            showToast(message, 'danger');
            return;
        }

        // Fallback to console
        console.error('Preview error:', message);
    }

    /**
     * Show a simple text modal with a copy button.
     * Can be called from any app for displaying result/OCR text.
     * @param {string} text    - The text to display
     * @param {string} title   - Modal title (filename, label…)
     */
    function showTextModal(text, title) {
        showPreviewModal({ content: text || '', name: title || 'Texte', mime_type: 'text/plain' });
    }

    // Export functions to window for external use
    window.initMediaPreview = initMediaPreview;
    window.showPreviewModal = showPreviewModal;
    window.showPreviewModalWithNav = showPreviewModalWithNav;
    window.showTextModal = showTextModal;
    window.openWamaFullscreen = openFullscreen;
    window.closeWamaFullscreen = closeFullscreen;
    // LA brique (les fonctions pures sont gardées en V8 : `tests_cap_from_js`,
    // `tests_preview_entry`, `tests_preview_navigation`).
    window.WamaMediaPreview = {
        // pures
        itemAddress: _itemAddress, elementOf: elementOf, showable: showable, faceButtons: faceButtons,
        compareTitle: compareTitle, compareSplitAt: compareSplitAt, zoneReserve: zoneReserve,
        wordsLabel: wordsLabel, coherenceHtml: coherenceHtml, segmentsHtml: segmentsHtml,
        downloadsHtml: downloadsHtml,
        stepTarget: stepTarget, duringUrl: duringUrl, faceUrl: faceUrl,
        // rendu en ligne
        renderInline: renderInline, hydrateCardPreviews: hydrateCardPreviews,
        tileHtml: tileHtml, tileIcon: tileIcon, quickPreview: quickPreview, closeQuick: closeQuick,
        documentFrameHtml: documentFrameHtml, documentFrame: documentFrame,
        // faces
        sidesBar: sidesBar, viewerKind: viewerKind, compareFaces: compareFaces, compareView: compareView,
        variantToggle: variantToggle, followDuring: followDuring, mountCardFaces: mountCardFaces,
        keepMountedHosts: _keepMountedHosts, cardStatusChanged: _cardStatusChanged,
        faceViewer: faceViewer, textPane: _textPane,
        takeClock: takeClock, giveClock: giveClock, releaseMedia: _releaseHost,
        playOnAxis: playOnAxis, axisOf: axisOf, soundOnAxis: _soundOnAxis, videoWithStrip: _videoWithStrip,
        fullViewer: _fullViewer,
        soundWithStrip: _soundWithStrip, faceAxis: _faceAxis,
        isRunningCard: isRunningCard, cardOfPreview: cardOfPreview, cardElement: cardElement,
        // visionneuse et navigation
        open: openPreview, show: showPreviewModal, showWithNav: showPreviewModalWithNav,
        openSequence: openSequence, openForCard: openForCard, cardSequence: cardSequence,
        addressSequence: addressSequence,
    };

    // Auto-initialisation EN DERNIER : toutes les déclarations (`const`, `let`) sont alors faites —
    // appelée plus haut, une page déjà chargée (ou le banc V8) tombait dans leur zone morte.
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

})();
