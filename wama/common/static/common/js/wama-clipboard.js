/**
 * wama-clipboard.js — le PRESSE-PAPIER commun de WAMA (2026-12-13, copier / coller des automations,
 * décisions de Fabien du jour : « un fonctionnement universel, commun, utilisable partout dans
 * WAMA »).
 *
 * Ce qu'on copie dans WAMA n'est pas du texte : c'est une DONNÉE d'une nature (une automation
 * aujourd'hui ; demain des notes, des segments, un style de texte). Le presse-papier la garde par
 * NATURE (`kind`) — une copie d'automation ne remplace pas une copie de notes —, telle que le
 * serveur l'a dite (la copie d'une piste de réglage : `services/setting_tracks.clip_of`), et la
 * rend à qui colle une donnée de la même nature. Il ne calcule rien : copier et coller sont des
 * gestes du serveur.
 *
 * Un TEXTE, lui, se copie par `WamaApp.copyText` (`wama-app-base.js`) : le presse-papier du SYSTÈME,
 * qu'on colle dans n'importe quel logiciel. Celui-ci garde une donnée que seul WAMA sait coller.
 *
 * Il est celui du NAVIGATEUR (`localStorage`, comme le presse-papier du système est celui de la
 * machine) : une copie faite dans une page se colle dans une autre, un autre onglet, une autre card,
 * une autre app ; et chaque page qui montre un bouton « Coller » l'apprend quand une copie arrive,
 * ici ou dans un autre onglet (`subscribe`). Sans stockage (navigation privée stricte), il garde la
 * copie le temps de la page.
 *
 * API (`window.WamaClipboard`) :
 *   put(kind, content)   garde `content` pour la nature `kind` (remplace la copie d'avant)
 *   get(kind)            la copie gardée pour `kind`, null sans elle
 *   subscribe(fn)        `fn(kind)` à chaque copie, ici ou dans un autre onglet ; rend `off()`
 */
(function (global) {
    'use strict';
    if (global.WamaClipboard) return;

    var STORE = 'wama.clipboard';
    var held = {};                      // le repli sans stockage, et la lecture de la page
    var stored = true;                  // faux dès qu'une écriture a échoué : la page garde la copie
    var listeners = [];

    function read() {
        if (!stored) return held;
        try { return JSON.parse(global.localStorage.getItem(STORE) || '{}') || {}; } catch (e) { return held; }
    }
    held = read();
    function tell(kind) {
        listeners.slice().forEach(function (fn) { try { fn(kind); } catch (e) { /* un abonné ne casse pas les autres */ } });
    }

    function put(kind, content) {
        if (!kind) return;
        var all = read();
        all[kind] = { content: content, at: Date.now() };
        held = all;
        // Stockage plein ou fermé : la copie reste celle de la page — jamais l'ancienne relue à sa
        // place (« ne rien perdre »).
        try { global.localStorage.setItem(STORE, JSON.stringify(all)); stored = true; } catch (e) { stored = false; }
        tell(kind);
    }

    function get(kind) {
        var one = read()[kind];
        return one && one.content != null ? one.content : null;
    }

    function subscribe(fn) {
        if (typeof fn !== 'function') return function () {};
        listeners.push(fn);
        return function () { listeners = listeners.filter(function (f) { return f !== fn; }); };
    }

    // Une copie faite dans un AUTRE onglet : la page l'apprend par l'événement du stockage.
    if (global.addEventListener) {
        global.addEventListener('storage', function (e) {
            if (e.key !== STORE || !stored) return;
            var before = held, now = read();
            held = now;
            Object.keys(now).forEach(function (kind) {
                if (!before[kind] || before[kind].at !== now[kind].at) tell(kind);
            });
        });
    }

    global.WamaClipboard = { put: put, get: get, subscribe: subscribe };
})(window);
