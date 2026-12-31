/**
 * Les VERSIONS d'une card (2026-12-03, `WAMA_COLLABORATION §7.0`) : garder son résultat (ou celui de chaque
 * card d'un lot), en revoir une, la télécharger, la reprendre, la supprimer. Garder est un choix EXPLICITE —
 * menu « … », ou la case de la modale de réglages, à côté d'« Enregistrer et relancer » ; une relance seule
 * ne garde rien. Chaque version dit ce qui change depuis celle d'avant, et se compare à celle qu'on regarde
 * (2026-12-04) : les deux résultats s'ouvrent dans la visionneuse commune.
 *
 * La liste accompagne les infos de la card (`unified_detail` → `versions`), et seulement quand elle en a :
 * le volet (`wama-inspector.js`) la pose sous ses sections. Regarder une version = relire l'aperçu et les
 * infos communs avec `?version=N` ; rien d'autre ne la dessine.
 *
 * Sous elles, les versions des AUTRES (2026-12-28, mode « Modification », `services/fork_review.py`) :
 * l'originale et la version de chaque personne — la regarder, la comparer à celle qu'on a sous les yeux,
 * et, pour le propriétaire de l'originale, la reprendre.
 *
 * API : WamaCardVersions.keep(coords) · keepBatch(coords) · address(url, number) · render(versions)
 *       · bind(host, versions, hooks)
 */
