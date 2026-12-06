/*
 * WamaSettingTrack — les RÉGLAGES DANS LE TEMPS côté navigateur : la valeur d'un réglage à
 * l'instant t selon sa piste d'IMAGES CLÉS (`WAMA_APP_GENERATION_ROUTE §10.7.15` ①, 2026-12-06).
 *
 * Le JUMEAU de `wama/common/utils/setting_tracks.py`, qui en porte la doctrine (formes du passage,
 * valeurs mélangées ou tenues, temps du média source) : un test d'accord exige les mêmes valeurs
 * des deux côtés. Les images clés arrivent du serveur déjà NORMALISÉES (triées, complètes).
 *
 * N'importe quel axe de lecture le lit (la card, la page d'édition, une comparaison, un flux du
 * monde Data) : il ne connaît ni card ni app.
 */
(function (global) {
  'use strict';

  var SHAPES = ['hold', 'linear', 'smooth', 'ease', 'ease_in', 'ease_out', 'ease_in_out', 'bezier'];
  // Les poignées des mots-clés de CSS (css-easing-1) — les mêmes que `EASING_HANDLES`.
  var EASING_HANDLES = {
    ease: [0.25, 0.1, 0.25, 1.0],
    ease_in: [0.42, 0.0, 1.0, 1.0],
    ease_out: [0.0, 0.0, 0.58, 1.0],
    ease_in_out: [0.42, 0.0, 0.58, 1.0]
  };
  var BEZIER_STEPS = 48;

  function isNumber(v) {
    return typeof v === 'number' && isFinite(v);
  }

  function bezierProgress(u, x1, y1, x2, y2) {
    function coord(s, a, b) {
      var r = 1 - s;
      return 3 * a * s * r * r + 3 * b * s * s * r + s * s * s;
    }
    var low = 0, high = 1;
    for (var n = 0; n < BEZIER_STEPS; n++) {
      var middle = (low + high) / 2;
      if (coord(middle, x1, x2) < u) low = middle; else high = middle;
    }
    return coord((low + high) / 2, y1, y2);
  }

  function member(value, name) {
    var found = name === null ? value
      : (value && typeof value === 'object' && !Array.isArray(value) ? value[name] : undefined);
    return isNumber(found) ? found : null;
  }

  // La pente de la courbe LISSE à l'image clé k (PCHIP) — `setting_tracks._tangent`.
  function tangent(keys, k, name) {
    function y(j) { return (j >= 0 && j < keys.length) ? member(keys[j].value, name) : null; }
    function x(j) { return keys[j].time; }
    var here = y(k), before = y(k - 1), after = y(k + 1);
    if (here === null || (before === null && after === null)) return 0;
    var h0, h1, d0, d1, further;
    if (before !== null && after !== null) {
      h0 = x(k) - x(k - 1); h1 = x(k + 1) - x(k);
      d0 = (here - before) / h0; d1 = (after - here) / h1;
      if (d0 * d1 <= 0) return 0;
      var w1 = 2 * h1 + h0, w2 = h1 + 2 * h0;
      return (w1 + w2) / (w1 / d0 + w2 / d1);
    }
    if (after !== null) {
      h0 = x(k + 1) - x(k); d0 = (after - here) / h0;
      further = y(k + 2);
      if (further === null) return d0;
      h1 = x(k + 2) - x(k + 1); d1 = (further - after) / h1;
    } else {
      h0 = x(k) - x(k - 1); d0 = (here - before) / h0;
      further = y(k - 2);
      if (further === null) return d0;
      h1 = x(k - 1) - x(k - 2); d1 = (before - further) / h1;
    }
    var slope = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1);
    if (slope * d0 <= 0) return 0;
    if (d0 * d1 < 0 && Math.abs(slope) > Math.abs(3 * d0)) return 3 * d0;
    return slope;
  }

  function hermite(u, y0, y1, m0, m1) {
    var u2 = u * u, u3 = u2 * u;
    return (2 * u3 - 3 * u2 + 1) * y0 + (u3 - 2 * u2 + u) * m0
      + (-2 * u3 + 3 * u2) * y1 + (u3 - u2) * m1;
  }

  function blend(before, after, curve) {
    if (isNumber(before) && isNumber(after)) return curve(null, before, after);
    if (before && after && typeof before === 'object' && typeof after === 'object'
        && !Array.isArray(before) && !Array.isArray(after)) {
      var out = {};
      Object.keys(before).forEach(function (name) {
        var v = before[name];
        out[name] = (isNumber(v) && isNumber(after[name])) ? curve(name, v, after[name]) : v;
      });
      return out;
    }
    return before;
  }

  function between(keys, i, u) {
    var start = keys[i], end = keys[i + 1], shape = start.shape;
    // Une forme inconnue ne s'invente pas : tenue, comme `_between`.
    if (SHAPES.indexOf(shape) < 0 || shape === 'hold') return start.value;
    var curve;
    if (shape === 'smooth') {
      var span = end.time - start.time;
      curve = function (name, a, b) {
        return hermite(u, a, b, tangent(keys, i, name) * span, tangent(keys, i + 1, name) * span);
      };
    } else {
      var progress = u;
      if (shape !== 'linear') {
        var h = shape === 'bezier' ? start.handles : EASING_HANDLES[shape];
        progress = bezierProgress(u, h[0], h[1], h[2], h[3]);
      }
      curve = function (name, a, b) { return a + (b - a) * progress; };
    }
    return blend(start.value, end.value, curve);
  }

  // La valeur à l'instant `time` (secondes du média source) ; `base` (la valeur de la card) vaut
  // avant la première image clé — et pour un instant illisible (NaN, infini).
  function valueAt(keys, time, base) {
    if (!keys || !keys.length) return base;
    if (!isNumber(time) || time < keys[0].time) return (base !== undefined && base !== null) ? base : keys[0].value;
    if (time >= keys[keys.length - 1].time) return keys[keys.length - 1].value;
    var low = 0, high = keys.length - 1;
    while (high - low > 1) {
      var middle = (low + high) >> 1;
      if (keys[middle].time <= time) low = middle; else high = middle;
    }
    return between(keys, low, (time - keys[low].time) / (keys[low + 1].time - keys[low].time));
  }

  // Un réglage rangé en ENTIER : `Math.round` — la règle de `setting_tracks.rounded`.
  function rounded(value) {
    if (isNumber(value)) return Math.round(value);
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      var out = {};
      Object.keys(value).forEach(function (name) { out[name] = rounded(value[name]); });
      return out;
    }
    return value;
  }

  global.WamaSettingTrack = { valueAt: valueAt, rounded: rounded, SHAPES: SHAPES,
                              EASING_HANDLES: EASING_HANDLES };
})(typeof window !== 'undefined' ? window : this);
