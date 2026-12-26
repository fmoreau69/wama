"""La voix de l'assistant (`wama-assistant-voice.js`) demande la phrase suivante PENDANT la
lecture de la précédente — levier 4 de `WAMA_LLM §1bis`, 2026-10-04.

Défaut mesuré en lisant le code : une seule chaîne faisait « demander puis lire », donc hors
avatar la phrase suivante n'était demandée au service de voix qu'une fois la précédente
entièrement lue — un silence égal au temps de calcul entre deux phrases. Aucun test Python ne
peut le voir : le fichier est exécuté dans V8 (`py_mini_racer`), avec un faux navigateur
minimal dont la lecture ne se termine que lorsque le test le décide.
"""
import json
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

FAKE_BROWSER = r"""
var window = this;
window.addEventListener = function () {};
var document = { cookie: '' };
var console = { error: function () {} };
var clearInterval = function () {};
var asked = [];        // les textes demandés au service, dans l'ordre
var playing = [];      // les lectures en cours : fin déclenchée par le test
function fetch(url, options) {
  asked.push(JSON.parse(options.body).text);
  return Promise.resolve({ json: function () { return Promise.resolve({ audio_b64: 'AA==' }); } });
}
function atob() { return 'x'; }
function Blob() {}
var channelOwned = true;   // faux quand un AUTRE lecteur a pris le canal commun
var WamaApp = { Speech: { stop: function () {}, claim: function () {
  return { signal: null, valid: function () { return channelOwned; },
           play: function () {
             var audio = { handlers: {}, addEventListener: function (name, fn) { this.handlers[name] = fn; } };
             playing.push(audio);
             return audio;
           } };
} } };
function finishPlayback(index) { playing[index].handlers.ended(); }
// Un autre son met la lecture en PAUSE (sans effet sur une brique qui ne l'écoute pas).
function pauseFrom(index) { var h = playing[index].handlers.pause; if (h) h(); }
"""

#: La forme de `WamaApp.Speech.streamRate` (`wama-app-base.js`) : la fréquence d'un PCM 16 bits, 0 sinon.
STREAM_RATE_JS = r"""
function STREAM_RATE(resp) {
  var type = (resp && resp.ok && resp.headers && resp.headers.get('Content-Type')) || '';
  return type.indexOf('audio/L16') === 0 ? (parseInt(resp.headers.get('X-Sample-Rate'), 10) || 24000) : 0;
}
"""
FAKE_BROWSER += STREAM_RATE_JS

FIRST = "Voici une première phrase assez longue pour partir seule au service de voix. "
SECOND = "Et voici la deuxième phrase, elle aussi assez longue pour partir à son tour. "


class NextSentenceIsRequestedDuringPlaybackTest(SimpleTestCase):

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-voice.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(FAKE_BROWSER + source)
        ctx.eval("var turn = WamaAssistantVoice.speakStream();")
        return ctx

    def test_the_second_sentence_is_requested_while_the_first_is_still_playing(self):
        ctx = self._ctx()
        ctx.eval("turn.push(%r); turn.push(%r);" % (FIRST, SECOND))
        self.assertEqual(1, ctx.eval("playing.length"), "la première phrase devrait être en lecture")
        self.assertEqual(2, ctx.eval("asked.length"),
                         "la deuxième phrase attend la fin de la lecture pour être demandée")

    def test_sentences_are_still_played_one_after_the_other_and_in_order(self):
        """Contre-épreuve : demander en avance ne doit pas faire lire en même temps."""
        ctx = self._ctx()
        ctx.eval("turn.push(%r); turn.push(%r);" % (FIRST, SECOND))
        self.assertEqual(1, ctx.eval("playing.length"))
        ctx.eval("finishPlayback(0);")
        self.assertEqual(2, ctx.eval("playing.length"))
        self.assertEqual([FIRST.strip(), SECOND.strip()], list(ctx.eval("asked")))

    def test_streamed_fragments_keep_their_words_apart(self):
        """Un flux arrive par jetons, espace EN TÊTE (« Bonjour », « je », « suis »). Nettoyer
        chaque fragment séparément les collait — la voix lisait « Bonjourjesuis »."""
        ctx = self._ctx()
        ctx.eval("""
            ['Bonjour', ' je', ' suis', ' votre', ' assistant', ' et', ' je', ' réponds',
             ' à', ' vos', ' questions', ' **en', ' gras**', ' aussi', '.', ' Suite']
              .forEach(function (piece) { turn.push(piece); });
        """)
        # Le Markdown part TEL QUEL depuis le 2026-10-18 : sa préparation est au serveur
        # (`tts_text`). Ce que garde ce test : les mots restent séparés.
        self.assertEqual(
            ['Bonjour je suis votre assistant et je réponds à vos questions **en gras** aussi.'],
            list(ctx.eval("asked")))

    def test_inline_code_reaches_the_server_instead_of_being_erased(self):
        """Le navigateur EFFAÇAIT le code en ligne : « (`instant_preview`) » partait en « () » —
        les mots entre parenthèses « n'étaient pas lus » (Fabien, 2026-10-18)."""
        ctx = self._ctx()
        ctx.eval("turn.push(%r); turn.end();" % "Le réglage (`instant_preview`) suit la frappe.")
        self.assertEqual(['Le réglage (`instant_preview`) suit la frappe.'], list(ctx.eval("asked")))

    def test_a_code_block_is_never_cut_in_two(self):
        """Une fin de phrase DANS un bloc de code ne découpe pas : le serveur recevrait un bloc
        sans sa clôture, et le lirait au lieu de l'annoncer."""
        ctx = self._ctx()
        reply = ("Voici un exemple de code que vous pouvez utiliser tel quel dans votre script :\n"
                 "```python\nprint('Bonjour. Ceci est une phrase entière du code.')\n```\n"
                 "Ensuite, relancez simplement le traitement depuis la file d'attente.")
        ctx.eval("turn.push(%r); turn.end();" % reply)
        for piece in ctx.eval("asked"):
            self.assertEqual(0, piece.count('```') % 2, piece)

    def test_the_lips_follow_what_the_server_said(self):
        """L'avatar cale ses lèvres sur le texte EFFECTIVEMENT dit (`spoken`), pas sur le texte
        envoyé — ils diffèrent dès que la préparation réécrit (incises, lexique, code)."""
        ctx = self._ctx()
        ctx.eval("""
            var lips = [];
            window.WamaAvatar = { isReady: function () { return true; }, stop: function () {},
                                  instance: function () { return null; },
                                  speak: function (blob, text) { lips.push(text); return Promise.resolve(true); } };
            fetch = function (url, options) {
              asked.push(JSON.parse(options.body).text);
              return Promise.resolve({ json: function () {
                return Promise.resolve({ audio_b64: 'AA==', spoken: 'Bienvenue dans Ouama.' }); } });
            };
            turn.push('Bienvenue dans WAMA.'); turn.end();
        """)
        self.assertEqual(['Bienvenue dans Ouama.'], list(ctx.eval("lips")))

    def test_the_service_is_asked_one_request_at_a_time(self):
        """Une réponse de dix phrases ne doit pas ouvrir dix requêtes d'un coup."""
        ctx = self._ctx()
        ctx.eval("""
            var pending = [];
            fetch = function (url, options) {
              asked.push(JSON.parse(options.body).text);
              return new Promise(function (resolve) { pending.push(resolve); });
            };
            turn.push(%r); turn.push(%r);
        """ % (FIRST, SECOND))
        self.assertEqual(1, ctx.eval("asked.length"))
        ctx.eval("pending[0]({ json: function () { return Promise.resolve({ audio_b64: 'AA==' }); } });")
        self.assertEqual(2, ctx.eval("asked.length"))


REPLY = ("Bonjour, je suis l'assistant de WAMA et je peux vous aider dans vos traitements. "
         "Vous avez trois transcriptions terminées et une en cours dans le Transcriber. "
         "La dernière a duré quatre minutes, et sa correction assistée vous attend. "
         "Voulez-vous que je lance la synthèse vocale du résumé maintenant ?")


class ReplyReceivedAtOnceIsSplitTest(SimpleTestCase):
    """Une réponse reçue D'UN BLOC (bouton « Écouter », tour synchrone, fournisseur sans flux) se
    découpe comme la même réponse reçue en flux (2026-10-13). Le découpage était gourmand : le
    bloc partait en UN audio, et l'avatar, qui répartit les mots sur la durée de chaque audio,
    décrochait de la voix sur toute sa longueur."""

    _ctx = NextSentenceIsRequestedDuringPlaybackTest._ctx

    def _asked(self, pieces):
        ctx = self._ctx()
        ctx.eval("%r.forEach(function (p) { turn.push(p); }); turn.end();" % pieces)
        for i in range(10):
            if i < ctx.eval("playing.length"):
                ctx.eval("finishPlayback(%d);" % i)
        return list(ctx.eval("asked"))

    def test_a_reply_received_at_once_is_split_like_a_streamed_one(self):
        words = REPLY.split(' ')
        streamed = self._asked([words[0]] + [' ' + w for w in words[1:]])
        at_once = self._asked([REPLY])
        self.assertEqual(4, len(streamed))
        self.assertEqual(streamed, at_once)

    def test_a_short_reply_stays_one_piece(self):
        """Contre-épreuve : sous le seuil, rien à découper."""
        self.assertEqual(['Avec plaisir ! Autre chose ?'], self._asked(['Avec plaisir ! Autre chose ?']))


#: Réponse réelle de l'assistant (13/10) dont la fin, encore jouée par le haut-parleur, est
#: repartie au micro comme réplique de l'utilisateur.
ECHOED_REPLY = "Avec plaisir ! N'hésitez pas si vous avez besoin d'autre chose. "
ECHO_HEARD = "vous avez besoin d'autre chose."


class VoiceKnowsItsOwnWordsTest(SimpleTestCase):
    """La voix sait ce qu'elle vient de dire, et jusqu'à quand on l'entend : c'est ce que lit
    l'écoute de la conversation pour ne jamais renvoyer l'assistant à lui-même (2026-10-13)."""

    _ctx = NextSentenceIsRequestedDuringPlaybackTest._ctx

    def _speaking(self):
        ctx = self._ctx()
        ctx.eval("turn.push(%r);" % ECHOED_REPLY)
        return ctx

    def _own(self, ctx, text, heard_at='Date.now()'):
        return ctx.eval("WamaAssistantVoice.isOwnSpeech(%r, %s)" % (text, heard_at))

    def test_its_own_words_heard_while_it_speaks_are_its_echo(self):
        self.assertTrue(self._own(self._speaking(), ECHO_HEARD))

    def test_another_sentence_heard_while_it_speaks_is_not_an_echo(self):
        """Contre-épreuve : on peut lui couper la parole — même en reprenant quelques-uns de ses
        mots (« besoin », « d'autre » : 4 mots sur 10, dans l'ordre)."""
        self.assertFalse(self._own(self._speaking(), "Non, je n'ai besoin de rien d'autre, merci."))

    def test_words_heard_after_it_went_silent_belong_to_the_user(self):
        """Une réponse qui REPREND ses mots, dite une fois qu'il s'est tu, n'est pas un écho."""
        ctx = self._speaking()
        ctx.eval("turn.end(); finishPlayback(0);")
        self.assertFalse(ctx.eval("WamaAssistantVoice.isSpeaking()"))
        self.assertFalse(self._own(ctx, ECHO_HEARD, 'Date.now() + 1000'))
        self.assertTrue(self._own(ctx, ECHO_HEARD, 'Date.now() - 1000'),
                        "commencée pendant qu'il parlait, elle reste son écho")

    def test_it_stays_audible_for_the_output_latency(self):
        ctx = self._speaking()
        ctx.eval("""
            var fakeNow = 1000000;
            Date.now = function () { return fakeNow; };
            var clearInterval = function () {};
            window.WamaAvatar = { isReady: function () { return true; }, stop: function () {},
                                  outputLatencyMs: function () { return 300; } };
            WamaAssistantVoice.stop();
        """)
        self.assertFalse(ctx.eval("WamaAssistantVoice.isSpeaking()"))
        self.assertTrue(ctx.eval("WamaAssistantVoice.isAudible()"), 'le haut-parleur joue encore')
        ctx.eval("fakeNow += 301;")
        self.assertFalse(ctx.eval("WamaAssistantVoice.isAudible()"))