(function (global) {
  'use strict';

  function escapeHtml(value) { return global.WamaApp.escapeHtml(value); }

  function toast(message, type) {
    if (global.WamaApp && WamaApp.toast) WamaApp.toast(message, type || 'info');
  }

  // `proof` : ce que le serveur rend quand le geste est FAIT. Une page de connexion (200, du HTML) n'en est
  // pas une : sans lui, la relance qui suit effacerait un résultat que rien n'a gardé.
  function post(url, proof, fields) {
    const body = new FormData();
    Object.keys(fields || {}).forEach(function (k) { body.append(k, fields[k]); });
    return WamaApp.csrfFetch(url, WamaApp.csrfToken(), { method: 'POST', body: body, credentials: 'same-origin' })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (data) {
          if (!r.ok || data.error || !data[proof]) {
            throw new Error(data.error || (r.ok ? 'réponse inattendue du serveur — êtes-vous toujours connecté ?'
                                                : 'refusé (HTTP ' + r.status + ')'));
          }
          return data;
        });
      });
  }

  /** Les cards `pks` ont une version de plus : le volet qui en montre une la relit. */
  function announce(surface, pks) {
    document.dispatchEvent(new CustomEvent('wama:card-versions',
      { detail: { surface: String(surface), pks: pks.map(String) } }));
  }

  function keepFailed(error) {
    toast('Version non gardée — ' + error.message, 'error');
    throw error;
  }

  /** GARDE le résultat présent de la card `{surface, pk}` (`WamaShare.coordonnees`). La promesse est
   *  REJETÉE, et l'utilisateur prévenu, si rien n'a été gardé : une relance ne doit pas suivre. */
  function keep(coords) {
    return post('/common/api/card/' + encodeURIComponent(coords.surface) + '/'
                + encodeURIComponent(coords.pk) + '/versions/', 'kept')
      .then(function (data) {
        toast('Version ' + data.kept + ' gardée.', 'success');
        announce(coords.surface, [coords.pk]);
        return data;
      }, keepFailed);
  }

  /** GARDE une version de CHAQUE card réussie du lot `{surface, pk}` (`WamaShare.coordonneesDuLot`). */
  function keepBatch(coords) {
    return post('/common/api/batch/' + encodeURIComponent(coords.surface) + '/'
                + encodeURIComponent(coords.pk) + '/versions/', 'kept')
      .then(function (data) {
        const kept = Object.keys(data.kept), left = Object.keys(data.left || {}).length;
        toast(kept.length + (kept.length > 1 ? ' cards ont' : ' card a') + ' une version gardée'
              + (left ? ' ; ' + left + ' sans résultat à garder' : '') + '.', 'success');
        announce(coords.surface, kept);
        return data;
      }, keepFailed);
  }

  /** L'adresse d'aperçu ou d'infos d'une card à sa version `number` ('' : son état présent) — pure. */
  function address(url, number) {
    return number ? url + (url.indexOf('?') < 0 ? '?' : '&') + 'version=' + encodeURIComponent(number) : url;
  }

  function when(iso) {
    const d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
  }

  function action(kind, number, title, icon, color) {
    return '<button type="button" class="btn btn-sm btn-link ' + color + ' p-0 wama-version-' + kind
      + '" data-version="' + escapeHtml(number) + '" title="' + title + '"><i class="fas ' + icon + '"></i></button>';
  }

  // Les gestes d'une version, dans l'ordre des boutons d'une card : relancer d'elle, télécharger, supprimer.
  function actions(v, versions) {
    const other = versions.compare ? against(v, versions.shown) : null;
    return (other === null ? ''
        : action('compare', v.number, other ? 'Comparer avec la version ' + other : 'Comparer avec le résultat présent',
                 'fa-right-left', 'text-body-secondary'))
      // Le résultat présent, mais la card a changé de fichier depuis : la reprendre lui rend le sien.
      + (versions.editable && (!v.current || v.made_from)
        ? action('restore', v.number, 'Reprendre cette version', 'fa-clock-rotate-left', 'text-info') : '')
      + (versions.download
        ? '<a class="btn btn-sm btn-link text-success p-0 wama-version-download" title="Télécharger cette version" href="'
          + escapeHtml(address(versions.download, v.number)) + '"><i class="fas fa-download"></i></a>' : '')
      + (versions.deletable
        ? action('delete', v.number, 'Supprimer cette version', 'fa-trash', 'text-danger') : '');
  }

  const LISTED_CHANGES = 3;

  /** « Depuis v1 : Modèle : A → B · … » — ce qui change d'une version à l'autre ; '' pour la première. */
  function sinceLine(since) {
    if (!since) return '';
    const said = (since.changes || []).map(function (c) { return c.label + ' : ' + c.before + ' → ' + c.after; });
    const more = said.length - LISTED_CHANGES;
    const text = said.slice(0, LISTED_CHANGES).concat(more > 0 ? ['et ' + more + ' de plus'] : [],
                                                     since.same ? ['résultat identique'] : []).join(' · ');
    return '<div class="wama-version-since" title="' + escapeHtml(said.join('\n')) + '">Depuis v'
      + escapeHtml(since.from) + ' : ' + escapeHtml(text || 'mêmes réglages') + '</div>';
  }

  /** Ce à quoi le ⇄ d'une version la compare : celle qu'on regarde, sinon le résultat présent (0) ; null
   *  quand ce serait elle-même. */
  function against(v, shown) {
    if (shown && String(shown) !== String(v.number)) return Number(shown);
    return v.current ? null : 0;
  }

  function row(number, shown, title, meta, buttons) {
    const on = String(shown || '') === String(number);
    return '<div class="wama-version-row' + (on ? ' is-shown' : '') + '">'
      + '<button type="button" class="wama-version-pick" data-version="' + escapeHtml(number) + '"'
      + ' aria-pressed="' + on + '"><b>' + escapeHtml(title) + '</b> <span>' + escapeHtml(meta) + '</span></button>'
      + (buttons || '') + '</div>';
  }

  /** Le contenu de la section « Versions » du volet ; '' pour une card qui n'en a pas — pure. */
  function render(versions) {
    const rows = (versions && versions.rows) || [];
    const others = peopleOf((versions && versions.people) || []);
    if (!rows.length) return others;
    const shown = versions.shown || '';
    return '<div class="wama-version-list">'
      + row('', shown, 'Résultat présent', '')
      + rows.map(function (v) {
        // Une version porte l'historique de ses modifications (2026-12-12) : la reprendre le rend.
        const gestures = v.gestures ? v.gestures + (v.gestures > 1 ? ' gestes' : ' geste') : '';
        const meta = [when(v.created_at), v.origin === 'manual' ? v.origin_label : (v.models || []).join(', '),
                      v.user, gestures, v.current ? 'le résultat présent' : '',
                      v.made_from ? 'faite de « ' + v.made_from + ' »' : '', v.published ? 'publiée' : ''];
        return row(v.number, shown, 'v' + v.number, meta.filter(Boolean).join(' · '), actions(v, versions))
          + sinceLine(v.since);
      }).join('') + '</div>' + others;
  }

  /** Les versions des AUTRES (`fork_review.rows`), chacune avec ce qu'elle a de différent ; '' sans aucune — pure. */
  function peopleOf(people) {
    if (!people.length) return '';
    return '<div class="wama-version-people"><span class="wama-insp-sec-lbl">Versions des autres</span>'
      + people.map(function (p) {
        const button = function (kind, title, icon, color) {
          return '<button type="button" class="btn btn-sm btn-link ' + color + ' p-0 wama-people-' + kind
            + '" data-person-card="' + escapeHtml(p.pk) + '" title="' + title + '"><i class="fas ' + icon + '"></i></button>';
        };
        return '<div class="wama-version-row"><button type="button" class="wama-version-pick wama-people-look" '
          + 'data-person-card="' + escapeHtml(p.pk) + '" title="Regarder"><b>' + escapeHtml(p.label) + '</b></button>'
          + button('compare', 'Comparer avec la card regardée', 'fa-right-left', 'text-body-secondary')
          + (p.take ? button('take', 'Reprendre cette version dans la vôtre', 'fa-clock-rotate-left', 'text-info') : '')
          + '</div>' + (p.said ? '<div class="wama-version-since">' + escapeHtml(p.said) + '</div>' : '');
      }).join('') + '</div>';
  }

  /** Ouvre la comparaison qu'une adresse rend (`compare_card_versions`) dans la visionneuse. */
  function openCompared(url, button) {
    button.disabled = true;
    return fetch(url, { credentials: 'same-origin' })
      .then(WamaApp.jsonOrExplain)
      .then(function (d) {
        if (!d.first) throw new Error(d.error || 'réponse inattendue du serveur');
        WamaMediaPreview.show({ name: d.first.label + ' ↔ ' + d.second.label, versions: d });
      })
      .catch(function (error) { toast('Comparaison impossible — ' + error.message, 'error'); })
      .then(function () { button.disabled = false; });
  }

  /** Branche la section posée dans `host`. `hooks.show(number)` : regarder ('' = l'état présent) ;
   *  `hooks.changed(number)` : une version supprimée, la liste est à relire ; `hooks.restored()` : une
   *  version est redevenue le résultat de la card. */
  function bind(host, versions, hooks) {
    host.querySelectorAll('.wama-version-pick[data-version]').forEach(function (b) {
      b.addEventListener('click', function () { hooks.show(b.dataset.version); });
    });
    bindPeople(host, versions.people || [], hooks);
    host.querySelectorAll('.wama-version-compare').forEach(function (b) {
      b.addEventListener('click', function () {
        const v = versions.rows.filter(function (r) { return String(r.number) === b.dataset.version; })[0];
        openCompared(versions.compare + '?first=' + v.number + '&second=' + against(v, versions.shown), b);
      });
    });
    host.querySelectorAll('.wama-version-restore').forEach(function (b) {
      b.addEventListener('click', function () {
        const number = b.dataset.version;
        // Le résultat présent déjà gardé (une ligne « le résultat présent ») n'est pas à regarder deux fois.
        const kept = versions.rows.some(function (v) { return v.current; });
        const row = versions.rows.filter(function (v) { return String(v.number) === number; })[0] || {};
        WamaApp.ask({
          text: 'Reprendre la version ' + number + ' ? Son résultat, ses réglages et sa consigne redeviennent '
              + 'ceux de la card, à la place des présents.'
              + (row.made_from ? ' Elle vient d’un autre fichier (« ' + row.made_from + ' ») : la card le reprend aussi.' : ''),
          okLabel: 'Reprendre', danger: !kept,
          option: kept ? null : { label: 'Garder d’abord le résultat présent comme version', checked: true },
        }).then(function (answer) {
          if (!answer.ok) return;
          b.disabled = true;
          return post(versions.url + encodeURIComponent(number) + '/restore/', 'restored',
                      { keep_present: answer.option ? 'true' : 'false' })
            .then(function () {
              toast('Version ' + number + ' reprise.', 'success');
              hooks.restored();
            });
        }).catch(function (error) {
          b.disabled = false;
          toast('Reprise impossible — ' + error.message, 'error');
        });
      });
    });
    host.querySelectorAll('.wama-version-delete').forEach(function (b) {
      b.addEventListener('click', function () {
        const number = b.dataset.version;
        WamaApp.ask({ text: 'Supprimer la version ' + number + ' ? Son contenu est effacé ; la card et son '
                          + 'résultat présent ne changent pas.', okLabel: 'Supprimer', danger: true })
          .then(function (answer) {
            if (!answer.ok) return;
            return post(versions.url + encodeURIComponent(number) + '/delete/', 'deleted').then(function () {
              toast('Version ' + number + ' supprimée.', 'success');
              hooks.changed(number);
            });
          })
          .catch(function (error) { toast('Suppression impossible — ' + error.message, 'error'); });
      });
    });
  }

  function bindPeople(host, people, hooks) {
    const each = function (kind, act) {
      host.querySelectorAll('.wama-people-' + kind).forEach(function (b) {
        const person = people.filter(function (p) { return String(p.pk) === b.dataset.personCard; })[0];
        b.addEventListener('click', function () { act(person, b); });
      });
    };
    each('look', function (person) { WamaMediaPreview.open(person.preview); });
    each('compare', function (person, b) { openCompared(person.compare, b); });
    each('take', function (person, b) {
      WamaApp.ask({
        text: 'Reprendre « ' + person.label + ' » ? Votre card devient ce qu’elle est : ses réglages, ses entrées et son '
            + 'résultat, à la place des vôtres. Les autres versions suivront la vôtre, comme après un de vos changements.'
            + ((person.unkept || []).length ? ' Seront remplacés sans être gardés : ' + person.unkept.join(', ')
                + '. Pour les retrouver, dupliquez d’abord votre card.' : ''),
        okLabel: 'Reprendre',
        option: person.keeps ? { label: 'Garder d’abord votre résultat présent comme version', checked: true } : null,
      }).then(function (answer) {
        if (!answer.ok) return;
        b.disabled = true;
        return post(person.take, 'taken', { version: person.pk, keep_present: answer.option ? 'true' : 'false' })
          .then(function () {
            toast(person.label + ' : reprise dans votre card.', 'success');
            hooks.restored();
          });
      }).catch(function (error) {
        b.disabled = false;
        toast('Reprise impossible — ' + error.message, 'error');
      });
    });
  }

  global.WamaCardVersions = { keep: keep, keepBatch: keepBatch, address: address, render: render, bind: bind };
})(window);
