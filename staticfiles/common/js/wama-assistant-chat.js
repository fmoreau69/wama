/*
 * WamaAssistantChat — LE chat de l'assistant, partout dans WAMA.
 *
 * POURQUOI UNE SEULE BRIQUE. Jusqu'au 2026-09-26 deux codes affichaient la MÊME conversation :
 * ~200 lignes écrites dans le gabarit de l'accueil, et cette brique pour le volet droit. Deux
 * rendus d'un seul fil, donc deux endroits où corriger une bulle, deux façons de vocaliser, et
 * la certitude qu'ils divergent. Demande de Fabien (26/09) : « une brique commune complète qui
 * conserve bien les améliorations pour la vocalisation, et la porter sur la page d'accueil ».
 *
 * DEUX DENSITÉS, UN SEUL COMPORTEMENT (`data-density`) :
 *   • `full`    — l'accueil : bulles larges, bouton « Écouter » par réponse,
 *                 étapes d'outils dépliables avec leur résultat, mot d'attente déclaré ;
 *   • `compact` — le volet droit : le même fil, en 330 px de large.
 * Le modèle qui a répondu s'affiche au pied de chaque réponse dans les deux (`markModel`).
 * Ce qui change est de l'APPARENCE. Le fil, les gardes, la voix et le flux sont identiques —
 * c'est précisément ce que deux implémentations ne pouvaient pas garantir.
 *
 * LE FLUX (levier 5, `WAMA_LLM §1bis`). Si `data-stream-url` est déclarée, le tour passe par
 * SSE : la réponse s'écrit au fur et à mesure, les étapes d'outils apparaissent dès qu'elles
 * sont jouées, et la VOIX commence à la première phrase achevée au lieu d'attendre la fin.
 * ⚠ Repli AUTOMATIQUE sur le POST classique si le navigateur ne sait pas lire un flux, si le
 * serveur répond autre chose, ou si la connexion casse en route : le tour synchrone reste le
 * chemin de référence, jamais une voie morte.
 *
 * LA VOCALISATION N'EST PAS ICI. Elle est dans `wama-assistant-voice.js`, qui appelle le
 * service TTS — lequel applique côté SERVEUR le nettoyage qui compte (retrait des emojis,
 * respirations sur les fins de ligne et les incises, tableaux aplatis : `views._clean_text_for_tts`
 * et `_rendre_audible`). Cette brique ne fait que LUI DONNER le texte, entier ou au fil du flux.
 */