class VoiceNeverStaysAudibleForeverTest(SimpleTestCase):
    """L'écoute de la conversation est sourde tant que la voix est audible (sans annulation d'écho
    confirmée). Le 2026-10-27, trois chemins laissaient la voix audible POUR TOUJOURS — « je vois
    le micro qui module, mais aucun texte n'apparaît » : un tour ouvert l'était dès la question,
    réflexion comprise ; une lecture coupée par un autre son ne finissait jamais ; un tour dont
    un autre lecteur avait pris le canal finissait sans se déclarer muet."""

    _ctx = NextSentenceIsRequestedDuringPlaybackTest._ctx

    def _audible(self, ctx):
        return ctx.eval("WamaAssistantVoice.isAudible()")

    def test_a_turn_that_has_played_nothing_yet_is_not_audible(self):
        ctx = self._ctx()
        self.assertTrue(ctx.eval("WamaAssistantVoice.isSpeaking()"), 'le tour est ouvert')
        self.assertFalse(self._audible(ctx), "il réfléchit : rien ne sort du haut-parleur")
        ctx.eval("turn.push(%r);" % FIRST)
        self.assertTrue(self._audible(ctx), 'audible dès le premier son')

    def test_a_voice_cut_by_another_sound_falls_silent(self):
        ctx = self._ctx()
        ctx.eval("turn.push(%r); turn.push(%r);" % (FIRST, SECOND))
        ctx.eval("pauseFrom(0);")       # un média de la page l'a mise en pause
        self.assertFalse(self._audible(ctx))
        self.assertFalse(ctx.eval("WamaAssistantVoice.isSpeaking()"))
        self.assertEqual(1, ctx.eval("playing.length"), 'coupée, la voix ne reprend pas la suite')

    def test_a_turn_whose_channel_another_player_took_ends_silent(self):
        ctx = self._ctx()
        ctx.eval("turn.push(%r);" % FIRST)
        ctx.eval("channelOwned = false; pauseFrom(0); turn.end();")
        self.assertFalse(self._audible(ctx))

    def test_a_late_pause_does_not_cut_the_next_turn(self):
        """Contre-épreuve : la pause de l'ancienne lecture arrive APRÈS coup, quand la voix a
        déjà ouvert le tour suivant — elle ne le coupe pas."""
        ctx = self._ctx()
        ctx.eval("turn.push(%r);" % FIRST)
        ctx.eval("var next = WamaAssistantVoice.speakStream(); next.push(%r);" % SECOND)
        ctx.eval("pauseFrom(0);")
        self.assertTrue(self._audible(ctx))
        self.assertEqual(2, ctx.eval("playing.length"))


CHAT_BROWSER = r"""
var window = this;
var document = { readyState: 'complete', querySelectorAll: function () { return []; }, cookie: '',
  querySelector: function () { return null; } };      // l'onglet montré d'une page d'app (`turnBody`)
var clearTimeout = function () {}, clearInterval = function () {};
window.ReadableStream = function () {};
window.TextDecoder = function () {};
window.fetch = function () { return Promise.reject(new TypeError('Failed to fetch')); };
var fetch = window.fetch;
var ended = 0;
window.WamaAssistantVoice = { speakStream: function () {
  return { push: function () {}, end: function () { ended++; return Promise.resolve(true); } };
} };
"""


