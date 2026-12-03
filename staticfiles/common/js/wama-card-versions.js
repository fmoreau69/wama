/**
 * Les VERSIONS d'une card (2026-12-03, `WAMA_COLLABORATION §7.0`) : garder son résultat, en revoir une,
 * la supprimer. Garder est un choix EXPLICITE — menu « … », ou la case de la modale de réglages, à côté
 * d'« Enregistrer et relancer » ; une relance seule ne garde rien.
 *
 * La liste accompagne les infos de la card (`unified_detail` → `versions`), et seulement quand elle en a :
 * le volet (`wama-inspector.js`) la pose sous ses sections. Regarder une version = relire l'aperçu et les
 * infos communs avec `?version=N` ; rien d'autre ne la dessine.
 *
 * API : WamaCardVersions.keep(coords) · address(url, number) · render(versions) · bind(host, versions, hooks)
 */
(function (global) {
  'use strict';

  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function toast(message, type) {
    if (global.WamaApp && WamaApp.toast) WamaApp.toast(message, type || 'info');
  }

  function post(url) {
    return WamaApp.csrfFetch(url, WamaApp.csrfToken(), { method: 'POST', credentials: 'same-origin' })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (data) {
          if (!r.ok || data.error) throw new Error(data.error || 'refusé (HTTP ' + r.status + ')');
          return data;
        });
      });
  }

  /** GARDE le résultat présent de la card `{surface, pk}` (`WamaShare.coordonnees`). La promesse est
   *  REJETÉE, et l'utilisateur prévenu, si rien n'a été gardé : une relance ne doit pas suivre. */
  function keep(coords) {
    return post('/common/api/card/' + encodeURIComponent(coords.surface) + '/'
                + encodeURIComponent(coords.pk) + '/versions/')
      .then(function (data) {
        toast('Version ' + data.kept + ' gardée.', 'success');
        document.dispatchEvent(new CustomEvent('wama:card-versions',
          { detail: { surface: String(coords.surface), pk: String(coords.pk) } }));
        return data;
      }, function (error) {
        toast('Version non gardée — ' + error.message, 'error');
        throw error;
      });
  }

  /** L'adresse d'aperçu ou d'infos d'une card à sa version `number` ('' : son état présent) — pure. */
  function address(url, number) {
    return number ? url + (url.indexOf('?') < 0 ? '?' : '&') + 'version=' + encodeURIComponent(number) : url;
  }

  function when(iso) {
    const d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', year: 'numeric',
                                                       hour: '2-digit', minute: '2-digit' });
  }

  function row(number, shown, title, meta, trash) {
    const on = String(shown || '') === String(number);
    return '<div class="wama-version-row' + (on ? ' is-shown' : '') + '">'
      + '<button type="button" class="wama-version-pick" data-version="' + escapeHtml(number) + '"'
      + ' aria-pressed="' + on + '"><b>' + escapeHtml(title) + '</b> <span>' + escapeHtml(meta) + '</span></button>'
      + (trash ? '<button type="button" class="btn btn-sm btn-link text-danger p-0 wama-version-delete" data-version="'
               + escapeHtml(number) + '" title="Supprimer cette version"><i class="fas fa-trash"></i></button>' : '')
      + '</div>';
  }

  /** Le contenu de la section « Versions » du volet ; '' pour une card qui n'en a pas — pure. */
  function render(versions) {
    const rows = (versions && versions.rows) || [];
    if (!rows.length) return '';
    const shown = versions.shown || '';
    return '<div class="wama-version-list">'
      + row('', shown, 'Résultat présent', '', false)
      + rows.map(function (v) {
        const meta = [when(v.created_at), v.origin === 'manual' ? v.origin_label : (v.models || []).join(', '),
                      v.user, v.current ? 'le résultat présent' : '', v.published ? 'publiée' : ''];
        return row(v.number, shown, 'v' + v.number, meta.filter(Boolean).join(' · '), !!versions.editable);
      }).join('') + '</div>';
  }

  /** Branche la section posée dans `host`. `hooks.show(number)` : regarder ('' = l'état présent) ;
   *  `hooks.changed(number)` : une version supprimée, la liste est à relire. */
  function bind(host, versions, hooks) {
    host.querySelectorAll('.wama-version-pick').forEach(function (b) {
      b.addEventListener('click', function () { hooks.show(b.dataset.version); });
    });
    host.querySelectorAll('.wama-version-delete').forEach(function (b) {
      b.addEventListener('click', function () {
        const number = b.dataset.version;
        WamaApp.ask({ text: 'Supprimer la version ' + number + ' ? Son contenu est effacé ; la card et son '
                          + 'résultat présent ne changent pas.', okLabel: 'Supprimer', danger: true })
          .then(function (answer) {
            if (!answer.ok) return;
            return post(versions.url + encodeURIComponent(number) + '/delete/').then(function () {
              toast('Version ' + number + ' supprimée.', 'success');
              hooks.changed(number);
            });
          })
          .catch(function (error) { toast('Suppression impossible — ' + error.message, 'error'); });
      });
    });
  }

  global.WamaCardVersions = { keep: keep, address: address, render: render, bind: bind };
})(window);
