/**
 * WamaFeatureFlags — le panneau des BASCULES de fonctionnalités (2026-12-19), rendu du catalogue que
 * le serveur sert (`common/utils/feature_flags.describe`) : aucune ligne écrite à la main par
 * bascule, aucune par app.
 *
 * Rangé par FAMILLE (`FeatureFamily`, demande de Fabien : « regrouper par type de levier, une
 * bascule maîtresse et des sous-bascules ») : chaque famille est un groupe repliable dont la tête
 * porte la bascule MAÎTRESSE — dérivée de ses sous-bascules, jamais gardée : cochée quand toutes le
 * sont, vide quand aucune, mixte (« 5/9 ») sinon ; la basculer règle toutes les siennes (toutes
 * allumées si l'une ne l'était pas, toutes éteintes sinon) — « tout activer, puis désactiver celle
 * que l'on sait qui dégrade ». Chaque ligne dit QUAND elle prend effet par sa marque de portée
 * (`feature_flags.SCOPES` : immédiat, en partie ◐, au recalcul ⟳) et, en bulle, ce qu'elle périme.
 *
 *   panel(host, rows, opts) — rend le panneau dans `host` ; rend {rows, refresh}
 *     opts.save(changes)     — garde `{clé: bool}` (la route de l'app) ; peut rendre une promesse
 *     opts.onChange(changes) — ce que la page refait tout de suite (une fois par geste, toutes clés)
 *     opts.storageKey        — où le navigateur retient les familles ouvertes
 *     opts.scopeHints        — {scope: texte} : ce que la portée veut dire dans CETTE page
 *   state(rows, family)      — {on, total, mixed} d'une famille (la maîtresse, dérivée)
 */
(function (global) {
  'use strict';

  var SCOPE_MARK = { live: '', hybrid: ' ◐', compute: ' ⟳' };
  var SCOPE_HINT = {
    live: '',
    hybrid: ' — ◐ immédiat en partie ; le reste au prochain calcul.',
    compute: ' — ⟳ aucun effet avant le recalcul.',
  };

  function doc() {
    return global.document || (typeof document !== 'undefined' ? document : null);
  }

  function familiesOf(rows) {
    var order = [];
    var byKey = {};
    (rows || []).forEach(function (r) {
      var k = r.family || '';
      if (!byKey[k]) {
        byKey[k] = { key: k, label: r.family_label || 'Bascules', description: r.family_description || '',
                     rows: [] };
        order.push(byKey[k]);
      }
      byKey[k].rows.push(r);
    });
    return order;
  }

  function state(rows, family) {
    var mine = (rows || []).filter(function (r) { return (r.family || '') === (family || ''); });
    var on = mine.filter(function (r) { return r.enabled; }).length;
    return { on: on, total: mine.length, mixed: on > 0 && on < mine.length };
  }

  function readOpen(key) {
    if (!key) return {};
    try { return JSON.parse(global.localStorage.getItem(key) || '{}') || {}; } catch (e) { return {}; }
  }

  function writeOpen(key, value) {
    if (!key) return;
    try { global.localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* le choix vaut pour la page */ }
  }

  function processesHint(row) {
    var labels = row.process_labels || [];
    return labels.length ? '\n\nRend périmé : ' + labels.join(', ') + ' (et leur aval).' : '';
  }

  function panel(host, rows, opts) {
    opts = opts || {};
    var d = doc();
    var hints = Object.assign({}, SCOPE_HINT, opts.scopeHints || {});
    var painters = [];
    host.innerHTML = '';

    function apply(changes) {
      var keys = Object.keys(changes);
      if (!keys.length) return;
      rows.forEach(function (r) { if (r.key in changes) r.enabled = !!changes[r.key]; });
      painters.forEach(function (p) { p(); });
      if (opts.onChange) opts.onChange(changes);
      if (opts.save) {
        try {
          var pending = opts.save(changes);
          if (pending && pending.catch) pending.catch(function (e) { if (global.console) global.console.error('[bascules] sauvegarde échouée', e); });
        } catch (e) { if (global.console) global.console.error('[bascules] sauvegarde échouée', e); }
      }
    }

    var legend = d.createElement('div');
    legend.className = 'small text-secondary mb-1';
    legend.textContent = '◐ immédiat en partie · ⟳ à recalculer — la case d’une famille les règle toutes.';
    host.appendChild(legend);

    var opened = readOpen(opts.storageKey);
    familiesOf(rows).forEach(function (family) {
      var box = d.createElement('details');
      box.className = 'mb-1';
      box.open = family.key in opened ? !!opened[family.key] : false;
      var head = d.createElement('summary');
      head.className = 'small fw-semibold text-info mt-1 mb-1';
      head.style.cursor = 'pointer';
      head.title = family.description;
      var master = d.createElement('input');
      master.type = 'checkbox';
      master.className = 'me-1';
      master.setAttribute('data-family', family.key);
      master.addEventListener('click', function (e) {
        // La maîtresse ne garde rien : son geste règle ses sous-bascules.
        e.stopPropagation();
        var now = state(rows, family.key);
        var value = now.on < now.total;
        var changes = {};
        family.rows.forEach(function (r) { if (!!r.enabled !== value) changes[r.key] = value; });
        apply(changes);
      });
      var count = d.createElement('span');
      count.className = 'text-secondary fw-normal ms-1';
      head.appendChild(master);
      head.appendChild(d.createTextNode(family.label));
      head.appendChild(count);
      box.appendChild(head);

      var boxes = [];
      family.rows.forEach(function (r) {
        var row = d.createElement('label');
        row.className = 'd-flex align-items-start gap-2 small mb-1 ms-3';
        row.style.cursor = 'pointer';
        row.title = (r.description || '') + (hints[r.scope || 'live'] || '') + processesHint(r);
        var cb = d.createElement('input');
        cb.type = 'checkbox';
        cb.setAttribute('data-feature', r.key);
        cb.addEventListener('change', function () { var c = {}; c[r.key] = cb.checked; apply(c); });
        boxes.push({ row: r, el: cb });
        row.appendChild(cb);
        var span = d.createElement('span');
        span.textContent = r.label + (SCOPE_MARK[r.scope || 'live'] || '');
        row.appendChild(span);
        box.appendChild(row);
      });

      painters.push(function () {
        var now = state(rows, family.key);
        master.checked = now.total > 0 && now.on === now.total;
        master.indeterminate = now.mixed;
        master.title = now.on === now.total ? 'Tout éteindre dans cette famille'
                                           : 'Tout allumer dans cette famille';
        count.textContent = now.on + '/' + now.total;
        boxes.forEach(function (b) { b.el.checked = !!b.row.enabled; });
      });

      box.addEventListener('toggle', function () {
        var kept = readOpen(opts.storageKey);
        kept[family.key] = box.open;
        writeOpen(opts.storageKey, kept);
      });
      host.appendChild(box);
    });
    painters.forEach(function (p) { p(); });
    return { rows: rows, refresh: function () { painters.forEach(function (p) { p(); }); } };
  }

  global.WamaFeatureFlags = { panel: panel, state: state, families: familiesOf };
})(window);