class FailedTurnClosesItsVoiceTest(SimpleTestCase):
    """Un tour en flux qui ÉCHOUE ferme son tour de parole : resté ouvert, la voix se croyait
    audible et l'écoute de la conversation restait sourde (2026-10-27)."""

    def test_a_turn_lost_on_the_network_ends_its_voice(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(CHAT_BROWSER + source)
        ctx.eval("""
            var failed = null;
            var chat = Object.create(WamaAssistantChat._Chat.prototype);
            chat.cfg = { streamUrl: '/api/ai-chat/stream/' };
            chat.controller = null;
            chat.sendStreaming('Bonjour').catch(function (e) { failed = e.message; });
        """)
        self.assertEqual('Failed to fetch', ctx.eval("failed"), "l'échec remonte au tour")
        self.assertEqual(1, ctx.eval("ended"))


#: Un tour qui ne se dénoue que quand le test le décide (`answer(i)`) ou quand on l'interrompt.
CHAT_TURNS = r"""
var aborts = 0, asked = [], answers = [];
window.WamaAssistantVoice.stop = function () {};
window.AbortController = function () {
  var self = this;
  this.signal = {};
  this.abort = function () { aborts++; if (self.onabort) self.onabort(); };
};
var chat = Object.create(WamaAssistantChat._Chat.prototype);
var noop = function () {};
chat.cfg = { streamUrl: '/api/ai-chat/stream/' };
chat.root = { setAttribute: noop };
chat.input = { value: '', disabled: false, focus: noop };
chat.sendBtn = { disabled: false };
chat.feed = { appendChild: noop };
chat.deposits = [];
chat.controller = null;
['dropGreeting', 'startWaiting', 'stopWaiting', 'renderDeposits', 'autoGrow', 'scrollToEnd']
  .forEach(function (name) { chat[name] = noop; });
chat.bubble = function () { return {}; };
chat.sendStreaming = function (message) {
  var ctl = chat.controller;
  asked.push(message);
  return new Promise(function (resolve, reject) {
    answers.push(resolve);
    ctl.onabort = function () { var e = new Error('aborted'); e.name = 'AbortError'; reject(e); };
  });
};
function type(text) { chat.input.value = text; chat.send(); }
function answer(i) { answers[i](); }
"""


class TypingWhileItThinksTest(SimpleTestCase):
    """La saisie reste ouverte pendant un tour (2026-10-27, Fabien : « quand l'assistant
    réfléchit, je ne peux plus lui écrire ») : la zone et le bouton étaient désactivés jusqu'à la
    fin de la réponse, et un message envoyé pendant la réflexion était ignoré."""

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(CHAT_BROWSER + source)
        ctx.eval(CHAT_TURNS)
        return ctx

    def test_the_input_stays_open_while_it_thinks(self):
        ctx = self._ctx()
        ctx.eval("type('Première question');")
        self.assertTrue(ctx.eval("chat.isBusy()"))
        self.assertFalse(ctx.eval("chat.input.disabled || chat.sendBtn.disabled"))

    def test_a_message_sent_while_it_thinks_replaces_the_question(self):
        """La règle de la conversation vocale : le tour en cours s'interrompt, le nouveau part
        une fois l'ancien dénoué."""
        ctx = self._ctx()
        ctx.eval("type('Première question');")
        ctx.eval("type('En fait, autre chose');")
        ctx.eval("0")                                  # le tour interrompu se dénoue
        self.assertEqual(1, ctx.eval("aborts"))
        self.assertEqual('["Première question","En fait, autre chose"]',
                         ctx.eval("JSON.stringify(asked)"))
        self.assertTrue(ctx.eval("chat.isBusy()"), 'le nouveau tour est en cours')

    def test_a_message_sent_after_the_answer_interrupts_nothing(self):
        """Contre-épreuve : un tour fini ne s'interrompt pas."""
        ctx = self._ctx()
        ctx.eval("var followed = []; chat.followRunning = function (r, quiet) { followed.push([r, quiet]); };")
        ctx.eval("type('Première question');")
        ctx.eval("answer(0);")
        ctx.eval("type('Deuxième question');")
        ctx.eval("0")
        self.assertEqual(0, ctx.eval("aborts"))
        self.assertEqual(2, ctx.eval("asked.length"))
        ctx.eval("answer(1);")
        self.assertEqual('[]', ctx.eval("JSON.stringify(followed)"), 'rien à suivre')

    def test_the_turn_taken_over_is_followed_once_the_new_one_ends(self):
        """2026-12-25 : the server finishes the turn a new message took over ; its answer joins the
        screen when the new turn ends — followed if it still runs (`running` of the answer), read
        again from the thread if it has already ended. It only showed at the next reload."""
        ctx = self._ctx()
        ctx.eval("var followed = []; chat.followRunning = function (r, quiet) { followed.push([r, quiet]); };")
        ctx.eval("type('Première question');")
        ctx.eval("type('En fait, autre chose');")
        ctx.eval("0")
        # The turn taken over unwinds (its own end follows nothing : another one is running).
        self.assertEqual('[]', ctx.eval("JSON.stringify(followed)"), 'not before the new turn ends')
        ctx.eval("chat.earlierTurn = {content: 'Première question', doing: 'depuis 2 min'}; answer(1);")
        self.assertEqual('[[{"content":"Première question","doing":"depuis 2 min"},true]]',
                         ctx.eval("JSON.stringify(followed)"))
        ctx.eval("followed = []; type('Troisième');")
        ctx.eval("type('Quatrième');")
        ctx.eval("0")
        ctx.eval("answer(3);")
        self.assertEqual('[[null,true]]', ctx.eval("JSON.stringify(followed)"),
                         'ended meanwhile : the thread is read again')
        # Said by the ANSWER alone : the earlier turn runs from another tab, nothing was taken over here.
        ctx.eval("followed = []; type('Cinquième');")
        ctx.eval("0")
        ctx.eval("chat.earlierTurn = {content: 'ailleurs', doing: ''}; answer(4);")
        self.assertEqual('[[{"content":"ailleurs","doing":""},true]]', ctx.eval("JSON.stringify(followed)"))

    def test_a_followed_turn_given_up_by_a_new_message_stays_owed(self):
        """Fresh review of 2026-12-25 : a turn FOLLOWED on screen (the page was reloaded during its
        answer, or it was taken over one message earlier) was dropped by the next send with nothing
        owed — its answer showed at the next reload only, the defect the follow-up was written for.
        Contre-épreuve : nothing followed, nothing owed."""
        ctx = self._ctx()
        ctx.eval("var followed = []; chat.followRunning = function (r, quiet) { followed.push([r, quiet]); };")
        ctx.eval("chat.running = {}; type('Nouvelle question');")
        ctx.eval("0")
        self.assertIsNone(ctx.eval("chat.running"), 'the new message takes the screen')
        ctx.eval("answer(0);")
        self.assertEqual('[[null,true]]', ctx.eval("JSON.stringify(followed)"),
                         'its answer joins the screen once the new turn has ended')
        ctx.eval("followed = []; type('Encore');")
        ctx.eval("0")
        ctx.eval("answer(1);")
        self.assertEqual('[]', ctx.eval("JSON.stringify(followed)"))

    def test_a_turn_owed_in_a_discussion_is_not_owed_in_another(self):
        """2026-12-26 : a turn owed to the screen is owed where it was taken over. ANOTHER
        discussion opened meanwhile says its own running turns when it is read ; kept, the first
        message sent there ended by following a turn that does not run there. Contre-épreuve : the
        SAME discussion read again (the end of a followed turn) still owes it."""
        ctx = self._ctx()
        ctx.eval("var followed = []; chat.followRunning = function (r, quiet) { followed.push([r, quiet]); };"
                 "chat.paintThread = function () {}; chat.threadKey = 'a';")
        ctx.eval("chat.owed = true; chat.takeThread({thread: 'a'});")
        self.assertTrue(ctx.eval("chat.owed"), 'the same discussion read again')
        ctx.eval("chat.takeThread({thread: 'b'});")
        self.assertFalse(ctx.eval("chat.owed"), 'another discussion owes nothing')
        ctx.eval("type('Ici, autre chose');")
        ctx.eval("0")
        ctx.eval("answer(0);")
        self.assertEqual('[]', ctx.eval("JSON.stringify(followed)"), 'nothing to follow there')


class ToolFileIsShownAsALinkTest(SimpleTestCase):
    """A tool that HANDS a file (`output_url` of its result — `make_document`) : the chat shows its
    link under the step, whether the model wrote it in its answer or not (fresh review of
    2026-12-25 : the link only existed when the model wrote it). V8, served file."""

    def test_the_file_a_tool_hands_is_linked_under_its_step(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(CHAT_BROWSER + source)
        ctx.eval("""
            document.createElement = function (tag) {
              return { tag: tag, children: [], appendChild: function (c) { this.children.push(c); } }; };
            var chat = Object.create(WamaAssistantChat._Chat.prototype);
            function links(steps, full) {
              chat.full = full;
              var found = [];
              (function walk(node) { (node.children || []).forEach(function (c) {
                if (c.tag === 'a') found.push([c.href, c.textContent]); walk(c); }); })(chat.toolSteps(steps));
              return JSON.stringify(found);
            }
            var made = { tool: 'make_document', ok: true,
                         result: { done: true, name: 'Concile.md', output_url: '/media/users/1/temp/Concile.md' } };
        """)
        for full in ('false', 'true'):
            self.assertEqual('[["/media/users/1/temp/Concile.md","📎 Concile.md"]]',
                             ctx.eval(f"links([made], {full})"), full)
        # Neither a refused step, nor an address that is not a path of this site, nor a step without file.
        for step in ("{tool: 'make_document', ok: false, result: {error: 'refus', output_url: '/media/x.md'}}",
                     "{tool: 'x', result: {output_url: '//ailleurs.example/x.md'}}",
                     "{tool: 'x', result: {output_url: 'https://ailleurs.example/x.md'}}",
                     "{tool: 'search_docs', result: {results: []}}"):
            self.assertEqual('[]', ctx.eval(f"links([{step}], true)"), step)
        # 2026-12-26 : the list is the SERVER's (`step.files`, `tool_trace.rendered_files` — the one
        # statement the channels attach from) : a status whose output sits under `jobs[]` shows its
        # link too. The step's own list wins over the old first-level reading, which only serves a
        # step written before it ; an address of another site in it is still not linked.
        status = ("{tool: 'get_imager_status', ok: true, result: {jobs: [{id: 4, "
                  "output_urls: ['/media/users/1/imager/output/a.png']}]}, "
                  "files: [{url: '/media/users/1/imager/output/a.png', name: 'a.png'}, "
                  "{url: 'https://ailleurs.example/b.png', name: 'b.png'}]}")
        self.assertEqual('[["/media/users/1/imager/output/a.png","📎 a.png"]]',
                         ctx.eval(f"links([{status}], true)"))
        both = ("{tool: 'x', ok: true, result: {output_url: '/media/old.md'}, files: []}")
        self.assertEqual('[]', ctx.eval(f"links([{both}], true)"), 'the list of the server, when given')


#: Un flux d'événements que le test écrit (`chunks`), lu par le vrai `sendStreaming`.
CHAT_STREAM = r"""
var word = { textContent: '' }, waits = 0, shown = [], chunks = [];
var noop = function () {};
var chat = Object.create(WamaAssistantChat._Chat.prototype);
chat.cfg = { streamUrl: '/api/ai-chat/stream/' };
chat.controller = null;
chat.feed = { appendChild: noop, insertBefore: function () { shown.push('step'); } };
chat.waitingEl = null;
chat.dropGreeting = noop;
chat.startWaiting = function () { waits++; word.textContent = ''; shown.push('wait');
  this.waitingEl = { querySelector: function () { return word; } }; };
chat.stopWaiting = function () { if (this.waitingEl) shown.push('stop'); this.waitingEl = null; };
['scrollToEnd', 'applyActions', 'applyCommand', 'offerApproval', 'appendJobs', 'setStatus',
 'markModel', 'followPendingPage'].forEach(function (name) { chat[name] = noop; });
chat.toolSteps = function () { return {}; };
chat.bubble = function () { shown.push('answer');
  return { querySelector: function () { return { innerHTML: '' }; } }; };
chat.tellTurnFollowUps = function () { return []; };
window.TextDecoder = function () { this.decode = function (value) { return value; }; };
fetch = function () {
  var i = 0;
  return Promise.resolve({ ok: true, headers: { get: function () { return 'text/event-stream'; } },
    body: { getReader: function () { return { read: function () {
      return Promise.resolve(i < chunks.length ? { done: false, value: chunks[i++] } : { done: true });
    } }; } } });
};
function event(data) { return 'data: ' + JSON.stringify(data) + '\n\n'; }
"""


class TheTurnSaysWhatItDoesTest(SimpleTestCase):
    """Fabien, 2026-12-25 : « explique mieux ce qu'il fait plutôt que de rester muet ». Le flux d'un
    tour porte ce qu'il FAIT (`progress` : un outil en cours, les avis d'un concile qui arrivent,
    l'arbitre qui conclut) ; l'attente revient après chaque étape jouée, jusqu'au mot suivant. V8,
    fichier SERVI."""

    def _stream(self, events):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(CHAT_BROWSER + source)
        ctx.eval(CHAT_STREAM)
        ctx.eval(f"chunks = {json.dumps(events)}.map(event); var seen = [];"
                 "var read = chat.showProgress; chat.showProgress = function (text) {"
                 "  read.call(chat, text); seen.push(word.textContent); };"
                 "chat.sendStreaming('Q');")
        for _ in range(len(events) + 4):
            ctx.eval("0")                       # one pass of the event loop per block read
        return ctx

    def test_what_the_turn_does_replaces_the_waiting_word(self):
        ctx = self._stream([{'type': 'progress', 'text': 'Concile réuni : 3 avis demandés.'},
                            {'type': 'progress', 'text': 'Avis 1/3 reçu (g, 42 s).'}])
        self.assertEqual('["Concile réuni : 3 avis demandés.","Avis 1/3 reçu (g, 42 s)."]',
                         ctx.eval("JSON.stringify(seen)"))
        self.assertEqual(1, ctx.eval("waits"), 'one waiting line, whose word changes')

    def test_the_waiting_comes_back_after_a_step_and_leaves_at_the_first_word(self):
        ctx = self._stream([{'type': 'step', 'step': {'tool': 'search_docs', 'result': {}}},
                            {'type': 'delta', 'text': 'Voilà'},
                            {'type': 'done', 'result': {'response': 'Voilà', 'running': {'content': 'avant'}}}])
        self.assertEqual('["step","wait","stop","answer"]', ctx.eval("JSON.stringify(shown)"))
        self.assertEqual('avant', ctx.eval("chat.earlierTurn.content"),
                         'the answer says an earlier turn still runs')


FAKE_HEAD = r"""
var window = this;
var spoken = null;
var audioSeconds = 12.18;
var fakeAudioCtx = { outputLatency: 0.2, baseLatency: 0.01 };
class TalkingHead {
  constructor() { this.audioCtx = fakeAudioCtx; }
  showAvatar() { return Promise.resolve(); }
  speakAudio(r) { spoken = r; }
  stopSpeaking() {}
}
window.AudioContext = function () {
  return { decodeAudioData: function () { return Promise.resolve({ duration: audioSeconds }); } };
};
var fakeBlob = { arrayBuffer: function () { return Promise.resolve(new ArrayBuffer(4)); } };
"""

#: Réponse réelle de l'assistant (13/10) et ce que la voix française de Kokoro en fait : 12,18 s,
#: la phrase qui suit le nom de fichier reprend à 8,16 s (fin du silence, mesurée sur le WAV).
MEASURED_TEXT = ("Oui, je vous entends ! Je suis là et prêt.\n\nReprenons : vous vouliez flouter la "
                 "plaque sur le fichier DSC05016.jpg. Je vais le chercher dans votre dossier "
                 "temporaire et le lancer dans l'Anonymizer.")
MEASURED_RESTART_S = 8.16


class AvatarLipTimingTest(SimpleTestCase):
    """Les horaires de mots que `wama-avatar.js` donne aux lèvres (2026-10-13). Le module importe
    TalkingHead : on retire l'import et on lui substitue un faux qui retient ce qu'on lui dit."""

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        import re
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-avatar.js').read_text(encoding='utf-8')
        source = re.sub(r'^import .*$', '', source, flags=re.M).replace('export ', '')
        ctx = MiniRacer()
        ctx.eval(FAKE_HEAD + source)
        ctx.eval("WamaAvatar.init({}, { glbUrl: 'x' });")
        return ctx

    def _words(self, ctx, args):
        import json
        ctx.eval("WamaAvatar.speak(fakeBlob, %s);" % args)
        return json.loads(ctx.eval("JSON.stringify(spoken)"))

    def test_the_sentence_after_a_file_name_starts_near_the_measured_voice(self):
        """Au prorata des lettres, elle partait 1,1 s trop tôt : les chiffres se disent en mots,
        et les pauses des ponctuations n'étaient pas comptées."""
        ctx = self._ctx()
        ctx.eval("fakeAudioCtx.outputLatency = 0; fakeAudioCtx.baseLatency = 0;")
        spoken = self._words(ctx, "%r, 'fr'" % MEASURED_TEXT)
        words = MEASURED_TEXT.split()
        index = words.index('DSC05016.jpg.') + 1
        self.assertAlmostEqual(MEASURED_RESTART_S, spoken['wtimes'][index] / 1000, delta=0.4)

    def test_live_lips_wait_for_the_output_latency(self):
        spoken = self._words(self._ctx(), "'Bonjour à vous.', 'fr'")
        self.assertEqual(210, spoken['wtimes'][0])

    def test_a_video_render_has_no_speaker_latency(self):
        """Contre-épreuve : le rendu vidéo assemble image et son hors navigateur."""
        spoken = self._words(self._ctx(), "'Bonjour à vous.', 'fr', null, { live: false }")
        self.assertEqual(0, spoken['wtimes'][0])

    def test_measured_timings_are_passed_unchanged(self):
        """Contre-épreuve : des mots MESURÉS (transcription) ne s'estiment ni ne se décalent."""
        measured = "{ words: ['Bonjour'], wtimes: [40], wdurations: [300] }"
        spoken = self._words(self._ctx(), "'Bonjour', 'fr', %s" % measured)
        self.assertEqual([40], spoken['wtimes'])
        self.assertEqual([300], spoken['wdurations'])


class ChatScriptParsesTest(SimpleTestCase):
    """Le script du chat (décompte d'attente, 2026-10-04) touche au DOM : on ne l'exécute pas,
    on vérifie que V8 l'ANALYSE — un script qui ne s'analyse plus casse le chat de toutes les
    pages sans qu'aucun test Python ne le voie."""

    def test_the_served_chat_script_is_valid_javascript(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        MiniRacer().eval('(function(){' + source + '\n})')
        self.assertIn("evt.type === 'eta'", source)
        self.assertIn('showCountdown', source)


# ── La voix AU FIL DE L'EAU (2026-10-28) ──────────────────────────────────────────────────────

def _js_function(source, name):
    """Le texte de la fonction `name` d'un fichier servi (accolades équilibrées) — pour exécuter
    dans V8 une brique d'un fichier qui touche au DOM au chargement (`wama-app-base.js`)."""
    start = source.index('function %s(' % name)
    depth, i = 0, source.index('{', start)
    while True:
        depth += {'{': 1, '}': -1}.get(source[i], 0)
        i += 1
        if depth == 0:
            return source[start:i]


class Pcm16ReadingTest(SimpleTestCase):
    """`WamaApp.Speech.readPcm16` : le réseau coupe le PCM n'importe où, un échantillon (2 octets)
    peut être à cheval sur deux blocs — l'octet impair doit passer au bloc suivant, sinon tout ce
    qui suit est décalé d'un octet (un souffle, jamais une erreur)."""

    def test_samples_cut_across_network_blocks_are_rejoined(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-app-base.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(_js_function(source, 'readPcm16') + r"""
            var blocks = [[1], [0, 2, 0], [3], [0]];       // 1, 2, 3 en int16 LE, coupés au hasard
            var got = [], finished = false;
            var response = { body: { getReader: function () { return {
              read: function () { var b = blocks.shift();
                return Promise.resolve(b ? { done: false, value: new Uint8Array(b) } : { done: true }); },
              cancel: function () {} }; } } };
            readPcm16(response, function (buffer) {
              Array.prototype.push.apply(got, Array.from(new Int16Array(buffer)));
            }).done.then(function () { finished = true; });
        """)
        self.assertTrue(ctx.eval("finished"))
        self.assertEqual([1, 2, 3], list(ctx.eval("got")))

    def test_what_the_stream_made_heard_leaves_out_the_gaps(self):
        """Revérification du 2026-12-06 : `currentTime` of the common streamed player — the time
        since its start, minus a GAP (a piece that arrived late), never past what was scheduled."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-app-base.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(_js_function(source, 'pcmStreamPlayer') + r"""
            var clock = { currentTime: 10, destination: {},
              createGain: function () { return { connect: function () {} }; },
              createBuffer: function (c, n, rate) { return { duration: n / rate,
                getChannelData: function () { return { set: function () {} }; } }; },
              createBufferSource: function () { return { connect: function () {}, start: function () {} }; } };
            function audioContext() { return clock; }
            var feed = null;
            function readPcm16(response, onChunk) { feed = onChunk;
              return { done: new Promise(function () {}), cancel: function () {} }; }
            var p = pcmStreamPlayer({}, 1000);
            p.start();                                       // 10 s ; sound from 10.03
            feed(new ArrayBuffer(1000));                     // 0.5 s at 1000 Hz
        """)
        self.assertEqual(0, ctx.eval("p.currentTime"))
        ctx.eval("clock.currentTime = 10.33;")
        self.assertAlmostEqual(0.3, ctx.eval("p.currentTime"))
        ctx.eval("clock.currentTime = 11.53; feed(new ArrayBuffer(1000));")   # 0.7 s late
        self.assertAlmostEqual(0.5, ctx.eval("p.currentTime"), msg='le trou ne compte pas')
        ctx.eval("clock.currentTime = 11.83;")
        self.assertAlmostEqual(0.8, ctx.eval("p.currentTime"))
        ctx.eval("clock.currentTime = 30;")
        self.assertAlmostEqual(1.0, ctx.eval("p.currentTime"), msg='jamais plus que le programmé')


FAKE_STREAM_HEAD = r"""
var calls = [], startOptions = null;
TalkingHead.prototype.streamStart = function (opt, onStart, onEnd) {
  calls.push(['start', opt.sampleRate, opt.lipsyncType]); startOptions = opt; this.onEnd = onEnd; this.isStreaming = true;
  return Promise.resolve(); };
TalkingHead.prototype.streamAudio = function (r) {
  this.isSpeaking = true;
  calls.push(['audio', r.audio ? r.audio.byteLength : 0, r.words ? r.words.length : 0,
              r.wtimes ? r.wtimes[r.wtimes.length - 1] : null]);
  payloads.push(r); };
var payloads = [];
TalkingHead.prototype.streamNotifyEnd = function () { calls.push(['end']); };
TalkingHead.prototype.streamInterrupt = function () { calls.push(['interrupt']); };
var feed = null, finishReading = null;
window.WamaApp = { Speech: { readPcm16: function (response, onChunk) {
  feed = onChunk;
  return { done: new Promise(function (resolve) { finishReading = resolve; }),
           cancel: function () { calls.push(['cancel']); } };
} } };
"""


class AvatarStreamTest(SimpleTestCase):
    """`WamaAvatar.streamPlayer` : l'avatar parle EN FLUX — les mots partent avec le premier
    morceau sur une durée PRÉDITE, la fin est notifiée une fois tout reçu, le débit se RECALE sur la
    durée réellement dite, et l'arrêt interrompt le flux."""

    TEXT = 'Bonjour, je suis votre assistant.'

    def _ctx(self):
        ctx = AvatarLipTimingTest._ctx(self)
        ctx.eval(FAKE_STREAM_HEAD)
        return ctx

    def _play(self, ctx, seconds):
        import json
        ctx.eval("var p = WamaAvatar.streamPlayer({}, 24000, %r, 'fr'); var ended = 0;"
                 "p.addEventListener('ended', function () { ended++; });"
                 "feed(new ArrayBuffer(4800)); p.start();" % self.TEXT)
        ctx.eval("feed(new ArrayBuffer(%d)); finishReading();" % (int(seconds * 24000) * 2 - 4800))
        ctx.eval("WamaAvatar.instance().onEnd();")
        return json.loads(ctx.eval("JSON.stringify(calls)")), ctx.eval("ended")

    def test_words_go_with_the_first_chunk_and_the_end_follows_the_last(self):
        calls, ended = self._play(self._ctx(), 2.0)
        self.assertEqual(['start', 24000, 'words'], calls[0])
        self.assertEqual(5, calls[1][2], "les cinq mots partent avec le premier morceau")
        self.assertEqual(0, calls[2][2], "les morceaux suivants n'en portent plus")
        self.assertEqual(['end'], calls[-1])
        self.assertEqual(1, ended)

    def test_a_streamed_voice_takes_a_single_path_to_the_speaker(self):
        """TalkingHead envoie le flux par le gain du flux ET par l'analyseur (vers le gain de la
        parole) : sans `gain: 0`, une phrase en flux sortait deux fois plus fort qu'un son entier
        (Fabien, 2026-12-06 : « attention que le volume ne fluctue pas »)."""
        ctx = self._ctx()
        self._play(ctx, 1.0)
        self.assertEqual(0, ctx.eval("startOptions.gain"))

    def test_what_was_heard_counts_from_the_real_start_and_not_past_what_arrived(self):
        """Revérification du 2026-12-06 : `currentTime` — nothing before TalkingHead's worklet says
        `playback-started`, then its animation clock (ms), never more than the samples received."""
        ctx = self._ctx()
        ctx.eval("var p = WamaAvatar.streamPlayer({}, 24000, %r, 'fr');"
                 "feed(new ArrayBuffer(48000)); p.start();" % self.TEXT)        # 1 s received
        ctx.eval("var h = WamaAvatar.instance(); h.streamAudioStartTime = null; h.animClock = 9000;")
        self.assertEqual(0, ctx.eval("p.currentTime"), 'pas encore parti')
        ctx.eval("h.streamAudioStartTime = 9000; h.animClock = 9400;")
        self.assertAlmostEqual(0.4, ctx.eval("p.currentTime"))
        ctx.eval("h.animClock = 15000;")
        self.assertEqual(1, ctx.eval("p.currentTime"), "jamais plus que ce qui est arrivé")

    def test_the_speaking_rate_learns_from_what_was_really_said(self):
        """Un débit faux de départ fait dériver les lèvres ; le morceau suivant se cale sur la voix."""
        ctx = self._ctx()
        first, _ = self._play(ctx, 4.0)                  # voix bien plus lente que prévu
        ctx.eval("calls = [];")
        second, _ = self._play(ctx, 4.0)
        self.assertGreater(second[1][3], first[1][3] * 1.3,
                           "le dernier mot du second morceau doit partir plus tard : débit appris")

    def test_stopping_interrupts_the_stream(self):
        import json
        ctx = self._ctx()
        ctx.eval("var p = WamaAvatar.streamPlayer({}, 24000, %r, 'fr'); var paused = 0;"
                 "p.addEventListener('pause', function () { paused++; });"
                 "feed(new ArrayBuffer(4800)); p.start();" % self.TEXT)
        ctx.eval("p.pause();")
        calls = json.loads(ctx.eval("JSON.stringify(calls)"))
        self.assertIn(['cancel'], calls)
        self.assertIn(['interrupt'], calls)
        self.assertEqual(1, ctx.eval("paused"))


#: Une voix construite : 0,12 s de silence, 1 s de parole, 0,7 s de silence, 1 s de parole, 0,6 s
#: de silence — la forme que Phonon donne à deux segments (mesuré le 2026-11-03 : ~0,12 s avant et
#: ~0,6 s après chacun). Deux phrases de même poids parlé (12 et 12).
SPOKEN_TWO = 'Bonjour à tous. Voici la suite.'
VOICE_SHAPE = r"""
function voice(rate, parts) {
  parts = parts || [[0.12, 0], [1.0, 0.5], [0.7, 0], [1.0, 0.5], [0.6, 0]];
  var total = 0; parts.forEach(function (p) { total += Math.round(p[0] * rate); });
  var out = new Int16Array(total), at = 0;
  parts.forEach(function (p) { var n = Math.round(p[0] * rate);
    for (var i = 0; i < n; i++) out[at + i] = Math.round(p[1] * 32767 * (i % 2 ? 1 : -1));
    at += n; });
  return out;
}
"""


class AvatarLipsOnMeasuredSpeechTest(SimpleTestCase):
    """2026-11-03 — les lèvres de l'assistant se posent sur la parole MESURÉE de l'audio : Phonon
    marque ~0,12 s de silence avant et ~0,6 s après chaque segment, et son débit varie de 53 à
    85 ms par unité de poids — prédites, les lèvres finissaient jusqu'à 1,8 s après la voix et
    parlaient dans les blancs."""

    def _ctx(self):
        ctx = AvatarStreamTest._ctx(self)
        ctx.eval(VOICE_SHAPE + "fakeAudioCtx.outputLatency = 0; fakeAudioCtx.baseLatency = 0;")
        return ctx

    def _payloads(self, ctx):
        import json
        return json.loads(ctx.eval("JSON.stringify(payloads.map(function (r) {"
                                   " return {words: r.words || null, wtimes: r.wtimes || null}; }))"))

    def _check_on_speech(self, words, wtimes):
        self.assertEqual(SPOKEN_TWO.split(), words)
        first, second = wtimes[:3], wtimes[3:]
        self.assertTrue(all(120 <= t < 1120 for t in first), wtimes)
        self.assertTrue(all(1820 <= t < 2820 for t in second), "aucun mot dans le silence : %s" % wtimes)
        self.assertLess(abs(first[0] - 120), FRAME_TOLERANCE_MS, "le premier mot part avec la voix")
        self.assertLess(abs(second[0] - 1820), FRAME_TOLERANCE_MS, "la seconde phrase repart avec elle")

    def test_a_stream_received_before_it_plays_starts_on_the_measured_speech(self):
        """Les phrases qui suivent la première : tout est reçu avant que le son parte."""
        ctx = self._ctx()
        ctx.eval("var p = WamaAvatar.streamPlayer({}, 24000, %r, 'fr');"
                 "feed(voice(24000).buffer); finishReading();" % SPOKEN_TWO)
        ctx.eval("p.start();")
        sent = [x for x in self._payloads(ctx) if x['words']]
        self.assertEqual(1, len(sent), "les mots partent une fois, avec le premier morceau")
        self._check_on_speech(sent[0]['words'], sent[0]['wtimes'])

    def test_a_stream_played_while_it_arrives_retimes_the_words_still_to_say(self):
        """La première phrase : ses mots partent PRÉDITS, puis ceux qui restent à dire sont reposés
        sur la parole mesurée ; les visèmes à venir sont retirés, ceux en cours gardés."""
        import json
        ctx = self._ctx()
        ctx.eval("var p = WamaAvatar.streamPlayer({}, 24000, %r, 'fr'); var v = voice(24000);"
                 "feed(v.slice(0, 2400).buffer); p.start();" % SPOKEN_TWO)
        ctx.eval("""var th = WamaAvatar.instance();
                    th.streamAudioStartTime = 1000; th.animClock = 1000 + 1500;
                    th.animQueue = [{template: {name: 'viseme'}, ts: [1000 + 1400]},
                                      {template: {name: 'viseme'}, ts: [1000 + 1900]},
                                      {template: {name: 'blink'}, ts: [1000 + 3000]}];
                    feed(v.slice(2400).buffer); finishReading();""")
        sent = [x for x in self._payloads(ctx) if x['words']]
        self.assertEqual(2, len(sent), "prédits avec le premier morceau, puis recalés")
        self.assertEqual(['Voici', 'la', 'suite.'], sent[1]['words'],
                         "seuls les mots pas encore dits sont recalés")
        self.assertTrue(all(1820 <= t < 2820 for t in sent[1]['wtimes']), sent[1]['wtimes'])
        kept = json.loads(ctx.eval("JSON.stringify(th.animQueue.map(function (a) { return a.ts[0]; }))"))
        self.assertEqual([2400, 4000], kept, "le visème en cours et les autres animations restent")

    def test_the_word_after_a_comma_starts_with_the_next_region(self):
        """Mesuré sur Phonon : « Bonjour, » seul dans 0,42 s, la suite après 1,1 s de silence. Au
        poids seul, « je » tombait dans la première région — la bouche le disait avant la voix."""
        import json
        ctx = self._ctx()
        ctx.eval("var v = voice(24000, [[0.12, 0], [0.42, 0.5], [1.1, 0], [1.1, 0.5], [0.6, 0]]);"
                 "var p = WamaAvatar.streamPlayer({}, 24000, %r, 'fr');"
                 "feed(v.buffer); finishReading();" % "Bonjour, je suis l'assistant de WAMA.")
        ctx.eval("p.start();")
        sent = [x for x in self._payloads(ctx) if x.get('words')][0]
        self.assertLess(abs(sent['wtimes'][1] - 1640), FRAME_TOLERANCE_MS, json.dumps(sent))

    def test_silent_audio_keeps_the_prediction(self):
        """Contre-épreuve : sans parole mesurable, rien n'est recalé (les tests du débit appris
        jouent du silence)."""
        ctx = self._ctx()
        ctx.eval("var p = WamaAvatar.streamPlayer({}, 24000, %r, 'fr');"
                 "feed(new ArrayBuffer(4800)); p.start(); feed(new ArrayBuffer(48000)); finishReading();"
                 % SPOKEN_TWO)
        self.assertEqual(1, len([x for x in self._payloads(ctx) if x['words']]))

    def test_a_whole_audio_puts_its_words_on_the_speech_too(self):
        """`speak` (l'audio reçu d'un bloc) : les mêmes régions, lues sur l'audio décodé."""
        import json
        ctx = self._ctx()
        ctx.eval("""window.AudioContext = function () { return { decodeAudioData: function () {
                      var v = voice(24000), data = new Float32Array(v.length);
                      for (var i = 0; i < v.length; i++) data[i] = v[i] / 32768;
                      return Promise.resolve({ duration: v.length / 24000, sampleRate: 24000,
                                               getChannelData: function () { return data; } }); } }; };""")
        ctx.eval("WamaAvatar.speak(fakeBlob, %r, 'fr');" % SPOKEN_TWO)
        spoken = json.loads(ctx.eval("JSON.stringify(spoken)"))
        self._check_on_speech(spoken['words'], spoken['wtimes'])

    def test_the_phrase_ends_are_the_marks_the_voice_breathes_after(self):
        """Les coupures des lèvres sont celles où le serveur fait respirer la voix — une seule
        liste, déclarée dans `tts_text` ; le JS n'en garde qu'une copie qui doit lui rester égale."""
        import re
        from wama.common.utils.tts_text import CLAUSE_MARKS, SENTENCE_MARKS
        js = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'wama-avatar.js').read_text(encoding='utf-8')
        marks = re.search(r"const PHRASE_END = /\[([^\]]+)\]\$/;", js).group(1)
        self.assertEqual(set(SENTENCE_MARKS + CLAUSE_MARKS), set(marks))


#: Une trame d'enveloppe (20 ms), plus une de marge.
FRAME_TOLERANCE_MS = 41


class VoiceAsksForTheStreamTest(SimpleTestCase):
    """`wama-assistant-voice.js` : la voix demande le flux quand le navigateur sait le jouer, retombe
    sur la réponse entière sinon, et ne demande la phrase suivante qu'une fois la précédente REÇUE."""

    STREAMING = r"""
        var created = [];
        WamaApp.Speech.canStream = function () { return true; };
        // Le contrat du flux, lu par la voix depuis le 2026-12-01 (`Speech.streamRate`, 0b7ef2274) :
        // sans lui, ce faux canal ne rendait jamais de flux et deux tests de cette classe étaient
        // rouges depuis (relevé le 2026-12-05).
        WamaApp.Speech.streamRate = STREAM_RATE;
        WamaApp.Speech.stream = function (resp, rate) {
          var p = { rate: rate, addEventListener: function () {}, start: function () {} };
          p.received = new Promise(function (r) { p.done = r; });
          created.push(p); return p; };
        var bodies = [];
        fetch = function (url, options) {
          bodies.push(JSON.parse(options.body)); asked.push(JSON.parse(options.body).text);
          return Promise.resolve({ ok: true,
            headers: { get: function (h) { return { 'Content-Type': 'audio/L16', 'X-Sample-Rate': '24000',
                                                    'X-Spoken': 'Dit%20ainsi.' }[h] || null; } },
            json: function () { return Promise.resolve({ audio_b64: 'AA==' }); } });
        };
    """

    def _ctx(self):
        ctx = NextSentenceIsRequestedDuringPlaybackTest._ctx(self)
        ctx.eval(self.STREAMING)
        return ctx

    def test_the_stream_is_asked_and_played_by_the_common_channel(self):
        ctx = self._ctx()
        ctx.eval("turn.push(%r); turn.end();" % FIRST)
        self.assertTrue(ctx.eval("bodies[0].stream"))
        self.assertEqual(24000, ctx.eval("created[0].rate"))
        self.assertEqual(1, ctx.eval("playing.length"), "le lecteur en flux passe par le canal")

    def test_the_next_sentence_waits_for_the_reception_not_the_playback(self):
        ctx = self._ctx()
        ctx.eval("turn.push(%r); turn.push(%r);" % (FIRST, SECOND))
        self.assertEqual(1, ctx.eval("asked.length"), "le service dit une phrase à la fois")
        ctx.eval("created[0].done();")
        self.assertEqual(2, ctx.eval("asked.length"),
                         "la phrase suivante part dès la RÉCEPTION de la première")

    def test_a_browser_that_cannot_stream_keeps_the_whole_answer(self):
        ctx = self._ctx()
        ctx.eval("WamaApp.Speech.canStream = function () { return false; };"
                 "turn.push(%r); turn.end();" % FIRST)
        self.assertFalse(ctx.eval("!!bodies[0].stream"))
        self.assertEqual(0, ctx.eval("created.length"))


class ListenButtonTest(SimpleTestCase):
    """« Écouter » un texte (`bindListenButton`, 2026-12-05 — Fabien : « un 2ᵉ clic stoppe la
    lecture du paragraphe, et un nouveau clic relance la lecture » ; le 2ᵉ clic la relançait du
    début). Le geste commun des boutons de lecture : sous un message de l'assistant et sur une face
    texte de la preview commune."""

    BUTTONS = r"""
        function makeButton() {
          var icon = { cls: { 'fa-volume-up': true },
                       classList: { toggle: function (c, on) { icon.cls[c] = !!on; } } };
          var span = { textContent: 'Écouter' };
          var b = { title: '', isConnected: true, listeners: {}, icon: icon, span: span,
                    addEventListener: function (n, fn) { b.listeners[n] = fn; },
                    querySelector: function (s) { return s === 'i' ? icon : (s === 'span' ? span : null); } };
          return b;
        }
        function look(b) { return [b.icon.cls['fa-stop'] ? 'stop' : 'listen', b.span.textContent, b.title]; }
        var a = makeButton(), b = makeButton();
        WamaAssistantVoice.bindListenButton(a, function () { return %r; });
        WamaAssistantVoice.bindListenButton(b, function () { return %r; }, { title: 'Lire ce texte' });
    """ % (FIRST, SECOND)

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-voice.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(FAKE_BROWSER + source + self.BUTTONS)
        return ctx

    def test_a_first_press_reads_even_when_muted_and_the_button_says_it_stops(self):
        ctx = self._ctx()
        self.assertEqual(['listen', 'Écouter', 'Écouter'], list(ctx.eval("look(a)")))
        ctx.eval("WamaAssistantVoice.setEnabled(false, { persist: false }); a.listeners.click();")
        self.assertEqual([FIRST.strip()], list(ctx.eval("asked")), 'un geste explicite lit en muet')
        self.assertEqual(['stop', 'Arrêter', 'Arrêter la lecture'], list(ctx.eval("look(a)")))

    def test_a_second_press_stops_and_a_third_reads_again_from_the_start(self):
        ctx = self._ctx()
        ctx.eval("a.listeners.click();")
        ctx.eval("a.listeners.click();")
        self.assertFalse(ctx.eval("WamaAssistantVoice.isSpeaking()"), 'le 2ᵉ clic arrête')
        self.assertEqual([FIRST.strip()], list(ctx.eval("asked")), "rien de plus n'est dit")
        self.assertEqual(['listen', 'Écouter', 'Écouter'], list(ctx.eval("look(a)")))
        ctx.eval("a.listeners.click();")
        self.assertEqual([FIRST.strip(), FIRST.strip()], list(ctx.eval("asked")), 'le 3ᵉ relance du début')
        self.assertTrue(ctx.eval("WamaAssistantVoice.isSpeaking()"))

    def test_another_reading_is_replaced_not_stopped(self):
        """Contre-épreuve : une lecture qui n'est pas celle du bouton (une réponse dite d'office, un
        autre bouton) ne s'arrête pas par lui — il lit son texte à la place."""
        ctx = self._ctx()
        ctx.eval("var turn = WamaAssistantVoice.speakStream(); turn.push(%r);" % SECOND)
        self.assertEqual(['listen', 'Écouter', 'Écouter'], list(ctx.eval("look(a)")),
                         "la réponse dite d'office n'est pas la sienne")
        ctx.eval("a.listeners.click();")
        self.assertEqual([SECOND.strip(), FIRST.strip()], list(ctx.eval("asked")))
        ctx.eval("b.listeners.click();")
        self.assertEqual([SECOND.strip(), FIRST.strip(), SECOND.strip()], list(ctx.eval("asked")))
        self.assertEqual([['listen', 'Écouter', 'Écouter'], ['stop', 'Arrêter', 'Arrêter la lecture']],
                         [list(x) for x in ctx.eval("[look(a), look(b)]")])

    def test_the_button_comes_back_when_the_reading_ends(self):
        ctx = self._ctx()
        ctx.eval("b.listeners.click();")
        ctx.eval("finishPlayback(0);")
        self.assertEqual(['listen', 'Écouter', 'Lire ce texte'], list(ctx.eval("look(b)")))

    def test_a_button_taken_off_the_page_is_no_longer_painted(self):
        ctx = self._ctx()
        ctx.eval("b.listeners.click(); a.isConnected = false; b.listeners.click();")
        ctx.eval("a.title = 'retiré'; b.listeners.click();")
        self.assertEqual('retiré', ctx.eval("a.title"), "un bouton retiré de la page ne s'écoute plus")

    def test_a_button_taken_off_before_any_reading_is_let_go(self):
        """Revérification du 2026-12-06 : the bell panel rewrites its buttons at every opening — one
        taken off before the voice ever changed state stayed in the listeners, node and all."""
        ctx = self._ctx()
        ctx.eval("a.isConnected = false; b.listeners.click(); a.title = 'retiré'; b.listeners.click();")
        self.assertEqual('retiré', ctx.eval("a.title"), "un bouton retiré d'emblée est lâché")


class DeclaredListeningTest(SimpleTestCase):
    """« Écouter » DÉCLARÉ par la page (`data-wama-listen`, 2026-12-06 — Fabien : « dans toute la
    doc, il n'y a aucun bouton de lecture audio »). Un faux DOM minimal : des éléments, du texte,
    les sélecteurs que la brique emploie."""

    DOM = r"""
        function Node(tag, attrs, kids) {
          var el = { nodeType: 1, tagName: tag.toUpperCase(), attrs: attrs || {}, childNodes: [],
                     isConnected: true, listeners: {} };
          el.getAttribute = function (n) { return n in el.attrs ? el.attrs[n] : null; };
          el.setAttribute = function (n, v) { el.attrs[n] = String(v); };
          el.addEventListener = function (n, fn) { el.listeners[n] = fn; };
          el.appendChild = function (c) { c.parent = el; el.childNodes.push(c); return c; };
          el.matches = function (sel) {
            return sel.split(',').some(function (s) {
              s = s.trim();
              return s.charAt(0) === '[' ? (s.slice(1, -1) in el.attrs) : s.toUpperCase() === el.tagName;
            });
          };
          el.querySelectorAll = function (sel) {
            var out = [];
            (function walk(n) { n.childNodes.forEach(function (c) {
              if (c.nodeType === 1) { if (c.matches(sel)) out.push(c); walk(c); } }); })(el);
            return out;
          };
          el.querySelector = function (sel) { return el.querySelectorAll(sel)[0] || null; };
          Object.defineProperty(el, 'nextElementSibling', { get: function () {
            if (!el.parent) return null;
            var sib = el.parent.childNodes.filter(function (c) { return c.nodeType === 1; });
            return sib[sib.indexOf(el) + 1] || null; } });
          Object.defineProperty(el, 'innerHTML', { set: function () {}, get: function () { return ''; } });
          (kids || []).forEach(function (k) {
            el.appendChild(typeof k === 'string' ? { nodeType: 3, nodeValue: k } : k);
          });
          return el;
        }
        document.createElement = function (tag) { return Node(tag); };
        var doc = Node('article', { 'data-wama-listen': 'sections' }, [
          Node('h1', {}, ['Le titre']), Node('p', {}, ['Une introduction.']),
          Node('h2', {}, ['Partie A']), Node('p', {}, ['Le texte de A']),
          Node('ul', {}, [Node('li', {}, ['un']), Node('li', {}, ['deux'])]),
          Node('pre', {}, ['du code à ne pas dire']), Node('table', {}, [Node('tr', {}, ['cellule'])]),
          Node('h3', {}, ['Sous A']), Node('p', {}, ['Un détail.']),
          Node('h2', {}, ['Partie B']), Node('p', {}, ['Le texte de B.'])]);
        var help = Node('div', { 'data-wama-listen': 'text' }, [
          Node('h3', {}, ['Aide']), Node('p', {}, ['Déposez vos fichiers.']),
          Node('div', { 'data-wama-listen-skip': '' }, [Node('p', {}, ['Puces techniques'])])]);
        var page = Node('body', {}, [doc, help]);
        // Du texte SANS titre (une description, un souvenir) ; une notification dont la page a posé
        // le bouton, à côté de « Copier » (2026-12-06).
        var desc = Node('p', { 'data-wama-listen': 'text' }, ['Un modèle qui transcrit la parole']);
        var ownButton = Node('button', { 'data-wama-listen-button': '' }, [Node('span', {}, ['Écouter'])]);
        var notice = Node('div', { 'data-wama-listen': 'text' }, [
          Node('span', {}, ['Transcription terminée']),
          Node('span', { 'data-wama-listen-skip': '' }, ['06/12/2026 14:03']),
          Node('div', {}, ['Le fichier est prêt']), Node('div', {}, [ownButton])]);
        var others = Node('section', {}, [desc, notice]);
        function buttonsOf(root) { return root.querySelectorAll('button'); }
        function said() { return asked.join(' '); }
    """

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-voice.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(FAKE_BROWSER + source + self.DOM)
        return ctx

    def test_every_heading_reads_its_own_section_and_nothing_unsayable(self):
        ctx = self._ctx()
        self.assertEqual(5, ctx.eval("WamaAssistantVoice.bindDeclaredListening(page)"),
                         'quatre titres de la doc, un pour l’aide')
        self.assertEqual(['H1', 'H2', 'H3', 'H2'],
                         list(ctx.eval("buttonsOf(doc).map(function (b) { return b.parent.tagName; })")))
        ctx.eval("buttonsOf(doc)[1].listeners.click();")          # « Partie A »
        said = ctx.eval("said()")
        for part in ('Partie A.', 'Le texte de A.', 'un.', 'deux.', 'Sous A.', 'Un détail.'):
            self.assertIn(part, said)
        for absent in ('du code', 'cellule', 'Partie B', 'introduction'):
            self.assertNotIn(absent, said, 'ni le code, ni un tableau, ni la section suivante')

    def test_a_text_holder_reads_all_but_what_it_skips(self):
        ctx = self._ctx()
        ctx.eval("WamaAssistantVoice.bindDeclaredListening(page); buttonsOf(help)[0].listeners.click();")
        said = ctx.eval("said()")
        self.assertIn('Aide.', said)
        self.assertIn('Déposez vos fichiers.', said)
        self.assertNotIn('Puces', said)

    def test_a_text_without_heading_or_with_its_own_button_is_read_whole(self):
        """Une description, un souvenir : le bouton à la fin du texte ; une notification : celui que
        la page a posé, et la date écartée."""
        ctx = self._ctx()
        self.assertEqual(2, ctx.eval("WamaAssistantVoice.bindDeclaredListening(others)"))
        self.assertEqual([1, 1], list(ctx.eval("[buttonsOf(desc).length, buttonsOf(notice).length]")),
                         "la notification garde son seul bouton")
        ctx.eval("buttonsOf(desc)[0].listeners.click();")
        self.assertEqual('Un modèle qui transcrit la parole.', ctx.eval("said()"))
        ctx.eval("asked.length = 0; ownButton.listeners.click();")
        said = ctx.eval("said()")
        self.assertIn('Transcription terminée', said)
        self.assertIn('Le fichier est prêt', said)
        self.assertNotIn('2026', said)
        self.assertEqual('Arrêter', ctx.eval("ownButton.childNodes[0].textContent"))

    def test_a_holder_is_bound_once(self):
        """Un fragment rechargé (l'onglet « À propos ») ne double pas ses boutons."""
        ctx = self._ctx()
        ctx.eval("WamaAssistantVoice.bindDeclaredListening(page)")
        self.assertEqual(0, ctx.eval("WamaAssistantVoice.bindDeclaredListening(page)"))
        self.assertEqual(1, ctx.eval("buttonsOf(help).length"))


#: La page qu'on QUITTE puis celle où l'on ARRIVE (2026-12-05) : ses événements (`fire`), son
#: stockage d'onglet, une base IndexedDB en mémoire (`kept`), des minuteries rejouées à la main et un
#: navigateur qui laisse jouer le son (la page a reçu un geste).
PAGE_BROWSER = FAKE_BROWSER + r"""
var handlers = {};
window.addEventListener = function (name, fn) { (handlers[name] = handlers[name] || []).push(fn); };
function fire(name, event) { (handlers[name] || []).forEach(function (fn) { fn(event); }); }
var store = {};
window.sessionStorage = { getItem: function (k) { return k in store ? store[k] : null; },
                          setItem: function (k, v) { store[k] = String(v); },
                          removeItem: function (k) { delete store[k]; } };
var timers = [];
// Les attentes LONGUES (une base IndexedDB muette, l'abandon d'un geste attendu) à part : `runTimers`
// ne rejoue que ce qui suit son cours normal.
var slow = [];
function setTimeout(fn, ms) { if (ms >= 2000) { slow.push(fn); return 0; } timers.push(fn); return timers.length; }
function runTimers() { while (timers.length) timers.shift()(); }
window.navigator = { userActivation: { hasBeenActive: true } };
function Blob(parts, options) { this.parts = parts; this.type = options && options.type; }
var kept = {};
window.indexedDB = { open: function () {
  var request = {};
  Promise.resolve().then(function () {
    request.result = { transaction: function () {
      var tx = {};
      var objects = {
        put: function (value, key) { kept[key] = value; return {}; },
        get: function (key) { return { result: kept[key] }; },
        delete: function (key) { delete kept[key]; return {}; },
        openCursor: function () {
          var cursor = {}, keys = Object.keys(kept), i = 0;
          function step() {
            if (i >= keys.length) cursor.result = null;
            else { var key = keys[i++];
                   cursor.result = { value: kept[key], delete: function () { delete kept[key]; },
                                     continue: function () { Promise.resolve().then(step); } }; }
            if (cursor.onsuccess) cursor.onsuccess();
          }
          Promise.resolve().then(step);
          return cursor;
        } };
      tx.objectStore = function () { return objects; };
      Promise.resolve().then(function () { if (tx.oncomplete) tx.oncomplete(); });
      return tx;
    } };
    if (request.onsuccess) request.onsuccess();
  });
  return request;
} };
"""

#: Les sources jouées par le canal, dans l'ordre (un son gardé, ou un `Blob` reçu du serveur).
RECORD_SOURCES = r"""
var sources = [];
var claimed = WamaApp.Speech.claim;
WamaApp.Speech.claim = function () {
  var t = claimed(); var play = t.play;
  t.play = function (src) { sources.push(src); return play(src); };
  return t;
};
"""


class VoiceSurvivesAPageChangeTest(SimpleTestCase):
    """Changer de page ou rafraîchir coupait la réponse (demande de Fabien, 2026-12-05). Le
    navigateur ne laisse aucun son traverser une page : la page qu'on quitte dit où la voix en
    était, et garde le son des phrases reçues ; la suivante reprend au début de la phrase coupée,
    sans redemander au serveur ce qu'il a déjà dit. ⏹ reste un arrêt."""

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-voice.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        base = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                / 'wama-app-base.js').read_text(encoding='utf-8')
        ctx.eval(PAGE_BROWSER + _js_function(base, 'wavBytes') + 'WamaApp.Speech.wavBytes = wavBytes;'
                 + source + RECORD_SOURCES)
        return ctx

    def _saved(self, ctx):
        raw = ctx.eval("store['wama-voice-resume'] || ''")
        return json.loads(raw) if raw else None

    def _arrive(self, ctx, sentences, received='', age_ms=0, kept=(), start=None):
        """La page précédente a laissé `sentences` (clés `k0`, `k1`…) il y a `age_ms`, et le son
        des phrases `kept` ; la suite d'une réponse reçue en partie commence à `start`."""
        record = json.dumps({'sentences': [{'text': t, 'key': 'k%d' % i} for i, t in enumerate(sentences)],
                             'received': received, 'force': False,
                             **({'from': start} if start is not None else {})})
        ctx.eval("store['wama-voice-resume'] = JSON.stringify(Object.assign(%s, "
                 "{ at: Date.now() - %d, since: Date.now() }));" % (record, age_ms))
        for i in kept:
            ctx.eval("kept['k%d'] = { blob: 'SOUND%d', at: Date.now() };" % (i, i))

    def _load(self, ctx):
        """Le volet de la page d'arrivée donne la préférence durable : la reprise décide."""
        ctx.eval("WamaAssistantVoice.configure({ enabled: true }); runTimers();")

    def test_leaving_keeps_the_sentence_being_said_and_the_ones_after(self):
        ctx = self._ctx()
        ctx.eval("var turn = WamaAssistantVoice.speakStream(); turn.push(%r); turn.push(%r);" % (FIRST, SECOND))
        ctx.eval("finishPlayback(0);")
        ctx.eval("fire('pagehide');")
        saved = self._saved(ctx)
        self.assertEqual([SECOND.strip()], [s['text'] for s in saved['sentences']],
                         "la phrase coupée (la 2ᵉ) se reprend à son début ; la 1ʳᵉ était dite")
        self.assertEqual(FIRST + SECOND, saved['received'], 'la réponse était encore en cours')
        self.assertFalse(ctx.eval("WamaAssistantVoice.isSpeaking()"), 'la page partie se tait')

    def test_a_sentence_already_said_is_not_said_again(self):
        """Entre deux phrases (la suivante pas encore arrivée), la phrase FINIE ne se redit pas :
        seul le texte reçu passe à la page suivante, pour la suite."""
        ctx = self._ctx()
        ctx.eval("var turn = WamaAssistantVoice.speakStream(); turn.push(%r);" % FIRST)
        ctx.eval("finishPlayback(0);")
        ctx.eval("fire('pagehide');")
        saved = self._saved(ctx)
        self.assertEqual([], saved['sentences'])
        self.assertEqual(FIRST, saved['received'])

    def test_the_sound_already_received_is_kept_for_the_next_page(self):
        ctx = self._ctx()
        ctx.eval("var turn = WamaAssistantVoice.speakStream(); turn.push(%r);" % FIRST)
        ctx.eval("fire('pagehide');")
        key = self._saved(ctx)['sentences'][0]['key']
        self.assertTrue(ctx.eval("!!kept[%r]" % key), 'le son de la phrase reçue est gardé')

    def test_the_stop_button_leaves_nothing_to_resume(self):
        """⏹ est un ARRÊT : la page suivante ne reprend pas ce qu'on a fait taire."""
        ctx = self._ctx()
        ctx.eval("""
            var click = null;
            var btn = { addEventListener: function (n, fn) { click = fn; }, querySelector: function () { return null; },
                        classList: { toggle: function () {} } };
            WamaAssistantVoice.bindButton(btn);
            var turn = WamaAssistantVoice.speakStream(); turn.push(%r);
        """ % FIRST)
        ctx.eval("click(); fire('pagehide');")
        self.assertIsNone(self._saved(ctx))
        self.assertEqual(0, ctx.eval("Object.keys(kept).length"), 'ses sons gardés sont effacés')

    def test_a_finished_answer_leaves_nothing_to_resume(self):
        """Contre-épreuve : une réponse dite jusqu'au bout ne se redit pas sur la page suivante."""
        ctx = self._ctx()
        ctx.eval("var turn = WamaAssistantVoice.speakStream(); turn.push(%r); turn.end();" % FIRST)
        ctx.eval("finishPlayback(0);")
        ctx.eval("fire('pagehide');")
        self.assertIsNone(self._saved(ctx))
        self.assertEqual(0, ctx.eval("Object.keys(kept).length"))

    def test_the_next_page_resumes_with_the_kept_sound_without_asking_again(self):
        ctx = self._ctx()
        self._arrive(ctx, [FIRST.strip(), SECOND.strip()], kept=(0,))
        self._load(ctx)
        self.assertEqual(['SOUND0'], list(ctx.eval("sources")), 'la phrase coupée rejoue son son gardé')
        self.assertEqual([SECOND.strip()], list(ctx.eval("asked")),
                         'seule la phrase dont le son manquait est redemandée')
        self.assertIsNone(self._saved(ctx), 'la reprise se prend une fois')

    def test_an_old_or_muted_record_is_dropped(self):
        ctx = self._ctx()
        self._arrive(ctx, [FIRST.strip()], age_ms=30000, kept=(0,))
        self._load(ctx)
        self.assertEqual(0, ctx.eval("sources.length"), 'trop ancienne : elle surprendrait')
        self.assertFalse(ctx.eval("!!kept['k0']"), 'et son son est effacé')
        ctx = self._ctx()
        self._arrive(ctx, [FIRST.strip()], kept=(0,))
        ctx.eval("WamaAssistantVoice.configure({ enabled: false }); runTimers();")
        self.assertEqual(0, ctx.eval("sources.length"), 'voix coupée (muet) : rien ne reprend')

    def test_a_refused_sound_waits_for_the_first_gesture(self):
        """Sans geste sur la nouvelle page, le navigateur peut refuser le son : la reprise attend
        le premier geste au lieu de jouer dans le vide."""
        ctx = self._ctx()
        ctx.eval("""
            navigator.userActivation.hasBeenActive = false;
            var gestures = {};
            document.addEventListener = function (n, fn) { gestures[n] = fn; };
            document.removeEventListener = function (n) { delete gestures[n]; };
            window.AudioContext = function () { this.state = 'suspended';
              this.resume = function () { return Promise.resolve(); }; this.close = function () {}; };
        """)
        self._arrive(ctx, [FIRST.strip()], kept=(0,))
        ctx.eval("WamaAssistantVoice.configure({ enabled: true }); timers.shift()();")   # la reprise
        ctx.eval("timers.shift()();")                                    # la sonde se résout
        self.assertEqual(0, ctx.eval("sources.length"))
        ctx.eval("gestures.pointerdown();")
        self.assertEqual(['SOUND0'], list(ctx.eval("sources")))

    def test_the_rest_of_an_answer_still_being_written_follows_the_resumed_part(self):
        ctx = self._ctx()
        rest = "Et voici la suite de la réponse, écrite après le changement de page."
        self._arrive(ctx, [FIRST.strip()], received=FIRST, kept=(0,))
        self._load(ctx)
        ctx.eval("WamaAssistantVoice.continueReply(%r);" % (FIRST + rest))
        self.assertEqual([], list(ctx.eval("asked")), 'la suite attend la fin de la reprise')
        ctx.eval("finishPlayback(0);")
        self.assertEqual([rest], list(ctx.eval("asked")))

    def test_another_answer_is_not_taken_for_the_rest(self):
        """Contre-épreuve : un texte qui ne PROLONGE pas ce qui a été reçu ne se dit pas."""
        ctx = self._ctx()
        self._arrive(ctx, [], received=FIRST)
        self._load(ctx)
        # Plus LONGUE que ce qui a été reçu : sans la vérification, sa fin passerait pour la suite.
        ctx.eval("WamaAssistantVoice.continueReply(%r);" % (SECOND * 3))
        self.assertEqual([], list(ctx.eval("asked")))

    def test_a_streamed_sentence_is_kept_as_a_wav(self):
        ctx = self._ctx()
        ctx.eval("""
            WamaApp.Speech.canStream = function () { return true; };
            WamaApp.Speech.streamRate = STREAM_RATE;
            WamaApp.Speech.stream = function () { var p = { addEventListener: function () {}, start: function () {} };
              p.received = Promise.resolve(); return p; };
            fetch = function (url, options) { asked.push(JSON.parse(options.body).text);
              return Promise.resolve({ ok: true,
                headers: { get: function (h) { return { 'Content-Type': 'audio/L16', 'X-Sample-Rate': '24000' }[h] || null; } },
                clone: function () { return { arrayBuffer: function () { return Promise.resolve(new ArrayBuffer(8)); } }; } }); };
            var turn = WamaAssistantVoice.speakStream(); turn.push(%r);
        """ % FIRST)
        ctx.eval("fire('pagehide');")
        key = self._saved(ctx)['sentences'][0]['key']
        self.assertEqual('audio/wav', ctx.eval("kept[%r].blob.type" % key))
        header = json.loads(ctx.eval("""(function () {
            var v = new DataView(kept[%r].blob.parts[0]);
            var tag = String.fromCharCode(v.getUint8(0), v.getUint8(1), v.getUint8(2), v.getUint8(3));
            return JSON.stringify([tag, v.getUint32(4, true), v.getUint32(24, true), v.getUint16(34, true), v.getUint32(40, true)]);
        })()""" % key))
        self.assertEqual(['RIFF', 44, 24000, 16, 8], header)

    def test_leaving_keeps_where_the_unfinished_sentence_starts(self):
        """Le texte reçu sans être encore une phrase n'a jamais été dit : la suite part de son
        DÉBUT, pas de la fin du dernier fragment (au milieu d'un mot)."""
        ctx = self._ctx()
        ctx.eval("var turn = WamaAssistantVoice.speakStream(); turn.push(%r); turn.push('Et la suite comm');"
                 % FIRST)
        ctx.eval("fire('pagehide');")
        saved = self._saved(ctx)
        self.assertEqual(FIRST + 'Et la suite comm', saved['received'])
        # Après le point de la phrase dite : l'espace qui suit appartient déjà à la suite.
        self.assertEqual(len(FIRST.rstrip()), saved['from'])
        ctx = self._ctx()
        self._arrive(ctx, [], received=saved['received'], start=saved['from'])
        self._load(ctx)
        ctx.eval("WamaAssistantVoice.continueReply(%r);" % (FIRST + 'Et la suite commence ici.'))
        self.assertEqual(['Et la suite commence ici.'], list(ctx.eval("asked")))

    def test_the_rest_waits_for_the_resumed_part_even_before_the_sound_is_allowed(self):
        """Le chat peut afficher la réponse finie AVANT le geste qui permet le son : la suite ne
        part pas la première (la reprise l'aurait coupée en prenant le canal)."""
        ctx = self._ctx()
        ctx.eval("""
            navigator.userActivation.hasBeenActive = false;
            var gestures = {};
            document.addEventListener = function (n, fn) { gestures[n] = fn; };
            document.removeEventListener = function (n) { delete gestures[n]; };
            window.AudioContext = function () { this.state = 'suspended';
              this.resume = function () { return Promise.resolve(); }; this.close = function () {}; };
        """)
        rest = "Et voici la suite de la réponse, écrite après le changement de page."
        self._arrive(ctx, [FIRST.strip()], received=FIRST, kept=(0,))
        ctx.eval("WamaAssistantVoice.configure({ enabled: true }); timers.shift()();")
        ctx.eval("WamaAssistantVoice.continueReply(%r);" % (FIRST + rest))
        ctx.eval("timers.shift()();")                                    # la sonde se résout
        self.assertEqual([], list(ctx.eval("asked")), 'rien avant le geste')
        # Le geste ACTIVE la page : le navigateur laisse jouer le son dès lors.
        ctx.eval("navigator.userActivation.hasBeenActive = true; gestures.pointerdown();")
        self.assertEqual(['SOUND0'], list(ctx.eval("sources")), "la reprise d'abord")
        self.assertEqual([], list(ctx.eval("asked")))
        ctx.eval("finishPlayback(0);")
        self.assertEqual([rest], list(ctx.eval("asked")), 'puis la suite')

    def test_leaving_again_during_the_resumed_part_keeps_the_rest(self):
        """Un second changement de page pendant la reprise : la suite se garde pour la page d'après."""
        ctx = self._ctx()
        self._arrive(ctx, [FIRST.strip()], received=FIRST, kept=(0,))
        self._load(ctx)
        ctx.eval("WamaAssistantVoice.continueReply(%r);" % (FIRST + SECOND))
        ctx.eval("fire('pagehide');")
        saved = self._saved(ctx)
        self.assertEqual((FIRST, len(FIRST)), (saved['received'], saved['from']))

    def test_a_cancelled_leave_neither_stops_nor_keeps(self):
        """`beforeunload` peut être annulé (modifications non enregistrées) : la voix continue."""
        ctx = self._ctx()
        ctx.eval("var turn = WamaAssistantVoice.speakStream(); turn.push(%r);" % FIRST)
        ctx.eval("fire('beforeunload');")
        self.assertTrue(ctx.eval("WamaAssistantVoice.isSpeaking()"))
        self.assertIsNone(self._saved(ctx))

    def test_a_page_restored_by_the_back_button_resumes(self):
        """Le cache aller-retour rend la page sans la recharger : elle reprend quand même."""
        ctx = self._ctx()
        self._load(ctx)
        self._arrive(ctx, [FIRST.strip()], kept=(0,))
        ctx.eval("fire('pagehide'); fire('pageshow', { persisted: true }); runTimers();")
        self.assertEqual(['SOUND0'], list(ctx.eval("sources")))

    def test_a_silent_sound_store_does_not_block_the_resumed_part(self):
        """Une base IndexedDB qui ne répond jamais : le son se redemande au lieu d'attendre."""
        ctx = self._ctx()
        ctx.eval("window.indexedDB = { open: function () { return {}; } };")
        self._arrive(ctx, [FIRST.strip()])
        self._load(ctx)
        self.assertEqual([], list(ctx.eval("asked")))
        for _ in range(3):
            ctx.eval("slow.splice(0).forEach(function (f) { f(); });")
        self.assertEqual([FIRST.strip()], list(ctx.eval("asked")))

    def test_a_page_back_from_the_cache_does_not_say_the_rest_twice(self):
        """La suite gardée au départ appartient à la page SUIVANTE : la page rendue par le retour
        arrière ne la redit pas quand son chat affiche la réponse finie."""
        ctx = self._ctx()
        self._arrive(ctx, [], received=FIRST)
        self._load(ctx)
        ctx.eval("fire('pagehide'); delete store['wama-voice-resume'];")   # la page suivante l'a prise
        ctx.eval("fire('pageshow', { persisted: true }); runTimers();")
        ctx.eval("WamaAssistantVoice.continueReply(%r);" % (FIRST + SECOND))
        self.assertEqual([], list(ctx.eval("asked")))

    def test_a_resume_still_waiting_for_a_gesture_passes_to_the_next_page(self):
        """Partir avant le geste : la reprise n'a rien dit, elle passe telle quelle — et la page
        rendue plus tard par le retour arrière ne la rejoue pas au premier clic."""
        ctx = self._ctx()
        ctx.eval("""
            navigator.userActivation.hasBeenActive = false;
            var gestures = {};
            document.addEventListener = function (n, fn) { gestures[n] = fn; };
            document.removeEventListener = function (n) { delete gestures[n]; };
            window.AudioContext = function () { this.state = 'suspended';
              this.resume = function () { return Promise.resolve(); }; this.close = function () {}; };
        """)
        self._arrive(ctx, [FIRST.strip()], kept=(0,))
        ctx.eval("WamaAssistantVoice.configure({ enabled: true }); timers.shift()();")
        ctx.eval("fire('pagehide');")
        self.assertEqual([FIRST.strip()], [s['text'] for s in self._saved(ctx)['sentences']])
        self.assertTrue(ctx.eval("!!kept['k0']"), 'son son reste gardé')
        self.assertEqual([], list(ctx.eval("Object.keys(gestures)")), "l'attente du geste est levée")

    def test_a_silent_avatar_has_said_every_sentence_given_to_it(self):
        """L'avatar met les phrases en file et rend la main : s'il se TAIT au départ, tout ce qu'on
        lui a confié est dit — la reprise part de la suite, sans redire."""
        ctx = self._ctx()
        ctx.eval("""
            var head = { isSpeaking: false };
            window.WamaAvatar = { isReady: function () { return true; }, stop: function () {},
                                  instance: function () { return head; }, outputLatencyMs: function () { return 0; },
                                  speak: function () { return Promise.resolve(true); } };
            var turn = WamaAssistantVoice.speakStream(); turn.push(%r); turn.push(%r);
        """ % (FIRST, SECOND + 'Et une troisième phrase'))
        ctx.eval("fire('pagehide');")
        saved = self._saved(ctx)
        self.assertEqual([], saved['sentences'], 'les deux phrases confiées sont dites')
        self.assertEqual(FIRST + SECOND + 'Et une troisième phrase', saved['received'])

    def test_leaving_keeps_where_the_cut_sentence_was(self):
        """La page suivante reprend LÀ où la phrase a été coupée (Fabien, 2026-12-06 : « une vraie
        impression de continuité »), pas à son début."""
        ctx = self._ctx()
        ctx.eval("var now = 1000000; Date.now = function () { return now; };"
                 "var turn = WamaAssistantVoice.speakStream(); turn.push(%r);" % (FIRST + SECOND))
        ctx.eval("now += 2500; fire('pagehide');")
        saved = self._saved(ctx)
        self.assertEqual(FIRST.strip(), saved['sentences'][0]['text'])
        self.assertEqual(2.5, saved['offset'])

    def test_the_cut_point_is_what_the_player_made_heard(self):
        """Revérification du 2026-12-06 : the clock since the hand-off counts a late start (the
        avatar's worklet loading first) or a gap in reception as said — words were skipped. A
        player that says what it played (`currentTime`, an `Audio`'s form) is believed."""
        ctx = self._ctx()
        ctx.eval("var now = 1000000; Date.now = function () { return now; };"
                 "var turn = WamaAssistantVoice.speakStream(); turn.push(%r);" % (FIRST + SECOND))
        ctx.eval("playing[0].currentTime = 1.2; now += 5000; fire('pagehide');")
        self.assertEqual(1.2, self._saved(ctx)['offset'])

    STREAMING = r"""
        WamaApp.Speech.canStream = function () { return true; };
        WamaApp.Speech.streamRate = STREAM_RATE;
        window.Response = function (body) { this.body = body; };
        WamaApp.Speech.stream = function (resp, rate) {
          var p = { kind: 'stream', resp: resp, rate: rate, addEventListener: function () {} };
          p.received = Promise.resolve(); return p; };
        // Une seconde de voix à 24 kHz, un SILENCE de 20 ms à 0,5 s (entre deux mots).
        var pcm = new Int16Array(24000);
        for (var i = 0; i < pcm.length; i++) pcm[i] = (i >= 12000 && i < 12480) ? 0 : (i % 2 ? 9000 : -9000);
        var wav = WamaApp.Speech.wavBytes(pcm.buffer, 24000);
    """

    def test_a_kept_sound_resumes_through_the_live_player_from_the_quiet_point(self):
        """Le son gardé suit le chemin des phrases en direct (lecteur EN FLUX : même volume, l'une
        après l'autre), à partir du silence le plus proche avant l'endroit de la coupure."""
        ctx = self._ctx()
        ctx.eval(self.STREAMING)
        self._arrive(ctx, [FIRST.strip()])
        ctx.eval("kept['k0'] = { blob: { arrayBuffer: function () { return Promise.resolve(wav); } },"
                 " spoken: 'un deux trois quatre', at: Date.now() };"
                 "var r = JSON.parse(store['wama-voice-resume']); r.offset = 0.8;"
                 "store['wama-voice-resume'] = JSON.stringify(r);")
        self._load(ctx)
        self.assertEqual(['stream'], list(ctx.eval("sources.map(function (s) { return s.kind; })")))
        self.assertEqual([24000, 2 * 12000], list(ctx.eval(
            "[sources[0].rate, sources[0].resp.body.byteLength]")), 'reprise au silence de 0,5 s')
        self.assertEqual([], list(ctx.eval("asked")), 'rien redemandé au serveur')

    def test_a_stream_after_the_avatar_queue_waits_for_its_silence(self):
        """Un son entier confié à l'avatar (sa file rend la main) : la phrase EN FLUX qui suit attend
        qu'il se taise — sinon les deux voix se superposaient (Fabien, 2026-12-06)."""
        ctx = self._ctx()
        ctx.eval("""
            var head = { isSpeaking: true }, intervals = [], queued = 0;
            setInterval = function (fn) { intervals.push(fn); return intervals.length; };
            WamaApp.Speech.canStream = function () { return true; };
            WamaApp.Speech.streamRate = STREAM_RATE;
            window.WamaAvatar = { isReady: function () { return true; }, stop: function () {},
              instance: function () { return head; }, outputLatencyMs: function () { return 0; },
              speak: function () { queued++; return Promise.resolve(true); },
              streamPlayer: function () { var p = { kind: 'stream', addEventListener: function () {} };
                                          p.received = Promise.resolve(); return p; } };
            fetch = function (url, options) { asked.push(JSON.parse(options.body).text);
              return Promise.resolve({ ok: true,
                headers: { get: function (h) { return { 'Content-Type': 'audio/L16', 'X-Sample-Rate': '24000' }[h] || null; } },
                clone: function () { return { arrayBuffer: function () { return Promise.resolve(new ArrayBuffer(8)); } }; } }); };
        """)
        self._arrive(ctx, [FIRST.strip(), SECOND.strip()], kept=(0,))   # 'SOUND0' : pas un WAV lisible
        self._load(ctx)
        self.assertEqual(1, ctx.eval("queued"), "la phrase gardée part dans la file de l'avatar")
        self.assertEqual(0, ctx.eval("sources.length"), 'la phrase en flux attend')
        ctx.eval("head.isSpeaking = false; intervals[intervals.length - 1]();")
        self.assertEqual(['stream'], list(ctx.eval("sources.map(function (s) { return s.kind; })")))

    def test_two_waits_for_the_avatar_silence_both_end(self):
        """Revérification du 2026-12-06 : one shared interval, cleared by the next wait, left the
        first one hanging — the turn it belonged to never ended."""
        ctx = self._ctx()
        ctx.eval("""
            var head = { isSpeaking: true }, intervals = [], cleared = {}, ends = [];
            setInterval = function (fn) { intervals.push(fn); return intervals.length; };
            clearInterval = function (id) { cleared[id] = true; };
            window.WamaAvatar = { isReady: function () { return true; }, stop: function () {},
              instance: function () { return head; }, outputLatencyMs: function () { return 0; },
              speak: function () { return Promise.resolve(true); } };
            var a = WamaAssistantVoice.speakStream(); a.push(%r);
            a.end().then(function () { ends.push('a'); });
        """ % FIRST)
        ctx.eval("var b = WamaAssistantVoice.speakStream(); b.push(%r);"
                 "b.end().then(function () { ends.push('b'); });" % SECOND)
        ctx.eval("head.isSpeaking = false;"
                 "intervals.forEach(function (fn, i) { if (!cleared[i + 1]) fn(); });")
        self.assertEqual(['a', 'b'], sorted(ctx.eval("ends")))

    def test_a_page_without_the_voice_settings_does_not_resume_on_return(self):
        """Contre-épreuve : une page qui n'a pas configuré la voix (aucun bouton ⏹) ne reprend pas,
        même rendue par le retour arrière."""
        ctx = self._ctx()
        self._arrive(ctx, [FIRST.strip()], kept=(0,))
        ctx.eval("fire('pageshow', { persisted: true }); runTimers();")
        self.assertEqual(0, ctx.eval("sources.length"))