(function (global) {
  'use strict';

  var INPUT_MAX_HEIGHT_PX = 96;
  //: Sans lecture vocale (voix coupée), délai avant d'ouvrir la page demandée (`open_page`) :
  //: le temps de lire la réponse — elle reste dans le fil, rechargé sur la page suivante.
  var NAVIGATE_DELAY_MS = 1500;

  /** Un chemin de CETTE instance (`/anonymizer/`) — jamais une adresse externe ni `//hôte` :
   *  une page ouverte par un résultat d'outil ne doit pas pouvoir quitter WAMA. */
  function isLocalPath(url) {
    return typeof url === 'string' && url.charAt(0) === '/' && url.charAt(1) !== '/'
      && url.charAt(1) !== '\\';
  }

  //: Icône par outil — confort de lecture des étapes. Un outil absent prend l'icône générique :
  //: la table n'a donc jamais besoin d'être exhaustive, et un outil neuf ne casse rien.
  var TOOL_ICONS = {
    list_user_files: '📂', add_to_anonymizer: '➕', start_anonymizer: '▶️',
    get_anonymizer_status: '📊', sam3_examples: '💡', add_to_imager: '🎨',
    start_imager: '▶️', get_imager_status: '📊', add_to_enhancer: '✨',
    start_enhancer: '▶️', get_enhancer_status: '📊',
    add_to_synthesizer: '🗣️',
    start_synthesizer: '▶️', get_synthesizer_status: '📊', add_to_describer: '🔍',
    start_describer: '▶️', get_describer_status: '📊', add_to_transcriber: '🎤',
    start_transcriber: '▶️', get_transcriber_status: '📊', add_to_reader: '📄',
    start_reader: '▶️', get_reader_status: '📊', list_media_assets: '🗃️',
    get_media_asset_url: '🔗', charger_competence: '🎓', describe_tools: '📖', ask_claude_code: '🧑‍💻',
    find_user_files: '🔎', remember_fact: '🧠', open_page: '🧭',
  };

  function csrfToken() {
    if (global.WamaApp && global.WamaApp.csrfToken) return global.WamaApp.csrfToken();
    var m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : '';
  }

  function escapeHtml(text) {
    return String(text == null ? '' : text)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  // ── La MISE EN FORME d'une réponse (2026-12-26, Fabien : « des balises markdown et les tableaux
  // sont affichés en markdown sans être mis en forme ») ─────────────────────────────────────────
  // Le rendu Markdown de WAMA est au serveur (`docs_catalog.render_markdown`) ; celui-ci est sa
  // réplique dans la page, parce qu'une réponse S'ÉCRIT sous les yeux : chaque fragment se remet en
  // forme. `tests_assistant_job_progress` tient les deux ensemble. Trois écarts voulus : un retour à la
  // ligne se voit, un trait `---` sous un texte reste un trait, et une puce décalée de deux espaces
  // est une sous-liste même sous « 1. » — c'est ainsi que les modèles écrivent.
  //
  // SÛR : tout est échappé d'abord, enrichi ensuite, et seules les
  // adresses que le contrôle des liens de la réponse VÉRIFIE deviennent cliquables — http(s) et
  // fichiers `/media/` (2026-11-04 : le statut rend des adresses RELATIVES, que la réponse écrit
  // en `[📥 Télécharger](/media/…)` ; elles restaient en texte brut). Même motif que
  // `assistant_engine._URL_IN_TEXT`, qui retire du texte tout lien qu'aucun outil n'a donné ;
  // ni espace ni guillemet dans l'adresse : rien ne sort de l'attribut `href`.
  var LINK = /\[([^\]]+)\]\(((?:https?:\/\/|\/media\/)[^\s)\]>"'`]+)\)/g;
  var FENCE = /^\s*(`{3,}|~{3,})(.*)$/;
  var HEADING = /^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$/;
  var RULE = /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/;
  var QUOTE = /^ {0,3}> ?/;
  var ITEM = /^(\s*)([-*+•]|\d{1,9}[.)])(\s+)(.*)$/;
  var TABLE_RULE = /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$/;
  //: Au-delà, une citation ou une liste imbriquée se rend en texte simple.
  var MAX_DEPTH = 8;

  /** La règle commune des blocs de code (`doc_sections.code_fence`, `brick-text-sections.js`) :
   *  ce qui ouvre un bloc, '' sinon ; `closes` dit si la ligne ferme celui qu'`opened` a ouvert. Des
   *  tildes suivis d'autre chose qu'un nom de langage soulignent une erreur (`~~~~^^^^`, trace Python). */
  function fenceOf(line) {
    var m = FENCE.exec(line);
    if (!m || (m[1][0] === '`' ? m[2].indexOf('`') !== -1 : !/^\s*[\w+#.-]*\s*$/.test(m[2]))) return '';
    return m[1];
  }
  function closes(line, opened) {
    var m = FENCE.exec(line);
    return !!m && m[1][0] === opened[0] && m[1].length >= opened.length && !m[2].trim();
  }

  /** Le texte d'une ligne ou d'un paragraphe : code, liens, gras, italique, barré. Ce qui ne se
   *  relit plus (code, adresse, caractère protégé) est mis de côté le temps d'enrichir le reste. */
  function inlineHtml(text) {
    var kept = [];
    function keep(html) { kept.push(html); return '\u0000' + (kept.length - 1) + '\u0000'; }
    var h = escapeHtml(text)
      .replace(/(^|[^`])(`+)(?!`)([\s\S]*?[^`])\2(?!`)/g, function (all, before, ticks, code) {
        return before + keep('<code>' + code.replace(/^ (.*[^ ].*) $/, '$1') + '</code>');
      })
      .replace(/\\([*_`|~\[\]#])/g, function (all, char) { return keep(char); })
      .replace(LINK, function (all, label, url) {
        return keep('<a href="' + url + '" target="_blank" rel="noopener">') + label + keep('</a>');
      })
      .replace(/\*\*\*(?!\s)(.+?)\*\*\*/g, '<em><strong>$1</strong></em>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[^*\w])\*(?![\s*])([^*\n]*[^*\s])\*(?![*\w])/g, '$1<em>$2</em>')
      .replace(/(^|[^\w])_(?![\s_])([^_\n]*[^_\s])_(?!\w)/g, '$1<em>$2</em>')
      .replace(/~~(?!\s)(.+?)~~/g, '<s>$1</s>')
      .replace(/\n/g, '<br>');
    while (/\u0000\d+\u0000/.test(h)) {
      h = h.replace(/\u0000(\d+)\u0000/g, function (all, i) { return kept[i]; });
    }
    return h;
  }

  /** Les cellules d'une ligne de tableau ; `\|` est un trait écrit, pas une séparation. */
  function cellsOf(line) {
    return line.trim().replace(/^\|/, '').replace(/([^\\])\|$/, '$1').split(/\|/).reduce(function (out, part) {
      var last = out.length - 1;
      if (last >= 0 && /\\$/.test(out[last])) out[last] = out[last].slice(0, -1) + '|' + part;
      else out.push(part);
      return out;
    }, []).map(function (cell) { return cell.trim(); });
  }
  function opensTable(lines, i) {
    return i + 1 < lines.length && lines[i].indexOf('|') !== -1 && lines[i + 1].indexOf('|') !== -1
      && TABLE_RULE.test(lines[i + 1]) && cellsOf(lines[i]).length === cellsOf(lines[i + 1]).length;
  }
  function tableHtml(rows) {
    var sides = cellsOf(rows[1]).map(function (cell) {
      var left = cell[0] === ':', right = cell[cell.length - 1] === ':';
      return right ? (left ? 'center' : 'right') : left ? 'left' : '';
    });
    function row(line, tag) {
      var cells = cellsOf(line);
      return '<tr>' + sides.map(function (side, n) {
        return '<' + tag + (side ? ' style="text-align:' + side + '"' : '') + '>'
          + inlineHtml(cells[n] || '') + '</' + tag + '>';
      }).join('') + '</tr>';
    }
    var body = rows.slice(2).map(function (line) { return row(line, 'td'); }).join('');
    return '<div class="wama-assistant-table"><table><thead>' + row(rows[0], 'th') + '</thead>'
      + (body ? '<tbody>' + body + '</tbody>' : '') + '</table></div>';
  }

  /** La ligne `i` ouvre-t-elle un bloc ? Dans un paragraphe (`inText`), seule une liste numérotée qui
   *  commence à 1 l'interrompt : « 2026. » en début de ligne n'est pas un élément de liste. */
  function opensBlock(lines, i, inText) {
    var line = lines[i], item = ITEM.exec(line);
    return !!(fenceOf(line) || HEADING.test(line) || RULE.test(line) || QUOTE.test(line)
      || (item && (!inText || !/^\d/.test(item[2]) || parseInt(item[2], 10) === 1))
      || opensTable(lines, i));
  }

  function indentOf(line) { return /^\s*/.exec(line)[0].length; }

  /** Une liste, de sa première puce à la dernière : `{html, next}`. */
  function listHtml(lines, start, depth) {
    var first = ITEM.exec(lines[start]), indent = first[1].length, ordered = /^\d/.test(first[2]);
    var i = start, items = [];
    while (i < lines.length) {
      var m = ITEM.exec(lines[i]);
      if (!m || RULE.test(lines[i]) || m[1].length > indent + 1 || m[1].length < indent
          || /^\d/.test(m[2]) !== ordered) break;
      var inner = [m[4]], fence = fenceOf(m[4]);
      for (i += 1; i < lines.length; i += 1) {
        var line = lines[i];
        if (fence) {                                     // dans un bloc de code, rien ne ferme l'élément
          inner.push(line);
          if (closes(line, fence)) fence = '';
          continue;
        }
        if (!line.trim()) {                              // une ligne vide : l'élément continue s'il est décalé
          var next = i + 1;
          while (next < lines.length && !lines[next].trim()) next += 1;
          if (next < lines.length && indentOf(lines[next]) >= indent + 2) { inner.push(''); continue; }
          if (next < lines.length && ITEM.test(lines[next])) i = next;
          break;
        }
        if (indentOf(line) < indent + 2) break;
        inner.push(line);
        fence = fenceOf(line);
      }
      var shift = inner.slice(1).reduce(function (least, line) {
        return line.trim() ? Math.min(least, indentOf(line)) : least;
      }, Infinity);
      items.push([inner[0]].concat(inner.slice(1).map(function (line) {
        return line.slice(Math.min(shift, indentOf(line)));
      })));
    }
    var from = parseInt(first[2], 10), tag = ordered ? 'ol' : 'ul';
    return {
      next: i,
      html: '<' + tag + (ordered && from !== 1 ? ' start="' + from + '"' : '') + '>'
        + items.map(function (item) {
          var box = /^\[([ xX])\]\s/.exec(item[0]);
          if (box) item[0] = (box[1] === ' ' ? '☐ ' : '☑ ') + item[0].slice(box[0].length);
          return '<li>' + blocksHtml(item, depth + 1).replace(/^<p>([\s\S]*?)<\/p>/, '$1') + '</li>';
        }).join('') + '</' + tag + '>',
    };
  }

  function blocksHtml(lines, depth) {
    if (depth > MAX_DEPTH) return '<p>' + inlineHtml(lines.join('\n')) + '</p>';
    var out = '', i = 0, taken, m;
    while (i < lines.length) {
      var line = lines[i], fence = fenceOf(line);
      if (!line.trim()) { i += 1; continue; }
      if (fence) {                                       // pas encore fermé (flux) : jusqu'au bout du texte
        var shift = indentOf(line);
        for (taken = [], i += 1; i < lines.length && !closes(lines[i], fence); i += 1) {
          taken.push(lines[i].slice(Math.min(shift, indentOf(lines[i]))));
        }
        i += 1;
        out += '<pre><code>' + escapeHtml(taken.join('\n')) + '</code></pre>';
      } else if ((m = HEADING.exec(line))) {
        out += '<h' + m[1].length + '>' + inlineHtml(m[2]) + '</h' + m[1].length + '>';
        i += 1;
      } else if (RULE.test(line)) {
        out += '<hr>';
        i += 1;
      } else if (QUOTE.test(line)) {
        for (taken = []; i < lines.length && QUOTE.test(lines[i]); i += 1) taken.push(lines[i].replace(QUOTE, ''));
        out += '<blockquote>' + blocksHtml(taken, depth + 1) + '</blockquote>';
      } else if (opensTable(lines, i)) {
        for (taken = []; i < lines.length && lines[i].indexOf('|') !== -1; i += 1) taken.push(lines[i]);
        out += tableHtml(taken);
      } else if (ITEM.test(line)) {
        var list = listHtml(lines, i, depth);
        out += list.html;
        i = list.next;
      } else {
        for (taken = [line], i += 1; i < lines.length && lines[i].trim() && !opensBlock(lines, i, true); i += 1) {
          taken.push(lines[i]);
        }
        out += '<p>' + inlineHtml(taken.join('\n').replace(/^\s+|\s+$/g, '')) + '</p>';
      }
    }
    return out;
  }

  function toHtml(text) {
    return blocksHtml(String(text == null ? '' : text).replace(/\u0000/g, '').replace(/\r\n?/g, '\n').split('\n'), 0);
  }

  function Chat(root) {
    this.root = root;
    this.cfg = {
      density: root.dataset.density || 'compact',
      account: root.dataset.account || '',
      chatUrl: root.dataset.chatUrl,
      streamUrl: root.dataset.streamUrl || '',
      threadUrl: root.dataset.threadUrl || '',
      threadsUrl: root.dataset.threadsUrl || '',
      discussionsUrl: root.dataset.discussionsUrl || '',
      threadEl: root.dataset.threadEl || '',
      clearUrl: root.dataset.clearUrl || '',
      followUpsUrl: root.dataset.followUpsUrl || '',
      jobsUrl: root.dataset.jobsUrl || '',
      settingsUrl: root.dataset.settingsUrl || '',
      paramsScript: root.dataset.paramsScript || '',
      capsScript: root.dataset.capsScript || '',
      greeting: root.dataset.greeting || '',
      greetingHtml: root.dataset.greetingHtml || '',
      waiting: root.dataset.waiting || '',
      waitingAfterMs: parseInt(root.dataset.waitingAfterMs || '0', 10),
    };
    this.full = this.cfg.density === 'full';
    this.feed = root.querySelector('[data-assistant-feed]');
    this.input = root.querySelector('textarea');
    this.sendBtn = root.querySelector('[data-assistant-send]');
    this.statusEl = root.querySelector('[data-assistant-status]');
    this.waitTimer = null;
    this.deposits = [];               // fichiers GLISSÉS sur le chat, en attente d'envoi
    this.turn = Promise.resolve();    // le dernier tour lancé : le suivant l'attend (`send`)
    // La discussion affichée : '' = la première, null = pas encore connue (le volet la demande) — un
    // message part alors SANS la nommer, et le serveur l'écrit dans celle qui est ouverte.
    this.threadKey = root.dataset.threadKey === undefined ? null : root.dataset.threadKey;
    this.threadTitle = root.dataset.threadTitle || '';
    this.bind();
    this.loadThread();
  }

  Chat.prototype.bind = function () {
    var self = this;
    this.input.addEventListener('input', function () { self.autoGrow(); });
    this.input.addEventListener('keydown', function (e) {
      // Entrée envoie, Maj+Entrée saute une ligne — même geste dans les deux densités.
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); self.send(); }
    });
    this.sendBtn.addEventListener('click', function () { self.send(); });
    var form = this.root.querySelector('form');
    if (form) form.addEventListener('submit', function (e) { e.preventDefault(); self.send(); });
    if (global.WamaAssistantVoice) {
      global.WamaAssistantVoice.bindButton(this.root.querySelector('[data-assistant-voice]'));
    }
    var gear = this.root.querySelector('[data-assistant-settings]');
    if (gear) gear.addEventListener('click', function () { self.openSettings(); });
    this.bindDeposit();
    this.bindSentKeys();
    this.buildThreadMenu();
    this.autoGrow();
  };

  // ── MESSAGES ENVOYÉS, rappelés par ↑ / ↓ (2026-12-26) ─────────────────────────
  // Fabien : « l'historique des messages envoyés […] par appui sur les flèches haut/bas […] avec les
  // 100 derniers messages envoyés par conversation. Actuellement, je dois copier/coller mes précédents
  // messages en cas d'erreur ». ↑ remonte, ↓ redescend jusqu'au brouillon laissé ; un début de texte
  // tapé ne propose que les messages qui commencent ainsi ; les fichiers joints reviennent avec leur
  // message. La liste vient du fil SERVEUR (`conversation_store.sent_messages`), demandée au premier
  // appui ; ce que l'onglet a envoyé et que le fil n'a pas — serveur coupé, commande `/…` — y est
  // ajouté depuis `sessionStorage`, rangé par COMPTE et par discussion.
  var SENT_KEYS = { 'ArrowUp': 'previous_sent', 'ArrowDown': 'next_sent' };     // touche → action (`WamaKeys`)
  var SENT_LIMIT = 100;
  var SENT_CLOCK_MS = 60000;         // écart d'horloge admis entre la page et le serveur
  var SENT_PATIENCE_MS = 500;        // au-delà, un serveur lent laisse la place à ce que l'onglet a gardé

  Chat.prototype.bindSentKeys = function () {
    var self = this, keys = global.WamaKeys;
    if (!keys) return;
    keys.register({
      owner: 'assistant_panel', scope: 'brick', root: this.root,
      typing: function (e) { return e.target === self.input; },
      handle: function (e) {
        // Maj+flèche sélectionne ; une saisie en composition (accents, idéogrammes) garde ses flèches.
        if (e.target !== self.input || e.shiftKey || e.isComposing) return false;
        var action = global.WamaKeys.action(e, 'assistant_panel', SENT_KEYS);
        if (action === 'previous_sent') return self.recallSent(-1);
        if (action === 'next_sent') return self.recallSent(1);
        return false;
      },
    });
  };

  function sameSent(a, b) {
    return a.text === b.text && (a.files || []).join('\n') === (b.files || []).join('\n');
  }

  // Discussion pas encore connue (le volet la demande, le serveur peut être coupé) : rangés à part. N'y
  // reste que ce qui n'est écrit NULLE PART (`send` retire ce que le serveur a reçu) : la prochaine
  // discussion montrée le propose, quelle qu'elle soit (`claimEarly`).
  var UNKNOWN_THREAD = '?';
  Chat.prototype.sentStore = function (thread) {
    var key = thread === undefined ? this.threadKey : thread;
    return 'wama.assistant.sent:' + (this.cfg.account || '') + ':' + (key === null ? UNKNOWN_THREAD : key || '');
  };
  Chat.prototype.localSent = function (thread) {
    try { return JSON.parse(global.sessionStorage.getItem(this.sentStore(thread))) || []; } catch (e) { return []; }
  };
  Chat.prototype.keepLocalSent = function (list, thread) {
    try { global.sessionStorage.setItem(this.sentStore(thread), JSON.stringify(list.slice(-SENT_LIMIT))); }
    catch (e) { /* stockage refusé ou plein : le fil serveur reste la source */ }
  };
  /** Une discussion effacée n'a plus de messages à rappeler. */
  Chat.prototype.forgetSent = function (thread) {
    try { global.sessionStorage.removeItem(this.sentStore(thread)); } catch (e) { /* stockage refusé */ }
    this.sent = this.sentWalk = null;
  };

  /** Les messages perdus avant qu'une discussion soit connue : ↑ les rend dans celle qui se montre. */
  Chat.prototype.claimEarly = function (thread) {
    var early = this.localSent(null);
    if (!early.length) return;
    this.forgetSent(null);
    this.keepLocalSent(this.localSent(thread).concat(early), thread);
  };

  Chat.prototype.rememberSent = function (text, files) {
    var entry = { text: text, files: files, at: Date.now() };
    this.keepLocalSent(this.localSent().concat([entry]));
    if (this.sent) this.sent = arrangeSent(this.sent.concat([entry]));
    this.sentWalk = null;
    return entry;
  };

  /** Dans l'ordre d'envoi, une seule fois quand le même se suit, les derniers seulement. */
  function arrangeSent(list) {
    return list.sort(function (a, b) { return a.at - b.at; }).filter(function (entry, i, all) {
      return !i || !sameSent(entry, all[i - 1]);
    }).slice(-SENT_LIMIT);
  }

  Chat.prototype.loadSent = function () {
    var self = this;
    if (this.loading) return this.loading.then(function () { return self.loadSent(); });
    if (this.sent) return Promise.resolve(this.sent);
    if (!this.cfg.threadUrl) return Promise.resolve(arrangeSent(this.localSent()));
    // Discussion pas encore connue : ne rien dire, le serveur sert celle que le compte tient ouverte
    // (`views._thread_key`) ; une clé vide désignerait la PREMIÈRE.
    var key = this.threadKey;
    return fetch(this.cfg.threadUrl + '?sent=1' + (key === null ? '' : '&thread=' + encodeURIComponent(key)),
                 { headers: { Accept: 'application/json' } })
      .then(threadJson)
      .then(function (d) {
        if (self.threadKey !== key) return [];                   // on a changé de discussion
        var served = d.sent || [];
        var kept = self.localSent().filter(function (mine) {
          return !served.some(function (s) { return sameSent(s, mine) && s.at >= mine.at - SENT_CLOCK_MS; });
        });
        self.keepLocalSent(kept);
        self.sent = arrangeSent(served.concat(kept));
        return self.sent;
      })
      // Serveur injoignable : ceux de l'onglet, sans les retenir pour la liste entière.
      .catch(function () { return arrangeSent(self.localSent()); });
  };

  /** Le curseur est-il sur la PREMIÈRE ligne affichée (`up`), ou la dernière ? Ailleurs, la flèche se
   *  déplace dans le texte. Une ligne longue se replie : la zone se mesure sur sa copie. */
  Chat.prototype.caretAtEdge = function (up) {
    var input = this.input, at = input.selectionStart;
    if (at !== input.selectionEnd) return false;
    var before = input.value.slice(0, at), after = input.value.slice(at);
    if ((up ? before : after).indexOf('\n') !== -1) return false;
    var style = global.getComputedStyle(input), copy = document.createElement('div');
    ['font', 'letterSpacing', 'lineHeight', 'paddingLeft', 'paddingRight', 'tabSize', 'textIndent',
     'wordSpacing'].forEach(function (name) { copy.style[name] = style[name]; });
    copy.style.cssText += ';position:absolute;visibility:hidden;top:0;left:-9999px;box-sizing:border-box;'
      + 'white-space:pre-wrap;overflow-wrap:break-word;width:' + input.clientWidth + 'px';
    var edge = document.createElement('span'), caret = document.createElement('span');
    edge.textContent = caret.textContent = '\u200b';
    (up ? [edge, before, caret, after] : [before, caret, after, edge]).forEach(function (part) {
      copy.appendChild(typeof part === 'string' ? document.createTextNode(part) : part);
    });
    document.body.appendChild(copy);
    var same = edge.offsetTop === caret.offsetTop;
    copy.remove();
    return same;
  };

  /** Un appui sur ↑ (`step` -1) ou ↓ (1). Rend vrai quand la touche est PRISE : tant qu'on parcourt
   *  sans rien toucher, ou curseur au bord du texte ; sinon elle déplace le curseur, comme ailleurs. */
  Chat.prototype.recallSent = function (step) {
    var walk = this.sentWalk, input = this.input, self = this;
    if (walk && input.value !== walk.shown) walk = this.sentWalk = null;     // retouché : un brouillon
    if (!walk && step > 0) return false;
    var end = input.value.length;
    var untouched = walk && input.selectionStart === end && input.selectionEnd === end;
    if (!untouched && !this.caretAtEdge(step < 0)) return false;
    var seq = this.sendSeq, stepped = false, thread = this.threadKey, typed = input.value;
    function take(list, partial) {
      if (stepped || self.sendSeq !== seq) return;               // déjà servi, ou envoyé entre-temps
      if (thread !== null && self.threadKey !== thread) return;  // une autre discussion est montrée
      // Le texte a changé pendant l'attente, et pas par un appui précédent : ce qu'on tape reste.
      if (input.value !== typed && !(self.sentWalk && input.value === self.sentWalk.shown)) return;
      stepped = true;
      self.stepSent(list, step, partial);
    }
    this.loadSent().then(function (list) { take(list, !self.sent); });
    var kept = this.sent ? [] : arrangeSent(this.localSent());
    if (kept.length) setTimeout(function () { take(kept, true); }, SENT_PATIENCE_MS);
    return true;
  };

  /** Les messages qu'un parcours propose : ceux qui commencent comme le brouillon, sinon tous. */
  function sentLike(list, draft) {
    var begins = draft.trim().toLowerCase();
    var matching = begins ? list.filter(function (m) {
      return m.text !== draft && m.text.toLowerCase().indexOf(begins) === 0;
    }) : list;
    return (matching.length ? matching : list).slice();
  }

  // `partial` : la liste n'est que celle de l'onglet ; celle du serveur la complète dès qu'elle est là.
  Chat.prototype.stepSent = function (list, step, partial) {
    var walk = this.sentWalk;
    if (!walk) {
      if (step > 0 || !list.length) return;
      var draft = this.input.value, items = sentLike(list, draft);
      walk = this.sentWalk = { items: items, at: items.length, draft: draft, partial: partial,
                               files: this.deposits.slice() };
    } else if (walk.partial && !partial) {
      var here = walk.items[walk.at];
      walk.items = sentLike(list, walk.draft);
      walk.partial = false;
      for (walk.at = walk.items.length - 1; walk.at > 0 && !sameSent(walk.items[walk.at], here);) walk.at--;
    }
    var at = walk.at + step;
    if (at < 0) return;
    if (at >= walk.items.length) {                  // redescendu : le brouillon laissé
      this.sentWalk = null;
      this.fillInput(walk.draft, walk.files);
      return;
    }
    walk.at = at;
    walk.shown = walk.items[at].text;
    this.fillInput(walk.shown, (walk.items[at].files || []).map(function (path) {
      return { path: path, name: String(path).split('/').pop() };
    }));
  };

  Chat.prototype.fillInput = function (text, deposits) {
    this.input.value = text;
    this.deposits = deposits;
    this.renderDeposits();
    this.autoGrow();
    this.input.setSelectionRange(text.length, text.length);
  };

  // ── DISCUSSIONS (2026-12-04, `ROADMAP §19.5` marche 1) ────────────────────────
  // Fabien : « un menu déroulant avec toutes les discussions d'un utilisateur et la possibilité
  // d'entamer de nouvelles discussions ». Une barre au-dessus du fil, dans les deux densités : le
  // titre de la discussion affichée ouvre la liste (revenir, renommer, supprimer), « + » en ouvre
  // une vierge — l'ancienne est gardée, quand « Effacer » supprime celle-ci. Construite ici : un
  // gabarit ne déclare que `data-threads-url`, et sans elle le chat reste à un seul fil.
  // Chaque message dit la discussion où il est écrit (`thread`) : deux onglets peuvent en montrer
  // deux. Le compte retient la dernière ouverte (`conversation_store.open_key`).
  Chat.prototype.buildThreadMenu = function () {
    if (!this.cfg.threadsUrl) return;
    var self = this;
    var bar = document.createElement('div');
    bar.className = 'wama-assistant-threads';
    bar.innerHTML = '<div class="dropdown">'
      + '<button type="button" class="btn btn-sm btn-outline-emphasis dropdown-toggle" '
      + 'data-bs-toggle="dropdown" data-bs-auto-close="outside" aria-expanded="false" '
      + 'title="Vos discussions avec l’assistant" data-thread-menu>'
      + '<i class="fas fa-comments me-1" aria-hidden="true"></i><span data-thread-title></span></button>'
      + '<ul class="dropdown-menu wama-assistant-thread-list" data-thread-list></ul></div>'
      + '<button type="button" class="btn btn-sm btn-outline-emphasis" data-thread-new '
      + 'title="Nouvelle discussion — celle-ci est gardée" aria-label="Nouvelle discussion">'
      + '<i class="fas fa-plus" aria-hidden="true"></i></button>';
    this.root.insertBefore(bar, this.root.firstChild);
    this.threadBar = bar;
    bar.querySelector('[data-thread-new]').addEventListener('click', function () {
      self.threadAction({ action: 'new' });
    });
    bar.querySelector('[data-thread-menu]').addEventListener('show.bs.dropdown', function () { self.listThreads(); });
    this.paintThread();
  };

  Chat.prototype.paintThread = function () {
    var label = this.threadBar && this.threadBar.querySelector('[data-thread-title]');
    if (label) label.textContent = this.threadTitle || 'Nouvelle discussion';
  };

  Chat.prototype.listThreads = function () {
    var self = this;
    return fetch(this.cfg.threadsUrl, { headers: { Accept: 'application/json' } })
      .then(threadJson)
      .then(function (d) { self.renderThreads(d.threads || []); })
      .catch(function () { self.renderThreads([]); });
  };

  Chat.prototype.renderThreads = function (threads) {
    var self = this;
    var list = this.threadBar.querySelector('[data-thread-list]');
    list.innerHTML = '';
    if (!threads.length) {
      var none = document.createElement('li');
      none.className = 'dropdown-item-text small';
      none.textContent = 'Aucune discussion enregistrée.';
      list.appendChild(none);
    }
    threads.forEach(function (thread) {
      if (thread.key === self.threadKey && self.threadTitle !== thread.title) {   // nommée depuis
        self.threadTitle = thread.title;
        self.paintThread();
      }
      var row = document.createElement('li');
      row.className = 'wama-assistant-thread' + (thread.key === self.threadKey ? ' is-open' : '');
      var open = document.createElement('button');
      open.type = 'button';
      open.className = 'dropdown-item';
      open.title = thread.title;
      if (thread.key === self.threadKey) open.setAttribute('aria-current', 'true');
      var name = document.createElement('span');
      name.className = 'wama-assistant-thread-name';
      name.textContent = thread.title;
      var when = document.createElement('small');
      // Une discussion née ailleurs (un message privé Discord, 2026-12-06) dit d'où elle vient.
      when.textContent = (thread.place ? thread.place + ' · ' : '')
        + global.WamaApp.relativeTime(thread.updated_at);
      open.appendChild(name);
      open.appendChild(when);
      open.addEventListener('click', function () {
        self.threadAction({ action: 'open', thread: thread.key });
      });
      row.appendChild(open);
      [['fa-pen', 'Renommer', function () { self.renameThread(thread); }],
       ['fa-trash', 'Supprimer', function () { self.deleteThread(thread); }]].forEach(function (act) {
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn btn-sm btn-link';
        btn.title = act[1];
        btn.setAttribute('aria-label', act[1] + ' « ' + thread.title + ' »');
        btn.innerHTML = '<i class="fas ' + act[0] + '" aria-hidden="true"></i>';
        btn.addEventListener('click', act[2]);
        row.appendChild(btn);
      });
      list.appendChild(row);
    });
    // La PAGE des discussions (registre `discussions`, 2026-12-23) : le menu reste le sélecteur
    // rapide ; chercher, lire, partager se font là, avec les gestes de toute famille.
    if (this.cfg.discussionsUrl) {
      var all = document.createElement('li');
      all.innerHTML = '<hr class="dropdown-divider">';
      var link = document.createElement('a');
      link.className = 'dropdown-item small';
      link.href = this.cfg.discussionsUrl;
      link.setAttribute('data-thread-all', '');
      link.innerHTML = '<i class="fas fa-table-cells-large me-1" aria-hidden="true"></i>Toutes les discussions…';
      all.appendChild(link);
      list.appendChild(all);
    }
  };

  Chat.prototype.closeThreadMenu = function () {
    var toggle = this.threadBar && this.threadBar.querySelector('[data-thread-menu]');
    if (toggle && global.bootstrap && global.bootstrap.Dropdown) {
      global.bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
    }
  };

  Chat.prototype.renameThread = function (thread) {
    var self = this;
    this.closeThreadMenu();
    return global.WamaApp.ask({ text: 'Renommer la discussion', okLabel: 'Renommer', danger: false,
                                input: { label: 'Titre', value: thread.title } })
      .then(function (answer) {
        if (!answer.ok || !answer.value) return null;
        return self.threadAction({ action: 'rename', thread: thread.key, title: answer.value });
      });
  };

  Chat.prototype.deleteThread = function (thread) {
    var self = this;
    this.closeThreadMenu();
    return global.WamaApp.ask({ text: 'Supprimer la discussion « ' + thread.title + ' » ?\n'
                                + 'Ses messages sont perdus ; les fichiers et les cards restent.',
                                okLabel: 'Supprimer' })
      .then(function (answer) {
        return answer.ok ? self.threadAction({ action: 'delete', thread: thread.key }) : null;
      });
  };

  /** Un geste sur les discussions, joué par le serveur. Ce que la page montre ne change que si le
   *  geste la concerne : renommer ou supprimer une AUTRE discussion laisse celle-ci en place. */
  Chat.prototype.threadAction = function (body) {
    var self = this;
    var here = body.action === 'new' || body.action === 'open'
      || (body.action === 'delete' && body.thread === this.threadKey);
    return fetch(this.cfg.threadsUrl, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify(body),
    }).then(function (r) {
      return (global.WamaApp && global.WamaApp.jsonOrExplain) ? global.WamaApp.jsonOrExplain(r) : r.json();
    }).then(function (data) {
      if (data.error) throw new Error(data.error);
      if (body.action === 'rename' && body.thread === self.threadKey) {
        self.threadTitle = body.title;
        self.paintThread();
      }
      if (body.action === 'delete') self.forgetSent(body.thread);
      if (!here) return null;
      self.closeThreadMenu();
      // Le geste a pu viser une autre discussion que celle que le COMPTE tient pour ouverte (deux
      // onglets) : supprimer celle qu'on affiche montre celle que le serveur a rendue.
      return self.showThread(data);
    }).catch(function (e) {
      if (global.WamaApp && global.WamaApp.toast) global.WamaApp.toast(e.message, 'error');
    });
  };

  /** Montre une discussion. Un tour EN COURS dans celle qu'on quitte n'est pas perdu : on cesse de
   *  l'écouter, le serveur le finit et l'écrit là où la question a été posée (`followRunning`). */
  Chat.prototype.showThread = function (data) {
    var self = this;
    if (this.isBusy()) this.abort();
    this.pendingThread = null;          // celle-ci est choisie : plus aucune autre à suivre
    if (global.WamaAssistantVoice) global.WamaAssistantVoice.stop();
    return Promise.resolve(this.turn).then(function () {
      self.takeThread(data);
      self.setStatus('');
      self.render(data.entries || []);
      self.input.focus();
    });
  };

  /** La réponse d'une route de discussion. Un refus (session expirée, panne) n'est PAS un fil vide. */
  function threadJson(r) {
    return r.json().then(function (data) {
      if (!r.ok || data.error) throw new Error(data.error || 'HTTP ' + r.status);
      return data;
    });
  }

  Chat.prototype.takeThread = function (data) {
    var same = this.threadKey === (data.thread || '');
    this.claimEarly(data.thread || '');
    this.threadKey = data.thread || '';
    this.threadTitle = data.title || '';
    this.sent = null;                    // les messages envoyés sont ceux de CETTE discussion
    if (!same) this.sentWalk = null;     // la même relue (fin d'un tour suivi) : on y parcourt encore
    this.paintThread();
    // Un tour DÛ à l'écran (`owed`, `send`) l'est dans la discussion où il a été repris : une AUTRE
    // ne le doit pas — elle dit elle-même ses tours en cours à sa lecture (`running`). Gardé, le
    // premier message envoyé ici se finissait par le suivi d'un tour qui n'y court pas (2026-12-26).
    if (!same) this.owed = false;
  };

  /** Un tour COURT ENCORE dans cette discussion (quittée en pleine réponse, ou page rechargée) : sa
   *  question et l'attente s'y remontrent, jusqu'à ce que le serveur ait écrit la réponse. */
  var RUNNING_POLL_MS = 4000;
  var RUNNING_MAX_FAILS = 15;        // une minute sans réponse du serveur : on cesse d'attendre
  // `quiet` : la question est déjà à l'écran (le tour a été REPRIS par un message envoyé pendant sa
  // réponse, `send`) — on n'y rajoute que l'attente, et l'on relit la discussion à sa fin.
  Chat.prototype.followRunning = function (running, quiet) {
    if (!this.cfg.threadUrl) return;
    var self = this, key = this.threadKey || '', fails = 0;
    var watch = this.running = {};
    var told = 0, partial = null, saidLast = null, turn = (running || {}).turn;
    // Ce que le tour a DÉJÀ montré sur la page quittée (`said`, `steps` — le serveur le retient) :
    // redit au-dessus de l'attente, complété à chaque passage, remplacé par le fil à la fin.
    function showShown(state) {
      if (quiet) return;                         // repris sur cette page : déjà à l'écran
      var steps = (state.steps || []).slice(told);
      if (steps.length) {
        self.feed.insertBefore(self.toolSteps(steps), partial || self.waitingEl || null);
        told += steps.length;
      }
      if (!state.said || state.said === saidLast) return;   // rien de neuf : la bulle reste (sélection)
      saidLast = state.said;
      var bubble = self.bubble(state.said, 'assistant');
      if (partial) self.feed.replaceChild(bubble, partial);
      else self.feed.insertBefore(bubble, self.waitingEl || null);
      partial = bubble;
    }
    if (!quiet) this.feed.appendChild(this.bubble(running.content, 'user'));
    if (running) {
      this.startWaiting();
      showShown(running);
      this.showProgress(running.doing);
    }
    function again() {
      if (self.running !== watch) return;
      fetch(self.cfg.threadUrl + '?thread=' + encodeURIComponent(key),
            { headers: { Accept: 'application/json' } })
        .then(threadJson)
        .then(function (d) {
          if (self.running !== watch) return;
          fails = 0;
          var still = (d.entries || []).filter(function (e) { return e.type === 'running'; })[0];
          // Ce que le tour FAIT se relit à chaque passage (« depuis 4 min — Avis 3/5 reçu »).
          // Un AUTRE tour que celui qu'on suivait (deux couraient, l'un a fini) : le fil se relit en
          // entier, sa question comprise — jamais son texte sous la question du premier.
          if (still && (!turn || !still.turn || still.turn === turn)) {
            showShown(still);
            self.showProgress(still.doing);
            setTimeout(again, RUNNING_POLL_MS);
            return;
          }
          self.takeThread(d);
          self.render(d.entries || []);
        })
        .catch(function () {
          if (self.running !== watch) return;
          if (++fails >= RUNNING_MAX_FAILS) { self.stopRunning(); return; }
          setTimeout(again, RUNNING_POLL_MS);
        });
    }
    setTimeout(again, RUNNING_POLL_MS);
  };

  /** On reprend la parole, ou l'on change de discussion : plus rien à attendre ici. */
  Chat.prototype.stopRunning = function () {
    if (!this.running) return;
    this.running = null;
    this.stopWaiting();
  };

  // ── Réglages : la modale ⚙ COMMUNE des apps (2026-10-18) ──────────────────────
  // Le même schéma que la section « Paramètres » du volet de l'accueil (`assistant/params.py`,
  // contexte `item` pour la modale), lu par la route de réglages (GET : schéma, groupes,
  // valeurs) et enregistré par elle (POST du formulaire de `WamaParams.settingsModal`). C'est le
  // chemin du mode simplifié — volets masqués — et du mini-chat des autres pages, qui n'avait
  // aucun accès aux réglages. `wama-params.js` n'est pas global (chaque surface qui rend un
  // schéma le charge) : chargé ici à la première ouverture, par la plomberie commune
  // (`WamaApp.loadScript`).
  Chat.prototype.openSettings = function () {
    var url = this.cfg.settingsUrl;
    if (!url) return Promise.resolve(null);
    var ready = global.WamaParams ? Promise.resolve()
      : (this.cfg.paramsScript ? global.WamaApp.loadScript(this.cfg.paramsScript)
                               : Promise.reject(new Error('WamaParams')));
    // La règle des voix du champ « Voix » (`cap_from` en mode `voices`, 2026-10-28) : sans elle,
    // le champ offrirait la voix d'un moteur sous un autre. Son absence n'empêche pas la modale.
    var caps = (global.WamaModelCaps || !this.cfg.capsScript) ? Promise.resolve()
      : global.WamaApp.loadScript(this.cfg.capsScript).catch(function () {});
    return Promise.all([ready, caps]).then(function () {
      return fetch(url, { headers: { 'Accept': 'application/json' } });
    }).then(function (r) { return r.json(); }).then(function (d) {
      return global.WamaParams.settingsModal({
        id: 'Assistant', title: "Réglages de l'assistant", titleIcon: 'fa-gear',
        schema: d.schema, groups: d.groups, values: d.values, context: 'item',
        saveUrl: url, csrf: csrfToken(),
        // Le volet de l'accueil, s'il est rendu, se recale sur ce qui vient d'être enregistré.
        onSaved: function () {
          if (document.dispatchEvent && global.CustomEvent) {
            document.dispatchEvent(new CustomEvent('wama:assistant-settings'));
          }
        },
      });
    }).catch(function () {
      if (global.WamaApp && global.WamaApp.toast) global.WamaApp.toast('Réglages indisponibles', 'error');
    });
  };

  // ── Fichiers GLISSÉS sur le chat (2026-10-18, le geste de Discord) ───────────────────
  // Déposés dans l'espace de l'utilisateur par le geste PARTAGÉ (`WamaFM.upload` →
  // `/filemanager/api/upload/` → `enregistrer_fichier_utilisateur`, celui de Discord et de l'API),
  // montrés en pastilles sous la saisie, puis envoyés AVEC le message (ou seuls : le serveur fait
  // demander « Que puis-je en faire ? », `assistant_engine.message_with_deposits`). L'assistant
  // inspecte et propose : fichier de travail, de référence, lot, RAG…
  // Un fichier glissé depuis l'ARBRE de fichiers (volet gauche, mode normal) est déjà dans cet
  // espace : le chat se déclare cible de l'arbre (`data-fm-designate`) et reçoit son CHEMIN
  // (`filemanager:designate`) — rien n'est re-téléversé.
  // « JOINDRE » (2026-10-27, Fabien : sur un téléphone, « charger des fichiers via le bouton de
  // l'assistant, sans besoin de passer par le filemanager ou de faire un drag&drop ») : le
  // sélecteur du système — sur un téléphone, il propose aussi la galerie et l'appareil photo —,
  // puis le MÊME dépôt que le glisser. C'est ce qui rendait le mode simplifié nécessaire.
  Chat.prototype.bindDeposit = function () {
    var self = this;
    var root = this.root;
    var attach = root.querySelector('[data-assistant-attach]');
    if (!attach) return;             // le chat d'un visiteur sans compte : aucun fichier, par aucun geste
    var picker = document.createElement('input');
    picker.type = 'file';
    picker.multiple = true;
    picker.hidden = true;
    picker.setAttribute('data-assistant-picker', '');
    root.appendChild(picker);
    attach.addEventListener('click', function () { picker.click(); });
    picker.addEventListener('change', function () {
      var files = Array.prototype.slice.call(picker.files || []);
      picker.value = '';
      self.deposit(files);
    });
    // La valeur NOMME l'app qui reçoit (2026-11-17) : « Envoyer vers » livre ici ce qu'on confie
    // à l'assistant (`WamaSendTo.deliver`, app déclarée `receives_designations`).
    root.setAttribute('data-fm-designate', 'assistant');
    root.addEventListener('filemanager:designate', function (e) {
      self.designate((e.detail && e.detail.files) || []);
    });
    root.addEventListener('dragover', function (e) {
      if (!e.dataTransfer || Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') === -1) return;
      e.preventDefault();
      root.classList.add('wama-assistant-dragover');
    });
    root.addEventListener('dragleave', function (e) {
      if (!root.contains(e.relatedTarget)) root.classList.remove('wama-assistant-dragover');
    });
    root.addEventListener('drop', function (e) {
      if (!e.dataTransfer || !e.dataTransfer.files || !e.dataTransfer.files.length) return;
      e.preventDefault();
      root.classList.remove('wama-assistant-dragover');
      self.deposit(Array.prototype.slice.call(e.dataTransfer.files));
    });
  };

  Chat.prototype.deposit = function (files) {
    var self = this;
    if (!files.length || !global.WamaFM || !global.WamaFM.upload) return Promise.resolve([]);
    this.setStatus('Dépôt de ' + files.length + ' fichier(s)…');
    return global.WamaFM.upload(files, csrfToken()).then(function (d) {
      var uploaded = (d && d.uploaded) || [];
      uploaded.forEach(function (u) { self.deposits.push({ path: u.path, name: u.name }); });
      self.renderDeposits();
      self.setStatus(uploaded.length ? '' : ('Dépôt impossible : ' + ((d && d.error) || 'erreur')));
      self.input.focus();
      return uploaded;
    }).catch(function () { self.setStatus('Dépôt impossible : erreur réseau'); return []; });
  };

  /** Fichiers DÉSIGNÉS par leur chemin (`[{path, name?}]`, glissés depuis l'arbre). */
  Chat.prototype.designate = function (files) {
    var self = this;
    files.forEach(function (f) {
      if (!f || !f.path) return;
      if (self.deposits.some(function (d) { return d.path === f.path; })) return;
      self.deposits.push({ path: f.path, name: f.name || String(f.path).split('/').pop() });
    });
    this.renderDeposits();
    this.input.focus();
  };

  Chat.prototype.renderDeposits = function () {
    var self = this;
    if (!this.depositsEl) {
      this.depositsEl = document.createElement('div');
      this.depositsEl.className = 'wama-assistant-deposits';
      var row = this.input.parentNode;
      row.parentNode.insertBefore(this.depositsEl, row);
    }
    this.depositsEl.innerHTML = '';
    this.deposits.forEach(function (d, i) {
      var chip = document.createElement('span');
      chip.className = 'badge bg-secondary me-1 mb-1 wama-assistant-deposit';
      chip.title = d.path;
      chip.textContent = '📎 ' + d.name + ' ';
      var x = document.createElement('button');
      x.type = 'button';
      x.className = 'btn-close ms-1';
      x.style.fontSize = '.6em';
      x.title = 'Ne pas joindre';
      x.addEventListener('click', function () { self.deposits.splice(i, 1); self.renderDeposits(); });
      chip.appendChild(x);
      self.depositsEl.appendChild(chip);
    });
    this.depositsEl.hidden = !this.deposits.length;
  };

  Chat.prototype.autoGrow = function () {
    this.input.style.height = 'auto';
    var h = Math.min(this.input.scrollHeight, INPUT_MAX_HEIGHT_PX);
    this.input.style.height = h + 'px';
    this.input.style.overflowY = this.input.scrollHeight > INPUT_MAX_HEIGHT_PX ? 'auto' : 'hidden';
  };

  Chat.prototype.scrollToEnd = function () { this.feed.scrollTop = this.feed.scrollHeight; };

  Chat.prototype.setStatus = function (text) {
    if (this.statusEl) this.statusEl.textContent = text || '';
  };

  // ── Rendu ────────────────────────────────────────────────────────────────────
  Chat.prototype.bubble = function (content, role, model) {
    var wrap = document.createElement('div');
    wrap.className = 'wama-assistant-line wama-assistant-line-' + role;
    var bubble = document.createElement('div');
    bubble.className = 'wama-assistant-msg wama-assistant-msg-' + role;
    if (role === 'assistant') this.fill(bubble, content);
    else bubble.textContent = content;
    if (role === 'assistant') this.markModel(bubble, model);
    wrap.appendChild(bubble);
    var self = this;
    // « Copier » : le texte d'un message, dans les deux densités — la demande comme la réponse
    // (2026-11-12). Lu au clic : une réponse en flux se remplit après la création de sa bulle.
    if (role === 'assistant' || role === 'user') {
      var copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'btn btn-sm btn-link text-secondary p-0 ms-1 align-top wama-assistant-copy';
      copy.title = 'Copier';
      copy.setAttribute('aria-label', 'Copier ce message');
      copy.innerHTML = '<i class="fas fa-copy" style="font-size:.8em" aria-hidden="true"></i>';
      copy.addEventListener('click', function () {
        global.WamaApp.copyText(self.textOf(bubble), copy);
      });
      wrap.appendChild(copy);
    }
    // « Écouter » : le geste commun de la voix (`bindListenButton`) — lu même quand la voix est
    // coupée ; pendant sa lecture, le bouton l'arrête, puis la relance du début.
    var voice = global.WamaAssistantVoice;
    if (this.full && role === 'assistant' && voice && voice.bindListenButton) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-sm btn-link text-secondary p-0 ms-1 align-top';
      btn.innerHTML = '<i class="fas fa-volume-up" style="font-size:.8em" aria-hidden="true"></i>';
      voice.bindListenButton(btn, function () { return self.textOf(bubble); });
      wrap.appendChild(btn);
    }
    return wrap;
  };

  /** Le MODÈLE qui a répondu, au pied de la réponse — dans les DEUX densités (2026-10-30,
   *  Fabien : « il faut toujours indiquer le modèle utilisé »). Il n'était posé qu'en `full` : au
   *  volet droit, il ne restait que la ligne d'état, que le tour suivant écrase. Un seul geste
   *  pour la bulle rendue d'un bloc et pour celle que le flux a remplie. */
  Chat.prototype.markModel = function (bubble, model) {
    if (!model) return;
    var badge = document.createElement('div');
    badge.className = 'wama-assistant-model';
    badge.textContent = model;
    bubble.appendChild(badge);
  };

  /** Bulle d'ERREUR d'un tour. Le modèle CHOISI est saturé (2026-10-13) : le serveur PROPOSE le
   *  relais que le choix automatique prendrait (`fallback`) — un clic renvoie le même message
   *  avec ce modèle, pour ce message seul ; le réglage de l'utilisateur ne change pas. */
  Chat.prototype.errorBubble = function (result, message) {
    var line = this.bubble((result && result.error) || 'Erreur', 'error');
    var relay = result && result.fallback;
    var files = this.lastFiles || [];        // le relais renvoie aussi les fichiers déposés
    if (relay && relay.model_key && message) {
      var self = this;
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-sm btn-outline-secondary ms-2 align-top';
      btn.textContent = 'Répondre avec ' + (relay.label || relay.model_key);
      btn.addEventListener('click', function () {
        btn.disabled = true;
        self.send({ message: message, model: relay.model_key, files: files });
      });
      line.appendChild(btn);
    }
    return line;
  };

  /** La réponse mise en forme dans sa bulle, qui garde le texte d'origine (`textOf`). */
  Chat.prototype.fill = function (bubble, text) {
    bubble._said = text == null ? '' : String(text);
    bubble.innerHTML = toHtml(bubble._said);
  };

  /** Ce que « Copier » et « Écouter » prennent : le texte D'ORIGINE d'une réponse, comme l'aperçu commun
   *  (`media-preview.js`, `textOf`) — la mise en forme retire les puces, les numéros et les traits d'un
   *  tableau, que la voix sait lire (`tts_text`, côté serveur). */
  Chat.prototype.textOf = function (bubble) {
    return bubble._said === undefined ? bubble.textContent || '' : bubble._said;
  };

  Chat.prototype.toolSteps = function (steps) {
    var div = document.createElement('div');
    div.className = 'wama-assistant-steps';
    var full = this.full, files = [];
    (steps || []).forEach(function (step) {
      var icon = TOOL_ICONS[step.tool] || '🔧';
      // Un outil qui REND un fichier : son lien se montre sous l'étape, que le modèle l'ait écrit dans
      // sa réponse ou non. La liste est celle du SERVEUR (`step.files`, `tool_trace.rendered_files` :
      // la déclaration que lit aussi la passerelle pour ses pièces jointes) ; une étape écrite avant
      // elle (2026-12-26) garde sa lecture d'alors, `output_url` au premier niveau.
      var out = step.result && !step.result.error && step.result.output_url;
      var rendered = step.files || (typeof out === 'string'
        ? [{ url: out, name: step.result.name || out.split('/').pop() }] : []);
      rendered.forEach(function (file) {
        // Une adresse du serveur lui-même, jamais un autre site.
        if (file && typeof file.url === 'string' && /^\/[^\/]/.test(file.url)) {
          files.push({ url: file.url, name: file.name || file.url.split('/').pop() });
        }
      });
      // `ok` : la règle du serveur (`tool_trace.result_error`). Une action gardée jusqu'à l'accord de
      // l'utilisateur n'est ni faite ni refusée.
      var failed = step.ok === false || !!(step.result && step.result.error);
      var held = !!(step.result && step.result.awaiting_user_approval);
      var why = failed ? String((step.result && (step.result.error || step.result.reason)) || '') : '';
      if (!full) {
        var line = document.createElement('div');
        line.className = failed ? 'wama-assistant-step-ko' : '';
        line.textContent = icon + ' ' + step.tool + (failed ? ' ❌' : held ? ' ⏳' : ' ✅');
        if (failed) line.title = why;
        div.appendChild(line);
        return;
      }
      // Densité pleine : le résultat est consultable, replié par défaut.
      var details = document.createElement('details');
      var summary = document.createElement('summary');
      summary.className = failed ? 'wama-assistant-step-ko' : '';
      summary.textContent = failed
        ? icon + ' ' + step.tool + ' → ❌ ' + why
        : icon + ' ' + step.tool + (held ? ' → ⏳' : ' → ✅');
      var pre = document.createElement('pre');
      pre.textContent = JSON.stringify(step.result, null, 2);
      details.appendChild(summary);
      details.appendChild(pre);
      div.appendChild(details);
    });
    files.forEach(function (file) {
      var line = document.createElement('div');
      var link = document.createElement('a');
      link.className = 'wama-assistant-output';
      link.href = file.url;
      link.target = '_blank';
      link.rel = 'noopener';
      link.textContent = '📎 ' + file.name;
      line.appendChild(link);
      div.appendChild(line);
    });
    return div;
  };

  // ── Progression des JOBS lancés par un tour (2026-10-20) ─────────────────────
  // Demande de Fabien : « que l'utilisateur sache où en est le statut du job sans avoir à
  // redemander pour un traitement long ». Sous la réponse qui a lancé un traitement, la MÊME
  // lecture que sa card : le serveur rend l'état de chaque élément (`ai_chat_jobs` →
  // `tool_api.job_progress` : progression vivante, place dans la file GPU), la forme est celle du
  // bloc commun des cards (`common/_card_progress.html` : badge, barre, %, ETA), l'ETA vient de
  // `WamaEta` (débit observé, l'a priori de l'élément en amorce), et la boucle est `WamaApp.Poller`.
  // Le libellé et la couleur d'un état sont ceux du serveur (`WamaApp.statusLabel` / `statusBadge`,
  // `state_presentation`), la place dans la file GPU est la pastille même de la card
  // (`WamaSchedule.queueChip`) — rien n'est réécrit ici.
  // À la fin d'un élément, la relève de la cloche est demandée tout de suite : sa fin est racontée
  // par le chemin existant (`job_follow_ups`), une fois, au lieu d'attendre le tour de la cloche.
  var JOB_POLL_MS = 3000;
  var jobBlockSeq = 0;

  // Un LOT lancé se suit sous sa propre clé (`ai_chat_jobs` : `batch:famille:id`).
  function jobKey(job) { return (job.kind === 'batch' ? 'batch:' : '') + job.family + ':' + job.id; }

  function statusLabel(status) {
    return (global.WamaApp && global.WamaApp.statusLabel) ? global.WamaApp.statusLabel(status) : status;
  }

  function statusBadge(status) {
    return (global.WamaApp && global.WamaApp.statusBadge) ? global.WamaApp.statusBadge(status)
                                                          : 'bg-secondary';
  }

  Chat.prototype.jobRow = function (job) {
    var row = document.createElement('div');
    row.className = 'wama-assistant-job';
    row.dataset.jobKey = jobKey(job);
    // Le bloc commun « statut + progression » (`WamaApp.progressBlockHtml`, celui de la card
    // d'une installation du model manager — extrait d'ici le 2026-11-06).
    row.innerHTML = global.WamaApp.progressBlockHtml('wama-assistant-job-name');
    nameJob(row.querySelector('.wama-assistant-job-name'), job);
    this.paintJob(row, job);
    this.mountFaces(row, job);
    // Sous l'aperçu, la place des liens d'un lot : ce que le ⬇ de la card donne, et sa page.
    var links = document.createElement('div');
    links.className = 'small mt-1 wama-assistant-job-links';
    links.hidden = true;
    row.appendChild(links);
    row._links = links;
    paintJobLinks(row, job);
    return row;
  };

  // Le NOM d'une ligne mène à la page où vit sa card (`job.page_url`, `tool_api.job_progress` — la
  // page que donne déjà le lien d'une notification) ; sans adresse, le nom seul.
  function nameJob(name, job) {
    var label = job.label || jobKey(job);
    if (!job.page_url) { name.textContent = label; return; }
    var link = document.createElement('a');
    leadToCard(link, job);
    link.title = 'Ouvrir dans l\'app';
    link.textContent = label;
    name.textContent = '';
    name.appendChild(link);
  }

  // ALLER à la card d'une ligne : le geste commun des pages qui montrent un élément hors de son app
  // (journal, calendrier — `WamaQueue.openCard` : la file de son app, la card mise au point et
  // sélectionnée à l'arrivée). Un lien nu ouvrait la file en haut de page, dans un autre onglet, et
  // laissait chercher la card (relecture à neuf du 2026-12-26). Le `href` reste : clic du milieu, ou
  // page sans la brique.
  function leadToCard(link, job) {
    link.href = job.page_url;
    link.addEventListener('click', function (event) {
      if (!window.WamaQueue || !window.WamaQueue.openCard) return;
      if (event.button || event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      window.WamaQueue.openCard(job.page_url, job.id);
    });
  }

  function jobLink(url, icon, text, title, file) {
    var link = document.createElement('a');
    link.href = url;
    link.className = 'me-2';
    if (file) link.setAttribute('download', '');
    if (title) link.title = title;
    link.innerHTML = (icon ? '<i class="' + icon + '"></i> ' : '') + escapeHtml(text);
    return link;
  }

  // Les liens d'une ligne, groupés sous son aperçu (2026-12-26, Fabien : « à la fin du process, il
  // n'y a jamais de lien pour rediriger vers la card ou télécharger le fichier ») : à la réussite, ce
  // que le ⬇ de la card donne (`job.downloads` — ses formats, ses sorties d'étapes, une partition dans
  // les siens), puis la page de la card. Réécrits seulement quand ils changent.
  function paintJobLinks(row, job) {
    var zone = row._links;
    if (!zone) return;
    var key = JSON.stringify([job.downloads || [], job.page_url || '']);
    if (zone.dataset.shown === key) return;
    zone.dataset.shown = key;
    var links = [];
    (job.downloads || []).forEach(function (d) {
      links.push(jobLink(d.url, 'fas fa-download', d.label, 'Télécharger ' + d.label, true));
      Object.keys(d.formats || {}).forEach(function (fmt) {
        links.push(jobLink(d.formats[fmt], '', fmt, 'Télécharger ' + d.label + ' (' + fmt + ')', true));
      });
    });
    if (job.page_url) {
      var open = jobLink(job.page_url, 'fas fa-external-link-alt', 'Ouvrir dans l\'app');
      leadToCard(open, job);
      links.push(open);
    }
    zone.innerHTML = '';
    links.forEach(function (link) { zone.appendChild(link); });
    zone.hidden = !links.length;
  }

  // LES FACES de l'élément sous sa barre (2026-10-28, Fabien : « intégrer la preview dans l'échange
  // avec l'assistant pour avoir le rendu preview — entrée/during/comparaison/sortie ») : l'afficheur
  // COMMUN du volet (`WamaMediaPreview.faceViewer`), à l'adresse d'aperçu commune que le serveur
  // joint à la ligne (`job_progress.preview_url`). Pendant le calcul, la face qui se construit ;
  // à la fin, la Sortie ; les onglets pour l'Entrée, Comparer, l'Évaluation ; double-clic : la
  // visionneuse. Rien sans adresse (famille hors de l'aperçu commun) ni sans la brique.
  Chat.prototype.mountFaces = function (row, job) {
    var P = global.WamaMediaPreview;
    if (!job.preview_url || !P || !P.faceViewer) return;
    var host = document.createElement('div');
    host.className = 'wcv3-preview wama-assistant-job-preview';
    row.appendChild(host);
    row._faces = facesIn(host, job.preview_url, function () { return row.dataset.jobStatus || ''; });
  };

  function facesIn(host, url, status, sequence) {
    var faces = global.WamaMediaPreview.faceViewer(host, url,
      { compact: true, status: status, sequence: sequence });
    // Au tour suivant : la ligne est bâtie AVANT d'entrer dans l'échange (`appendJobs`, fil
    // rechargé), et l'afficheur ne suit pas un hôte hors de la page — démarré ici, il montrait
    // l'Entrée sans jamais suivre la face Pendant (vu au geste sur la page servie, 2026-10-28).
    setTimeout(function () { faces.refresh(); }, 0);
    return faces;
  }

  // ── Un LOT lancé : UNE ligne, quelle que soit sa taille (2026-11-05) ────────────────────────
  // Fabien : « mettre à jour la barre de progression de lot et à la fin de chaque card fille
  // remplacer la preview par la suivante, en laissant un lien de téléchargement et d'accès aux
  // cards […] sans surcharger le fil ». Le serveur rend l'état de la card mère (`tool_api.
  // batch_progress` : la vue `batch_status` du bouton) ; la barre et les compteurs sont ceux de sa
  // card (`_batch_card.html` : terminées / total, ✓ ⟳ ✗), l'ETA est l'agrégat des filles par le
  // ticker de lot de `WamaEta` (`data-eta-ids`, celui de la card mère). UN seul aperçu, l'afficheur
  // de faces commun avec tous ses onglets : il suit la dernière fille finie ; ◀ ▶ et la liste
  // choisissent une fille (le suivi s'arrête, « Suivre » le reprend) ; la visionneuse (double-clic)
  // passe d'une fille à l'autre comme entre les cards d'une file. Le ZIP est le bouton ⬇ du lot.
  Chat.prototype.batchRow = function (job) {
    var self = this;
    var row = document.createElement('div');
    row.className = 'wama-assistant-job wama-assistant-batch';
    row.dataset.jobKey = jobKey(job);
    row.innerHTML =
      '<div class="d-flex align-items-center gap-2 small">' +
      '<span class="badge status-badge"></span>' +
      '<i class="fas fa-layer-group"></i>' +
      '<span class="wama-assistant-job-name text-truncate"></span>' +
      '<small class="ms-auto progress-text"></small></div>' +
      '<small class="d-block">' +
      '<span class="text-success" title="Terminés"><i class="fas fa-check"></i> <span data-batch-field="success_count"></span></span>' +
      '<span class="text-warning ms-1" title="En cours" data-batch-show="running_count"><i class="fas fa-spinner"></i> <span data-batch-field="running_count"></span></span>' +
      '<button type="button" class="btn btn-link btn-sm p-0 ms-1 text-danger wama-assistant-batch-failures" title="Échecs — voir le premier" data-batch-show="failure_count"><i class="fas fa-times"></i> <span data-batch-field="failure_count"></span></button>' +
      '<span class="text-body-secondary"> / <span data-batch-field="total"></span></span></small>' +
      '<div class="wama-progress-track mt-1"><div class="wama-progress-fill"></div></div>' +
      '<span class="wama-eta d-block small"></span>' +
      '<div class="d-flex align-items-center gap-1 mt-1 wama-assistant-batch-nav">' +
      '<button type="button" class="btn btn-sm btn-link p-0" data-batch-step="-1" title="Fille précédente"><i class="fas fa-chevron-left"></i></button>' +
      '<select class="form-select form-select-sm wama-assistant-batch-child" title="Choisir une card fille"></select>' +
      '<button type="button" class="btn btn-sm btn-link p-0" data-batch-step="1" title="Fille suivante"><i class="fas fa-chevron-right"></i></button>' +
      '<button type="button" class="btn btn-sm btn-link p-0 ms-1 wama-assistant-batch-follow" title="Montrer chaque fille à sa fin">Suivre</button></div>' +
      '<div class="wcv3-preview wama-assistant-job-preview"></div>' +
      '<div class="small mt-1 wama-assistant-batch-links">' +
      '<a class="wama-assistant-batch-zip" target="_blank" rel="noopener"><i class="fas fa-download"></i> Télécharger le lot (ZIP)</a>' +
      '<a class="ms-2 wama-assistant-batch-page" target="_blank" rel="noopener"><i class="fas fa-external-link-alt"></i> Ouvrir le lot dans l\'app</a></div>';
    row.querySelector('.wama-assistant-job-name').textContent = job.label || jobKey(job);
    row._batch = { family: job.family, follow: true, shown: null, children: {}, order: [] };
    var select = row.querySelector('.wama-assistant-batch-child');
    select.addEventListener('change', function () { self.showChild(row, Number(select.value), false); });
    Array.prototype.forEach.call(row.querySelectorAll('[data-batch-step]'), function (btn) {
      btn.addEventListener('click', function () {
        var order = row._batch.order;
        var next = order[order.indexOf(row._batch.shown) + Number(btn.dataset.batchStep)];
        if (next != null) self.showChild(row, next, false);
      });
    });
    row.querySelector('.wama-assistant-batch-follow').addEventListener('click', function () {
      row._batch.follow = true;
      self.showChild(row, latestChild(row._batch), true);
    });
    row.querySelector('.wama-assistant-batch-failures').addEventListener('click', function () {
      var failed = row._batch.order.filter(function (id) {
        var c = row._batch.children[id];
        return c.terminal && !c.ok;
      });
      if (failed.length) self.showChild(row, failed[0], false);
    });
    this.paintBatch(row, job);
    return row;
  };

  /** La fille à montrer quand on suit le lot : la dernière finie, sinon la première qui tourne,
   *  sinon la première — pure, gardée en V8. */
  function latestChild(batch) {
    if (batch.lastEnded != null) return batch.lastEnded;
    var order = batch.order, children = batch.children;
    var ended = order.filter(function (id) { return children[id].terminal; });
    if (ended.length) return ended[ended.length - 1];
    var moving = order.filter(function (id) { return WamaApp.isOpenStatus(children[id].status); });
    return moving.length ? moving[0] : (order.length ? order[0] : null);
  }

  /** Montre la fille `id` dans l'aperçu unique du lot. `auto` : par le suivi (il continue) ; sinon
   *  l'utilisateur a choisi, le suivi s'arrête. */
  Chat.prototype.showChild = function (row, id, auto) {
    var batch = row._batch, child = batch.children[id];
    if (!child) return;
    if (!auto) batch.follow = false;
    row.querySelector('.wama-assistant-batch-follow').hidden = batch.follow;
    var select = row.querySelector('.wama-assistant-batch-child');
    select.value = String(id);
    var at = batch.order.indexOf(id);
    row.querySelector('[data-batch-step="-1"]').disabled = at <= 0;
    row.querySelector('[data-batch-step="1"]').disabled = at >= batch.order.length - 1;
    if (batch.shown === id) return;
    batch.shown = id;
    var P = global.WamaMediaPreview;
    var host = row.querySelector('.wama-assistant-job-preview');
    if (row._faces) row._faces.stop();
    if (P && P.releaseMedia) P.releaseMedia(host);
    host.innerHTML = '';
    row._faces = null;
    if (!child.preview_url || !P || !P.faceViewer) return;
    var self = this;
    row._faces = facesIn(host, child.preview_url,
      function () { return (batch.children[id] || {}).status || ''; },
      function () {
        return { urls: batch.order.map(function (k) { return batch.children[k].preview_url; }),
                 index: batch.order.indexOf(id),
                 onMove: function (i) { self.showChild(row, batch.order[i], false); } };
      });
  };

  /** Peint le lot ; rend vrai quand il vient de finir (plus rien n'y bouge). */
  Chat.prototype.paintBatch = function (row, job) {
    var batch = row._batch, counts = job.counts || {};
    var badge = row.querySelector('.status-badge');
    badge.className = 'badge status-badge ' + statusBadge(job.status);
    badge.textContent = statusLabel(job.status);
    row.querySelector('.progress-text').textContent = (counts.success || 0) + '/' + (job.total || 0);
    // Les repères de la card mère (`_batch_card.html` : `data-batch-field` / `data-batch-show`),
    // remplis des comptes de `batch_status` (`counts.success`…).
    ['success', 'running', 'failure'].forEach(function (key) {
      row.querySelector('[data-batch-field="' + key + '_count"]').textContent = counts[key] || 0;
    });
    row.querySelector('[data-batch-field="total"]').textContent = job.total || 0;
    Array.prototype.forEach.call(row.querySelectorAll('[data-batch-show]'), function (el) {
      el.hidden = !counts[el.dataset.batchShow.replace(/_count$/, '')];
    });
    var fill = row.querySelector('.wama-progress-fill');
    fill.style.width = Math.max(0, Math.min(100, job.progress || 0)) + '%';
    fill.classList.toggle('active', !job.terminal);
    fill.classList.toggle('is-frozen', !!(job.terminal && counts.failure));
    // Les filles : leur état, leurs ETA (le ticker de lot de `WamaEta` les agrège), la liste.
    var select = row.querySelector('.wama-assistant-batch-child');
    var shownId = batch.shown;
    var shownBefore = shownId != null ? (batch.children[shownId] || {}).status : null;
    var ended = null, ids = [];
    batch.order = (job.items || []).map(function (child) {
      var before = batch.children[child.id];
      if (before && !before.terminal && child.terminal) ended = child.id;
      batch.children[child.id] = child;
      var etaId = 'chat:' + batch.family + ':' + child.id;
      ids.push(etaId);
      if (global.WamaEta) global.WamaEta.update(etaId, { progress: child.progress, status: child.status });
      return child.id;
    });
    if (ended != null) batch.lastEnded = ended;
    var eta = row.querySelector('.wama-eta');
    eta.dataset.etaIds = job.terminal ? '' : ids.join(',');
    if (job.terminal) eta.textContent = '';
    select.innerHTML = '';
    batch.order.forEach(function (id) {
      var option = document.createElement('option');
      option.value = String(id);
      option.textContent = batch.children[id].label + ' · ' + statusLabel(batch.children[id].status);
      select.appendChild(option);
    });
    var zip = row.querySelector('.wama-assistant-batch-zip');
    zip.hidden = !job.download_url;
    if (job.download_url) zip.href = job.download_url;
    var page = row.querySelector('.wama-assistant-batch-page');
    page.hidden = !job.page_url;
    if (job.page_url) page.href = job.page_url;
    var wasTerminal = row.dataset.terminal === '1';
    row.dataset.terminal = job.terminal ? '1' : '';
    // L'aperçu : la dernière fille finie tant qu'on suit ; sinon la fille choisie, rejouée sur sa
    // face par défaut quand son état change (comme une ligne seule, `paintJob`).
    if (batch.follow) {
      this.showChild(row, latestChild(batch), true);
    } else if (batch.shown != null) {
      this.showChild(row, batch.shown, false);
    }
    // La même fille, dont l'état a changé (elle démarre, elle finit) : sa face par défaut rejouée.
    if (row._faces && shownId != null && batch.shown === shownId
        && (batch.children[shownId] || {}).status !== shownBefore) {
      row._faces.refresh();
    }
    return !!job.terminal && !wasTerminal;
  };

  /** Au-delà des lignes suivies d'un tour : combien d'autres, et leur file (2026-11-05). */
  Chat.prototype.moreRow = function (job) {
    var row = document.createElement('div');
    row.className = 'wama-assistant-job wama-assistant-more small';
    var link = document.createElement('a');
    link.href = job.page_url || '#';
    link.target = '_blank';
    link.rel = 'noopener';
    link.textContent = '+ ' + job.count + ' autre' + (job.count > 1 ? 's' : '') + ' — ouvrir la file';
    row.appendChild(link);
    return row;
  };

  Chat.prototype.paintJob = function (row, job) {
    // Badge, barre, % et ETA : la peinture commune (`WamaApp.paintProgress`).
    global.WamaApp.paintProgress(row, job, 'chat:' + jobKey(job));
    // Un élément qui ATTEND : la pastille « En file » de sa card (place, début et fin prévus).
    var oldChip = row.querySelector('.wama-queue-chip');
    if (oldChip) oldChip.remove();
    // Même règle que la card (`WamaSchedule.decorate`) : une entrée `queued`, jamais `running`.
    if (!job.terminal && job.queue && job.queue.state === 'queued' && global.WamaSchedule
        && global.WamaSchedule.queueChip) {
      row.appendChild(global.WamaSchedule.queueChip(job.queue));
    }
    row.dataset.terminal = job.terminal ? '1' : '';
    // L'état que lisent les faces ; tout CHANGEMENT d'état rejoue leur face par défaut — en cours :
    // Pendant suivi ; fini : la Sortie, même pour une app qui ne publie rien pendant le calcul (son
    // suiveur s'arrête alors sans annoncer de fin). `refresh` arrête d'abord le suiveur : une fois.
    var before = row.dataset.jobStatus;
    row.dataset.jobStatus = job.status || '';
    if (row._faces && before !== undefined && before !== row.dataset.jobStatus) row._faces.refresh();
    paintJobLinks(row, job);       // à sa fin, la ligne gagne ses téléchargements
  };

  /** Le bloc de suivi d'une réponse : une ligne par élément lancé, en cours ou déjà fini (sa
   *  Sortie), une par LOT lancé (`batchRow`), et « + N autres » au-delà des lignes suivies
   *  (`moreRow`). Rendu vide (`null`) sans job ou sans adresse de suivi ; suivi jusqu'à ce que
   *  tous soient finis — pas du tout s'ils le sont déjà. */
  Chat.prototype.jobsBlock = function (jobs) {
    if (!jobs || !jobs.length || !this.cfg.jobsUrl) return null;
    var self = this;
    var block = document.createElement('div');
    block.className = 'wama-assistant-jobs';
    block.dataset.jobsBlock = String(++jobBlockSeq);
    jobs.forEach(function (job) {
      block.appendChild(job.kind === 'batch' ? self.batchRow(job)
                        : job.kind === 'more' ? self.moreRow(job) : self.jobRow(job));
    });
    if (jobs.some(function (job) { return !job.terminal; })) this.followJobs(block);
    return block;
  };

  Chat.prototype.appendJobs = function (jobs) {
    var block = this.jobsBlock(jobs);
    if (block) { this.feed.appendChild(block); this.scrollToEnd(); }
  };

  Chat.prototype.followJobs = function (block) {
    if (!global.WamaApp || !global.WamaApp.Poller) return;
    var self = this;
    this.jobBlocks = this.jobBlocks || {};
    this.jobBlocks[block.dataset.jobsBlock] = block;
    if (!this.jobPoller) {
      this.jobPoller = new global.WamaApp.Poller({
        interval: JOB_POLL_MS,
        // Une barre ne renonce jamais (`wama-global-progress.js`) : une relance du serveur ne
        // fige pas les lignes de l'échange. Seul un bloc retiré du fil cesse d'être suivi — la
        // règle d'`updateJobs`, tenue aussi quand le serveur ne répond pas.
        maxFails: Infinity,
        onError: function (id) {
          var gone = self.jobBlocks && self.jobBlocks[id];
          if (!gone || !gone.isConnected) self.stopJobs(id);
        },
        request: function (id) {
          var target = self.jobBlocks[id];
          var keys = Array.prototype.map.call(
            target ? target.querySelectorAll('[data-job-key]') : [],
            function (row) { return row.dataset.jobKey; });
          return fetch(self.cfg.jobsUrl + '?items=' + encodeURIComponent(keys.join(',')),
                       { headers: { Accept: 'application/json' } })
            .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); });
        },
        onData: function (id, data) { self.updateJobs(id, (data && data.jobs) || []); },
      });
    }
    this.jobPoller.start(block.dataset.jobsBlock);
  };

  Chat.prototype.updateJobs = function (id, jobs) {
    var block = this.jobBlocks && this.jobBlocks[id];
    // Bloc retiré (fil effacé, rechargé) : plus rien à suivre.
    if (!block || !block.isConnected) { this.stopJobs(id); return; }
    var self = this, ended = false, seen = {};
    jobs.forEach(function (job) {
      var row = block.querySelector('[data-job-key="' + jobKey(job) + '"]');
      if (!row) return;
      seen[jobKey(job)] = true;
      if (row._batch) {
        if (self.paintBatch(row, job)) ended = true;      // un lot se raconte à SA fin
        return;
      }
      var wasTerminal = row.dataset.terminal === '1';
      self.paintJob(row, job);
      if (job.terminal && !wasTerminal) ended = true;
    });
    // Un élément que le serveur ne rend plus (supprimé entre-temps) : sa ligne s'arrête, et le dit.
    Array.prototype.forEach.call(block.querySelectorAll('[data-job-key]:not([data-terminal="1"])'),
      function (row) {
        if (seen[row.dataset.jobKey]) return;
        row.dataset.terminal = '1';
        var badge = row.querySelector('.status-badge');
        badge.className = 'badge status-badge bg-secondary';
        badge.textContent = 'Introuvable';
        row.querySelector('.wama-progress-fill').classList.remove('active');
      });
    var running = block.querySelectorAll('[data-job-key]:not([data-terminal="1"])').length;
    if (!running) this.stopJobs(id);
    // Une fin : la relève de la cloche tout de suite (la notification s'écrit en fin de tâche).
    if (ended && global.WamaApp && global.WamaApp.checkNotifications) {
      setTimeout(function () { global.WamaApp.checkNotifications(); }, 1500);
    }
  };

  Chat.prototype.stopJobs = function (id) {
    if (this.jobPoller) this.jobPoller.stop(id);
    if (this.jobBlocks) delete this.jobBlocks[id];
  };

  Chat.prototype.stopAllJobs = function () {
    if (this.jobPoller) this.jobPoller.stopAll();
    this.jobBlocks = {};
  };

  /** L'accueil DÉCLARÉ. Un `<template>` plutôt qu'un attribut : le message de bienvenue est
   *  rendu par le serveur (il VARIE selon l'état de connexion) et peut contenir des liens ;
   *  le faire transiter par un attribut `data-` imposerait un double échappement fragile. */
  Chat.prototype.showGreeting = function () {
    var empty = document.createElement('div');
    empty.className = 'wama-assistant-empty';
    var modele = this.root.querySelector('template[data-assistant-greeting]');
    if (modele) empty.appendChild(modele.content.cloneNode(true));
    else empty.textContent = this.cfg.greeting || 'Posez une question à l’assistant.';
    this.feed.appendChild(empty);
  };

  Chat.prototype.dropGreeting = function () {
    var placeholder = this.feed.querySelector('.wama-assistant-empty');
    if (placeholder) placeholder.remove();
  };

  Chat.prototype.render = function (entries) {
    var self = this;
    this.stopAllJobs();
    this.feed.innerHTML = '';
    this.stopRunning();
    var lastModel = null, running = null;
    (entries || []).forEach(function (entry) {
      if (entry.type === 'tool_steps') self.feed.appendChild(self.toolSteps(entry.steps));
      else if (entry.type === 'user') self.feed.appendChild(self.bubble(entry.content, 'user'));
      else if (entry.type === 'assistant') {
        self.feed.appendChild(self.bubble(entry.content, 'assistant', entry.model));
        // Un traitement lancé par cette réponse (`_chat_thread`) : sa barre, ou sa Sortie s'il est fini.
        var block = self.jobsBlock(entry.jobs);
        if (block) self.feed.appendChild(block);
        // Le modèle EN COURS, sous la zone de saisie : celui de la dernière RÉPONSE d'un modèle.
        // Une fin de tâche racontée par WAMA (`notice`) n'en est pas une — elle y restait affichée
        // et l'on ne savait plus à qui l'on parlait (2026-11-12).
        if (!entry.notice) lastModel = entry.model || lastModel;
      } else if (entry.type === 'error') self.feed.appendChild(self.bubble(entry.content, 'error'));
      // Une demande d'accord encore valable retrouve ses boutons au rechargement de la page.
      else if (entry.type === 'approval') self.offerApproval(entry);
      else if (entry.type === 'running') running = entry;
    });
    if (!entries || !entries.length) this.showGreeting();
    if (lastModel) this.setStatus(lastModel);
    if (running) this.followRunning(running);
    this.continueVoice(entries, running);
    this.scrollToEnd();
  };

  // La réponse ENTIÈRE du dernier tour fini : si la page précédente n'en avait dit qu'une partie
  // (changement de page pendant que l'assistant écrivait), la voix en dit la suite (2026-12-05).
  Chat.prototype.continueVoice = function (entries, running) {
    var voice = global.WamaAssistantVoice;
    var last = (entries || []).filter(function (e) { return e.type === 'assistant' && !e.notice; }).pop();
    if (!running && last && voice && voice.continueReply) voice.continueReply(last.content);
  };

  Chat.prototype.loadThread = function () {
    var self = this;
    // L'accueil porte déjà son fil dans la page (`json_script`) : ne pas le redemander.
    if (this.cfg.threadEl) {
      var el = document.getElementById(this.cfg.threadEl);
      this.claimEarly(this.threadKey || '');
      try { this.render(el ? JSON.parse(el.textContent) : []); } catch (e) { this.render([]); }
      return;
    }
    if (!this.cfg.threadUrl) { this.render([]); return; }
    // Un message envoyé avant la réponse l'attend (`send`) : elle redessine le fil, et l'effacerait.
    this.loading = fetch(this.cfg.threadUrl, { headers: { Accept: 'application/json' } })
      .then(threadJson)
      .then(function (d) { self.takeThread(d); self.render(d.entries || []); })
      .catch(function () { self.render([]); })
      .then(function () { self.loading = null; });
  };

  /** L'écran d'un fil vierge — après « Effacer », ou la commande `/oublier` du serveur. */
  Chat.prototype.resetFeed = function () {
    this.stopAllJobs();
    this.feed.innerHTML = ''; this.showGreeting(); this.setStatus('');
    this.threadTitle = ''; this.paintThread();
    this.forgetSent();
  };

  /** Ce qu'une COMMANDE de l'assistant (`assistant_commands`, 2026-11-06) demande à l'écran,
   *  avant que sa réponse s'affiche : un fil effacé repart vierge ; un réglage changé
   *  (`/modele`, `/effort`) recale le volet, par l'événement de la modale ⚙ ; une discussion
   *  ouverte (`/nouvelle`, `/reprendre`, 2026-12-06) se suit comme celle qu'ouvre l'assistant. */
  Chat.prototype.applyCommand = function (result) {
    if (!result || !result.command) return;
    if (result.cleared) { this.resetFeed(); this.dropGreeting(); }
    if (result.settings) document.dispatchEvent(new CustomEvent('wama:assistant-settings'));
    if (result.discussion != null) this.pendingThread = result.discussion;
  };

  Chat.prototype.clear = function () {
    var self = this, sent = [];
    var done = function () { self.resetFeed(); if (sent.length) self.keepLocalSent(sent); };
    if (!this.cfg.clearUrl) { done(); return Promise.resolve(); }
    return fetch(this.cfg.clearUrl, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify({ thread: this.threadKey }),
    })
      // L'écran se vide quand même ; le fil revient au rechargement, avec ce que l'onglet y a envoyé.
      .catch(function () { sent = self.localSent(); })
      .then(done);
  };

  // ── Attente ──────────────────────────────────────────────────────────────────
  // Le mot d'attente s'affiche APRÈS un délai, tous deux DÉCLARÉS côté serveur : un modèle qui
  // se charge met plusieurs secondes et l'attente ressemble alors à une panne ; l'afficher tout
  // de suite ferait clignoter l'interface quand la réponse arrive vite.
  Chat.prototype.startWaiting = function () {
    var self = this;
    this.dropGreeting();
    var wrap = document.createElement('div');
    wrap.className = 'wama-assistant-line wama-assistant-line-assistant';
    wrap.innerHTML = '<div class="wama-assistant-msg wama-assistant-msg-assistant '
      + 'wama-assistant-waiting"><i class="fas fa-spinner fa-spin"></i>'
      + '<span class="wama-assistant-wait-word"></span></div>';
    this.feed.appendChild(wrap);
    this.waitingEl = wrap;
    this.scrollToEnd();
    if (this.cfg.waiting && this.cfg.waitingAfterMs > 0) {
      clearTimeout(this.waitTimer);
      this.waitTimer = setTimeout(function () {
        var el = wrap.querySelector('.wama-assistant-wait-word');
        if (el) el.textContent = self.cfg.waiting;
      }, this.cfg.waitingAfterMs);
    }
  };

  // DÉCOMPTE (2026-10-04) : le serveur annonce l'attente APPRISE pour le modèle retenu (ETA
  // commune, moyenne par modèle et par matériel) ; on la décompte à la place du mot d'attente.
  // Rien n'est annoncé tant que rien n'a été mesuré, ni pour une attente trop courte.
  Chat.prototype.showCountdown = function (seconds) {
    var word = this.waitingEl && this.waitingEl.querySelector('.wama-assistant-wait-word');
    if (!word || !(seconds > 0)) return;
    clearTimeout(this.waitTimer);
    clearInterval(this.countdownTimer);
    var deadline = Date.now() + seconds * 1000;
    function draw() {
      var left = Math.ceil((deadline - Date.now()) / 1000);
      // L'attente en unités communes (« 1 min 05 s », 2026-11-19 — « 65 s » écrit ici).
      word.textContent = left > 0 ? 'Réponse dans environ ' + window.WamaDurations.elapsed(left)
                                  : 'Encore un instant…';
    }
    draw();
    this.countdownTimer = setInterval(draw, 1000);
  };

  // CE QUE LE TOUR FAIT (2026-12-25, événement `progress` du moteur et `doing` d'un tour suivi) :
  // dit à la place du mot d'attente — un outil en cours, les avis d'un concile qui arrivent un à
  // un, l'arbitre qui conclut. « Ce qui est pénible n'est pas d'attendre, c'est d'attendre sans
  // savoir » : une vague de sous-agents durait jusqu'à 14 minutes sans un signe.
  Chat.prototype.showProgress = function (text) {
    if (!text) return;
    if (!this.waitingEl) this.startWaiting();
    clearTimeout(this.waitTimer);
    clearInterval(this.countdownTimer);
    var word = this.waitingEl.querySelector('.wama-assistant-wait-word');
    if (word) word.textContent = text;
    this.scrollToEnd();
  };

  Chat.prototype.stopWaiting = function () {
    clearTimeout(this.waitTimer);
    clearInterval(this.countdownTimer);
    if (this.waitingEl) { this.waitingEl.remove(); this.waitingEl = null; }
  };

  // ── Envoi ────────────────────────────────────────────────────────────────────
  // Rend la PROMESSE du tour (résolue quand la réponse est écrite — pas quand elle est dite) :
  // la conversation vocale (`wama-assistant-listen.js`) enchaîne dessus. Rien à envoyer →
  // promesse résolue tout de suite.
  // `relay` ({message, model}) : renvoi d'un message avec le modèle proposé (`errorBubble`) — la
  // saisie en cours n'est pas touchée.
  Chat.prototype.send = function (relay) {
    var message = relay ? relay.message : (this.input.value || '').trim();
    // Les fichiers déposés partent avec CE message (un relais garde ceux du message relayé).
    var files = relay ? (relay.files || []) : this.deposits.map(function (d) { return d.path; });
    if (!message && !files.length) return Promise.resolve(false);
    if (this.loading) {
      var late = this;
      return this.loading.then(function () { return late.send(relay); });
    }
    // La saisie reste ouverte pendant un tour (2026-10-27, Fabien : « quand l'assistant
    // réfléchit, je ne peux plus lui écrire ») : un message envoyé pendant qu'il réfléchit ou
    // parle le REPREND — le tour en cours s'interrompt et celui-ci le remplace, la règle de la
    // conversation vocale. Le nouveau tour attend que l'ancien se soit dénoué.
    // Le tour REPRIS n'est pas perdu : le serveur le finit et l'écrit au fil. Sa réponse est DUE
    // à l'écran (`owed`) : elle s'y montrera à la fin du dernier message envoyé, sans recharger.
    if (this.isBusy()) { this.abort(); this.owed = true; }
    // Un tour d'avant SUIVI à l'écran (`followRunning`) n'est pas fini parce qu'on reprend la
    // parole : sa réponse reste due, comme celle d'un tour repris.
    if (this.running) this.owed = true;
    var seq = this.sendSeq = (this.sendSeq || 0) + 1;
    this.stopRunning();
    this.closeApproval();
    this.dropGreeting();
    var names = relay ? files.map(function (p) { return p.split('/').pop(); })
      : this.deposits.map(function (d) { return d.name; });
    var shown = names.length ? names.map(function (n) { return '📎 ' + n; }).join('\n') +
      (message ? '\n' + message : '') : message;
    this.feed.appendChild(this.bubble(shown, 'user'));
    var early = null;                    // rangé à part : la discussion n'est pas connue
    if (!relay) {
      var kept = this.rememberSent(message, files);
      if (this.threadKey === null) early = kept;
      this.input.value = '';
      this.deposits = [];
      this.renderDeposits();
      this.autoGrow();
    }
    if (global.WamaAssistantVoice) global.WamaAssistantVoice.stop();
    var self = this, failed = false, lost = false;
    var model = relay ? relay.model : null;
    this.turn = Promise.resolve(this.turn).then(function () {
      self.lastFiles = files;
      self.lastApproval = relay ? relay.approval : null;
      self.busy(true);
      self.startWaiting();
      self.controller = global.AbortController ? new AbortController() : null;
      self.pendingPage = null;        // une page retenue par un tour précédent ne se suit plus
      self.pendingThread = null;      // ni une discussion : on a repris la parole ici
      self.spoken = null;
      return self.cfg.streamUrl ? self.sendStreaming(message, model)
        : self.sendBlocking(message, model);
    }).catch(function (e) {
      self.stopWaiting();
      self.pendingPage = null;        // tour interrompu ou en échec : on ne quitte pas la page
      self.pendingThread = null;
      failed = true;
      // Interrompu par l'utilisateur (`abort`, il a repris la parole) : pas une panne.
      if (e && e.name === 'AbortError') return;
      lost = true;
      self.feed.appendChild(self.bubble('Erreur réseau : ' + e.message, 'error'));
    }).then(function () {
      self.controller = null;
      // Reçu par le serveur, il est au fil de la discussion ouverte : plus rien à garder à part.
      var aside = early && !lost ? self.localSent(null) : [];
      if (aside.length) self.keepLocalSent(aside.filter(function (m) { return m.at !== early.at; }), null);
      self.busy(false);
      self.scrollToEnd();
      self.input.focus();
      if (!failed) self.nameThread(message);
      self.followPendingThread();
      // Un tour d'avant court encore ici, ou a fini pendant celui-ci (`owed`) : sa réponse
      // rejoint l'écran — suivie jusqu'à sa fin, puis la discussion relue telle que le fil la garde.
      // Seul le DERNIER message envoyé la montre : un tour repris se dénoue avant que le suivant
      // ne parte, et il n'a rien à suivre.
      var earlier = self.earlierTurn;
      self.earlierTurn = null;
      if (seq === self.sendSeq && !self.pendingThread && (earlier || self.owed)) {
        self.owed = false;
        self.followRunning(earlier, true);
      }
      return true;
    });
    return this.turn;
  };

  /** Le titre d'une discussion neuve : son premier message, comme le serveur le pose
   *  (`Conversation.titre_auto`). Une commande qui répond seule n'ouvre pas de discussion ; un
   *  message sans texte (fichiers seuls) laisse le menu dire le titre que le serveur a donné. */
  Chat.prototype.nameThread = function (message) {
    if (!message || !this.threadBar || this.threadTitle || /^[\/!]\w/.test(message)) return;
    this.threadTitle = message.replace(/\s+/g, ' ').trim().slice(0, 80);
    this.paintThread();
  };

  /** La discussion que l'assistant a ouverte (`manage_my_discussion`), une fois sa réponse écrite ET
   *  dite, comme une page (`followPendingPage`) : elle s'écrit là où la demande a été faite. Reprendre
   *  la parole entre-temps l'annule (`send` remet `pendingThread` à null). */
  Chat.prototype.followPendingThread = function () {
    var key = this.pendingThread, self = this;
    if (key == null || !this.cfg.threadUrl) return null;
    return Promise.resolve(this.spoken).catch(function () { return false; }).then(function (said) {
      return new Promise(function (ready) { setTimeout(ready, said ? 0 : NAVIGATE_DELAY_MS); });
    }).then(function () {
      if (self.pendingThread !== key || self.isBusy()) return null;
      return fetch(self.cfg.threadUrl + '?thread=' + encodeURIComponent(key),
                   { headers: { Accept: 'application/json' } })
        .then(threadJson)
        .then(function (d) {
          if (self.pendingThread !== key || self.isBusy()) return null;
          self.pendingThread = null;
          return self.showThread(d);
        });
    }).catch(function () { self.pendingThread = null; });
  };

  /** Interrompt le tour EN COURS (requête et lecture du flux) — l'utilisateur reprend la
   *  parole. Ce qui est déjà écrit reste affiché ; le serveur, lui, peut finir son tour et
   *  l'enregistrer au fil. */
  Chat.prototype.abort = function () {
    if (this.controller) { try { this.controller.abort(); } catch (_) {} }
  };

  Chat.prototype.isBusy = function () { return !!this.controller; };

  Chat.prototype.signal = function () {
    return this.controller ? this.controller.signal : undefined;
  };

  // Un tour en cours se DIT, il ne ferme rien : la saisie et l'envoi restent ouverts (`send`).
  Chat.prototype.busy = function (on) {
    this.root.setAttribute('aria-busy', on ? 'true' : 'false');
  };

  /** Un résultat d'outil peut demander à la SURFACE de faire quelque chose — replier ou déployer
   *  les volets (`fold_side_panels`, le repli commun `WamaPanels` ; il remplace le mode
   *  simplifié, retiré le 2026-10-27), ou OUVRIR UNE PAGE (`open_page`, 2026-10-11). Il vaut
   *  pour les deux densités, puisque c'est la même brique.
   *  ⚠ La page n'est pas ouverte ici : quitter la page couperait la réponse et sa voix. Elle
   *  est RETENUE, puis suivie quand le tour est écrit et dit (`followPendingPage`). */
  Chat.prototype.applyActions = function (steps) {
    var self = this;
    (steps || []).forEach(function (step) {
      var r = step && step.result;
      if (!r) return;
      if (r.action === 'panels' && global.WamaPanels) global.WamaPanels.setAll(!!r.folded);
      if (r.action === 'full_screen' && global.WamaPageControls) global.WamaPageControls.setFullScreen(!!r.on);
      if (r.action === 'navigate' && isLocalPath(r.url)) self.pendingPage = r.url;
      if (r.action === 'hands') wishHands(!!r.on);
      if (r.action === 'discussion') self.pendingThread = r.thread;
      if (r.action === 'rename' && r.thread != null && r.thread === self.threadKey) {
        self.threadTitle = r.title;
        self.paintThread();
      }
    });
  };

  /** L'ACCORD demandé (2026-12-01, chantier 2 de `WAMA_HARNESS §9`) : les actions que le tour a
   *  GARDÉES (`approval`, `{token, actions}` — `pending_actions.public`) se confirment ou s'annulent
   *  par deux boutons qui envoient « oui » ou « non » avec le JETON de ce qu'ils montrent : le
   *  serveur seul décide, et un bouton périmé (vieille demande, autre onglet) n'exécute rien. La
   *  réponse nomme déjà les actions ; le bouton les redit au survol. */
  Chat.prototype.offerApproval = function (approval) {
    var self = this;
    if (!approval || !approval.token) return;
    var box = document.createElement('div');
    box.className = 'wama-assistant-approval d-flex flex-wrap gap-2 align-items-center my-1';
    box.title = (approval.actions || []).join('\n');
    [['oui', 'Confirmer', 'btn-success'], ['non', 'Annuler', 'btn-outline-secondary']]
      .forEach(function (choice) {
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn btn-sm ' + choice[2];
        btn.textContent = choice[1];
        btn.setAttribute('data-approval', choice[0]);
        btn.addEventListener('click', function () {
          self.send({ message: choice[0], files: [], approval: approval.token });
        });
        box.appendChild(btn);
      });
    this.approvalBox = box;
    this.feed.appendChild(box);
    this.scrollToEnd();
  };

  /** Tout message répond à la demande en cours (le serveur la prend, quoi qu'il dise) : ses boutons
   *  ne s'offrent plus. */
  Chat.prototype.closeApproval = function () {
    if (!this.approvalBox) return;
    Array.prototype.forEach.call(this.approvalBox.querySelectorAll('button'),
                                 function (b) { b.disabled = true; });
    this.approvalBox = null;
  };

  /** Les MAINS (`use_hand_mode`, 2026-10-30) : l'icône ✋ de la barre, cliquée comme par
   *  l'utilisateur. Sans scène 3D sur la page l'icône est cachée : le souhait est RETENU dans
   *  l'onglet, et la scène ouverte ensuite (`open_page`) l'exauce une fois
   *  (`wama-hands-ui.js::registerHandTarget`, même clé). */
  var HANDS_WISH_KEY = 'wama.hands.wish';
  function wishHands(on) {
    var btn = document.getElementById('wamaHandsToggle');
    var item = btn && btn.closest('li');
    if (btn && item && !item.hidden) {
      if (btn.classList.contains('active') !== on) btn.click();
      return;
    }
    try { global.sessionStorage.setItem(HANDS_WISH_KEY, on ? 'on' : 'off'); } catch (e) { /* stockage refusé */ }
  }

  /** Suit la page retenue par `applyActions` une fois `spoken` résolue (la lecture vocale
   *  finie) ; sans voix, après un court délai pour laisser lire la réponse. Le fil serveur
   *  suit : le chat de la nouvelle page le recharge (`threadUrl`). */
  Chat.prototype.followPendingPage = function (spoken) {
    this.spoken = spoken;             // une discussion ouverte attend la même voix
    var url = this.pendingPage;
    this.pendingPage = null;
    if (!url) return;
    Promise.resolve(spoken).then(function (said) {
      setTimeout(function () { global.location.assign(url); }, said ? 0 : NAVIGATE_DELAY_MS);
    });
  };

  /** Corps d'un tour : le message, le modèle imposé pour lui seul s'il y en a un, les
   *  fichiers déposés (chemins de l'espace de l'utilisateur, `message_with_deposits`), et la
   *  page où se trouve l'utilisateur — l'assistant s'en sert pour préciser sa réponse, jamais
   *  pour la restreindre (`assistant_engine._page_line`, le serveur n'en lit que la page
   *  déclarée qu'elle désigne). */
  function turnBody(message, model, files, approval, thread) {
    var body = { message: message };
    if (thread != null) body.thread = thread;           // la discussion où il est écrit
    var here = global.location;
    // L'onglet MONTRÉ d'une page d'app (« Aide », « À propos »…), par l'ancre de son volet : le
    // serveur ne le garde que s'il est déclaré (`navigation.APP_PAGE_TABS`, 2026-12-16).
    var tab = global.document && document.querySelector('#appTabs .nav-link.active[data-bs-target]');
    var pane = tab ? tab.getAttribute('data-bs-target') : '';
    if (here && here.pathname) {
      body.page = here.pathname + (here.search || '') + (/^#[a-z]+-pane$/.test(pane) ? pane : '');
    }
    if (model) body.model = model;
    if (files && files.length) body.files = files;
    if (approval) body.approval = approval;
    return JSON.stringify(body);
  }

  Chat.prototype.sendBlocking = function (message, model) {
    var self = this;
    return fetch(this.cfg.chatUrl, {
      method: 'POST', signal: this.signal(),
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: turnBody(message, model, this.lastFiles, this.lastApproval, this.threadKey),
    }).then(function (r) {
      // ⚠ Brique commune : un 502/504 rend du HTML, et `response.json()` seul faisait lire
      // « Unexpected token '<' » à l'utilisateur au lieu de la raison (mesuré le 23/09).
      return (global.WamaApp && global.WamaApp.jsonOrExplain)
        ? global.WamaApp.jsonOrExplain(r) : r.json();
    }).then(function (data) {
      self.stopWaiting();
      self.earlierTurn = data.running || null;
      if (data.success === false || (!data.success && data.error)) {
        self.feed.appendChild(self.errorBubble(data, message));
        self.tellTurnFollowUps(data.follow_ups);    // déjà racontées au fil : les montrer aussi
        return;
      }
      self.applyCommand(data);
      if (data.tool_steps && data.tool_steps.length) {
        self.feed.appendChild(self.toolSteps(data.tool_steps));
        self.applyActions(data.tool_steps);
      }
      self.feed.appendChild(self.bubble(data.response, 'assistant', data.model));
      self.offerApproval(data.approval);
      self.appendJobs(data.jobs);
      if (data.model) self.setStatus(data.model);
      var said = [data.response].concat(self.tellTurnFollowUps(data.follow_ups));
      var spoken = global.WamaAssistantVoice ? global.WamaAssistantVoice.speak(said.join('\n\n')) : null;
      self.followPendingPage(spoken);
    });
  };

  /**
   * Tour EN FLUX. La bulle de réponse naît vide et se remplit ; la voix suit au fil des phrases.
   * ⚠ C'est l'événement `done` qui FAIT FOI : il porte la réponse complète et l'étiquette du
   * modèle, donc l'affichage se réaligne dessus. Sans ce recalage, un fragment perdu laisserait
   * à l'écran un texte différent de celui qui est enregistré dans le fil.
   */
  Chat.prototype.sendStreaming = function (message, model) {
    var self = this;
    if (!global.fetch || !global.ReadableStream || !global.TextDecoder) {
      return this.sendBlocking(message, model);
    }
    var voix = global.WamaAssistantVoice ? global.WamaAssistantVoice.speakStream() : null;
    var bulle = null, texte = '', recu = false;

    function ecrire(fragment) {
      self.stopWaiting();         // l'attente relancée après une étape s'efface au premier mot
      if (!bulle) {
        var ligne = self.bubble('', 'assistant');
        bulle = ligne.querySelector('.wama-assistant-msg');
        self.feed.appendChild(ligne);
      }
      texte += fragment;
      self.fill(bulle, texte);
      self.scrollToEnd();
      if (voix) voix.push(fragment);
    }

    return fetch(this.cfg.streamUrl, {
      method: 'POST', signal: this.signal(),
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: turnBody(message, model, this.lastFiles, this.lastApproval, this.threadKey),
    }).then(function (resp) {
      var type = resp.headers.get('Content-Type') || '';
      // Le serveur n'a pas ouvert de flux (garde GPU, erreur, route absente) : on retombe sur
      // le tour synchrone plutôt que d'échouer — le repli est la raison d'être de ce test.
      if (!resp.ok || type.indexOf('text/event-stream') === -1) {
        if (voix) voix.end();
        return self.sendBlocking(message, model);
      }
      var lecteur = resp.body.getReader();
      var decodeur = new TextDecoder();
      var tampon = '';

      function traiter(bloc) {
        if (bloc.indexOf('data:') !== 0) return;             // commentaire SSE (keep-alive)
        var evt;
        try { evt = JSON.parse(bloc.slice(5).trim()); } catch (e) { return; }
        if (evt.type === 'delta') { recu = true; ecrire(evt.text || ''); }
        else if (evt.type === 'eta') { self.showCountdown(evt.seconds); }
        else if (evt.type === 'progress') { self.showProgress(evt.text); }
        else if (evt.type === 'step') {
          self.stopWaiting();
          self.feed.insertBefore(self.toolSteps([evt.step]), bulle ? bulle.parentNode : null);
          self.applyActions([evt.step]);
          // Le tour continue : le modèle lit ce résultat. L'attente revient jusqu'au mot suivant.
          self.startWaiting();
          self.scrollToEnd();
        } else if (evt.type === 'done') {
          var r = evt.result || {};
          self.stopWaiting();
          self.earlierTurn = r.running || null;
          if (r.error) {
            self.feed.appendChild(self.errorBubble(r, message));
            self.tellTurnFollowUps(r.follow_ups);   // déjà racontées au fil : les montrer aussi
            return;
          }
          self.applyCommand(r);
          if (!recu) {                                       // cloud : aucun fragment, tout arrive ici
            self.feed.appendChild(self.bubble(r.response, 'assistant', r.model));
            if (voix) voix.push(r.response || '');
          } else if (bulle) {
            texte = r.response || texte;
            self.fill(bulle, texte);
            self.markModel(bulle, r.model);
          }
          self.offerApproval(r.approval);
          self.appendJobs(r.jobs);
          if (r.model) self.setStatus(r.model);
          self.tellTurnFollowUps(r.follow_ups).forEach(function (text) {
            if (voix) voix.push('\n\n' + text);
          });
        } else if (evt.type === 'error') {
          self.stopWaiting();
          self.feed.appendChild(self.bubble(evt.error || 'Erreur', 'error'));
        }
      }

      function pomper() {
        return lecteur.read().then(function (res) {
          if (res.done) return;
          tampon += decodeur.decode(res.value, { stream: true });
          var blocs = tampon.split('\n\n');
          tampon = blocs.pop();
          blocs.forEach(traiter);
          return pomper();
        });
      }
      return pomper().then(function () { self.followPendingPage(voix ? voix.end() : null); });
    }).catch(function (e) {
      // Un tour en ÉCHEC (réseau, flux rompu) ferme aussi son tour de parole : resté ouvert, la
      // voix se croyait encore audible et l'écoute de la conversation restait sourde (2026-10-27).
      if (voix) voix.end();
      throw e;
    });
  };

  /** Ce que la voix dit d'une fin de tâche : son début, puis où est le reste. Le fil porte le rapport
   *  ENTIER depuis le 2026-12-26 ; lu à voix haute, il durait jusqu'à une demi-heure. « Écouter » le
   *  lit en entier à qui le demande. */
  var SPOKEN_END_CHARS = 1200;
  function spokenEnd(text) {
    text = String(text || '');
    if (text.length <= SPOKEN_END_CHARS) return text;
    var head = text.slice(0, SPOKEN_END_CHARS);
    var at = Math.max(head.lastIndexOf('\n'), head.lastIndexOf('. ') + 1);
    return (at >= SPOKEN_END_CHARS / 2 ? head.slice(0, at) : head) + '\n\nLa suite est écrite dans la discussion.';
  }

  /** Une FIN DE TÂCHE racontée dans le fil (2026-10-18) : rendue comme un tour de l'assistant —
   *  l'étape « statut » réellement jouée, puis la réponse. `speak` : ce chat la dit à voix haute
   *  (un seul des chats de la page), sauf si l'assistant parle ou répond déjà — une fin de tâche
   *  ne coupe pas une réponse en cours, elle reste écrite au fil. */
  Chat.prototype.tellFollowUp = function (followUp, speak) {
    this.dropGreeting();
    if (followUp.tool_steps && followUp.tool_steps.length) {
      this.feed.appendChild(this.toolSteps(followUp.tool_steps));
    }
    this.feed.appendChild(this.bubble(followUp.response, 'assistant', followUp.model));
    this.scrollToEnd();
    var voice = global.WamaAssistantVoice;
    if (speak && voice && !this.isBusy() && !voice.isSpeaking()) voice.speak(spokenEnd(followUp.response));
  };

  /** Les fins de tâche ARRIVÉES pendant le tour, rendues avec sa réponse (`follow_ups`, la vue
   *  les a racontées au fil) : écrites à sa suite ; leurs textes sont rendus pour que la voix les
   *  dise APRÈS la réponse, dans la même lecture. */
  Chat.prototype.tellTurnFollowUps = function (followUps) {
    var self = this;
    return (followUps || []).map(function (followUp) {
      self.tellFollowUp(followUp, false);
      return spokenEnd(followUp.response);
    });
  };

  // ── Fins de tâche : la cloche les relève, le fil les raconte (2026-10-18) ───────────────
  // Fabien : « l'assistant ne semble pas recevoir de trigger quand un travail est terminé, alors
  // qu'une notification arrive ». La cloche (`wama-app-base.js`) annonce chaque relève par
  // `wama:notifications` ; les fins de tâche y sont postées au serveur, qui raconte dans le fil
  // celles d'une tâche lancée DEPUIS ce fil (`common/services/job_follow_ups.py`, la brique de la
  // passerelle pour les canaux). Une seule demande par relève, quel que soit le nombre de chats.
  var JOB_NOTICE_KINDS = ['job_done', 'job_failed'];

  function onNotifications(evt) {
    var chat = null;
    for (var i = 0; i < instances.length; i++) {
      if (instances[i].cfg.followUpsUrl) { chat = instances[i]; break; }
    }
    if (!chat || !global.fetch) return;
    var items = (evt && evt.detail && evt.detail.items) || [];
    var ids = [];
    items.forEach(function (item) {
      if (item && JOB_NOTICE_KINDS.indexOf(item.kind) !== -1) ids.push(item.id);
    });
    if (!ids.length) return;
    if (chat.loading) {                 // sa discussion n'est pas encore connue : l'attendre
      chat.loading.then(function () { onNotifications(evt); });
      return;
    }
    var thread = chat.threadKey;         // null : le serveur raconte dans celle qui est ouverte
    fetch(chat.cfg.followUpsUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify({ ids: ids, thread: thread }),
    }).then(function (r) { return r.ok ? r.json() : null; }).then(function (data) {
      ((data && data.follow_ups) || []).forEach(function (followUp) {
        instances.forEach(function (c) {
          // La discussion a pu changer pendant la relève : la fin de tâche est au fil, elle s'y relira.
          if (c.threadKey === thread) c.tellFollowUp(followUp, c === chat);
        });
      });
    }).catch(function () { /* hors ligne : le fil serveur l'a gardé, il se relira */ });
  }

  // ── Montage ──────────────────────────────────────────────────────────────────
  var instances = [];
  if (document.addEventListener) document.addEventListener('wama:notifications', onNotifications);

  function mount() {
    Array.prototype.forEach.call(document.querySelectorAll('[data-wama-chat]'), function (root) {
      if (root._wamaChat) return;
      root._wamaChat = new Chat(root);
      instances.push(root._wamaChat);
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();

  global.WamaAssistantChat = {
    mount: mount,
    instances: instances,
    first: function () { return instances[0] || null; },
    // Pour les tests V8 (`tests_assistant_reach`) : les gestes du prototype s'éprouvent sans DOM.
    _Chat: Chat,
    _toHtml: toHtml,
    _latestChild: latestChild,
  };
})(window);
